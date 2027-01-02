"""Phase 16 permanent automated tests — validation, location-uncertainty ablation, calibration & selection.

Covers:
1. Ablation feature isolation & indirect-leakage audit across Variants A, B, C, D1, D2
   (exact dimensions 43/46/59/51/45, zero leakage on perturbed dropped channels, ADR-13 safety).
2. Post-hoc Platt calibration & FrozenLabCandidateManifest integrity: deterministic fitting,
   monotone calibration, Brier/ECE computation, single-class rejection, and SHA-256 tamper rejection.
3. Release-integrity guard & pre-fit support gate enforcement BEFORE fitting (mixed releases,
   reused populations, insufficient support rejected cleanly without fitting).
4. Compact end-to-end Phase 16 selection & location-uncertainty experiment smoke (5 registered
   models + 5 ablation variants + 2 calibration wrappers = 12 unique T25 register IDs,
   matched-recall operating point, causal invariance, and AST/boundary truth-isolation guards).
5. Opt-in ``replay_phase16_confirmatory_selection()`` helper reproducing the full frozen
   P16-CONF-V1 confirmatory experiment on fresh Populations C (offset 242) and D (offset 342).
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

from geofintrust.benchmarks.baselines import (
    RULE_BASELINE_MODEL_ID,
    STAT_BASELINE_MODEL_ID,
    TABULAR_BASELINE_MODEL_ID,
)
from geofintrust.benchmarks.protocol import BenchmarkProtocolConfig
from geofintrust.contracts import FeatureConsumerBoundary, TruthLeakageError
from geofintrust.datasets import DatasetReleaseConfig
from geofintrust.datasets.release import build_dataset_release
from geofintrust.features import PointInTimeFeatureExtractor
from geofintrust.geography import GeographyService, load_verified_bundle
from geofintrust.models import (
    ABLATION_MODEL_IDS,
    ABLATION_VARIANT_SPECS,
    CAUSAL_TCN_MODEL_ID,
    LSTM_AE_MODEL_ID,
    PHASE16_PROTOCOL_ID,
    SequenceModelConfig,
    audit_ablation_feature_leakage,
    build_frozen_lab_manifest,
)
from geofintrust.models.phase16_selection import (
    _evaluate_candidate_gates,
    build_phase16_populations,
    check_phase16_support_gates,
    compute_brier_score,
    compute_ece,
    fit_platt_calibrator,
    run_phase16_confirmatory_evaluation,
)

ROOT = Path(__file__).resolve().parents[1]
BUNDLE_DIR = ROOT / "data" / "reference" / "phase05_muenster_dortmund"


@pytest.fixture(scope="module")
def geo_service() -> GeographyService:
    return GeographyService(bundles=(load_verified_bundle(BUNDLE_DIR),))


@pytest.fixture(scope="module")
def compact_pair(geo_service: GeographyService):
    c = build_dataset_release(
        geo_service,
        DatasetReleaseConfig(
            preset="custom",
            dataset_id="GFT-P16-SMOKE-C",
            base_tenant_id="SIM-P16-SMOKE-C",
            num_shards=2,
            customers_per_shard=28,
            num_days=24,
            replicates_per_pair=3,
            train_day_fraction=0.417,
            validation_day_fraction=0.167,
            calibration_day_fraction=0.125,
            purge_window_hours=6,
            label_embargo_hours=24,
            seed_offset=901,
            max_total_events=50_000,
        ),
    )
    d = build_dataset_release(
        geo_service,
        DatasetReleaseConfig(
            preset="custom",
            dataset_id="GFT-P16-SMOKE-D",
            base_tenant_id="SIM-P16-SMOKE-D",
            num_shards=2,
            customers_per_shard=28,
            num_days=24,
            replicates_per_pair=3,
            train_day_fraction=0.417,
            validation_day_fraction=0.167,
            calibration_day_fraction=0.125,
            purge_window_hours=6,
            label_embargo_hours=24,
            seed_offset=951,
            max_total_events=50_000,
        ),
    )
    return c, d


# ---------------------------------------------------------------------------
# 1. Ablation channel dimensions and indirect-leakage perturbation audit
# ---------------------------------------------------------------------------


def test_phase16_ablation_dimensions_and_isolation_audit(compact_pair) -> None:
    expected_dims = {
        "A_NO_GEO": 43,
        "B_OBS_GEO_ONLY": 46,
        "C_GEO_UNCERT": 59,
        "D1_NO_DEVICE": 51,
        "D2_NO_FINANCIAL": 45,
    }
    for vid, expected in expected_dims.items():
        assert ABLATION_VARIANT_SPECS[vid].input_dim == expected

    pop_c, _ = compact_pair
    first_tenant = pop_c.observable_events[0].tenant_id
    tenant_events = [e for e in pop_c.observable_events if e.tenant_id == first_tenant][:40]
    vecs = PointInTimeFeatureExtractor().extract_offline_batch(tenant_events, tenant_id=first_tenant)
    audit = audit_ablation_feature_leakage(vecs, sequence_length=8)
    assert audit.all_passed is True
    assert audit.variant_a_geo_max_diff == 0.0
    assert audit.variant_b_uncertainty_max_diff == 0.0
    assert audit.variant_d1_device_max_diff == 0.0
    assert audit.variant_d2_financial_max_diff == 0.0
    assert audit.variant_c_responds_to_uncertainty is True
    assert len(audit.indirect_dependencies_documented) >= 3


# ---------------------------------------------------------------------------
# 2. Platt calibrator & FrozenLabCandidateManifest integrity and tamper checks
# ---------------------------------------------------------------------------


def test_phase16_platt_calibration_and_frozen_manifest_tamper_rejection() -> None:
    raw_scores = [0.95, 0.90, 0.85, 0.80, 0.70, 0.40, 0.35, 0.30, 0.25, 0.20] * 10
    labels = [1, 1, 0, 1, 0, 0, 0, 0, 0, 0] * 10

    raw_brier = compute_brier_score(raw_scores, labels)
    raw_ece = compute_ece(raw_scores, labels)
    assert raw_brier is not None and raw_ece is not None

    cal = fit_platt_calibrator(
        raw_scores,
        labels,
        source_model_id=TABULAR_BASELINE_MODEL_ID,
        calibrated_model_id="CAL-TAB-LOGREG-PLATT-V1",
    )
    assert cal is not None
    cal.verify_integrity()
    cal_scores = cal.calibrate_batch(raw_scores)
    cal_brier = compute_brier_score(cal_scores, labels)
    cal_ece = compute_ece(cal_scores, labels)
    assert cal_brier is not None and cal_brier < raw_brier
    assert cal_ece is not None and cal_ece < raw_ece

    # Single-class calibration must return None (unsupported)
    assert (
        fit_platt_calibrator(
            [0.1, 0.2, 0.3],
            [0, 0, 0],
            source_model_id=TABULAR_BASELINE_MODEL_ID,
            calibrated_model_id="CAL-TAB-LOGREG-PLATT-V1",
        )
        is None
    )

    # Tampered calibrator rejected
    tampered_cal = cal.model_copy(update={"intercept": cal.intercept + 0.5})
    with pytest.raises(ValueError, match="integrity"):
        tampered_cal.verify_integrity()

    # Frozen lab candidate manifest roundtrip and tamper rejection
    manifest = build_frozen_lab_manifest(
        candidate_model_id=RULE_BASELINE_MODEL_ID,
        implementation_revision="12.1",
        model_family="rule",
        sequence_schema_version=None,
        artifact_format="deterministic-rule-v12.1",
        artifact_sha256="a" * 64,
        preprocessing_version="feat-1.0 observable point-in-time (no scaler)",
        selected_parameters={"speed_threshold_mps": 35.0},
        selected_threshold=0.5,
        score_semantics="rule_severity",
        calibrator=None,
        policy_version="DEMO-PAY@1",
        benchmark_protocol_id=PHASE16_PROTOCOL_ID,
        geography_dataset_version_id="GEO-NRW-MS-DO@2026.12.30-r1",
        confirmatory_dataset_ids=("GFT-P16-C", "GFT-P16-D"),
    )
    calibrated = manifest.model_dump(exclude={"manifest_sha256"})
    calibrated.update(
        candidate_model_id=TABULAR_BASELINE_MODEL_ID,
        score_semantics="calibrated_probability",
        calibrator=cal,
    )
    build_frozen_lab_manifest(**calibrated).verify_integrity()
    with pytest.raises(ValueError, match="integrity"):
        build_frozen_lab_manifest(**{**calibrated, "calibrator": tampered_cal})
    with pytest.raises(ValueError, match="matching"):
        build_frozen_lab_manifest(**{**calibrated, "candidate_model_id": RULE_BASELINE_MODEL_ID})
    with pytest.raises(ValueError, match="matching"):
        build_frozen_lab_manifest(**{**calibrated, "calibrator": None})

    manifest.verify_integrity()
    with pytest.raises(ValueError, match="integrity"):
        manifest.model_copy(update={"selected_threshold": 0.25}).verify_integrity()


# ---------------------------------------------------------------------------
# 3. Release-integrity guard & pre-fit support gate fail-closed checks
# ---------------------------------------------------------------------------


def test_phase16_release_integrity_and_support_gate_rejection(compact_pair) -> None:
    pop_c, pop_d = compact_pair

    # Mixed release components must be rejected before support checks or fitting
    swapped = pop_d.model_copy(update={"private_manifest": pop_c.private_manifest})
    with pytest.raises(ValueError, match="Evaluation inputs"):
        check_phase16_support_gates(pop_c, swapped)

    # Reusing the same population as transfer must be rejected
    with pytest.raises(ValueError, match="independent population"):
        check_phase16_support_gates(pop_c, pop_c)

    # Compact 2-shard smoke cannot meet full confirmatory 8-episode regional support gate -> fails closed
    with pytest.raises(ValueError, match="Pre-fit Phase 16 support gate failed"):
        run_phase16_confirmatory_evaluation(pop_c, pop_d, enforce_support_gates=True)


# ---------------------------------------------------------------------------
# 4. End-to-end compact Phase 16 smoke, T25 reconciliation & AST truth isolation
# ---------------------------------------------------------------------------


def test_phase16_end_to_end_smoke_t25_and_ast_guards(compact_pair) -> None:
    pop_c, pop_d = compact_pair
    proto = BenchmarkProtocolConfig(protocol_id=PHASE16_PROTOCOL_ID, bootstrap_replicates=20)
    seq_cfg = SequenceModelConfig(
        sequence_length=16,
        batch_size=32,
        lstm_hidden_dim=16,
        lstm_latent_dim=8,
        lstm_epochs=2,
        tcn_channels=16,
        tcn_dilations=(1, 2),
        tcn_epochs=2,
        seeds=(1301, 1302),
    )

    res = run_phase16_confirmatory_evaluation(
        pop_c,
        pop_d,
        protocol=proto,
        seq_config=seq_cfg,
        enforce_support_gates=False,
    )

    assert res.sanity_check_all_passed is True
    assert res.offline_online_parity_verified is True
    assert res.t06_future_invariance_verified is True
    assert res.location_uncertainty_experiment.leakage_audit.all_passed is True
    assert len(res.selection_decisions) == 5
    assert {d.model_id for d in res.selection_decisions} == {
        RULE_BASELINE_MODEL_ID,
        STAT_BASELINE_MODEL_ID,
        TABULAR_BASELINE_MODEL_ID,
        LSTM_AE_MODEL_ID,
        CAUSAL_TCN_MODEL_ID,
    }

    # T25 reconciliation: 5 registered candidates + 5 ablation variants + 2 calibrated wrappers = 12 unique IDs
    reg_ids = [e.model_id for e in res.evaluation_register.entries]
    assert len(reg_ids) == 12
    assert len(set(reg_ids)) == 12
    for mid in ABLATION_MODEL_IDS.values():
        assert mid in reg_ids

    # Support bypass is diagnostic only, even when a candidate meets the performance gates.
    assert res.selection_gate_status == "BLOCKED"
    assert res.promoted_model_id is None
    assert res.frozen_lab_manifest is None
    assert res.blocking_reasons
    assert all(not decision.gates[0].passed for decision in res.selection_decisions)

    def evaluate(records):
        return _evaluate_candidate_gates(
            model_id=CAUSAL_TCN_MODEL_ID,
            fold_records=records,
            parity_ok=True,
            t06_ok=True,
            sanity_ok=True,
            promotion_eligible=True,
            protocol=proto,
        )

    # Isolate a validation-only breach on a non-representative seed.
    records = []
    for record in res.fold_records:
        if record.model_id != CAUSAL_TCN_MODEL_ID:
            continue
        updates = {}
        for field in ("validation_metrics", "test_metrics", "transfer_metrics"):
            metrics = getattr(record, field)
            if metrics is not None:
                updates[field] = metrics.model_copy(update={"alerts_per_1000_benign": 10.0})
        records.append(record.model_copy(update=updates))
    assert evaluate(records).gates[1].passed
    idx = next(i for i, record in enumerate(records) if not record.is_representative)
    bad_val = records[idx].validation_metrics.model_copy(update={"alerts_per_1000_benign": 51.0})
    records[idx] = records[idx].model_copy(update={"validation_metrics": bad_val})
    assert not evaluate(records).gates[1].passed

    idx = next(i for i, r in enumerate(records) if r.is_representative and r.fold_name == "C-customer")
    # Good probability metrics cannot compensate for a missing or mismatched operating point.
    calibrated = records[idx].calibration_test.model_copy(update={
        "calibration_supported": True,
        "calibrated_ece_10bin": 0.02,
        "raw_brier_score": 0.15,
        "calibrated_brier_score": 0.10,
        "calibrator_sha256": "b" * 64,
        "calibrated_threshold": 0.42,
    })
    records[idx] = records[idx].model_copy(update={
        "calibration_test": calibrated, "calibration_transfer": calibrated,
    })
    assert evaluate(records).gates[4].passed
    records[idx] = records[idx].model_copy(update={
        "calibration_transfer": calibrated.model_copy(update={"calibrated_threshold": 0.43}),
    })
    assert not evaluate(records).gates[4].passed
    records[idx] = records[idx].model_copy(update={
        "transfer_metrics": None, "transfer_incident_summary": None, "calibration_transfer": None,
    })
    gates = {gate.gate_id: gate.passed for gate in evaluate(records).gates}
    assert not gates["G2"] and not gates["G3"] and not gates["G5"]

    # FeatureConsumerBoundary must reject Phase16ConfirmatoryResult as evaluation-only
    boundary = FeatureConsumerBoundary(
        tenant_id=pop_c.observable_events[0].tenant_id,
        decision_at=pop_c.manifest.chronological_splits.window_end_utc,
    )
    with pytest.raises(TruthLeakageError):
        boundary.admit(res)

    # Static AST guard: observable modules never import phase16_selection, training, or pickle
    observable_files = [
        ROOT / "src" / "geofintrust" / "models" / "__init__.py",
        ROOT / "src" / "geofintrust" / "models" / "contracts.py",
        ROOT / "src" / "geofintrust" / "models" / "phase16_contracts.py",
        ROOT / "src" / "geofintrust" / "models" / "sequences.py",
        ROOT / "src" / "geofintrust" / "models" / "neural.py",
    ]
    for d_name in ("features", "dashboard", "contracts", "policies", "cases"):
        observable_files.extend(sorted((ROOT / "src" / "geofintrust" / d_name).rglob("*.py")))

    forbidden = (
        "geofintrust.models.phase16_selection",
        "geofintrust.models.training",
        "geofintrust.benchmarks.runner",
        "geofintrust.datasets.release",
        "geofintrust.simulation.truth",
        "geofintrust.simulation.incidents",
        "pickle",
    )
    for path in observable_files:
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert not alias.name.startswith(forbidden), (
                        f"Forbidden import {alias.name} in {path.relative_to(ROOT)}"
                    )
            elif isinstance(node, ast.ImportFrom) and node.module:
                assert not node.module.startswith(forbidden), (
                    f"Forbidden import {node.module} in {path.relative_to(ROOT)}"
                )


# ---------------------------------------------------------------------------
# 5. Opt-in full confirmatory replay helper (P16-CONF-V1: offsets 242 & 342)
# ---------------------------------------------------------------------------


def replay_phase16_confirmatory_selection():
    """Opt-in full frozen P16-CONF-V1 confirmatory replay on fresh Populations C and D."""
    geo = GeographyService(bundles=(load_verified_bundle(BUNDLE_DIR),))
    pop_c, pop_d = build_phase16_populations(geo, c_seed_offset=242, d_seed_offset=342)
    return run_phase16_confirmatory_evaluation(pop_c, pop_d, enforce_support_gates=True)
