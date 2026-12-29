"""Phase 03 & 03A unit and order-independent live PostGIS integration tests."""

from __future__ import annotations

import ast
import copy
import inspect
import itertools
import json
import os
import secrets
import shutil
import socket
import subprocess
import threading
import time
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError, OperationalError, ProgrammingError

import geofintrust.storage as public_storage
from geofintrust.contracts import (
    ControlAssessmentRecord,
    HistoricalReplayContext,
    IngestionContext,
    TransferIntentEvent,
)
from geofintrust.contracts.truth import LaterOutcomeRecord, SimulationTruthRecord
from geofintrust.storage import (
    ConfigRepository,
    CrossTenantContextError,
    ReaderRepository,
    StorageRepository,
    TenantContextAuthority,
    UnauthorizedContextError,
    apply_role_grants,
    canonical_payload_sha256,
    provision_scoped_roles,
)
from geofintrust.storage.truth_store import EvaluationTruthRepository

ROOT = Path(__file__).resolve().parents[1]
FIXTURE_PATH = ROOT / "tests" / "fixtures" / "v1_login_transfer.json"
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


def _free_loopback_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _pg_url(user: str, password: str, port: int, db: str) -> str:
    return f"postgresql+psycopg://{user}:{password}@127.0.0.1:{port}/{db}"


def _alembic_cfg(db_url: str) -> Config:
    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "migrations"))
    cfg.set_main_option("sqlalchemy.url", db_url)
    return cfg


def _run_alembic(admin_url: str, action: str, revision: str) -> None:
    old_env = os.environ.get("GFT_DATABASE_URL")
    os.environ["GFT_DATABASE_URL"] = admin_url
    try:
        cfg = _alembic_cfg(admin_url)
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


def _check_container_started(returncode: int, container_id: str) -> str:
    if returncode != 0:
        pytest.fail(f"Unexpected PostGIS container startup failure (exit={returncode})")
    cid = container_id.strip()
    if not cid:
        pytest.fail("PostGIS container launched without returning a container ID")
    return cid


@pytest.fixture(scope="module")
def fixtures() -> dict:
    return json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def pg_cluster() -> Iterator[dict]:
    """Launch an ephemeral loopback-only PostGIS 17/3.7 container from the pinned digest."""
    _check_docker_policy(shutil.which("docker"), require_live_db=_require_live_db())

    port = _free_loopback_port()
    admin_pw = secrets.token_hex(16)
    role_pws = {
        "gft_ingest_role": secrets.token_hex(16),
        "gft_reader_role": secrets.token_hex(16),
        "gft_config_role": secrets.token_hex(16),
        "gft_eval_role": secrets.token_hex(16),
    }
    db_name = "gft_phase03_primary"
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
    cid = _check_container_started(run.returncode, run.stdout)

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

        engines: dict[str, Engine] = {
            "admin": admin_engine,
            "ingest": create_engine(
                _pg_url("gft_ingest_role", role_pws["gft_ingest_role"], port, db_name),
                pool_size=12,
                max_overflow=8,
            ),
            "reader": create_engine(_pg_url("gft_reader_role", role_pws["gft_reader_role"], port, db_name)),
            "config": create_engine(_pg_url("gft_config_role", role_pws["gft_config_role"], port, db_name)),
            "eval": create_engine(_pg_url("gft_eval_role", role_pws["gft_eval_role"], port, db_name)),
        }

        try:
            yield {
                "cid": cid,
                "port": port,
                "db_name": db_name,
                "admin_user": admin_user,
                "admin_pw": admin_pw,
                "admin_url": admin_url,
                "role_pws": role_pws,
                "engines": engines,
            }
        finally:
            for eng in engines.values():
                eng.dispose()
    finally:
        subprocess.run(["docker", "rm", "-f", cid], capture_output=True, timeout=30, check=False)


@pytest.fixture()
def isolated_db(pg_cluster: dict) -> dict:
    """Reset all 10 tables before every DB test so each test is 100% order-independent."""
    admin_engine: Engine = pg_cluster["engines"]["admin"]
    with admin_engine.begin() as conn:
        conn.execute(text("TRUNCATE " + ", ".join(ALL_TABLES) + " RESTART IDENTITY CASCADE"))
    clock = ManualClock(datetime(2026, 11, 3, 8, 12, 0, tzinfo=UTC))
    authority = TenantContextAuthority(clock=clock)
    return {**pg_cluster, "clock": clock, "authority": authority}


def _issue(
    authority: TenantContextAuthority,
    tenant_id: str,
    role_scope: str,
    *,
    principal_id: str | None = None,
    issued_at: datetime | None = None,
    ttl_seconds: int = 3600,
):
    return authority.issue(
        tenant_id=tenant_id,
        principal_id=principal_id or f"SVC-{role_scope.upper()}-1",
        role_scope=role_scope,  # type: ignore[arg-type]
        purpose=f"phase03a-{role_scope}-test",
        issued_at=issued_at,
        ttl_seconds=ttl_seconds,
    )


def test_canonical_fingerprint_ignores_delivery_time_and_detects_mutation(fixtures: dict) -> None:
    req1 = TransferIntentEvent.model_validate(fixtures["transfer_requested"])
    req2 = TransferIntentEvent.model_validate(
        {
            **fixtures["transfer_requested"],
            "received_at": "2026-11-03T08:09:00Z",
            "available_at": "2026-11-03T08:09:05Z",
        }
    )
    req_changed = TransferIntentEvent.model_validate(
        {**fixtures["transfer_requested"], "amount_minor": 125001}
    )
    assert canonical_payload_sha256(req1) == canonical_payload_sha256(req2)
    assert canonical_payload_sha256(req1) != canonical_payload_sha256(req_changed)


def test_storage_public_api_never_imports_truth_store() -> None:
    assert not hasattr(public_storage, "EvaluationTruthRepository")
    storage_dir = ROOT / "src" / "geofintrust" / "storage"
    for py_file in sorted(storage_dir.glob("*.py")):
        if py_file.name == "truth_store.py":
            continue
        tree = ast.parse(py_file.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert "truth_store" not in alias.name
                    assert "contracts.truth" not in alias.name
            elif isinstance(node, ast.ImportFrom):
                mod = node.module or ""
                assert "truth_store" not in mod
                assert "contracts.truth" not in mod


def test_tenant_execution_context_uses_trusted_clock_and_rejects_forgery_role_expiry() -> None:
    """Item 1 & Finding 13: Trusted clock cannot be overridden by callers; forgery/expiry fail."""
    assert "now" not in inspect.signature(TenantContextAuthority.verify).parameters
    for cls in (StorageRepository, ReaderRepository, ConfigRepository, EvaluationTruthRepository):
        for name, fn in inspect.getmembers(cls, predicate=inspect.isfunction):
            if name.startswith("_"):
                continue
            assert "now" not in inspect.signature(fn).parameters, (
                f"{cls.__name__}.{name} must not accept caller-supplied authorization 'now'"
            )

    t0 = datetime(2026, 11, 3, 8, 0, 0, tzinfo=UTC)
    clock = ManualClock(t0)
    auth_a = TenantContextAuthority(clock=clock)
    auth_b = TenantContextAuthority(clock=clock)

    ctx = auth_a.issue(
        tenant_id="DEMO",
        principal_id="ANALYST-1",
        role_scope="reader",
        purpose="case-read",
        ttl_seconds=600,
    )
    clock.set(t0 + timedelta(seconds=60))
    assert auth_a.verify(ctx, expected_role="reader").tenant_id == "DEMO"

    # Forged tenant_id fails HMAC verification
    tampered = ctx.model_copy(update={"tenant_id": "TENANT-B"})
    with pytest.raises(UnauthorizedContextError):
        auth_a.verify(tampered, expected_role="reader")

    # Wrong authority fails HMAC verification
    with pytest.raises(UnauthorizedContextError):
        auth_b.verify(ctx, expected_role="reader")

    # Wrong role fails scope enforcement
    with pytest.raises(UnauthorizedContextError):
        auth_a.verify(ctx, expected_role="ingest")

    # Advancing trusted clock past expiry immediately fails verification
    clock.set(t0 + timedelta(seconds=600))
    with pytest.raises(UnauthorizedContextError):
        auth_a.verify(ctx, expected_role="reader")

    # Clock before issued_at fails verification
    clock.set(t0 - timedelta(seconds=1))
    with pytest.raises(UnauthorizedContextError):
        auth_a.verify(ctx, expected_role="reader")

    # Naive or non-UTC clock is rejected
    bad_auth_naive = TenantContextAuthority(clock=lambda: datetime(2026, 11, 3, 8, 0, 0))
    with pytest.raises(ValueError, match="UTC"):
        bad_auth_naive.current_time()

    non_utc = datetime(2026, 11, 3, 9, 0, 0, tzinfo=timezone(timedelta(hours=1)))
    bad_auth_offset = TenantContextAuthority(clock=lambda: non_utc)
    with pytest.raises(ValueError, match="UTC"):
        bad_auth_offset.current_time()

    # Raw caller-supplied string rejected
    clock.set(t0)
    with pytest.raises(UnauthorizedContextError):
        auth_a.verify("DEMO", expected_role="reader")  # type: ignore[arg-type]


def test_strict_live_db_acceptance_policy_never_silently_skips_startup_failure() -> None:
    """Finding 15: Missing Docker fails under GFT_REQUIRE_LIVE_DB; startup failures always fail."""
    with pytest.raises(pytest.fail.Exception):
        _check_docker_policy(None, require_live_db=True)
    with pytest.raises(pytest.skip.Exception):
        _check_docker_policy(None, require_live_db=False)
    with pytest.raises(pytest.fail.Exception):
        _check_container_started(1, "")
    with pytest.raises(pytest.fail.Exception):
        _check_container_started(0, "   ")
    assert _check_container_started(0, "abc123\n") == "abc123"


def test_alembic_upgrade_downgrade_upgrade_and_postgis_distance(isolated_db: dict) -> None:
    admin_url = isolated_db["admin_url"]
    admin_engine: Engine = isolated_db["engines"]["admin"]

    _run_alembic(admin_url, "downgrade", "0003_phase03a_final_remediation")
    _run_alembic(admin_url, "upgrade", "head")
    _run_alembic(admin_url, "downgrade", "0002_phase03a_remediation")
    _run_alembic(admin_url, "upgrade", "head")
    _run_alembic(admin_url, "downgrade", "0001_initial_storage")
    _run_alembic(admin_url, "upgrade", "head")
    _run_alembic(admin_url, "downgrade", "base")
    _run_alembic(admin_url, "upgrade", "head")
    apply_role_grants(admin_engine)

    with admin_engine.connect() as conn:
        pgis_ver = conn.execute(text("SELECT PostGIS_Version()")).scalar_one()
        assert pgis_ver and pgis_ver[0].isdigit()
        dist_m = conn.execute(
            text(
                "SELECT ST_Distance("
                "ST_SetSRID(ST_MakePoint(7.6261, 51.9607), 4326)::geography, "
                "ST_SetSRID(ST_MakePoint(7.4653, 51.5136), 4326)::geography)"
            )
        ).scalar_one()
        assert 50_000.0 <= float(dist_m) <= 52_000.0


def test_authorization_clock_separated_from_historical_and_domain_timestamps(
    isolated_db: dict,
    fixtures: dict,
) -> None:
    """Item 1: Historical cutoffs & domain timestamps cannot bypass current auth clock expiry."""
    clock: ManualClock = isolated_db["clock"]
    auth: TenantContextAuthority = isolated_db["authority"]
    writer = StorageRepository(isolated_db["engines"]["ingest"], auth)
    reader = ReaderRepository(isolated_db["engines"]["reader"], auth)

    hist_t = datetime(2026, 11, 3, 8, 7, 0, tzinfo=UTC)
    clock.set(hist_t)
    hist_ingest = _issue(auth, "DEMO", "ingest", ttl_seconds=600)
    hist_reader = _issue(auth, "DEMO", "reader", ttl_seconds=600)

    assert writer.ingest_and_store(
        fixtures["transfer_requested"],
        IngestionContext(
            tenant_id="DEMO",
            authenticated_source="demo-bank",
            received_at=datetime(2026, 11, 3, 8, 3, 2, tzinfo=UTC),
        ),
        hist_ingest,
    ).status == "accepted"
    writer.confirm_source_completeness(
        hist_ingest,
        source="demo-bank",
        complete_through_at=datetime(2026, 11, 3, 8, 6, 50, tzinfo=UTC),
        manifest_ref="MAN-HIST-0806",
        confirmed_at=datetime(2026, 11, 3, 8, 6, 55, tzinfo=UTC),
    )

    # Advance server execution clock 56 days into the future
    current_t = datetime(2026, 12, 29, 12, 0, 0, tzinfo=UTC)
    clock.set(current_t)
    current_reader = _issue(auth, "DEMO", "reader", ttl_seconds=900)

    # Current valid context CAN investigate historical Nov 3 cutoffs cleanly
    hist_events = reader.list_events(current_reader, cutoff_at=hist_t)
    assert [r["event_id"] for r in hist_events] == ["EV-104"]
    hist_comp = reader.get_source_completeness_as_of(current_reader, "demo-bank", as_of=hist_t)
    assert hist_comp.completeness_status == "confirmed"
    assert hist_comp.complete_through_at == datetime(2026, 11, 3, 8, 6, 50, tzinfo=UTC)
    hist_rec = reader.get_reconciliation(current_reader, "demo-bank", as_of=hist_t)
    assert hist_rec.complete_through_at == datetime(2026, 11, 3, 8, 6, 50, tzinfo=UTC)

    # Expired Nov 3 reader context is REJECTED even when querying Nov 3 as_of / cutoff_at
    with pytest.raises(UnauthorizedContextError):
        reader.list_events(hist_reader, cutoff_at=hist_t)
    with pytest.raises(UnauthorizedContextError):
        reader.get_source_completeness_as_of(hist_reader, "demo-bank", as_of=hist_t)
    with pytest.raises(UnauthorizedContextError):
        reader.get_reconciliation(hist_reader, "demo-bank", as_of=hist_t)

    # Expired Nov 3 ingest context is REJECTED regardless of historical received/replay/confirmed/cutoff times
    with pytest.raises(UnauthorizedContextError):
        writer.ingest_and_store(
            fixtures["login_event"],
            IngestionContext(tenant_id="DEMO", authenticated_source="demo-idp", received_at=hist_t),
            hist_ingest,
        )
    with pytest.raises(UnauthorizedContextError):
        writer.replay_and_store(
            fixtures["transfer_confirmed"],
            HistoricalReplayContext(
                tenant_id="DEMO",
                authenticated_source="demo-bank",
                replay_authority="backfill-1",
                replay_run_id="RUN-EXPIRED",
                replayed_at=hist_t,
            ),
            hist_ingest,
        )
    with pytest.raises(UnauthorizedContextError):
        writer.confirm_source_completeness(
            hist_ingest,
            source="demo-bank",
            complete_through_at=datetime(2026, 11, 3, 8, 6, 55, tzinfo=UTC),
            manifest_ref="MAN-EXPIRED",
            confirmed_at=hist_t,
        )
    with pytest.raises(UnauthorizedContextError):
        writer.purge_expired_quarantine(hist_ingest, cutoff_at=hist_t)

    # Once current_reader expires, it also fails immediately
    clock.set(current_t + timedelta(seconds=900))
    with pytest.raises(UnauthorizedContextError):
        reader.list_events(current_reader, cutoff_at=hist_t)


def test_t01_replay_100_times_and_repeated_conflicting_duplicates(
    isolated_db: dict,
    fixtures: dict,
) -> None:
    """T01 & Finding 16: 100x idempotent replay + deduplicated repeated conflict variants."""
    clock: ManualClock = isolated_db["clock"]
    auth: TenantContextAuthority = isolated_db["authority"]
    writer = StorageRepository(isolated_db["engines"]["ingest"], auth)
    reader = ReaderRepository(isolated_db["engines"]["reader"], auth)

    base_recv = datetime(2026, 11, 3, 8, 3, 2, tzinfo=UTC)
    clock.set(base_recv)
    ingest_ctx_demo = _issue(auth, "DEMO", "ingest", ttl_seconds=7200)
    reader_ctx_demo = _issue(auth, "DEMO", "reader", ttl_seconds=7200)

    base_payload = copy.deepcopy(fixtures["transfer_requested"])
    first_id = None

    for idx in range(100):
        recv = base_recv + timedelta(seconds=idx)
        clock.set(recv)
        ctx = IngestionContext(
            tenant_id="DEMO",
            authenticated_source="demo-bank",
            received_at=recv,
        )
        outcome = writer.ingest_and_store(base_payload, ctx, ingest_ctx_demo)
        if idx == 0:
            assert outcome.status == "accepted"
            assert outcome.outbox_id is not None
            first_id = outcome.event_row_id
        else:
            assert outcome.status == "duplicate"
            assert outcome.event_row_id == first_id
            assert outcome.outbox_id is None

    clock.set(base_recv + timedelta(seconds=110))
    rec_replay = reader.get_reconciliation(reader_ctx_demo, "demo-bank")
    assert rec_replay.live_events == 1
    assert rec_replay.watermark_accepted == 1
    assert rec_replay.watermark_duplicate == 99
    assert rec_replay.watermark_conflict == 0
    assert rec_replay.is_reconciled

    # Conflict Variant A repeated 5 times -> 1 analyst finding, 1 alert, 5 occurrences
    conflict_a = copy.deepcopy(base_payload)
    conflict_a["amount_minor"] = 125001
    finding_a_id = None
    for idx in range(5):
        ts = base_recv + timedelta(seconds=200 + idx)
        clock.set(ts)
        c_ctx = IngestionContext(tenant_id="DEMO", authenticated_source="demo-bank", received_at=ts)
        res = writer.ingest_and_store(conflict_a, c_ctx, ingest_ctx_demo)
        if idx == 0:
            assert res.status == "conflict"
            assert not res.is_repeat_conflict
            assert res.conflict_occurrences == 1
            assert res.outbox_id is not None
            finding_a_id = res.finding_id
        else:
            assert res.status == "conflict_duplicate"
            assert res.is_repeat_conflict
            assert res.finding_id == finding_a_id
            assert res.conflict_occurrences == idx + 1
            assert res.outbox_id is None

    # Distinct Conflict Variant B repeated 2 times -> 2nd analyst finding
    conflict_b = copy.deepcopy(base_payload)
    conflict_b["amount_minor"] = 125002
    for idx in range(2):
        ts = base_recv + timedelta(seconds=220 + idx)
        clock.set(ts)
        c_ctx = IngestionContext(tenant_id="DEMO", authenticated_source="demo-bank", received_at=ts)
        res = writer.ingest_and_store(conflict_b, c_ctx, ingest_ctx_demo)
        if idx == 0:
            assert res.status == "conflict" and res.finding_id != finding_a_id
            assert res.outbox_id is not None
        else:
            assert res.status == "conflict_duplicate" and res.conflict_occurrences == 2
            assert res.outbox_id is None

    clock.set(base_recv + timedelta(seconds=250))
    stored = reader.get_event(reader_ctx_demo, "demo-bank", "EV-104")
    assert stored is not None and stored["payload_json"]["amount_minor"] == 125000

    findings = reader.list_quality_findings(reader_ctx_demo)
    assert len(findings) == 2
    assert [f["occurrence_count"] for f in findings] == [5, 2]

    rec_final = reader.get_reconciliation(reader_ctx_demo, "demo-bank")
    assert rec_final.live_events == 1
    assert rec_final.live_conflicts == 2
    assert rec_final.watermark_conflict == 2
    assert rec_final.watermark_conflict_repeat == 5
    assert rec_final.live_conflict_occurrences == 7
    assert rec_final.is_reconciled

    outbox_topics = [r["topic"] for r in reader.list_outbox_events(reader_ctx_demo)]
    assert outbox_topics.count("event.accepted") == 1
    assert outbox_topics.count("quality.conflict_detected") == 2


def test_quarantine_expiry_purge_reconciliation_and_retention_safety(
    isolated_db: dict,
    fixtures: dict,
) -> None:
    """Finding 11 & Item 5: Context-derived purge authority, controlled reasons & cutoff safety."""
    clock: ManualClock = isolated_db["clock"]
    auth: TenantContextAuthority = isolated_db["authority"]
    writer = StorageRepository(isolated_db["engines"]["ingest"], auth, quarantine_ttl_days=1)
    reader = ReaderRepository(isolated_db["engines"]["reader"], auth)

    t1 = datetime(2026, 11, 3, 8, 5, 0, tzinfo=UTC)
    clock.set(t1)
    ingest_ctx = _issue(auth, "DEMO", "ingest", principal_id="SVC-INGEST-01", ttl_seconds=86400)

    bad_1 = copy.deepcopy(fixtures["login_event"])
    bad_1["password"] = "synthetic-pw-first-999"
    assert writer.ingest_and_store(
        bad_1,
        IngestionContext(tenant_id="DEMO", authenticated_source="demo-idp", received_at=t1),
        ingest_ctx,
    ).status == "quarantined"

    # Premature deletion via future cutoff_at is strictly blocked
    clock.set(t1 + timedelta(hours=1))
    with pytest.raises(ValueError, match="cannot exceed trusted current execution clock"):
        writer.purge_expired_quarantine(
            ingest_ctx,
            cutoff_at=t1 + timedelta(days=2),
            reason="TTL_EXPIRED",
        )
    # Uncontrolled free-text purge reason is strictly blocked
    with pytest.raises(ValueError, match="Unsupported quarantine purge reason code"):
        writer.purge_expired_quarantine(
            ingest_ctx,
            cutoff_at=t1 + timedelta(hours=1),
            reason="arbitrary_free_text",  # type: ignore[arg-type]
        )
    # Valid non-future cutoff before expiry deletes 0 rows
    assert writer.purge_expired_quarantine(ingest_ctx, cutoff_at=t1 + timedelta(hours=1)) == 0

    t2 = datetime(2026, 11, 4, 8, 5, 0, tzinfo=UTC)
    clock.set(t2)
    ingest_ctx_day2 = _issue(auth, "DEMO", "ingest", principal_id="SVC-RETENTION-42", ttl_seconds=86400)
    reader_ctx_day2 = _issue(auth, "DEMO", "reader", ttl_seconds=86400)
    bad_2 = copy.deepcopy(fixtures["login_event"])
    bad_2["untrusted_extra_key_xyz"] = "secret_canary_777"
    assert writer.ingest_and_store(
        bad_2,
        IngestionContext(tenant_id="DEMO", authenticated_source="demo-idp", received_at=t2),
        ingest_ctx_day2,
    ).status == "quarantined"

    check_mid = t2 + timedelta(hours=1)
    clock.set(check_mid)
    rec_before = reader.get_reconciliation(reader_ctx_day2, "demo-idp", as_of=check_mid)
    assert rec_before.cumulative_quarantined == 2
    assert rec_before.active_quarantined == 2
    assert rec_before.expired_unpurged_quarantined == 1
    assert rec_before.purged_quarantined == 0
    assert rec_before.is_reconciled

    # Purge 1st expired record -> audit authority derived strictly from verified context
    purged_1 = writer.purge_expired_quarantine(
        ingest_ctx_day2,
        cutoff_at=check_mid,
        reason="RETENTION_POLICY_PURGE",
    )
    assert purged_1 == 1

    rec_mid = reader.get_reconciliation(reader_ctx_day2, "demo-idp", as_of=check_mid)
    assert rec_mid.cumulative_quarantined == 2
    assert rec_mid.active_quarantined == 1
    assert rec_mid.expired_unpurged_quarantined == 0
    assert rec_mid.purged_quarantined == 1
    assert rec_mid.audited_purged_quarantined == 1
    assert rec_mid.is_reconciled

    # Purge 2nd record after its expiry using default cutoff_at (= auth_now) and TTL_EXPIRED
    t3 = t2 + timedelta(days=2)
    clock.set(t3)
    ingest_ctx_day4 = _issue(auth, "DEMO", "ingest", principal_id="SVC-RETENTION-99", ttl_seconds=3600)
    reader_ctx_day4 = _issue(auth, "DEMO", "reader", ttl_seconds=3600)
    assert writer.purge_expired_quarantine(ingest_ctx_day4) == 1

    rec_after = reader.get_reconciliation(reader_ctx_day4, "demo-idp", as_of=t3)
    assert rec_after.cumulative_quarantined == 2
    assert rec_after.active_quarantined == 0
    assert rec_after.purged_quarantined == 2
    assert rec_after.audited_purged_quarantined == 2
    assert rec_after.is_reconciled

    audit_rows = reader.list_quarantine_purge_audit(reader_ctx_day4)
    assert len(audit_rows) == 2
    assert audit_rows[0]["authorized_by_role"] == "ingest"
    assert audit_rows[0]["authorized_principal"] == "SVC-RETENTION-42"
    assert audit_rows[0]["context_id"] == ingest_ctx_day2.context_id
    assert audit_rows[0]["reason"] == "RETENTION_POLICY_PURGE"
    assert audit_rows[1]["authorized_principal"] == "SVC-RETENTION-99"
    assert audit_rows[1]["context_id"] == ingest_ctx_day4.context_id
    assert audit_rows[1]["reason"] == "TTL_EXPIRED"

    # Privacy safety check
    serialized_audit = json.dumps(audit_rows, default=str)
    assert "synthetic-pw-first-999" not in serialized_audit
    assert "untrusted_extra_key_xyz" not in serialized_audit
    assert "secret_canary_777" not in serialized_audit

    # DB-level CHECK constraints block uncontrolled reason and future cutoff_at > purged_at
    ingest_eng: Engine = isolated_db["engines"]["ingest"]
    with pytest.raises(IntegrityError), ingest_eng.begin() as conn:
        conn.execute(text("SELECT set_config('app.current_tenant', 'DEMO', true)"))
        conn.execute(
            text(
                "INSERT INTO operations.quarantine_purge_audit "
                "(purge_id, tenant_id, source, purged_count, cutoff_at, purged_at, "
                "authorized_by_role, authorized_principal, reason) "
                "VALUES ('QPG-BAD-REASON', 'DEMO', 'demo-idp', 1, "
                "'2026-11-05T00:00:00Z', '2026-11-05T00:00:00Z', 'ingest', 'SVC-X', 'FREE_TEXT')"
            )
        )
    with pytest.raises(IntegrityError), ingest_eng.begin() as conn:
        conn.execute(text("SELECT set_config('app.current_tenant', 'DEMO', true)"))
        conn.execute(
            text(
                "INSERT INTO operations.quarantine_purge_audit "
                "(purge_id, tenant_id, source, purged_count, cutoff_at, purged_at, "
                "authorized_by_role, authorized_principal, reason) "
                "VALUES ('QPG-BAD-CUTOFF', 'DEMO', 'demo-idp', 1, "
                "'2026-11-06T00:00:00Z', '2026-11-05T00:00:00Z', 'ingest', 'SVC-X', 'TTL_EXPIRED')"
            )
        )


def test_gf017_two_snapshot_persisted_historical_completeness_and_states(
    isolated_db: dict,
    fixtures: dict,
) -> None:
    """Item 2 & Finding 12: Persisted DB GF-017 two-snapshot regression with unknown & stale states."""
    clock: ManualClock = isolated_db["clock"]
    auth: TenantContextAuthority = isolated_db["authority"]
    writer = StorageRepository(isolated_db["engines"]["ingest"], auth)
    reader = ReaderRepository(isolated_db["engines"]["reader"], auth)

    t_snap1_obs = datetime(2026, 11, 3, 8, 7, 0, tzinfo=UTC)
    clock.set(t_snap1_obs)
    ingest_ctx = _issue(auth, "DEMO", "ingest", ttl_seconds=3600)
    reader_ctx = _issue(auth, "DEMO", "reader", ttl_seconds=3600)

    # Persist Snapshot 1 observable evidence (EV-102 Münster, EV-103 Singapore, EV-104 transfer.requested)
    writer.ingest_and_store(
        fixtures["network_obs_muenster"],
        IngestionContext(
            tenant_id="DEMO",
            authenticated_source="demo-edge",
            received_at=datetime(2026, 11, 3, 8, 0, 1, tzinfo=UTC),
        ),
        ingest_ctx,
    )
    writer.ingest_and_store(
        fixtures["network_obs_singapore"],
        IngestionContext(
            tenant_id="DEMO",
            authenticated_source="demo-edge",
            received_at=datetime(2026, 11, 3, 8, 1, 1, tzinfo=UTC),
        ),
        ingest_ctx,
    )
    writer.ingest_and_store(
        fixtures["transfer_requested"],
        IngestionContext(
            tenant_id="DEMO",
            authenticated_source="demo-bank",
            received_at=datetime(2026, 11, 3, 8, 3, 2, tzinfo=UTC),
        ),
        ingest_ctx,
    )

    # Before any completeness confirmation, source completeness MUST remain explicitly unknown
    unconf = reader.get_source_completeness_as_of(reader_ctx, "demo-bank", as_of=t_snap1_obs)
    assert unconf.completeness_status == "unknown"
    assert unconf.complete_through_at is None
    rec_unconf = reader.get_reconciliation(reader_ctx, "demo-bank", as_of=t_snap1_obs)
    assert rec_unconf.latest_occurred_at == datetime(2026, 11, 3, 8, 3, 0, tzinfo=UTC)
    assert rec_unconf.complete_through_at is None
    assert rec_unconf.completeness_status == "unknown"

    # Persist Snapshot 1 completeness confirmations (mirroring GF-017 examples/first.json)
    writer.confirm_source_completeness(
        ingest_ctx,
        source="demo-bank",
        complete_through_at=datetime(2026, 11, 3, 8, 6, 50, tzinfo=UTC),
        manifest_ref="MAN-BANK-0806",
        confirmed_at=datetime(2026, 11, 3, 8, 6, 55, tzinfo=UTC),
    )
    writer.confirm_source_completeness(
        ingest_ctx,
        source="demo-verify",
        complete_through_at=datetime(2026, 11, 3, 8, 2, 0, tzinfo=UTC),
        manifest_ref="MAN-VERIFY-0802",
        confirmed_at=datetime(2026, 11, 3, 8, 2, 5, tzinfo=UTC),
    )
    writer.confirm_source_completeness(
        ingest_ctx,
        source="demo-edge",
        complete_through_at=datetime(2026, 11, 3, 8, 6, 45, tzinfo=UTC),
        manifest_ref="MAN-EDGE-0806",
        confirmed_at=datetime(2026, 11, 3, 8, 6, 50, tzinfo=UTC),
    )

    def evaluate_gf017_as_of(r_ctx, as_of: datetime) -> dict:
        events = reader.list_events(r_ctx, subject_ref="S-017", cutoff_at=as_of)
        event_ids = [e["event_id"] for e in events]
        comp_bank = reader.get_source_completeness_as_of(r_ctx, "demo-bank", as_of=as_of)
        comp_verify = reader.get_source_completeness_as_of(
            r_ctx, "demo-verify", as_of=as_of, freshness_budget=timedelta(minutes=3)
        )
        comp_edge = reader.get_source_completeness_as_of(r_ctx, "demo-edge", as_of=as_of)
        comp_casework = reader.get_source_completeness_as_of(r_ctx, "demo-casework", as_of=as_of)

        req_rows = [e for e in events if e["event_type"] == "transfer.requested"]
        conf_rows = [e for e in events if e["event_type"] == "transfer.confirmed"]
        if req_rows and conf_rows:
            req_model = TransferIntentEvent.model_validate(req_rows[0]["payload_json"])
            conf_model = TransferIntentEvent.model_validate(conf_rows[0]["payload_json"])
            outcome = "PASS" if req_model.matches_intent(conf_model) else "CONFLICT"
            ev_ids = (req_model.event_id, conf_model.event_id)
        else:
            outcome = "INSUFFICIENT_EVIDENCE"
            ev_ids = ()

        assessment = ControlAssessmentRecord(
            assessment_id="CA-GF017-" + as_of.strftime("%H%M"),
            tenant_id="DEMO",
            control_id="C-VERIFY",
            policy_revision="DEMO-PAY@1",
            clause_locator="clause-1",
            effective_from=datetime(2026, 10, 1, 0, 0, 0, tzinfo=UTC),
            effective_until=datetime(2027, 1, 1, 0, 0, 0, tzinfo=UTC),
            scope="demo web transfers to new beneficiaries",
            period_start=datetime(2026, 11, 3, 8, 0, 0, tzinfo=UTC),
            period_end=as_of,
            assessed_at=as_of,
            population_count=1,
            test_version="verify-v1",
            reviewer_role="payment-operations",
            outcome=outcome,  # type: ignore[arg-type]
            evidence_ids=ev_ids,
        )
        return {
            "event_ids": event_ids,
            "outcome": assessment.outcome,
            "evidence_ids": assessment.evidence_ids,
            "bank_through": comp_bank.complete_through_at,
            "verify_through": comp_verify.complete_through_at,
            "verify_status": comp_verify.completeness_status,
            "verify_budget_stale": comp_verify.is_stale_for_budget,
            "edge_status": comp_edge.completeness_status,
            "casework_status": comp_casework.completeness_status,
        }

    # Evaluate Snapshot 1 BEFORE Snapshot 2 arrives
    snap1_before = evaluate_gf017_as_of(reader_ctx, t_snap1_obs)
    assert snap1_before["event_ids"] == ["EV-102", "EV-103", "EV-104"]
    assert snap1_before["outcome"] == "INSUFFICIENT_EVIDENCE"
    assert snap1_before["bank_through"] == datetime(2026, 11, 3, 8, 6, 50, tzinfo=UTC)
    assert snap1_before["verify_through"] == datetime(2026, 11, 3, 8, 2, 0, tzinfo=UTC)
    assert snap1_before["verify_status"] == "stale"
    assert snap1_before["verify_budget_stale"] is True
    assert snap1_before["edge_status"] == "confirmed"
    assert snap1_before["casework_status"] == "unknown"

    # Record explicit persisted 'stale' status on demo-edge at 08:08:00Z
    clock.set(datetime(2026, 11, 3, 8, 8, 0, tzinfo=UTC))
    writer.record_source_completeness_status(
        ingest_ctx,
        source="demo-edge",
        status="stale",
        observed_at=datetime(2026, 11, 3, 8, 8, 0, tzinfo=UTC),
    )
    edge_at_0808 = reader.get_source_completeness_as_of(
        reader_ctx, "demo-edge", as_of=datetime(2026, 11, 3, 8, 8, 30, tzinfo=UTC)
    )
    assert edge_at_0808.completeness_status == "stale"
    assert edge_at_0808.complete_through_at == datetime(2026, 11, 3, 8, 6, 45, tzinfo=UTC)
    assert edge_at_0808.available_at == datetime(2026, 11, 3, 8, 8, 0, tzinfo=UTC)

    # Persist Snapshot 2 late verification event (EV-105) + Snapshot 2 completeness confirmations
    clock.set(datetime(2026, 11, 3, 8, 12, 0, tzinfo=UTC))
    verify_payload = {**fixtures["transfer_confirmed"], "source": "demo-verify"}
    writer.ingest_and_store(
        verify_payload,
        IngestionContext(
            tenant_id="DEMO",
            authenticated_source="demo-verify",
            received_at=datetime(2026, 11, 3, 8, 10, 0, tzinfo=UTC),
        ),
        ingest_ctx,
    )
    writer.confirm_source_completeness(
        ingest_ctx,
        source="demo-bank",
        complete_through_at=datetime(2026, 11, 3, 8, 11, 50, tzinfo=UTC),
        manifest_ref="MAN-BANK-0811",
        confirmed_at=datetime(2026, 11, 3, 8, 11, 55, tzinfo=UTC),
    )
    writer.confirm_source_completeness(
        ingest_ctx,
        source="demo-verify",
        complete_through_at=datetime(2026, 11, 3, 8, 11, 30, tzinfo=UTC),
        manifest_ref="MAN-VERIFY-0811",
        confirmed_at=datetime(2026, 11, 3, 8, 11, 35, tzinfo=UTC),
    )
    writer.confirm_source_completeness(
        ingest_ctx,
        source="demo-edge",
        complete_through_at=datetime(2026, 11, 3, 8, 11, 45, tzinfo=UTC),
        manifest_ref="MAN-EDGE-0811",
        confirmed_at=datetime(2026, 11, 3, 8, 11, 50, tzinfo=UTC),
    )

    # Now jump to Dec 29 with a fresh current reader context and re-run Snapshot 1 & Snapshot 2
    clock.set(datetime(2026, 12, 29, 12, 0, 0, tzinfo=UTC))
    dec_reader = _issue(auth, "DEMO", "reader", ttl_seconds=900)

    # CRITICAL NO-LEAKAGE CHECK: Snapshot 1 re-evaluated AFTER Snapshot 2 is 100% identical!
    snap1_after = evaluate_gf017_as_of(dec_reader, t_snap1_obs)
    assert snap1_after == snap1_before

    # Reconciliation as-of 08:07:00Z also reflects historical completeness (never 08:11:30Z!)
    rec_snap1 = reader.get_reconciliation(dec_reader, "demo-verify", as_of=t_snap1_obs)
    assert rec_snap1.counts_scope == "current"
    assert rec_snap1.completeness_scope == "historical_as_of"
    assert rec_snap1.completeness_as_of == t_snap1_obs
    assert rec_snap1.reconciled_at == datetime(2026, 12, 29, 12, 0, 0, tzinfo=UTC)
    assert rec_snap1.complete_through_at == datetime(2026, 11, 3, 8, 2, 0, tzinfo=UTC)
    assert rec_snap1.completeness_manifest_ref == "MAN-VERIFY-0802"
    assert rec_snap1.completeness_available_at == t_snap1_obs

    # Before first confirmation (08:01:00Z), completeness is explicitly unknown
    early_verify = reader.get_source_completeness_as_of(
        dec_reader, "demo-verify", as_of=datetime(2026, 11, 3, 8, 1, 0, tzinfo=UTC)
    )
    assert early_verify.completeness_status == "unknown"
    assert early_verify.complete_through_at is None

    # Snapshot 2 at 08:12:00Z sees EV-105 and updated watermarks -> PASS
    t_snap2_obs = datetime(2026, 11, 3, 8, 12, 0, tzinfo=UTC)
    snap2 = evaluate_gf017_as_of(dec_reader, t_snap2_obs)
    assert snap2["event_ids"] == ["EV-102", "EV-103", "EV-104", "EV-105"]
    assert snap2["outcome"] == "PASS"
    assert snap2["evidence_ids"] == ("EV-104", "EV-105")
    assert snap2["verify_through"] == datetime(2026, 11, 3, 8, 11, 30, tzinfo=UTC)
    assert snap2["verify_status"] == "confirmed"
    assert snap2["verify_budget_stale"] is False
    assert snap2["edge_status"] == "confirmed"
    assert snap2["casework_status"] == "unknown"

    # History table is strictly append-only for gft_ingest_role (no UPDATE/DELETE)
    ingest_eng: Engine = isolated_db["engines"]["ingest"]
    for forbidden_mut in (
        "UPDATE operations.source_completeness_history SET completeness_status = 'unknown'",
        "DELETE FROM operations.source_completeness_history",
    ):
        with pytest.raises(ProgrammingError), ingest_eng.begin() as conn:
            conn.execute(text("SELECT set_config('app.current_tenant', 'DEMO', true)"))
            conn.execute(text(forbidden_mut))


def test_late_arriving_completeness_confirmations_and_status_changes_do_not_alter_earlier_as_of(
    isolated_db: dict,
    fixtures: dict,
) -> None:
    """H-01: Platform availability time prevents late confirmations/status changes from leaking."""
    clock: ManualClock = isolated_db["clock"]
    auth: TenantContextAuthority = isolated_db["authority"]
    writer = StorageRepository(isolated_db["engines"]["ingest"], auth)
    reader = ReaderRepository(isolated_db["engines"]["reader"], auth)

    # 1. On-time confirmation received by platform at 08:02:05Z
    t_080205 = datetime(2026, 11, 3, 8, 2, 5, tzinfo=UTC)
    clock.set(t_080205)
    ingest_ctx = _issue(auth, "DEMO", "ingest", ttl_seconds=7200)
    reader_ctx = _issue(auth, "DEMO", "reader", ttl_seconds=7200)

    writer.confirm_source_completeness(
        ingest_ctx,
        source="demo-verify",
        complete_through_at=datetime(2026, 11, 3, 8, 2, 0, tzinfo=UTC),
        manifest_ref="MAN-ON-TIME-0802",
        confirmed_at=t_080205,
    )

    # Capture Snapshot 1 baseline at as_of = 08:07:00Z
    as_of_0807 = datetime(2026, 11, 3, 8, 7, 0, tzinfo=UTC)
    clock.set(as_of_0807)
    snap_0807_before = reader.get_source_completeness_as_of(
        reader_ctx, "demo-verify", as_of=as_of_0807
    )
    assert snap_0807_before.completeness_status == "confirmed"
    assert snap_0807_before.complete_through_at == datetime(2026, 11, 3, 8, 2, 0, tzinfo=UTC)
    assert snap_0807_before.confirmed_at == t_080205
    assert snap_0807_before.available_at == t_080205
    assert snap_0807_before.manifest_ref == "MAN-ON-TIME-0802"
    assert len(reader.list_source_completeness_history(reader_ctx, "demo-verify", as_of=as_of_0807)) == 1

    # 2. Late-arriving producer confirmation arrives at platform clock 08:12:00Z
    #    with backdated producer confirmed_at = 08:06:00Z (earlier than as_of_0807!)
    t_081200 = datetime(2026, 11, 3, 8, 12, 0, tzinfo=UTC)
    clock.set(t_081200)
    writer.confirm_source_completeness(
        ingest_ctx,
        source="demo-verify",
        complete_through_at=datetime(2026, 11, 3, 8, 5, 30, tzinfo=UTC),
        manifest_ref="MAN-LATE-0805",
        confirmed_at=datetime(2026, 11, 3, 8, 6, 0, tzinfo=UTC),
    )

    # Re-querying as_of = 08:07:00Z MUST remain identical (available_at=08:12:00Z > 08:07:00Z)
    snap_0807_after_late_conf = reader.get_source_completeness_as_of(
        reader_ctx, "demo-verify", as_of=as_of_0807
    )
    assert snap_0807_after_late_conf == snap_0807_before
    assert len(reader.list_source_completeness_history(reader_ctx, "demo-verify", as_of=as_of_0807)) == 1

    rec_0807_after_late_conf = reader.get_reconciliation(
        reader_ctx, "demo-verify", as_of=as_of_0807
    )
    assert rec_0807_after_late_conf.counts_scope == "current"
    assert rec_0807_after_late_conf.reconciled_at == t_081200
    assert rec_0807_after_late_conf.completeness_scope == "historical_as_of"
    assert rec_0807_after_late_conf.completeness_as_of == as_of_0807
    assert rec_0807_after_late_conf.complete_through_at == datetime(2026, 11, 3, 8, 2, 0, tzinfo=UTC)
    assert rec_0807_after_late_conf.completeness_confirmed_at == t_080205
    assert rec_0807_after_late_conf.completeness_available_at == t_080205
    assert rec_0807_after_late_conf.completeness_manifest_ref == "MAN-ON-TIME-0802"

    # At as_of = 08:12:00Z and current reconciliation, the late-arriving confirmation IS visible
    snap_0812 = reader.get_source_completeness_as_of(reader_ctx, "demo-verify", as_of=t_081200)
    assert snap_0812.completeness_status == "confirmed"
    assert snap_0812.complete_through_at == datetime(2026, 11, 3, 8, 5, 30, tzinfo=UTC)
    assert snap_0812.confirmed_at == datetime(2026, 11, 3, 8, 6, 0, tzinfo=UTC)
    assert snap_0812.available_at == t_081200
    assert snap_0812.manifest_ref == "MAN-LATE-0805"

    rec_current_0812 = reader.get_reconciliation(reader_ctx, "demo-verify")
    assert rec_current_0812.counts_scope == "current"
    assert rec_current_0812.completeness_scope == "current"
    assert rec_current_0812.completeness_as_of == t_081200
    assert rec_current_0812.complete_through_at == datetime(2026, 11, 3, 8, 5, 30, tzinfo=UTC)
    assert rec_current_0812.completeness_confirmed_at == datetime(2026, 11, 3, 8, 6, 0, tzinfo=UTC)
    assert rec_current_0812.completeness_available_at == t_081200

    # 3. Late-arriving status change ('stale') arrives at 08:14:00Z with backdated observed_at = 08:06:30Z
    t_081400 = datetime(2026, 11, 3, 8, 14, 0, tzinfo=UTC)
    clock.set(t_081400)
    writer.record_source_completeness_status(
        ingest_ctx,
        source="demo-verify",
        status="stale",
        observed_at=datetime(2026, 11, 3, 8, 6, 30, tzinfo=UTC),
    )

    # Neither 08:07:00Z nor 08:12:00Z is altered by the delayed 08:14:00Z stale status report
    assert reader.get_source_completeness_as_of(reader_ctx, "demo-verify", as_of=as_of_0807) == snap_0807_before
    assert reader.get_source_completeness_as_of(reader_ctx, "demo-verify", as_of=t_081200) == snap_0812
    rec_0807_after_stale = reader.get_reconciliation(reader_ctx, "demo-verify", as_of=as_of_0807)
    assert rec_0807_after_stale.completeness_status == "confirmed"
    assert rec_0807_after_stale.complete_through_at == datetime(2026, 11, 3, 8, 2, 0, tzinfo=UTC)
    rec_0812_after_stale = reader.get_reconciliation(reader_ctx, "demo-verify", as_of=t_081200)
    assert rec_0812_after_stale.completeness_status == "confirmed"
    assert rec_0812_after_stale.complete_through_at == datetime(2026, 11, 3, 8, 5, 30, tzinfo=UTC)

    # At 08:14:00Z (and current), the stale status IS visible with preserved complete_through_at
    snap_0814 = reader.get_source_completeness_as_of(reader_ctx, "demo-verify", as_of=t_081400)
    assert snap_0814.completeness_status == "stale"
    assert snap_0814.complete_through_at == datetime(2026, 11, 3, 8, 5, 30, tzinfo=UTC)
    assert snap_0814.confirmed_at == datetime(2026, 11, 3, 8, 6, 30, tzinfo=UTC)
    assert snap_0814.available_at == t_081400
    rec_current_0814 = reader.get_reconciliation(reader_ctx, "demo-verify")
    assert rec_current_0814.completeness_status == "stale"
    assert rec_current_0814.completeness_available_at == t_081400

    # 4. Separate source: delayed producer confirmation arriving AFTER an earlier stale status
    #    advances complete_through_at & available_at monotonically without corrupting prior cutoffs
    clock.set(t_080205)
    writer.confirm_source_completeness(
        ingest_ctx,
        source="demo-edge",
        complete_through_at=datetime(2026, 11, 3, 8, 2, 0, tzinfo=UTC),
        manifest_ref="MAN-EDGE-0802",
        confirmed_at=t_080205,
    )
    t_080800 = datetime(2026, 11, 3, 8, 8, 0, tzinfo=UTC)
    clock.set(t_080800)
    writer.record_source_completeness_status(
        ingest_ctx,
        source="demo-edge",
        status="stale",
        observed_at=t_080800,
    )
    t_081000 = datetime(2026, 11, 3, 8, 10, 0, tzinfo=UTC)
    clock.set(t_081000)
    writer.confirm_source_completeness(
        ingest_ctx,
        source="demo-edge",
        complete_through_at=datetime(2026, 11, 3, 8, 6, 0, tzinfo=UTC),
        manifest_ref="MAN-EDGE-DELAYED-0806",
        confirmed_at=datetime(2026, 11, 3, 8, 6, 5, tzinfo=UTC),
    )
    assert reader.get_source_completeness_as_of(reader_ctx, "demo-edge", as_of=as_of_0807).completeness_status == "confirmed"
    assert reader.get_source_completeness_as_of(reader_ctx, "demo-edge", as_of=as_of_0807).complete_through_at == datetime(2026, 11, 3, 8, 2, 0, tzinfo=UTC)
    assert reader.get_source_completeness_as_of(reader_ctx, "demo-edge", as_of=datetime(2026, 11, 3, 8, 9, 0, tzinfo=UTC)).completeness_status == "stale"
    edge_0810 = reader.get_source_completeness_as_of(reader_ctx, "demo-edge", as_of=t_081000)
    assert edge_0810.completeness_status == "confirmed"
    assert edge_0810.complete_through_at == datetime(2026, 11, 3, 8, 6, 0, tzinfo=UTC)
    assert edge_0810.available_at == t_081000

    # 5. Clarify historical completeness vs current operational counts in ReconciliationReport
    t_081500 = datetime(2026, 11, 3, 8, 15, 0, tzinfo=UTC)
    clock.set(t_081500)
    verify_event = {**fixtures["transfer_confirmed"], "source": "demo-verify"}
    assert writer.ingest_and_store(
        verify_event,
        IngestionContext(tenant_id="DEMO", authenticated_source="demo-verify", received_at=t_081500),
        ingest_ctx,
    ).status == "accepted"
    rec_mixed = reader.get_reconciliation(reader_ctx, "demo-verify", as_of=as_of_0807)
    assert rec_mixed.reconciled_at == t_081500
    assert rec_mixed.counts_scope == "current"
    assert rec_mixed.live_events == 1
    assert rec_mixed.watermark_accepted == 1
    assert rec_mixed.completeness_scope == "historical_as_of"
    assert rec_mixed.completeness_as_of == as_of_0807
    assert rec_mixed.complete_through_at == datetime(2026, 11, 3, 8, 2, 0, tzinfo=UTC)
    assert rec_mixed.completeness_available_at == t_080205

    # 6. DB CHECK constraint rejects confirmed_at > available_at directly
    ingest_eng: Engine = isolated_db["engines"]["ingest"]
    with pytest.raises(IntegrityError), ingest_eng.begin() as conn:
        conn.execute(text("SELECT set_config('app.current_tenant', 'DEMO', true)"))
        conn.execute(
            text(
                "INSERT INTO operations.source_completeness_history "
                "(confirmation_id, tenant_id, source, complete_through_at, completeness_status, "
                "manifest_ref, confirmed_at, available_at, recorded_by_principal) VALUES "
                "('SCW-BAD-AVAIL', 'DEMO', 'demo-verify', '2026-11-03T08:05:00Z', 'confirmed', "
                "'MAN-BAD', '2026-11-03T08:06:00Z', '2026-11-03T08:05:30Z', 'SVC-X')"
            )
        )


def test_concurrent_monotonic_completeness_enforced_atomically_at_db_level(
    isolated_db: dict,
) -> None:
    """Item 3: Concurrent out-of-order watermark confirmations stay monotonic atomically in Postgres."""
    clock: ManualClock = isolated_db["clock"]
    auth: TenantContextAuthority = isolated_db["authority"]
    writer = StorageRepository(isolated_db["engines"]["ingest"], auth)
    reader = ReaderRepository(isolated_db["engines"]["reader"], auth)

    t_now = datetime(2026, 11, 3, 8, 20, 0, tzinfo=UTC)
    clock.set(t_now)
    ingest_ctx = _issue(auth, "DEMO", "ingest", ttl_seconds=3600)
    reader_ctx = _issue(auth, "DEMO", "reader", ttl_seconds=3600)

    # Wave 1: 8 concurrent threads race on a brand-new watermark row with out-of-order timestamps
    minutes = [5, 10, 3, 12, 7, 11, 4, 9]
    barrier = threading.Barrier(len(minutes))

    def worker(minute: int) -> tuple[str, int]:
        ct = datetime(2026, 11, 3, 8, minute, 0, tzinfo=UTC)
        conf = datetime(2026, 11, 3, 8, minute, 5, tzinfo=UTC)
        barrier.wait(timeout=15)
        try:
            writer.confirm_source_completeness(
                ingest_ctx,
                source="demo-bank",
                complete_through_at=ct,
                manifest_ref=f"MAN-RACE-{minute:02d}",
                confirmed_at=conf,
            )
            return ("ok", minute)
        except ValueError as exc:
            assert "cannot regress backward" in str(exc)
            return ("rejected", minute)

    with ThreadPoolExecutor(max_workers=len(minutes)) as pool:
        results = list(pool.map(worker, minutes))

    accepted = [m for status, m in results if status == "ok"]
    assert 12 in accepted  # Maximum watermark MUST win regardless of thread scheduling

    rec_w1 = reader.get_reconciliation(reader_ctx, "demo-bank")
    assert rec_w1.complete_through_at == datetime(2026, 11, 3, 8, 12, 0, tzinfo=UTC)
    assert rec_w1.completeness_status == "confirmed"

    # History rows must match exact accepted count and be strictly monotonically non-decreasing
    hist_w1 = reader.list_source_completeness_history(reader_ctx, "demo-bank")
    assert len(hist_w1) == len(accepted)
    for prev, curr in itertools.pairwise(hist_w1):
        assert prev["complete_through_at"] <= curr["complete_through_at"]
        assert prev["confirmed_at"] <= curr["confirmed_at"]
        assert prev["available_at"] <= curr["available_at"]

    # Wave 2: Concurrent race against an ALREADY-populated watermark (all regressive except 15)
    wave2_minutes = [6, 11, 15, 8, 10, 14]
    barrier2 = threading.Barrier(len(wave2_minutes))

    def worker2(minute: int) -> tuple[str, int]:
        ct = datetime(2026, 11, 3, 8, minute, 0, tzinfo=UTC)
        conf = datetime(2026, 11, 3, 8, minute, 5, tzinfo=UTC)
        barrier2.wait(timeout=15)
        try:
            writer.confirm_source_completeness(
                ingest_ctx,
                source="demo-bank",
                complete_through_at=ct,
                manifest_ref=f"MAN-RACE2-{minute:02d}",
                confirmed_at=conf,
            )
            return ("ok", minute)
        except ValueError as exc:
            assert "cannot regress backward" in str(exc)
            return ("rejected", minute)

    with ThreadPoolExecutor(max_workers=len(wave2_minutes)) as pool:
        results2 = list(pool.map(worker2, wave2_minutes))

    accepted2 = [m for status, m in results2 if status == "ok"]
    assert 15 in accepted2
    assert all(m >= 12 for m in accepted2)
    rec_w2 = reader.get_reconciliation(reader_ctx, "demo-bank")
    assert rec_w2.complete_through_at == datetime(2026, 11, 3, 8, 15, 0, tzinfo=UTC)

    # Direct raw SQL regression (or clearing to NULL) is blocked atomically by DB trigger
    ingest_eng: Engine = isolated_db["engines"]["ingest"]
    with pytest.raises(IntegrityError), ingest_eng.begin() as conn:
        conn.execute(text("SELECT set_config('app.current_tenant', 'DEMO', true)"))
        conn.execute(
            text(
                "UPDATE operations.source_watermarks "
                "SET complete_through_at = '2026-11-03T08:01:00Z' "
                "WHERE tenant_id = 'DEMO' AND source = 'demo-bank'"
            )
        )
    with pytest.raises(IntegrityError), ingest_eng.begin() as conn:
        conn.execute(text("SELECT set_config('app.current_tenant', 'DEMO', true)"))
        conn.execute(
            text(
                "UPDATE operations.source_watermarks "
                "SET complete_through_at = NULL "
                "WHERE tenant_id = 'DEMO' AND source = 'demo-bank'"
            )
        )
    with pytest.raises(IntegrityError), ingest_eng.begin() as conn:
        conn.execute(text("SELECT set_config('app.current_tenant', 'DEMO', true)"))
        conn.execute(
            text(
                "UPDATE operations.source_watermarks "
                "SET completeness_available_at = '2026-11-03T08:19:00Z' "
                "WHERE tenant_id = 'DEMO' AND source = 'demo-bank'"
            )
        )

    # Future confirmed_at past trusted clock is rejected
    with pytest.raises(ValueError, match="cannot exceed trusted current execution clock"):
        writer.confirm_source_completeness(
            ingest_ctx,
            source="demo-bank",
            complete_through_at=t_now,
            manifest_ref="MAN-FUTURE-CONF",
            confirmed_at=t_now + timedelta(minutes=5),
        )


def test_populated_phase03_0001_migration_preserves_conflicts_and_legacy_purges(
    isolated_db: dict,
    fixtures: dict,
) -> None:
    """Item 4: Upgrading a populated Phase 03 (0001) schema preserves all accounting & evidence."""
    admin_url: str = isolated_db["admin_url"]
    admin_eng: Engine = isolated_db["engines"]["admin"]
    reader_eng: Engine = isolated_db["engines"]["reader"]
    clock: ManualClock = isolated_db["clock"]
    auth: TenantContextAuthority = isolated_db["authority"]

    # Downgrade cleanly to Phase 03 initial schema (0001)
    _run_alembic(admin_url, "downgrade", "0001_initial_storage")
    try:
        # Populate 0001 tables with realistic repeated conflicting variants + legacy quarantine purge
        req = fixtures["transfer_requested"]
        existing_hash = "a" * 64
        variant_a_hash = "b" * 64
        variant_b_hash = "c" * 64
        tb_hash = "d" * 64
        tb_conflict_hash = "e" * 64

        with admin_eng.begin() as conn:
            # 1 accepted event for DEMO/demo-bank and 1 for TENANT-B/demo-bank
            conn.execute(
                text(
                    "INSERT INTO evidence.observable_events "
                    "(tenant_id, source, event_id, event_type, schema_version, "
                    "occurred_at, received_at, available_at, trace_id, subject_ref, "
                    "payload_sha256, payload_json) VALUES "
                    "('DEMO', 'demo-bank', 'EV-104', 'transfer.requested', '1.0', "
                    "'2026-11-03T08:03:00Z', '2026-11-03T08:03:02Z', '2026-11-03T08:03:02Z', "
                    "'TR-104', 'S-017', :eh, CAST(:pj AS jsonb)), "
                    "('TENANT-B', 'demo-bank', 'EV-TB-1', 'transfer.requested', '1.0', "
                    "'2026-11-03T08:03:00Z', '2026-11-03T08:03:02Z', '2026-11-03T08:03:02Z', "
                    "'TR-TB-1', 'S-TB-1', :tbh, CAST(:pj AS jsonb))"
                ),
                {"eh": existing_hash, "tbh": tb_hash, "pj": json.dumps(req)},
            )
            # 3 identical duplicate rows for Variant A + 1 distinct Variant B for DEMO; 2 identical for TENANT-B
            conn.execute(
                text(
                    "INSERT INTO operations.quality_findings "
                    "(finding_id, tenant_id, source, event_id, finding_type, "
                    "existing_payload_sha256, conflicting_payload_sha256, detected_at, status) VALUES "
                    "('QF-ORIG-A1', 'DEMO', 'demo-bank', 'EV-104', 'CONFLICTING_DUPLICATE', :eh, :va, '2026-11-03T08:04:00Z', 'open'), "
                    "('QF-ORIG-A2', 'DEMO', 'demo-bank', 'EV-104', 'CONFLICTING_DUPLICATE', :eh, :va, '2026-11-03T08:05:00Z', 'open'), "
                    "('QF-ORIG-A3', 'DEMO', 'demo-bank', 'EV-104', 'CONFLICTING_DUPLICATE', :eh, :va, '2026-11-03T08:06:00Z', 'open'), "
                    "('QF-ORIG-B1', 'DEMO', 'demo-bank', 'EV-104', 'CONFLICTING_DUPLICATE', :eh, :vb, '2026-11-03T08:07:00Z', 'open'), "
                    "('QF-TB-1', 'TENANT-B', 'demo-bank', 'EV-TB-1', 'CONFLICTING_DUPLICATE', :tbh, :tbc, '2026-11-03T08:04:00Z', 'open'), "
                    "('QF-TB-2', 'TENANT-B', 'demo-bank', 'EV-TB-1', 'CONFLICTING_DUPLICATE', :tbh, :tbc, '2026-11-03T08:05:00Z', 'open')"
                ),
                {
                    "eh": existing_hash,
                    "va": variant_a_hash,
                    "vb": variant_b_hash,
                    "tbh": tb_hash,
                    "tbc": tb_conflict_hash,
                },
            )
            # Existing Phase 03 outbox events referencing EVERY historical finding_id (M-01)
            conn.execute(
                text(
                    "INSERT INTO operations.outbox_events "
                    "(outbox_id, tenant_id, aggregate_type, aggregate_id, topic, "
                    "payload_json, created_at, published_at, status) VALUES "
                    "('OBX-A1', 'DEMO', 'quality_finding', 'QF-ORIG-A1', 'quality.conflict_detected', "
                    "'{\"finding_id\":\"QF-ORIG-A1\",\"source\":\"demo-bank\",\"event_id\":\"EV-104\"}'::jsonb, "
                    "'2026-11-03T08:04:00Z', '2026-11-03T08:04:01Z', 'published'), "
                    "('OBX-A2', 'DEMO', 'quality_finding', 'QF-ORIG-A2', 'quality.conflict_detected', "
                    "'{\"finding_id\":\"QF-ORIG-A2\",\"source\":\"demo-bank\",\"event_id\":\"EV-104\"}'::jsonb, "
                    "'2026-11-03T08:05:00Z', '2026-11-03T08:05:01Z', 'published'), "
                    "('OBX-A3', 'DEMO', 'quality_finding', 'QF-ORIG-A3', 'quality.conflict_detected', "
                    "'{\"finding_id\":\"QF-ORIG-A3\",\"source\":\"demo-bank\",\"event_id\":\"EV-104\"}'::jsonb, "
                    "'2026-11-03T08:06:00Z', NULL, 'pending'), "
                    "('OBX-B1', 'DEMO', 'quality_finding', 'QF-ORIG-B1', 'quality.conflict_detected', "
                    "'{\"finding_id\":\"QF-ORIG-B1\",\"source\":\"demo-bank\",\"event_id\":\"EV-104\"}'::jsonb, "
                    "'2026-11-03T08:07:00Z', NULL, 'pending'), "
                    "('OBX-TB1', 'TENANT-B', 'quality_finding', 'QF-TB-1', 'quality.conflict_detected', "
                    "'{\"finding_id\":\"QF-TB-1\",\"source\":\"demo-bank\",\"event_id\":\"EV-TB-1\"}'::jsonb, "
                    "'2026-11-03T08:04:00Z', NULL, 'pending'), "
                    "('OBX-TB2', 'TENANT-B', 'quality_finding', 'QF-TB-2', 'quality.conflict_detected', "
                    "'{\"finding_id\":\"QF-TB-2\",\"source\":\"demo-bank\",\"event_id\":\"EV-TB-1\"}'::jsonb, "
                    "'2026-11-03T08:05:00Z', NULL, 'pending')"
                )
            )
            # 1 remaining active quarantine row for DEMO/demo-idp while cumulative quarantined_count = 3 (2 legacy purged)
            conn.execute(
                text(
                    "INSERT INTO operations.ingestion_quarantine "
                    "(quarantine_id, tenant_id, authenticated_source, received_at, event_id_hint, "
                    "reason_code, error_summary, disposition, expires_at) VALUES "
                    "('Q-LEGACY-ACTIVE', 'DEMO', 'demo-idp', '2026-11-03T08:05:00Z', NULL, "
                    "'FORBIDDEN_SECRET_FIELD', 'Redacted legacy entry', 'quarantined', '2026-12-03T08:05:00Z')"
                )
            )
            # Legacy 0001 source_watermarks rows
            conn.execute(
                text(
                    "INSERT INTO operations.source_watermarks "
                    "(tenant_id, source, last_occurred_at, last_received_at, "
                    "accepted_count, duplicate_count, conflict_count, quarantined_count, updated_at) VALUES "
                    "('DEMO', 'demo-bank', '2026-11-03T08:03:00Z', '2026-11-03T08:03:02Z', 1, 0, 4, 0, '2026-11-03T08:07:00Z'), "
                    "('DEMO', 'demo-idp', NULL, NULL, 0, 0, 0, 3, '2026-11-03T08:06:00Z'), "
                    "('TENANT-B', 'demo-bank', '2026-11-03T08:03:00Z', '2026-11-03T08:03:02Z', 1, 0, 2, 0, '2026-11-03T08:05:00Z')"
                )
            )

        # Upgrade populated 0001 schema all the way to head (0001 -> 0002 -> 0003)
        _run_alembic(admin_url, "upgrade", "head")
        apply_role_grants(admin_eng)
    except Exception:
        # Ensure cluster is restored to head even if assertions fail mid-test
        _run_alembic(admin_url, "upgrade", "head")
        apply_role_grants(admin_eng)
        raise

    clock.set(datetime(2026, 12, 29, 12, 0, 0, tzinfo=UTC))
    reader = ReaderRepository(reader_eng, auth)
    reader_demo = _issue(auth, "DEMO", "reader", ttl_seconds=900)
    reader_tb = _issue(auth, "TENANT-B", "reader", ttl_seconds=900)

    # Verify DEMO/demo-bank: 2 unique findings preserving occurrence_count=[3, 1], first/last timestamps & reconciled watermarks
    demo_findings = reader.list_quality_findings(reader_demo)
    assert len(demo_findings) == 2
    assert demo_findings[0]["finding_id"] == "QF-ORIG-A1"
    assert demo_findings[0]["occurrence_count"] == 3
    assert demo_findings[0]["detected_at"] == datetime(2026, 11, 3, 8, 4, 0, tzinfo=UTC)
    assert demo_findings[0]["last_seen_at"] == datetime(2026, 11, 3, 8, 6, 0, tzinfo=UTC)
    assert demo_findings[1]["finding_id"] == "QF-ORIG-B1"
    assert demo_findings[1]["occurrence_count"] == 1

    # M-01: Every historical outbox reference remains resolvable to its canonical finding with full provenance
    demo_outbox = reader.list_outbox_events(reader_demo)
    assert [row["outbox_id"] for row in demo_outbox] == ["OBX-A1", "OBX-A2", "OBX-A3", "OBX-B1"]
    for obx in demo_outbox:
        ref_id = str(obx["aggregate_id"])
        assert ref_id == obx["payload_json"]["finding_id"]
        resolved = reader.resolve_quality_finding(reader_demo, ref_id)
        assert resolved is not None, f"Historical outbox finding_id {ref_id} failed to resolve"
        if ref_id in ("QF-ORIG-A1", "QF-ORIG-A2", "QF-ORIG-A3"):
            assert resolved["canonical_finding_id"] == "QF-ORIG-A1"
            assert resolved["occurrence_count"] == 3
            assert resolved["historical_finding_ids"] == ["QF-ORIG-A2", "QF-ORIG-A3"]
            assert resolved["resolved_via_alias"] is (ref_id != "QF-ORIG-A1")
        else:
            assert resolved["canonical_finding_id"] == "QF-ORIG-B1"
            assert resolved["occurrence_count"] == 1
            assert resolved["historical_finding_ids"] == []
            assert resolved["resolved_via_alias"] is False

    res_a2 = reader.resolve_quality_finding(reader_demo, "QF-ORIG-A2")
    assert res_a2 is not None
    assert res_a2["alias_original_detected_at"] == datetime(2026, 11, 3, 8, 5, 0, tzinfo=UTC)
    assert res_a2["alias_original_status"] == "open"
    assert res_a2["alias_consolidation_migration"] == "0002_phase03a_remediation"

    demo_aliases = reader.list_quality_finding_aliases(reader_demo, canonical_finding_id="QF-ORIG-A1")
    assert [a["historical_finding_id"] for a in demo_aliases] == ["QF-ORIG-A2", "QF-ORIG-A3"]

    rec_demo_bank = reader.get_reconciliation(reader_demo, "demo-bank")
    assert rec_demo_bank.live_events == 1
    assert rec_demo_bank.live_conflicts == 2
    assert rec_demo_bank.watermark_conflict == 2
    assert rec_demo_bank.watermark_conflict_repeat == 2
    assert rec_demo_bank.live_conflict_occurrences == 4
    assert rec_demo_bank.completeness_status == "unknown"
    assert rec_demo_bank.is_reconciled

    # Verify TENANT-B/demo-bank preserved independently with outbox alias resolution + cross-tenant RLS isolation
    tb_findings = reader.list_quality_findings(reader_tb)
    assert len(tb_findings) == 1
    assert tb_findings[0]["finding_id"] == "QF-TB-1"
    assert tb_findings[0]["occurrence_count"] == 2
    tb_outbox = reader.list_outbox_events(reader_tb)
    assert [row["aggregate_id"] for row in tb_outbox] == ["QF-TB-1", "QF-TB-2"]
    res_tb2 = reader.resolve_quality_finding(reader_tb, "QF-TB-2")
    assert res_tb2 is not None
    assert res_tb2["canonical_finding_id"] == "QF-TB-1"
    assert res_tb2["resolved_via_alias"] is True
    assert reader.resolve_quality_finding(reader_demo, "QF-TB-2") is None

    # Fail-closed RLS & read-only role checks on operations.quality_finding_aliases
    with reader_eng.begin() as conn:
        assert int(
            conn.execute(text("SELECT count(*) FROM operations.quality_finding_aliases")).scalar_one()
        ) == 0
    ingest_eng: Engine = isolated_db["engines"]["ingest"]
    with pytest.raises(ProgrammingError), ingest_eng.begin() as conn:
        conn.execute(text("SELECT set_config('app.current_tenant', 'DEMO', true)"))
        conn.execute(text("DELETE FROM operations.quality_finding_aliases"))
    rec_tb_bank = reader.get_reconciliation(reader_tb, "demo-bank")
    assert rec_tb_bank.watermark_conflict == 1
    assert rec_tb_bank.watermark_conflict_repeat == 1
    assert rec_tb_bank.is_reconciled

    # Verify DEMO/demo-idp legacy pre-0002 purged records explicitly reconciled & audited
    rec_demo_idp = reader.get_reconciliation(reader_demo, "demo-idp")
    assert rec_demo_idp.cumulative_quarantined == 3
    assert rec_demo_idp.active_quarantined == 1
    assert rec_demo_idp.purged_quarantined == 2
    assert rec_demo_idp.audited_purged_quarantined == 2
    assert rec_demo_idp.is_reconciled

    purge_audits = reader.list_quarantine_purge_audit(reader_demo)
    assert len(purge_audits) == 1
    assert purge_audits[0]["purged_count"] == 2
    assert purge_audits[0]["authorized_by_role"] == "legacy-migration-0002"
    assert purge_audits[0]["authorized_principal"] == "alembic-migration-0002"
    assert purge_audits[0]["context_id"] is None
    assert purge_audits[0]["reason"] == "PRE_0002_UNTRACKED_PURGE_RECONCILED"


def test_atomic_rollback_and_historical_replay_storage(
    isolated_db: dict,
    fixtures: dict,
) -> None:
    """Finding 6 & atomicity: Mid-tx rollback leaves 0 rows; replay preserves historical times."""
    clock: ManualClock = isolated_db["clock"]
    auth: TenantContextAuthority = isolated_db["authority"]
    writer = StorageRepository(isolated_db["engines"]["ingest"], auth)
    reader = ReaderRepository(isolated_db["engines"]["reader"], auth)

    t0 = datetime(2026, 11, 3, 8, 12, 0, tzinfo=UTC)
    clock.set(t0)
    ingest_ctx = _issue(auth, "DEMO", "ingest", ttl_seconds=3600)
    reader_ctx = _issue(auth, "DEMO", "reader", ttl_seconds=3600)

    with pytest.raises(RuntimeError, match="Simulated mid-transaction failure"):
        writer.ingest_and_store(
            fixtures["login_event"],
            IngestionContext(tenant_id="DEMO", authenticated_source="demo-idp", received_at=t0),
            ingest_ctx,
            _fail_before_outbox=True,
        )
    assert reader.list_events(reader_ctx) == []
    assert reader.list_outbox_events(reader_ctx) == []

    replay_ctx = HistoricalReplayContext(
        tenant_id="DEMO",
        authenticated_source="demo-bank",
        replay_authority="backfill-worker-1",
        replay_run_id="RUN-01",
        replayed_at=t0,
        feature_availability_lag_seconds=30,
    )
    rep_res = writer.replay_and_store(fixtures["transfer_confirmed"], replay_ctx, ingest_ctx)
    assert rep_res.status == "accepted"

    assert reader.list_events(
        reader_ctx, cutoff_at=datetime(2026, 11, 3, 8, 10, 15, tzinfo=UTC)
    ) == []
    visible = reader.list_events(
        reader_ctx, cutoff_at=datetime(2026, 11, 3, 8, 10, 30, tzinfo=UTC)
    )
    assert [r["event_id"] for r in visible] == ["EV-105"]


def test_trusted_context_rls_cross_tenant_and_role_isolation(
    isolated_db: dict,
    fixtures: dict,
) -> None:
    """Finding 13 & DB security: Sealed context + fail-closed RLS + 4-role privilege isolation."""
    clock: ManualClock = isolated_db["clock"]
    auth: TenantContextAuthority = isolated_db["authority"]
    ingest_eng: Engine = isolated_db["engines"]["ingest"]
    reader_eng: Engine = isolated_db["engines"]["reader"]
    config_eng: Engine = isolated_db["engines"]["config"]
    eval_eng: Engine = isolated_db["engines"]["eval"]

    writer = StorageRepository(ingest_eng, auth)
    reader = ReaderRepository(reader_eng, auth)
    cfg_repo = ConfigRepository(config_eng, auth)
    truth_repo = EvaluationTruthRepository(eval_eng, auth)

    t0 = datetime(2026, 11, 3, 8, 6, 0, tzinfo=UTC)
    clock.set(t0)
    ingest_demo = _issue(auth, "DEMO", "ingest")
    ingest_b = _issue(auth, "TENANT-B", "ingest")
    reader_demo = _issue(auth, "DEMO", "reader")
    reader_b = _issue(auth, "TENANT-B", "reader")
    cfg_demo = _issue(auth, "DEMO", "config")
    cfg_b = _issue(auth, "TENANT-B", "config")
    eval_demo = _issue(auth, "DEMO", "eval")
    eval_b = _issue(auth, "TENANT-B", "eval")

    assert writer.ingest_and_store(
        fixtures["transfer_requested"],
        IngestionContext(tenant_id="DEMO", authenticated_source="demo-bank", received_at=t0),
        ingest_demo,
    ).status == "accepted"

    tb_payload = {**fixtures["transfer_requested"], "tenant_id": "TENANT-B", "event_id": "EV-TB-001"}
    assert writer.ingest_and_store(
        tb_payload,
        IngestionContext(tenant_id="TENANT-B", authenticated_source="demo-bank", received_at=t0),
        ingest_b,
    ).status == "accepted"

    with pytest.raises(CrossTenantContextError):
        writer.ingest_and_store(
            tb_payload,
            IngestionContext(tenant_id="TENANT-B", authenticated_source="demo-bank", received_at=t0),
            ingest_demo,
        )

    with pytest.raises(UnauthorizedContextError):
        reader.get_event(ingest_demo, "demo-bank", "EV-104")

    forged = reader_demo.model_copy(update={"tenant_id": "TENANT-B"})
    with pytest.raises(UnauthorizedContextError):
        reader.get_event(forged, "demo-bank", "EV-TB-001")

    assert reader.get_event(reader_demo, "demo-bank", "EV-TB-001") is None
    assert reader.get_event(reader_b, "demo-bank", "EV-TB-001") is not None

    # Completeness history RLS cross-tenant isolation
    writer.confirm_source_completeness(
        ingest_demo,
        source="demo-bank",
        complete_through_at=datetime(2026, 11, 3, 8, 5, 0, tzinfo=UTC),
        manifest_ref="MAN-DEMO-ISO",
        confirmed_at=t0,
    )
    assert reader.get_source_completeness_as_of(reader_b, "demo-bank").completeness_status == "unknown"

    with reader_eng.begin() as conn:
        conn.execute(text("SELECT set_config('app.current_tenant', 'DEMO', true)"))
        assert int(
            conn.execute(
                text("SELECT count(*) FROM evidence.observable_events WHERE tenant_id = 'TENANT-B'")
            ).scalar_one()
        ) == 0
    with reader_eng.begin() as conn:
        assert int(
            conn.execute(text("SELECT count(*) FROM evidence.observable_events")).scalar_one()
        ) == 0
        assert int(
            conn.execute(text("SELECT count(*) FROM operations.source_completeness_history")).scalar_one()
        ) == 0

    for eng in (ingest_eng, reader_eng):
        for forbidden in (
            "SELECT * FROM research_truth.simulation_truth",
            "SELECT * FROM research_truth.later_outcomes",
            "SELECT * FROM private_config.runtime_settings",
        ):
            with pytest.raises(ProgrammingError), eng.begin() as conn:
                conn.execute(text(forbidden))

    for forbidden_mut in (
        "UPDATE evidence.observable_events SET event_type = 'tampered'",
        "DELETE FROM evidence.observable_events",
    ):
        with pytest.raises(ProgrammingError), ingest_eng.begin() as conn:
            conn.execute(text("SELECT set_config('app.current_tenant', 'DEMO', true)"))
            conn.execute(text(forbidden_mut))

    with pytest.raises(ProgrammingError), reader_eng.begin() as conn:
        conn.execute(text("SELECT set_config('app.current_tenant', 'DEMO', true)"))
        conn.execute(
            text(
                "INSERT INTO operations.source_watermarks "
                "(tenant_id, source, updated_at) VALUES ('DEMO', 'x', now())"
            )
        )

    cfg_repo.upsert_setting(cfg_demo, "policy_mode", {"mode": "synthetic"})
    assert cfg_repo.get_setting(cfg_demo, "policy_mode") == {"mode": "synthetic"}
    assert cfg_repo.get_setting(cfg_b, "policy_mode") is None
    with pytest.raises(ProgrammingError), config_eng.begin() as conn:
        conn.execute(text("SELECT * FROM research_truth.simulation_truth"))

    truth_rec = SimulationTruthRecord.model_validate(fixtures["evaluation_only_simulation_truth"])
    outcome_rec = LaterOutcomeRecord.model_validate(fixtures["evaluation_only_later_outcome"])
    with pytest.raises(CrossTenantContextError):
        truth_repo.insert_simulation_truth(truth_rec, eval_b)
    truth_repo.insert_simulation_truth(truth_rec, eval_demo)
    truth_repo.insert_later_outcome(outcome_rec, eval_demo)
    assert len(truth_repo.list_simulation_truth(eval_demo)) == 1
    assert len(truth_repo.list_simulation_truth(eval_b)) == 0
    with pytest.raises(ProgrammingError), eval_eng.begin() as conn:
        conn.execute(text("SELECT * FROM private_config.runtime_settings"))


def test_backup_restore_to_clean_database_and_reconcile_counts(
    isolated_db: dict,
    fixtures: dict,
) -> None:
    """Finding 14: Fully self-contained backup -> clean DB restore -> 11-table reconciliation."""
    clock: ManualClock = isolated_db["clock"]
    auth: TenantContextAuthority = isolated_db["authority"]
    writer = StorageRepository(isolated_db["engines"]["ingest"], auth, quarantine_ttl_days=1)
    cfg_repo = ConfigRepository(isolated_db["engines"]["config"], auth)
    truth_repo = EvaluationTruthRepository(isolated_db["engines"]["eval"], auth)

    t0 = datetime(2026, 11, 3, 8, 6, 0, tzinfo=UTC)
    clock.set(t0)
    ingest_demo = _issue(auth, "DEMO", "ingest", ttl_seconds=86400)
    ingest_b = _issue(auth, "TENANT-B", "ingest", ttl_seconds=86400)
    cfg_demo = _issue(auth, "DEMO", "config", ttl_seconds=86400)
    eval_demo = _issue(auth, "DEMO", "eval", ttl_seconds=86400)

    # Seed ALL 10 tables independently inside this test
    ctx_demo = IngestionContext(tenant_id="DEMO", authenticated_source="demo-bank", received_at=t0)
    assert writer.ingest_and_store(fixtures["transfer_requested"], ctx_demo, ingest_demo).status == "accepted"
    conflict_payload = {**fixtures["transfer_requested"], "amount_minor": 125001}
    assert writer.ingest_and_store(conflict_payload, ctx_demo, ingest_demo).status == "conflict"
    assert writer.ingest_and_store(conflict_payload, ctx_demo, ingest_demo).status == "conflict_duplicate"

    tb_payload = {**fixtures["transfer_requested"], "tenant_id": "TENANT-B", "event_id": "EV-TB-RESTORE"}
    assert writer.ingest_and_store(
        tb_payload,
        IngestionContext(tenant_id="TENANT-B", authenticated_source="demo-bank", received_at=t0),
        ingest_b,
    ).status == "accepted"

    bad_q = {**fixtures["login_event"], "password": "synthetic-restore-pw"}
    assert writer.ingest_and_store(
        bad_q,
        IngestionContext(tenant_id="DEMO", authenticated_source="demo-idp", received_at=t0),
        ingest_demo,
    ).status == "quarantined"

    t_purge = t0 + timedelta(days=2)
    clock.set(t_purge)
    ingest_demo_purge = _issue(auth, "DEMO", "ingest", ttl_seconds=3600)
    assert writer.purge_expired_quarantine(ingest_demo_purge, cutoff_at=t_purge) == 1
    assert writer.ingest_and_store(
        bad_q,
        IngestionContext(tenant_id="DEMO", authenticated_source="demo-idp", received_at=t_purge),
        ingest_demo_purge,
    ).status == "quarantined"

    writer.confirm_source_completeness(
        ingest_demo_purge,
        source="demo-bank",
        complete_through_at=datetime(2026, 11, 3, 8, 5, 0, tzinfo=UTC),
        manifest_ref="MAN-RESTORE-01",
        confirmed_at=t_purge,
    )
    clock.set(t0)
    cfg_repo.upsert_setting(cfg_demo, "restore_check", {"enabled": True})
    truth_repo.insert_simulation_truth(
        SimulationTruthRecord.model_validate(fixtures["evaluation_only_simulation_truth"]),
        eval_demo,
    )
    truth_repo.insert_later_outcome(
        LaterOutcomeRecord.model_validate(fixtures["evaluation_only_later_outcome"]),
        eval_demo,
    )

    cid = isolated_db["cid"]
    port = isolated_db["port"]
    admin_user = isolated_db["admin_user"]
    admin_pw = isolated_db["admin_pw"]
    src_db = isolated_db["db_name"]
    restored_db = "gft_phase03a_restored_" + secrets.token_hex(4)
    dump_file = f"/tmp/{restored_db}.dump"

    def collect_counts(eng: Engine) -> dict[str, int]:
        with eng.begin() as conn:
            return {
                fq: int(conn.execute(text(f"SELECT count(*) FROM {fq}")).scalar_one())
                for fq in ALL_TABLES
            }

    expected_counts = collect_counts(isolated_db["engines"]["admin"])
    assert expected_counts["evidence.observable_events"] == 2
    assert expected_counts["operations.ingestion_quarantine"] == 1
    assert expected_counts["operations.quarantine_purge_audit"] == 1
    assert expected_counts["operations.quality_finding_aliases"] == 0
    assert expected_counts["operations.quality_findings"] == 1
    assert expected_counts["operations.source_completeness_history"] == 1
    assert expected_counts["private_config.runtime_settings"] == 1
    assert expected_counts["research_truth.simulation_truth"] == 1
    assert expected_counts["research_truth.later_outcomes"] == 1

    dump = subprocess.run(
        [
            "docker", "exec", cid, "pg_dump",
            "--format=custom", "--no-owner", "--no-privileges",
            "-U", admin_user, "-d", src_db, "-f", dump_file,
        ],
        capture_output=True, text=True, timeout=60, check=False,
    )
    assert dump.returncode == 0, f"pg_dump failed: {dump.stderr}"

    create_db = subprocess.run(
        ["docker", "exec", cid, "createdb", "-U", admin_user, restored_db],
        capture_output=True, text=True, timeout=30, check=False,
    )
    assert create_db.returncode == 0, f"createdb failed: {create_db.stderr}"

    restore = subprocess.run(
        [
            "docker", "exec", cid, "pg_restore",
            "--no-owner", "--no-privileges",
            "-U", admin_user, "-d", restored_db, dump_file,
        ],
        capture_output=True, text=True, timeout=60, check=False,
    )
    assert restore.returncode == 0, f"pg_restore failed: {restore.stderr}"

    restored_admin = create_engine(_pg_url(admin_user, admin_pw, port, restored_db))
    restored_reader = create_engine(
        _pg_url("gft_reader_role", isolated_db["role_pws"]["gft_reader_role"], port, restored_db)
    )
    try:
        apply_role_grants(restored_admin)
        assert collect_counts(restored_admin) == expected_counts

        clock.set(t_purge)
        reader_demo_post = _issue(auth, "DEMO", "reader", ttl_seconds=3600)
        restored_repo = ReaderRepository(restored_reader, auth)
        assert restored_repo.get_event(reader_demo_post, "demo-bank", "EV-104") is not None
        assert restored_repo.get_event(reader_demo_post, "demo-bank", "EV-TB-RESTORE") is None

        rec_bank = restored_repo.get_reconciliation(reader_demo_post, "demo-bank")
        assert rec_bank.is_reconciled
        assert rec_bank.completeness_status == "confirmed"
        assert rec_bank.completeness_manifest_ref == "MAN-RESTORE-01"
        assert rec_bank.watermark_conflict == 1 and rec_bank.watermark_conflict_repeat == 1

        comp_hist = restored_repo.get_source_completeness_as_of(
            reader_demo_post, "demo-bank", as_of=t_purge
        )
        assert comp_hist.completeness_status == "confirmed"
        assert comp_hist.complete_through_at == datetime(2026, 11, 3, 8, 5, 0, tzinfo=UTC)

        rec_idp = restored_repo.get_reconciliation(reader_demo_post, "demo-idp")
        assert rec_idp.is_reconciled
        assert rec_idp.cumulative_quarantined == 2
        assert rec_idp.active_quarantined == 1
        assert rec_idp.purged_quarantined == 1
        assert rec_idp.audited_purged_quarantined == 1

        with pytest.raises(ProgrammingError), restored_reader.begin() as conn:
            conn.execute(text("SELECT * FROM research_truth.simulation_truth"))
    finally:
        restored_admin.dispose()
        restored_reader.dispose()
        subprocess.run(["docker", "exec", cid, "rm", "-f", dump_file], capture_output=True, check=False)
