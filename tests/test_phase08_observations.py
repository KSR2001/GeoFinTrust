"""Phase 08 permanent automated tests — Observation and location uncertainty (Acceptance Test T04).

Covers:
1. T04: Known VPN with no independent physical signal produces no physical speed or travel claim.
2. Same legitimate session appearing through two different network endpoints without an invented
   physical journey (verified through Phase 05 GeographyService).
3. All five separate observation channels (network.endpoint, physical.estimate, atm.terminal,
   merchant.pos, processor.event), commercial VPN, corporate gateway, mobile routing, shared NAT,
   both missed VPN detection and mistaken VPN flags, stale mobile estimates, absent GPS,
   device changes, delayed availability cutoffs, and bidirectional clock skew.
4. Determinism, observation_seed isolation from Phase 06A/07, and cross-process PYTHONHASHSEED parity.
5. Truth isolation, FeatureConsumerBoundary admission, budget/scope rejection, and static AST guards.
6. Mandatory live PostgreSQL/PostGIS integration: StorageRepository replay deduplication,
   Phase 04 CaseReadService T04 & two-endpoint evaluation, and evaluation-only (gft_eval_role)
   join to true location with gft_reader_role denial.
"""

from __future__ import annotations

import ast
import os
import secrets
import shutil
import socket
import subprocess
import sys
import time
from collections import defaultdict
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import OperationalError, ProgrammingError

from geofintrust.cases import CaseReadService, CaseTraceBinding, CaseTraceRegistry
from geofintrust.contracts import (
    TRUTH_ONLY_FIELDS,
    FeatureConsumerBoundary,
    HistoricalReplayContext,
    TemporalLeakageError,
    TruthLeakageError,
)
from geofintrust.geography import (
    GeographicAssessmentScope,
    GeographyService,
    load_verified_bundle,
)
from geofintrust.simulation import (
    SimulationBudgetExceededError,
    SimulationConfig,
    SimulationEngine,
)
from geofintrust.simulation.banking import BankingConfig, simulate_banking
from geofintrust.simulation.observations import (
    ObservationConfig,
    simulate_observations,
)
from geofintrust.storage import (
    ReaderRepository,
    StorageRepository,
    TenantContextAuthority,
    apply_role_grants,
    provision_scoped_roles,
)
from geofintrust.storage.truth_store import EvaluationTruthRepository

ROOT = Path(__file__).resolve().parents[1]
BUNDLE_DIR = ROOT / "data" / "reference" / "phase05_muenster_dortmund"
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


@pytest.fixture(scope="module")
def geo_service() -> GeographyService:
    return GeographyService(bundles=(load_verified_bundle(BUNDLE_DIR),))


@pytest.fixture(scope="module")
def phase08_world(geo_service: GeographyService):
    engine = SimulationEngine(geo_service, SimulationConfig())
    obs06, truth06 = engine.run_with_truth()
    banking = simulate_banking(obs06, truth06, BankingConfig())
    obs_run = simulate_observations(geo_service, obs06, truth06, banking, ObservationConfig())
    return obs06, truth06, banking, obs_run


@pytest.fixture(scope="module")
def pg_obs_cluster() -> Iterator[dict]:
    """Launch an ephemeral loopback PostGIS 17/3.7 container using the approved pinned digest."""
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
    db_name = "gft_phase08_obs"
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
            role_engines[role_name] = create_engine(_pg_url(role_name, pw, port, db_name), pool_pre_ping=True)

        yield {"admin_engine": admin_engine, "role_engines": role_engines}
    finally:
        for eng in role_engines.values():
            eng.dispose()
        if admin_engine is not None:
            admin_engine.dispose()
        subprocess.run(["docker", "rm", "-f", cid], capture_output=True, check=False, timeout=30)


# ---------------------------------------------------------------------------
# 1. T04: Known VPN with no independent physical signal
# ---------------------------------------------------------------------------

def test_t04_known_vpn_without_independent_physical_signal_never_claims_travel_or_speed(
    geo_service: GeographyService,
    phase08_world,
) -> None:
    obs06, _truth06, _banking, obs_run = phase08_world
    t04_sessions = obs_run.truth_manifest.t04_vpn_no_physical_session_refs
    assert len(t04_sessions) >= 1

    obs_by_sess: dict[str, list] = defaultdict(list)
    for rec in obs_run.observable.observations:
        if rec.session_ref is not None:
            obs_by_sess[rec.session_ref].append(rec)

    checked = 0
    for sess_ref in t04_sessions[:10]:
        sess_obs = obs_by_sess[sess_ref]
        assert any(
            o.event_type == "network.endpoint" and o.proxy_signal in ("confirmed", "possible")
            for o in sess_obs
        )
        assert all(not o.physical_position_established for o in sess_obs)
        # Missing physical coordinates must be explicit None, never (0.0, 0.0)
        for o in sess_obs:
            if o.event_type == "physical.estimate":
                assert o.longitude is None and o.latitude is None

        trace_id = sess_obs[0].trace_id
        subject_ref = sess_obs[0].subject_ref
        max_avail = max(o.available_at for o in sess_obs)
        assessment = geo_service.assess_observations_context(
            sess_obs,
            scope=GeographicAssessmentScope(
                tenant_id=obs06.tenant_id,
                scope_mode="case_trace",
                trace_id=trace_id,
                subject_ref=subject_ref,
            ),
            as_of=max_avail,
            allow_retrospective_reference=True,
        )
        assert assessment.physical_location_status == "unknown"
        assert assessment.physical_travel_status == "unestablished"
        for pair in assessment.physical_travel_assessments:
            assert pair.physical_travel_status == "unestablished"
            assert pair.implied_minimum_speed_mps is None
        for sep in assessment.network_endpoint_separations:
            assert sep.establishes_physical_travel is False
        checked += 1
    assert checked >= 1


# ---------------------------------------------------------------------------
# 2. Same legitimate session across two different network endpoints
# ---------------------------------------------------------------------------

def test_phase08_same_legitimate_session_two_network_endpoints_without_invented_travel(
    geo_service: GeographyService,
    phase08_world,
) -> None:
    obs06, _truth06, _banking, obs_run = phase08_world
    multi_sessions = obs_run.truth_manifest.multi_endpoint_session_refs
    assert len(multi_sessions) >= 1
    assert obs_run.observable.summary.multi_endpoint_sessions == len(multi_sessions)

    net_by_sess: dict[str, list] = defaultdict(list)
    for rec in obs_run.observable.observations:
        if rec.session_ref is not None and rec.event_type == "network.endpoint":
            net_by_sess[rec.session_ref].append(rec)

    verified_two_ep = 0
    for sess_ref in multi_sessions[:12]:
        recs = net_by_sess[sess_ref]
        assert len(recs) == 2
        assert recs[0].session_ref == recs[1].session_ref == sess_ref
        assert recs[0].trace_id == recs[1].trace_id
        assert recs[0].subject_ref == recs[1].subject_ref
        assert recs[0].endpoint_label != recs[1].endpoint_label
        assert recs[0].physical_position_established is False
        assert recs[1].physical_position_established is False

        assessment = geo_service.assess_observations_context(
            recs,
            scope=GeographicAssessmentScope(
                tenant_id=obs06.tenant_id,
                scope_mode="case_trace",
                trace_id=recs[0].trace_id,
                subject_ref=recs[0].subject_ref,
            ),
            as_of=max(r.available_at for r in recs),
            allow_retrospective_reference=True,
        )
        assert assessment.physical_location_status == "unknown"
        assert assessment.physical_travel_status == "unestablished"
        for sep in assessment.network_endpoint_separations:
            assert sep.establishes_physical_travel is False
        verified_two_ep += 1
    assert verified_two_ep >= 1


# ---------------------------------------------------------------------------
# 3. All five separate channels & uncertainty / delay / clock mechanisms
# ---------------------------------------------------------------------------

def test_phase08_all_five_separate_channels_and_uncertainty_mechanisms(phase08_world) -> None:
    obs06, _truth06, _banking, obs_run = phase08_world
    summary = obs_run.observable.summary
    manifest = obs_run.truth_manifest

    # All five observation channels present on five distinct sources
    assert set(summary.counts_by_type) == {
        "network.endpoint",
        "physical.estimate",
        "atm.terminal",
        "merchant.pos",
        "processor.event",
    }
    assert set(summary.counts_by_source) == {
        "sim-network",
        "sim-sensor",
        "sim-atm",
        "sim-merchant",
        "sim-processor",
    }
    assert all(v > 0 for v in summary.counts_by_type.values())

    # Network classes: VPN, corporate gateway, mobile carrier routing, shared NAT, regional ISP
    assert set(manifest.network_class_counts) >= {
        "commercial_vpn",
        "corporate_gateway",
        "mobile_carrier_routing",
        "shared_nat",
        "regional_isp",
    }

    # Both missed VPN detection and mistaken VPN flags explicitly modelled
    assert manifest.proxy_detection_outcome_counts.get("missed_vpn", 0) > 0
    assert manifest.proxy_detection_outcome_counts.get("mistaken_vpn_flag", 0) > 0
    assert manifest.proxy_detection_outcome_counts.get("true_positive", 0) > 0
    assert manifest.proxy_detection_outcome_counts.get("true_negative", 0) > 0

    # Stale mobile estimates, coarse/high-precision geolocation, and explicit absent GPS
    assert manifest.stale_estimate_count > 0
    assert manifest.absent_gps_explicit_count > 0
    assert manifest.physical_signal_kind_counts.get("gps_high_precision", 0) > 0
    assert manifest.physical_signal_kind_counts.get("wifi_cell_coarse", 0) > 0
    assert summary.missing_coordinate_observations == manifest.absent_gps_explicit_count

    # Device changes including enrolled switches, newly enrolled devices, and missing device signal
    assert manifest.device_change_kind_counts.get("enrolled_secondary_switch", 0) > 0
    assert manifest.device_change_kind_counts.get("newly_enrolled_device", 0) > 0
    assert manifest.device_change_kind_counts.get("missing_device_signal", 0) > 0
    assert summary.missing_device_observations == manifest.device_change_kind_counts["missing_device_signal"]

    # Bidirectional clock skew and delivery/availability delays preserving v1 UTC invariants
    assert manifest.positive_clock_skew_count > 0
    assert manifest.negative_clock_skew_count > 0
    assert summary.delayed_availability_observations > 0

    # Separate merchant HQ vs local POS, ATM terminals, and processor hubs (never physical position)
    assert manifest.merchant_hq_count > 0
    assert manifest.merchant_local_pos_count > 0
    assert manifest.atm_terminal_count > 0
    assert manifest.processor_event_count > 0

    for rec in obs_run.observable.observations:
        assert rec.occurred_at.utcoffset() == timedelta(0)
        assert rec.occurred_at <= rec.received_at <= rec.available_at
        if rec.event_type in ("network.endpoint", "atm.terminal", "merchant.pos", "processor.event"):
            assert rec.physical_position_established is False
        if rec.latitude is None or rec.longitude is None:
            assert rec.latitude is None and rec.longitude is None
            assert rec.physical_position_established is False

    # Verify delayed availability hides late-arriving records at earlier point-in-time cutoffs
    delayed_rec = next(o for o in obs_run.observable.observations if o.available_at > o.occurred_at)
    early_boundary = FeatureConsumerBoundary(
        tenant_id=obs06.tenant_id,
        decision_at=delayed_rec.occurred_at,
    )
    with pytest.raises(TemporalLeakageError):
        early_boundary.admit(delayed_rec, strict_temporal=True)
    assert early_boundary.admit(delayed_rec, strict_temporal=False) is None
    late_boundary = FeatureConsumerBoundary(
        tenant_id=obs06.tenant_id,
        decision_at=delayed_rec.available_at,
    )
    assert late_boundary.admit(delayed_rec, strict_temporal=True) == delayed_rec


# ---------------------------------------------------------------------------
# 4. Determinism, seed isolation & cross-process reproducibility
# ---------------------------------------------------------------------------

def test_phase08_reproducibility_seed_isolation_and_cross_process_determinism(
    geo_service: GeographyService,
) -> None:
    cfg06 = SimulationConfig(config_id="PHASE08-REPRO-16C-5D", num_customers=16, num_days=5)
    obs06, truth06 = SimulationEngine(geo_service, cfg06).run_with_truth()
    bank = simulate_banking(obs06, truth06, BankingConfig(activity_seed=707_007))

    run1 = simulate_observations(geo_service, obs06, truth06, bank, ObservationConfig(observation_seed=808_008))
    run2 = simulate_observations(geo_service, obs06, truth06, bank, ObservationConfig(observation_seed=808_008))
    assert run1.observable.ordered_observations_sha256 == run2.observable.ordered_observations_sha256
    assert run1.truth_manifest.truth_links_sha256 == run2.truth_manifest.truth_links_sha256

    # Changing ONLY observation_seed alters observations while leaving Phase 06A and Phase 07 untouched
    run_alt = simulate_observations(geo_service, obs06, truth06, bank, ObservationConfig(observation_seed=909_009))
    assert run_alt.observable.ordered_observations_sha256 != run1.observable.ordered_observations_sha256
    assert run_alt.truth_manifest.truth_links_sha256 != run1.truth_manifest.truth_links_sha256
    assert {e.event_id for e in run1.observable.observations}.isdisjoint(
        e.event_id for e in run_alt.observable.observations
    )

    # Cross-process determinism under distinct PYTHONHASHSEED values
    snippet = (
        "from pathlib import Path; "
        "from geofintrust.geography import GeographyService; "
        "from geofintrust.simulation import SimulationConfig, SimulationEngine; "
        "from geofintrust.simulation.observations import ObservationConfig, run_phase08_simulation; "
        "geo = GeographyService.from_bundle_dir(Path('data/reference/phase05_muenster_dortmund')); "
        "cfg = SimulationConfig(config_id='PHASE08-XPROC', num_customers=10, num_days=4); "
        "run = run_phase08_simulation(SimulationEngine(geo, cfg), observation_config=ObservationConfig(observation_seed=808008)); "
        "print(run.observable.ordered_observations_sha256)"
    )
    digests = []
    for hash_seed in ("23", "777777"):
        env = {**os.environ, "PYTHONHASHSEED": hash_seed, "PYTHONPATH": str(ROOT / "src")}
        proc = subprocess.run(
            [sys.executable, "-c", snippet],
            cwd=ROOT,
            env=env,
            capture_output=True,
            text=True,
            timeout=60,
            check=True,
        )
        digests.append(proc.stdout.strip())
    assert len(digests[0]) == 64
    assert digests[0] == digests[1]


def test_phase08_clocks_and_delivery_bound_for_every_channel(geo_service, phase08_world):
    obs, truth, book, baseline = phase08_world
    for limit, run in (
        (ObservationConfig().max_delay_seconds, baseline),
        (5, simulate_observations(geo_service, obs, truth, book, ObservationConfig(
            max_delay_seconds=5, max_clock_skew_seconds=600,
        ))),
    ):
        events = {(e.source, e.event_id): e for e in run.observable.observations}
        assert len(events) == len(run.truth_links)
        for link in run.truth_links:
            event = events.pop((link.source, link.event_id))
            capture = link.true_occurred_at_utc
            assert link.reported_occurred_at_utc == event.occurred_at
            assert event.occurred_at == capture + timedelta(seconds=link.clock_skew_seconds)
            assert event.received_at == capture + timedelta(seconds=link.delivery_delay_seconds)
            assert event.available_at == event.received_at + timedelta(seconds=link.availability_lag_seconds)
            assert 0 < link.delivery_delay_seconds <= limit
            assert capture <= event.available_at <= capture + timedelta(seconds=limit)
            assert event.occurred_at <= event.received_at <= event.available_at
        assert not events


def test_phase08_distinct_evaluation_records_even_at_one_instant(phase08_world):
    _, truth, _, run = phase08_world
    by_session = {slot.session_ref: slot.session_truth_id for slot in truth.activity_slots}
    records = {r.truth_id: r for r in truth.truth_records}
    stamps = defaultdict(set)
    linked = set()
    for link in run.truth_links:
        assert link.linked_truth_id == by_session[link.session_ref]
        row = records[link.linked_truth_id]
        assert row.tenant_id == link.tenant_id and row.subject_ref == link.subject_ref
        assert (row.true_longitude, row.true_latitude) == (link.true_coordinate.longitude, link.true_coordinate.latitude)
        stamps[row.subject_ref, row.simulator_clock].add(row.truth_id)
        linked.add(row.truth_id)
    assert len(linked) == len(truth.sessions)
    assert max(map(len, stamps.values())) >= 2


def test_phase08_no_primary_or_secondary_vpn_on_incapable_device(phase08_world):
    _, truth, _, run = phase08_world
    sessions = {s.session_ref: s for s in truth.sessions}
    installed = {(p.subject_ref, d.device_ref) for p in truth.profiles for d in p.enrolled_devices if d.vpn_installed}
    counts = defaultdict(int)
    for link in run.truth_links:
        if link.event_type != "network.endpoint":
            continue
        session = sessions[link.session_ref]
        if link.true_vpn_active:
            assert (session.subject_ref, session.device_ref) in installed
        counts[link.session_ref] += 1
    assert any(n > 1 and (sessions[k].subject_ref, sessions[k].device_ref) not in installed for k, n in counts.items())
    assert all(sessions[k].true_vpn_active for k in run.truth_manifest.t04_vpn_no_physical_session_refs)


def test_phase08_reversed_purchases_retain_original_pos_and_processor_times(phase08_world):
    _, _, banking, run = phase08_world
    grouped = defaultdict(dict)
    for link in run.truth_links:
        grouped[link.session_ref][link.event_type] = link
    reversed_cards = 0
    for receipt in banking.receipts:
        req = receipt.payment
        if req.kind == "salary":
            continue
        signals = grouped[req.session_ref]
        if req.kind == "card":
            assert signals["merchant.pos"].true_occurred_at_utc == req.requested_at
            if receipt.state == "reversed":
                reversed_cards += 1
                assert signals["merchant.pos"].true_occurred_at_utc < receipt.history[-1].at
        if req.kind == "atm":
            assert signals["atm.terminal"].true_occurred_at_utc == req.requested_at
        assert timedelta(seconds=1) <= (
            signals["processor.event"].true_occurred_at_utc - req.requested_at
        ) <= timedelta(seconds=5)
    assert reversed_cards > 0


def test_phase08_rejects_mixed_financial_handoff(geo_service, phase08_world):
    observed, truth, book, _ = phase08_world
    alt_cfg = SimulationConfig(num_customers=12, num_days=4)
    other_obs, other_truth = SimulationEngine(geo_service, alt_cfg).run_with_truth()
    foreign = simulate_banking(other_obs, other_truth)
    assert foreign.accounts[0].subject_ref in {p.subject_ref for p in truth.profiles}
    with pytest.raises(ValueError):
        simulate_observations(geo_service, observed, truth, foreign)
    with pytest.raises(ValueError):
        simulate_observations(geo_service, observed, other_truth, book)
    first = next(r for r in book.receipts if r.payment.kind == "card")
    other = next(r for r in book.receipts if r.payment.subject_ref != first.payment.subject_ref
                 and r.payment.kind == "card")
    for changes in (
        {"subject_ref": other.payment.subject_ref, "account_ref": other.payment.account_ref},
        {"session_ref": other.payment.session_ref}, {"session_ref": "UNKNOWN"},
        {"trace_id": other.payment.trace_id}, {"tenant_id": "SIM-OTHER"},
    ):
        req = first.payment.model_copy(update=changes)
        altered = first.model_copy(update={"payment": req})
        receipts = tuple(altered if r == first else r for r in book.receipts)
        with pytest.raises(ValueError):
            simulate_observations(geo_service, observed, truth, book.model_copy(update={"receipts": receipts}))
    with pytest.raises(ValueError):
        simulate_observations(geo_service, observed, truth, book.model_copy(update={"receipts": book.receipts[1:]}))


def test_phase08_never_manufactures_vpn_when_none_is_active(geo_service):
    base = SimulationConfig(num_customers=3, num_days=1)
    cfg = base.model_copy(update={"seeds": base.seeds.model_copy(update={"network_noise_seed": 4})})
    observed, truth = SimulationEngine(geo_service, cfg).run_with_truth()
    assert truth.sessions and not any(s.true_vpn_active for s in truth.sessions)
    book = simulate_banking(observed, truth)
    run = simulate_observations(geo_service, observed, truth, book)
    first = {}
    for link in sorted(run.truth_links, key=lambda x: x.true_occurred_at_utc):
        if link.event_type == "network.endpoint":
            first.setdefault(link.session_ref, link.true_vpn_active)
    assert first and not any(first.values())
    assert not run.truth_manifest.t04_vpn_no_physical_session_refs


def test_phase08_replay_scopes_distinguish_payload_options(geo_service, phase08_world):
    obs, truth, book, run = phase08_world

    def keys(stream):
        return {(ev.tenant_id, ev.source, ev.event_id) for ev in stream.observable.observations}

    base = keys(run)
    assert len(base) == len(run.observable.observations)
    for cfg in (
        ObservationConfig(max_delay_seconds=5),
        ObservationConfig(max_clock_skew_seconds=0),
        ObservationConfig(ensure_required_scenarios=False),
        ObservationConfig(source_merchant="sim-shop-alt"),
    ):
        alternate = simulate_observations(geo_service, obs, truth, book, cfg)
        assert base.isdisjoint(keys(alternate))
    neutral = simulate_observations(geo_service, obs, truth, book, ObservationConfig(max_observations=len(base)))
    assert neutral.observable == run.observable
    other = simulate_banking(obs, truth, BankingConfig(activity_seed=17))
    assert base.isdisjoint(keys(simulate_observations(geo_service, obs, truth, other)))


# ---------------------------------------------------------------------------
# 5. Truth isolation, budgets, scope rejection & static AST import guards
# ---------------------------------------------------------------------------

def test_phase08_truth_isolation_boundary_budgets_and_static_ast_guard(
    geo_service: GeographyService,
    phase08_world,
) -> None:
    obs06, truth06, banking, obs_run = phase08_world

    max_avail = max(o.available_at for o in obs_run.observable.observations)
    boundary = FeatureConsumerBoundary(tenant_id=obs06.tenant_id, decision_at=max_avail)

    # Every observable record passes FeatureConsumerBoundary and contains zero truth-only fields
    admitted = boundary.filter_visible(obs_run.observable.observations, strict_temporal=True)
    assert len(admitted) == len(obs_run.observable.observations)
    for rec in obs_run.observable.observations:
        assert TRUTH_ONLY_FIELDS.isdisjoint(rec.model_dump(mode="json").keys())

    # Evaluation-only objects are unconditionally rejected by FeatureConsumerBoundary
    for forbidden in (obs_run, obs_run.truth_manifest, obs_run.truth_links[0]):
        with pytest.raises(TruthLeakageError):
            boundary.admit(forbidden)

    # Budget and scope enforcement
    with pytest.raises(SimulationBudgetExceededError):
        simulate_observations(
            geo_service,
            obs06,
            truth06,
            banking,
            ObservationConfig(max_observations=100),
        )
    with pytest.raises(ValueError, match="Mismatched Phase 06A"):
        simulate_observations(
            geo_service,
            obs06.model_copy(update={"tenant_id": "SIM-OTHER-99"}),
            truth06,
            banking,
        )

    # Static AST guard: online/observable packages NEVER import simulation.observations or truth
    for pkg in ("contracts", "cases", "policies", "integrations", "operator_cli", "geography", "ledger_demo"):
        pkg_dir = ROOT / "src" / "geofintrust" / pkg
        for py_file in sorted(pkg_dir.rglob("*.py")):
            tree = ast.parse(py_file.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        assert "simulation.observations" not in alias.name
                        assert "simulation.truth" not in alias.name
                elif isinstance(node, ast.ImportFrom):
                    mod = node.module or ""
                    assert "simulation.observations" not in mod
                    assert "simulation.truth" not in mod

    sim_init = (ROOT / "src" / "geofintrust" / "simulation" / "__init__.py").read_text(encoding="utf-8")
    assert "observations" not in sim_init


# ---------------------------------------------------------------------------
# 6. Live PostgreSQL/PostGIS: T04, two-endpoint CaseReadService & eval-only truth join
# ---------------------------------------------------------------------------

def test_phase08_live_postgis_t04_replay_case_read_and_eval_only_truth_join(
    pg_obs_cluster: dict,
    geo_service: GeographyService,
    phase08_world,
) -> None:
    obs06, truth06, _banking, obs_run = phase08_world

    # Pick one T04 VPN-without-physical session AND one multi-endpoint legitimate session
    t04_sess_ref = obs_run.truth_manifest.t04_vpn_no_physical_session_refs[0]
    multi_sess_ref = next(
        s for s in obs_run.truth_manifest.multi_endpoint_session_refs if s != t04_sess_ref
    )

    obs_by_sess: dict[str, list] = defaultdict(list)
    for rec in obs_run.observable.observations:
        if rec.session_ref is not None:
            obs_by_sess[rec.session_ref].append(rec)

    auth_by_sess: dict[str, list] = defaultdict(list)
    for ev in obs06.events:
        if ev.session_ref is not None and ev.event_type.startswith("auth."):
            auth_by_sess[ev.session_ref].append(ev)

    t04_events = [*auth_by_sess[t04_sess_ref], *obs_by_sess[t04_sess_ref]]
    # For multi-endpoint verification, include its auth + network.endpoint records
    multi_net_events = [
        *auth_by_sess[multi_sess_ref],
        *[o for o in obs_by_sess[multi_sess_ref] if o.event_type == "network.endpoint"],
    ]
    t04_trace = t04_events[0].trace_id
    multi_trace = multi_net_events[0].trace_id

    role_engines: dict[str, Engine] = pg_obs_cluster["role_engines"]
    clock = _ManualClock(datetime(2026, 12, 30, 12, 50, 0, tzinfo=UTC))
    authority = TenantContextAuthority(clock=clock)
    ingest_ctx = authority.issue(
        tenant_id=obs06.tenant_id,
        principal_id="SVC-PHASE08-INGEST",
        role_scope="ingest",
        purpose="phase08-live-replay",
    )
    reader_ctx = authority.issue(
        tenant_id=obs06.tenant_id,
        principal_id="SVC-PHASE08-READ",
        role_scope="reader",
        purpose="phase08-live-read",
    )
    eval_ctx = authority.issue(
        tenant_id=obs06.tenant_id,
        principal_id="SVC-PHASE08-EVAL",
        role_scope="eval",
        purpose="phase08-eval-truth-join",
    )

    storage_repo = StorageRepository(role_engines["gft_ingest_role"], authority)
    for ev in (*t04_events, *multi_net_events):
        replay_ctx = HistoricalReplayContext(
            tenant_id=obs06.tenant_id,
            authenticated_source=ev.source,
            replay_authority="SIM-PHASE08-HARNESS",
            replay_run_id="RUN-PHASE08-LIVE-001",
            replayed_at=clock.current,
        )
        first = storage_repo.replay_and_store(ev.model_dump(mode="json"), replay_ctx, ingest_ctx)
        assert first.status == "accepted"
        retry = storage_repo.replay_and_store(ev.model_dump(mode="json"), replay_ctx, ingest_ctx)
        assert retry.status == "duplicate"

    reader_repo = ReaderRepository(role_engines["gft_reader_role"], authority)
    registry = CaseTraceRegistry(
        (
            CaseTraceBinding(tenant_id=obs06.tenant_id, case_id="CASE-T04-001", trace_id=t04_trace),
            CaseTraceBinding(tenant_id=obs06.tenant_id, case_id="CASE-MULTI-EP-001", trace_id=multi_trace),
        )
    )
    case_svc = CaseReadService(reader_repo, authority, case_trace_registry=registry)

    # T04 through Phase 04 CaseReadService: confirmed/possible VPN with no physical signal
    t04_cutoff = max(e.available_at for e in t04_events)
    t04_case = case_svc.get_case(reader_ctx, case_id="CASE-T04-001", as_of=t04_cutoff)
    assert t04_case.observations_summary.physical_location_status == "unknown"
    assert t04_case.physical_travel_status == "unestablished"
    assert t04_case.observations_summary.proxy_signal in ("confirmed", "possible")
    assert t04_case.action_status == "none"

    # Multi-endpoint legitimate session through CaseReadService: >=2 endpoints, no invented physical travel
    multi_cutoff = max(e.available_at for e in multi_net_events)
    multi_case = case_svc.get_case(reader_ctx, case_id="CASE-MULTI-EP-001", as_of=multi_cutoff)
    assert len(multi_case.observations_summary.network_endpoints) == 2
    assert multi_case.observations_summary.physical_location_status == "unknown"
    assert multi_case.physical_travel_status == "unestablished"

    # Only an evaluation identity (gft_eval_role) can join observable events back to true location
    links_by_key = {(lnk.source, lnk.event_id): lnk for lnk in obs_run.truth_links}
    needed_truth_ids = {
        links_by_key[(ev.source, ev.event_id)].linked_truth_id
        for ev in (*t04_events, *multi_net_events)
        if (ev.source, ev.event_id) in links_by_key
        and links_by_key[(ev.source, ev.event_id)].linked_truth_id is not None
    }
    truth_by_id = {tr.truth_id: tr for tr in truth06.truth_records}
    eval_repo = EvaluationTruthRepository(role_engines["gft_eval_role"], authority)
    for tid in sorted(needed_truth_ids):
        eval_repo.insert_simulation_truth(truth_by_id[tid], eval_ctx)

    eval_rows = eval_repo.list_simulation_truth(eval_ctx)
    assert {row["truth_id"] for row in eval_rows} == needed_truth_ids

    # Reuse the tenant and source across configured payload variants. Each
    # variant must ingest once and classify its own exact retry as a duplicate.
    for variant in (
        ObservationConfig(), ObservationConfig(max_delay_seconds=5),
        ObservationConfig(max_clock_skew_seconds=0), ObservationConfig(ensure_required_scenarios=False),
    ):
        projected = simulate_observations(geo_service, obs06, truth06, _banking, variant)
        sample = next(o for o in projected.observable.observations if o.event_type == "processor.event")
        ctx = HistoricalReplayContext(
            tenant_id=obs06.tenant_id,
            authenticated_source=sample.source,
            replay_authority="SIM-PHASE08-HARNESS",
            replay_run_id="RUN-PHASE08-SCOPE",
            replayed_at=clock.current,
        )
        for expected in ("accepted", "duplicate"):
            stored = storage_repo.replay_and_store(sample.model_dump(mode="json"), ctx, ingest_ctx)
            assert stored.status == expected

    # Confirm gft_reader_role is strictly denied access to research_truth.simulation_truth
    with pytest.raises(ProgrammingError), role_engines["gft_reader_role"].connect() as conn:
        conn.execute(text("SELECT count(*) FROM research_truth.simulation_truth"))
