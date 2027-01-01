"""Phase 09 permanent automated tests — Controlled incidents and realistic counterexamples.

Covers:
1. All six required incident families (identity_compromise, suspicious_session,
   new_beneficiary_fraud, inconsistent_device_observations, unusual_transfer_activity,
   coordinated_accounts) paired 1-to-1 with plausible benign lookalikes.
2. Special research requirements: low-value suspicious transfers, valid high-value
   purchases, familiar device in an anomalous session, travel without fraud (verified
   feasible vs impossible via Phase 05 GeographyService), concurrent threat labels,
   varied severities and event orderings, and unseen_holdout configuration splitting.
3. Time bounds and provenance on every event label, incident label, SimulationTruthRecord,
   and retrospective LaterOutcomeRecord.
4. Replayable incident catalogue (per-entry, per-pair, subset, replicate sensitivity),
   seed isolation, budget neutrality, and cross-process PYTHONHASHSEED determinism.
5. Strict truth/feature isolation: FeatureConsumerBoundary admission & rejection,
   zero leakage substrings or truth keys in observable payloads, mixed-handoff rejection,
   and static AST import guards.
6. Mandatory live PostgreSQL/PostGIS integration: StorageRepository deduplication
   (payment retry vs distinct structuring burst), Phase 04 CaseReadService evaluation
   (VPN non-fabrication & feasible vs impossible physical travel), and gft_eval_role-only
   persistence of SimulationTruthRecord and LaterOutcomeRecord with gft_reader_role denial.
"""

from __future__ import annotations

import ast
import json
import os
import secrets
import shutil
import socket
import subprocess
import sys
import time
from collections.abc import Iterator
from datetime import UTC, datetime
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
    ObservationRecord,
    TemporalLeakageError,
    TransferIntentEvent,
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
from geofintrust.simulation.incidents import (
    ALL_PAIR_IDS,
    IncidentConfig,
    export_observable_fixture_json,
    replay_catalogue_entry,
    replay_catalogue_pair,
    simulate_incidents,
)
from geofintrust.simulation.observations import ObservationConfig, simulate_observations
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

# Strings that must NEVER leak into observable event IDs, traces, payees, devices, or payloads
FORBIDDEN_LEAKAGE_SUBSTRINGS: tuple[str, ...] = (
    "fraud",
    "compromise",
    "mule",
    "attacker",
    "benign",
    "lookalike",
    "incident",
    "scenario",
    "seed",
    "holdout",
    "counterexample",
    "truth",
    "suspicious",
    "malicious",
    "unseen",
    "probe",
    "structuring",
    "coordinated",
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
def phase09_world(geo_service: GeographyService):
    engine = SimulationEngine(geo_service, SimulationConfig())
    obs06, truth06 = engine.run_with_truth()
    banking = simulate_banking(obs06, truth06, BankingConfig())
    obs_run = simulate_observations(geo_service, obs06, truth06, banking, ObservationConfig())
    inc_run = simulate_incidents(
        geo_service, obs06, truth06, banking, obs_run, IncidentConfig()
    )
    return obs06, truth06, banking, obs_run, inc_run


@pytest.fixture(scope="module")
def pg_inc_cluster() -> Iterator[dict]:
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
    db_name = "gft_phase09_inc"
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

        yield {"admin_engine": admin_engine, "role_engines": role_engines}
    finally:
        for eng in role_engines.values():
            eng.dispose()
        if admin_engine is not None:
            admin_engine.dispose()
        subprocess.run(["docker", "rm", "-f", cid], capture_output=True, check=False, timeout=30)


# ---------------------------------------------------------------------------
# 1. All six incident families, paired benign lookalikes & special edge cases
# ---------------------------------------------------------------------------

def test_phase09_all_six_families_paired_lookalikes_and_special_cases(phase09_world) -> None:
    _obs06, truth06, _banking, _obs_run, inc_run = phase09_world
    manifest = inc_run.truth_manifest
    catalogue = inc_run.catalogue

    assert manifest.pair_count == len(ALL_PAIR_IDS) == 8
    assert manifest.incident_episode_count == 8
    assert manifest.benign_lookalike_episode_count == 8
    assert len(catalogue.incidents) == 16

    required_families = {
        "identity_compromise",
        "suspicious_session",
        "new_beneficiary_fraud",
        "inconsistent_device_observations",
        "unusual_transfer_activity",
        "coordinated_accounts",
    }
    assert required_families.issubset(set(manifest.family_counts))
    assert manifest.family_counts["benign_lookalike"] == 8
    assert set(manifest.threat_label_counts) == required_families

    # Special Phase 09 requirements
    assert manifest.concurrent_threat_episode_count >= 4
    assert manifest.familiar_device_anomalous_session_count >= 2
    assert manifest.low_value_suspicious_transfer_count >= 2
    assert manifest.valid_high_value_purchase_count >= 1
    assert manifest.travel_without_fraud_count >= 1
    assert manifest.coordinated_accounts_episode_count >= 1

    # Varied severities and event orderings across the catalogue
    assert set(manifest.severity_counts) == {"low", "medium", "high", "critical"}
    assert len(manifest.event_order_variant_counts) >= 8
    assert set(manifest.evaluation_split_counts) == {"development", "validation", "unseen_holdout"}

    # Verify familiar device in anomalous session genuinely uses an enrolled Phase 06A device
    enrolled_by_subj = {
        p.subject_ref: {d.device_ref for d in p.enrolled_devices}
        for p in truth06.profiles
    }
    fam_inc = next(
        i for i in catalogue.incidents
        if i.primary_family == "suspicious_session" and i.uses_familiar_device
    )
    fam_events = replay_catalogue_entry(inc_run, fam_inc.catalogue_entry_id)
    assert any(
        ev.observed_device_ref in enrolled_by_subj[ev.subject_ref]
        for ev in fam_events
        if getattr(ev, "observed_device_ref", None) is not None
    )

    # Verify low-value suspicious transfer (<= EUR 25.00) and valid high-value purchase (>= EUR 2,000.00)
    low_inc_events, high_ben_events = replay_catalogue_pair(inc_run, "PAIR-05")
    low_xfers = [ev for ev in low_inc_events if isinstance(ev, TransferIntentEvent)]
    high_xfers = [ev for ev in high_ben_events if isinstance(ev, TransferIntentEvent)]
    assert low_xfers and all(ev.amount_minor <= 2_500 and ev.new_beneficiary for ev in low_xfers)
    assert high_xfers and all(ev.amount_minor >= 200_000 for ev in high_xfers)
    assert any(isinstance(ev, ObservationRecord) and ev.event_type == "merchant.pos" for ev in high_ben_events)

    # Verify PAIR-04 amount matching between new-beneficiary fraud and scheduled large expense
    p4_inc, p4_ben = replay_catalogue_pair(inc_run, "PAIR-04")
    p4_inc_amt = next(ev.amount_minor for ev in p4_inc if isinstance(ev, TransferIntentEvent))
    p4_ben_amt = next(ev.amount_minor for ev in p4_ben if isinstance(ev, TransferIntentEvent))
    assert p4_inc_amt == p4_ben_amt >= 200_000

    # Verify PAIR-08 coordinated accounts involves >= 3 distinct subjects
    coord_inc = next(i for i in catalogue.incidents if i.primary_family == "coordinated_accounts")
    assert len(coord_inc.subject_refs) == 3
    assert coord_inc.has_concurrent_threat_labels is True
    assert coord_inc.provenance.evaluation_split == "unseen_holdout"


# ---------------------------------------------------------------------------
# 2. Geography verification: PAIR-06 impossible vs feasible travel & PAIR-01 VPN
# ---------------------------------------------------------------------------

def test_phase09_geography_feasible_travel_vs_incompatible_observations_and_vpn_pair(
    geo_service: GeographyService,
    phase09_world,
) -> None:
    obs06, _truth06, _banking, _obs_run, inc_run = phase09_world

    # PAIR-06: incompatible high-confidence physical observations (~50 km in 180s) vs feasible travel (75 min)
    p6_inc, p6_ben = replay_catalogue_pair(inc_run, "PAIR-06")
    inc_obs = [ev for ev in p6_inc if isinstance(ev, ObservationRecord)]
    ben_obs = [ev for ev in p6_ben if isinstance(ev, ObservationRecord)]

    inc_assess = geo_service.assess_observations_context(
        inc_obs,
        scope=GeographicAssessmentScope(
            tenant_id=obs06.tenant_id,
            scope_mode="case_trace",
            trace_id=inc_obs[0].trace_id,
            subject_ref=inc_obs[0].subject_ref,
        ),
        as_of=max(o.available_at for o in inc_obs),
        allow_retrospective_reference=True,
    )
    assert inc_assess.physical_travel_status == "observed_physical"
    assert len(inc_assess.physical_travel_assessments) == 1
    inc_pair = inc_assess.physical_travel_assessments[0]
    assert inc_pair.implied_minimum_speed_mps is not None
    assert inc_pair.implied_minimum_speed_mps > 200.0  # Physically impossible ground travel (>720 km/h)

    ben_assess = geo_service.assess_observations_context(
        ben_obs,
        scope=GeographicAssessmentScope(
            tenant_id=obs06.tenant_id,
            scope_mode="case_trace",
            trace_id=ben_obs[0].trace_id,
            subject_ref=ben_obs[0].subject_ref,
        ),
        as_of=max(o.available_at for o in ben_obs),
        allow_retrospective_reference=True,
    )
    assert ben_assess.physical_travel_status == "observed_physical"
    observed_ben_pairs = [
        p for p in ben_assess.physical_travel_assessments
        if p.physical_travel_status == "observed_physical"
    ]
    unestablished_ben_pairs = [
        p for p in ben_assess.physical_travel_assessments
        if p.physical_travel_status != "observed_physical"
    ]
    assert len(observed_ben_pairs) == 1
    assert all(p.implied_minimum_speed_mps is None for p in unestablished_ben_pairs)
    ben_pair = observed_ben_pairs[0]
    assert ben_pair.implied_minimum_speed_mps is not None
    assert 5.0 <= ben_pair.implied_minimum_speed_mps <= 25.0  # Realistic ~40 km/h regional trip

    # PAIR-01: Neither VPN compromise nor benign VPN lookalike fabricates physical travel
    p1_inc, p1_ben = replay_catalogue_pair(inc_run, "PAIR-01")
    for side in (p1_inc, p1_ben):
        side_obs = [ev for ev in side if isinstance(ev, ObservationRecord)]
        assess = geo_service.assess_observations_context(
            side_obs,
            scope=GeographicAssessmentScope(
                tenant_id=obs06.tenant_id,
                scope_mode="case_trace",
                trace_id=side_obs[0].trace_id,
                subject_ref=side_obs[0].subject_ref,
            ),
            as_of=max(o.available_at for o in side_obs),
            allow_retrospective_reference=True,
        )
        assert assess.physical_location_status == "unknown"
        assert assess.physical_travel_status == "unestablished"


# ---------------------------------------------------------------------------
# 3. Time bounds, provenance, and retrospective outcomes
# ---------------------------------------------------------------------------

def test_phase09_event_and_incident_labels_have_time_bounds_and_provenance(phase09_world) -> None:
    obs06, _truth06, _banking, _obs_run, inc_run = phase09_world
    catalogue = inc_run.catalogue

    events_by_key = {(ev.source, ev.event_id): ev for ev in inc_run.observable.events}
    assert len(events_by_key) == len(catalogue.event_labels)

    for lbl in catalogue.event_labels:
        ev = events_by_key[(lbl.source, lbl.event_id)]
        assert lbl.label_window_start <= ev.occurred_at <= lbl.label_window_end
        assert lbl.effective_at == ev.occurred_at
        assert lbl.label_available_at > ev.available_at
        assert lbl.provenance.generator_module == "geofintrust.simulation.incidents"
        assert lbl.provenance.generator_version == "inc-1.0"
        assert lbl.provenance.generator_revision == "09"
        assert lbl.provenance.derived_from_phase06_config_id == obs06.config_id
        assert lbl.provenance.derived_from_dataset_version_id == obs06.dataset_version_id

    for inc in catalogue.incidents:
        assert inc.window_start <= inc.window_end < inc.adjudicated_at
        entry_events = replay_catalogue_entry(inc_run, inc.catalogue_entry_id)
        assert len(entry_events) == len(inc.event_ids)
        assert min(e.occurred_at for e in entry_events) == inc.window_start
        assert max(e.occurred_at for e in entry_events) == inc.window_end
        assert max(e.available_at for e in entry_events) < inc.adjudicated_at

    # Later outcomes strictly postdate event availability
    intent_max_avail: dict[str, datetime] = {}
    for ev in inc_run.observable.events:
        if isinstance(ev, TransferIntentEvent):
            prev = intent_max_avail.get(ev.intent_ref)
            if prev is None or ev.available_at > prev:
                intent_max_avail[ev.intent_ref] = ev.available_at
    assert len(catalogue.later_outcomes) == len(intent_max_avail)
    for outcome in catalogue.later_outcomes:
        assert outcome.observed_at > intent_max_avail[outcome.intent_ref]
        assert outcome.observed_at > outcome.effective_at
        assert outcome.dispute_window_days >= 30


# ---------------------------------------------------------------------------
# 4. Replayable catalogue, unseen holdout split, seed isolation & determinism
# ---------------------------------------------------------------------------

def test_phase09_catalogue_replay_splits_seed_isolation_and_cross_process_determinism(
    geo_service: GeographyService,
    phase09_world,
) -> None:
    obs06, truth06, banking, obs_run, baseline = phase09_world

    # Exact replay determinism
    replay = simulate_incidents(geo_service, obs06, truth06, banking, obs_run, IncidentConfig())
    assert replay.observable.ordered_events_sha256 == baseline.observable.ordered_events_sha256
    assert replay.catalogue.catalogue_sha256 == baseline.catalogue.catalogue_sha256

    # Operational max_events ceiling is replay-neutral (preserves identical keys and payloads)
    budget_neutral = simulate_incidents(
        geo_service, obs06, truth06, banking, obs_run,
        IncidentConfig(max_events=len(baseline.observable.events)),
    )
    assert budget_neutral.observable == baseline.observable

    # Unseen holdout exclusion reserves PAIR-08 for evaluation
    dev_val_only = simulate_incidents(
        geo_service, obs06, truth06, banking, obs_run,
        IncidentConfig(include_unseen_holdout=False),
    )
    assert dev_val_only.truth_manifest.pair_count == 7
    assert "unseen_holdout" not in dev_val_only.truth_manifest.evaluation_split_counts
    assert "coordinated_accounts" not in dev_val_only.truth_manifest.family_counts

    # Prevalence sensitivity via replicates_per_pair and subset selection
    replicated = simulate_incidents(
        geo_service, obs06, truth06, banking, obs_run,
        IncidentConfig(enabled_pair_ids=("PAIR-01", "PAIR-05"), replicates_per_pair=2),
    )
    assert replicated.truth_manifest.pair_count == 4
    assert replicated.truth_manifest.incident_episode_count == 4
    assert replicated.truth_manifest.benign_lookalike_episode_count == 4

    # Changing incident_seed alters keys & digests cleanly without mutating Phase 06A-08
    alt_seed = simulate_incidents(
        geo_service, obs06, truth06, banking, obs_run,
        IncidentConfig(incident_seed=919_019),
    )
    assert alt_seed.observable.ordered_events_sha256 != baseline.observable.ordered_events_sha256
    base_keys = {(e.tenant_id, e.source, e.event_id) for e in baseline.observable.events}
    alt_keys = {(e.tenant_id, e.source, e.event_id) for e in alt_seed.observable.events}
    assert base_keys.isdisjoint(alt_keys)

    # Phase 09 event keys are strictly disjoint from Phase 06A, 07, and 08 streams
    upstream_keys = (
        {(e.tenant_id, e.source, e.event_id) for e in obs06.events}
        | {(e.tenant_id, e.source, e.event_id) for e in banking.transfer_events}
        | {(e.tenant_id, e.source, e.event_id) for e in obs_run.observable.observations}
    )
    assert base_keys.isdisjoint(upstream_keys)

    # Unknown replay lookup fails closed
    with pytest.raises(KeyError):
        replay_catalogue_entry(baseline, "CAT-UNKNOWN")
    with pytest.raises(KeyError):
        replay_catalogue_pair(baseline, "PAIR-99")

    # Cross-process determinism under distinct PYTHONHASHSEED values
    snippet = (
        "from pathlib import Path; "
        "from geofintrust.geography import GeographyService; "
        "from geofintrust.simulation import SimulationConfig, SimulationEngine; "
        "from geofintrust.simulation.incidents import IncidentConfig, run_phase09_simulation; "
        "geo = GeographyService.from_bundle_dir(Path('data/reference/phase05_muenster_dortmund')); "
        "cfg = SimulationConfig(config_id='PHASE09-XPROC', num_customers=8, num_days=3); "
        "run = run_phase09_simulation(SimulationEngine(geo, cfg), incident_config=IncidentConfig(incident_seed=909009)); "
        "print(run.observable.ordered_events_sha256, run.catalogue.catalogue_sha256)"
    )
    digests = []
    for hash_seed in ("19", "888888"):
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
    assert digests[0] == digests[1]
    assert len(digests[0].split()) == 2


# ---------------------------------------------------------------------------
# 5. Feature boundary isolation, non-leaking identifiers, mixed-run rejection & AST guard
# ---------------------------------------------------------------------------

def test_phase09_truth_isolation_non_leaking_payloads_handoff_and_ast_guard(
    geo_service: GeographyService,
    phase09_world,
) -> None:
    obs06, truth06, banking, obs_run, inc_run = phase09_world

    max_avail = max(ev.available_at for ev in inc_run.observable.events)
    boundary = FeatureConsumerBoundary(tenant_id=obs06.tenant_id, decision_at=max_avail)

    # Every observable event passes FeatureConsumerBoundary with zero truth fields or leakage words
    admitted = boundary.filter_visible(inc_run.observable.events, strict_temporal=True)
    assert len(admitted) == len(inc_run.observable.events)

    serialized_observable = export_observable_fixture_json(inc_run.observable)
    parsed_observable = json.loads(serialized_observable)
    lower_blob = serialized_observable.lower()
    for word in FORBIDDEN_LEAKAGE_SUBSTRINGS:
        assert word not in lower_blob, f"Forbidden leakage token {word!r} found in observable output"
    assert str(inc_run.catalogue.incident_seed) not in serialized_observable
    assert str(inc_run.catalogue.incident_selection_seed) not in serialized_observable
    assert set(parsed_observable.keys()).isdisjoint(TRUTH_ONLY_FIELDS)

    for ev in inc_run.observable.events:
        dumped = ev.model_dump(mode="json")
        assert TRUTH_ONLY_FIELDS.isdisjoint(dumped.keys())

    # Delayed receipt in PAIR-07 is hidden at earlier decision cutoffs
    _p7_inc, p7_ben = replay_catalogue_pair(inc_run, "PAIR-07")
    delayed_post = next(
        ev for ev in p7_ben
        if isinstance(ev, TransferIntentEvent) and ev.event_type == "transfer.posted"
    )
    early_boundary = FeatureConsumerBoundary(
        tenant_id=obs06.tenant_id,
        decision_at=delayed_post.occurred_at,
    )
    with pytest.raises(TemporalLeakageError):
        early_boundary.admit(delayed_post, strict_temporal=True)
    assert early_boundary.admit(delayed_post, strict_temporal=False) is None

    # Every evaluation-only Phase 09 model is unconditionally rejected by FeatureConsumerBoundary
    forbidden_items = (
        inc_run,
        inc_run.catalogue,
        inc_run.truth_manifest,
        inc_run.catalogue.pairs[0],
        inc_run.catalogue.incidents[0],
        inc_run.catalogue.event_labels[0],
        inc_run.catalogue.event_labels[0].provenance,
        inc_run.catalogue.simulation_truth_records[0],
        inc_run.catalogue.later_outcomes[0],
    )
    for item in forbidden_items:
        with pytest.raises(TruthLeakageError):
            boundary.admit(item)

    # Budget limit and mixed-run handoff validation fail closed
    with pytest.raises(SimulationBudgetExceededError):
        simulate_incidents(
            geo_service, obs06, truth06, banking, obs_run,
            IncidentConfig(max_events=10),
        )

    alt_obs06, alt_truth06 = SimulationEngine(
        geo_service, SimulationConfig(config_id="PHASE09-ALT-MIX", num_customers=6, num_days=3)
    ).run_with_truth()
    alt_bank = simulate_banking(alt_obs06, alt_truth06)
    alt_obs_run = simulate_observations(geo_service, alt_obs06, alt_truth06, alt_bank)
    with pytest.raises(ValueError):
        simulate_incidents(geo_service, obs06, truth06, banking, alt_obs_run)

    # Static AST guard: online/observable packages NEVER import simulation.incidents or truth
    for pkg in (
        "contracts",
        "cases",
        "policies",
        "integrations",
        "operator_cli",
        "geography",
        "ledger_demo",
        "storage",
    ):
        pkg_dir = ROOT / "src" / "geofintrust" / pkg
        for py_file in sorted(pkg_dir.rglob("*.py")):
            tree = ast.parse(py_file.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        assert "simulation.incidents" not in alias.name
                        assert "simulation.truth" not in alias.name
                elif isinstance(node, ast.ImportFrom):
                    mod = node.module or ""
                    assert "simulation.incidents" not in mod
                    assert "simulation.truth" not in mod

    sim_init = (ROOT / "src" / "geofintrust" / "simulation" / "__init__.py").read_text(encoding="utf-8")
    assert "incidents" not in sim_init


# ---------------------------------------------------------------------------
# 6. Live PostgreSQL/PostGIS: replay deduplication, CaseReadService & eval-only truth/outcomes
# ---------------------------------------------------------------------------

def test_phase09_live_postgis_replay_case_read_and_eval_only_truth_and_outcomes(
    pg_inc_cluster: dict,
    phase09_world,
) -> None:
    obs06, _truth06, _banking, _obs_run, inc_run = phase09_world

    role_engines: dict[str, Engine] = pg_inc_cluster["role_engines"]
    clock = _ManualClock(datetime(2026, 12, 30, 17, 30, 0, tzinfo=UTC))
    authority = TenantContextAuthority(clock=clock)
    ingest_ctx = authority.issue(
        tenant_id=obs06.tenant_id,
        principal_id="SVC-PHASE09-INGEST",
        role_scope="ingest",
        purpose="phase09-live-replay",
    )
    reader_ctx = authority.issue(
        tenant_id=obs06.tenant_id,
        principal_id="SVC-PHASE09-READ",
        role_scope="reader",
        purpose="phase09-live-read",
    )
    eval_ctx = authority.issue(
        tenant_id=obs06.tenant_id,
        principal_id="SVC-PHASE09-EVAL",
        role_scope="eval",
        purpose="phase09-eval-truth-and-outcomes",
    )

    storage_repo = StorageRepository(role_engines["gft_ingest_role"], authority)

    # Replay ALL observable Phase 09 catalogue events once, then verify exact retries deduplicate
    for ev in inc_run.observable.events:
        replay_ctx = HistoricalReplayContext(
            tenant_id=obs06.tenant_id,
            authenticated_source=ev.source,
            replay_authority="SIM-PHASE09-HARNESS",
            replay_run_id="RUN-PHASE09-LIVE-001",
            replayed_at=clock.current,
        )
        first = storage_repo.replay_and_store(ev.model_dump(mode="json"), replay_ctx, ingest_ctx)
        assert first.status == "accepted"
        retry = storage_repo.replay_and_store(ev.model_dump(mode="json"), replay_ctx, ingest_ctx)
        assert retry.status == "duplicate"

    # PAIR-07 deduplication test: 3 distinct intents in structuring burst vs 1 logical intent on retry
    p7_inc, p7_ben = replay_catalogue_pair(inc_run, "PAIR-07")
    p7_inc_trace = p7_inc[0].trace_id
    p7_ben_trace = p7_ben[0].trace_id

    # PAIR-01 VPN compromise & benign VPN lookalike + PAIR-06 impossible vs feasible travel
    p1_inc, p1_ben = replay_catalogue_pair(inc_run, "PAIR-01")
    p6_inc, p6_ben = replay_catalogue_pair(inc_run, "PAIR-06")

    reader_repo = ReaderRepository(role_engines["gft_reader_role"], authority)
    registry = CaseTraceRegistry(
        (
            CaseTraceBinding(tenant_id=obs06.tenant_id, case_id="CASE-P09-P1-INC", trace_id=p1_inc[0].trace_id),
            CaseTraceBinding(tenant_id=obs06.tenant_id, case_id="CASE-P09-P1-BEN", trace_id=p1_ben[0].trace_id),
            CaseTraceBinding(tenant_id=obs06.tenant_id, case_id="CASE-P09-P6-INC", trace_id=p6_inc[0].trace_id),
            CaseTraceBinding(tenant_id=obs06.tenant_id, case_id="CASE-P09-P6-BEN", trace_id=p6_ben[0].trace_id),
            CaseTraceBinding(tenant_id=obs06.tenant_id, case_id="CASE-P09-P7-INC", trace_id=p7_inc_trace),
            CaseTraceBinding(tenant_id=obs06.tenant_id, case_id="CASE-P09-P7-BEN", trace_id=p7_ben_trace),
        )
    )
    case_svc = CaseReadService(reader_repo, authority, case_trace_registry=registry)

    # PAIR-01: Neither VPN compromise nor benign VPN fabricates physical travel in CaseReadService
    for cid, events in (("CASE-P09-P1-INC", p1_inc), ("CASE-P09-P1-BEN", p1_ben)):
        resp = case_svc.get_case(reader_ctx, case_id=cid, as_of=max(e.available_at for e in events))
        assert resp.observations_summary.physical_location_status == "unknown"
        assert resp.physical_travel_status == "unestablished"
        assert resp.action_status == "none"

    # PAIR-06: Both impossible conflict & feasible trip establish observed physical separation
    for cid, events in (("CASE-P09-P6-INC", p6_inc), ("CASE-P09-P6-BEN", p6_ben)):
        resp = case_svc.get_case(reader_ctx, case_id=cid, as_of=max(e.available_at for e in events))
        assert resp.physical_travel_status == "observed_physical"

    # PAIR-07 benign delayed receipt: before receipt availability transfer is requested-only; after, posted
    p7_ben_req = next(
        e for e in p7_ben if isinstance(e, TransferIntentEvent) and e.event_type == "transfer.requested"
    )
    p7_ben_post = next(
        e for e in p7_ben if isinstance(e, TransferIntentEvent) and e.event_type == "transfer.posted"
    )
    early_p7 = case_svc.get_case(reader_ctx, case_id="CASE-P09-P7-BEN", as_of=p7_ben_req.available_at)
    late_p7 = case_svc.get_case(reader_ctx, case_id="CASE-P09-P7-BEN", as_of=p7_ben_post.available_at)
    assert early_p7.transfer_summary is not None and early_p7.transfer_summary.status == "requested"
    assert late_p7.transfer_summary is not None and late_p7.transfer_summary.status == "posted"

    # Confirm PAIR-07 structuring burst stored 3 distinct transfer intents vs 1 for benign retry
    inc_p7_stored = reader_repo.list_events(reader_ctx, trace_id=p7_inc_trace)
    ben_p7_stored = reader_repo.list_events(reader_ctx, trace_id=p7_ben_trace)
    inc_p7_intents = {r["intent_ref"] for r in inc_p7_stored if r["intent_ref"] is not None}
    ben_p7_intents = {r["intent_ref"] for r in ben_p7_stored if r["intent_ref"] is not None}
    assert len(inc_p7_intents) == 3
    assert len(ben_p7_intents) == 1

    # Evaluation-only persistence of SimulationTruthRecord & LaterOutcomeRecord under gft_eval_role
    eval_repo = EvaluationTruthRepository(role_engines["gft_eval_role"], authority)
    for tr in inc_run.catalogue.simulation_truth_records:
        eval_repo.insert_simulation_truth(tr, eval_ctx)
    for lo in inc_run.catalogue.later_outcomes:
        eval_repo.insert_later_outcome(lo, eval_ctx)

    eval_rows = eval_repo.list_simulation_truth(eval_ctx)
    assert len(eval_rows) == len(inc_run.catalogue.simulation_truth_records)
    assert any(row["is_compromised_truth"] for row in eval_rows)
    assert any(row["is_fraud_truth"] for row in eval_rows)
    assert any((not row["is_compromised_truth"]) and (not row["is_fraud_truth"]) for row in eval_rows)

    # Confirm gft_reader_role is strictly denied access to BOTH research_truth tables
    for table in ("research_truth.simulation_truth", "research_truth.later_outcomes"):
        with pytest.raises(ProgrammingError), role_engines["gft_reader_role"].connect() as conn:
            conn.execute(text(f"SELECT count(*) FROM {table}"))


# ---------------------------------------------------------------------------
# 7. Negative validation tests on config, label time bounds & invariant guards
# ---------------------------------------------------------------------------

def test_phase09_negative_config_and_label_invariant_rejections(
    geo_service: GeographyService,
    phase09_world,
) -> None:
    obs06, truth06, banking, obs_run, inc_run = phase09_world

    # Invalid IncidentConfig values rejected
    with pytest.raises(ValueError, match="cannot be empty"):
        IncidentConfig(enabled_pair_ids=())
    with pytest.raises(ValueError, match="duplicates"):
        IncidentConfig(enabled_pair_ids=("PAIR-01", "PAIR-01"))
    with pytest.raises(ValueError, match="Unknown incident pair IDs"):
        IncidentConfig(enabled_pair_ids=("PAIR-99",))

    # Excluding unseen_holdout when ONLY PAIR-08 is enabled fails closed
    with pytest.raises(ValueError, match="No incident pairs active"):
        simulate_incidents(
            geo_service,
            obs06,
            truth06,
            banking,
            obs_run,
            IncidentConfig(enabled_pair_ids=("PAIR-08",), include_unseen_holdout=False),
        )

    # Tampered Phase 08 truth link fails handoff validation before any event is emitted
    bad_link = obs_run.truth_links[0].model_copy(update={"linked_truth_id": "TRUTH-BOGUS-001"})
    bad_obs_run = obs_run.model_copy(update={"truth_links": (bad_link, *obs_run.truth_links[1:])})
    with pytest.raises(ValueError, match="disagrees with Phase 06A session truth"):
        simulate_incidents(geo_service, obs06, truth06, banking, bad_obs_run)

    links = obs_run.truth_links
    duplicate = obs_run.model_copy(update={"truth_links": (links[1], *links[1:])})
    with pytest.raises(ValueError, match="truth link does not match"):
        simulate_incidents(geo_service, obs06, truth06, banking, duplicate)

    # EventLabelRecord rejects inverted windows, out-of-window effective_at, or benign fraud truth
    sample_lbl = inc_run.catalogue.event_labels[0]
    with pytest.raises(ValueError, match="label_window_start"):
        type(sample_lbl).model_validate(
            {
                **sample_lbl.model_dump(),
                "label_window_start": sample_lbl.label_window_end,
                "label_window_end": sample_lbl.label_window_start,
            }
            if sample_lbl.label_window_start < sample_lbl.label_window_end
            else {
                **sample_lbl.model_dump(),
                "label_window_start": sample_lbl.label_window_end.replace(year=2027),
            }
        )
    with pytest.raises(ValueError, match="label_available_at"):
        type(sample_lbl).model_validate(
            {**sample_lbl.model_dump(), "label_available_at": sample_lbl.label_window_end}
        )
    ben_lbl = next(
        lbl for lbl in inc_run.catalogue.event_labels
        if lbl.provenance.pair_role == "benign_lookalike"
    )
    with pytest.raises(ValueError, match="Benign lookalike"):
        type(ben_lbl).model_validate({**ben_lbl.model_dump(), "is_fraud_truth": True})

    # IncidentLabelRecord rejects adjudicated_at <= window_end or coordinated_accounts < 2 subjects
    coord_inc = next(
        i for i in inc_run.catalogue.incidents if i.primary_family == "coordinated_accounts"
    )
    with pytest.raises(ValueError, match="adjudicated_at"):
        type(coord_inc).model_validate({**coord_inc.model_dump(), "adjudicated_at": coord_inc.window_end})
    with pytest.raises(ValueError, match="at least two distinct subjects"):
        type(coord_inc).model_validate({**coord_inc.model_dump(), "subject_refs": (coord_inc.subject_refs[0],) * 2})
