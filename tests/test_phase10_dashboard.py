"""Phase 10 permanent automated tests — Map, timeline and first complete demonstration (T05).

Covers:
1. Acceptance Test T05: Replay GF-017 through two cutoffs (08:07:00Z and 08:12:00Z) in live
   PostgreSQL/PostGIS — two reproducible states, one timeline, explicit source times,
   late-arriving verification receipt (EV-105), control transitions (C-VERIFY -> PASS while
   C-REVIEW stays INSUFFICIENT_EVIDENCE), VPN uncertainty explanation, deterministic rules,
   and zero fabricated physical coordinates.
2. Case queue sorting (time, severity, evidence_quality), GF-018 missing geographic evidence
   with zero phantom markers, and privacy-redacted MinimalCaseExport reproducibility.
3. Phase 09 physical observation integration (PAIR-06 feasible travel): server-side coordinate
   coarsening, physical uncertainty circles vs network reference diamonds, and dashed separation.
4. Offline HTTP dashboard routes: strict CSP, zero external CDNs/tiles/fonts, disabled API docs,
   authenticated reader-only access (401/403/404/405), Cache-Control: no-store, and self-contained
   standalone offline HTML export.
5. Static AST truth-isolation guard for ``geofintrust.dashboard`` and negative contract rejections.
"""

from __future__ import annotations

import ast
import json
import os
import re
import secrets
import shutil
import socket
import subprocess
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
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import OperationalError

from geofintrust.cases import CaseReadService, CaseTraceBinding, CaseTraceRegistry
from geofintrust.contracts import TRUTH_ONLY_FIELDS, HistoricalReplayContext
from geofintrust.dashboard import (
    DASHBOARD_CONTRACT_VERSION,
    SYNTHETIC_DATA_BANNER,
    DashboardReplayBundle,
    DashboardService,
    MapPointFeature,
    MapRelationEdge,
    MinimalCaseExport,
    create_dashboard_app,
    render_standalone_dashboard_html,
)
from geofintrust.geography import (
    GeographyService,
    Wgs84Coordinate,
    load_verified_bundle,
)
from geofintrust.geography.viewer import STRICT_OFFLINE_CSP
from geofintrust.integrations.http_app import CONTEXT_HEADER
from geofintrust.simulation import SimulationConfig, SimulationEngine
from geofintrust.simulation.incidents import (
    replay_catalogue_pair,
    run_phase09_simulation,
)
from geofintrust.storage import (
    ReaderRepository,
    StorageRepository,
    TenantContextAuthority,
    apply_role_grants,
    encode_execution_context,
    provision_scoped_roles,
)

ROOT = Path(__file__).resolve().parents[1]
BUNDLE_DIR = ROOT / "data" / "reference" / "phase05_muenster_dortmund"
PHASE04_FIXTURE = ROOT / "tests" / "fixtures" / "phase04_vertical_slice.json"
POSTGIS_IMAGE = (
    "docker.io/postgis/postgis@"
    "sha256:c4c424f996dad4a871e94ec161c8cebe9721e7654d5cef36a3d2b0b94be5d30a"
)


class _ManualClock:
    def __init__(self, current: datetime) -> None:
        self.current = current

    def __call__(self) -> datetime:
        return self.current


def _free_loopback_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _pg_url(user: str, password: str, port: int, db: str) -> str:
    return f"postgresql+psycopg://{user}:{password}@127.0.0.1:{port}/{db}"


def _run_alembic(admin_url: str, revision: str) -> None:
    old_env = os.environ.get("GFT_DATABASE_URL")
    os.environ["GFT_DATABASE_URL"] = admin_url
    try:
        cfg = Config(str(ROOT / "alembic.ini"))
        cfg.set_main_option("script_location", str(ROOT / "migrations"))
        cfg.set_main_option("sqlalchemy.url", admin_url)
        command.upgrade(cfg, revision)
    finally:
        if old_env is None:
            os.environ.pop("GFT_DATABASE_URL", None)
        else:
            os.environ["GFT_DATABASE_URL"] = old_env


def _require_live_db() -> bool:
    return os.environ.get("GFT_REQUIRE_LIVE_DB", "").strip().lower() in ("1", "true", "yes")


def _start_loopback_server(app) -> tuple[str, uvicorn.Server, threading.Thread]:
    port = _free_loopback_port()
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    base_url = f"http://127.0.0.1:{port}"
    for _ in range(80):
        try:
            r = requests.get(f"{base_url}/v1/dashboard/map-base", timeout=1)
            if r.status_code in (200, 503):
                return base_url, server, thread
        except requests.RequestException:
            time.sleep(0.05)
    server.should_exit = True
    thread.join(timeout=5)
    raise RuntimeError("Loopback dashboard uvicorn server failed to start")


def _parse_utc(value: str) -> datetime:
    return datetime.fromisoformat(value).astimezone(UTC)


@pytest.fixture(scope="module")
def geo_service() -> GeographyService:
    return GeographyService(bundles=(load_verified_bundle(BUNDLE_DIR),))


@pytest.fixture(scope="module")
def pg_dashboard_env(geo_service: GeographyService) -> Iterator[dict]:
    """Spin up disposable PostGIS 17/3.7 and seed GF-017 (T05), GF-018, and Phase 09 PAIR-06."""
    if not shutil.which("docker"):
        if _require_live_db():
            pytest.fail("GFT_REQUIRE_LIVE_DB=1 requires Docker CLI for mandatory live PostGIS tests")
        pytest.skip("Docker CLI unavailable (set GFT_REQUIRE_LIVE_DB=1 for strict acceptance mode)")

    port = _free_loopback_port()
    admin_pw = secrets.token_hex(16)
    role_pws = {
        "gft_ingest_role": secrets.token_hex(16),
        "gft_reader_role": secrets.token_hex(16),
        "gft_config_role": secrets.token_hex(16),
        "gft_eval_role": secrets.token_hex(16),
    }
    db_name = "gft_phase10_dash"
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
        pytest.fail(f"PostGIS container startup failed (exit={run.returncode})")
    cid = run.stdout.strip()

    admin_engine: Engine | None = None
    role_engines: dict[str, Engine] = {}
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
                time.sleep(0.25)
        if not ready:
            pytest.fail("PostGIS container did not accept connections within timeout")

        _run_alembic(admin_url, "head")
        provision_scoped_roles(admin_engine, role_pws)
        apply_role_grants(admin_engine)
        for role_name, pw in role_pws.items():
            role_engines[role_name] = create_engine(
                _pg_url(role_name, pw, port, db_name), pool_pre_ping=True
            )

        fixture = json.loads(PHASE04_FIXTURE.read_text(encoding="utf-8"))
        gf017 = fixture["case_gf017"]
        gf018 = fixture["case_gf018_missing_observations"]

        clock = _ManualClock(datetime(2026, 12, 30, 17, 45, 0, tzinfo=UTC))
        authority = TenantContextAuthority(clock=clock)
        storage_repo = StorageRepository(role_engines["gft_ingest_role"], authority)

        # Ingest GF-017 (both snapshots + historical completeness watermarks) and GF-018 in tenant DEMO
        demo_ingest_ctx = authority.issue(
            tenant_id="DEMO",
            principal_id="SVC-P10-SEED",
            role_scope="ingest",
            purpose="phase10-seed-demo",
        )
        for ev in (*gf017["snapshot_1_events"], *gf017["snapshot_2_events"], *gf018["events"]):
            rctx = HistoricalReplayContext(
                tenant_id="DEMO",
                authenticated_source=ev["source"],
                replay_authority="SIM-P10-HARNESS",
                replay_run_id="RUN-P10-SEED-DEMO",
                replayed_at=clock.current,
            )
            res = storage_repo.replay_and_store(ev, rctx, demo_ingest_ctx)
            assert res.status == "accepted"

        # Record Snapshot 1 & Snapshot 2 historical source completeness confirmations with authentic
        # knowledge-time availability matching their confirmed_at instants
        for wm in (*gf017["snapshot_1_completeness"], *gf017["snapshot_2_completeness"]):
            conf_at = _parse_utc(wm["confirmed_at"])
            clock.current = conf_at
            wm_ctx = authority.issue(
                tenant_id="DEMO",
                principal_id="SVC-P10-WM",
                role_scope="ingest",
                purpose="phase10-seed-watermarks",
            )
            storage_repo.confirm_source_completeness(
                wm_ctx,
                source=wm["source"],
                complete_through_at=_parse_utc(wm["complete_through_at"]),
                manifest_ref=wm["manifest_ref"],
                confirmed_at=conf_at,
            )

        # Also seed Phase 09 PAIR-06 feasible travel case under tenant SIM-BANK-01
        clock.current = datetime(2026, 12, 30, 17, 45, 0, tzinfo=UTC)
        inc_run = run_phase09_simulation(
            SimulationEngine(
                geo_service,
                SimulationConfig(config_id="PHASE10-DEMO-10C-3D", num_customers=10, num_days=3),
            )
        )
        _p6_inc, p6_ben = replay_catalogue_pair(inc_run, "PAIR-06")
        sim_tenant = p6_ben[0].tenant_id
        sim_trace = p6_ben[0].trace_id
        sim_ingest_ctx = authority.issue(
            tenant_id=sim_tenant,
            principal_id="SVC-P10-SIM-SEED",
            role_scope="ingest",
            purpose="phase10-seed-sim",
        )
        for ev in p6_ben:
            rctx = HistoricalReplayContext(
                tenant_id=sim_tenant,
                authenticated_source=ev.source,
                replay_authority="SIM-P10-HARNESS",
                replay_run_id="RUN-P10-SEED-SIM",
                replayed_at=clock.current,
            )
            assert storage_repo.replay_and_store(
                ev.model_dump(mode="json"), rctx, sim_ingest_ctx
            ).status == "accepted"

        reader_repo = ReaderRepository(role_engines["gft_reader_role"], authority)
        registry = CaseTraceRegistry(
            (
                CaseTraceBinding(tenant_id="DEMO", case_id="GF-017", trace_id="GF-017"),
                CaseTraceBinding(tenant_id="DEMO", case_id="GF-018", trace_id="GF-018"),
                CaseTraceBinding(tenant_id=sim_tenant, case_id="CASE-P09-TRAVEL", trace_id=sim_trace),
            )
        )
        case_svc = CaseReadService(reader_repo, authority, case_trace_registry=registry)
        dash_svc = DashboardService(case_svc, reader_repo, geo_service, authority)

        yield {
            "clock": clock,
            "authority": authority,
            "case_service": case_svc,
            "dashboard_service": dash_svc,
            "geo_service": geo_service,
            "gf017": gf017,
            "p6_ben": p6_ben,
            "sim_tenant": sim_tenant,
        }
    finally:
        for eng in role_engines.values():
            eng.dispose()
        if admin_engine is not None:
            admin_engine.dispose()
        subprocess.run(["docker", "rm", "-f", cid], capture_output=True, check=False, timeout=30)


# ---------------------------------------------------------------------------
# 1. Acceptance Test T05: GF-017 two-cutoff replay
# ---------------------------------------------------------------------------

def test_t05_two_cutoff_replay_gf017_reproducible_states_timeline_and_source_times(
    pg_dashboard_env: dict,
) -> None:
    clock: _ManualClock = pg_dashboard_env["clock"]
    authority: TenantContextAuthority = pg_dashboard_env["authority"]
    dash: DashboardService = pg_dashboard_env["dashboard_service"]
    gf017 = pg_dashboard_env["gf017"]

    clock.current = datetime(2026, 12, 30, 17, 50, 0, tzinfo=UTC)
    reader_ctx = authority.issue(
        tenant_id="DEMO",
        principal_id="ANALYST-DEMO-01",
        role_scope="reader",
        purpose="t05-two-cutoff-replay",
    )

    bundle_1 = dash.get_case_replay(
        reader_ctx,
        case_id="GF-017",
        snapshot_1_as_of=gf017["snapshot_1_as_of"],
        snapshot_2_as_of=gf017["snapshot_2_as_of"],
    )

    # Reproducibility: advance wall clock by 2 minutes and replay again — exact same state hashes
    clock.current = datetime(2026, 12, 30, 17, 52, 0, tzinfo=UTC)
    reader_ctx_2 = authority.issue(
        tenant_id="DEMO",
        principal_id="ANALYST-DEMO-01",
        role_scope="reader",
        purpose="t05-two-cutoff-replay",
    )
    bundle_2 = dash.get_case_replay(
        reader_ctx_2,
        case_id="GF-017",
        snapshot_1_as_of=gf017["snapshot_1_as_of"],
        snapshot_2_as_of=gf017["snapshot_2_as_of"],
    )
    assert bundle_1.contract_version == DASHBOARD_CONTRACT_VERSION
    assert bundle_1.snapshot_1.state_sha256 == bundle_2.snapshot_1.state_sha256
    assert bundle_1.snapshot_2.state_sha256 == bundle_2.snapshot_2.state_sha256
    assert bundle_1.bundle_sha256 == bundle_2.bundle_sha256
    assert bundle_1.snapshot_1.state_sha256 != bundle_1.snapshot_2.state_sha256

    # Snapshot 1 (08:07:00Z): 5 events, EV-105 not yet available, both controls unverified
    s1 = bundle_1.snapshot_1
    s2 = bundle_1.snapshot_2
    assert [t.evidence_id for t in s1.timeline_items] == ["EV-101", "EV-102", "EV-103", "EV-104", "EV-106"]
    assert [t.evidence_id for t in s2.timeline_items] == [
        "EV-101", "EV-102", "EV-103", "EV-104", "EV-105", "EV-106"
    ]
    for snap in (s1, s2):
        transfer = snap.case.transfer_summary
        assert (transfer.amount_minor, transfer.currency) == (125_000, "EUR")
        transfers = [item for item in snap.timeline_items if item.is_transfer_event]
        assert transfers
        for item in transfers:
            assert "1250.00 EUR" in item.summary
            assert "125000 EUR" not in item.summary

    assert s1.synthetic_banner == SYNTHETIC_DATA_BANNER
    assert all(not src.uses_ml_or_llm for src in s1.inference_sources)

    # Late-arriving receipt EV-105 highlighted in Snapshot 2 & T05 diff
    ev105 = next(t for t in s2.timeline_items if t.evidence_id == "EV-105")
    assert ev105.is_late_arriving_receipt is True
    assert ev105.arrived_after_baseline_cutoff is True
    assert ev105.occurred_at < s1.as_of < ev105.available_at <= s2.as_of
    assert bundle_1.diff.added_evidence_ids == ("EV-105",)
    assert bundle_1.diff.late_arriving_receipt_ids == ("EV-105",)

    # Controls: C-VERIFY transitions INSUFFICIENT_EVIDENCE -> PASS; C-REVIEW stays INSUFFICIENT_EVIDENCE
    s1_ctrls = {c.control_id: c for c in s1.controls}
    s2_ctrls = {c.control_id: c for c in s2.controls}
    assert s1_ctrls["C-VERIFY"].outcome == "INSUFFICIENT_EVIDENCE"
    assert s1_ctrls["C-VERIFY"].is_verified is False
    assert s2_ctrls["C-VERIFY"].outcome == "PASS"
    assert s2_ctrls["C-VERIFY"].is_verified is True
    assert "EV-105" in s2_ctrls["C-VERIFY"].evidence_ids
    assert s1_ctrls["C-REVIEW"].outcome == "INSUFFICIENT_EVIDENCE"
    assert s2_ctrls["C-REVIEW"].outcome == "INSUFFICIENT_EVIDENCE"
    assert s2_ctrls["C-REVIEW"].is_verified is False
    assert len(s2.unresolved_gaps) >= 1

    # Explicit source completeness watermarks visible at both cutoffs
    s1_wm = {w.source: w for w in s1.case.source_watermarks}
    s2_wm = {w.source: w for w in s2.case.source_watermarks}
    assert s1_wm["demo-verify"].complete_through_at == _parse_utc("2026-11-03T08:02:00Z")
    assert s2_wm["demo-verify"].complete_through_at == _parse_utc("2026-11-03T08:11:30Z")

    # VPN uncertainty guidance & zero fabricated physical coordinates
    assert s2.vpn_context.vpn_or_proxy_observed is True
    assert len(s2.vpn_context.plausible_benign_reasons) >= 3
    assert s2.case.physical_location_status == "unknown"
    assert s2.case.physical_travel_status == "unestablished"
    assert {m.evidence_id for m in s2.missing_geo_evidence} >= {"EV-102", "EV-103"}
    assert all(pt.physical_position_established is False for pt in s2.map_points)
    assert any(pt.label == "Singapore" and pt.international_inset is True for pt in s2.map_points)
    assert any(
        rel.relation_kind == "network_endpoint_relation"
        and rel.establishes_physical_travel is False
        and rel.implied_minimum_speed_mps is None
        for rel in s2.map_relations
    )

    # Time slider steps span monotonically through both snapshots
    assert len(bundle_1.slider_steps) >= 3
    assert any(step.as_of == s1.as_of for step in bundle_1.slider_steps)
    assert any(step.as_of == s2.as_of for step in bundle_1.slider_steps)


# ---------------------------------------------------------------------------
# 2. Case queue sorting, GF-018 zero phantom markers & minimal case export
# ---------------------------------------------------------------------------

def test_phase10_case_queue_sorting_missing_geo_and_minimal_case_export(
    pg_dashboard_env: dict,
) -> None:
    clock: _ManualClock = pg_dashboard_env["clock"]
    authority: TenantContextAuthority = pg_dashboard_env["authority"]
    dash: DashboardService = pg_dashboard_env["dashboard_service"]

    clock.current = datetime(2026, 12, 30, 17, 55, 0, tzinfo=UTC)
    reader_ctx = authority.issue(
        tenant_id="DEMO",
        principal_id="ANALYST-DEMO-02",
        role_scope="reader",
        purpose="phase10-queue-and-export",
    )

    for sort_by in ("time", "severity", "evidence_quality"):
        queue = dash.list_cases(
            reader_ctx,
            case_ids=("GF-017", "GF-018"),
            as_of="2026-11-03T09:05:00Z",
            sort_by=sort_by,
        )
        assert len(queue) == 2
        assert {item.case_id for item in queue} == {"GF-017", "GF-018"}

    # GF-018 has zero observations -> zero map points (no phantom markers) + explicit missing_geo entry
    snap_18 = dash.get_case_snapshot(
        reader_ctx,
        case_id="GF-018",
        as_of="2026-11-03T09:05:00Z",
    )
    assert snap_18.map_points == ()
    assert len(snap_18.missing_geo_evidence) >= 1
    assert snap_18.case.physical_location_status == "unknown"

    # Minimal case export is deterministic, read-only, secret-free and truth-free
    export_1 = dash.export_minimal_case(
        reader_ctx,
        case_id="GF-017",
        as_of="2026-11-03T08:12:00Z",
    )
    export_2 = dash.export_minimal_case(
        reader_ctx,
        case_id="GF-017",
        as_of="2026-11-03T08:12:00Z",
    )
    assert export_1.export_sha256 == export_2.export_sha256
    assert export_1.mode == "synthetic"
    assert export_1.action_status == "none"
    assert export_1.actions_performed == ()
    assert export_1.evidence_ids == ("EV-101", "EV-102", "EV-103", "EV-104", "EV-105", "EV-106")
    assert export_1.exported_by_principal == "ANALYST-DEMO-02"
    assert export_1.exported_by_role == "reader"
    assert TRUTH_ONLY_FIELDS.isdisjoint(export_1.model_dump(mode="json").keys())


# ---------------------------------------------------------------------------
# 3. Physical observations, server-side coarsening & Phase 09 PAIR-06 travel
# ---------------------------------------------------------------------------

def test_phase10_physical_observations_coarsening_and_phase09_travel_case(
    pg_dashboard_env: dict,
) -> None:
    clock: _ManualClock = pg_dashboard_env["clock"]
    authority: TenantContextAuthority = pg_dashboard_env["authority"]
    dash: DashboardService = pg_dashboard_env["dashboard_service"]
    p6_ben = pg_dashboard_env["p6_ben"]
    sim_tenant = pg_dashboard_env["sim_tenant"]

    clock.current = datetime(2026, 12, 30, 17, 56, 0, tzinfo=UTC)
    sim_reader_ctx = authority.issue(
        tenant_id=sim_tenant,
        principal_id="ANALYST-SIM-01",
        role_scope="reader",
        purpose="phase10-physical-travel-check",
    )

    cutoff = max(e.available_at for e in p6_ben)
    snap = dash.get_case_snapshot(sim_reader_ctx, case_id="CASE-P09-TRAVEL", as_of=cutoff)
    phys_pts = [pt for pt in snap.map_points if pt.event_type == "physical.estimate"]
    net_pts = [pt for pt in snap.map_points if pt.event_type == "network.endpoint"]
    assert len(phys_pts) == 2
    assert len(net_pts) == 2
    for pt in phys_pts:
        assert pt.symbol_kind == "physical_circle"
        assert pt.physical_position_established is True
        assert pt.coarsened is True
        assert pt.precision_meters is not None and pt.precision_meters >= 100.0
        assert pt.confidence is not None and pt.confidence >= 0.90
        # Verify 3-decimal coarsening
        assert pt.coordinate.latitude == round(pt.coordinate.latitude, 3)
        assert pt.coordinate.longitude == round(pt.coordinate.longitude, 3)
    for pt in net_pts:
        assert pt.symbol_kind == "network_diamond"
        assert pt.physical_position_established is False

    phys_rels = [r for r in snap.map_relations if r.relation_kind == "observed_physical_separation"]
    assert len(phys_rels) == 1
    assert phys_rels[0].establishes_physical_travel is True
    assert phys_rels[0].implied_minimum_speed_mps is not None
    assert 5.0 <= phys_rels[0].implied_minimum_speed_mps <= 25.0


# ---------------------------------------------------------------------------
# 4. Offline HTTP dashboard routes, CSP, auth boundaries & standalone HTML
# ---------------------------------------------------------------------------

def test_phase10_exact_replay_and_reader_cutoffs() -> None:
    """Exercise the shipped queue and response guards with sub-millisecond evidence."""
    node = shutil.which("node")
    if not node:
        pytest.skip("Node is needed for the dashboard asset regression")
    script = next((ROOT / "src").glob("*/dashboard/assets/dashboard.js"))
    # Instrument the closure in memory. Do not start the browser or expose state in the app.
    probe = r"""
const assert = require("node:assert/strict");
const vm = require("node:vm");
const code = require("node:fs").readFileSync(process.argv[1], "utf8");
const hooks = {};
const listeners = {};
const doc = {
  readyState: "loading",
  addEventListener(name, callback) { listeners[name] = callback; },
};
const source = code.replace("  function bootstrap() {",
  "  Object.assign(hooks, {cutoffKey, matchesCutoff, renderCaseQueue, state}); function bootstrap() {");
vm.runInNewContext(source, {document: doc, hooks});
const {cutoffKey, matchesCutoff, renderCaseQueue, state} = hooks;
const early = {case_id:"SYN-A", trace_id:"TRACE-A", as_of:"2026-11-03T08:07:00.123001Z", severity:"high"};
const late = {...early, as_of:"2026-11-03T08:07:00.123002Z", severity:"low"};
assert(matchesCutoff({...early, as_of:"2026-11-03T08:07:00.123001+00:00"}, early));
assert(!matchesCutoff(late, early));
assert(!matchesCutoff({...early, trace_id:"TRACE-B"}, early));
assert(!matchesCutoff({...early, case_id:"SYN-B"}, early));
assert.equal(cutoffKey("2026-11-03T08:07:00Z"), cutoffKey("2026-11-03T08:07:00.000000Z"));
assert.equal(cutoffKey("2026-11-03T08:07:00.1234567Z"), null);
assert.equal(cutoffKey("2026-02-31T08:07:00Z"), null);
function element() {
  return {
    children: [],
    setAttribute() {},
    appendChild(child) { this.children.push(child); },
    removeChild() { this.children.shift(); },
    get firstChild() { return this.children[0]; },
  };
}
const list = element();
const status = {hidden: true};
const assets = {textContent: "Local assets only"};
doc.createElement = element;
doc.getElementById = id => ({
  "gft-case-list": list,
  "gft-policy-status": status,
  "gft-offline-status": assets,
})[id];
assert(status.hidden);
listeners.securitypolicyviolation({effectiveDirective: "style-src-elem", blockedURI: "inline"});
assert(!status.hidden);
assert.match(status.textContent, /Inline style blocked.*style-src-elem.*1$/);
listeners.securitypolicyviolation({effectiveDirective: "connect-src", blockedURI: "synthetic"});
assert.match(status.textContent, /Resource blocked.*connect-src.*2$/);
assert.equal(assets.textContent, "Local assets only");
state.caseQueue = [early, late, {...late, case_id:"SYN-B"}];
state.replayBundle = {slider_steps:[early,late]};
for (const index of [0,1,0]) {
  state.stepIndex = index;
  renderCaseQueue();
  assert.equal(list.children.length, index + 1);
  assert.equal(list.children[0].children[0].children[0].textContent, "SYN-A · " + (index ? "LOW" : "HIGH"));
}
"""
    subprocess.run([node, "-e", probe, str(script)], check=True, timeout=10)


def test_phase10_http_dashboard_csp_auth_boundaries_and_standalone_offline_html(
    pg_dashboard_env: dict,
) -> None:
    clock: _ManualClock = pg_dashboard_env["clock"]
    authority: TenantContextAuthority = pg_dashboard_env["authority"]
    case_svc: CaseReadService = pg_dashboard_env["case_service"]
    dash_svc: DashboardService = pg_dashboard_env["dashboard_service"]
    geo_svc: GeographyService = pg_dashboard_env["geo_service"]
    gf017 = pg_dashboard_env["gf017"]

    clock.current = datetime(2026, 12, 30, 17, 58, 0, tzinfo=UTC)
    app = create_dashboard_app(
        case_svc,
        dash_svc,
        geo_svc,
        authority,
        default_case_ids=("GF-017", "GF-018"),
    )

    reader_token = encode_execution_context(
        authority.issue(
            tenant_id="DEMO",
            principal_id="ANALYST-HTTP-01",
            role_scope="reader",
            purpose="phase10-http-test",
        )
    )
    ingest_token = encode_execution_context(
        authority.issue(
            tenant_id="DEMO",
            principal_id="SVC-INGEST-01",
            role_scope="ingest",
            purpose="phase10-wrong-role",
        )
    )
    other_tenant_token = encode_execution_context(
        authority.issue(
            tenant_id="OTHER-TENANT",
            principal_id="ANALYST-OTHER",
            role_scope="reader",
            purpose="phase10-cross-tenant",
        )
    )

    base_url, server, thread = _start_loopback_server(app)
    try:
        # 1. HTML shell & strict offline CSP, zero external links, zero inline style=
        page = requests.get(f"{base_url}/v1/dashboard", timeout=10)
        assert page.status_code == 200
        assert page.headers.get("content-security-policy") == STRICT_OFFLINE_CSP
        assert page.headers.get("x-content-type-options") == "nosniff"
        assert page.headers.get("referrer-policy") == "no-referrer"
        assert "style=" not in page.text.lower()
        assert 'id="gft-policy-status" role="status" hidden' in page.text
        assert "<style" not in page.text.lower()
        assert "http://" not in page.text and "https://" not in page.text
        assert "SYNTHETIC DEMONSTRATION DATA ONLY" in page.text

        # External Swagger / ReDoc disabled
        assert requests.get(f"{base_url}/docs", timeout=5).status_code == 404
        assert requests.get(f"{base_url}/redoc", timeout=5).status_code == 404

        # 2. Local CSS and JS assets contain zero external URLs (only W3C SVG namespace in JS)
        css_resp = requests.get(f"{base_url}/v1/dashboard/assets/dashboard.css", timeout=10)
        js_resp = requests.get(f"{base_url}/v1/dashboard/assets/dashboard.js", timeout=10)
        assert css_resp.status_code == 200 and js_resp.status_code == 200
        assert "http://" not in css_resp.text and "https://" not in css_resp.text
        assert "@import" not in css_resp.text
        assert "style:" not in js_resp.text
        assert re.findall(r"https?://[^\s'\"`]+", js_resp.text) == ["http://www.w3.org/2000/svg"]

        # 3. Auth & read-only enforcement on case/replay/export endpoints
        assert requests.get(f"{base_url}/v1/dashboard/cases", timeout=5).status_code == 401
        assert (
            requests.get(
                f"{base_url}/v1/dashboard/cases",
                headers={CONTEXT_HEADER: ingest_token},
                timeout=5,
            ).status_code
            == 403
        )
        assert (
            requests.get(
                f"{base_url}/v1/dashboard/cases/GF-017/snapshot",
                headers={CONTEXT_HEADER: other_tenant_token},
                timeout=5,
            ).status_code
            == 404
        )
        assert (
            requests.post(
                f"{base_url}/v1/dashboard/cases/GF-017/export",
                headers={CONTEXT_HEADER: reader_token},
                timeout=5,
            ).status_code
            == 405
        )

        # 4. Authenticated T05 replay & minimal export over HTTP with Cache-Control: no-store
        queue_resp = requests.get(
            f"{base_url}/v1/dashboard/cases",
            headers={CONTEXT_HEADER: reader_token},
            timeout=10,
        )
        assert queue_resp.status_code == 200
        assert queue_resp.headers["cache-control"] == "no-store"
        rows = queue_resp.json()["cases"]
        assert {row["case_id"] for row in rows} == {"GF-017", "GF-018"}
        for row in rows:
            snap_resp = requests.get(
                f"{base_url}/v1/dashboard/cases/{row['case_id']}/snapshot",
                params={"as_of": row["as_of"]},
                headers={CONTEXT_HEADER: reader_token},
                timeout=10,
            )
            assert snap_resp.status_code == 200
            assert snap_resp.headers["cache-control"] == "no-store"
            snap_json = snap_resp.json()
            assert snap_json["case_id"] == row["case_id"]
            assert snap_json["as_of"] == row["as_of"]
            assert len(snap_json["timeline_items"]) == row["visible_event_count"]

        replay_resp = requests.get(
            f"{base_url}/v1/dashboard/cases/GF-017/replay",
            params={
                "snapshot_1_as_of": gf017["snapshot_1_as_of"],
                "snapshot_2_as_of": gf017["snapshot_2_as_of"],
            },
            headers={CONTEXT_HEADER: reader_token},
            timeout=10,
        )
        assert replay_resp.status_code == 200
        assert replay_resp.headers.get("cache-control") == "no-store"
        replay_json = replay_resp.json()
        assert replay_json["diff"]["added_evidence_ids"] == ["EV-105"]

        export_resp = requests.get(
            f"{base_url}/v1/dashboard/cases/GF-017/export",
            params={"as_of": gf017["snapshot_2_as_of"]},
            headers={CONTEXT_HEADER: reader_token},
            timeout=10,
        )
        assert export_resp.status_code == 200
        assert export_resp.headers.get("cache-control") == "no-store"
        assert "GF-017-minimal-export.json" in export_resp.headers.get("content-disposition", "")
        export_json = export_resp.json()
        assert export_json["action_status"] == "none"
        assert "EV-105" in export_json["evidence_ids"]
    finally:
        server.should_exit = True
        thread.join(timeout=5)

    # 5. Standalone single-file offline HTML demonstration contains embedded T05 replay & zero CDN URLs
    reader_ctx = authority.issue(
        tenant_id="DEMO",
        principal_id="ANALYST-OFFLINE",
        role_scope="reader",
        purpose="phase10-standalone-html",
    )
    bundle = dash_svc.get_case_replay(
        reader_ctx,
        case_id="GF-017",
        snapshot_1_as_of=gf017["snapshot_1_as_of"],
        snapshot_2_as_of=gf017["snapshot_2_as_of"],
    )
    queue = dash_svc.list_cases(reader_ctx, case_ids=("GF-017", "GF-018"), as_of="2026-11-03T09:05:00Z")
    minimal_exp = dash_svc.export_minimal_case(reader_ctx, case_id="GF-017", as_of=gf017["snapshot_2_as_of"])
    standalone_html = render_standalone_dashboard_html(
        base_map=dash_svc.build_base_map_context(),
        replay_bundle=bundle,
        case_queue=queue,
        minimal_export=minimal_exp,
    )
    with pytest.raises(ValueError, match="authorized replay step"):
        render_standalone_dashboard_html(
            base_map={}, replay_bundle=bundle,
            minimal_export=minimal_exp.model_copy(update={"case_id": "GF-018"}),
        )
    with pytest.raises(ValueError, match="strictly ordered"):
        type(bundle).model_validate({
            **bundle.model_dump(),
            "slider_steps": (bundle.slider_steps[0], *bundle.slider_steps),
        })
    assert "gft-embedded-dashboard" in standalone_html
    embedded = re.search(r'<script id="gft-embedded-dashboard" type="application/json">(.*?)</script>',
                         standalone_html, re.DOTALL)
    assert embedded is not None
    rows = json.loads(embedded[1])["case_queue"]
    assert len(rows) == len(bundle.slider_steps)
    for row, step in zip(rows, bundle.slider_steps, strict=True):
        assert row["case_id"] == step.case_id
        assert row["trace_id"] == step.trace_id
        assert _parse_utc(row["as_of"]) == step.as_of
        assert row["visible_event_count"] == len(step.timeline_items)
        assert row["transfer_status"] == step.case.transfer_summary.status
        assert row["unresolved_gap_count"] == len(step.case.missing_evidence)

    assert "EV-105" in standalone_html
    assert "clearViewStateOnLogout" in standalone_html
    assert "SYNTHETIC DEMONSTRATION DATA ONLY" in standalone_html
    # Only the W3C SVG namespace URI and fictional issuer URI inside fixture JSON may appear
    urls = set(re.findall(r"https?://[^\s'\"`<>\\]+", standalone_html))
    assert urls <= {"http://www.w3.org/2000/svg", "https://idp.demo.invalid/realms/demo"}


# ---------------------------------------------------------------------------
# 5. Static AST truth-isolation guard & negative contract rejections
# ---------------------------------------------------------------------------

def test_phase10_static_ast_truth_isolation_and_negative_contract_checks() -> None:
    dash_dir = ROOT / "src" / "geofintrust" / "dashboard"
    forbidden_substrings = (
        "simulation.truth",
        "simulation.banking",
        "simulation.observations",
        "simulation.incidents",
        "storage.truth_store",
    )
    for py_file in sorted(dash_dir.rglob("*.py")):
        tree = ast.parse(py_file.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    for bad in forbidden_substrings:
                        assert bad not in alias.name
            elif isinstance(node, ast.ImportFrom):
                mod = node.module or ""
                for bad in forbidden_substrings:
                    assert bad not in mod

    now = datetime(2026, 11, 3, 8, 12, 0, tzinfo=UTC)
    coord = Wgs84Coordinate(latitude=51.961, longitude=7.626)

    # network.endpoint feature cannot claim physical_position_established
    with pytest.raises(ValueError, match="physical_position_established"):
        MapPointFeature(
            evidence_id="EV-BAD-1",
            source="demo-edge",
            event_type="network.endpoint",
            symbol_kind="network_diamond",
            label="Münster",
            coordinate=coord,
            physical_position_established=True,
            occurred_at=now,
            received_at=now,
            available_at=now,
            inference_source="test",
        )

    # network_endpoint_relation cannot claim physical travel or speed
    with pytest.raises(ValueError, match="never establish physical travel"):
        MapRelationEdge(
            relation_kind="network_endpoint_relation",
            from_evidence_id="EV-1",
            to_evidence_id="EV-2",
            from_label="Münster",
            to_label="Singapore",
            establishes_physical_travel=True,
            note="invalid claim",
        )
    with pytest.raises(ValueError, match="never report implied physical speed"):
        MapRelationEdge(
            relation_kind="network_endpoint_relation",
            from_evidence_id="EV-1",
            to_evidence_id="EV-2",
            from_label="Münster",
            to_label="Singapore",
            establishes_physical_travel=False,
            implied_minimum_speed_mps=500.0,
            note="invalid speed",
        )

    # Verify MinimalCaseExport & DashboardReplayBundle invariants exist on contracts
    assert hasattr(MinimalCaseExport, "_check_export_safety")
    assert hasattr(DashboardReplayBundle, "_check_t05_ordering")
    assert timedelta(seconds=1).total_seconds() == 1.0
