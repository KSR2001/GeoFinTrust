"""Provenance-checked artifact loader and deterministic rule scorer (Phase 17 / T08).

SECURITY BOUNDARY:
- Never executes pickle, torch.load, or arbitrary serialized code.
- Rejects symlinks, unexpected directory entries, oversized files, duplicate JSON keys,
  digest mismatches, schema/policy/geography mismatches, and non-synthetic artifacts.
- Fails closed with an explicit ``InferenceFailureCode`` when any optional runtime dependency
  required by a future manifest is absent.
"""

from __future__ import annotations

import errno
import hashlib
import importlib.util
import json
import os
import stat
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from geofintrust.benchmarks.baselines import (
    RULE_BASELINE_MODEL_ID,
    DeterministicTravelRuleBaseline,
)
from geofintrust.features.models import PointInTimeFeatureVector
from geofintrust.inference.models import (
    BundleFileEntry,
    DeterministicRuleArtifact,
    InferenceBundleProvenance,
    InferenceFailureCode,
    InferenceLimits,
    InferenceUncertaintySummary,
    ProvenanceVerificationResult,
    VerifiedLabCandidateManifest,
    canonical_inference_sha256,
)

DEFAULT_FROZEN_BUNDLE_DIR = (
    Path(__file__).resolve().parents[3] / "data" / "reference" / "phase17_lab_candidate"
)
PROVENANCE_FILENAME = "bundle_provenance.json"
# The approval anchor must be outside the directory supplied by the caller.
# A different freeze requires a reviewed change and another parity run.
_PHASE16_MANIFEST_SHA256 = "8e5edf3cbdf9165c3068a01775b86f194069b50f41f3ab9a7e9af982e8c8435e"
_PHASE17_PROVENANCE_SHA256 = "ce5f81b00c5749b30b8cc7a65c7eef8d91f1339367e9f956cb43ddf7e2a45fd7"


class InferenceProvenanceError(ValueError):
    """Fail-closed provenance, integrity, schema, or dependency error."""

    def __init__(self, failure_code: InferenceFailureCode, detail: str) -> None:
        super().__init__(detail)
        self.failure_code = failure_code
        self.detail = detail


def _reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key, val in pairs:
        if key in out:
            raise ValueError(f"Duplicate JSON key detected: {key!r}")
        out[key] = val
    return out


def _reject_non_finite_json(token: str) -> Any:
    raise ValueError(f"Non-finite JSON constant rejected: {token!r}")


def _read_bounded_json(
    path: Path,
    *,
    max_bytes: int,
    corrupt_code: InferenceFailureCode,
) -> tuple[dict[str, Any], bytes, str]:
    """Atomically open a regular non-symlink JSON file within size limits and return (obj, raw, sha256)."""
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    try:
        fd = os.open(path, flags)
    except OSError as exc:
        if exc.errno in (errno.ELOOP, getattr(errno, "EMLINK", -1)):
            raise InferenceProvenanceError(
                "SYMLINK_REJECTED", f"Symlink rejected: {path.name}"
            ) from exc
        raise InferenceProvenanceError(
            corrupt_code, f"Unable to open required bundle file {path.name}: {exc.strerror}"
        ) from exc

    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            raise InferenceProvenanceError(
                corrupt_code, f"Bundle entry is not a regular file: {path.name}"
            )
        if st.st_size <= 0 or st.st_size > max_bytes:
            raise InferenceProvenanceError(
                "ARTIFACT_SIZE_LIMIT_EXCEEDED",
                f"File {path.name} size {st.st_size} exceeds allowed bounds (1..{max_bytes} bytes)",
            )
        chunks: list[bytes] = []
        total = 0
        while True:
            chunk = os.read(fd, min(65_536, max_bytes - total + 1))
            if not chunk:
                break
            total += len(chunk)
            if total > max_bytes:
                raise InferenceProvenanceError(
                    "ARTIFACT_SIZE_LIMIT_EXCEEDED",
                    f"File {path.name} read length exceeded allowed bounds ({max_bytes} bytes)",
                )
            chunks.append(chunk)
        raw = b"".join(chunks)
    finally:
        os.close(fd)

    if len(raw) == 0 or len(raw) > max_bytes:
        raise InferenceProvenanceError(
            "ARTIFACT_SIZE_LIMIT_EXCEEDED",
            f"File {path.name} read length out of bounds (1..{max_bytes} bytes)",
        )
    digest = hashlib.sha256(raw).hexdigest()
    try:
        parsed = json.loads(
            raw.decode("utf-8"),
            object_pairs_hook=_reject_duplicate_keys,
            parse_constant=_reject_non_finite_json,
        )
    except (ValueError, RecursionError) as exc:
        raise InferenceProvenanceError(corrupt_code, "Bundle entry failed strict JSON validation") from exc
    if not isinstance(parsed, dict):
        raise InferenceProvenanceError(corrupt_code, f"Expected JSON object in {path.name}")
    return parsed, raw, digest


def _check_directory_no_symlinks(bundle_dir: Path) -> None:
    abs_dir = bundle_dir if bundle_dir.is_absolute() else (Path.cwd() / bundle_dir)
    # Reject symlinks anywhere along the bundle path (including parent components)
    for ancestor in (abs_dir, *abs_dir.parents):
        if ancestor.is_symlink():
            raise InferenceProvenanceError(
                "SYMLINK_REJECTED", "Symlink component rejected in bundle path"
            )
    if not abs_dir.is_dir():
        raise InferenceProvenanceError("PROVENANCE_MISMATCH", "Bundle directory does not exist")
    for index, entry in enumerate(abs_dir.iterdir()):
        if index >= 3:
            raise InferenceProvenanceError("UNEXPECTED_BUNDLE_FILE", "Bundle inventory exceeds three entries")
        if entry.is_symlink():
            raise InferenceProvenanceError(
                "SYMLINK_REJECTED", "Symlink entry rejected in bundle"
            )


def _default_dependency_available(module_name: str) -> bool:
    return importlib.util.find_spec(module_name) is not None


@dataclass(frozen=True)
class LoadedInferenceArtifact:
    """Verified, immutable in-memory inference bundle ready for CPU scoring."""

    bundle_name: str
    provenance: InferenceBundleProvenance
    manifest: VerifiedLabCandidateManifest
    rule_artifact: DeterministicRuleArtifact | None
    rule_scorer: DeterministicTravelRuleBaseline | None
    verification: ProvenanceVerificationResult


def load_verified_inference_bundle(
    bundle_dir: Path = DEFAULT_FROZEN_BUNDLE_DIR,
    *,
    limits: InferenceLimits | None = None,
    dependency_probe: Callable[[str], bool] = _default_dependency_available,
) -> LoadedInferenceArtifact:
    """Load and cryptographically verify a frozen Phase 16 -> Phase 17 inference bundle.

    Raises ``InferenceProvenanceError`` with an explicit ``InferenceFailureCode`` on any defect.
    """
    try:
        return _load_bundle(bundle_dir, limits or InferenceLimits(), dependency_probe)
    except InferenceProvenanceError:
        raise
    except (OSError, OverflowError, RecursionError, UnicodeError) as exc:
        raise InferenceProvenanceError(
            "PROVENANCE_MISMATCH", "Bundle could not be read or verified safely"
        ) from exc


def _load_bundle(
    bundle_dir: Path,
    eff_limits: InferenceLimits,
    dependency_probe: Callable[[str], bool],
) -> LoadedInferenceArtifact:
    _check_directory_no_symlinks(bundle_dir)

    prov_path = bundle_dir / PROVENANCE_FILENAME
    prov_dict, _, _ = _read_bounded_json(
        prov_path, max_bytes=eff_limits.max_artifact_bytes, corrupt_code="PROVENANCE_MISMATCH"
    )
    try:
        provenance = InferenceBundleProvenance.model_validate(prov_dict)
        provenance.verify_integrity()
    except Exception as exc:
        raise InferenceProvenanceError(
            "PROVENANCE_MISMATCH", "Bundle provenance failed validation"
        ) from exc

    # Reject any unexpected or extra file inside the verified bundle directory
    expected_files = {PROVENANCE_FILENAME, "frozen_lab_manifest.json", "artifact.json"}
    if (
        provenance.manifest_file != "frozen_lab_manifest.json"
        or provenance.artifact_file != "artifact.json"
        or {f.filename for f in provenance.files} != expected_files - {PROVENANCE_FILENAME}
        or {p.name for p in bundle_dir.iterdir()} != expected_files
    ):
        raise InferenceProvenanceError(
            "UNEXPECTED_BUNDLE_FILE", "Bundle inventory differs from the frozen lab release"
        )

    # Verify exact byte size & file SHA-256 of every pinned file
    file_hashes: dict[str, str] = {}
    parsed_files: dict[str, dict[str, Any]] = {}
    for entry in provenance.files:
        corrupt_code: InferenceFailureCode = (
            "CORRUPT_MANIFEST" if entry.filename == provenance.manifest_file else "CORRUPT_ARTIFACT"
        )
        obj, raw, f_sha = _read_bounded_json(
            bundle_dir / entry.filename,
            max_bytes=eff_limits.max_artifact_bytes,
            corrupt_code=corrupt_code,
        )
        if len(raw) != entry.size_bytes or f_sha != entry.sha256:
            raise InferenceProvenanceError(
                corrupt_code,
                f"File digest or size mismatch for {entry.filename}",
            )
        file_hashes[entry.filename] = f_sha
        parsed_files[entry.filename] = obj

    # Validate FrozenLabCandidateManifest
    manifest_raw = parsed_files[provenance.manifest_file]
    if eff_limits.require_synthetic_lab_only and manifest_raw.get("synthetic_lab_only") is not True:
        raise InferenceProvenanceError(
            "NON_SYNTHETIC_REJECTED", "Inference worker only admits synthetic_lab_only=True bundles"
        )
    try:
        manifest = VerifiedLabCandidateManifest.model_validate(manifest_raw)
        manifest.verify_integrity()
    except Exception as exc:
        raise InferenceProvenanceError(
            "CORRUPT_MANIFEST", "Frozen lab manifest verification failed validation"
        ) from exc

    if manifest.manifest_sha256 != provenance.expected_manifest_sha256:
        raise InferenceProvenanceError(
            "CORRUPT_MANIFEST", "Manifest digest does not match bundle provenance"
        )
    if manifest.artifact_sha256 != provenance.expected_artifact_sha256:
        raise InferenceProvenanceError(
            "CORRUPT_ARTIFACT", "Manifest artifact_sha256 does not match bundle provenance"
        )
    if (
        manifest.candidate_model_id != provenance.candidate_model_id
        or manifest.implementation_revision != provenance.implementation_revision
    ):
        raise InferenceProvenanceError(
            "PROVENANCE_MISMATCH", "Manifest model identity disagrees with bundle provenance"
        )

    # Check schema, policy, and geography dataset compatibility before loading scorer
    if manifest.feature_schema_version != eff_limits.expected_feature_schema_version:
        raise InferenceProvenanceError(
            "SCHEMA_MISMATCH",
            f"Manifest feature schema {manifest.feature_schema_version!r} != "
            f"expected {eff_limits.expected_feature_schema_version!r}",
        )
    if manifest.policy_version != eff_limits.expected_policy_version:
        raise InferenceProvenanceError(
            "POLICY_MISMATCH",
            f"Manifest policy {manifest.policy_version!r} != "
            f"expected {eff_limits.expected_policy_version!r}",
        )
    if manifest.geography_dataset_version_id != eff_limits.expected_geography_dataset_version_id:
        raise InferenceProvenanceError(
            "GEOGRAPHY_VERSION_MISMATCH",
            f"Manifest geography dataset {manifest.geography_dataset_version_id!r} != "
            f"expected {eff_limits.expected_geography_dataset_version_id!r}",
        )

    # Load model-family artifact with explicit optional-dependency guard
    artifact_raw = parsed_files[provenance.artifact_file]
    if manifest.model_family == "neural":
        # Future post-Phase-32 neural candidate support requires optional CPU PyTorch runtime
        if not dependency_probe("torch") or not dependency_probe("numpy"):
            raise InferenceProvenanceError(
                "MISSING_DEPENDENCY",
                "Neural manifest requires optional CPU research runtime (torch/numpy unavailable)",
            )
        raise InferenceProvenanceError(
            "MISSING_DEPENDENCY",
            "No neural candidate is promoted in Phase 16; neural serving requires post-Phase-32 promotion",
        )

    if (
        manifest.model_family != "rule"
        or manifest.candidate_model_id != RULE_BASELINE_MODEL_ID
        or manifest.artifact_format != "deterministic-rule-v12.1"
    ):
        raise InferenceProvenanceError(
            "CORRUPT_ARTIFACT",
            f"Unsupported model family/format ({manifest.model_family}/{manifest.artifact_format})",
        )
    if manifest.score_semantics != "rule_severity" or manifest.calibrator is not None:
        raise InferenceProvenanceError(
            "CORRUPT_MANIFEST",
            "Deterministic rule bundle requires score_semantics='rule_severity' and calibrator=None",
        )
    raw_speed_param = manifest.selected_parameters.get("speed_threshold_mps")
    if (
        isinstance(raw_speed_param, bool)
        or not isinstance(raw_speed_param, (int, float))
        or not 0 < raw_speed_param <= 1_000
    ):
        raise InferenceProvenanceError(
            "CORRUPT_MANIFEST",
            "Manifest selected_parameters.speed_threshold_mps must be a finite numeric value",
        )
    manifest_speed_mps = float(raw_speed_param)

    try:
        rule_artifact = DeterministicRuleArtifact.model_validate(artifact_raw)
        rule_artifact.verify_integrity()
    except Exception as exc:
        raise InferenceProvenanceError(
            "CORRUPT_ARTIFACT", "Rule artifact validation failed validation"
        ) from exc

    if rule_artifact.artifact_sha256 != manifest.artifact_sha256:
        raise InferenceProvenanceError(
            "CORRUPT_ARTIFACT", "Rule artifact digest does not match frozen manifest"
        )
    if (
        rule_artifact.model_id != manifest.candidate_model_id
        or rule_artifact.revision != manifest.implementation_revision
        or rule_artifact.threshold != manifest.selected_threshold
        or rule_artifact.speed_threshold_mps != manifest_speed_mps
    ):
        raise InferenceProvenanceError(
            "CORRUPT_ARTIFACT", "Rule artifact parameters disagree with frozen manifest"
        )

    scorer = DeterministicTravelRuleBaseline(speed_threshold_mps=rule_artifact.speed_threshold_mps)
    scorer.threshold = rule_artifact.threshold
    if scorer.artifact_sha256() != manifest.artifact_sha256:
        raise InferenceProvenanceError(
            "CORRUPT_ARTIFACT", "Reconstructed rule scorer digest disagrees with frozen manifest"
        )

    if (
        manifest.manifest_sha256 != _PHASE16_MANIFEST_SHA256
        or provenance.provenance_sha256 != _PHASE17_PROVENANCE_SHA256
    ):
        raise InferenceProvenanceError(
            "PROVENANCE_MISMATCH", "Bundle does not match the approved Phase 16 freeze"
        )

    verification = ProvenanceVerificationResult(
        verified=True,
        bundle_name=bundle_dir.name,
        candidate_model_id=manifest.candidate_model_id,
        implementation_revision=manifest.implementation_revision,
        model_family=manifest.model_family,
        feature_schema_version=manifest.feature_schema_version,
        policy_version=manifest.policy_version,
        geography_dataset_version_id=manifest.geography_dataset_version_id,
        score_semantics=manifest.score_semantics,
        manifest_sha256=manifest.manifest_sha256,
        artifact_sha256=manifest.artifact_sha256,
        synthetic_lab_only=True,
    )
    return LoadedInferenceArtifact(
        bundle_name=bundle_dir.name,
        provenance=provenance,
        manifest=manifest,
        rule_artifact=rule_artifact,
        rule_scorer=scorer,
        verification=verification,
    )


def compute_observable_uncertainty(vec: PointInTimeFeatureVector) -> InferenceUncertaintySummary:
    """Compute bounded observable input-uncertainty summary without fabricating location claims."""
    missing = 0
    notes: list[str] = []

    if not vec.observed_device_present:
        missing += 1
        notes.append("observed_device_absent")
    if not vec.physical_position_present:
        missing += 1
        notes.append("physical_position_absent")
    if not vec.network_endpoint_present:
        missing += 1
        notes.append("network_endpoint_absent")
    if vec.is_transfer_event and vec.amount_minor is None:
        missing += 1
        notes.append("transfer_amount_absent")

    network_only = vec.network_endpoint_present and not vec.physical_position_present
    if network_only:
        notes.append("network_endpoint_is_not_physical_presence")
    if vec.proxy_signal_code in ("possible", "confirmed"):
        notes.append(f"proxy_signal_{vec.proxy_signal_code}")
    if vec.is_cold_start:
        notes.append("cold_start_low_history")
    phys_suppressed = vec.implied_min_physical_speed_mps is None
    if phys_suppressed and vec.physical_speed_suppression_reason:
        notes.append(f"speed_suppressed:{vec.physical_speed_suppression_reason}")

    # Deterministic bounded [0, 1] input-uncertainty index reflecting missing/coarse/proxy context
    u = 0.05
    if not vec.physical_position_present:
        u += 0.25
    elif vec.physical_confidence is not None and vec.physical_confidence < 0.80:
        u += 0.20
    if vec.physical_precision_meters is not None and vec.physical_precision_meters > 250.0:
        u += 0.10
    if network_only:
        u += 0.15
    if vec.proxy_signal_code == "possible":
        u += 0.15
    elif vec.proxy_signal_code == "confirmed":
        u += 0.20
    if not vec.observed_device_present:
        u += 0.15
    if vec.is_cold_start:
        u += 0.15
    u = round(min(1.0, max(0.0, u)), 6)

    return InferenceUncertaintySummary(
        uncertainty_score=u,
        location_source_kind=vec.location_source_kind,
        physical_location_established=vec.physical_position_present,
        network_only_location=network_only,
        proxy_signal_code=vec.proxy_signal_code,
        is_cold_start=vec.is_cold_start,
        missing_signal_count=missing,
        physical_speed_suppressed=phys_suppressed,
        physical_speed_suppression_reason=vec.physical_speed_suppression_reason,
        data_quality_notes=tuple(notes),
    )


def score_and_explain_rule_vector(
    scorer: DeterministicTravelRuleBaseline,
    vec: PointInTimeFeatureVector,
) -> tuple[float, tuple[str, ...]]:
    """Score one feature vector using the frozen rule and return auditable reason codes.

    Verifies exact numerical parity with ``DeterministicTravelRuleBaseline.score_one(vec)``.
    """
    reasons: list[str] = []
    acc = 0.0

    # ADR-13 / T04: physical travel speed ONLY fires on valid physical estimates
    if (
        vec.implied_min_physical_speed_mps is not None
        and vec.implied_min_physical_speed_mps > scorer.speed_threshold_mps
    ):
        acc += 0.55
        reasons.append("PHYS_IMPOSSIBLE_TRAVEL_SPEED")

    if vec.prior_recovery_event_count_24h > 0:
        acc += 0.30
        reasons.append("PRIOR_ACCOUNT_RECOVERY_24H")
    if vec.device_seen_before is False and not vec.is_cold_start:
        acc += 0.25
        reasons.append("UNSEEN_DEVICE_WARM_ACCOUNT")
    if vec.device_changed_from_prev_event is True and vec.auth_mfa_fresh is False:
        acc += 0.15
        reasons.append("DEVICE_CHANGE_WITHOUT_FRESH_MFA")
    if vec.prior_failed_auth_count_1h >= 2:
        acc += 0.20
        reasons.append("REPEATED_FAILED_AUTH_1H")

    if vec.new_beneficiary_flag is True:
        acc += 0.20
        reasons.append("NEW_BENEFICIARY_TRANSFER")
        if vec.device_seen_before is False or vec.prior_recovery_event_count_24h > 0:
            acc += 0.20
            reasons.append("NEW_BENEFICIARY_WITH_NEW_DEVICE_OR_RECOVERY")
    if vec.prior_distinct_intents_10m >= 2:
        acc += 0.30
        reasons.append("MULTI_TRANSFER_INTENT_BURST_10M")
    if (
        vec.amount_deviation_zscore is not None and vec.amount_deviation_zscore >= 3.0
    ) or (
        vec.amount_ratio_to_prior_mean is not None and vec.amount_ratio_to_prior_mean >= 3.5
    ):
        acc += 0.20
        reasons.append("HIGH_AMOUNT_DEVIATION")

    if (
        vec.proxy_signal_code == "confirmed"
        and vec.network_endpoint_seen_before is False
        and vec.new_beneficiary_flag is True
    ):
        acc += 0.10
        reasons.append("CONFIRMED_PROXY_UNSEEN_ENDPOINT_NEW_PAYEE")

    explained_score = round(min(1.0, acc), 6)
    canonical_score = scorer.score_one(vec)
    if explained_score != canonical_score:
        raise RuntimeError(
            f"Rule explanation parity drift detected ({explained_score} != {canonical_score})"
        )

    # Explicit uncertainty/context reason codes (never fabricate physical travel)
    if vec.network_endpoint_present and not vec.physical_position_present:
        reasons.append("LOCATION_NETWORK_ONLY_NO_PHYSICAL_CLAIM")
    elif not vec.physical_position_present:
        reasons.append("PHYSICAL_LOCATION_ABSENT")
    if vec.is_cold_start:
        reasons.append("COLD_START_LOW_HISTORY")
    if not reasons:
        reasons.append("NO_RISK_SIGNALS_OBSERVED")

    return canonical_score, tuple(dict.fromkeys(reasons))


def write_frozen_rule_bundle(
    output_dir: Path,
    manifest: VerifiedLabCandidateManifest | Any,
) -> InferenceBundleProvenance:
    """Write a provenance-pinned pure-JSON Phase 17 reference bundle for a frozen rule manifest."""
    verified_manifest = (
        manifest
        if isinstance(manifest, VerifiedLabCandidateManifest)
        else VerifiedLabCandidateManifest.model_validate(manifest.model_dump(mode="json"))
    )
    verified_manifest.verify_integrity()
    if (
        verified_manifest.model_family != "rule"
        or verified_manifest.candidate_model_id != RULE_BASELINE_MODEL_ID
    ):
        raise ValueError("write_frozen_rule_bundle supports deterministic BASE-RULE-TRAVEL-V1 only")

    if verified_manifest.manifest_sha256 != _PHASE16_MANIFEST_SHA256:
        raise ValueError("Bundle export requires the approved Phase 16 freeze")
    output_dir.mkdir(parents=True, exist_ok=True)
    _check_directory_no_symlinks(output_dir)
    if any(output_dir.iterdir()):
        raise ValueError("Bundle export requires an empty destination")
    speed_mps = float(verified_manifest.selected_parameters["speed_threshold_mps"])
    artifact = DeterministicRuleArtifact(
        model_id=verified_manifest.candidate_model_id,
        revision=verified_manifest.implementation_revision,
        feature_schema_version="feat-1.0",
        speed_threshold_mps=speed_mps,
        threshold=verified_manifest.selected_threshold,
        artifact_sha256=verified_manifest.artifact_sha256,
    )
    artifact.verify_integrity()

    manifest_bytes = (
        json.dumps(verified_manifest.model_dump(mode="json"), indent=2, sort_keys=True) + "\n"
    ).encode("utf-8")
    artifact_bytes = (
        json.dumps(artifact.model_dump(mode="json"), indent=2, sort_keys=True) + "\n"
    ).encode("utf-8")

    manifest_path = output_dir / "frozen_lab_manifest.json"
    artifact_path = output_dir / "artifact.json"

    entries = (
        BundleFileEntry(
            filename="frozen_lab_manifest.json",
            size_bytes=len(manifest_bytes),
            sha256=hashlib.sha256(manifest_bytes).hexdigest(),
        ),
        BundleFileEntry(
            filename="artifact.json",
            size_bytes=len(artifact_bytes),
            sha256=hashlib.sha256(artifact_bytes).hexdigest(),
        ),
    )
    draft = InferenceBundleProvenance(
        benchmark_protocol_id=verified_manifest.benchmark_protocol_id,
        candidate_model_id=verified_manifest.candidate_model_id,
        implementation_revision=verified_manifest.implementation_revision,
        expected_manifest_sha256=verified_manifest.manifest_sha256,
        expected_artifact_sha256=verified_manifest.artifact_sha256,
        files=entries,
        provenance_sha256="0" * 64,
    )
    prov_sha = canonical_inference_sha256(draft.model_dump(mode="json", exclude={"provenance_sha256"}))
    if prov_sha != _PHASE17_PROVENANCE_SHA256:
        raise ValueError("Serialized bytes differ from the approved lab bundle")
    provenance = draft.model_copy(update={"provenance_sha256": prov_sha})
    prov_bytes = (
        json.dumps(provenance.model_dump(mode="json"), indent=2, sort_keys=True) + "\n"
    ).encode("utf-8")
    # Create exclusively and publish the inventory last so partial exports fail closed.
    for path, data in (
        (manifest_path, manifest_bytes),
        (artifact_path, artifact_bytes),
        (output_dir / PROVENANCE_FILENAME, prov_bytes),
    ):
        with path.open("xb") as stream:
            stream.write(data)
    return provenance


__all__ = [
    "DEFAULT_FROZEN_BUNDLE_DIR",
    "PROVENANCE_FILENAME",
    "InferenceProvenanceError",
    "LoadedInferenceArtifact",
    "compute_observable_uncertainty",
    "load_verified_inference_bundle",
    "score_and_explain_rule_vector",
    "write_frozen_rule_bundle",
]
