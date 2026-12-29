"""Phase 04A targeted remediation regression tests (H-01, H-02, H-03, M-01, M-02)."""

from __future__ import annotations

import copy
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
from unittest.mock import Mock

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
    CaseQualityFindingAliasRef,
    CaseQualityFindingRef,
    CaseReadService,
    CaseResponse,
    CaseSourceWatermark,
    CaseTraceBinding,
    CaseTraceRegistry,
    EvidenceIntegrityError,
    FeedHealthResponse,
    VerticalSlicePipeline,
    build_source_watermarks,
    evaluate_deterministic_case,
    validate_case_response_evidence,
)
from geofintrust.cases.service import CaseNotFoundError
from geofintrust.contracts import (
    HistoricalReplayContext,
    IngestionContext,
    ingest_record,
)
from geofintrust.integrations import CONTEXT_HEADER, create_read_only_app
from geofintrust.operator_cli import run_cli
from geofintrust.policies import DEMO_PAY_V1
from geofintrust.storage import (
    ReaderRepository,
    SourceCompletenessSnapshot,
    StorageRepository,
    TenantContextAuthority,
    apply_role_grants,
    canonical_payload_sha256,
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


def _issue(
    authority: TenantContextAuthority,
    tenant_id: str,
    role_scope: str,
    *,
    principal_id: str = "ANALYST-1",
    purpose: str = "phase04a-remediation",
    ttl_seconds: int = 3600,
):
    return authority.issue(
        tenant_id=tenant_id,
        principal_id=principal_id,
        role_scope=role_scope,  # type: ignore[arg-type]
        purpose=purpose,
        ttl_seconds=ttl_seconds,
    )


def _to_rows(events: list[dict]) -> list[dict]:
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
        assert res.status == "accepted" and res.record is not None, res.quarantine
        rows.append(
            {
                "source": res.record.source,
                "event_id": res.record.event_id,
                "payload_sha256": canonical_payload_sha256(res.record),
                "payload_json": res.record.model_dump(mode="json"),
            }
        )
    return rows


def _exact_cutoff_snaps(as_of: datetime, tenant_id: str = "DEMO") -> dict[str, SourceCompletenessSnapshot]:
    return {
        req.source: SourceCompletenessSnapshot(
            tenant_id=tenant_id,
            source=req.source,
            as_of=as_of,
            completeness_status="confirmed",
            complete_through_at=as_of,
            confirmed_at=as_of,
            available_at=as_of,
            manifest_ref=f"MAN-{req.source.upper()}-EXACT",
            is_stale_for_budget=False,
        )
        for req in DEMO_PAY_V1.required_sources
    }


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


def _make_physical_obs(
    event_id: str,
    *,
    occurred_at: str,
    longitude: float,
    latitude: float,
    precision_meters: float | None = 25.0,
    confidence: float | None = 0.95,
    subject_ref: str = "S-017",
    observed_device_ref: str | None = "D-7",
    event_type: str = "physical.estimate",
    physical_position_established: bool = True,
    source: str = "demo-edge",
    trace_id: str = "GF-017",
    endpoint_label: str = "Point",
) -> dict:
    occurred_dt = _parse_utc(occurred_at)
    avail_iso = (occurred_dt + timedelta(seconds=1)).isoformat().replace("+00:00", "Z")
    return {
        "schema_version": "1.0",
        "event_id": event_id,
        "tenant_id": "DEMO",
        "source": source,
        "event_type": event_type,
        "occurred_at": occurred_at,
        "received_at": avail_iso,
        "available_at": avail_iso,
        "trace_id": trace_id,
        "subject_ref": subject_ref,
        "session_ref": "SE-2",
        "observed_device_ref": observed_device_ref,
        "endpoint_label": endpoint_label,
        "proxy_signal": "none",
        "physical_position_established": physical_position_established,
        "longitude": longitude,
        "latitude": latitude,
        "precision_meters": precision_meters,
        "confidence": confidence,
    }


def _make_transfer_event(
    event_id: str,
    event_type: str,
    *,
    occurred_at: str,
    source: str | None = None,
    subject_ref: str = "S-017",
    intent_ref: str = "I-017",
    intent_version: int = 1,
    account_ref: str = "ACC-017",
    beneficiary_ref: str = "BEN-5",
    amount_minor: int = 125000,
    currency: str = "EUR",
    channel: str = "web",
    new_beneficiary: bool = True,
    expires_at: str = "2026-11-03T08:18:00Z",
    trace_id: str = "GF-017",
) -> dict:
    occurred_dt = _parse_utc(occurred_at)
    avail_iso = (occurred_dt + timedelta(seconds=2)).isoformat().replace("+00:00", "Z")
    resolved_source = source or ("demo-verify" if event_type == "transfer.confirmed" else "demo-bank")
    return {
        "schema_version": "1.0",
        "event_id": event_id,
        "tenant_id": "DEMO",
        "source": resolved_source,
        "event_type": event_type,
        "occurred_at": occurred_at,
        "received_at": avail_iso,
        "available_at": avail_iso,
        "trace_id": trace_id,
        "subject_ref": subject_ref,
        "session_ref": "SE-2",
        "intent_ref": intent_ref,
        "intent_version": intent_version,
        "account_ref": account_ref,
        "beneficiary_ref": beneficiary_ref,
        "amount_minor": amount_minor,
        "currency": currency,
        "channel": channel,
        "new_beneficiary": new_beneficiary,
        "expires_at": expires_at,
        "idempotency_key": f"idem-{event_id}",
    }


@pytest.fixture(scope="module")
def slice_fixtures() -> dict:
    return json.loads(SLICE_FIXTURE_PATH.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def phase02_fixtures() -> dict:
    return json.loads(PHASE02_FIXTURE_PATH.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def pg_cluster_p4a() -> Iterator[dict]:
    """Isolated ephemeral loopback PostGIS cluster for Phase 04A live DB verification."""
    _check_docker_policy(shutil.which("docker"), require_live_db=_require_live_db())

    port = _free_loopback_port()
    admin_pw = secrets.token_hex(16)
    role_pws = {
        "gft_ingest_role": secrets.token_hex(16),
        "gft_reader_role": secrets.token_hex(16),
        "gft_config_role": secrets.token_hex(16),
        "gft_eval_role": secrets.token_hex(16),
    }
    db_name = "gft_phase04a_primary"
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
def isolated_p4a_env(pg_cluster_p4a: dict) -> dict:
    admin_engine: Engine = pg_cluster_p4a["engines"]["admin"]
    with admin_engine.begin() as conn:
        conn.execute(text("TRUNCATE " + ", ".join(ALL_TABLES) + " RESTART IDENTITY CASCADE"))
    clock = ManualClock(datetime(2026, 11, 3, 8, 12, 0, tzinfo=UTC))
    signing_key = secrets.token_bytes(32)
    authority = TenantContextAuthority(signing_key=signing_key, clock=clock)
    storage = StorageRepository(pg_cluster_p4a["engines"]["ingest"], authority)
    reader = ReaderRepository(pg_cluster_p4a["engines"]["reader"], authority)
    service = CaseReadService(reader, authority)
    pipeline = VerticalSlicePipeline(storage, service, authority)
    return {
        **pg_cluster_p4a,
        "clock": clock,
        "signing_key": signing_key,
        "authority": authority,
        "storage": storage,
        "reader": reader,
        "service": service,
        "pipeline": pipeline,
    }


# ---------------------------------------------------------------------------
# H-01: Historical Finding Alias Visibility
# ---------------------------------------------------------------------------


def test_identifier_only_alias_rejected_by_rules_model_and_response_validator() -> None:
    from geofintrust.cases.rules import _build_quality_finding_refs

    snap = CaseResponse.model_validate_json(SNAP1_EXPECTED_PATH.read_text(encoding="utf-8"))
    row = {
        "finding_id": "QF-ORIG-A1", "source": "demo-bank", "event_id": "EV-104",
        "finding_type": "CONFLICTING_DUPLICATE", "detected_at": snap.as_of,
        "existing_payload_sha256": "a" * 64, "conflicting_payload_sha256": "b" * 64,
    }
    ids = ("QF-ORIG-A2",)
    for aliases in (ids, ({"historical_finding_id": ids[0]},)):
        with pytest.raises(EvidenceIntegrityError, match="alias"):
            _build_quality_finding_refs(
                quality_finding_rows=[row],
                finding_aliases_by_canonical={"QF-ORIG-A1": aliases},
                as_of=snap.as_of,
            )
    with pytest.raises(ValidationError, match="historical_finding_ids"):
        CaseQualityFindingRef(**row, historical_finding_ids=ids)
    forged = CaseQualityFindingRef(**row).model_copy(update={"historical_finding_ids": ids})
    with pytest.raises(EvidenceIntegrityError, match="alias"):
        validate_case_response_evidence(snap.model_copy(update={"quality_findings": (forged,)}))


def test_h01_rules_and_validator_reject_post_cutoff_findings_and_aliases(
    slice_fixtures: dict,
) -> None:
    """Rules and response validator reject post-cutoff findings, post-cutoff aliases and mismatches."""
    as_of = datetime(2026, 11, 3, 8, 4, 30, tzinfo=UTC)
    auth = TenantContextAuthority(clock=lambda: as_of)
    ctx = _issue(auth, "DEMO", "reader")
    rows = _to_rows([slice_fixtures["case_gf017"]["snapshot_1_events"][3]])
    snaps = _exact_cutoff_snaps(as_of)

    # 1. Post-cutoff canonical finding rejected
    with pytest.raises(EvidenceIntegrityError, match="Post-cutoff quality finding"):
        evaluate_deterministic_case(
            tenant_id="DEMO",
            case_id="GF-017",
            trace_id="GF-017",
            as_of=as_of,
            queried_at=as_of,
            verified_ctx=ctx,
            workload_id="WL-READ-SERVICE",
            raw_event_rows=rows,
            completeness_snapshots=snaps,
            quality_finding_rows=[
                {
                    "finding_id": "QF-FUTURE",
                    "source": "demo-bank",
                    "event_id": "EV-104",
                    "finding_type": "CONFLICTING_DUPLICATE",
                    "detected_at": datetime(2026, 11, 3, 8, 5, 0, tzinfo=UTC),
                    "existing_payload_sha256": "a" * 64,
                    "conflicting_payload_sha256": "b" * 64,
                }
            ],
            finding_aliases_by_canonical={},
        )

    # 2. Post-cutoff historical alias rejected
    with pytest.raises(EvidenceIntegrityError, match="Post-cutoff historical alias"):
        evaluate_deterministic_case(
            tenant_id="DEMO",
            case_id="GF-017",
            trace_id="GF-017",
            as_of=as_of,
            queried_at=as_of,
            verified_ctx=ctx,
            workload_id="WL-READ-SERVICE",
            raw_event_rows=rows,
            completeness_snapshots=snaps,
            quality_finding_rows=[
                {
                    "finding_id": "QF-ORIG-A1",
                    "source": "demo-bank",
                    "event_id": "EV-104",
                    "finding_type": "CONFLICTING_DUPLICATE",
                    "detected_at": datetime(2026, 11, 3, 8, 4, 0, tzinfo=UTC),
                    "existing_payload_sha256": "a" * 64,
                    "conflicting_payload_sha256": "b" * 64,
                }
            ],
            finding_aliases_by_canonical={
                "QF-ORIG-A1": [
                    {
                        "historical_finding_id": "QF-ORIG-A2",
                        "original_detected_at": datetime(2026, 11, 3, 8, 5, 0, tzinfo=UTC),
                        "consolidated_at": datetime(2026, 11, 3, 8, 10, 0, tzinfo=UTC),
                        "consolidation_migration": "0002_phase03a_remediation",
                    }
                ]
            },
        )

    # 3. Mismatched historical_finding_ids vs historical_aliases rejected at model layer
    with pytest.raises(ValidationError, match="historical_finding_ids must match"):
        CaseQualityFindingRef(
            finding_id="QF-ORIG-A1",
            source="demo-bank",
            event_id="EV-104",
            finding_type="CONFLICTING_DUPLICATE",
            detected_at=datetime(2026, 11, 3, 8, 4, 0, tzinfo=UTC),
            existing_payload_sha256="a" * 64,
            conflicting_payload_sha256="b" * 64,
            historical_finding_ids=("QF-OTHER",),
            historical_aliases=(
                CaseQualityFindingAliasRef(
                    historical_finding_id="QF-ORIG-A2",
                    original_detected_at=datetime(2026, 11, 3, 8, 5, 0, tzinfo=UTC),
                    consolidated_at=datetime(2026, 11, 3, 8, 10, 0, tzinfo=UTC),
                    consolidation_migration="0002_phase03a_remediation",
                ),
            ),
        )

    # 4. Validator rejects tampered response carrying future alias original_detected_at
    snap1 = CaseResponse.model_validate(json.loads(SNAP1_EXPECTED_PATH.read_text(encoding="utf-8")))
    tampered_qf = CaseQualityFindingRef(
        finding_id="QF-ORIG-A1",
        source="demo-bank",
        event_id="EV-104",
        finding_type="CONFLICTING_DUPLICATE",
        detected_at=datetime(2026, 11, 3, 8, 4, 0, tzinfo=UTC),
        existing_payload_sha256="a" * 64,
        conflicting_payload_sha256="b" * 64,
        historical_finding_ids=("QF-ORIG-A9",),
        historical_aliases=(
            CaseQualityFindingAliasRef(
                historical_finding_id="QF-ORIG-A9",
                original_detected_at=datetime(2026, 11, 3, 8, 8, 0, tzinfo=UTC),
                consolidated_at=datetime(2026, 11, 3, 8, 10, 0, tzinfo=UTC),
                consolidation_migration="0002_phase03a_remediation",
            ),
        ),
    )
    tampered_resp = snap1.model_copy(update={"quality_findings": (tampered_qf,)})
    with pytest.raises(EvidenceIntegrityError, match="original_detected_at exceeds"):
        validate_case_response_evidence(tampered_resp)


def test_h01_populated_legacy_migration_alias_cutoffs_boundaries_consolidation_and_parity(
    pg_cluster_p4a: dict,
    slice_fixtures: dict,
) -> None:
    """H-01 live legacy 0001->0004 DB: exact boundary cutoffs, consolidation time, HTTP==CLI, auth."""
    cid = pg_cluster_p4a["cid"]
    port = pg_cluster_p4a["port"]
    admin_user = pg_cluster_p4a["admin_user"]
    admin_pw = pg_cluster_p4a["admin_pw"]
    alias_db = "gft_p4a_h01_" + secrets.token_hex(4)

    created = subprocess.run(
        ["docker", "exec", cid, "createdb", "-U", admin_user, alias_db],
        capture_output=True, text=True, timeout=30, check=False,
    )
    assert created.returncode == 0, created.stderr

    alias_admin_url = _pg_url(admin_user, admin_pw, port, alias_db)
    alias_reader_url = _pg_url(
        "gft_reader_role", pg_cluster_p4a["role_pws"]["gft_reader_role"], port, alias_db
    )
    alias_admin = create_engine(alias_admin_url)
    alias_reader = create_engine(alias_reader_url)
    try:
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
                    "INSERT INTO operations.outbox_events "
                    "(outbox_id, tenant_id, topic, aggregate_type, aggregate_id, payload_json, "
                    "created_at, status) VALUES "
                    "('OBX-ORIG-A2', 'DEMO', 'quality.conflict', 'quality_finding', 'QF-ORIG-A2', "
                    "CAST('{\"finding_id\":\"QF-ORIG-A2\",\"event_id\":\"EV-104\"}' AS jsonb), "
                    "'2026-11-03T08:05:00Z', 'pending')"
                )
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

        # Outbox reference to QF-ORIG-A2 remains untouched by consolidation
        with alias_admin.connect() as conn:
            outbox_agg = conn.execute(
                text("SELECT aggregate_id FROM operations.outbox_events WHERE tenant_id = 'DEMO'")
            ).scalar_one()
            assert outbox_agg == "QF-ORIG-A2"

        t_now = datetime(2026, 11, 3, 8, 7, 0, tzinfo=UTC)
        clock = ManualClock(t_now)
        auth = TenantContextAuthority(clock=clock)
        reader_repo = ReaderRepository(alias_reader, auth)
        service = CaseReadService(reader_repo, auth)
        demo_ctx = _issue(auth, "DEMO", "reader", ttl_seconds=300)
        other_ctx = _issue(auth, "TENANT-B", "reader", ttl_seconds=300)
        tok_demo = encode_execution_context(demo_ctx)
        tok_other = encode_execution_context(other_ctx)

        app = create_read_only_app(service, auth)
        base_url, server, thread = _start_loopback_server(app)
        try:
            # Verify every temporal boundary across BOTH HTTP and CLI identically
            expected_matrix: list[tuple[str, list[str], list[str]]] = [
                ("2026-11-03T08:03:30Z", [], []),  # Before canonical A1
                ("2026-11-03T08:04:00Z", ["QF-ORIG-A1"], []),  # Exact canonical A1 boundary
                ("2026-11-03T08:04:30Z", ["QF-ORIG-A1"], []),  # Between A1 and A2
                ("2026-11-03T08:05:00Z", ["QF-ORIG-A1"], ["QF-ORIG-A2"]),  # Exact A2 boundary
                ("2026-11-03T08:05:30Z", ["QF-ORIG-A1"], ["QF-ORIG-A2"]),  # Between A2 and A3
                ("2026-11-03T08:06:00Z", ["QF-ORIG-A1"], ["QF-ORIG-A2", "QF-ORIG-A3"]),  # Exact A3
                ("2026-11-03T08:07:00Z", ["QF-ORIG-A1"], ["QF-ORIG-A2", "QF-ORIG-A3"]),  # After all
            ]
            for cutoff_iso, exp_canon, exp_aliases in expected_matrix:
                r_http = requests.get(
                    f"{base_url}/v1/cases/GF-017",
                    params={"as_of": cutoff_iso},
                    headers={CONTEXT_HEADER: tok_demo},
                    timeout=10,
                )
                assert r_http.status_code == 200, cutoff_iso
                cli_out = io.StringIO()
                assert (
                    run_cli(
                        ["case", "show", "GF-017", "--as-of", cutoff_iso, "--format", "json"],
                        service=service,
                        authority=auth,
                        context_token=tok_demo,
                        stdout=cli_out,
                    )
                    == 0
                )
                payload = r_http.json()
                assert json.loads(cli_out.getvalue()) == payload, cutoff_iso

                qfs = payload["quality_findings"]
                assert [q["finding_id"] for q in qfs] == exp_canon, cutoff_iso
                if exp_canon:
                    assert qfs[0]["historical_finding_ids"] == exp_aliases, cutoff_iso
                    assert [
                        a["historical_finding_id"] for a in qfs[0]["historical_aliases"]
                    ] == exp_aliases, cutoff_iso
                    for alias_obj in qfs[0]["historical_aliases"]:
                        # Original detection time <= cutoff, explicitly distinguished from consolidation
                        orig_dt = _parse_utc(alias_obj["original_detected_at"])
                        cons_dt = _parse_utc(alias_obj["consolidated_at"])
                        assert orig_dt <= _parse_utc(cutoff_iso)
                        assert cons_dt != orig_dt
                        assert alias_obj["consolidation_migration"] == "0002_phase03a_remediation"
                else:
                    assert "CONFLICTING_DUPLICATE_EVIDENCE" not in payload["decision"]["reason_codes"]

            # Repository explicitly distinguishes original_detected_at (cutoff_at) vs consolidated_at
            all_aliases = reader_repo.list_quality_finding_aliases(
                demo_ctx,
                canonical_finding_id="QF-ORIG-A1",
                cutoff_at=datetime(2026, 11, 3, 8, 7, 0, tzinfo=UTC),
            )
            assert [a["historical_finding_id"] for a in all_aliases] == ["QF-ORIG-A2", "QF-ORIG-A3"]
            consolidation_ts = all_aliases[0]["consolidated_at"]
            assert (
                reader_repo.list_quality_finding_aliases(
                    demo_ctx,
                    canonical_finding_id="QF-ORIG-A1",
                    cutoff_at=datetime(2026, 11, 3, 8, 7, 0, tzinfo=UTC),
                    consolidated_as_of=consolidation_ts - timedelta(seconds=1),
                )
                == []
            )
            assert [
                a["historical_finding_id"]
                for a in reader_repo.list_quality_finding_aliases(
                    demo_ctx,
                    canonical_finding_id="QF-ORIG-A1",
                    cutoff_at=datetime(2026, 11, 3, 8, 5, 0, tzinfo=UTC),
                    consolidated_as_of=consolidation_ts,
                )
            ] == ["QF-ORIG-A2"]

            # Current canonical and historical resolution still works identically over HTTP and CLI
            for qid, via_alias in (("QF-ORIG-A1", False), ("QF-ORIG-A2", True), ("QF-ORIG-A3", True)):
                r_res = requests.get(
                    f"{base_url}/v1/quality-findings/{qid}",
                    headers={CONTEXT_HEADER: tok_demo},
                    timeout=10,
                )
                assert r_res.status_code == 200
                cli_res = io.StringIO()
                assert (
                    run_cli(
                        ["finding", "resolve", qid, "--format", "json"],
                        service=service,
                        authority=auth,
                        context_token=tok_demo,
                        stdout=cli_res,
                    )
                    == 0
                )
                assert json.loads(cli_res.getvalue()) == r_res.json()
                assert r_res.json()["canonical_finding_id"] == "QF-ORIG-A1"
                assert r_res.json()["resolved_via_alias"] is via_alias

            # Cross-tenant non-disclosure preserved on both case and finding routes
            r_cross_case = requests.get(
                f"{base_url}/v1/cases/GF-017",
                params={"as_of": "2026-11-03T08:04:30Z"},
                headers={CONTEXT_HEADER: tok_other},
                timeout=10,
            )
            r_cross_find = requests.get(
                f"{base_url}/v1/quality-findings/QF-ORIG-A2",
                headers={CONTEXT_HEADER: tok_other},
                timeout=10,
            )
            assert r_cross_case.status_code == 404
            assert r_cross_find.status_code == 404

            # Trusted-clock authorization: expired token rejected even when as_of is historical!
            clock.set(t_now + timedelta(seconds=301))
            r_exp = requests.get(
                f"{base_url}/v1/cases/GF-017",
                params={"as_of": "2026-11-03T08:04:30Z"},
                headers={CONTEXT_HEADER: tok_demo},
                timeout=10,
            )
            assert r_exp.status_code == 401
            assert (
                run_cli(
                    ["case", "show", "GF-017", "--as-of", "2026-11-03T08:04:30Z"],
                    service=service,
                    authority=auth,
                    context_token=tok_demo,
                    stderr=io.StringIO(),
                )
                == 3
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


# ---------------------------------------------------------------------------
# H-02: Case-to-Trace Evidence Attribution
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("replay", [False, True])
def test_mixed_trace_batch_rejected_before_first_write(slice_fixtures: dict, replay: bool) -> None:
    auth = TenantContextAuthority()
    storage = Mock(spec=StorageRepository)
    storage.ingest_and_store.side_effect = AssertionError("Unexpected live write")
    storage.replay_and_store.side_effect = AssertionError("Unexpected replay write")
    registry = CaseTraceRegistry([CaseTraceBinding(tenant_id="DEMO", case_id="GF-017", trace_id="TR-017")])
    service = CaseReadService(Mock(spec=ReaderRepository), auth, case_trace_registry=registry)
    pipeline = VerticalSlicePipeline(storage, service, auth)
    first, second = slice_fixtures["case_gf017"]["snapshot_1_events"][:2]
    batch = _ingest_tuples([dict(first, trace_id="TR-017"), dict(second, trace_id="GF-018")])
    payload, context = batch[1]
    if replay:
        context = HistoricalReplayContext(
            tenant_id="DEMO", authenticated_source=payload["source"],
            replay_authority="AUTH-DEMO", replay_run_id="RUN-1", replayed_at=auth.current_time(),
        )
    with pytest.raises(CaseNotFoundError):
        pipeline.run_traced_slice(
            ingest_ctx=_issue(auth, "DEMO", "ingest"),
            reader_ctx=_issue(auth, "DEMO", "reader"),
            case_id="GF-017",
            events=[batch[0], (payload, context)],
        )
    assert storage.mock_calls == []


def test_h02_registry_invariants_and_evidence_trace_integrity(slice_fixtures: dict) -> None:
    """CaseTraceRegistry enforces per-tenant bijection; rules & validator enforce trace parity."""
    # 1. Duplicate case or trace binding within same tenant rejected
    with pytest.raises(ValueError, match="Duplicate case-to-trace"):
        CaseTraceRegistry(
            (
                CaseTraceBinding(tenant_id="DEMO", case_id="GF-017", trace_id="TR-017"),
                CaseTraceBinding(tenant_id="DEMO", case_id="GF-017", trace_id="TR-018"),
            )
        )
    with pytest.raises(ValueError, match="Duplicate trace-to-case"):
        CaseTraceRegistry(
            (
                CaseTraceBinding(tenant_id="DEMO", case_id="GF-017", trace_id="TR-017"),
                CaseTraceBinding(tenant_id="DEMO", case_id="GF-018", trace_id="TR-017"),
            )
        )

    # 2. Separate tenants may bind independent identifiers safely
    reg = CaseTraceRegistry(
        (
            CaseTraceBinding(tenant_id="DEMO", case_id="GF-017", trace_id="TR-017"),
            CaseTraceBinding(tenant_id="TENANT-B", case_id="GF-017", trace_id="TR-B-017"),
        )
    )
    assert reg.resolve_trace_id("DEMO", "GF-017") == "TR-017"
    assert reg.resolve_trace_id("DEMO", "GF-017", requested_trace_id="TR-017") == "TR-017"
    assert reg.resolve_trace_id("DEMO", "GF-018") == "GF-018"
    assert reg.resolve_trace_id("TENANT-B", "GF-017") == "TR-B-017"

    for tenant, cid, req_tid in (
        ("DEMO", "GF-018", "GF-017"),
        ("DEMO", "GF-018", "TR-017"),
        ("DEMO", "GF-017", "GF-017"),
        ("DEMO", "TR-017", None),  # Direct lookup using a bound trace_id as case_id blocked
        ("TENANT-B", "GF-017", "TR-017"),
    ):
        with pytest.raises(CaseNotFoundError):
            reg.resolve_trace_id(tenant, cid, requested_trace_id=req_tid)

    # 3. Rules reject mismatched event trace_id
    as_of = _parse_utc(slice_fixtures["case_gf017"]["snapshot_1_as_of"])
    auth = TenantContextAuthority(clock=lambda: as_of)
    ctx = _issue(auth, "DEMO", "reader")
    rows = _to_rows(slice_fixtures["case_gf017"]["snapshot_1_events"])
    with pytest.raises(EvidenceIntegrityError, match="trace_id does not match"):
        evaluate_deterministic_case(
            tenant_id="DEMO",
            case_id="GF-018",
            trace_id="GF-018",
            as_of=as_of,
            queried_at=as_of,
            verified_ctx=ctx,
            workload_id="WL-READ-SERVICE",
            raw_event_rows=rows,  # Events carry trace_id="GF-017"
            completeness_snapshots=_exact_cutoff_snaps(as_of),
            quality_finding_rows=[],
            finding_aliases_by_canonical={},
        )

    # 4. Response validator rejects mismatched evidence_pointer or timeline trace_id
    snap1 = CaseResponse.model_validate(json.loads(SNAP1_EXPECTED_PATH.read_text(encoding="utf-8")))
    bad_ptr = snap1.evidence_pointers[0].model_copy(update={"trace_id": "TR-OTHER"})
    with pytest.raises(EvidenceIntegrityError, match="Evidence pointer trace_id"):
        validate_case_response_evidence(
            snap1.model_copy(update={"evidence_pointers": (bad_ptr, *snap1.evidence_pointers[1:])})
        )
    bad_tl = snap1.timeline[0].model_copy(update={"trace_id": "TR-OTHER"})
    with pytest.raises(EvidenceIntegrityError, match="Timeline entry trace_id"):
        validate_case_response_evidence(
            snap1.model_copy(update={"timeline": (bad_tl, *snap1.timeline[1:])})
        )


def test_h02_live_case_to_trace_attribution_rejects_relabelling_with_http_cli_parity(
    isolated_p4a_env: dict,
    slice_fixtures: dict,
    phase02_fixtures: dict,
) -> None:
    """H-02 live DB: default, server-bound, relabelling, nonexistent, cross-tenant & subprocess."""
    clock: ManualClock = isolated_p4a_env["clock"]
    auth: TenantContextAuthority = isolated_p4a_env["authority"]
    storage: StorageRepository = isolated_p4a_env["storage"]
    reader: ReaderRepository = isolated_p4a_env["reader"]
    service: CaseReadService = isolated_p4a_env["service"]
    pipeline: VerticalSlicePipeline = isolated_p4a_env["pipeline"]

    gf017 = slice_fixtures["case_gf017"]
    gf018 = slice_fixtures["case_gf018_missing_observations"]
    t_as_of = _parse_utc(gf018["as_of"])
    clock.set(t_as_of)

    ingest_demo = _issue(auth, "DEMO", "ingest")
    reader_demo = _issue(auth, "DEMO", "reader")
    reader_other = _issue(auth, "TENANT-B", "reader")
    tok_demo = encode_execution_context(reader_demo)
    tok_other = encode_execution_context(reader_other)

    # A late mismatch must reject the entire batch before either trace is persisted.
    with pytest.raises(CaseNotFoundError):
        pipeline.run_traced_slice(
            ingest_ctx=ingest_demo,
            reader_ctx=reader_demo,
            case_id="GF-017",
            events=_ingest_tuples([gf017["snapshot_1_events"][0], gf018["events"][0]]),
        )
    assert reader.list_events(reader_demo) == []

    # Persist DEMO/GF-017, DEMO/GF-018, and DEMO/TR-017
    for ev in gf017["snapshot_1_events"] + gf018["events"]:
        out = storage.ingest_and_store(
            ev,
            IngestionContext(
                tenant_id="DEMO",
                authenticated_source=ev["source"],
                received_at=_parse_utc(ev["received_at"]),
            ),
            ingest_demo,
        )
        assert out.status == "accepted"

    p2_events = [
        phase02_fixtures["login_event"],
        phase02_fixtures["network_obs_muenster"],
        phase02_fixtures["network_obs_singapore"],
        phase02_fixtures["transfer_requested"],
    ]
    for idx, ev in enumerate(p2_events, start=1):
        cloned = {**ev, "event_id": f"EV-TR-{idx:03d}"}
        out = storage.ingest_and_store(
            cloned,
            IngestionContext(
                tenant_id="DEMO",
                authenticated_source=cloned["source"],
                received_at=_parse_utc(cloned["received_at"]),
            ),
            ingest_demo,
        )
        assert out.status == "accepted"

    # Pipeline rejects mismatched case_id/trace_id before writing or reading
    with pytest.raises(CaseNotFoundError):
        pipeline.run_traced_slice(
            ingest_ctx=ingest_demo,
            reader_ctx=reader_demo,
            case_id="GF-018",
            trace_id="GF-017",
            events=(),
            as_of=t_as_of,
        )

    # Part A: Default unbound service
    app = create_read_only_app(service, auth)
    base_url, server, thread = _start_loopback_server(app)
    try:
        # Valid default associations: omitted trace_id and matching trace_id
        for extra_params, extra_cli in (
            ({}, []),
            ({"trace_id": "GF-017"}, ["--trace-id", "GF-017"]),
        ):
            r_ok = requests.get(
                f"{base_url}/v1/cases/GF-017",
                params={"as_of": gf018["as_of"], **extra_params},
                headers={CONTEXT_HEADER: tok_demo},
                timeout=10,
            )
            assert r_ok.status_code == 200
            cli_out = io.StringIO()
            assert (
                run_cli(
                    ["case", "show", "GF-017", "--as-of", gf018["as_of"], *extra_cli],
                    service=service,
                    authority=auth,
                    context_token=tok_demo,
                    stdout=cli_out,
                )
                == 0
            )
            assert json.loads(cli_out.getvalue()) == r_ok.json()
            assert r_ok.json()["case_id"] == "GF-017"
            assert r_ok.json()["trace_id"] == "GF-017"
            assert r_ok.json()["query_receipt"]["case_id"] == "GF-017"

        # Incorrect same-tenant, nonexistent, and cross-tenant requests MUST be indistinguishable
        rejection_cases = [
            ("GF-018", "GF-017", tok_demo),
            ("GF-017", "GF-018", tok_demo),
            ("GF-017", "TR-017", tok_demo),
            ("GF-999", None, tok_demo),
            ("GF-017", None, tok_other),
            ("GF-017", "GF-017", tok_other),
        ]
        http_404_bodies: list[dict] = []
        cli_4_bodies: list[dict] = []
        for cid, tid, tok in rejection_cases:
            params = {"as_of": gf018["as_of"]}
            argv = ["case", "show", cid, "--as-of", gf018["as_of"]]
            if tid is not None:
                params["trace_id"] = tid
                argv.extend(["--trace-id", tid])
            r_rej = requests.get(
                f"{base_url}/v1/cases/{cid}",
                params=params,
                headers={CONTEXT_HEADER: tok},
                timeout=10,
            )
            assert r_rej.status_code == 404, (cid, tid)
            http_404_bodies.append(r_rej.json())
            err_buf = io.StringIO()
            rc = run_cli(argv, service=service, authority=auth, context_token=tok, stderr=err_buf)
            assert rc == 4, (cid, tid)
            cli_4_bodies.append(json.loads(err_buf.getvalue()))
        assert all(b == http_404_bodies[0] for b in http_404_bodies)
        assert all(b == cli_4_bodies[0] for b in cli_4_bodies)
    finally:
        _stop_loopback_server(server, thread)

    # Part B: Server-owned explicit binding DEMO/GF-017 <-> TR-017 (HTTP, CLI, and subprocess CLI)
    registry = CaseTraceRegistry(
        (CaseTraceBinding(tenant_id="DEMO", case_id="GF-017", trace_id="TR-017"),)
    )
    bound_service = CaseReadService(reader, auth, case_trace_registry=registry)
    bound_app = create_read_only_app(bound_service, auth)
    b_url, b_srv, b_thr = _start_loopback_server(bound_app)
    try:
        # Both omitted trace_id and matching trace_id="TR-017" resolve GF-017 -> TR-017
        r_bound_default = requests.get(
            f"{b_url}/v1/cases/GF-017",
            params={"as_of": gf018["as_of"]},
            headers={CONTEXT_HEADER: tok_demo},
            timeout=10,
        )
        r_bound_explicit = requests.get(
            f"{b_url}/v1/cases/GF-017",
            params={"as_of": gf018["as_of"], "trace_id": "TR-017"},
            headers={CONTEXT_HEADER: tok_demo},
            timeout=10,
        )
        assert r_bound_default.status_code == 200
        assert r_bound_explicit.status_code == 200
        assert r_bound_default.json() == r_bound_explicit.json()
        assert r_bound_default.json()["case_id"] == "GF-017"
        assert r_bound_default.json()["trace_id"] == "TR-017"
        assert [e["evidence_id"] for e in r_bound_default.json()["timeline"]] == [
            "EV-TR-001",
            "EV-TR-002",
            "EV-TR-003",
            "EV-TR-004",
        ]

        cli_bound = io.StringIO()
        assert (
            run_cli(
                ["case", "show", "GF-017", "--as-of", gf018["as_of"], "--trace-id", "TR-017"],
                service=bound_service,
                authority=auth,
                context_token=tok_demo,
                stdout=cli_bound,
            )
            == 0
        )
        assert json.loads(cli_bound.getvalue()) == r_bound_default.json()

        # Real CLI subprocess using trusted GFT_CASE_TRACE_BINDINGS_JSON env var
        live_key = isolated_p4a_env["signing_key"]
        live_auth = TenantContextAuthority(signing_key=live_key)
        live_tok = encode_execution_context(_issue(live_auth, "DEMO", "reader"))
        sub_env = {
            **os.environ,
            "PYTHONPATH": str(ROOT / "src"),
            "GFT_READER_DATABASE_URL": isolated_p4a_env["reader_url"],
            "GFT_CONTEXT_SIGNING_KEY_HEX": live_key.hex(),
            "GFT_EXECUTION_CONTEXT": live_tok,
            "GFT_CASE_TRACE_BINDINGS_JSON": json.dumps(
                [{"tenant_id": "DEMO", "case_id": "GF-017", "trace_id": "TR-017"}]
            ),
        }
        proc_ok = subprocess.run(
            [
                sys.executable, "-m", "geofintrust.operator_cli",
                "case", "show", "GF-017", "--as-of", gf018["as_of"], "--format", "json",
            ],
            cwd=ROOT, env=sub_env, capture_output=True, text=True, timeout=30, check=False,
        )
        assert proc_ok.returncode == 0, proc_ok.stderr
        sub_json = json.loads(proc_ok.stdout)
        assert {k: v for k, v in sub_json.items() if k != "query_receipt"} == {
            k: v for k, v in r_bound_default.json().items() if k != "query_receipt"
        }

        proc_relabel = subprocess.run(
            [
                sys.executable, "-m", "geofintrust.operator_cli",
                "case", "show", "GF-018", "--trace-id", "TR-017", "--as-of", gf018["as_of"],
            ],
            cwd=ROOT, env=sub_env, capture_output=True, text=True, timeout=30, check=False,
        )
        assert proc_relabel.returncode == 4

        # Unbound GF-018 still works; wrong combinations and raw TR-017 bypass all return 404
        assert (
            requests.get(
                f"{b_url}/v1/cases/GF-018",
                params={"as_of": gf018["as_of"]},
                headers={CONTEXT_HEADER: tok_demo},
                timeout=10,
            ).status_code
            == 200
        )
        for cid, tid, tok in (
            ("GF-017", "GF-017", tok_demo),
            ("GF-018", "TR-017", tok_demo),
            ("TR-017", None, tok_demo),
            ("GF-017", "TR-017", tok_other),
        ):
            params = {"as_of": gf018["as_of"]}
            if tid is not None:
                params["trace_id"] = tid
            r_bad = requests.get(
                f"{b_url}/v1/cases/{cid}",
                params=params,
                headers={CONTEXT_HEADER: tok},
                timeout=10,
            )
            assert r_bad.status_code == 404, (cid, tid)
    finally:
        _stop_loopback_server(b_srv, b_thr)


# ---------------------------------------------------------------------------
# H-03: Unsupported Physical Travel Assertions
# ---------------------------------------------------------------------------


def test_h03_physical_travel_rejects_unsupported_and_uncertain_observations(
    slice_fixtures: dict,
) -> None:
    """Physical travel stays unestablished unless strict chronology, attribution & precision hold."""
    as_of = datetime(2026, 11, 3, 8, 12, 0, tzinfo=UTC)
    auth = TenantContextAuthority(clock=lambda: as_of)
    ctx = _issue(auth, "DEMO", "reader")
    login_ev = copy.deepcopy(slice_fixtures["case_gf017"]["snapshot_1_events"][0])
    snaps = _exact_cutoff_snaps(as_of)

    def eval_obs(obs_events: list[dict]) -> CaseResponse:
        return evaluate_deterministic_case(
            tenant_id="DEMO",
            case_id="GF-017",
            trace_id="GF-017",
            as_of=as_of,
            queried_at=as_of,
            verified_ctx=ctx,
            workload_id="WL-READ-SERVICE",
            raw_event_rows=_to_rows([login_ev, *obs_events]),
            completeness_snapshots=snaps,
            quality_finding_rows=[],
            finding_aliases_by_canonical={},
        )

    # 1. Identical timestamps, ~5m apart, 500m uncertainty (exact review repro) -> unestablished
    r_same_ts_close = eval_obs(
        [
            _make_physical_obs(
                "EV-P01", occurred_at="2026-11-03T08:01:00Z",
                longitude=7.62610, latitude=51.96070, precision_meters=500.0, confidence=0.95,
            ),
            _make_physical_obs(
                "EV-P02", occurred_at="2026-11-03T08:01:00Z",
                longitude=7.62617, latitude=51.96070, precision_meters=500.0, confidence=0.95,
            ),
        ]
    )
    assert r_same_ts_close.physical_location_status == "observed"
    assert r_same_ts_close.physical_travel_status == "unestablished"
    assert {c.control_id: c.outcome for c in r_same_ts_close.control_assessments}["C-GEO"] == "PASS"

    # 2. Identical timestamps even 51km apart with tight precision -> unestablished
    r_same_ts_far = eval_obs(
        [
            _make_physical_obs(
                "EV-P03", occurred_at="2026-11-03T08:01:00Z",
                longitude=7.6261, latitude=51.9607, precision_meters=10.0, confidence=0.99,
            ),
            _make_physical_obs(
                "EV-P04", occurred_at="2026-11-03T08:01:00Z",
                longitude=7.4653, latitude=51.5136, precision_meters=10.0, confidence=0.99,
            ),
        ]
    )
    assert r_same_ts_far.physical_travel_status == "unestablished"

    # 3. Overlapping uncertainty regions (strictly later timestamp, 900m & 1050m with 500m radius)
    for label, lat2 in (("900m", 51.96879), ("1050m_margin", 51.97014)):
        r_overlap = eval_obs(
            [
                _make_physical_obs(
                    "EV-OV1", occurred_at="2026-11-03T08:01:00Z",
                    longitude=7.62610, latitude=51.96070, precision_meters=500.0, confidence=0.95,
                ),
                _make_physical_obs(
                    "EV-OV2", occurred_at="2026-11-03T08:05:00Z",
                    longitude=7.62610, latitude=lat2, precision_meters=500.0, confidence=0.95,
                ),
            ]
        )
        assert r_overlap.physical_travel_status == "unestablished", label

    # 4. Missing precision_meters -> unestablished
    r_no_prec = eval_obs(
        [
            _make_physical_obs(
                "EV-NP1", occurred_at="2026-11-03T08:01:00Z",
                longitude=7.6261, latitude=51.9607, precision_meters=None, confidence=0.95,
            ),
            _make_physical_obs(
                "EV-NP2", occurred_at="2026-11-03T08:05:00Z",
                longitude=7.4653, latitude=51.5136, precision_meters=25.0, confidence=0.95,
            ),
        ]
    )
    assert r_no_prec.physical_travel_status == "unestablished"

    # 5. Missing confidence or insufficient confidence (< 0.80) -> unestablished
    for conf_val in (None, 0.79):
        r_low_conf = eval_obs(
            [
                _make_physical_obs(
                    "EV-LC1", occurred_at="2026-11-03T08:01:00Z",
                    longitude=7.6261, latitude=51.9607, precision_meters=25.0, confidence=conf_val,
                ),
                _make_physical_obs(
                    "EV-LC2", occurred_at="2026-11-03T08:05:00Z",
                    longitude=7.4653, latitude=51.5136, precision_meters=25.0, confidence=0.95,
                ),
            ]
        )
        assert r_low_conf.physical_travel_status == "unestablished", conf_val

    # 6. Different subjects (between observations OR mismatching login subject S-017) -> unestablished
    for subj1, subj2 in (("S-017", "S-999"), ("S-999", "S-999")):
        r_subj = eval_obs(
            [
                _make_physical_obs(
                    "EV-SB1", occurred_at="2026-11-03T08:01:00Z",
                    longitude=7.6261, latitude=51.9607, subject_ref=subj1,
                ),
                _make_physical_obs(
                    "EV-SB2", occurred_at="2026-11-03T08:05:00Z",
                    longitude=7.4653, latitude=51.5136, subject_ref=subj2,
                ),
            ]
        )
        assert r_subj.physical_travel_status == "unestablished", (subj1, subj2)

    # 7. Unrelated devices or missing observed_device_ref -> unestablished
    for dev1, dev2 in (("D-7", "D-8"), ("D-7", None), (None, None)):
        r_dev = eval_obs(
            [
                _make_physical_obs(
                    "EV-DV1", occurred_at="2026-11-03T08:01:00Z",
                    longitude=7.6261, latitude=51.9607, observed_device_ref=dev1,
                ),
                _make_physical_obs(
                    "EV-DV2", occurred_at="2026-11-03T08:05:00Z",
                    longitude=7.4653, latitude=51.5136, observed_device_ref=dev2,
                ),
            ]
        )
        assert r_dev.physical_travel_status == "unestablished", (dev1, dev2)

    # 8. Non-personal merchant/processor/ATM locations never establish personal physical travel
    for etype in ("merchant.pos", "processor.event", "atm.terminal"):
        r_non_pers = eval_obs(
            [
                _make_physical_obs(
                    "EV-NPX1", occurred_at="2026-11-03T08:01:00Z",
                    longitude=7.6261, latitude=51.9607, event_type=etype,
                ),
                _make_physical_obs(
                    "EV-NPX2", occurred_at="2026-11-03T08:05:00Z",
                    longitude=7.4653, latitude=51.5136, event_type=etype,
                ),
            ]
        )
        assert r_non_pers.physical_travel_status == "unestablished", etype

    # 9. Network-only observations and VPN endpoint changes -> unknown physical location, unestablished
    net_only = eval_obs(
        [
            copy.deepcopy(slice_fixtures["case_gf017"]["snapshot_1_events"][1]),
            copy.deepcopy(slice_fixtures["case_gf017"]["snapshot_1_events"][2]),
        ]
    )
    assert net_only.physical_location_status == "unknown"
    assert net_only.physical_travel_status == "unestablished"
    assert {c.control_id: c.outcome for c in net_only.control_assessments}["C-GEO"] == "PASS"

    # 10. Missing observations -> unknown / unestablished / C-GEO INSUFFICIENT_EVIDENCE
    r_missing = eval_obs([])
    assert r_missing.physical_location_status == "unknown"
    assert r_missing.physical_travel_status == "unestablished"
    assert (
        {c.control_id: c.outcome for c in r_missing.control_assessments}["C-GEO"]
        == "INSUFFICIENT_EVIDENCE"
    )

    # 11. Coordinate jitter (1m and 50m with 5m precision, within 100m anti-jitter margin)
    for lat2 in (51.96071, 51.96115):
        r_jitter = eval_obs(
            [
                _make_physical_obs(
                    "EV-JT1", occurred_at="2026-11-03T08:01:00Z",
                    longitude=7.62610, latitude=51.96070, precision_meters=5.0, confidence=0.95,
                ),
                _make_physical_obs(
                    "EV-JT2", occurred_at="2026-11-03T08:05:00Z",
                    longitude=7.62610, latitude=lat2, precision_meters=5.0, confidence=0.95,
                ),
            ]
        )
        assert r_jitter.physical_travel_status == "unestablished", lat2

    # 12. Valid sufficiently supported physical.estimate pair (~51 km Münster -> Dortmund)
    r_valid = eval_obs(
        [
            _make_physical_obs(
                "EV-OK1", occurred_at="2026-11-03T08:00:30Z",
                longitude=7.6261, latitude=51.9607, precision_meters=25.0, confidence=0.95,
                endpoint_label="Münster",
            ),
            _make_physical_obs(
                "EV-OK2", occurred_at="2026-11-03T08:05:00Z",
                longitude=7.4653, latitude=51.5136, precision_meters=25.0, confidence=0.95,
                endpoint_label="Dortmund",
            ),
        ]
    )
    assert r_valid.physical_location_status == "observed"
    assert r_valid.physical_travel_status == "observed_physical"
    assert {c.control_id: c.outcome for c in r_valid.control_assessments}["C-GEO"] == "PASS"

    # 13. Validator rejects observed_physical when backed by fewer than 2 physical.estimate pointers
    r_single_phys = eval_obs(
        [
            _make_physical_obs(
                "EV-ONE", occurred_at="2026-11-03T08:01:00Z",
                longitude=7.6261, latitude=51.9607,
            )
        ]
    )
    tampered_obs = r_single_phys.observations_summary.model_copy(
        update={"physical_travel_status": "observed_physical"}
    )
    tampered_resp = r_single_phys.model_copy(
        update={
            "observations_summary": tampered_obs,
            "physical_travel_status": "observed_physical",
        }
    )
    with pytest.raises(EvidenceIntegrityError, match="at least two physical.estimate"):
        validate_case_response_evidence(tampered_resp)


# ---------------------------------------------------------------------------
# M-01: Transfer Intent Consistency with Missing Evidence & Lifecycle Edge Cases
# ---------------------------------------------------------------------------


def test_m01_transfer_missing_request_never_produces_positive_consistency(
    slice_fixtures: dict,
) -> None:
    """Missing transfer.requested returns None (never True) unless orphaned events conflict."""
    as_of = datetime(2026, 11, 3, 8, 12, 0, tzinfo=UTC)
    auth = TenantContextAuthority(clock=lambda: as_of)
    ctx = _issue(auth, "DEMO", "reader")
    login_ev = copy.deepcopy(slice_fixtures["case_gf017"]["snapshot_1_events"][0])
    snaps = _exact_cutoff_snaps(as_of)

    def eval_tx(tx_events: list[dict]) -> CaseResponse:
        return evaluate_deterministic_case(
            tenant_id="DEMO",
            case_id="GF-017",
            trace_id="GF-017",
            as_of=as_of,
            queried_at=as_of,
            verified_ctx=ctx,
            workload_id="WL-READ-SERVICE",
            raw_event_rows=_to_rows([login_ev, *tx_events]),
            completeness_snapshots=snaps,
            quality_finding_rows=[],
            finding_aliases_by_canonical={},
        )

    # 1. Posted-only, confirmation-only, refused-only, reversed-only -> all None & INSUFFICIENT
    for label, ev_type in (
        ("posted_only", "transfer.posted"),
        ("confirmed_only", "transfer.confirmed"),
        ("refused_only", "transfer.refused"),
        ("reversed_only", "transfer.reversed"),
    ):
        resp = eval_tx([_make_transfer_event("EV-M01", ev_type, occurred_at="2026-11-03T08:05:00Z")])
        assert resp.transfer_summary.intent_binding_consistent is None, label
        assert resp.transfer_summary.verification_matched is None, label
        assert (
            {c.control_id: c.outcome for c in resp.control_assessments}["C-VERIFY"]
            == "INSUFFICIENT_EVIDENCE"
        ), label
        assert "MISSING_TRANSFER_INTENT" in resp.decision.reason_codes, label
        assert resp.decision.decision == "review", label

    # 2. Matching confirmation + posted without request -> still None & INSUFFICIENT_EVIDENCE
    resp_cp_no_req = eval_tx(
        [
            _make_transfer_event("EV-C1", "transfer.confirmed", occurred_at="2026-11-03T08:04:00Z"),
            _make_transfer_event("EV-P1", "transfer.posted", occurred_at="2026-11-03T08:05:00Z"),
        ]
    )
    assert resp_cp_no_req.transfer_summary.intent_binding_consistent is None
    assert resp_cp_no_req.transfer_summary.verification_matched is None
    assert (
        {c.control_id: c.outcome for c in resp_cp_no_req.control_assessments}["C-VERIFY"]
        == "INSUFFICIENT_EVIDENCE"
    )

    # 3. Conflicting confirmation + posted without request (mismatched amount OR late conf) -> False & CONFLICT
    for label, conf_kwargs in (
        ("amount_mismatch", {"amount_minor": 125001, "occurred_at": "2026-11-03T08:04:00Z"}),
        ("conf_after_post", {"amount_minor": 125000, "occurred_at": "2026-11-03T08:06:00Z"}),
    ):
        resp_cf = eval_tx(
            [
                _make_transfer_event("EV-C1", "transfer.confirmed", **conf_kwargs),
                _make_transfer_event("EV-P1", "transfer.posted", occurred_at="2026-11-03T08:05:00Z"),
            ]
        )
        assert resp_cf.transfer_summary.intent_binding_consistent is False, label
        assert resp_cf.transfer_summary.verification_matched is False, label
        assert (
            {c.control_id: c.outcome for c in resp_cf.control_assessments}["C-VERIFY"] == "CONFLICT"
        ), label

    # 4. Multiple confirmations without request -> verification_matched=False & CONFLICT
    resp_multi_conf = eval_tx(
        [
            _make_transfer_event("EV-C1", "transfer.confirmed", occurred_at="2026-11-03T08:04:00Z"),
            _make_transfer_event("EV-C2", "transfer.confirmed", occurred_at="2026-11-03T08:04:30Z"),
        ]
    )
    assert resp_multi_conf.transfer_summary.verification_matched is False
    assert (
        {c.control_id: c.outcome for c in resp_multi_conf.control_assessments}["C-VERIFY"]
        == "CONFLICT"
    )

    # 5. Simultaneous posting + refusal without request -> False & CONFLICT
    resp_pr = eval_tx(
        [
            _make_transfer_event("EV-P1", "transfer.posted", occurred_at="2026-11-03T08:05:00Z"),
            _make_transfer_event("EV-R1", "transfer.refused", occurred_at="2026-11-03T08:05:10Z"),
        ]
    )
    assert resp_pr.transfer_summary.intent_binding_consistent is False
    assert {c.control_id: c.outcome for c in resp_pr.control_assessments}["C-VERIFY"] == "CONFLICT"


def test_m01_transfer_lifecycle_edge_cases_with_request_present(slice_fixtures: dict) -> None:
    """Comprehensive intent binding, confirmation, posting, refusal and reversal edge cases."""
    as_of = datetime(2026, 11, 3, 8, 25, 0, tzinfo=UTC)
    auth = TenantContextAuthority(clock=lambda: as_of)
    ctx = _issue(auth, "DEMO", "reader")
    login_ev = copy.deepcopy(slice_fixtures["case_gf017"]["snapshot_1_events"][0])
    net_ev = copy.deepcopy(slice_fixtures["case_gf017"]["snapshot_1_events"][1])
    snaps = _exact_cutoff_snaps(as_of)

    def eval_tx(tx_events: list[dict]) -> CaseResponse:
        return evaluate_deterministic_case(
            tenant_id="DEMO",
            case_id="GF-017",
            trace_id="GF-017",
            as_of=as_of,
            queried_at=as_of,
            verified_ctx=ctx,
            workload_id="WL-READ-SERVICE",
            raw_event_rows=_to_rows([login_ev, net_ev, *tx_events]),
            completeness_snapshots=snaps,
            quality_finding_rows=[],
            finding_aliases_by_canonical={},
        )

    req = _make_transfer_event("EV-REQ", "transfer.requested", occurred_at="2026-11-03T08:03:00Z")
    conf = _make_transfer_event("EV-CNF", "transfer.confirmed", occurred_at="2026-11-03T08:04:00Z")
    post = _make_transfer_event("EV-PST", "transfer.posted", occurred_at="2026-11-03T08:05:00Z")

    # 1. Request-only -> intent_binding_consistent is None
    r_req_only = eval_tx([req])
    assert r_req_only.transfer_summary.intent_binding_consistent is None
    assert r_req_only.transfer_summary.verification_matched is None
    assert (
        {c.control_id: c.outcome for c in r_req_only.control_assessments}["C-VERIFY"]
        == "INSUFFICIENT_EVIDENCE"
    )

    # 2. Valid matching request + confirmation + posting -> True / True / PASS
    r_valid = eval_tx([req, conf, post])
    assert r_valid.transfer_summary.intent_binding_consistent is True
    assert r_valid.transfer_summary.verification_matched is True
    assert {c.control_id: c.outcome for c in r_valid.control_assessments}["C-VERIFY"] == "PASS"

    # 3. Mismatched posting across EVERY binding attribute and timing boundary -> False & FAIL
    mismatches = [
        ("intent_ref", {"intent_ref": "I-999"}),
        ("account_ref", {"account_ref": "ACC-999"}),
        ("beneficiary_ref", {"beneficiary_ref": "BEN-999"}),
        ("amount_minor", {"amount_minor": 125001}),
        ("currency", {"currency": "USD"}),
        ("intent_version", {"intent_version": 2}),
        ("subject_ref", {"subject_ref": "S-999"}),
        ("posted_before_req", {"occurred_at": "2026-11-03T08:02:00Z"}),
        (
            "posted_after_expiry",
            {"occurred_at": "2026-11-03T08:19:00Z", "expires_at": "2026-11-03T08:30:00Z"},
        ),
    ]
    for label, override in mismatches:
        bad_post = _make_transfer_event(
            "EV-BADP",
            "transfer.posted",
            occurred_at=override.pop("occurred_at", "2026-11-03T08:05:00Z"),
            **override,
        )
        r_bad = eval_tx([req, conf, bad_post])
        assert r_bad.transfer_summary.intent_binding_consistent is False, label
        assert {c.control_id: c.outcome for c in r_bad.control_assessments}["C-VERIFY"] == "FAIL", (
            label
        )
        assert "INCOMPATIBLE_TRANSFER_EXECUTION" in r_bad.decision.reason_codes, label

    # 4. Multiple conflicting requests -> False & CONFLICT
    req_conflict = _make_transfer_event(
        "EV-REQ2", "transfer.requested", occurred_at="2026-11-03T08:03:10Z", amount_minor=200000
    )
    r_mreq = eval_tx([req, req_conflict, conf, post])
    assert r_mreq.transfer_summary.intent_binding_consistent is False
    assert {c.control_id: c.outcome for c in r_mreq.control_assessments}["C-VERIFY"] == "CONFLICT"
    assert "CONFLICTING_TRANSFER_REQUEST" in r_mreq.decision.reason_codes

    # 5. Double posting for same intent -> False & CONFLICT
    post2 = _make_transfer_event("EV-PST2", "transfer.posted", occurred_at="2026-11-03T08:05:30Z")
    r_dbl = eval_tx([req, conf, post, post2])
    assert r_dbl.transfer_summary.intent_binding_consistent is False
    assert {c.control_id: c.outcome for c in r_dbl.control_assessments}["C-VERIFY"] == "CONFLICT"
    assert "CONFLICTING_TRANSFER_LIFECYCLE" in r_dbl.decision.reason_codes

    # 6. Confirmation timing conflicts (after post, before request, after expiry, duplicate conf)
    for label, c_events in (
        (
            "conf_after_post",
            [_make_transfer_event("EV-C", "transfer.confirmed", occurred_at="2026-11-03T08:05:30Z")],
        ),
        (
            "conf_before_req",
            [_make_transfer_event("EV-C", "transfer.confirmed", occurred_at="2026-11-03T08:02:00Z")],
        ),
        (
            "conf_expired",
            [
                _make_transfer_event(
                    "EV-C",
                    "transfer.confirmed",
                    occurred_at="2026-11-03T08:19:00Z",
                    expires_at="2026-11-03T08:30:00Z",
                )
            ],
        ),
        (
            "two_confs",
            [
                conf,
                _make_transfer_event("EV-C2", "transfer.confirmed", occurred_at="2026-11-03T08:04:10Z"),
            ],
        ),
    ):
        r_tc = eval_tx([req, *c_events, post])
        assert r_tc.transfer_summary.verification_matched is False, label
        assert {c.control_id: c.outcome for c in r_tc.control_assessments}["C-VERIFY"] == "CONFLICT", (
            label
        )
        assert "CONFLICTING_VERIFICATION_PROOF" in r_tc.decision.reason_codes, label

    # 7. Request + matching refusal (no post, no conf) -> True, status=refused, C-VERIFY=NOT_APPLICABLE
    refusal = _make_transfer_event("EV-REF", "transfer.refused", occurred_at="2026-11-03T08:04:30Z")
    r_ref = eval_tx([req, refusal])
    assert r_ref.transfer_summary.status == "refused"
    assert r_ref.transfer_summary.intent_binding_consistent is True
    assert {c.control_id: c.outcome for c in r_ref.control_assessments}["C-VERIFY"] == "NOT_APPLICABLE"

    # 8. Simultaneous posting + refusal -> False & CONFLICT
    r_pr = eval_tx([req, conf, post, refusal])
    assert r_pr.transfer_summary.intent_binding_consistent is False
    assert {c.control_id: c.outcome for c in r_pr.control_assessments}["C-VERIFY"] == "CONFLICT"

    # 9. Request + matching post + matching reversal after post -> True, status=reversed
    reversal = _make_transfer_event("EV-REV", "transfer.reversed", occurred_at="2026-11-03T08:06:00Z")
    r_rev_ok = eval_tx([req, conf, post, reversal])
    assert r_rev_ok.transfer_summary.status == "reversed"
    assert r_rev_ok.transfer_summary.intent_binding_consistent is True
    assert {c.control_id: c.outcome for c in r_rev_ok.control_assessments}["C-VERIFY"] == "PASS"

    # 10. Reversal before posting -> False & CONFLICT
    early_rev = _make_transfer_event("EV-REV-E", "transfer.reversed", occurred_at="2026-11-03T08:04:30Z")
    r_rev_early = eval_tx([req, conf, post, early_rev])
    assert r_rev_early.transfer_summary.intent_binding_consistent is False
    assert {c.control_id: c.outcome for c in r_rev_early.control_assessments}["C-VERIFY"] == "CONFLICT"

    # 11. Request + reversal without posting (even for known beneficiary) -> None, never allow
    known_req = _make_transfer_event(
        "EV-KREQ", "transfer.requested", occurred_at="2026-11-03T08:03:00Z", new_beneficiary=False
    )
    known_rev = _make_transfer_event(
        "EV-KREV", "transfer.reversed", occurred_at="2026-11-03T08:06:00Z", new_beneficiary=False
    )
    r_rev_no_post = eval_tx([known_req, known_rev])
    assert r_rev_no_post.transfer_summary.intent_binding_consistent is None
    assert "MISSING_TRANSFER_POSTING" in r_rev_no_post.decision.reason_codes
    assert r_rev_no_post.decision.decision == "review"


# ---------------------------------------------------------------------------
# M-02: Source Completeness Versus Freshness
# ---------------------------------------------------------------------------


def test_m02_source_completeness_vs_freshness_contract_and_rules(slice_fixtures: dict) -> None:
    """Distinguish freshness from exact cutoff completeness across watermarks, rules and models."""
    as_of = datetime(2026, 11, 3, 8, 12, 0, tzinfo=UTC)
    auth = TenantContextAuthority(clock=lambda: as_of)
    ctx = _issue(auth, "DEMO", "reader")
    gf017 = slice_fixtures["case_gf017"]
    known_events = [
        copy.deepcopy(gf017["snapshot_1_events"][0]),
        copy.deepcopy(gf017["snapshot_1_events"][1]),
        {**copy.deepcopy(gf017["snapshot_1_events"][3]), "new_beneficiary": False},
    ]

    # 1. Exact cutoff (0s gap across all 4 sources) -> complete_for_cutoff & allow
    exact_snaps = _exact_cutoff_snaps(as_of)
    r_exact = evaluate_deterministic_case(
        tenant_id="DEMO",
        case_id="GF-017",
        trace_id="GF-017",
        as_of=as_of,
        queried_at=as_of,
        verified_ctx=ctx,
        workload_id="WL-READ-SERVICE",
        raw_event_rows=_to_rows(known_events),
        completeness_snapshots=exact_snaps,
        quality_finding_rows=[],
        finding_aliases_by_canonical={},
    )
    assert r_exact.completeness_summary == "complete_for_cutoff"
    assert r_exact.effective_complete_through_at == as_of
    assert all(w.covers_cutoff and w.coverage_gap_seconds == 0.0 for w in r_exact.source_watermarks)
    assert r_exact.decision.decision == "allow"

    # 2. Small within-budget gaps (30s and 1s) -> fresh_partial_coverage (NEVER complete_for_cutoff)
    for gap_s in (30, 1):
        mixed = dict(exact_snaps)
        mixed["demo-verify"] = SourceCompletenessSnapshot(
            tenant_id="DEMO",
            source="demo-verify",
            as_of=as_of,
            completeness_status="confirmed",
            complete_through_at=as_of - timedelta(seconds=gap_s),
            confirmed_at=as_of,
            available_at=as_of,
            manifest_ref=f"MAN-GAP-{gap_s}",
            is_stale_for_budget=False,
        )
        r_gap = evaluate_deterministic_case(
            tenant_id="DEMO",
            case_id="GF-017",
            trace_id="GF-017",
            as_of=as_of,
            queried_at=as_of,
            verified_ctx=ctx,
            workload_id="WL-READ-SERVICE",
            raw_event_rows=_to_rows(known_events),
            completeness_snapshots=mixed,
            quality_finding_rows=[],
            finding_aliases_by_canonical={},
        )
        assert r_gap.completeness_summary == "fresh_partial_coverage", gap_s
        assert r_gap.effective_complete_through_at == as_of - timedelta(seconds=gap_s)
        wm_v = {w.source: w for w in r_gap.source_watermarks}["demo-verify"]
        assert wm_v.covers_cutoff is False
        assert wm_v.coverage_gap_seconds == float(gap_s)
        assert "SOURCE_COMPLETENESS_PARTIAL_FOR_CUTOFF" in r_gap.decision.reason_codes
        assert any(g.gap_code == "CUTOFF_COVERAGE_GAP_WITHIN_BUDGET" for g in r_gap.missing_evidence)
        assert r_gap.decision.decision == "review"
        assert r_gap.decision.uncertainty is not None and r_exact.decision.uncertainty is not None
        assert r_gap.decision.uncertainty > r_exact.decision.uncertainty

    # 3. Mixed stale (budget stale OR persisted status='stale') -> partial_or_stale
    for label, stale_snap in (
        (
            "budget_stale",
            SourceCompletenessSnapshot(
                tenant_id="DEMO",
                source="demo-verify",
                as_of=as_of,
                completeness_status="confirmed",
                complete_through_at=as_of - timedelta(seconds=240),
                confirmed_at=as_of - timedelta(seconds=235),
                available_at=as_of,
                manifest_ref="MAN-STALE-1",
                is_stale_for_budget=True,
            ),
        ),
        (
            "persisted_stale",
            SourceCompletenessSnapshot(
                tenant_id="DEMO",
                source="demo-verify",
                as_of=as_of,
                completeness_status="stale",
                complete_through_at=as_of,
                confirmed_at=as_of,
                available_at=as_of,
                manifest_ref="MAN-STALE-2",
                is_stale_for_budget=False,
            ),
        ),
    ):
        mixed_stale = {**exact_snaps, "demo-verify": stale_snap}
        wms, eff, summary = build_source_watermarks(
            policy=DEMO_PAY_V1,
            observed_sources=("demo-idp", "demo-edge", "demo-bank"),
            completeness_snapshots=mixed_stale,
            as_of=as_of,
        )
        assert summary == "partial_or_stale", label
        assert eff == stale_snap.complete_through_at
        assert {w.source: w for w in wms}["demo-verify"].covers_cutoff is False

    # 4. Mixed unknown (3 exact + 1 unknown) -> incomplete_unknown
    mixed_unknown = {k: v for k, v in exact_snaps.items() if k != "demo-verify"}
    _, eff_unk, sum_unk = build_source_watermarks(
        policy=DEMO_PAY_V1,
        observed_sources=("demo-idp", "demo-edge", "demo-bank"),
        completeness_snapshots=mixed_unknown,
        as_of=as_of,
    )
    assert sum_unk == "incomplete_unknown"
    assert eff_unk is None

    # 5. Model contract invariants prevent claiming complete_for_cutoff or covers_cutoff falsely
    with pytest.raises(ValidationError, match="covers_cutoff=True"):
        CaseSourceWatermark(
            source="demo-verify",
            source_role="verification",
            as_of=as_of,
            completeness_status="confirmed",
            complete_through_at=as_of - timedelta(seconds=30),
            confirmed_at=as_of,
            available_at=as_of,
            covers_cutoff=True,
            coverage_gap_seconds=30.0,
        )
    with pytest.raises(ValidationError, match="complete_through_at=None"):
        CaseSourceWatermark(
            source="demo-verify",
            source_role="verification",
            as_of=as_of,
            completeness_status="unknown",
            complete_through_at=None,
            covers_cutoff=True,
        )
    snap2 = CaseResponse.model_validate(json.loads(SNAP2_EXPECTED_PATH.read_text(encoding="utf-8")))
    with pytest.raises(ValidationError, match="complete_for_cutoff"):
        CaseResponse.model_validate(
            {**snap2.model_dump(mode="json"), "completeness_summary": "complete_for_cutoff"}
        )
    with pytest.raises(ValidationError, match="complete_for_cutoff"):
        FeedHealthResponse(
            tenant_id="DEMO",
            as_of=as_of,
            queried_at=as_of,
            effective_complete_through_at=as_of - timedelta(seconds=10),
            completeness_summary="complete_for_cutoff",
            covers_cutoff=True,
            feeds=(),
        )
    with pytest.raises(ValidationError, match="covers_cutoff must agree"):
        FeedHealthResponse(
            tenant_id="DEMO",
            as_of=as_of,
            queried_at=as_of,
            effective_complete_through_at=as_of - timedelta(seconds=10),
            completeness_summary="fresh_partial_coverage",
            covers_cutoff=True,
            feeds=(),
        )


def test_m02_live_feed_health_and_case_completeness_exact_partial_stale_unknown_and_backdated_h01(
    isolated_p4a_env: dict,
    slice_fixtures: dict,
) -> None:
    """M-02 live DB HTTP & CLI: unknown, partial gap, exact cutoff and backdated H-01 preservation."""
    clock: ManualClock = isolated_p4a_env["clock"]
    auth: TenantContextAuthority = isolated_p4a_env["authority"]
    storage: StorageRepository = isolated_p4a_env["storage"]
    service: CaseReadService = isolated_p4a_env["service"]
    pipeline: VerticalSlicePipeline = isolated_p4a_env["pipeline"]

    gf017 = slice_fixtures["case_gf017"]
    t_0812 = _parse_utc(gf017["snapshot_2_as_of"])
    clock.set(t_0812)

    ingest_ctx = _issue(auth, "DEMO", "ingest", ttl_seconds=7200)
    reader_ctx = _issue(auth, "DEMO", "reader", ttl_seconds=7200)
    token = encode_execution_context(reader_ctx)

    # Ingest all GF-017 events with zero completeness confirmations first -> unknown
    pipeline.run_traced_slice(
        ingest_ctx=ingest_ctx,
        reader_ctx=reader_ctx,
        case_id="GF-017",
        events=_ingest_tuples(gf017["snapshot_1_events"] + gf017["snapshot_2_events"]),
        completeness_confirmations=(),
        as_of=t_0812,
    )

    app = create_read_only_app(service, auth)
    base_url, server, thread = _start_loopback_server(app)
    try:
        # 1. Unknown feeds -> incomplete_unknown on BOTH feeds and case endpoints
        r_unk = requests.get(
            f"{base_url}/v1/health/feeds",
            params={"as_of": gf017["snapshot_2_as_of"]},
            headers={CONTEXT_HEADER: token},
            timeout=10,
        )
        assert r_unk.status_code == 200
        assert r_unk.json()["completeness_summary"] == "incomplete_unknown"
        assert r_unk.json()["covers_cutoff"] is False
        assert r_unk.json()["effective_complete_through_at"] is None

        # 2. Record snapshot 2 confirmations (within freshness budget, 30s gap at 08:11:30Z)
        for item in gf017["snapshot_2_completeness"]:
            storage.confirm_source_completeness(
                ingest_ctx,
                source=item["source"],
                complete_through_at=_parse_utc(item["complete_through_at"]),
                manifest_ref=item["manifest_ref"],
                confirmed_at=_parse_utc(item["confirmed_at"]),
            )

        r_part_feeds = requests.get(
            f"{base_url}/v1/health/feeds",
            params={"as_of": gf017["snapshot_2_as_of"]},
            headers={CONTEXT_HEADER: token},
            timeout=10,
        )
        r_part_case = requests.get(
            f"{base_url}/v1/cases/GF-017",
            params={"as_of": gf017["snapshot_2_as_of"]},
            headers={CONTEXT_HEADER: token},
            timeout=10,
        )
        assert r_part_feeds.status_code == 200 and r_part_case.status_code == 200
        assert r_part_feeds.json()["completeness_summary"] == "fresh_partial_coverage"
        assert r_part_feeds.json()["covers_cutoff"] is False
        assert r_part_feeds.json()["effective_complete_through_at"] == "2026-11-03T08:11:30Z"
        assert r_part_case.json()["completeness_summary"] == "fresh_partial_coverage"

        cli_feeds = io.StringIO()
        assert (
            run_cli(
                ["feeds", "status", "--as-of", gf017["snapshot_2_as_of"], "--format", "json"],
                service=service,
                authority=auth,
                context_token=token,
                stdout=cli_feeds,
            )
            == 0
        )
        assert json.loads(cli_feeds.getvalue()) == r_part_feeds.json()

        # 3. Late-arriving / backdated exact-cutoff confirmations arrive at platform clock 08:14:00Z
        #    with backdated confirmed_at = 08:11:58Z (<= 08:12:00Z) and complete_through_at = 08:12:00Z.
        #    Phase 03A H-01 MUST keep historical as_of=08:12:00Z at fresh_partial_coverage!
        t_0814 = datetime(2026, 11, 3, 8, 14, 0, tzinfo=UTC)
        clock.set(t_0814)
        for req in DEMO_PAY_V1.required_sources:
            storage.confirm_source_completeness(
                ingest_ctx,
                source=req.source,
                complete_through_at=t_0812,
                manifest_ref=f"MAN-LATE-EXACT-{req.source.upper()}",
                confirmed_at=t_0812,
            )

        r_hist_feeds = requests.get(
            f"{base_url}/v1/health/feeds",
            params={"as_of": gf017["snapshot_2_as_of"]},
            headers={CONTEXT_HEADER: token},
            timeout=10,
        )
        r_hist_case = requests.get(
            f"{base_url}/v1/cases/GF-017",
            params={"as_of": gf017["snapshot_2_as_of"]},
            headers={CONTEXT_HEADER: token},
            timeout=10,
        )
        assert r_hist_feeds.json()["completeness_summary"] == "fresh_partial_coverage"
        assert r_hist_feeds.json()["effective_complete_through_at"] == "2026-11-03T08:11:30Z"
        assert r_hist_case.json()["completeness_summary"] == "fresh_partial_coverage"

        # 4. Exact-cutoff confirmations at platform clock 08:15:00Z -> complete_for_cutoff at 08:15:00Z
        t_0815 = datetime(2026, 11, 3, 8, 15, 0, tzinfo=UTC)
        clock.set(t_0815)
        for req in DEMO_PAY_V1.required_sources:
            storage.confirm_source_completeness(
                ingest_ctx,
                source=req.source,
                complete_through_at=t_0815,
                manifest_ref=f"MAN-EXACT-0815-{req.source.upper()}",
                confirmed_at=t_0815,
            )
        r_exact_feeds = requests.get(
            f"{base_url}/v1/health/feeds",
            params={"as_of": "2026-11-03T08:15:00Z"},
            headers={CONTEXT_HEADER: token},
            timeout=10,
        )
        r_exact_case = requests.get(
            f"{base_url}/v1/cases/GF-017",
            params={"as_of": "2026-11-03T08:15:00Z"},
            headers={CONTEXT_HEADER: token},
            timeout=10,
        )
        assert r_exact_feeds.status_code == 200 and r_exact_case.status_code == 200
        assert r_exact_feeds.json()["completeness_summary"] == "complete_for_cutoff"
        assert r_exact_feeds.json()["covers_cutoff"] is True
        assert all(
            f["covers_cutoff"] is True and f["coverage_gap_seconds"] == 0.0
            for f in r_exact_feeds.json()["feeds"]
        )
        assert r_exact_case.json()["completeness_summary"] == "complete_for_cutoff"
        assert "SOURCE_COMPLETENESS_PARTIAL_FOR_CUTOFF" not in (
            r_exact_case.json()["decision"]["reason_codes"]
        )
    finally:
        _stop_loopback_server(server, thread)
