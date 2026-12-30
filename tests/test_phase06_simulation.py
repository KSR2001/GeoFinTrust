"""Phase 06 permanent automated tests — Synthetic customers, devices and movement.

Covers:
1. Default 100-customer / 7-day baseline: pseudonymous population, coarse household-independent
   zones, enrolled devices, schedules, travel preferences, banking frequencies, remote work,
   changing routines, weekends/exceptions, normal travel (road + rail/air), repeat VPN users,
   low-history customers, non-overlapping physical journeys, and session coherence.
2. Exact reproducibility & cross-process ordered event fingerprints (invariant to PYTHONHASHSEED).
3. Strict four-domain seed isolation (population, mobility, network_noise, incident_selection)
   and plausible distribution diversity across changed seeds.
4. Local-time (Europe/Berlin) to UTC conversion and spring-forward / fall-back DST transitions.
5. Truth isolation, FeatureConsumerBoundary admission, ADR-13 non-fabrication, and static AST
   guard preventing online/observable modules from importing ``geofintrust.simulation.truth``.
6. Bounded CPU/memory limits, discrete-event scheduler guarantees, and explicit
   ``same_snapped_node`` / broken-route non-fabrication handling.
7. Live PostgreSQL/PostGIS end-to-end integration: bit-for-bit parity between offline bundle
   and live PostGIS geography, ``StorageRepository`` replay deduplication, and
   ``EvaluationTruthRepository`` role-isolated truth persistence.
"""

from __future__ import annotations

import ast
import itertools
import os
import random
import re
import secrets
import shutil
import socket
import subprocess
import sys
import time
from collections import Counter, defaultdict
from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from alembic import command
from alembic.config import Config
from pydantic import ValidationError
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import OperationalError, ProgrammingError

import geofintrust.simulation as public_simulation
from geofintrust.contracts import (
    TRUTH_ONLY_FIELDS,
    FeatureConsumerBoundary,
    HistoricalReplayContext,
    ObservationRecord,
    TruthLeakageError,
)
from geofintrust.geography import (
    GeographicAssessmentScope,
    GeographyAdminRepository,
    GeographyReadRepository,
    GeographyService,
    RoadEdgeRecord,
    RoadGraph,
    RoadNodeRecord,
    Wgs84Coordinate,
    load_verified_bundle,
    point_in_multipolygon,
)
from geofintrust.geography.coordinates import BoundingBox
from geofintrust.simulation import (
    DiscreteEventScheduler,
    RegionalZone,
    SimulationBudgetExceededError,
    SimulationConfig,
    SimulationEngine,
    SimulationLimits,
    SimulationSeeds,
    compute_ordered_events_sha256,
    local_wall_to_utc,
    run_phase06_simulation,
)
from geofintrust.simulation.engine import _BoundedRouteCache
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

_PSEUDONYMOUS_SUBJECT_RE = re.compile(r"^SUBJ-\d{4}$")
_PSEUDONYMOUS_CUSTOMER_RE = re.compile(r"^CUST-\d{4}$")
_PSEUDONYMOUS_DEVICE_RE = re.compile(r"^DEV-\d{4}-\d{2}$")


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


@pytest.fixture(scope="module")
def verified_bundle():
    return load_verified_bundle(BUNDLE_DIR)


@pytest.fixture(scope="module")
def geo_service(verified_bundle) -> GeographyService:
    return GeographyService(bundles=(verified_bundle,))


@pytest.fixture(scope="module")
def default_run(geo_service: GeographyService):
    engine = SimulationEngine(geo_service, SimulationConfig())
    return engine, engine.run_with_truth()


@pytest.fixture(scope="module")
def pg_sim_cluster() -> Iterator[dict]:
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
    db_name = "gft_phase06_sim"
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

        _run_alembic(admin_url, "upgrade", "head")
        provision_scoped_roles(admin_engine, role_pws)
        apply_role_grants(admin_engine)

        for role_name, pw in role_pws.items():
            role_engines[role_name] = create_engine(_pg_url(role_name, pw, port, db_name), pool_pre_ping=True)

        yield {
            "admin_engine": admin_engine,
            "role_engines": role_engines,
            "db_name": db_name,
        }
    finally:
        for eng in role_engines.values():
            eng.dispose()
        if admin_engine is not None:
            admin_engine.dispose()
        subprocess.run(["docker", "rm", "-f", cid], capture_output=True, check=False, timeout=30)


# ---------------------------------------------------------------------------
# 1. Default 100-customer / 7-day baseline & required exit-evidence cohorts
# ---------------------------------------------------------------------------

def test_phase06_default_100_customers_7_days_and_required_cohorts(default_run) -> None:
    engine, (obs, truth) = default_run

    # Population & privacy invariants
    assert obs.summary.num_customers == 100
    assert obs.summary.num_days == 7
    assert len(truth.profiles) == 100
    assert obs.summary.distinct_subjects_observed == 100
    assert obs.summary.distinct_devices_observed >= 100

    # Household-independent coarse zones strictly inside official NRW municipalities
    boundaries_by_code = {b.boundary_code: b for b in engine.catalog.boundaries}
    for zone in engine.catalog.zones:
        assert zone.zone_radius_meters >= 600.0
        boundary = boundaries_by_code[zone.municipality_code]
        assert (
            point_in_multipolygon(zone.center, boundary.multipolygon_coordinates)
            or zone.snap_distance_meters <= 1_500.0
        )

    for prof in truth.profiles:
        assert _PSEUDONYMOUS_CUSTOMER_RE.fullmatch(prof.customer_id)
        assert _PSEUDONYMOUS_SUBJECT_RE.fullmatch(prof.subject_ref)
        assert len(prof.enrolled_devices) >= 1
        for dev in prof.enrolled_devices:
            assert _PSEUDONYMOUS_DEVICE_RE.fullmatch(dev.device_ref)
        assert prof.home_zone_id in engine.catalog.zones_by_id
        assert prof.work_zone_id in engine.catalog.zones_by_id
        assert 0.0 <= prof.remote_work_probability <= 1.0
        assert prof.banking_frequency_per_week > 0.0

    # Required cohorts and routines
    assert truth.private_manifest.normal_traveler_customer_count >= 10
    assert truth.private_manifest.repeat_vpn_customer_count >= 1
    assert truth.private_manifest.low_history_customer_count >= 1
    assert truth.private_manifest.routine_change_customer_count >= 10

    # Normal travel: connected real OSM road journeys + long-distance rail/air without road routing
    mode_counts = Counter(j.travel_mode for j in truth.journeys)
    assert mode_counts["motor_vehicle_regional"] >= 200
    assert mode_counts["rail_intercity"] + mode_counts["air_commercial"] >= 4
    for j in truth.journeys:
        assert j.departed_at_utc.utcoffset() == timedelta(0)
        assert j.arrived_at_utc.utcoffset() == timedelta(0)
        assert j.arrived_at_utc > j.departed_at_utc
        assert j.duration_seconds > 0
        if j.travel_mode == "motor_vehicle_regional":
            assert j.route_status == "connected"
            assert j.road_distance_meters is not None and j.road_distance_meters > 0.0
        elif j.travel_mode in ("rail_intercity", "air_commercial"):
            assert j.route_status == "long_distance_distribution"
            assert j.road_distance_meters is None
            assert j.transfer_delay_seconds > 0

    # Weekends and exception days both simulated
    assert any(j.is_weekend for j in truth.journeys)
    assert any(not j.is_weekend for j in truth.journeys)
    assert any(j.is_exception_day for j in truth.journeys)
    assert any(s.is_remote_work_day for s in truth.sessions)
    assert any(s.is_weekend for s in truth.sessions)

    # Non-overlapping physical journeys per customer and stationary session coherence
    journeys_by_subj: dict[str, list] = defaultdict(list)
    for j in truth.journeys:
        journeys_by_subj[j.subject_ref].append(j)
    for subj, jlist in journeys_by_subj.items():
        jlist.sort(key=lambda item: (item.departed_at_utc, item.journey_id))
        for prev_j, next_j in itertools.pairwise(jlist):
            assert prev_j.arrived_at_utc <= next_j.departed_at_utc, (
                f"Overlapping physical journeys for {subj}"
            )
    for sess in truth.sessions:
        for j in journeys_by_subj[sess.subject_ref]:
            assert not (j.departed_at_utc < sess.occurred_at_utc < j.arrived_at_utc), (
                f"Session {sess.session_ref} collided with active journey {j.journey_id}"
            )

    # Repeat VPN user verification
    vpn_counts = Counter(s.subject_ref for s in truth.sessions if s.true_vpn_active)
    repeat_vpn_subjects = [p.subject_ref for p in truth.profiles if p.is_repeat_vpn_user]
    assert sum(1 for subj in repeat_vpn_subjects if vpn_counts[subj] >= 2) >= 1
    assert obs.summary.international_network_endpoint_events >= 10
    assert obs.summary.proxy_signal_counts["confirmed"] > 0
    assert obs.summary.proxy_signal_counts["possible"] > 0

    # Low-history customer verification
    sess_counts = Counter(s.subject_ref for s in truth.sessions)
    low_hist_subjects = [p.subject_ref for p in truth.profiles if p.is_low_history]
    est_subjects = [p.subject_ref for p in truth.profiles if not p.is_low_history]
    for subj in low_hist_subjects:
        assert 1 <= sess_counts[subj] <= 3
    avg_low = sum(sess_counts[s] for s in low_hist_subjects) / len(low_hist_subjects)
    avg_est = sum(sess_counts[s] for s in est_subjects) / len(est_subjects)
    assert avg_low < avg_est

    # Missing physical location is explicitly modelled alongside present physical estimates
    assert obs.summary.physical_estimate_events > 0
    assert obs.summary.sessions_without_physical_estimate > 0
    assert len(truth.activity_slots) == len(truth.sessions)


# ---------------------------------------------------------------------------
# 2. Exact reproducibility & cross-process ordered event fingerprints
# ---------------------------------------------------------------------------

def test_phase06_reproducibility_and_cross_process_fingerprints(
    geo_service: GeographyService,
) -> None:
    cfg = SimulationConfig(
        config_id="PHASE06-REPRO-18C-5D",
        num_customers=18,
        num_days=5,
        seeds=SimulationSeeds(
            population_seed=11_111,
            mobility_seed=22_222,
            network_noise_seed=33_333,
            incident_selection_seed=44_444,
        ),
    )
    obs1, truth1 = SimulationEngine(geo_service, cfg).run_with_truth()
    obs2, truth2 = SimulationEngine(geo_service, cfg).run_with_truth()
    obs3 = run_phase06_simulation(geo_service, cfg)

    assert obs1.ordered_events_sha256 == obs2.ordered_events_sha256 == obs3.ordered_events_sha256
    assert obs1.event_fingerprints == obs2.event_fingerprints
    assert compute_ordered_events_sha256(obs1.event_fingerprints) == obs1.ordered_events_sha256
    assert truth1.private_manifest.population_sha256 == truth2.private_manifest.population_sha256
    assert (
        truth1.private_manifest.truth_trajectories_sha256
        == truth2.private_manifest.truth_trajectories_sha256
    )
    assert truth1.private_manifest.ordered_truth_sha256 == truth2.private_manifest.ordered_truth_sha256
    assert truth1.private_manifest.incident_plan_sha256 == truth2.private_manifest.incident_plan_sha256

    # Cross-process determinism under distinct PYTHONHASHSEED values
    snippet = (
        "from pathlib import Path; "
        "from geofintrust.geography import GeographyService; "
        "from geofintrust.simulation import SimulationConfig, SimulationSeeds, run_phase06_simulation; "
        "geo = GeographyService.from_bundle_dir(Path('data/reference/phase05_muenster_dortmund')); "
        "cfg = SimulationConfig(config_id='PHASE06-XPROC', num_customers=10, num_days=4, "
        "seeds=SimulationSeeds(population_seed=71, mobility_seed=72, network_noise_seed=73, incident_selection_seed=74)); "
        "print(run_phase06_simulation(geo, cfg).ordered_events_sha256)"
    )
    digests = []
    for hash_seed in ("17", "987654321"):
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


# ---------------------------------------------------------------------------
# 3. Four-domain seed isolation & distribution diversity
# ---------------------------------------------------------------------------

def test_phase06_four_seed_isolation_and_distribution_diversity(
    geo_service: GeographyService,
) -> None:
    base_seeds = SimulationSeeds(
        population_seed=1001,
        mobility_seed=2002,
        network_noise_seed=3003,
        incident_selection_seed=4004,
    )
    base_cfg = SimulationConfig(config_id="PHASE06-SEED-ISO", num_customers=24, num_days=7, seeds=base_seeds)
    obs_base, truth_base = SimulationEngine(geo_service, base_cfg).run_with_truth()

    # 3a. Changing ONLY incident_selection_seed preserves population, mobility, and observable events
    cfg_inc = base_cfg.model_copy(
        update={"seeds": base_seeds.model_copy(update={"incident_selection_seed": 9999})}
    )
    obs_inc, truth_inc = SimulationEngine(geo_service, cfg_inc).run_with_truth()
    assert truth_inc.private_manifest.population_sha256 == truth_base.private_manifest.population_sha256
    assert (
        truth_inc.private_manifest.truth_trajectories_sha256
        == truth_base.private_manifest.truth_trajectories_sha256
    )
    assert obs_inc.ordered_events_sha256 == obs_base.ordered_events_sha256
    assert truth_inc.private_manifest.incident_plan_sha256 != truth_base.private_manifest.incident_plan_sha256

    # 3b. Changing ONLY network_noise_seed preserves population and physical trajectories, alters observables
    cfg_net = base_cfg.model_copy(
        update={"seeds": base_seeds.model_copy(update={"network_noise_seed": 8888})}
    )
    obs_net, truth_net = SimulationEngine(geo_service, cfg_net).run_with_truth()
    assert truth_net.private_manifest.population_sha256 == truth_base.private_manifest.population_sha256
    assert (
        truth_net.private_manifest.truth_trajectories_sha256
        == truth_base.private_manifest.truth_trajectories_sha256
    )
    assert obs_net.ordered_events_sha256 != obs_base.ordered_events_sha256

    # 3c. Changing ONLY mobility_seed preserves population, alters physical trajectories and observables
    cfg_mob = base_cfg.model_copy(
        update={"seeds": base_seeds.model_copy(update={"mobility_seed": 7777})}
    )
    obs_mob, truth_mob = SimulationEngine(geo_service, cfg_mob).run_with_truth()
    assert truth_mob.private_manifest.population_sha256 == truth_base.private_manifest.population_sha256
    assert (
        truth_mob.private_manifest.truth_trajectories_sha256
        != truth_base.private_manifest.truth_trajectories_sha256
    )
    assert obs_mob.ordered_events_sha256 != obs_base.ordered_events_sha256
    assert len(truth_mob.journeys) > 0 and len(obs_mob.events) > 0

    # 3d. Changing ONLY population_seed alters population, mobility, and observables while staying plausible
    cfg_pop = base_cfg.model_copy(
        update={"seeds": base_seeds.model_copy(update={"population_seed": 6666})}
    )
    obs_pop, truth_pop = SimulationEngine(geo_service, cfg_pop).run_with_truth()
    assert truth_pop.private_manifest.population_sha256 != truth_base.private_manifest.population_sha256
    assert (
        truth_pop.private_manifest.truth_trajectories_sha256
        != truth_base.private_manifest.truth_trajectories_sha256
    )
    assert obs_pop.ordered_events_sha256 != obs_base.ordered_events_sha256
    assert truth_pop.private_manifest.repeat_vpn_customer_count >= 1
    assert truth_pop.private_manifest.low_history_customer_count >= 1
    assert obs_pop.summary.distinct_subjects_observed == 24


# ---------------------------------------------------------------------------
# 4. Local-time (Europe/Berlin) to UTC conversion & DST transitions
# ---------------------------------------------------------------------------

def test_phase06_local_time_utc_and_dst_transitions(geo_service: GeographyService) -> None:
    berlin = ZoneInfo("Europe/Berlin")

    # Winter CET (UTC+1): 08:30 local == 07:30Z
    winter_utc, winter_adj = local_wall_to_utc(date(2026, 11, 2), 8 * 60 + 30, 15, tz=berlin)
    assert winter_utc == datetime(2026, 11, 2, 7, 30, 15, tzinfo=UTC)
    assert winter_adj is False

    # Summer CEST (UTC+2): 08:30 local == 06:30Z
    summer_utc, summer_adj = local_wall_to_utc(date(2026, 7, 15), 8 * 60 + 30, 0, tz=berlin)
    assert summer_utc == datetime(2026, 7, 15, 6, 30, 0, tzinfo=UTC)
    assert summer_adj is False

    # Spring-forward nonexistent local time (2026-03-29 02:30 CET->CEST jumps 02:00 -> 03:00)
    spring_utc, spring_adj = local_wall_to_utc(date(2026, 3, 29), 2 * 60 + 30, 0, tz=berlin)
    assert spring_adj is True
    assert spring_utc == datetime(2026, 3, 29, 1, 30, 0, tzinfo=UTC)
    assert spring_utc.astimezone(berlin).hour == 3

    # Fall-back ambiguous local time (2026-10-25 02:30 CEST->CET): fold=0 vs fold=1 differ by 1 hour
    fall0_utc, fall0_adj = local_wall_to_utc(date(2026, 10, 25), 2 * 60 + 30, 0, tz=berlin, fold=0)
    fall1_utc, fall1_adj = local_wall_to_utc(date(2026, 10, 25), 2 * 60 + 30, 0, tz=berlin, fold=1)
    assert fall0_adj is False and fall1_adj is False
    assert fall0_utc == datetime(2026, 10, 25, 0, 30, 0, tzinfo=UTC)
    assert fall1_utc == datetime(2026, 10, 25, 1, 30, 0, tzinfo=UTC)
    assert (fall1_utc - fall0_utc) == timedelta(hours=1)

    # Full multi-day simulation spanning BOTH spring-forward and fall-back DST weekends
    for start_d, cfg_id in (
        (date(2026, 3, 27), "PHASE06-DST-SPRING"),
        (date(2026, 10, 23), "PHASE06-DST-FALL"),
    ):
        cfg = SimulationConfig(
            config_id=cfg_id,
            start_local_date=start_d,
            num_days=4,
            num_customers=15,
        )
        obs, truth = SimulationEngine(geo_service, cfg).run_with_truth()
        assert len(obs.events) > 0
        for ev in obs.events:
            assert ev.occurred_at.utcoffset() == timedelta(0)
            assert ev.occurred_at <= ev.received_at <= ev.available_at
        for j in truth.journeys:
            assert j.arrived_at_utc > j.departed_at_utc


# ---------------------------------------------------------------------------
# 5. Truth isolation, FeatureConsumerBoundary, ADR-13 & static AST guard
# ---------------------------------------------------------------------------

def test_phase06_truth_isolation_adr13_and_static_import_boundary(
    geo_service: GeographyService,
    default_run,
) -> None:
    _, (obs, truth) = default_run

    # Public simulation package never exports evaluation-only truth models
    for forbidden_name in (
        "SimulationTruthBundle",
        "SimulatedCustomerProfile",
        "SimulatedJourneyTruth",
        "PrivateSimulationManifest",
        "IncidentSlotPlan",
    ):
        assert not hasattr(public_simulation, forbidden_name)

    # FeatureConsumerBoundary rejects every evaluation-only truth record
    boundary = FeatureConsumerBoundary(
        tenant_id=obs.tenant_id,
        decision_at=obs.window_end_utc + timedelta(minutes=5),
    )
    for forbidden_obj in (
        truth,
        truth.private_manifest,
        truth.profiles[0],
        truth.journeys[0],
        truth.sessions[0],
        truth.truth_records[0],
        truth.incident_plan,
    ):
        with pytest.raises(TruthLeakageError):
            boundary.admit(forbidden_obj)

    # Every observable event is strictly free of TRUTH_ONLY_FIELDS and passes FeatureConsumerBoundary
    admitted = boundary.filter_visible(obs.events, strict_temporal=True)
    assert len(admitted) == len(obs.events)
    for ev in obs.events:
        dumped = ev.model_dump(mode="json")
        assert TRUTH_ONLY_FIELDS.isdisjoint(dumped.keys())
        if isinstance(ev, ObservationRecord) and ev.event_type == "network.endpoint":
            assert ev.physical_position_established is False

    # ADR-13 integration with Phase 05 GeographyService:
    # A repeat VPN user with network.endpoint-only observations NEVER establishes physical travel
    repeat_vpn_prof = next(p for p in truth.profiles if p.is_repeat_vpn_user)
    vpn_net_only = [
        ev
        for ev in obs.events
        if isinstance(ev, ObservationRecord)
        and ev.subject_ref == repeat_vpn_prof.subject_ref
        and ev.event_type == "network.endpoint"
    ]
    assert len(vpn_net_only) >= 2
    vpn_assessment = geo_service.assess_observations_context(
        vpn_net_only,
        scope=GeographicAssessmentScope(
            tenant_id=obs.tenant_id,
            scope_mode="subject_multi_session",
            subject_ref=repeat_vpn_prof.subject_ref,
        ),
        as_of=obs.window_end_utc + timedelta(minutes=5),
        allow_retrospective_reference=True,
    )
    assert vpn_assessment.physical_travel_status == "unestablished"
    assert vpn_assessment.physical_location_status == "unknown"
    for sep in vpn_assessment.network_endpoint_separations:
        assert sep.establishes_physical_travel is False

    # Commuter/traveler with >=2 physical.estimate observations shows physically plausible speed
    phys_by_subj: dict[str, list[ObservationRecord]] = defaultdict(list)
    for ev in obs.events:
        if isinstance(ev, ObservationRecord) and ev.event_type == "physical.estimate":
            phys_by_subj[ev.subject_ref].append(ev)
    checked_phys_subjects = 0
    for subj, recs in sorted(phys_by_subj.items()):
        if len(recs) < 2:
            continue
        assess = geo_service.assess_observations_context(
            recs,
            scope=GeographicAssessmentScope(
                tenant_id=obs.tenant_id,
                scope_mode="subject_multi_session",
                subject_ref=subj,
            ),
            as_of=obs.window_end_utc + timedelta(minutes=5),
            allow_retrospective_reference=True,
        )
        for pair in assess.physical_travel_assessments:
            if pair.physical_travel_status == "observed_physical":
                assert pair.implied_minimum_speed_mps is not None
                # Must stay strictly below plausible commercial aircraft cruise (~260 m/s)
                assert pair.implied_minimum_speed_mps < 260.0
        checked_phys_subjects += 1
        if checked_phys_subjects >= 15:
            break
    assert checked_phys_subjects >= 5

    # Static AST guard: online/observable packages MUST NEVER import geofintrust.simulation.truth
    protected_packages = ("contracts", "cases", "policies", "integrations", "operator_cli", "geography")
    for pkg in protected_packages:
        pkg_dir = ROOT / "src" / "geofintrust" / pkg
        for py_file in sorted(pkg_dir.rglob("*.py")):
            tree = ast.parse(py_file.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        assert "simulation.truth" not in alias.name
                elif isinstance(node, ast.ImportFrom):
                    mod = node.module or ""
                    assert "simulation.truth" not in mod


# ---------------------------------------------------------------------------
# 6. Bounded limits, scheduler guarantees & short-hop / broken-route safety
# ---------------------------------------------------------------------------

def test_phase06_bounded_limits_scheduler_and_route_safety(
    geo_service: GeographyService,
) -> None:
    # Config budget enforcement
    with pytest.raises(ValidationError, match="exceeds max_customers"):
        SimulationConfig(num_customers=50, limits=SimulationLimits(max_customers=20))
    with pytest.raises(ValidationError, match="exceeds max_days"):
        SimulationConfig(num_days=14, limits=SimulationLimits(max_days=7))
    with pytest.raises(ValidationError, match="ensure_required_cohorts"):
        SimulationConfig(num_customers=2, ensure_required_cohorts=True)

    # Runtime event budget enforcement
    with pytest.raises(SimulationBudgetExceededError):
        SimulationEngine(
            geo_service,
            SimulationConfig(
                num_customers=20,
                num_days=7,
                limits=SimulationLimits(max_events=100),
            ),
        ).run_observable()

    # DiscreteEventScheduler invariants: strict UTC, no past scheduling, priority & sequence order
    t0 = datetime(2026, 11, 2, 8, 0, 0, tzinfo=UTC)
    sched = DiscreteEventScheduler(start_utc=t0, max_tasks=5)
    order: list[str] = []
    sched.schedule(at_utc=t0 + timedelta(seconds=10), process_name="p2", priority=20, callback=lambda _s, _t: order.append("p2"))
    sched.schedule(at_utc=t0 + timedelta(seconds=10), process_name="p1", priority=10, callback=lambda _s, _t: order.append("p1"))
    sched.schedule(at_utc=t0 + timedelta(seconds=10), process_name="p3", priority=20, callback=lambda _s, _t: order.append("p3"))
    with pytest.raises(ValueError, match="timezone-aware UTC"):
        sched.schedule(at_utc=datetime(2026, 11, 2, 9, 0, 0), process_name="naive", callback=lambda _s, _t: None)
    with pytest.raises(ValueError, match="in the past"):
        sched.schedule(at_utc=t0 - timedelta(seconds=1), process_name="past", callback=lambda _s, _t: None)
    assert sched.run() == 3
    assert order == ["p1", "p2", "p3"]

    # Explicit same_snapped_node -> local_urban_access & unreachable -> None (no straight-line road fabrication)
    mini_bbox = BoundingBox(min_longitude=7.4, min_latitude=51.4, max_longitude=7.8, max_latitude=52.1)
    n1 = RoadNodeRecord(node_id="N-1", source_node_id="1", coordinate=Wgs84Coordinate(latitude=51.9600, longitude=7.6200))
    n2 = RoadNodeRecord(node_id="N-2", source_node_id="2", coordinate=Wgs84Coordinate(latitude=51.9700, longitude=7.6300))
    # One-way edge N-1 -> N-2 only (so N-2 -> N-1 is unreachable)
    e1 = RoadEdgeRecord(
        edge_id="E-1",
        source_way_ids=("W-1",),
        from_node_id="N-1",
        to_node_id="N-2",
        road_class="primary",
        is_oneway=True,
        maxspeed_kph=50.0,
        length_meters=1300.0,
        estimated_duration_seconds=95.0,
        geometry_lon_lat=((7.6200, 51.9600), (7.6300, 51.9700)),
    )
    mini_graph = RoadGraph(dataset_version_id="MINI@1", coverage_bbox=mini_bbox, nodes=(n1, n2), edges=(e1,))

    class _MiniCatalog:
        road_graph = mini_graph

    cache = _BoundedRouteCache(_MiniCatalog(), max_entries=16)  # type: ignore[arg-type]
    z_a = RegionalZone(
        zone_id="Z-A", label="Zone A", municipality_code="05515000", municipality_name="Münster",
        region_role="core_city", zone_kind="mixed_district",
        center=Wgs84Coordinate(latitude=51.9601, longitude=7.6201), zone_radius_meters=600.0,
        snapped_road_node_id="N-1", snap_distance_meters=15.0, population_weight=1.0, employment_weight=1.0,
    )
    z_a_near = RegionalZone(
        zone_id="Z-A2", label="Zone A2", municipality_code="05515000", municipality_name="Münster",
        region_role="core_city", zone_kind="mixed_district",
        center=Wgs84Coordinate(latitude=51.9605, longitude=7.6205), zone_radius_meters=600.0,
        snapped_road_node_id="N-1", snap_distance_meters=60.0, population_weight=1.0, employment_weight=1.0,
    )
    z_b = RegionalZone(
        zone_id="Z-B", label="Zone B", municipality_code="05515000", municipality_name="Münster",
        region_role="core_city", zone_kind="mixed_district",
        center=Wgs84Coordinate(latitude=51.9700, longitude=7.6300), zone_radius_meters=600.0,
        snapped_road_node_id="N-2", snap_distance_meters=0.0, population_weight=1.0, employment_weight=1.0,
    )
    berlin = ZoneInfo("Europe/Berlin")
    local_leg = SimulationEngine._build_regional_leg(
        journey_id="JRN-LOCAL-1", subject_ref="SUBJ-0001", rng=random.Random(1),
        route_cache=cache, tz=berlin, window_end_utc=t0 + timedelta(hours=6),
        cust_busy_until=t0, day_idx=0, is_weekend=False, is_exception=False,
        purpose="local_errand", orig_zone=z_a, dest_zone=z_a_near,
        dep_utc=t0 + timedelta(minutes=10), dst_adj=False, peak_hour=False,
    )
    assert local_leg is not None
    assert local_leg.travel_mode == "local_urban_access"
    assert local_leg.route_status == "same_snapped_node"
    assert local_leg.road_distance_meters is None
    assert local_leg.duration_seconds >= 240

    broken_leg = SimulationEngine._build_regional_leg(
        journey_id="JRN-BROKEN-1", subject_ref="SUBJ-0001", rng=random.Random(1),
        route_cache=cache, tz=berlin, window_end_utc=t0 + timedelta(hours=6),
        cust_busy_until=t0, day_idx=0, is_weekend=False, is_exception=False,
        purpose="commute_home", orig_zone=z_b, dest_zone=z_a,
        dep_utc=t0 + timedelta(minutes=10), dst_adj=False, peak_hour=False,
    )
    assert broken_leg is None


# ---------------------------------------------------------------------------
# 7. Live PostgreSQL/PostGIS end-to-end integration
# ---------------------------------------------------------------------------

def test_phase06_live_postgis_geography_ingestion_replay_and_truth_isolation(
    pg_sim_cluster: dict,
    verified_bundle,
    geo_service: GeographyService,
) -> None:
    admin_engine: Engine = pg_sim_cluster["admin_engine"]
    role_engines: dict[str, Engine] = pg_sim_cluster["role_engines"]

    clock = _ManualClock(datetime(2026, 12, 30, 10, 0, 0, tzinfo=UTC))
    geo_admin = GeographyAdminRepository(admin_engine, clock=clock)
    import_outcome = geo_admin.import_bundle(verified_bundle, activate=True)
    assert import_outcome.dataset_version_id == verified_bundle.manifest.dataset_version_id

    # Run SimulationEngine against live PostGIS GeographyReadRepository (gft_reader_role)
    db_geo_service = GeographyService.from_repository(
        GeographyReadRepository(role_engines["gft_reader_role"])
    )
    cfg = SimulationConfig(
        config_id="PHASE06-LIVE-PG-12C-4D",
        tenant_id="SIM-PG-01",
        num_customers=12,
        num_days=4,
        seeds=SimulationSeeds(
            population_seed=5001,
            mobility_seed=5002,
            network_noise_seed=5003,
            incident_selection_seed=5004,
        ),
    )
    obs_bundle, truth_bundle = SimulationEngine(geo_service, cfg).run_with_truth()
    obs_postgis, truth_postgis = SimulationEngine(db_geo_service, cfg).run_with_truth()

    # Offline bundle geography and live PostGIS geography MUST reproduce bit-for-bit fingerprints
    assert obs_postgis.ordered_events_sha256 == obs_bundle.ordered_events_sha256
    assert truth_postgis.private_manifest.population_sha256 == truth_bundle.private_manifest.population_sha256
    assert (
        truth_postgis.private_manifest.truth_trajectories_sha256
        == truth_bundle.private_manifest.truth_trajectories_sha256
    )

    # Ingest a representative batch of observable events via StorageRepository (gft_ingest_role)
    authority = TenantContextAuthority(clock=clock)
    ingest_ctx = authority.issue(
        tenant_id=cfg.tenant_id,
        principal_id="SVC-PHASE06-SIM",
        role_scope="ingest",
        purpose="phase06-sim-ingest-test",
    )
    reader_ctx = authority.issue(
        tenant_id=cfg.tenant_id,
        principal_id="SVC-PHASE06-READ",
        role_scope="reader",
        purpose="phase06-sim-read-test",
    )
    eval_ctx = authority.issue(
        tenant_id=cfg.tenant_id,
        principal_id="SVC-PHASE06-EVAL",
        role_scope="eval",
        purpose="phase06-sim-eval-test",
    )

    storage_repo = StorageRepository(role_engines["gft_ingest_role"], authority)
    # A second mobility scenario uses the same tenant, config label and sources.
    alternate = cfg.model_copy(update={"seeds": cfg.seeds.model_copy(update={"mobility_seed": 5005})})
    obs_alt, truth_alt = SimulationEngine(db_geo_service, alternate).run_with_truth()
    sample_events = obs_postgis.events[:30] + obs_alt.events[:30]
    assert len(obs_postgis.events[:30]) >= 20 and len(obs_alt.events[:30]) >= 20

    for ev in sample_events:
        replay_ctx = HistoricalReplayContext(
            tenant_id=cfg.tenant_id,
            authenticated_source=ev.source,
            replay_authority="SIM-PHASE06-HARNESS",
            replay_run_id="RUN-PHASE06-001",
            replayed_at=clock.current,
        )
        first = storage_repo.replay_and_store(ev.model_dump(mode="json"), replay_ctx, ingest_ctx)
        assert first.status == "accepted"
        second = storage_repo.replay_and_store(ev.model_dump(mode="json"), replay_ctx, ingest_ctx)
        assert second.status == "duplicate"

    reader_repo = ReaderRepository(role_engines["gft_reader_role"], authority)
    stored_events = reader_repo.list_events(
        reader_ctx,
        cutoff_at=obs_postgis.window_end_utc + timedelta(minutes=5),
    )
    assert len(stored_events) == len(sample_events)

    # Persist evaluation-only SimulationTruthRecord entries via gft_eval_role
    eval_repo = EvaluationTruthRepository(role_engines["gft_eval_role"], authority)
    sample_truth = truth_postgis.truth_records[:20] + truth_alt.truth_records[:20]
    assert len(sample_truth) == 40
    for tr in sample_truth:
        eval_repo.insert_simulation_truth(tr, eval_ctx)

    loaded_truth = eval_repo.list_simulation_truth(eval_ctx)
    assert len(loaded_truth) == len(sample_truth)
    assert all(row["is_fraud_truth"] is False and row["is_compromised_truth"] is False for row in loaded_truth)

    # Confirm gft_reader_role is strictly denied access to simulation_truth at PostgreSQL role level
    with pytest.raises(ProgrammingError), role_engines["gft_reader_role"].connect() as conn:
        conn.execute(text("SELECT count(*) FROM simulation_truth"))


def test_phase06a_stationary_truth_and_slot_continuity(default_run) -> None:
    _, (_, truth) = default_run
    arrivals = defaultdict(list)
    for journey in truth.journeys:
        arrivals[journey.subject_ref].append(journey.arrived_at_utc)

    stays = {}
    instants = set()
    simultaneous = 0
    slots = {slot.session_ref: slot for slot in truth.activity_slots}
    assert len(slots) == len(truth.sessions)
    for session in truth.sessions:
        subject, when = session.subject_ref, session.occurred_at_utc
        stay = subject, sum(arrival <= when for arrival in arrivals[subject])
        position = session.true_zone_id, session.true_coord
        assert stays.setdefault(stay, position) == position
        if (subject, when) in instants:
            simultaneous += 1
        instants.add((subject, when))
        slot = slots[session.session_ref]
        assert (slot.subject_ref, slot.occurred_at_utc, slot.trace_id) == (subject, when, session.trace_id)
    assert simultaneous > 0  # Exercise a pair shifted to the same instant.


def test_phase06a_run_keys_and_replay(geo_service: GeographyService) -> None:
    cfg = SimulationConfig(num_customers=8, num_days=4)

    def keys(config: SimulationConfig) -> tuple[set[str], ...]:
        obs, truth = SimulationEngine(geo_service, config).run_with_truth()
        groups = (
            [e.event_id for e in obs.events],
            [s.session_ref for s in truth.sessions],
            [s.trace_id for s in truth.sessions],
            [s.slot_id for s in truth.activity_slots],
            [r.truth_id for r in truth.truth_records],
        )
        for group in groups:
            assert group and len(group) == len(set(group))
        return tuple(set(group) for group in groups)

    baseline = keys(cfg)
    assert baseline == keys(cfg)
    assert baseline == keys(cfg.model_copy(update={"limits": SimulationLimits(max_events=1000)}))
    for change in (
        {"config_id": "PHASE06A-SECOND"},
        {"seeds": cfg.seeds.model_copy(update={"population_seed": 64})},
        {"start_local_date": cfg.start_local_date + timedelta(days=7)},
        {"seeds": cfg.seeds.model_copy(update={"mobility_seed": 24})},
        {"seeds": cfg.seeds.model_copy(update={"network_noise_seed": 73})},
    ):
        other = keys(cfg.model_copy(update=change))
        assert all(left.isdisjoint(right) for left, right in zip(baseline, other, strict=True))
    incident = keys(cfg.model_copy(update={"seeds": cfg.seeds.model_copy(update={"incident_selection_seed": 17})}))
    assert incident[:-1] == baseline[:-1]
    assert incident[-1].isdisjoint(baseline[-1])


def test_phase06a_vpn_requires_installed_device(default_run) -> None:
    engine, (_, truth) = default_run
    installed = {d.device_ref for p in truth.profiles for d in p.enrolled_devices if d.vpn_installed}
    for session in truth.sessions:
        assert session.true_vpn_active == (session.true_vpn_endpoint_id is not None)
        if session.true_vpn_active:
            assert session.device_ref in installed

    # Force certain usage on a single device to exercise both capability states.
    session = truth.sessions[0]
    profile = next(p for p in truth.profiles if p.subject_ref == session.subject_ref)
    device = next(d for d in profile.enrolled_devices if d.device_ref == session.device_ref)
    for capable in (False, True):
        forced = profile.model_copy(update={
            "enrolled_devices": (device.model_copy(update={"vpn_installed": capable}),),
            "vpn_usage_probability": 1.0,
            "routine_changes": (),
        })
        sessions, _, _, _, _ = engine._emit_observable_events(profiles=(forced,), physical_sessions=(session,))
        assert sessions[0].true_vpn_active is capable
        assert (sessions[0].true_vpn_endpoint_id is not None) is capable


def test_phase06a_event_budget_before_construction(geo_service, monkeypatch) -> None:
    from geofintrust.simulation import engine as module

    cfg = SimulationConfig(num_customers=20, num_days=7)
    baseline = SimulationEngine(geo_service, cfg).run_observable()
    total = len(baseline.events)
    assert total > 103
    constructed = 0

    def counted(initializer):
        def construct(instance, **fields):
            nonlocal constructed
            constructed += 1
            initializer(instance, **fields)

        return construct

    for model in (module.AuthenticationEvent, module.ObservationRecord):
        monkeypatch.setattr(model, "__init__", counted(model.__init__))

    # A mandatory minimum above the cap aborts scheduling before any event.
    # Near the limit, exercise the optional events as well as mandatory ones.
    for limit in (100, total - 3, total - 2, total - 1, total):
        bounded = SimulationEngine(geo_service, cfg.model_copy(update={"limits": SimulationLimits(max_events=limit)}))
        constructed = 0
        if limit == total:
            assert bounded.run_observable().ordered_events_sha256 == baseline.ordered_events_sha256
        else:
            with pytest.raises(SimulationBudgetExceededError, match="max_events"):
                bounded.run_observable()
        assert constructed == (0 if limit == 100 else limit)


def test_phase07_live_transfer_event_replay(pg_sim_cluster: dict, geo_service: GeographyService) -> None:
    """Exercise v1 ledger projection in the existing isolated PostGIS harness."""
    from geofintrust.simulation.banking import simulate_banking

    roles = pg_sim_cluster["role_engines"]
    cfg = SimulationConfig(tenant_id="SIM-PG-07", num_customers=12, num_days=4)
    obs, truth = SimulationEngine(geo_service, cfg).run_with_truth()
    book = simulate_banking(obs, truth)
    clock = _ManualClock(obs.window_end_utc + timedelta(minutes=10))
    authority = TenantContextAuthority(clock=clock)
    ingest = authority.issue(
        tenant_id=cfg.tenant_id, principal_id="SVC-LEDGER-INGEST",
        role_scope="ingest", purpose="synthetic-ledger-replay",
    )
    reader = authority.issue(
        tenant_id=cfg.tenant_id, principal_id="SVC-LEDGER-READ",
        role_scope="reader", purpose="synthetic-ledger-read",
    )
    writer = StorageRepository(roles["gft_ingest_role"], authority)
    reader_repo = ReaderRepository(roles["gft_reader_role"], authority)
    assert book.transfer_events
    for event in book.transfer_events:
        context = HistoricalReplayContext(
            tenant_id=cfg.tenant_id, authenticated_source=event.source,
            replay_authority="SIM-PHASE07-HARNESS", replay_run_id="RUN-PHASE07-001",
            replayed_at=clock.current,
        )
        payload = event.model_dump(mode="json")
        assert writer.replay_and_store(payload, context, ingest).status == "accepted"
        assert writer.replay_and_store(payload, context, ingest).status == "duplicate"
    stored = reader_repo.list_events(reader, cutoff_at=clock.current)
    assert {e["event_id"] for e in stored} == {e.event_id for e in book.transfer_events}
    first = book.transfer_events[0]
    early = reader_repo.list_events(reader, cutoff_at=first.available_at)
    assert {e["event_id"] for e in early} == {
        e.event_id for e in book.transfer_events if e.available_at <= first.available_at
    }
