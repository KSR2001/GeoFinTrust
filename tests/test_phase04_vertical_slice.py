"""Phase 04 unit, contract-freeze, security and live PostGIS HTTP/CLI vertical-slice tests."""

from __future__ import annotations

import ast
import copy
import inspect
import io
import json
import os
import secrets
import shutil
import socket
import subprocess
import sys
import threading
import time
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
import requests
import uvicorn
from alembic import command
from alembic.config import Config
from pydantic import ValidationError
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import OperationalError

from geofintrust.cases import (
    CaseObservationsSummary,
    CaseReadService,
    CaseResponse,
    CaseTraceBinding,
    CaseTraceRegistry,
    CompletenessConfirmationInput,
    EvidenceIntegrityError,
    VerticalSlicePipeline,
    evaluate_deterministic_case,
    validate_case_response_evidence,
)
from geofintrust.contracts import IngestionContext, ingest_record
from geofintrust.integrations import CONTEXT_HEADER, create_read_only_app
from geofintrust.operator_cli import run_cli
from geofintrust.storage import (
    ReaderRepository,
    SourceCompletenessSnapshot,
    StorageRepository,
    TenantContextAuthority,
    UnauthorizedContextError,
    apply_role_grants,
    canonical_payload_sha256,
    decode_execution_context,
    encode_execution_context,
    provision_scoped_roles,
)

ROOT = Path(__file__).resolve().parents[1]
SLICE_FIXTURE_PATH = ROOT / "tests" / "fixtures" / "phase04_vertical_slice.json"
PHASE02_FIXTURE_PATH = ROOT / "tests" / "fixtures" / "v1_login_transfer.json"
SNAP1_EXPECTED_PATH = ROOT / "tests" / "fixtures" / "phase04_case_gf017_snap1_expected.json"
SNAP2_EXPECTED_PATH = ROOT / "tests" / "fixtures" / "phase04_case_gf017_snap2_expected.json"
POSTGIS_IMAGE = (
    "docker.io/postgis/postgis@"
    "sha256:c4c424f996dad4a871e94ec161c8cebe9721e7654d5cef36a3d2b0b94be5d30a"
)
ALL_TABLES = (
    "evidence.observable_events",
    "operations.ingestion_quarantine",
    "operations.quarantine_purge_audit",
    "operations.quality_finding_aliases",
    "operations.quality_findings",
    "operations.outbox_events",
    "operations.source_watermarks",
    "operations.source_completeness_history",
    "private_config.runtime_settings",
    "research_truth.simulation_truth",
    "research_truth.later_outcomes",
)


class ManualClock:
    """Thread-safe deterministic server clock injected only into TenantContextAuthority."""

    def __init__(self, initial: datetime) -> None:
        self._lock = threading.Lock()
        self._now = initial

    def __call__(self) -> datetime:
        with self._lock:
            return self._now

    def set(self, value: datetime) -> None:
        with self._lock:
            self._now = value

    def advance(self, delta: timedelta) -> datetime:
        with self._lock:
            self._now = self._now + delta
            return self._now


def _parse_utc(value: str) -> datetime:
    return datetime.fromisoformat(value).astimezone(UTC)


def _free_loopback_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _pg_url(user: str, password: str, port: int, db: str) -> str:
    return f"postgresql+psycopg://{user}:{password}@127.0.0.1:{port}/{db}"


def _run_alembic(admin_url: str, action: str, revision: str) -> None:
    old_env = os.environ.get("GFT_DATABASE_URL")
    os.environ["GFT_DATABASE_URL"] = admin_url
    try:
        cfg = Config(str(ROOT / "alembic.ini"))
        cfg.set_main_option("script_location", str(ROOT / "migrations"))
        cfg.set_main_option("sqlalchemy.url", admin_url)
        if action == "upgrade":
            command.upgrade(cfg, revision)
        elif action == "downgrade":
            command.downgrade(cfg, revision)
        else:
            raise ValueError(f"Unsupported alembic action: {action}")
    finally:
        if old_env is None:
            os.environ.pop("GFT_DATABASE_URL", None)
        else:
            os.environ["GFT_DATABASE_URL"] = old_env


def _require_live_db() -> bool:
    return os.environ.get("GFT_REQUIRE_LIVE_DB", "").strip().lower() in ("1", "true", "yes")


def _check_docker_policy(docker_path: str | None, *, require_live_db: bool) -> None:
    if not docker_path:
        if require_live_db:
            pytest.fail("GFT_REQUIRE_LIVE_DB=1 requires Docker CLI for mandatory live PostGIS tests")
        pytest.skip("Docker CLI unavailable (set GFT_REQUIRE_LIVE_DB=1 for strict acceptance mode)")


def _start_loopback_server(app) -> tuple[str, uvicorn.Server, threading.Thread]:
    """Start a real loopback-only Uvicorn server for end-to-end HTTP verification."""
    port = _free_loopback_port()
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 15.0
    while not server.started:
        if time.monotonic() > deadline:
            server.should_exit = True
            pytest.fail("Loopback Uvicorn HTTP server failed to start within timeout")
        time.sleep(0.05)
    return f"http://127.0.0.1:{port}", server, thread


def _stop_loopback_server(server: uvicorn.Server, thread: threading.Thread) -> None:
    server.should_exit = True
    thread.join(timeout=10.0)


def _strip_session_receipt(payload: dict) -> dict:
    """Copy a CaseResponse dict normalizing only the per-session context_id receipt_id."""
    copied = copy.deepcopy(payload)
    copied["query_receipt"]["receipt_id"] = "<session-receipt>"
    return copied


@pytest.fixture(scope="module")
def slice_fixtures() -> dict:
    return json.loads(SLICE_FIXTURE_PATH.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def phase02_fixtures() -> dict:
    return json.loads(PHASE02_FIXTURE_PATH.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def pg_cluster_p4() -> Iterator[dict]:
    """Launch an isolated ephemeral loopback PostGIS cluster with the full 0001->0004 chain."""
    _check_docker_policy(shutil.which("docker"), require_live_db=_require_live_db())

    port = _free_loopback_port()
    admin_pw = secrets.token_hex(16)
    role_pws = {
        "gft_ingest_role": secrets.token_hex(16),
        "gft_reader_role": secrets.token_hex(16),
        "gft_config_role": secrets.token_hex(16),
        "gft_eval_role": secrets.token_hex(16),
    }
    db_name = "gft_phase04_primary"
    admin_user = "gft_migrator"

    run = subprocess.run(
        [
            "docker", "run", "-d", "--rm",
            "-p", f"127.0.0.1:{port}:5432",
            "-e", f"POSTGRES_DB={db_name}",
            "-e", f"POSTGRES_USER={admin_user}",
            "-e", f"POSTGRES_PASSWORD={admin_pw}",
            POSTGIS_IMAGE,
        ],
        capture_output=True, text=True, timeout=60, check=False,
    )
    if run.returncode != 0 or not run.stdout.strip():
        pytest.fail(f"Unexpected PostGIS container startup failure (exit={run.returncode})")
    cid = run.stdout.strip()

    try:
        admin_url = _pg_url(admin_user, admin_pw, port, db_name)
        admin_engine = create_engine(admin_url, pool_pre_ping=True)
        ready = False
        for _ in range(80):
            try:
                with admin_engine.connect() as conn:
                    if conn.execute(text("SELECT 1")).scalar_one() == 1:
                        ready = True
                        break
            except OperationalError:
                time.sleep(0.5)
        if not ready:
            pytest.fail("Ephemeral PostGIS container did not accept TCP SQL in time")

        provision_scoped_roles(admin_engine, role_pws)
        _run_alembic(admin_url, "upgrade", "head")
        apply_role_grants(admin_engine)

        reader_url = _pg_url("gft_reader_role", role_pws["gft_reader_role"], port, db_name)
        engines: dict[str, Engine] = {
            "admin": admin_engine,
            "ingest": create_engine(
                _pg_url("gft_ingest_role", role_pws["gft_ingest_role"], port, db_name)
            ),
            "reader": create_engine(reader_url),
        }

        try:
            yield {
                "cid": cid,
                "port": port,
                "db_name": db_name,
                "admin_user": admin_user,
                "admin_pw": admin_pw,
                "admin_url": admin_url,
                "reader_url": reader_url,
                "role_pws": role_pws,
                "engines": engines,
            }
        finally:
            for eng in engines.values():
                eng.dispose()
    finally:
        subprocess.run(["docker", "rm", "-f", cid], capture_output=True, timeout=30, check=False)


@pytest.fixture()
def isolated_p4_env(pg_cluster_p4: dict) -> dict:
    """Truncate all 11 tables and return fresh repositories, service and clock per test."""
    admin_engine: Engine = pg_cluster_p4["engines"]["admin"]
    with admin_engine.begin() as conn:
        conn.execute(text("TRUNCATE " + ", ".join(ALL_TABLES) + " RESTART IDENTITY CASCADE"))
    clock = ManualClock(datetime(2026, 11, 3, 8, 7, 0, tzinfo=UTC))
    signing_key = secrets.token_bytes(32)
    authority = TenantContextAuthority(signing_key=signing_key, clock=clock)
    storage = StorageRepository(pg_cluster_p4["engines"]["ingest"], authority)
    reader = ReaderRepository(pg_cluster_p4["engines"]["reader"], authority)
    service = CaseReadService(reader, authority)
    pipeline = VerticalSlicePipeline(storage, service, authority)
    return {
        **pg_cluster_p4,
        "clock": clock,
        "signing_key": signing_key,
        "authority": authority,
        "storage": storage,
        "reader": reader,
        "service": service,
        "pipeline": pipeline,
    }


def _issue(
    authority: TenantContextAuthority,
    tenant_id: str,
    role_scope: str,
    *,
    principal_id: str = "ANALYST-1",
    purpose: str = "phase04-case-read",
    ttl_seconds: int = 3600,
):
    return authority.issue(
        tenant_id=tenant_id,
        principal_id=principal_id,
        role_scope=role_scope,  # type: ignore[arg-type]
        purpose=purpose,
        ttl_seconds=ttl_seconds,
    )


def _ingest_tuples(events: list[dict]) -> list[tuple[dict, IngestionContext]]:
    return [
        (
            ev,
            IngestionContext(
                tenant_id=ev["tenant_id"],
                authenticated_source=ev["source"],
                received_at=_parse_utc(ev["received_at"]),
            ),
        )
        for ev in events
    ]


def _comp_inputs(items: list[dict]) -> list[CompletenessConfirmationInput]:
    return [
        CompletenessConfirmationInput(
            source=item["source"],
            complete_through_at=_parse_utc(item["complete_through_at"]),
            manifest_ref=item["manifest_ref"],
            confirmed_at=_parse_utc(item["confirmed_at"]),
        )
        for item in items
    ]


# ---------------------------------------------------------------------------
# Unit, boundary, contract-freeze and static security tests (zero skips)
# ---------------------------------------------------------------------------


def test_phase04_modules_never_import_truth_llm_or_mcp_and_have_no_caller_now() -> None:
    """No Phase 04 module may import evaluation truth, LLM/MCP SDKs, or accept caller 'now'."""
    forbidden_tokens = {
        "truth",
        "truth_store",
        "openai",
        "anthropic",
        "mcp",
        "langchain",
        "llama_cpp",
        "transformers",
        "torch",
    }
    for subpkg in ("policies", "cases", "integrations", "operator_cli"):
        pkg_dir = ROOT / "src" / "geofintrust" / subpkg
        py_files = sorted(pkg_dir.glob("*.py"))
        assert py_files, f"Expected Python modules in {pkg_dir}"
        for py_file in py_files:
            tree = ast.parse(py_file.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        parts = set(alias.name.split("."))
                        assert not (parts & forbidden_tokens), (
                            f"Forbidden import {alias.name} in {py_file.name}"
                        )
                elif isinstance(node, ast.ImportFrom):
                    mod_parts = set((node.module or "").split("."))
                    assert not (mod_parts & forbidden_tokens), (
                        f"Forbidden from-import {node.module} in {py_file.name}"
                    )

    for cls in (ReaderRepository, CaseReadService, VerticalSlicePipeline):
        for name, fn in inspect.getmembers(cls, predicate=inspect.isfunction):
            if name.startswith("_"):
                continue
            assert "now" not in inspect.signature(fn).parameters, (
                f"{cls.__name__}.{name} must not accept caller-supplied authorization 'now'"
            )


def test_frozen_synthetic_response_fixtures_validate_against_v1_case_contract() -> None:
    """Frozen GF-017 Snapshot 1 & 2 JSON fixtures validate cleanly under strict v1 contracts."""
    for path, expected_verify in (
        (SNAP1_EXPECTED_PATH, "INSUFFICIENT_EVIDENCE"),
        (SNAP2_EXPECTED_PATH, "PASS"),
    ):
        raw = json.loads(path.read_text(encoding="utf-8"))
        model = CaseResponse.model_validate(raw)
        validate_case_response_evidence(model)
        assert model.mode == "synthetic"
        assert model.policy.policy_revision == "DEMO-PAY@1"
        assert model.physical_location_status == "unknown"
        assert model.physical_travel_status == "unestablished"
        assert model.fraud_determination == "undetermined"
        assert model.action_status == "none"
        assert model.actions_performed == ()
        by_ctrl = {c.control_id: c.outcome for c in model.control_assessments}
        assert by_ctrl["C-VERIFY"] == expected_verify
        assert by_ctrl["C-REVIEW"] == "INSUFFICIENT_EVIDENCE"
        assert by_ctrl["C-GEO"] == "PASS"


def test_service_level_evidence_integrity_validator_rejects_fabricated_or_future_ids() -> None:
    """Phase 04 cross-record governance check rejects unknown, future or cross-tenant citations."""
    snap1 = CaseResponse.model_validate(json.loads(SNAP1_EXPECTED_PATH.read_text(encoding="utf-8")))
    validate_case_response_evidence(snap1)

    # 1. DecisionRecord citing non-existent evidence_id rejected
    bad_dec = snap1.decision.model_copy(
        update={"evidence_ids": (*snap1.decision.evidence_ids, "EV-999")}
    )
    tampered_dec_resp = snap1.model_copy(update={"decision": bad_dec})
    with pytest.raises(EvidenceIntegrityError, match="EV-999"):
        validate_case_response_evidence(tampered_dec_resp)

    # 2. ControlAssessmentRecord citing non-existent evidence_id rejected
    bad_ctrl = snap1.control_assessments[0].model_copy(update={"evidence_ids": ("EV-999",)})
    tampered_ctrl_resp = snap1.model_copy(
        update={"control_assessments": (bad_ctrl, *snap1.control_assessments[1:])}
    )
    with pytest.raises(EvidenceIntegrityError, match="EV-999"):
        validate_case_response_evidence(tampered_ctrl_resp)

    # 3. EvidencePointer available after as_of cutoff rejected
    future_ref = snap1.evidence_pointers[0].model_copy(
        update={"available_at": snap1.as_of + timedelta(minutes=1)}
    )
    tampered_time_resp = snap1.model_copy(
        update={"evidence_pointers": (future_ref, *snap1.evidence_pointers[1:])}
    )
    with pytest.raises(EvidenceIntegrityError, match="point-in-time"):
        validate_case_response_evidence(tampered_time_resp)

    # 4. Geo invariant prevents claiming physical travel when physical location is unknown
    with pytest.raises(ValidationError, match="unestablished"):
        CaseObservationsSummary(
            network_observation_status="observed",
            physical_location_status="unknown",
            physical_travel_status="observed_physical",
            network_endpoints=("Münster", "Singapore"),
            proxy_signal="possible",
        )


def test_execution_context_token_encoding_rejects_tampering_oversize_and_expiry() -> None:
    """Sealed context tokens preserve HMAC integrity, size bounds and trusted clock expiry."""
    t0 = datetime(2026, 11, 3, 8, 7, 0, tzinfo=UTC)
    clock = ManualClock(t0)
    auth = TenantContextAuthority(clock=clock)
    other_auth = TenantContextAuthority(clock=clock)

    ctx = _issue(auth, "DEMO", "reader", ttl_seconds=300)
    tok = encode_execution_context(ctx)
    assert decode_execution_context(tok) == ctx
    assert auth.verify_token(tok, expected_role="reader").tenant_id == "DEMO"

    # Tampered payload token fails HMAC check
    tampered_ctx = ctx.model_copy(update={"tenant_id": "TENANT-B"})
    tampered_tok = encode_execution_context(tampered_ctx)
    with pytest.raises(UnauthorizedContextError):
        auth.verify_token(tampered_tok, expected_role="reader")

    # Wrong authority, wrong role, malformed, empty, oversized all fail closed
    with pytest.raises(UnauthorizedContextError):
        other_auth.verify_token(tok, expected_role="reader")
    with pytest.raises(UnauthorizedContextError):
        auth.verify_token(tok, expected_role="ingest")
    with pytest.raises(UnauthorizedContextError):
        decode_execution_context("!!!not-valid-base64!!!")
    with pytest.raises(UnauthorizedContextError):
        decode_execution_context("")
    with pytest.raises(UnauthorizedContextError):
        decode_execution_context("A" * 5000)

    # Expired token fails against trusted clock
    clock.set(t0 + timedelta(seconds=300))
    with pytest.raises(UnauthorizedContextError):
        auth.verify_token(tok, expected_role="reader")


def test_deterministic_rules_incompatible_execution_conflict_out_of_scope_and_unmapped(
    slice_fixtures: dict,
) -> None:
    """Deterministic evaluator covers FAIL, CONFLICT, NOT_APPLICABLE, UNMAPPED and future cutoff."""
    gf017 = slice_fixtures["case_gf017"]
    as_of = _parse_utc(gf017["snapshot_2_as_of"])
    auth = TenantContextAuthority(clock=lambda: as_of)
    ctx = _issue(auth, "DEMO", "reader")

    def to_rows(events: list[dict]) -> list[dict]:
        rows = []
        for ev in events:
            res = ingest_record(
                ev,
                IngestionContext(
                    tenant_id=ev["tenant_id"],
                    authenticated_source=ev["source"],
                    received_at=_parse_utc(ev["received_at"]),
                ),
            )
            assert res.status == "accepted" and res.record is not None
            rows.append(
                {
                    "source": res.record.source,
                    "event_id": res.record.event_id,
                    "payload_sha256": canonical_payload_sha256(res.record),
                    "payload_json": res.record.model_dump(mode="json"),
                }
            )
        return rows

    full_snaps = {
        c["source"]: SourceCompletenessSnapshot(
            tenant_id="DEMO",
            source=c["source"],
            as_of=as_of,
            completeness_status="confirmed",
            complete_through_at=_parse_utc(c["complete_through_at"]),
            confirmed_at=_parse_utc(c["confirmed_at"]),
            available_at=as_of,
            manifest_ref=c["manifest_ref"],
            is_stale_for_budget=False,
        )
        for c in gf017["snapshot_2_completeness"]
    }

    # 1. Incompatible execution (posted amount != requested amount) -> C-VERIFY FAIL
    bad_post_events = copy.deepcopy(gf017["snapshot_1_events"] + gf017["snapshot_2_events"])
    for ev in bad_post_events:
        if ev["event_type"] == "transfer.posted":
            ev["amount_minor"] = 125001
    resp_fail = evaluate_deterministic_case(
        tenant_id="DEMO",
        case_id="GF-017",
        trace_id="GF-017",
        as_of=as_of,
        queried_at=as_of,
        verified_ctx=ctx,
        workload_id="WL-READ-SERVICE",
        raw_event_rows=to_rows(bad_post_events),
        completeness_snapshots=full_snaps,
        quality_finding_rows=[],
        finding_aliases_by_canonical={},
    )
    assert {c.control_id: c.outcome for c in resp_fail.control_assessments}["C-VERIFY"] == "FAIL"
    assert "INCOMPATIBLE_TRANSFER_EXECUTION" in resp_fail.decision.reason_codes

    # 2. Conflicting verification proof (different beneficiary) -> C-VERIFY CONFLICT
    bad_conf_events = copy.deepcopy(gf017["snapshot_1_events"] + gf017["snapshot_2_events"])
    for ev in bad_conf_events:
        if ev["event_type"] == "transfer.confirmed":
            ev["beneficiary_ref"] = "BEN-999"
    resp_conflict = evaluate_deterministic_case(
        tenant_id="DEMO",
        case_id="GF-017",
        trace_id="GF-017",
        as_of=as_of,
        queried_at=as_of,
        verified_ctx=ctx,
        workload_id="WL-READ-SERVICE",
        raw_event_rows=to_rows(bad_conf_events),
        completeness_snapshots=full_snaps,
        quality_finding_rows=[],
        finding_aliases_by_canonical={},
    )
    assert (
        {c.control_id: c.outcome for c in resp_conflict.control_assessments}["C-VERIFY"]
        == "CONFLICT"
    )
    assert "CONFLICTING_VERIFICATION_PROOF" in resp_conflict.decision.reason_codes

    # 3. Known beneficiary (out of DEMO-PAY@1 scope):
    #    - With 30s within-budget coverage gap (full_snaps) -> fresh_partial_coverage -> review (M-02)
    #    - With exact cutoff completeness (complete_through_at == as_of) -> complete_for_cutoff -> allow
    known_payee_events = [
        copy.deepcopy(gf017["snapshot_1_events"][0]),  # auth.login
        copy.deepcopy(gf017["snapshot_1_events"][1]),  # single Münster endpoint, no proxy
        {**copy.deepcopy(gf017["snapshot_1_events"][3]), "new_beneficiary": False},
    ]
    resp_known_partial = evaluate_deterministic_case(
        tenant_id="DEMO",
        case_id="GF-017",
        trace_id="GF-017",
        as_of=as_of,
        queried_at=as_of,
        verified_ctx=ctx,
        workload_id="WL-READ-SERVICE",
        raw_event_rows=to_rows(known_payee_events),
        completeness_snapshots=full_snaps,
        quality_finding_rows=[],
        finding_aliases_by_canonical={},
    )
    assert resp_known_partial.completeness_summary == "fresh_partial_coverage"
    assert resp_known_partial.decision.decision == "review"
    assert "SOURCE_COMPLETENESS_PARTIAL_FOR_CUTOFF" in resp_known_partial.decision.reason_codes

    exact_cutoff_snaps = {
        src: SourceCompletenessSnapshot(
            tenant_id="DEMO",
            source=src,
            as_of=as_of,
            completeness_status="confirmed",
            complete_through_at=as_of,
            confirmed_at=as_of,
            available_at=as_of,
            manifest_ref=snap.manifest_ref,
            is_stale_for_budget=False,
        )
        for src, snap in full_snaps.items()
    }
    resp_known = evaluate_deterministic_case(
        tenant_id="DEMO",
        case_id="GF-017",
        trace_id="GF-017",
        as_of=as_of,
        queried_at=as_of,
        verified_ctx=ctx,
        workload_id="WL-READ-SERVICE",
        raw_event_rows=to_rows(known_payee_events),
        completeness_snapshots=exact_cutoff_snaps,
        quality_finding_rows=[],
        finding_aliases_by_canonical={},
    )
    known_ctrls = {c.control_id: c.outcome for c in resp_known.control_assessments}
    assert resp_known.completeness_summary == "complete_for_cutoff"
    assert known_ctrls["C-VERIFY"] == "NOT_APPLICABLE"
    assert known_ctrls["C-REVIEW"] == "NOT_APPLICABLE"
    assert known_ctrls["C-GEO"] == "PASS"
    assert resp_known.decision.decision == "allow"

    # 4. Undeclared policy revision -> UNMAPPED controls and explicit unavailable decision
    resp_unmapped = evaluate_deterministic_case(
        tenant_id="DEMO",
        case_id="GF-017",
        trace_id="GF-017",
        as_of=as_of,
        queried_at=as_of,
        verified_ctx=ctx,
        workload_id="WL-READ-SERVICE",
        raw_event_rows=to_rows(gf017["snapshot_1_events"]),
        completeness_snapshots=full_snaps,
        quality_finding_rows=[],
        finding_aliases_by_canonical={},
        policy_revision="UNKNOWN-PAY@9",
    )
    assert resp_unmapped.policy.policy_status == "unmapped"
    assert all(c.outcome == "UNMAPPED" for c in resp_unmapped.control_assessments)
    assert resp_unmapped.decision.score_status == "unavailable"
    assert resp_unmapped.decision.score_value is None
    assert resp_unmapped.decision.decision == "unavailable"

    # 5. Activity outside DEMO-PAY@1 effective window (2027-02-01) -> NOT_APPLICABLE
    future_t = datetime(2027, 2, 1, 8, 5, 0, tzinfo=UTC)
    future_auth = TenantContextAuthority(clock=lambda: future_t)
    future_ctx = _issue(future_auth, "DEMO", "reader")
    out_of_window_ev = [
        {
            **copy.deepcopy(gf017["snapshot_1_events"][3]),
            "occurred_at": "2027-02-01T08:03:00Z",
            "received_at": "2027-02-01T08:03:02Z",
            "available_at": "2027-02-01T08:03:02Z",
            "expires_at": "2027-02-01T08:18:00Z",
        }
    ]
    resp_oow = evaluate_deterministic_case(
        tenant_id="DEMO",
        case_id="GF-017",
        trace_id="GF-017",
        as_of=future_t,
        queried_at=future_t,
        verified_ctx=future_ctx,
        workload_id="WL-READ-SERVICE",
        raw_event_rows=to_rows(out_of_window_ev),
        completeness_snapshots={},
        quality_finding_rows=[],
        finding_aliases_by_canonical={},
    )
    assert all(c.outcome == "NOT_APPLICABLE" for c in resp_oow.control_assessments)

    # 6. Future as_of > queried_at rejected
    with pytest.raises(ValueError, match="cannot exceed trusted current execution clock"):
        evaluate_deterministic_case(
            tenant_id="DEMO",
            case_id="GF-017",
            trace_id="GF-017",
            as_of=as_of + timedelta(seconds=1),
            queried_at=as_of,
            verified_ctx=ctx,
            workload_id="WL-READ-SERVICE",
            raw_event_rows=to_rows(gf017["snapshot_1_events"]),
            completeness_snapshots=full_snaps,
            quality_finding_rows=[],
            finding_aliases_by_canonical={},
        )


def test_fastapi_app_disables_external_cdn_docs_and_exposes_only_read_only_get_routes() -> None:
    """HTTP surface disables external CDN Swagger assets and registers zero write routes."""
    auth = TenantContextAuthority()
    app = create_read_only_app(service=None, authority=auth)  # type: ignore[arg-type]
    assert app.docs_url is None
    assert app.redoc_url is None
    schema = app.openapi()
    assert set(schema["paths"]) == {
        "/v1/cases/{case_id}",
        "/v1/health/feeds",
        "/v1/quality-findings/{finding_id}",
    }
    for path_item in schema["paths"].values():
        assert set(path_item.keys()) == {"get"}


# ---------------------------------------------------------------------------
# Live isolated PostGIS + loopback HTTP + CLI end-to-end integration tests
# ---------------------------------------------------------------------------


def test_vertical_slice_end_to_end_two_snapshots_frozen_contract_and_cli_http_parity(
    isolated_p4_env: dict,
    slice_fixtures: dict,
    phase02_fixtures: dict,
) -> None:
    """End-to-end traced vertical slice: frozen JSON, H-01 non-leakage, CLI == HTTP parity."""
    clock: ManualClock = isolated_p4_env["clock"]
    auth: TenantContextAuthority = isolated_p4_env["authority"]
    storage: StorageRepository = isolated_p4_env["storage"]
    service: CaseReadService = isolated_p4_env["service"]
    pipeline: VerticalSlicePipeline = isolated_p4_env["pipeline"]

    gf017 = slice_fixtures["case_gf017"]
    t_snap1 = _parse_utc(gf017["snapshot_1_as_of"])
    t_snap2 = _parse_utc(gf017["snapshot_2_as_of"])

    # --- Snapshot 1 at 08:07:00Z ---
    clock.set(t_snap1)
    ingest_ctx = _issue(auth, "DEMO", "ingest", principal_id="SVC-INGEST-1", ttl_seconds=7200)
    reader_ctx = _issue(auth, "DEMO", "reader", principal_id="ANALYST-1", ttl_seconds=7200)
    reader_token = encode_execution_context(reader_ctx)

    snap1_resp, snap1_trace, snap1_outcomes = pipeline.run_traced_slice(
        ingest_ctx=ingest_ctx,
        reader_ctx=reader_ctx,
        case_id="GF-017",
        events=_ingest_tuples(gf017["snapshot_1_events"]),
        completeness_confirmations=_comp_inputs(gf017["snapshot_1_completeness"]),
        as_of=t_snap1,
        policy_revision="DEMO-PAY@1",
    )

    assert all(o.status == "accepted" for o in snap1_outcomes)
    assert [step.layer for step in snap1_trace.layers] == [
        "validation",
        "storage",
        "point_in_time_read",
        "deterministic_rules",
        "read_only_case_response",
    ]
    assert snap1_trace.visible_evidence_ids == ("EV-101", "EV-102", "EV-103", "EV-104", "EV-106")
    assert snap1_trace.decision_id == "DEC-GF-017-20261103T080700Z"

    # Match Snapshot 1 against frozen synthetic JSON contract verbatim
    frozen_snap1 = json.loads(SNAP1_EXPECTED_PATH.read_text(encoding="utf-8"))
    snap1_dict = snap1_resp.model_dump(mode="json")
    assert _strip_session_receipt(snap1_dict) == _strip_session_receipt(frozen_snap1)

    # Start real loopback HTTP server and verify CLI == HTTP JSON 100% identically (including receipt_id)
    app = create_read_only_app(service, auth)
    base_url, server, thread = _start_loopback_server(app)
    try:
        http_s1 = requests.get(
            f"{base_url}/v1/cases/GF-017",
            params={"as_of": gf017["snapshot_1_as_of"], "policy_revision": "DEMO-PAY@1"},
            headers={CONTEXT_HEADER: reader_token},
            timeout=10,
        )
        assert http_s1.status_code == 200
        http_s1_json = http_s1.json()

        cli_out = io.StringIO()
        cli_err = io.StringIO()
        rc = run_cli(
            [
                "case",
                "show",
                "GF-017",
                "--as-of",
                gf017["snapshot_1_as_of"],
                "--policy",
                "DEMO-PAY@1",
                "--format",
                "json",
            ],
            service=service,
            authority=auth,
            context_token=reader_token,
            stdout=cli_out,
            stderr=cli_err,
        )
        assert rc == 0, cli_err.getvalue()
        cli_s1_json = json.loads(cli_out.getvalue())
        assert cli_s1_json == http_s1_json
        assert cli_s1_json == snap1_dict

        # Verify feeds status CLI == HTTP parity for Snapshot 1
        http_feeds_s1 = requests.get(
            f"{base_url}/v1/health/feeds",
            params={"as_of": gf017["snapshot_1_as_of"]},
            headers={CONTEXT_HEADER: reader_token},
            timeout=10,
        )
        assert http_feeds_s1.status_code == 200
        cli_feeds_out = io.StringIO()
        assert (
            run_cli(
                ["feeds", "status", "--as-of", gf017["snapshot_1_as_of"], "--format", "json"],
                service=service,
                authority=auth,
                context_token=reader_token,
                stdout=cli_feeds_out,
            )
            == 0
        )
        assert json.loads(cli_feeds_out.getvalue()) == http_feeds_s1.json()
        assert http_feeds_s1.json()["effective_complete_through_at"] == "2026-11-03T08:02:00Z"

        # --- H-01 Genuine backdated late-arrival non-leakage check (BEFORE Snapshot 2) ---
        # Late producer confirmation arrives at platform clock 08:09:00Z with backdated
        # confirmed_at = 08:06:00Z (<= 08:07:00Z!) advancing demo-verify to 08:05:30Z, followed by
        # a late 'stale' status at 08:09:30Z with backdated observed_at = 08:06:30Z (<= 08:07:00Z!).
        t_late_conf = datetime(2026, 11, 3, 8, 9, 0, tzinfo=UTC)
        clock.set(t_late_conf)
        storage.confirm_source_completeness(
            ingest_ctx,
            source="demo-verify",
            complete_through_at=datetime(2026, 11, 3, 8, 5, 30, tzinfo=UTC),
            manifest_ref="MAN-VERIFY-LATE-0806",
            confirmed_at=datetime(2026, 11, 3, 8, 6, 0, tzinfo=UTC),
        )
        t_late_stale = datetime(2026, 11, 3, 8, 9, 30, tzinfo=UTC)
        clock.set(t_late_stale)
        storage.record_source_completeness_status(
            ingest_ctx,
            source="demo-verify",
            status="stale",
            observed_at=datetime(2026, 11, 3, 8, 6, 30, tzinfo=UTC),
        )

        # Snapshot 1 (08:07:00Z) MUST remain 100% unchanged despite confirmed_at <= 08:07:00Z
        # because platform knowledge time available_at (08:09:00Z / 08:09:30Z) > 08:07:00Z!
        http_s1_after_backdated = requests.get(
            f"{base_url}/v1/cases/GF-017",
            params={"as_of": gf017["snapshot_1_as_of"]},
            headers={CONTEXT_HEADER: reader_token},
            timeout=10,
        )
        assert http_s1_after_backdated.status_code == 200
        assert {
            k: v for k, v in http_s1_after_backdated.json().items() if k != "query_receipt"
        } == {k: v for k, v in snap1_dict.items() if k != "query_receipt"}
        # At 08:09:00Z the late confirmation IS visible; at 08:09:30Z the late stale status IS visible
        http_feeds_0809 = requests.get(
            f"{base_url}/v1/health/feeds",
            params={"as_of": "2026-11-03T08:09:00Z", "source": ["demo-verify"]},
            headers={CONTEXT_HEADER: reader_token},
            timeout=10,
        )
        assert http_feeds_0809.status_code == 200
        assert http_feeds_0809.json()["feeds"][0]["manifest_ref"] == "MAN-VERIFY-LATE-0806"
        assert http_feeds_0809.json()["feeds"][0]["complete_through_at"] == "2026-11-03T08:05:30Z"
        http_feeds_080930 = requests.get(
            f"{base_url}/v1/health/feeds",
            params={"as_of": "2026-11-03T08:09:30Z", "source": ["demo-verify"]},
            headers={CONTEXT_HEADER: reader_token},
            timeout=10,
        )
        assert http_feeds_080930.status_code == 200
        assert http_feeds_080930.json()["feeds"][0]["completeness_status"] == "stale"

        # --- Snapshot 2 at 08:12:00Z ---
        clock.set(t_snap2)
        snap2_resp, snap2_trace, snap2_outcomes = pipeline.run_traced_slice(
            ingest_ctx=ingest_ctx,
            reader_ctx=reader_ctx,
            case_id="GF-017",
            events=_ingest_tuples(gf017["snapshot_2_events"]),
            completeness_confirmations=_comp_inputs(gf017["snapshot_2_completeness"]),
            as_of=t_snap2,
            policy_revision="DEMO-PAY@1",
        )
        assert [o.status for o in snap2_outcomes] == ["accepted"]
        assert snap2_trace.visible_evidence_ids == (
            "EV-101",
            "EV-102",
            "EV-103",
            "EV-104",
            "EV-105",
            "EV-106",
        )

        frozen_snap2 = json.loads(SNAP2_EXPECTED_PATH.read_text(encoding="utf-8"))
        snap2_dict = snap2_resp.model_dump(mode="json")
        assert _strip_session_receipt(snap2_dict) == _strip_session_receipt(frozen_snap2)

        http_s2 = requests.get(
            f"{base_url}/v1/cases/GF-017",
            params={"as_of": gf017["snapshot_2_as_of"]},
            headers={CONTEXT_HEADER: reader_token},
            timeout=10,
        )
        assert http_s2.status_code == 200
        cli_s2_out = io.StringIO()
        assert (
            run_cli(
                ["case", "show", "GF-017", "--as-of", gf017["snapshot_2_as_of"], "--format", "json"],
                service=service,
                authority=auth,
                context_token=reader_token,
                stdout=cli_s2_out,
            )
            == 0
        )
        assert json.loads(cli_s2_out.getvalue()) == http_s2.json() == snap2_dict

        # Re-querying Snapshot 1 at 08:07Z AFTER Snapshot 2 stays 100% IDENTICAL across HTTP & CLI
        http_s1_recheck = requests.get(
            f"{base_url}/v1/cases/GF-017",
            params={"as_of": gf017["snapshot_1_as_of"]},
            headers={CONTEXT_HEADER: reader_token},
            timeout=10,
        )
        assert http_s1_recheck.status_code == 200
        recheck_json = http_s1_recheck.json()
        assert recheck_json["query_receipt"]["queried_at"] == "2026-11-03T08:12:00Z"
        assert recheck_json["query_receipt"]["as_of"] == "2026-11-03T08:07:00Z"
        recheck_domain = {k: v for k, v in recheck_json.items() if k != "query_receipt"}
        snap1_domain = {k: v for k, v in snap1_dict.items() if k != "query_receipt"}
        assert recheck_domain == snap1_domain

        # --- Real CLI subprocess parity test using real system UTC clock (2026-12-29) ---
        live_key = isolated_p4_env["signing_key"]
        live_auth = TenantContextAuthority(signing_key=live_key)
        live_reader_ctx = _issue(live_auth, "DEMO", "reader", principal_id="ANALYST-1")
        live_token = encode_execution_context(live_reader_ctx)
        sub_env = {
            **os.environ,
            "PYTHONPATH": str(ROOT / "src"),
            "GFT_READER_DATABASE_URL": isolated_p4_env["reader_url"],
            "GFT_CONTEXT_SIGNING_KEY_HEX": live_key.hex(),
            "GFT_EXECUTION_CONTEXT": live_token,
        }
        proc = subprocess.run(
            [
                sys.executable,
                "-m",
                "geofintrust.operator_cli",
                "case",
                "show",
                "GF-017",
                "--as-of",
                gf017["snapshot_2_as_of"],
                "--format",
                "json",
            ],
            cwd=ROOT,
            env=sub_env,
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
        assert proc.returncode == 0, proc.stderr
        sub_json = json.loads(proc.stdout)
        sub_domain = {k: v for k, v in sub_json.items() if k != "query_receipt"}
        snap2_domain = {k: v for k, v in snap2_dict.items() if k != "query_receipt"}
        assert sub_domain == snap2_domain
        assert sub_json["query_receipt"]["as_of"] == "2026-11-03T08:12:00Z"

        # --- Compatibility with Phase 02 fixture using server-bound trace_id="TR-017" (H-02) ---
        clock.set(t_snap2)
        p2_events = [
            phase02_fixtures["login_event"],
            phase02_fixtures["network_obs_muenster"],
            phase02_fixtures["network_obs_singapore"],
            phase02_fixtures["transfer_requested"],
        ]
        # Store under distinct event_ids so they don't collide with GF-017's EV-101..EV-104
        for idx, ev in enumerate(p2_events, start=1):
            cloned = {**ev, "event_id": f"EV-P2-{idx:03d}"}
            assert (
                storage.ingest_and_store(
                    cloned,
                    IngestionContext(
                        tenant_id="DEMO",
                        authenticated_source=cloned["source"],
                        received_at=_parse_utc(cloned["received_at"]),
                    ),
                    ingest_ctx,
                ).status
                == "accepted"
            )
        # Unbound service MUST reject arbitrary caller override GF-017 -> TR-017 (H-02)
        http_unbound_tr = requests.get(
            f"{base_url}/v1/cases/GF-017",
            params={"as_of": gf017["snapshot_1_as_of"], "trace_id": "TR-017"},
            headers={CONTEXT_HEADER: reader_token},
            timeout=10,
        )
        assert http_unbound_tr.status_code == 404

        # Server-owned CaseTraceRegistry explicitly binding DEMO/GF-017 <-> TR-017 serves it cleanly
        bound_registry = CaseTraceRegistry(
            (CaseTraceBinding(tenant_id="DEMO", case_id="GF-017", trace_id="TR-017"),)
        )
        bound_service = CaseReadService(
            isolated_p4_env["reader"], auth, case_trace_registry=bound_registry
        )
        bound_app = create_read_only_app(bound_service, auth)
        bound_url, bound_srv, bound_thr = _start_loopback_server(bound_app)
        try:
            http_tr = requests.get(
                f"{bound_url}/v1/cases/GF-017",
                params={"as_of": gf017["snapshot_1_as_of"], "trace_id": "TR-017"},
                headers={CONTEXT_HEADER: reader_token},
                timeout=10,
            )
            assert http_tr.status_code == 200
            assert http_tr.json()["trace_id"] == "TR-017"
            assert [e["evidence_id"] for e in http_tr.json()["timeline"]] == [
                "EV-P2-001",
                "EV-P2-002",
                "EV-P2-003",
                "EV-P2-004",
            ]
        finally:
            _stop_loopback_server(bound_srv, bound_thr)
    finally:
        _stop_loopback_server(server, thread)


def test_missing_observations_stay_unknown_across_storage_rules_cli_and_http(
    isolated_p4_env: dict,
    slice_fixtures: dict,
) -> None:
    """Missing location observations & unconfirmed sources remain explicitly unknown."""
    clock: ManualClock = isolated_p4_env["clock"]
    auth: TenantContextAuthority = isolated_p4_env["authority"]
    service: CaseReadService = isolated_p4_env["service"]
    pipeline: VerticalSlicePipeline = isolated_p4_env["pipeline"]

    gf018 = slice_fixtures["case_gf018_missing_observations"]
    t_as_of = _parse_utc(gf018["as_of"])
    clock.set(t_as_of)

    ingest_ctx = _issue(auth, "DEMO", "ingest")
    reader_ctx = _issue(auth, "DEMO", "reader")
    token = encode_execution_context(reader_ctx)

    resp, _, outcomes = pipeline.run_traced_slice(
        ingest_ctx=ingest_ctx,
        reader_ctx=reader_ctx,
        case_id="GF-018",
        events=_ingest_tuples(gf018["events"]),
        completeness_confirmations=(),  # Zero completeness confirmations -> all unknown
        as_of=t_as_of,
    )
    assert [o.status for o in outcomes] == ["accepted", "accepted"]

    app = create_read_only_app(service, auth)
    base_url, server, thread = _start_loopback_server(app)
    try:
        http_res = requests.get(
            f"{base_url}/v1/cases/GF-018",
            params={"as_of": gf018["as_of"]},
            headers={CONTEXT_HEADER: token},
            timeout=10,
        )
        assert http_res.status_code == 200
        cli_out = io.StringIO()
        assert (
            run_cli(
                ["case", "show", "GF-018", "--as-of", gf018["as_of"], "--format", "json"],
                service=service,
                authority=auth,
                context_token=token,
                stdout=cli_out,
            )
            == 0
        )
        payload = http_res.json()
        assert json.loads(cli_out.getvalue()) == payload == resp.model_dump(mode="json")

        assert payload["physical_location_status"] == "unknown"
        assert payload["physical_travel_status"] == "unestablished"
        assert payload["observations_summary"]["network_observation_status"] == "unknown"
        assert payload["observations_summary"]["network_endpoints"] == []
        assert payload["observations_summary"]["proxy_signal"] == "unknown"
        assert payload["effective_complete_through_at"] is None
        assert payload["completeness_summary"] == "incomplete_unknown"
        assert all(
            wm["completeness_status"] == "unknown" and wm["complete_through_at"] is None
            for wm in payload["source_watermarks"]
        )
        by_ctrl = {c["control_id"]: c["outcome"] for c in payload["control_assessments"]}
        assert by_ctrl["C-GEO"] == "INSUFFICIENT_EVIDENCE"
        assert by_ctrl["C-VERIFY"] == "INSUFFICIENT_EVIDENCE"
        assert by_ctrl["C-REVIEW"] == "INSUFFICIENT_EVIDENCE"
        gap_codes = {g["gap_code"] for g in payload["missing_evidence"]}
        assert {
            "MISSING_LOCATION_OBSERVATIONS",
            "VERIFICATION_PROOF_MISSING_OR_DELAYED",
            "REVIEWER_DISPOSITION_PENDING",
        }.issubset(gap_codes)
    finally:
        _stop_loopback_server(server, thread)


def test_duplicate_replays_cause_no_extra_finding_and_conflicts_and_quarantine_preserve_privacy(
    isolated_p4_env: dict,
    slice_fixtures: dict,
) -> None:
    """25x duplicate replay produces 0 extra findings; repeated conflicts deduplicate; secrets redact."""
    clock: ManualClock = isolated_p4_env["clock"]
    auth: TenantContextAuthority = isolated_p4_env["authority"]
    storage: StorageRepository = isolated_p4_env["storage"]
    reader: ReaderRepository = isolated_p4_env["reader"]
    service: CaseReadService = isolated_p4_env["service"]
    pipeline: VerticalSlicePipeline = isolated_p4_env["pipeline"]

    gf017 = slice_fixtures["case_gf017"]
    t_snap1 = _parse_utc(gf017["snapshot_1_as_of"])
    clock.set(t_snap1)
    ingest_ctx = _issue(auth, "DEMO", "ingest", ttl_seconds=7200)
    reader_ctx = _issue(auth, "DEMO", "reader", ttl_seconds=7200)
    token = encode_execution_context(reader_ctx)

    baseline_resp, _, _ = pipeline.run_traced_slice(
        ingest_ctx=ingest_ctx,
        reader_ctx=reader_ctx,
        case_id="GF-017",
        events=_ingest_tuples(gf017["snapshot_1_events"]),
        completeness_confirmations=_comp_inputs(gf017["snapshot_1_completeness"]),
        as_of=t_snap1,
    )

    # Replay all 5 events 25 times with later delivery timestamps -> 0 extra findings & identical response
    for i in range(1, 26):
        for ev in gf017["snapshot_1_events"]:
            out = storage.ingest_and_store(
                ev,
                IngestionContext(
                    tenant_id="DEMO",
                    authenticated_source=ev["source"],
                    received_at=_parse_utc(ev["received_at"]) + timedelta(seconds=i),
                ),
                ingest_ctx,
            )
            assert out.status == "duplicate"
            assert out.outbox_id is None

    assert reader.list_quality_findings(reader_ctx) == []
    after_replay = service.get_case(reader_ctx, case_id="GF-017", as_of=t_snap1)
    assert after_replay.model_dump(mode="json") == baseline_resp.model_dump(mode="json")

    # Conflicting duplicate of EV-104 at 08:06:00Z + 4 repeat deliveries at 08:15:00Z -> 1 finding only
    conflict_ev = copy.deepcopy(gf017["snapshot_1_events"][3])
    conflict_ev["amount_minor"] = 125001
    c_first = storage.ingest_and_store(
        conflict_ev,
        IngestionContext(
            tenant_id="DEMO",
            authenticated_source="demo-bank",
            received_at=datetime(2026, 11, 3, 8, 6, 0, tzinfo=UTC),
        ),
        ingest_ctx,
    )
    assert c_first.status == "conflict" and c_first.finding_id is not None

    snap1_with_conflict = service.get_case(reader_ctx, case_id="GF-017", as_of=t_snap1)
    assert len(snap1_with_conflict.quality_findings) == 1
    assert snap1_with_conflict.quality_findings[0].finding_id == c_first.finding_id
    assert "CONFLICTING_DUPLICATE_EVIDENCE" in snap1_with_conflict.decision.reason_codes
    assert snap1_with_conflict.transfer_summary.amount_minor == 125000  # Original untouched!

    clock.set(datetime(2026, 11, 3, 8, 15, 0, tzinfo=UTC))
    for i in range(4):
        c_rep = storage.ingest_and_store(
            conflict_ev,
            IngestionContext(
                tenant_id="DEMO",
                authenticated_source="demo-bank",
                received_at=datetime(2026, 11, 3, 8, 15, i, tzinfo=UTC),
            ),
            ingest_ctx,
        )
        assert c_rep.status == "conflict_duplicate"
        assert c_rep.finding_id == c_first.finding_id
        assert c_rep.outbox_id is None

    # Earlier Snapshot 1 domain fields remain 100% invariant after later 08:15Z repeat deliveries
    snap1_after_repeats = service.get_case(reader_ctx, case_id="GF-017", as_of=t_snap1)
    assert len(snap1_after_repeats.quality_findings) == 1
    assert (
        snap1_after_repeats.model_dump(mode="json")["quality_findings"]
        == snap1_with_conflict.model_dump(mode="json")["quality_findings"]
    )

    # Secret-bearing and extra-field payloads quarantine with privacy preservation
    secret_payload = {**gf017["snapshot_1_events"][0], "password": "synthetic-p4-secret-999"}
    q_sec = storage.ingest_and_store(
        secret_payload,
        IngestionContext(
            tenant_id="DEMO",
            authenticated_source="demo-idp",
            received_at=datetime(2026, 11, 3, 8, 15, 10, tzinfo=UTC),
        ),
        ingest_ctx,
    )
    assert q_sec.status == "quarantined" and q_sec.reason_code == "FORBIDDEN_SECRET_FIELD"
    assert q_sec.event_id is None  # event_id_hint suppressed on secret failure

    extra_payload = {**gf017["snapshot_1_events"][0], "untrusted_p4_key": "canary-p4-val"}
    q_ext = storage.ingest_and_store(
        extra_payload,
        IngestionContext(
            tenant_id="DEMO",
            authenticated_source="demo-idp",
            received_at=datetime(2026, 11, 3, 8, 15, 11, tzinfo=UTC),
        ),
        ingest_ctx,
    )
    assert q_ext.status == "quarantined" and q_ext.reason_code == "SCHEMA_VALIDATION_ERROR"

    q_rows_json = json.dumps(reader.list_quarantine(reader_ctx), default=str)
    assert "synthetic-p4-secret-999" not in q_rows_json
    assert "untrusted_p4_key" not in q_rows_json
    assert "canary-p4-val" not in q_rows_json

    # Resolve quality finding via HTTP and CLI identically
    app = create_read_only_app(service, auth)
    base_url, server, thread = _start_loopback_server(app)
    try:
        http_qf = requests.get(
            f"{base_url}/v1/quality-findings/{c_first.finding_id}",
            headers={CONTEXT_HEADER: token},
            timeout=10,
        )
        assert http_qf.status_code == 200
        cli_qf_out = io.StringIO()
        assert (
            run_cli(
                ["finding", "resolve", c_first.finding_id, "--format", "json"],
                service=service,
                authority=auth,
                context_token=token,
                stdout=cli_qf_out,
            )
            == 0
        )
        assert json.loads(cli_qf_out.getvalue()) == http_qf.json()
        assert http_qf.json()["occurrence_count"] == 5
        assert "synthetic-p4-secret-999" not in http_qf.text
    finally:
        _stop_loopback_server(server, thread)


def test_http_and_cli_enforce_auth_clock_tenant_isolation_roles_and_read_only_boundary(
    isolated_p4_env: dict,
    slice_fixtures: dict,
) -> None:
    """Trusted auth clock, cross-tenant non-disclosing 404, role checks and read-only HTTP/CLI."""
    clock: ManualClock = isolated_p4_env["clock"]
    auth: TenantContextAuthority = isolated_p4_env["authority"]
    service: CaseReadService = isolated_p4_env["service"]
    pipeline: VerticalSlicePipeline = isolated_p4_env["pipeline"]

    gf017 = slice_fixtures["case_gf017"]
    t_snap1 = _parse_utc(gf017["snapshot_1_as_of"])
    clock.set(t_snap1)

    ingest_demo = _issue(auth, "DEMO", "ingest", ttl_seconds=600)
    reader_demo = _issue(auth, "DEMO", "reader", ttl_seconds=600)
    reader_other = _issue(auth, "TENANT-B", "reader", ttl_seconds=600)
    config_demo = _issue(auth, "DEMO", "config", ttl_seconds=600)

    pipeline.run_traced_slice(
        ingest_ctx=ingest_demo,
        reader_ctx=reader_demo,
        case_id="GF-017",
        events=_ingest_tuples(gf017["snapshot_1_events"]),
        completeness_confirmations=_comp_inputs(gf017["snapshot_1_completeness"]),
        as_of=t_snap1,
    )

    tok_demo = encode_execution_context(reader_demo)
    tok_other = encode_execution_context(reader_other)
    tok_ingest = encode_execution_context(ingest_demo)
    tok_config = encode_execution_context(config_demo)
    tok_forged = encode_execution_context(reader_demo.model_copy(update={"tenant_id": "TENANT-B"}))

    app = create_read_only_app(service, auth)
    base_url, server, thread = _start_loopback_server(app)
    try:
        # 1. Missing header -> 401; forged seal -> 401 (never echoing token)
        r_missing = requests.get(f"{base_url}/v1/cases/GF-017", timeout=10)
        assert r_missing.status_code == 401

        r_forged = requests.get(
            f"{base_url}/v1/cases/GF-017",
            headers={CONTEXT_HEADER: tok_forged},
            timeout=10,
        )
        assert r_forged.status_code == 401
        assert tok_forged not in r_forged.text

        # 2. Wrong role (ingest / config) -> 403 on HTTP, exit 3 on CLI
        for wrong_tok in (tok_ingest, tok_config):
            r_wrong = requests.get(
                f"{base_url}/v1/cases/GF-017",
                headers={CONTEXT_HEADER: wrong_tok},
                timeout=10,
            )
            assert r_wrong.status_code == 403
            err_buf = io.StringIO()
            assert (
                run_cli(
                    ["case", "show", "GF-017"],
                    service=service,
                    authority=auth,
                    context_token=wrong_tok,
                    stderr=err_buf,
                )
                == 3
            )

        # 3. Cross-tenant read (TENANT-B) vs nonexistent case (DEMO/GF-999) vs pre-existence cutoff:
        #    MUST return identical non-disclosing 404 body on HTTP and identical exit 4 on CLI
        r_cross = requests.get(
            f"{base_url}/v1/cases/GF-017",
            params={"as_of": gf017["snapshot_1_as_of"]},
            headers={CONTEXT_HEADER: tok_other},
            timeout=10,
        )
        r_absent = requests.get(
            f"{base_url}/v1/cases/GF-999",
            params={"as_of": gf017["snapshot_1_as_of"]},
            headers={CONTEXT_HEADER: tok_demo},
            timeout=10,
        )
        r_early = requests.get(
            f"{base_url}/v1/cases/GF-017",
            params={"as_of": "2026-11-03T07:55:00Z"},
            headers={CONTEXT_HEADER: tok_demo},
            timeout=10,
        )
        assert r_cross.status_code == r_absent.status_code == r_early.status_code == 404
        assert r_cross.json() == r_absent.json() == r_early.json()

        err_cross, err_absent = io.StringIO(), io.StringIO()
        assert (
            run_cli(
                ["case", "show", "GF-017", "--as-of", gf017["snapshot_1_as_of"]],
                service=service,
                authority=auth,
                context_token=tok_other,
                stderr=err_cross,
            )
            == 4
        )
        assert (
            run_cli(
                ["case", "show", "GF-999", "--as-of", gf017["snapshot_1_as_of"]],
                service=service,
                authority=auth,
                context_token=tok_demo,
                stderr=err_absent,
            )
            == 4
        )
        assert json.loads(err_cross.getvalue()) == json.loads(err_absent.getvalue())

        # 4. Future as_of past trusted server clock, non-UTC as_of, malformed IDs -> HTTP 400 / CLI exit 2
        for bad_as_of in ("2026-11-03T09:00:00Z", "2026-11-03T08:07:00", "2026-11-03T09:07:00+01:00"):
            r_bad_ts = requests.get(
                f"{base_url}/v1/cases/GF-017",
                params={"as_of": bad_as_of},
                headers={CONTEXT_HEADER: tok_demo},
                timeout=10,
            )
            assert r_bad_ts.status_code == 400
            assert (
                run_cli(
                    ["case", "show", "GF-017", "--as-of", bad_as_of],
                    service=service,
                    authority=auth,
                    context_token=tok_demo,
                    stderr=io.StringIO(),
                )
                == 2
            )

        r_bad_policy = requests.get(
            f"{base_url}/v1/cases/GF-017",
            params={"policy_revision": "bad policy!"},
            headers={CONTEXT_HEADER: tok_demo},
            timeout=10,
        )
        assert r_bad_policy.status_code == 400
        assert (
            run_cli(
                ["case", "show", "GF-017", "--policy", "bad policy!"],
                service=service,
                authority=auth,
                context_token=tok_demo,
                stderr=io.StringIO(),
            )
            == 2
        )

        # Filtered feeds status CLI == HTTP parity
        r_feeds_sub = requests.get(
            f"{base_url}/v1/health/feeds",
            params={"source": ["demo-verify", "demo-bank"], "as_of": gf017["snapshot_1_as_of"]},
            headers={CONTEXT_HEADER: tok_demo},
            timeout=10,
        )
        assert r_feeds_sub.status_code == 200
        cli_feeds_sub = io.StringIO()
        assert (
            run_cli(
                [
                    "feeds",
                    "status",
                    "--source",
                    "demo-verify",
                    "--source",
                    "demo-bank",
                    "--as-of",
                    gf017["snapshot_1_as_of"],
                ],
                service=service,
                authority=auth,
                context_token=tok_demo,
                stdout=cli_feeds_sub,
            )
            == 0
        )
        assert json.loads(cli_feeds_sub.getvalue()) == r_feeds_sub.json()
        assert [f["source"] for f in r_feeds_sub.json()["feeds"]] == ["demo-bank", "demo-verify"]

        # 5. Unmapped policy returns explicit UNMAPPED identically across HTTP & CLI
        r_unmap = requests.get(
            f"{base_url}/v1/cases/GF-017",
            params={"as_of": gf017["snapshot_1_as_of"], "policy_revision": "UNKNOWN-PAY@9"},
            headers={CONTEXT_HEADER: tok_demo},
            timeout=10,
        )
        assert r_unmap.status_code == 200
        cli_unmap_out = io.StringIO()
        assert (
            run_cli(
                [
                    "case",
                    "show",
                    "GF-017",
                    "--as-of",
                    gf017["snapshot_1_as_of"],
                    "--policy",
                    "UNKNOWN-PAY@9",
                ],
                service=service,
                authority=auth,
                context_token=tok_demo,
                stdout=cli_unmap_out,
            )
            == 0
        )
        assert json.loads(cli_unmap_out.getvalue()) == r_unmap.json()
        assert r_unmap.json()["policy"]["policy_status"] == "unmapped"
        assert all(c["outcome"] == "UNMAPPED" for c in r_unmap.json()["control_assessments"])

        # 6. Write attempt rejected (405 Method Not Allowed) & invalid CLI flags rejected (exit 2)
        r_post = requests.post(
            f"{base_url}/v1/cases/GF-017",
            headers={CONTEXT_HEADER: tok_demo},
            json={"mutate": True},
            timeout=10,
        )
        assert r_post.status_code == 405
        assert (
            run_cli(
                ["case", "show", "GF-017", "--sql", "SELECT 1"],
                service=service,
                authority=auth,
                context_token=tok_demo,
                stderr=io.StringIO(),
            )
            == 2
        )

        # 7. Trusted clock expiry rejects historical as_of queries on BOTH HTTP and CLI
        clock.set(t_snap1 + timedelta(seconds=601))
        r_expired = requests.get(
            f"{base_url}/v1/cases/GF-017",
            params={"as_of": gf017["snapshot_1_as_of"]},
            headers={CONTEXT_HEADER: tok_demo},
            timeout=10,
        )
        assert r_expired.status_code == 401
        assert (
            run_cli(
                ["case", "show", "GF-017", "--as-of", gf017["snapshot_1_as_of"]],
                service=service,
                authority=auth,
                context_token=tok_demo,
                stderr=io.StringIO(),
            )
            == 3
        )
    finally:
        _stop_loopback_server(server, thread)


def test_historical_finding_aliases_from_0001_migration_resolve_identically_via_cli_and_http(
    pg_cluster_p4: dict,
    slice_fixtures: dict,
) -> None:
    """M-01 preservation: populated 0001->0004 consolidated aliases resolve identically over HTTP & CLI."""
    cid = pg_cluster_p4["cid"]
    port = pg_cluster_p4["port"]
    admin_user = pg_cluster_p4["admin_user"]
    admin_pw = pg_cluster_p4["admin_pw"]
    alias_db = "gft_phase04_alias_" + secrets.token_hex(4)

    created = subprocess.run(
        ["docker", "exec", cid, "createdb", "-U", admin_user, alias_db],
        capture_output=True, text=True, timeout=30, check=False,
    )
    assert created.returncode == 0, created.stderr

    alias_admin_url = _pg_url(admin_user, admin_pw, port, alias_db)
    alias_reader_url = _pg_url(
        "gft_reader_role", pg_cluster_p4["role_pws"]["gft_reader_role"], port, alias_db
    )
    alias_admin = create_engine(alias_admin_url)
    alias_reader = create_engine(alias_reader_url)
    try:
        # Migrate isolated temp DB to 0001, seed populated legacy conflict duplicates, upgrade -> head (0004)
        _run_alembic(alias_admin_url, "upgrade", "0001_initial_storage")
        ev_req = slice_fixtures["case_gf017"]["snapshot_1_events"][3]
        ev_hash = "a" * 64
        conflict_hash = "b" * 64
        with alias_admin.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO evidence.observable_events "
                    "(tenant_id, source, event_id, event_type, schema_version, "
                    "occurred_at, received_at, available_at, trace_id, subject_ref, "
                    "session_ref, intent_ref, payload_sha256, payload_json) VALUES "
                    "('DEMO', 'demo-bank', 'EV-104', 'transfer.requested', '1.0', "
                    "'2026-11-03T08:03:00Z', '2026-11-03T08:03:02Z', '2026-11-03T08:03:02Z', "
                    "'GF-017', 'S-017', 'SE-2', 'I-017', :eh, CAST(:pj AS jsonb))"
                ),
                {"eh": ev_hash, "pj": json.dumps(ev_req)},
            )
            conn.execute(
                text(
                    "INSERT INTO operations.quality_findings "
                    "(finding_id, tenant_id, source, event_id, finding_type, "
                    "existing_payload_sha256, conflicting_payload_sha256, detected_at, status) VALUES "
                    "('QF-ORIG-A1', 'DEMO', 'demo-bank', 'EV-104', 'CONFLICTING_DUPLICATE', :eh, :ch, '2026-11-03T08:04:00Z', 'open'), "
                    "('QF-ORIG-A2', 'DEMO', 'demo-bank', 'EV-104', 'CONFLICTING_DUPLICATE', :eh, :ch, '2026-11-03T08:05:00Z', 'open'), "
                    "('QF-ORIG-A3', 'DEMO', 'demo-bank', 'EV-104', 'CONFLICTING_DUPLICATE', :eh, :ch, '2026-11-03T08:06:00Z', 'open')"
                ),
                {"eh": ev_hash, "ch": conflict_hash},
            )
            conn.execute(
                text(
                    "INSERT INTO operations.source_watermarks "
                    "(tenant_id, source, last_occurred_at, last_received_at, "
                    "accepted_count, duplicate_count, conflict_count, quarantined_count, updated_at) VALUES "
                    "('DEMO', 'demo-bank', '2026-11-03T08:03:00Z', '2026-11-03T08:03:02Z', 1, 0, 3, 0, '2026-11-03T08:07:00Z')"
                )
            )
        _run_alembic(alias_admin_url, "upgrade", "head")
        apply_role_grants(alias_admin)

        t_eval = datetime(2026, 11, 3, 8, 7, 0, tzinfo=UTC)
        auth = TenantContextAuthority(clock=lambda: t_eval)
        reader_repo = ReaderRepository(alias_reader, auth)
        service = CaseReadService(reader_repo, auth)
        demo_ctx = _issue(auth, "DEMO", "reader")
        other_ctx = _issue(auth, "TENANT-B", "reader")
        tok_demo = encode_execution_context(demo_ctx)
        tok_other = encode_execution_context(other_ctx)

        app = create_read_only_app(service, auth)
        base_url, server, thread = _start_loopback_server(app)
        try:
            # 1. Case response includes canonical finding AND its consolidated historical aliases
            r_case = requests.get(
                f"{base_url}/v1/cases/GF-017",
                params={"as_of": "2026-11-03T08:07:00Z"},
                headers={CONTEXT_HEADER: tok_demo},
                timeout=10,
            )
            assert r_case.status_code == 200
            case_qfs = r_case.json()["quality_findings"]
            assert len(case_qfs) == 1
            assert case_qfs[0]["finding_id"] == "QF-ORIG-A1"
            assert case_qfs[0]["historical_finding_ids"] == ["QF-ORIG-A2", "QF-ORIG-A3"]

            # 2. Resolving historical alias QF-ORIG-A2 works identically via HTTP and CLI
            r_alias = requests.get(
                f"{base_url}/v1/quality-findings/QF-ORIG-A2",
                headers={CONTEXT_HEADER: tok_demo},
                timeout=10,
            )
            assert r_alias.status_code == 200
            cli_out = io.StringIO()
            assert (
                run_cli(
                    ["finding", "resolve", "QF-ORIG-A2", "--format", "json"],
                    service=service,
                    authority=auth,
                    context_token=tok_demo,
                    stdout=cli_out,
                )
                == 0
            )
            alias_json = r_alias.json()
            assert json.loads(cli_out.getvalue()) == alias_json
            assert alias_json["resolved_via_alias"] is True
            assert alias_json["canonical_finding_id"] == "QF-ORIG-A1"
            assert alias_json["historical_finding_ids"] == ["QF-ORIG-A2", "QF-ORIG-A3"]
            assert alias_json["alias_consolidation_migration"] == "0002_phase03a_remediation"

            # 3. Cross-tenant alias resolution returns non-disclosing 404 / exit 4
            r_cross = requests.get(
                f"{base_url}/v1/quality-findings/QF-ORIG-A2",
                headers={CONTEXT_HEADER: tok_other},
                timeout=10,
            )
            assert r_cross.status_code == 404
            assert (
                run_cli(
                    ["finding", "resolve", "QF-ORIG-A2"],
                    service=service,
                    authority=auth,
                    context_token=tok_other,
                    stderr=io.StringIO(),
                )
                == 4
            )
        finally:
            _stop_loopback_server(server, thread)
    finally:
        alias_admin.dispose()
        alias_reader.dispose()
        subprocess.run(
            ["docker", "exec", cid, "dropdb", "-U", admin_user, "--if-exists", alias_db],
            capture_output=True, timeout=30, check=False,
        )
