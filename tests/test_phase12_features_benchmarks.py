"""Phase 12 permanent automated tests — Point-in-time features and benchmark protocol.

Covers:
1. Acceptance Test T06: adding future events (later occurred_at OR delayed available_at)
   leaves every earlier point-in-time feature vector and baseline score bit-for-bit identical.
2. Offline/online replay parity: OnlineFeatureReplayState reproduces extract_offline_batch
   bit-for-bit including out-of-order delayed event receipts.
3. ADR-13 / T04 physical-travel non-fabrication and explicit missingness vs inapplicable masks.
4. Full frozen Phase 12 benchmark over Phase 11 synthetic release: deterministic replay,
   validation-only tuning/thresholding, explicit denominators, bootstrap 95% CIs, per-incident
   and per-subgroup slices, and ModelEvaluationRegister T25 unique-ID enforcement.
5. Truth isolation: FeatureConsumerBoundary rejection of BenchmarkRunResult and static AST
   import guards across all online/observable packages.
"""

from __future__ import annotations

import ast
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from pydantic import ValidationError

from geofintrust.benchmarks import (
    RULE_BASELINE_MODEL_ID,
    STAT_BASELINE_MODEL_ID,
    STATISTICAL_BASELINE_JUSTIFICATION,
    TABULAR_BASELINE_MODEL_ID,
    BenchmarkProtocolConfig,
    DeterministicTravelRuleBaseline,
    ModelEvaluationRegister,
    RobustMadAnomalyBaseline,
    TabularLogisticBaseline,
    render_model_register_markdown,
)
from geofintrust.benchmarks.runner import ALL_INCIDENT_FAMILIES, run_phase12_benchmark
from geofintrust.contracts import (
    AuthenticationEvent,
    FeatureConsumerBoundary,
    ObservationRecord,
    TransferIntentEvent,
    TruthLeakageError,
)
from geofintrust.datasets import DatasetReleaseConfig
from geofintrust.datasets.release import build_dataset_release
from geofintrust.features import (
    FEATURE_SCHEMA_VERSION,
    OnlineFeatureReplayState,
    PointInTimeFeatureExtractor,
)
from geofintrust.geography import GeographyService, load_verified_bundle

ROOT = Path(__file__).resolve().parents[1]
BUNDLE_DIR = ROOT / "data" / "reference" / "phase05_muenster_dortmund"


@pytest.fixture(scope="module")
def geo_service() -> GeographyService:
    return GeographyService(bundles=(load_verified_bundle(BUNDLE_DIR),))


@pytest.fixture(scope="module")
def compact_release(geo_service: GeographyService):
    cfg = DatasetReleaseConfig.from_preset("compact_ci")
    return build_dataset_release(geo_service, cfg, generation_commit="p12-test-commit")


def _t(minutes: int) -> datetime:
    return datetime(2026, 3, 10, 9, 0, 0, tzinfo=UTC) + timedelta(minutes=minutes)


def _make_sample_events():
    """Create deterministic synthetic observable events including delayed receipt & travel."""
    tenant = "SIM-BANK-01"
    subj = "SUBJ-P12-001"
    dev1 = "DEV-P12-001"
    dev2 = "DEV-P12-002"
    sess1 = "SESS-P12-01"
    sess2 = "SESS-P12-02"

    e1_auth = AuthenticationEvent(
        tenant_id=tenant,
        source="sim-auth",
        event_id="EV-P12-01",
        event_type="auth.login",
        subject_ref=subj,
        session_ref=sess1,
        trace_id="TR-P12-01",
        occurred_at=_t(0),
        received_at=_t(0),
        available_at=_t(0),
        observed_device_ref=dev1,
        verification_class="aal2",
        mfa_fresh=True,
        result="succeeded",
        issuer="https://idp.synthetic.geofintrust.example",
    )
    e2_phys_muenster = ObservationRecord(
        tenant_id=tenant,
        source="sim-sensor",
        event_id="EV-P12-02",
        event_type="physical.estimate",
        subject_ref=subj,
        session_ref=sess1,
        trace_id="TR-P12-01",
        occurred_at=_t(1),
        received_at=_t(1),
        available_at=_t(1),
        observed_device_ref=dev1,
        physical_position_established=True,
        longitude=7.6261,
        latitude=51.9607,
        precision_meters=45.0,
        confidence=0.95,
    )
    e3_net_vpn = ObservationRecord(
        tenant_id=tenant,
        source="sim-network",
        event_id="EV-P12-03",
        event_type="network.endpoint",
        subject_ref=subj,
        session_ref=sess1,
        trace_id="TR-P12-01",
        occurred_at=_t(2),
        received_at=_t(2),
        available_at=_t(2),
        observed_device_ref=dev1,
        physical_position_established=False,
        endpoint_label="VPN-EXIT-NORTH",
        proxy_signal="confirmed",
    )
    # Delayed event: occurred at t=3, but NOT available until t=25 (after e4 at t=5!)
    e_delayed_tx = TransferIntentEvent(
        tenant_id=tenant,
        source="sim-ledger",
        event_id="EV-P12-04-DELAYED",
        event_type="transfer.posted",
        subject_ref=subj,
        session_ref=sess1,
        account_ref="ACC-P12-001",
        intent_ref="INT-P12-01",
        intent_version=1,
        trace_id="TR-P12-01",
        occurred_at=_t(3),
        received_at=_t(4),
        available_at=_t(25),
        amount_minor=12_500,
        currency="EUR",
        beneficiary_ref="BEN-FAMILIAR-01",
        new_beneficiary=False,
        channel="mobile",
        idempotency_key="IDEMP-P12-01",
        expires_at=_t(60),
    )
    # Event e4 at t=5 (available at t=5): MUST NOT see e_delayed_tx even though 3 < 5!
    e4_phys_dortmund = ObservationRecord(
        tenant_id=tenant,
        source="sim-sensor",
        event_id="EV-P12-05",
        event_type="physical.estimate",
        subject_ref=subj,
        session_ref=sess1,
        trace_id="TR-P12-01",
        occurred_at=_t(5),
        received_at=_t(5),
        available_at=_t(5),
        observed_device_ref=dev1,
        physical_position_established=True,
        longitude=7.4653,
        latitude=51.5136,
        precision_meters=60.0,
        confidence=0.92,
    )
    # Future events added later (t=40..42) for T06 check
    e5_future_auth = AuthenticationEvent(
        tenant_id=tenant,
        source="sim-auth",
        event_id="EV-P12-06-FUT",
        event_type="auth.recovery_completed",
        subject_ref=subj,
        session_ref=sess2,
        trace_id="TR-P12-02",
        occurred_at=_t(40),
        received_at=_t(40),
        available_at=_t(40),
        observed_device_ref=dev2,
        verification_class="aal1",
        mfa_fresh=False,
        result="succeeded",
        issuer="https://idp.synthetic.geofintrust.example",
    )
    e6_future_tx = TransferIntentEvent(
        tenant_id=tenant,
        source="sim-ledger",
        event_id="EV-P12-07-FUT",
        event_type="transfer.requested",
        subject_ref=subj,
        session_ref=sess2,
        account_ref="ACC-P12-001",
        intent_ref="INT-P12-02",
        intent_version=1,
        trace_id="TR-P12-02",
        occurred_at=_t(42),
        received_at=_t(42),
        available_at=_t(42),
        amount_minor=240_000,
        currency="EUR",
        beneficiary_ref="BEN-NEW-99",
        new_beneficiary=True,
        channel="web",
        idempotency_key="IDEMP-P12-02",
        expires_at=_t(100),
    )
    return (
        [e1_auth, e2_phys_muenster, e3_net_vpn, e4_phys_dortmund],
        [e_delayed_tx, e5_future_auth, e6_future_tx],
    )


# ---------------------------------------------------------------------------
# 1. Acceptance Test T06: Future-invariance of features and model inputs
# ---------------------------------------------------------------------------

def test_t06_adding_future_and_delayed_events_preserves_earlier_features_and_scores() -> None:
    earlier, future_and_delayed = _make_sample_events()
    extractor = PointInTimeFeatureExtractor()

    before_vecs = extractor.extract_offline_batch(earlier, tenant_id="SIM-BANK-01")
    after_vecs = extractor.extract_offline_batch(
        earlier + future_and_delayed, tenant_id="SIM-BANK-01"
    )

    before_by_id = {v.event_id: v for v in before_vecs}
    after_by_id = {v.event_id: v for v in after_vecs}

    rule = DeterministicTravelRuleBaseline()
    stat = RobustMadAnomalyBaseline()
    stat.fit_benign_train(before_vecs)
    tab = TabularLogisticBaseline()

    for ev_id, before_v in before_by_id.items():
        after_v = after_by_id[ev_id]
        assert before_v.feature_schema_version == FEATURE_SCHEMA_VERSION
        assert after_v == before_v
        assert after_v.feature_sha256 == before_v.feature_sha256
        assert rule.score_one(after_v) == rule.score_one(before_v)
        assert stat.score_one(after_v) == stat.score_one(before_v)
        assert tab.score_one(after_v) == tab.score_one(before_v)

    # Confirm e4 at t=5 saw 3 prior events (NOT e_delayed_tx whose available_at=t=25)
    assert after_by_id["EV-P12-05"].prior_event_count_total == 3
    assert after_by_id["EV-P12-05"].prior_transfer_count_30d == 0
    # Confirm e_delayed_tx (occurred_at=t=3, available_at=t=25) did NOT see e4 (occurred_at=t=5)
    assert after_by_id["EV-P12-04-DELAYED"].prior_event_count_total == 3


# ---------------------------------------------------------------------------
# 2. Offline / online replay parity & ADR-13/T04 feature invariants
# ---------------------------------------------------------------------------

def test_offline_online_parity_and_adr13_missingness_invariants() -> None:
    earlier, future_and_delayed = _make_sample_events()
    all_events = earlier + future_and_delayed
    extractor = PointInTimeFeatureExtractor()
    offline_vecs = extractor.extract_offline_batch(all_events, tenant_id="SIM-BANK-01")
    offline_by_id = {v.event_id: v for v in offline_vecs}

    # Replay strictly in available_at arrival order (simulating live streaming ingestion)
    replay = OnlineFeatureReplayState(tenant_id="SIM-BANK-01")
    avail_ordered = sorted(
        all_events,
        key=lambda e: (e.available_at, e.occurred_at, e.received_at, e.source, e.event_id),
    )
    for ev in avail_ordered:
        online_v = replay.ingest_and_extract(ev)
        assert online_v == offline_by_id[ev.event_id]
        assert online_v.feature_sha256 == offline_by_id[ev.event_id].feature_sha256

    # ADR-13 / T04: network endpoint MUST suppress physical speed and keep physical fields None
    v_net = offline_by_id["EV-P12-03"]
    assert v_net.location_source_kind == "network_endpoint"
    assert v_net.implied_min_physical_speed_mps is None
    assert v_net.physical_speed_suppression_reason == "NETWORK_ENDPOINT_NOT_PHYSICAL"
    assert v_net.proxy_signal_code == "confirmed"
    assert v_net.amount_minor is None
    assert v_net.new_beneficiary_flag is None

    # ADR-13 / T04: valid Münster -> Dortmund physical pair (4 min = 240s over ~50 km)
    # computes conservative physical separation & implied speed > 150 m/s
    v_phys2 = offline_by_id["EV-P12-05"]
    assert v_phys2.physical_position_present is True
    assert v_phys2.conservative_physical_separation_meters is not None
    assert v_phys2.conservative_physical_separation_meters > 45_000.0
    assert v_phys2.implied_min_physical_speed_mps is not None
    assert v_phys2.implied_min_physical_speed_mps > 180.0
    assert v_phys2.physical_speed_suppression_reason is None

    # Cold-start vs warm history and missingness on transfer event
    assert offline_by_id["EV-P12-01"].is_cold_start is True
    assert offline_by_id["EV-P12-01"].physical_speed_suppression_reason == "MISSING_PHYSICAL_COORDINATE"
    v_fut_tx = offline_by_id["EV-P12-07-FUT"]
    assert v_fut_tx.is_cold_start is False
    assert v_fut_tx.is_transfer_event is True
    assert v_fut_tx.new_beneficiary_flag is True
    assert v_fut_tx.beneficiary_familiar is False
    assert v_fut_tx.prior_recovery_event_count_24h == 1
    assert v_fut_tx.amount_ratio_to_prior_mean == pytest.approx(240_000 / 12_500, rel=1e-3)


# ---------------------------------------------------------------------------
# 3. Full Phase 12 benchmark & ModelEvaluationRegister (T25)
# ---------------------------------------------------------------------------

def test_phase12_benchmark_deterministic_with_denominators_cis_and_t25_register(
    compact_release,
) -> None:
    proto = BenchmarkProtocolConfig(bootstrap_replicates=40)
    run_a = run_phase12_benchmark(compact_release, proto)
    run_b = run_phase12_benchmark(compact_release, proto)

    assert run_a.result_sha256 == run_b.result_sha256
    assert run_a.offline_online_parity_verified is True
    assert run_a.t06_future_invariance_verified is True
    assert run_a.total_events_featurized == len(compact_release.observable_events)
    reserved = set(compact_release.private_manifest.customer_holdout_subjects)
    reserved.update(compact_release.private_manifest.scenario_holdout_subjects)
    assert run_a.train_event_count == sum(
        part == "train" and f"{ev.tenant_id}:{ev.subject_ref}" not in reserved
        for ev, (_, _, _, part) in zip(
            compact_release.observable_events, compact_release.event_partition_assignments, strict=True
        )
    )
    assert run_a.train_event_count > 0

    model_ids = [b.model_id for b in run_a.baselines]
    assert model_ids == [
        RULE_BASELINE_MODEL_ID,
        STAT_BASELINE_MODEL_ID,
        TABULAR_BASELINE_MODEL_ID,
    ]

    for b_a, b_b in zip(run_a.baselines, run_b.baselines, strict=True):
        assert b_a.artifact_sha256 == b_b.artifact_sha256
        assert b_a.selected_threshold == b_b.selected_threshold
        assert len(b_a.trials) >= 3
        assert sum(1 for t in b_a.trials if t.is_selected) == 1

        # Verify score semantics & Brier score discipline
        if b_a.model_id == TABULAR_BASELINE_MODEL_ID:
            assert b_a.score_semantics == "uncalibrated_probability"
            assert b_a.non_train_eval_metrics.brier_score is not None
        else:
            assert b_a.non_train_eval_metrics.brier_score is None

        # Explicit denominators across slices
        nt = b_a.non_train_eval_metrics
        assert nt.total_events == nt.positive_events + nt.negative_events
        assert nt.confusion.tp + nt.confusion.fn == nt.positive_events
        assert nt.confusion.fp + nt.confusion.tn == nt.negative_events
        assert nt.pr_auc_ci is not None
        assert nt.pr_auc_ci.low <= nt.pr_auc_ci.high

        # Per-incident-family table covers all 6 Phase 09 incident families
        assert tuple(m.incident_family for m in b_a.per_incident_family) == ALL_INCIDENT_FAMILIES
        assert sum(m.total_episodes for m in b_a.per_incident_family) > 0

        # Subgroups include all required slices
        sub_names = {s.subgroup_name for s in b_a.subgroups}
        assert {
            "established_vpn_users",
            "missing_gps",
            "low_history_cold_start",
            "familiar_device_compromise",
            "valid_travel_without_fraud",
            "new_beneficiary_transfers",
        } <= sub_names

    # T25: Model evaluation register reconciles all 3 IDs and rejects duplicates
    reg = run_a.evaluation_register
    assert [e.model_id for e in reg.entries] == model_ids
    rendered = render_model_register_markdown(
        reg,
        statistical_baseline_justification=STATISTICAL_BASELINE_JUSTIFICATION,
        protocol_summary=f"Frozen protocol `{proto.protocol_id}`.",
    )
    assert "# Model evaluation register" in rendered
    assert RULE_BASELINE_MODEL_ID in rendered
    assert STAT_BASELINE_MODEL_ID in rendered
    assert TABULAR_BASELINE_MODEL_ID in rendered

    with pytest.raises(ValidationError, match="Duplicate model_id"):
        ModelEvaluationRegister(
            protocol_id=proto.protocol_id,
            dataset_id=run_a.dataset_id,
            entries=(reg.entries[0], reg.entries[0]),
        )


def test_population_transfer_is_evaluation_only(compact_release, geo_service) -> None:
    proto = BenchmarkProtocolConfig(bootstrap_replicates=20)
    cfg = DatasetReleaseConfig.from_preset("compact_ci")
    other = build_dataset_release(
        geo_service,
        cfg.model_copy(update={
            "dataset_id": "GFT-TRANSFER",
            "base_tenant_id": "SIM-TRANSFER",
            "seed_offset": 100,
        }),
    )
    for field in ("private_manifest", "event_labels", "incident_labels", "observable_events"):
        mixed = compact_release.model_copy(update={field: getattr(other, field)})
        with pytest.raises(ValueError, match="Evaluation inputs"):
            run_phase12_benchmark(mixed, proto)
    swapped = other.model_copy(update={"private_manifest": compact_release.private_manifest})
    with pytest.raises(ValueError, match="Evaluation inputs"):
        run_phase12_benchmark(compact_release, proto, new_population=swapped)
    primary = run_phase12_benchmark(compact_release, proto)
    transfer = run_phase12_benchmark(compact_release, proto, new_population=other)
    assert transfer.transfer_dataset_id == other.manifest.dataset_id
    assert transfer.total_events_featurized == len(compact_release.observable_events)
    assert transfer.new_seed_event_count == other.manifest.chronological_splits.partition_event_counts["test"]
    assert transfer.train_event_count == primary.train_event_count
    for fitted, scored in zip(primary.baselines, transfer.baselines, strict=True):
        assert scored.artifact_sha256 == fitted.artifact_sha256
        assert scored.selected_threshold == fitted.selected_threshold
        assert scored.test_metrics == fitted.test_metrics
        assert scored.non_train_eval_metrics == fitted.non_train_eval_metrics
        assert scored.new_seed_metrics.total_events == transfer.new_seed_event_count

    with pytest.raises(ValueError, match="independent population"):
        run_phase12_benchmark(compact_release, proto, new_population=compact_release)
    region = run_phase12_benchmark(compact_release, proto, by_region=True)
    train, reserved = compact_release.subject_holdout_indices(by_region=True)
    assert region.train_event_count == len(train)
    assert region.unseen_region_event_count == len(reserved)
    assert region.customer_disjoint_event_count == 0
    for fit in region.baselines:
        assert fit.customer_disjoint_metrics is None
        assert fit.unseen_region_metrics.total_events == len(reserved)


# ---------------------------------------------------------------------------
# 4. Truth isolation & static AST import guards
# ---------------------------------------------------------------------------

def test_phase12_boundary_rejection_and_static_ast_guards(compact_release) -> None:
    proto = BenchmarkProtocolConfig(bootstrap_replicates=20)
    run = run_phase12_benchmark(compact_release, proto)

    boundary = FeatureConsumerBoundary(
        tenant_id="SIM-BANK-01",
        decision_at=compact_release.manifest.chronological_splits.window_end_utc,
    )
    with pytest.raises(TruthLeakageError):
        boundary.admit(run)

    # Static AST guard: online/observable packages must never import evaluation-only runner or truth
    forbidden_prefixes = (
        "geofintrust.benchmarks.runner",
        "geofintrust.datasets.release",
        "geofintrust.simulation.truth",
        "geofintrust.simulation.banking",
        "geofintrust.simulation.observations",
        "geofintrust.simulation.incidents",
        "geofintrust.storage.truth_store",
    )
    observable_dirs = (
        ROOT / "src" / "geofintrust" / "features",
        ROOT / "src" / "geofintrust" / "dashboard",
        ROOT / "src" / "geofintrust" / "contracts",
        ROOT / "src" / "geofintrust" / "policies",
        ROOT / "src" / "geofintrust" / "cases",
    )
    observable_files = [
        ROOT / "src" / "geofintrust" / "benchmarks" / "__init__.py",
        ROOT / "src" / "geofintrust" / "benchmarks" / "protocol.py",
        ROOT / "src" / "geofintrust" / "benchmarks" / "baselines.py",
    ]
    for d in observable_dirs:
        observable_files.extend(sorted(d.rglob("*.py")))

    for path in observable_files:
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert not alias.name.startswith(forbidden_prefixes), (
                        f"Forbidden import {alias.name} in {path.relative_to(ROOT)}"
                    )
            elif isinstance(node, ast.ImportFrom) and node.module:
                assert not node.module.startswith(forbidden_prefixes), (
                    f"Forbidden import {node.module} in {path.relative_to(ROOT)}"
                )


def test_tied_precision_recall_and_validation_budget() -> None:
    from geofintrust.benchmarks.baselines import (
        compute_pr_auc,
        evaluate_threshold,
        select_validation_threshold,
    )

    assert compute_pr_auc([0.5] * 4, [1, 0, 1, 0]) == 0.5
    for labels in ([0, 1], [0, 0]):
        thr, _, rate = select_validation_threshold(
            [1.0, 1.0], labels, max_alerts_per_1000_benign=50.0
        )
        assert thr > 1.0
        assert rate == 0.0
    scores = [0.51234541] + [0.51234540] * 20
    labels = [1] + [0] * 20
    thr, f1, rate = select_validation_threshold(scores, labels, max_alerts_per_1000_benign=50.0)
    assert (f1, rate) == (1.0, 50.0)
    assert evaluate_threshold(scores, labels, thr)[0:2] == (1, 0)


def test_conflicting_replay_is_rejected_by_all_feature_entry_points() -> None:
    earlier, _ = _make_sample_events()
    event, target = earlier[0], earlier[-1]
    conflict = type(event).model_validate({**event.model_dump(), "mfa_fresh": False})
    extractor = PointInTimeFeatureExtractor()

    def direct(rows):
        return extractor.extract_for_event(target, rows, tenant_id=target.tenant_id)

    assert direct([event, event, target]) == direct([event])
    delayed = conflict.model_copy(update={"available_at": target.available_at + timedelta(hours=1)})
    assert direct([event, delayed]) == direct([event])
    for first, second in ((event, conflict), (conflict, event)):
        replay = OnlineFeatureReplayState(tenant_id=event.tenant_id)
        original = replay.ingest_and_extract(first)
        with pytest.raises(ValueError, match="Conflicting event replay"):
            direct([first, second])
        with pytest.raises(ValueError, match="Conflicting event replay"):
            extractor.extract_for_event(first, [second], tenant_id=first.tenant_id)
        with pytest.raises(ValueError, match="Conflicting event replay"):
            extractor.extract_offline_batch([first, second, target], tenant_id=first.tenant_id)
        with pytest.raises(ValueError, match="Conflicting event replay"):
            replay.ingest_and_extract(second)
        assert replay.ingest_and_extract(first) == original


def test_replayed_event_key_cannot_change_subject_within_a_tenant() -> None:
    earlier, _ = _make_sample_events()
    event = earlier[0]
    other = event.model_copy(update={"subject_ref": "SUBJECT-ALT-TEST"})
    replay = OnlineFeatureReplayState(tenant_id=event.tenant_id)
    replay.ingest_and_extract(event)
    with pytest.raises(ValueError, match="Conflicting event replay"):
        replay.ingest_and_extract(other)
    with pytest.raises(ValueError, match="Conflicting event replay"):
        PointInTimeFeatureExtractor().extract_for_event(event, [other], tenant_id=event.tenant_id)


def test_online_history_replays_are_idempotent_and_capacity_is_explicit() -> None:
    earlier, _ = _make_sample_events()
    extractor = PointInTimeFeatureExtractor()
    replay = OnlineFeatureReplayState(tenant_id="SIM-BANK-01", max_events_per_subject=1)
    first, second = earlier[:2]
    first_vector = replay.ingest_and_extract(first)
    assert replay.ingest_and_extract(first) == first_vector
    assert extractor.extract_offline_batch([first, first], tenant_id=first.tenant_id) == (first_vector,)
    with pytest.raises(ValueError, match="capacity"):
        replay.ingest_and_extract(second)
    assert replay.ingest_and_extract(first) == first_vector
