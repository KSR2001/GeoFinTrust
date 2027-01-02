"""Phase 17 tests — Local CPU inference, provenance verification, replay parity, and T08."""

from __future__ import annotations

import ast
import asyncio
import hashlib
import json
import shutil
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from geofintrust.contracts.events import (
    AuthenticationEvent,
    ObservationRecord,
    TransferIntentEvent,
)
from geofintrust.datasets.models import DatasetReleaseConfig
from geofintrust.datasets.release import build_dataset_release
from geofintrust.features.extractor import PointInTimeFeatureExtractor
from geofintrust.features.models import FEATURE_SCHEMA_VERSION, PointInTimeFeatureVector
from geofintrust.geography import GeographyService, load_verified_bundle
from geofintrust.inference import (
    DEFAULT_FROZEN_BUNDLE_DIR,
    PROVENANCE_FILENAME,
    InferenceLimits,
    InferenceProvenanceError,
    LocalInferenceService,
    VerifiedLabCandidateManifest,
    benchmark_local_inference,
    canonical_inference_sha256,
    create_local_inference_app,
    load_verified_inference_bundle,
    verify_offline_online_parity,
)
from geofintrust.integrations import CONTEXT_HEADER
from geofintrust.storage.context import TenantContextAuthority, encode_execution_context

EXPECTED_PHASE16_MANIFEST_SHA = "8e5edf3cbdf9165c3068a01775b86f194069b50f41f3ab9a7e9af982e8c8435e"
EXPECTED_PHASE16_ARTIFACT_SHA = "b2c75dc09dfdad05f655f63d73c03a5ef5672f55ce36b1f128a3959630fc60e5"


def _sample_feature_vector(
    *,
    tenant_id: str = "DEMO",
    subject_ref: str = "SUBJ-001",
    event_id: str = "EV-100",
    feature_schema_version: str = FEATURE_SCHEMA_VERSION,
    physical_present: bool = False,
    network_present: bool = True,
    proxy_code: str = "possible",
    implied_speed: float | None = None,
    new_beneficiary: bool | None = False,
    is_transfer: bool = False,
    amount_minor: int | None = None,
) -> PointInTimeFeatureVector:
    now = datetime(2026, 11, 5, 10, 0, 0, tzinfo=UTC)
    payload: dict[str, Any] = {
        "feature_schema_version": FEATURE_SCHEMA_VERSION,
        "tenant_id": tenant_id,
        "subject_ref": subject_ref,
        "event_id": event_id,
        "source": "obs_gateway",
        "event_type": "transfer.requested" if is_transfer else "network.endpoint",
        "trace_id": f"TR-{event_id}",
        "occurred_at": now,
        "available_at": now + timedelta(seconds=2),
        "decision_at": now + timedelta(seconds=2),
        "prior_event_count_total": 12,
        "prior_event_count_1h": 2,
        "prior_event_count_24h": 5,
        "prior_event_count_7d": 12,
        "is_cold_start": False,
        "observed_device_present": True,
        "device_seen_before": True,
        "device_changed_from_prev_event": False,
        "prior_distinct_devices_count": 1,
        "device_prior_event_count": 10,
        "auth_mfa_fresh": True,
        "prior_failed_auth_count_1h": 0,
        "prior_recovery_event_count_24h": 0,
        "is_transfer_event": is_transfer,
        "amount_minor": amount_minor,
        "prior_transfer_count_30d": 4,
        "amount_deviation_zscore": None,
        "amount_ratio_to_prior_mean": None,
        "new_beneficiary_flag": new_beneficiary,
        "beneficiary_familiar": (not new_beneficiary) if new_beneficiary is not None else None,
        "prior_distinct_intents_10m": 0,
        "seconds_since_prev_event": 300.0,
        "seconds_since_prev_session_event": 120.0,
        "availability_lag_seconds": 2.0,
        "utc_hour_of_day": 10,
        "is_nocturnal_utc": False,
        "location_source_kind": "physical_estimate" if physical_present else "network_endpoint",
        "physical_position_present": physical_present,
        "physical_confidence": 0.95 if physical_present else None,
        "physical_precision_meters": 20.0 if physical_present else None,
        "network_endpoint_present": network_present,
        "proxy_signal_code": proxy_code,
        "network_endpoint_seen_before": True if network_present else None,
        "observed_region_transition_count_24h": 1,
        "conservative_physical_separation_meters": 80_000.0 if implied_speed is not None else None,
        "implied_min_physical_speed_mps": implied_speed,
        "physical_speed_suppression_reason": (
            None if implied_speed is not None else "network_endpoint_not_physical_presence"
        ),
    }
    draft = PointInTimeFeatureVector(**payload, feature_sha256="0" * 64)
    canonical_sha = draft.compute_feature_sha256()
    valid = draft.model_copy(update={"feature_sha256": canonical_sha})
    if feature_schema_version != FEATURE_SCHEMA_VERSION:
        return valid.model_copy(update={"feature_schema_version": feature_schema_version})
    return valid


def _asgi_request(
    app: Any,
    method: str,
    path: str,
    *,
    headers: dict[str, str] | None = None,
    json_body: dict[str, Any] | None = None,
) -> tuple[int, dict[str, str], bytes]:
    """Invoke a FastAPI ASGI app strictly in-process without opening sockets."""
    body_bytes = json.dumps(json_body).encode("utf-8") if json_body is not None else b""
    raw_headers = [(k.lower().encode("latin-1"), v.encode("latin-1")) for k, v in (headers or {}).items()]
    if json_body is not None:
        raw_headers.append((b"content-type", b"application/json"))
        raw_headers.append((b"content-length", str(len(body_bytes)).encode("latin-1")))

    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": method.upper(),
        "scheme": "http",
        "path": path,
        "raw_path": path.encode("ascii"),
        "query_string": b"",
        "headers": raw_headers,
        "client": ("127.0.0.1", 0),
        "server": ("127.0.0.1", 80),
    }
    sent_body = False
    status_code = 500
    resp_headers: dict[str, str] = {}
    resp_chunks: list[bytes] = []

    async def receive() -> dict[str, Any]:
        nonlocal sent_body
        if not sent_body:
            sent_body = True
            return {"type": "http.request", "body": body_bytes, "more_body": False}
        return {"type": "http.disconnect"}

    async def send(message: dict[str, Any]) -> None:
        nonlocal status_code
        if message["type"] == "http.response.start":
            status_code = int(message["status"])
            for k, v in message.get("headers", ()):
                resp_headers[k.decode("latin-1").lower()] = v.decode("latin-1")
        elif message["type"] == "http.response.body":
            resp_chunks.append(bytes(message.get("body", b"")))

    asyncio.run(app(scope, receive, send))
    return status_code, resp_headers, b"".join(resp_chunks)


def test_phase17_frozen_bundle_provenance_and_zero_pytorch_isolation() -> None:
    """Verify frozen Phase 16 bundle digests and strict AST/runtime zero-PyTorch isolation."""
    loaded = load_verified_inference_bundle(DEFAULT_FROZEN_BUNDLE_DIR)
    assert loaded.verification.verified is True
    assert loaded.manifest.synthetic_lab_only is True
    assert loaded.manifest.candidate_model_id == "BASE-RULE-TRAVEL-V1"
    assert loaded.manifest.implementation_revision == "12.1"
    assert loaded.manifest.manifest_sha256 == EXPECTED_PHASE16_MANIFEST_SHA
    assert loaded.manifest.artifact_sha256 == EXPECTED_PHASE16_ARTIFACT_SHA
    assert loaded.manifest.feature_schema_version == "feat-1.0"
    assert loaded.manifest.selected_threshold == 0.4
    assert loaded.manifest.score_semantics == "rule_severity"

    svc = LocalInferenceService(DEFAULT_FROZEN_BUNDLE_DIR, fail_on_load_error=True)
    health = svc.health()
    assert health.status == "ready"
    assert health.execution_mode == "cpu-only"
    assert health.manifest_sha256 == EXPECTED_PHASE16_MANIFEST_SHA
    assert health.artifact_sha256 == EXPECTED_PHASE16_ARTIFACT_SHA
    assert health.cold_start_ms >= 0.0

    # Static AST guard: inference package NEVER imports training, truth, pickle, torch, or numpy
    forbidden = (
        "torch",
        "numpy",
        "pickle",
        "geofintrust.models",
        "geofintrust.simulation.truth",
        "geofintrust.datasets.release",
        "geofintrust.benchmarks.runner",
    )
    inf_dir = Path("src/geofintrust/inference")
    for py_file in sorted(inf_dir.glob("*.py")):
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    for bad in forbidden:
                        assert alias.name != bad and not alias.name.startswith(bad + "."), (
                            f"Forbidden import {alias.name!r} in {py_file}"
                        )
            elif isinstance(node, ast.ImportFrom):
                mod = node.module or ""
                for bad in forbidden:
                    assert mod != bad and not mod.startswith(bad + "."), (
                        f"Forbidden from-import {mod!r} in {py_file}"
                    )

    # Fresh subprocess check: importing geofintrust.inference never pulls torch, numpy, pickle, or sqlalchemy
    proc = subprocess.run(
        [
            sys.executable,
            "-B",
            "-c",
            (
                "import sys, geofintrust.inference as inf; "
                "bad = [m for m in ('torch', 'numpy', 'pickle', 'sqlalchemy') if m in sys.modules]; "
                "assert not bad, f'Unexpected modules loaded: {bad}'; "
                "svc = inf.LocalInferenceService(fail_on_load_error=True); "
                "assert svc.health().status == 'ready'"
            ),
        ],
        env={"PYTHONPATH": "src"},
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr


def test_phase17_t08_corrupt_artifacts_schema_dependency_and_timeout_fail_closed(
    tmp_path: Path,
) -> None:
    """Acceptance Test T08: corrupt artifacts, schema/policy mismatches, missing deps, and timeouts fail closed."""
    vec = _sample_feature_vector()

    def _copy_bundle(name: str) -> Path:
        dst = tmp_path / name
        shutil.copytree(DEFAULT_FROZEN_BUNDLE_DIR, dst)
        return dst

    def _assert_unavailable(receipt: Any, expected_code: str) -> None:
        assert receipt.score_status == "unavailable"
        assert receipt.score_value is None
        assert receipt.triggered is None
        assert receipt.uncertainty is None
        assert receipt.recommended_action == "unavailable_fail_closed"
        assert receipt.failure_code == expected_code
        dec = receipt.to_decision_record(decision_id="DEC-T08", case_id="CASE-T08")
        assert dec.score_status == "unavailable"
        assert dec.score_value is None
        assert dec.decision == "unavailable"

    # 1. Corrupt manifest (1-byte tamper)
    b_manifest = _copy_bundle("corrupt_manifest")
    m_path = b_manifest / "frozen_lab_manifest.json"
    m_path.write_text(m_path.read_text(encoding="utf-8").replace("35.0", "36.0"), encoding="utf-8")
    svc_m = LocalInferenceService(b_manifest)
    assert svc_m.health().status == "unavailable"
    assert svc_m.health().failure_code == "CORRUPT_MANIFEST"
    _assert_unavailable(svc_m.score_feature_vector(vec), "CORRUPT_MANIFEST")

    # 2. Corrupt artifact (1-byte tamper)
    b_art = _copy_bundle("corrupt_artifact")
    a_path = b_art / "artifact.json"
    a_path.write_text(a_path.read_text(encoding="utf-8").replace("35.0", "99.0"), encoding="utf-8")
    svc_a = LocalInferenceService(b_art)
    assert svc_a.health().status == "unavailable"
    assert svc_a.health().failure_code == "CORRUPT_ARTIFACT"
    _assert_unavailable(svc_a.score_feature_vector(vec), "CORRUPT_ARTIFACT")

    # 3. Unexpected extra file in bundle directory
    b_extra = _copy_bundle("extra_file")
    (b_extra / "rogue.pkl").write_bytes(b"not allowed")
    svc_extra = LocalInferenceService(b_extra)
    assert svc_extra.health().failure_code == "UNEXPECTED_BUNDLE_FILE"
    _assert_unavailable(svc_extra.score_feature_vector(vec), "UNEXPECTED_BUNDLE_FILE")

    # 4. Symlinked artifact rejected
    b_sym = _copy_bundle("symlink_art")
    target_copy = tmp_path / "external_artifact.json"
    shutil.copy2(b_sym / "artifact.json", target_copy)
    (b_sym / "artifact.json").unlink()
    (b_sym / "artifact.json").symlink_to(target_copy)
    svc_sym = LocalInferenceService(b_sym)
    assert svc_sym.health().failure_code == "SYMLINK_REJECTED"
    _assert_unavailable(svc_sym.score_feature_vector(vec), "SYMLINK_REJECTED")

    # 5. Oversized artifact rejected
    svc_size = LocalInferenceService(
        DEFAULT_FROZEN_BUNDLE_DIR,
        limits=InferenceLimits(max_artifact_bytes=256),
    )
    assert svc_size.health().failure_code == "ARTIFACT_SIZE_LIMIT_EXCEEDED"
    _assert_unavailable(svc_size.score_feature_vector(vec), "ARTIFACT_SIZE_LIMIT_EXCEEDED")

    # 6. Duplicate JSON keys rejected
    b_dup = _copy_bundle("dup_json")
    (b_dup / "artifact.json").write_text('{"model_id": "A", "model_id": "B"}', encoding="utf-8")
    svc_dup = LocalInferenceService(b_dup)
    assert svc_dup.health().failure_code == "CORRUPT_ARTIFACT"
    _assert_unavailable(svc_dup.score_feature_vector(vec), "CORRUPT_ARTIFACT")

    # 7. Policy & geography dataset version mismatches refused
    svc_pol = LocalInferenceService(
        DEFAULT_FROZEN_BUNDLE_DIR,
        limits=InferenceLimits(expected_policy_version="OTHER-PAY@9"),
    )
    _assert_unavailable(svc_pol.score_feature_vector(vec), "POLICY_MISMATCH")

    svc_geo = LocalInferenceService(
        DEFAULT_FROZEN_BUNDLE_DIR,
        limits=InferenceLimits(expected_geography_dataset_version_id="GEO-OTHER@1"),
    )
    _assert_unavailable(svc_geo.score_feature_vector(vec), "GEOGRAPHY_VERSION_MISMATCH")

    # 8. Feature schema mismatch on incoming feature vector (T08)
    svc_ok = LocalInferenceService(DEFAULT_FROZEN_BUNDLE_DIR, fail_on_load_error=True)
    bad_schema_vec = _sample_feature_vector(feature_schema_version="feat-2.0")
    _assert_unavailable(svc_ok.score_feature_vector(bad_schema_vec), "SCHEMA_MISMATCH")

    # 9. Missing optional runtime dependency for a neural manifest (T08)
    b_neural = tmp_path / "neural_missing_dep"
    b_neural.mkdir()
    neural_art_bytes = json.dumps({"model_id": "NEURAL-CAUSAL-TCN-V1", "weights": []}).encode("utf-8")
    import hashlib

    art_sha = hashlib.sha256(neural_art_bytes).hexdigest()
    neural_manifest_draft = {
        "manifest_format": "geofintrust-lab-freeze-v1",
        "synthetic_lab_only": True,
        "candidate_model_id": "NEURAL-CAUSAL-TCN-V1",
        "implementation_revision": "13.1",
        "model_family": "neural",
        "feature_schema_version": "feat-1.0",
        "sequence_schema_version": "seq-1.0",
        "artifact_format": "geofintrust-safe-weights-v2",
        "artifact_sha256": art_sha,
        "preprocessing_version": "seq-1.0",
        "selected_parameters": {"sequence_length": 32},
        "selected_threshold": 0.5,
        "score_semantics": "uncalibrated_probability",
        "calibrator": None,
        "policy_version": "DEMO-PAY@1",
        "benchmark_protocol_id": "GFT-BENCH-P16-V1",
        "geography_dataset_version_id": "GEO-NRW-MS-DO@2026.12.30-r1",
        "confirmatory_dataset_ids": ["GFT-P16-C", "GFT-P16-D"],
    }
    m_sha = canonical_inference_sha256(neural_manifest_draft)
    neural_manifest_obj = VerifiedLabCandidateManifest.model_validate(
        {**neural_manifest_draft, "manifest_sha256": m_sha}
    )
    m_bytes = json.dumps(neural_manifest_obj.model_dump(mode="json"), sort_keys=True).encode("utf-8")
    (b_neural / "frozen_lab_manifest.json").write_bytes(m_bytes)
    (b_neural / "artifact.json").write_bytes(neural_art_bytes)
    prov_draft = {
        "provenance_format": "geofintrust-inference-bundle-v1",
        "synthetic_lab_only": True,
        "benchmark_protocol_id": "GFT-BENCH-P16-V1",
        "candidate_model_id": "NEURAL-CAUSAL-TCN-V1",
        "implementation_revision": "13.1",
        "manifest_file": "frozen_lab_manifest.json",
        "artifact_file": "artifact.json",
        "expected_manifest_sha256": m_sha,
        "expected_artifact_sha256": art_sha,
        "files": [
            {
                "filename": "frozen_lab_manifest.json",
                "size_bytes": len(m_bytes),
                "sha256": hashlib.sha256(m_bytes).hexdigest(),
            },
            {
                "filename": "artifact.json",
                "size_bytes": len(neural_art_bytes),
                "sha256": art_sha,
            },
        ],
    }
    prov_sha = canonical_inference_sha256(prov_draft)
    (b_neural / PROVENANCE_FILENAME).write_text(
        json.dumps({**prov_draft, "provenance_sha256": prov_sha}), encoding="utf-8"
    )
    svc_dep = LocalInferenceService(b_neural, dependency_probe=lambda _mod: False)
    assert svc_dep.health().failure_code == "MISSING_DEPENDENCY"
    _assert_unavailable(svc_dep.score_feature_vector(vec), "MISSING_DEPENDENCY")

    # 10. Deterministic inference timeout fails closed (T08)
    ticks = iter([0.0, 0.001, 10.0, 10.5, 10.6])
    svc_timeout = LocalInferenceService(
        DEFAULT_FROZEN_BUNDLE_DIR,
        limits=InferenceLimits(inference_timeout_ms=50.0),
        monotonic_provider=lambda: next(ticks),
        fail_on_load_error=True,
    )
    _assert_unavailable(svc_timeout.score_feature_vector(vec), "INFERENCE_TIMEOUT")

    # 11. Batch size cap enforced
    svc_cap = LocalInferenceService(
        DEFAULT_FROZEN_BUNDLE_DIR,
        limits=InferenceLimits(max_batch_size=1),
        fail_on_load_error=True,
    )
    with pytest.raises(InferenceProvenanceError) as exc_info:
        svc_cap.score_feature_batch([vec, vec])
    assert exc_info.value.failure_code == "LIMIT_EXCEEDED"

    with pytest.raises(InferenceProvenanceError, match="capacity"):
        svc_cap.score_events_offline([object(), object()], tenant_id=vec.tenant_id)

    # 12. F-01: Tampered feature vector / spoofed feature_sha256 fails closed
    tampered_vec = vec.model_copy(update={"implied_min_physical_speed_mps": 99.0})
    _assert_unavailable(svc_ok.score_feature_vector(tampered_vec), "CORRUPT_FEATURE_VECTOR")
    spoofed_vec = vec.model_copy(update={"feature_sha256": "f" * 64})
    _assert_unavailable(svc_ok.score_feature_vector(spoofed_vec), "CORRUPT_FEATURE_VECTOR")

    # 13. F-02: Non-finite NaN / Infinity rejected in feature vectors and bundle JSON
    with pytest.raises(ValueError):
        PointInTimeFeatureVector.model_validate(
            {**vec.model_dump(mode="python"), "amount_deviation_zscore": float("nan")}
        )
    nan_vec = vec.model_copy(update={"amount_deviation_zscore": float("nan")})
    _assert_unavailable(svc_ok.score_feature_vector(nan_vec), "CORRUPT_FEATURE_VECTOR")

    b_nan = _copy_bundle("nan_manifest")
    m_nan_path = b_nan / "frozen_lab_manifest.json"
    m_nan_path.write_text(
        m_nan_path.read_text(encoding="utf-8").replace("35.0", "NaN"), encoding="utf-8"
    )
    svc_nan = LocalInferenceService(b_nan)
    assert svc_nan.health().failure_code == "CORRUPT_MANIFEST"
    _assert_unavailable(svc_nan.score_feature_vector(vec), "CORRUPT_MANIFEST")

    # 14. F-03: Malformed selected_parameters does not crash service; rule manifest forbids calibrator/calibrated_probability
    b_bad_param = tmp_path / "bad_param_bundle"
    b_bad_param.mkdir()
    art_bytes = (DEFAULT_FROZEN_BUNDLE_DIR / "artifact.json").read_bytes()
    bad_m_dict = json.loads((DEFAULT_FROZEN_BUNDLE_DIR / "frozen_lab_manifest.json").read_text("utf-8"))
    bad_m_dict["selected_parameters"] = {"speed_threshold_mps": "not-a-float"}
    bad_m_dict.pop("manifest_sha256")
    bad_m_sha = canonical_inference_sha256(bad_m_dict)
    bad_m_dict["manifest_sha256"] = bad_m_sha
    bad_m_bytes = json.dumps(bad_m_dict, sort_keys=True).encode("utf-8")
    (b_bad_param / "frozen_lab_manifest.json").write_bytes(bad_m_bytes)
    (b_bad_param / "artifact.json").write_bytes(art_bytes)
    bp_prov = {
        "provenance_format": "geofintrust-inference-bundle-v1",
        "synthetic_lab_only": True,
        "benchmark_protocol_id": "GFT-BENCH-P16-V1",
        "candidate_model_id": "BASE-RULE-TRAVEL-V1",
        "implementation_revision": "12.1",
        "manifest_file": "frozen_lab_manifest.json",
        "artifact_file": "artifact.json",
        "expected_manifest_sha256": bad_m_sha,
        "expected_artifact_sha256": EXPECTED_PHASE16_ARTIFACT_SHA,
        "files": [
            {
                "filename": "frozen_lab_manifest.json",
                "size_bytes": len(bad_m_bytes),
                "sha256": hashlib.sha256(bad_m_bytes).hexdigest(),
            },
            {
                "filename": "artifact.json",
                "size_bytes": len(art_bytes),
                "sha256": hashlib.sha256(art_bytes).hexdigest(),
            },
        ],
    }
    bp_prov["provenance_sha256"] = canonical_inference_sha256(bp_prov)
    (b_bad_param / PROVENANCE_FILENAME).write_text(json.dumps(bp_prov), encoding="utf-8")
    svc_bad_param = LocalInferenceService(b_bad_param)
    assert svc_bad_param.health().status == "unavailable"
    assert svc_bad_param.health().failure_code == "CORRUPT_MANIFEST"

    # 15. F-04: Parent directory symlink rejected
    real_parent = tmp_path / "real_parent"
    real_parent.mkdir()
    shutil.copytree(DEFAULT_FROZEN_BUNDLE_DIR, real_parent / "bundle")
    link_parent = tmp_path / "link_parent"
    link_parent.symlink_to(real_parent)
    svc_parent_sym = LocalInferenceService(link_parent / "bundle")
    assert svc_parent_sym.health().failure_code == "SYMLINK_REJECTED"
    _assert_unavailable(svc_parent_sym.score_feature_vector(vec), "SYMLINK_REJECTED")

    # 16. F-05: Invalid degraded_reason rejected in direct Python call
    _assert_unavailable(
        svc_ok.score_feature_vector(vec, feed_degraded=True, degraded_reason="   "),
        "BOUNDARY_VIOLATION",
    )

    # 17. F-06: End-to-end extraction + scoring timeout enforced in score_event_with_history
    t_now = datetime(2026, 11, 5, 10, 0, 0, tzinfo=UTC)
    ev_t = ObservationRecord(
        event_id="EV-TIMEOUT-01",
        tenant_id="DEMO",
        source="obs_gateway",
        trace_id="TR-TO-01",
        subject_ref="SUBJ-TO",
        event_type="network.endpoint",
        endpoint_label="VPN-01",
        proxy_signal="possible",
        occurred_at=t_now,
        received_at=t_now,
        available_at=t_now,
    )
    e2e_ticks = iter([0.0, 0.001, 10.0, 10.5, 10.6])
    svc_e2e_to = LocalInferenceService(
        DEFAULT_FROZEN_BUNDLE_DIR,
        limits=InferenceLimits(inference_timeout_ms=50.0),
        monotonic_provider=lambda: next(e2e_ticks),
        fail_on_load_error=True,
    )
    _assert_unavailable(
        svc_e2e_to.score_event_with_history(ev_t, [ev_t], tenant_id="DEMO"),
        "INFERENCE_TIMEOUT",
    )

    # 18. F-07: score_event_online on unavailable service does not mutate online state; empty parity rejected
    r_unavail_online = svc_a.score_event_online(ev_t, tenant_id="DEMO")
    _assert_unavailable(r_unavail_online, "CORRUPT_ARTIFACT")
    assert svc_a._online_states == {}
    with pytest.raises(ValueError):
        verify_offline_online_parity(svc_ok, (), tenant_id="DEMO")


def test_phase17_degraded_state_and_t04_vpn_uncertainty_semantics() -> None:
    """Verify explicit degraded state, T04 non-fabrication on VPN, and high-risk rule explanation."""
    svc = LocalInferenceService(DEFAULT_FROZEN_BUNDLE_DIR, fail_on_load_error=True)

    # 1. T04: Known VPN / network-only observation never claims physical travel
    vpn_vec = _sample_feature_vector(
        physical_present=False,
        network_present=True,
        proxy_code="possible",
        implied_speed=None,
    )
    vpn_rec = svc.score_feature_vector(vpn_vec)
    assert vpn_rec.score_status == "available"
    assert vpn_rec.score_value == 0.0
    assert vpn_rec.triggered is False
    assert vpn_rec.recommended_action == "allow_advisory"
    assert "PHYS_IMPOSSIBLE_TRAVEL_SPEED" not in vpn_rec.reason_codes
    assert "LOCATION_NETWORK_ONLY_NO_PHYSICAL_CLAIM" in vpn_rec.reason_codes
    assert vpn_rec.uncertainty is not None
    assert vpn_rec.uncertainty.network_only_location is True
    assert vpn_rec.uncertainty.physical_location_established is False

    # 2. Explicit degraded state (e.g., stale verification completeness watermark)
    deg_rec = svc.score_feature_vector(
        vpn_vec,
        feed_degraded=True,
        degraded_reason="stale_verification_watermark",
    )
    assert deg_rec.score_status == "degraded"
    assert deg_rec.score_value is None
    assert deg_rec.triggered is None
    assert deg_rec.recommended_action == "review_advisory"
    assert "DEGRADED_STALE_VERIFICATION_WATERMARK" in deg_rec.reason_codes
    assert deg_rec.uncertainty is not None and deg_rec.uncertainty.uncertainty_score >= 0.75
    deg_dec = deg_rec.to_decision_record(decision_id="DEC-DEG", case_id="CASE-DEG")
    assert deg_dec.score_status == "degraded"
    assert deg_dec.score_value is None
    assert deg_dec.decision == "review"

    # 3. High-risk physical travel + new beneficiary transfer
    risk_vec = _sample_feature_vector(
        event_id="EV-RISK-01",
        physical_present=True,
        network_present=True,
        proxy_code="none",
        implied_speed=120.0,
        new_beneficiary=True,
        is_transfer=True,
        amount_minor=250_000,
    )
    risk_rec = svc.score_feature_vector(risk_vec)
    assert risk_rec.score_status == "available"
    assert risk_rec.score_value == 0.75
    assert risk_rec.triggered is True
    assert risk_rec.recommended_action == "review_advisory"
    assert "PHYS_IMPOSSIBLE_TRAVEL_SPEED" in risk_rec.reason_codes
    assert "NEW_BENEFICIARY_TRANSFER" in risk_rec.reason_codes
    risk_dec = risk_rec.to_decision_record(decision_id="DEC-RISK", case_id="CASE-RISK")
    assert risk_dec.score_status == "available"
    assert risk_dec.score_kind == "rule"
    assert risk_dec.score_value == 0.75
    assert risk_dec.decision == "review"


def test_phase17_offline_online_replay_parity_t06_and_cpu_benchmark() -> None:
    """Verify 0.0 offline/online parity, T06 future-invariance, boundary refusal, and CPU profiling."""
    geo = GeographyService(
        bundles=(load_verified_bundle(Path("data/reference/phase05_muenster_dortmund")),)
    )
    release = build_dataset_release(geo, DatasetReleaseConfig.from_preset("compact_ci"))
    events = tuple(release.observable_events)
    tenant_id = events[0].tenant_id

    svc = LocalInferenceService(DEFAULT_FROZEN_BUNDLE_DIR, fail_on_load_error=True)
    parity = verify_offline_online_parity(svc, events, tenant_id=tenant_id)
    assert svc._online_states == {}  # diagnostic replay must not populate serving histories
    assert parity.parity_passed is True
    assert parity.total_events == len(events)
    assert parity.total_events >= 1_000
    assert parity.max_abs_score_diff == 0.0
    assert parity.exact_feature_digest_matches == parity.total_events
    assert parity.exact_trigger_matches == parity.total_events
    assert parity.exact_reason_code_matches == parity.total_events
    assert parity.exact_prediction_digest_matches == parity.total_events

    # T06 future-event invariance through LocalInferenceService
    subj = events[0].subject_ref
    subj_events = sorted(
        [ev for ev in events if ev.subject_ref == subj],
        key=lambda e: (e.occurred_at, e.available_at, e.received_at, e.source, e.event_id),
    )
    target = subj_events[min(3, len(subj_events) - 1)]
    r_before = svc.score_event_with_history(target, subj_events, tenant_id=tenant_id)
    future_t = target.available_at + timedelta(hours=2)
    future_ev = TransferIntentEvent(
        event_id="EV-FUTURE-HIGH-RISK",
        tenant_id=tenant_id,
        source="payments_core",
        trace_id="TR-FUTURE-01",
        subject_ref=subj,
        session_ref="SESS-FUTURE-01",
        account_ref="ACC-FUT-01",
        beneficiary_ref="BEN-UNSEEN-99",
        amount_minor=950_000,
        currency="EUR",
        channel="web",
        idempotency_key="IDEMP-FUT-01",
        intent_ref="INT-FUT-01",
        intent_version=1,
        event_type="transfer.requested",
        expires_at=future_t + timedelta(minutes=15),
        occurred_at=future_t,
        received_at=future_t,
        available_at=future_t,
    )
    r_after = svc.score_event_with_history(
        target, (*subj_events, future_ev), tenant_id=tenant_id
    )
    assert r_before.score_status == "available" and r_after.score_status == "available"
    assert r_before.deterministic_prediction_sha256 == r_after.deterministic_prediction_sha256
    assert r_before.feature_sha256 == r_after.feature_sha256
    assert r_before.score_value == r_after.score_value

    # Cross-tenant & conflicting replay fail closed
    other_ev = AuthenticationEvent(
        event_id="EV-OTHER-TENANT",
        tenant_id="OTHER-TENANT",
        source="idp_core",
        trace_id="TR-OTHER-01",
        issuer="https://idp.synthetic.local/realms/other",
        subject_ref=subj,
        session_ref="SESS-OTHER",
        event_type="auth.login",
        verification_class="aal2",
        result="succeeded",
        occurred_at=target.occurred_at,
        received_at=target.received_at,
        available_at=target.available_at,
    )
    r_cross = svc.score_event_online(other_ev, tenant_id=tenant_id)
    assert r_cross.score_status == "unavailable"
    assert r_cross.failure_code == "BOUNDARY_VIOLATION"
    assert r_cross.event_id != other_ev.event_id
    assert r_cross.subject_ref is None and r_cross.trace_id is None
    assert r_cross.score_value is None

    # Conflicting replay on existing event_id
    first_obs = next(ev for ev in events if isinstance(ev, ObservationRecord))
    svc.reset_online_state(tenant_id)
    r_first = svc.score_event_online(first_obs, tenant_id=tenant_id)
    assert r_first.score_status == "available"
    conflicting = first_obs.model_copy(update={"endpoint_label": "TAMPERED-ENDPOINT"})
    r_conf = svc.score_event_online(conflicting, tenant_id=tenant_id)
    assert r_conf.score_status == "unavailable"
    assert r_conf.failure_code == "CONFLICTING_REPLAY"
    assert r_conf.score_value is None

    # CPU-only performance profiling
    extractor = PointInTimeFeatureExtractor()
    vecs = extractor.extract_offline_batch(events, tenant_id=tenant_id)
    perf = benchmark_local_inference(vecs, bundle_dir=DEFAULT_FROZEN_BUNDLE_DIR)
    assert perf.execution_mode == "cpu-only"
    assert perf.events_scored == len(vecs)
    assert perf.cold_start_ms >= 0.0
    assert perf.throughput_events_per_sec > 500.0
    assert perf.latency_p50_us <= 5_000.0
    assert perf.latency_p95_us >= perf.latency_p50_us
    assert perf.latency_p99_us >= perf.latency_p95_us
    assert perf.peak_traced_memory_mib >= 0.0


def test_phase17_local_http_worker_auth_tenant_and_fail_closed_503(tmp_path: Path) -> None:
    """Verify HTTP auth boundary, Cache-Control, direct parity, disabled docs, and 503 fail-closed."""
    now = datetime(2026, 11, 5, 10, 5, 0, tzinfo=UTC)
    authority = TenantContextAuthority(
        signing_key=b"synthetic-phase17-test-secret-0123456789",
        clock=lambda: now,
    )
    reader_tok = encode_execution_context(
        authority.issue(
            tenant_id="DEMO",
            principal_id="ANALYST-P17",
            role_scope="reader",
            purpose="phase17-http-inference",
        )
    )
    ingest_tok = encode_execution_context(
        authority.issue(
            tenant_id="DEMO",
            principal_id="SVC-INGEST",
            role_scope="ingest",
            purpose="phase17-wrong-role",
        )
    )
    other_tok = encode_execution_context(
        authority.issue(
            tenant_id="OTHER",
            principal_id="ANALYST-OTHER",
            role_scope="reader",
            purpose="phase17-other-tenant",
        )
    )

    svc = LocalInferenceService(DEFAULT_FROZEN_BUNDLE_DIR, fail_on_load_error=True)
    app = create_local_inference_app(svc, authority)
    vec = _sample_feature_vector(tenant_id="DEMO")
    req_body = {"feature_vector": vec.model_dump(mode="json"), "trace_id": "TR-P17-01"}

    # Disabled external interactive docs (and Cache-Control: no-store on all responses)
    st_docs, hdr_docs, _ = _asgi_request(app, "GET", "/docs")
    st_redoc, hdr_redoc, _ = _asgi_request(app, "GET", "/redoc")
    assert st_docs == 404 and st_redoc == 404
    assert hdr_docs.get("cache-control") == "no-store"
    assert hdr_redoc.get("cache-control") == "no-store"

    # Missing / wrong-role / cross-tenant rejections (401 precedes 422 on invalid body!)
    st_unauth, hdr_unauth, _ = _asgi_request(app, "GET", "/v1/inference/health")
    assert st_unauth == 401 and hdr_unauth.get("cache-control") == "no-store"
    st_unauth_bad, hdr_ub, _ = _asgi_request(
        app, "POST", "/v1/inference/score", json_body={"invalid": "payload"}
    )
    assert st_unauth_bad == 401 and hdr_ub.get("cache-control") == "no-store"
    st_forb, hdr_forb, _ = _asgi_request(
        app, "POST", "/v1/inference/score", headers={CONTEXT_HEADER: ingest_tok}, json_body=req_body
    )
    assert st_forb == 403 and hdr_forb.get("cache-control") == "no-store"
    st_cross, hdr_cross, _ = _asgi_request(
        app, "POST", "/v1/inference/score", headers={CONTEXT_HEADER: other_tok}, json_body=req_body
    )
    assert st_cross == 403 and hdr_cross.get("cache-control") == "no-store"

    # F-05 & F-02 HTTP rejections: secret-like/whitespace degraded_reason, feat-2.0, NaN -> 422 (never 500 or 200)
    for bad_payload in (
        {**req_body, "feed_degraded": True, "degraded_reason": "Bearer supersecret12345"},
        {**req_body, "feed_degraded": True, "degraded_reason": "   "},
        {"feature_vector": {**vec.model_dump(mode="json"), "feature_schema_version": "feat-2.0"}},
        {"feature_vector": {**vec.model_dump(mode="json"), "amount_deviation_zscore": float("nan")}},
    ):
        st_bad, hdr_bad, _ = _asgi_request(
            app, "POST", "/v1/inference/score", headers={CONTEXT_HEADER: reader_tok}, json_body=bad_payload
        )
        assert st_bad == 422 and hdr_bad.get("cache-control") == "no-store"

    # F-01 HTTP tampered feature_sha256 -> 503 unavailable_fail_closed
    tampered_body = {
        "feature_vector": {**vec.model_dump(mode="json"), "feature_sha256": "f" * 64}
    }
    st_tamp, hdr_tamp, body_tamp = _asgi_request(
        app, "POST", "/v1/inference/score", headers={CONTEXT_HEADER: reader_tok}, json_body=tampered_body
    )
    assert st_tamp == 503 and hdr_tamp.get("cache-control") == "no-store"
    tamp_json = json.loads(body_tamp.decode("utf-8"))
    assert tamp_json["failure_code"] == "CORRUPT_FEATURE_VECTOR"
    assert tamp_json["score_value"] is None

    # Enforce body limits after authentication and before parsing or scoring.
    for token, expected in ((None, 401), (reader_tok, 413)):
        code, headers, response = _asgi_request(
            app,
            "POST",
            "/v1/inference/score",
            headers={CONTEXT_HEADER: token} if token else {},
            json_body={"padding": "X" * 70_000},
        )
        assert code == expected and headers["cache-control"] == "no-store"
        assert b"padding" not in response

    # Authorized health & score with exact direct-service parity
    st_h, hdr_h, body_h = _asgi_request(
        app, "GET", "/v1/inference/health", headers={CONTEXT_HEADER: reader_tok}
    )
    assert st_h == 200
    assert hdr_h.get("cache-control") == "no-store"
    health_json = json.loads(body_h.decode("utf-8"))
    assert health_json["status"] == "ready"
    assert health_json["manifest_sha256"] == EXPECTED_PHASE16_MANIFEST_SHA

    st_s, hdr_s, body_s = _asgi_request(
        app, "POST", "/v1/inference/score", headers={CONTEXT_HEADER: reader_tok}, json_body=req_body
    )
    assert st_s == 200
    assert hdr_s.get("cache-control") == "no-store"
    http_receipt = json.loads(body_s.decode("utf-8"))
    direct_receipt = svc.score_feature_vector(vec, expected_tenant_id="DEMO", trace_id="TR-P17-01")
    assert http_receipt["deterministic_prediction_sha256"] == direct_receipt.deterministic_prediction_sha256
    assert http_receipt["score_value"] == direct_receipt.score_value
    assert http_receipt["reason_codes"] == list(direct_receipt.reason_codes)

    # Corrupt bundle returns HTTP 503 with explicit unavailable_fail_closed receipt (never 200 low-risk)
    bad_dir = tmp_path / "bad_http_bundle"
    shutil.copytree(DEFAULT_FROZEN_BUNDLE_DIR, bad_dir)
    art = bad_dir / "artifact.json"
    art.write_text(art.read_text(encoding="utf-8").replace("35.0", "88.0"), encoding="utf-8")
    bad_svc = LocalInferenceService(bad_dir)
    bad_app = create_local_inference_app(bad_svc, authority)

    st_bh, _, body_bh = _asgi_request(
        bad_app, "GET", "/v1/inference/health", headers={CONTEXT_HEADER: reader_tok}
    )
    assert st_bh == 503
    assert json.loads(body_bh.decode("utf-8"))["failure_code"] == "CORRUPT_ARTIFACT"

    st_bs, hdr_bs, body_bs = _asgi_request(
        bad_app, "POST", "/v1/inference/score", headers={CONTEXT_HEADER: reader_tok}, json_body=req_body
    )
    assert st_bs == 503
    assert hdr_bs.get("cache-control") == "no-store"
    bad_receipt = json.loads(body_bs.decode("utf-8"))
    assert bad_receipt["score_status"] == "unavailable"
    assert bad_receipt["score_value"] is None
    assert bad_receipt["recommended_action"] == "unavailable_fail_closed"
    assert bad_receipt["failure_code"] == "CORRUPT_ARTIFACT"


def test_phase17_rejects_resealed_bundle(tmp_path: Path) -> None:
    bundle = tmp_path / "resealed"
    shutil.copytree(DEFAULT_FROZEN_BUNDLE_DIR, bundle)
    manifest_path = bundle / "frozen_lab_manifest.json"
    provenance_path = bundle / "bundle_provenance.json"
    manifest = json.loads(manifest_path.read_bytes())
    manifest.pop("manifest_sha256")
    manifest["benchmark_protocol_id"] = "SYNTHETIC-OTHER"
    manifest["manifest_sha256"] = canonical_inference_sha256(manifest)
    payload = json.dumps(manifest, sort_keys=True).encode()
    manifest_path.write_bytes(payload)
    provenance = json.loads(provenance_path.read_bytes())
    provenance.pop("provenance_sha256")
    provenance["expected_manifest_sha256"] = manifest["manifest_sha256"]
    provenance["benchmark_protocol_id"] = manifest["benchmark_protocol_id"]
    for entry in provenance["files"]:
        if entry["filename"] == manifest_path.name:
            entry.update(size_bytes=len(payload), sha256=hashlib.sha256(payload).hexdigest())
    provenance["provenance_sha256"] = canonical_inference_sha256(provenance)
    provenance_path.write_text(json.dumps(provenance), encoding="utf-8")
    assert LocalInferenceService(bundle).health().failure_code == "PROVENANCE_MISMATCH"


def test_phase17_rejects_impossible_inputs_and_isolates_runtime() -> None:
    service = LocalInferenceService(fail_on_load_error=True)
    vec = _sample_feature_vector()
    for change in (
        {"decision_at": vec.occurred_at},
        {"implied_min_physical_speed_mps": 120.0, "physical_position_present": False},
    ):
        candidate = vec.model_copy(update=change)
        resealed = candidate.model_copy(update={"feature_sha256": candidate.compute_feature_sha256()})
        receipt = service.score_feature_vector(resealed)
        assert receipt.score_status == "unavailable"
        assert receipt.score_value is None

    snapshot = service.loaded_artifact
    assert snapshot is not None and snapshot.rule_scorer is not None
    snapshot.rule_scorer.speed_threshold_mps = 999.0
    risk = _sample_feature_vector(physical_present=True, implied_speed=120.0)
    receipt = service.score_feature_vector(risk)
    assert receipt.triggered is True
    payload = receipt.model_dump(mode="python")
    with pytest.raises(ValueError, match="triggered prediction"):
        type(receipt).model_validate({**payload, "recommended_action": "allow_advisory"})
    with pytest.raises(ValueError, match="Trigger"):
        type(receipt).model_validate({**payload, "triggered": False})


def test_phase17_scoring_drift_and_late_receipt_fail_closed(monkeypatch: pytest.MonkeyPatch) -> None:
    import importlib

    module = importlib.import_module(LocalInferenceService.__module__)
    vec = _sample_feature_vector()
    service = LocalInferenceService(fail_on_load_error=True)
    with monkeypatch.context() as patch:
        def drift(*_args: Any) -> None:
            raise RuntimeError("explanation drift")

        patch.setattr(module, "score_and_explain_rule_vector", drift)
        error = service.score_feature_vector(vec)
        assert error.failure_code == "CORRUPT_ARTIFACT"
        assert service.health().status == "unavailable"
        assert error.score_value is None

    # Time spent generating the receipt must count against the budget.
    elapsed = 0.0

    def slow_clock() -> datetime:
        nonlocal elapsed
        elapsed += 1.0
        return datetime.now(UTC)

    service = LocalInferenceService(
        monotonic_provider=lambda: elapsed, now_provider=slow_clock, fail_on_load_error=True
    )
    for degraded in (False, True):
        error = service.score_feature_vector(vec, feed_degraded=degraded)
        assert error.failure_code == "INFERENCE_TIMEOUT"
        assert error.score_value is None


def test_phase17_bundle_export_and_malformed_inputs(tmp_path: Path) -> None:
    from importlib import import_module

    loader = import_module(load_verified_inference_bundle.__module__)
    loaded = load_verified_inference_bundle()
    out = tmp_path / "export"
    loader.write_frozen_rule_bundle(out, loaded.manifest)
    assert load_verified_inference_bundle(out).verification.verified
    with pytest.raises(ValueError, match="empty"):
        loader.write_frozen_rule_bundle(out, loaded.manifest)

    path = out / "artifact.json"
    path.write_text("[" * 1500 + "]" * 1500, encoding="utf-8")
    assert LocalInferenceService(out).health().failure_code == "CORRUPT_ARTIFACT"
    path.unlink()
    path.mkdir()
    assert LocalInferenceService(out).health().failure_code == "CORRUPT_ARTIFACT"
