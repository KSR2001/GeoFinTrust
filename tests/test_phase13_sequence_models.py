"""Phase 13 permanent automated tests — Masked LSTM Autoencoder and causal TCN.

Covers:
1. Separable synthetic sequence sanity check: both MaskedLstmAutoencoder and CausalTcnClassifier
   exceed trivial baselines (PR-AUC >= 0.85, training loss decreases), CausalTcnClassifier
   satisfies strict future-perturbation invariance (max diff <= 1e-5), and non-pickle
   SafeModelArtifact roundtrip passes while 1-weight tampering is rejected.
2. Point-in-time sequence windowing T06 invariance: adding future events leaves earlier
   32-step sequence tensors and both neural models' scores unchanged.
3. End-to-end 3-seed CPU benchmark on Phase 11 synthetic release (compact_ci): profiles
   sequence lengths 32 vs 64, records losses, memory, latency, denominators, per-incident
   and per-subgroup metrics, reconciles 5 unique model IDs in ModelEvaluationRegister (T25),
   and renders the Phase 13 Model Card.
4. Truth isolation, FeatureConsumerBoundary rejection, and static AST guards (zero truth
   imports in observable modules, zero pickle/torch.load usage).
"""

from __future__ import annotations

import ast
from pathlib import Path

import numpy as np
import pytest
import torch

from geofintrust.benchmarks import (
    BenchmarkProtocolConfig,
    ModelEvaluationRegister,
)
from geofintrust.benchmarks.runner import run_phase12_benchmark
from geofintrust.contracts import FeatureConsumerBoundary, TruthLeakageError
from geofintrust.datasets import DatasetReleaseConfig
from geofintrust.datasets.release import build_dataset_release
from geofintrust.features import PointInTimeFeatureExtractor
from geofintrust.geography import GeographyService, load_verified_bundle
from geofintrust.models import (
    CAUSAL_TCN_MODEL_ID,
    LSTM_AE_MODEL_ID,
    SEQUENCE_SCHEMA_VERSION,
    STEP_INPUT_DIM,
    CausalTcnClassifier,
    MaskedLstmAutoencoder,
    SequenceModelConfig,
    SequenceWindowBuilder,
    render_phase13_model_card_markdown,
)
from geofintrust.models.training import run_phase13_benchmark, run_phase13_sanity_check

ROOT = Path(__file__).resolve().parents[1]
BUNDLE_DIR = ROOT / "data" / "reference" / "phase05_muenster_dortmund"


@pytest.fixture(scope="module")
def geo_service() -> GeographyService:
    return GeographyService(bundles=(load_verified_bundle(BUNDLE_DIR),))


@pytest.fixture(scope="module")
def compact_release(geo_service: GeographyService):
    cfg = DatasetReleaseConfig.from_preset("compact_ci")
    return build_dataset_release(geo_service, cfg, generation_commit="p13-test-commit")


# ---------------------------------------------------------------------------
# 1. Separable sanity check, causal invariance, and safe weight roundtrip
# ---------------------------------------------------------------------------

def test_phase13_sanity_check_causality_and_safe_artifact_integrity() -> None:
    cfg = SequenceModelConfig(
        sequence_length=24,
        lstm_hidden_dim=24,
        lstm_latent_dim=8,
        tcn_channels=24,
        tcn_dilations=(1, 2, 4),
    )
    res = run_phase13_sanity_check(cfg)
    assert res.all_passed is True
    assert res.lstm_passed is True
    assert res.tcn_passed is True
    assert res.lstm_final_loss < res.lstm_initial_loss
    assert res.tcn_final_loss < res.tcn_initial_loss
    assert res.lstm_eval_pr_auc >= 0.85
    assert res.tcn_eval_pr_auc >= 0.85
    assert res.tcn_multilabel_mean_pr_auc >= 0.70
    assert res.tcn_causal_invariance_max_diff <= 1e-5
    assert res.safe_artifact_roundtrip_verified is True
    assert res.tampered_artifact_rejected is True


# ---------------------------------------------------------------------------
# 2. Sequence window T06 future-invariance
# ---------------------------------------------------------------------------

def test_phase13_sequence_windows_t06_future_invariance(compact_release) -> None:
    events = compact_release.observable_events
    tenant_id = events[0].tenant_id
    avail_ordered = sorted(
        events,
        key=lambda e: (e.available_at, e.occurred_at, e.received_at, e.source, e.event_id),
    )
    cutoff = len(avail_ordered) // 2
    prefix_events = avail_ordered[:cutoff]

    extractor = PointInTimeFeatureExtractor()
    prefix_vecs = extractor.extract_offline_batch(prefix_events, tenant_id=tenant_id)
    full_vecs = extractor.extract_offline_batch(avail_ordered, tenant_id=tenant_id)

    builder = SequenceWindowBuilder(sequence_length=32)
    builder.fit_scaler(prefix_vecs)

    sample_keys = [(v.tenant_id, v.source, v.event_id) for v in prefix_vecs[-25:]]
    b_prefix = builder.build_windows(prefix_vecs, sample_keys)
    b_full = builder.build_windows(full_vecs, sample_keys)

    assert b_prefix.inputs.shape == (len(sample_keys), 32, STEP_INPUT_DIM)
    assert np.array_equal(b_prefix.inputs, b_full.inputs)
    assert np.array_equal(b_prefix.cont_masks, b_full.cont_masks)
    assert np.array_equal(b_prefix.bin_masks, b_full.bin_masks)
    assert np.array_equal(b_prefix.valid_steps, b_full.valid_steps)

    torch.manual_seed(13)
    lstm = MaskedLstmAutoencoder(hidden_dim=16, latent_dim=8).eval()
    tcn = CausalTcnClassifier(channels=16, dilations=(1, 2, 4)).eval()
    with torch.no_grad():
        l1 = lstm.masked_reconstruction_loss_per_sample(
            torch.from_numpy(b_prefix.inputs),
            torch.from_numpy(b_prefix.cont_targets),
            torch.from_numpy(b_prefix.cont_masks),
            torch.from_numpy(b_prefix.bin_targets),
            torch.from_numpy(b_prefix.bin_masks),
            torch.from_numpy(b_prefix.valid_steps),
        )
        l2 = lstm.masked_reconstruction_loss_per_sample(
            torch.from_numpy(b_full.inputs),
            torch.from_numpy(b_full.cont_targets),
            torch.from_numpy(b_full.cont_masks),
            torch.from_numpy(b_full.bin_targets),
            torch.from_numpy(b_full.bin_masks),
            torch.from_numpy(b_full.valid_steps),
        )
        assert torch.allclose(l1, l2, atol=1e-6)
        t1 = tcn(torch.from_numpy(b_prefix.inputs))
        t2 = tcn(torch.from_numpy(b_full.inputs))
        assert torch.allclose(t1, t2, atol=1e-6)


# ---------------------------------------------------------------------------
# 3. End-to-end 3-seed CPU benchmark, profiling, T25 reconciliation & card
# ---------------------------------------------------------------------------

def test_phase13_three_seed_benchmark_profile_and_register(compact_release) -> None:
    cfg = SequenceModelConfig(
        sequence_length=32,
        batch_size=32,
        lstm_hidden_dim=16,
        lstm_latent_dim=8,
        lstm_epochs=3,
        tcn_channels=16,
        tcn_dilations=(1, 2, 4),
        tcn_epochs=3,
        seeds=(1301, 1302, 1303),
    )
    proto = BenchmarkProtocolConfig(bootstrap_replicates=20)
    p13 = run_phase13_benchmark(compact_release, cfg, proto, profile_lengths=(32, 64))

    assert p13.sequence_schema_version == SEQUENCE_SCHEMA_VERSION
    assert p13.sanity_check.all_passed is True
    assert [p.sequence_length for p in p13.length_profiles] == [32, 64]
    assert all(p.process_peak_rss_mib > 0.0 for p in p13.length_profiles)

    assert p13.lstm_summary.model_id == LSTM_AE_MODEL_ID
    assert p13.tcn_summary.model_id == CAUSAL_TCN_MODEL_ID
    assert len(p13.lstm_summary.seed_runs) == 3
    assert len(p13.tcn_summary.seed_runs) == 3
    assert p13.lstm_summary.score_semantics == "unsupervised_anomaly"
    assert p13.tcn_summary.score_semantics == "uncalibrated_probability"

    for run in p13.lstm_summary.seed_runs:
        assert run.non_train_eval_metrics.brier_score is None
        assert run.fit_wall_seconds >= 0.0
        assert run.median_inference_microseconds_per_event > 0.0
    for run in p13.tcn_summary.seed_runs:
        assert run.non_train_eval_metrics.brier_score is not None
        assert len(run.per_threat_pr_auc) == 6

    # Reconcile Phase 12 (3 baselines) + Phase 13 (2 neural models) = 5 unique model IDs (T25)
    p12 = run_phase12_benchmark(compact_release, proto)
    combined_reg = ModelEvaluationRegister(
        protocol_id=proto.protocol_id,
        dataset_id=p13.dataset_id,
        entries=p12.evaluation_register.entries + p13.register_entries,
    )
    assert len(combined_reg.entries) == 5

    card_md = render_phase13_model_card_markdown(
        dataset_id=p13.dataset_id,
        dataset_manifest_sha256=p13.dataset_manifest_sha256,
        protocol_id=proto.protocol_id,
        config=cfg,
        sanity=p13.sanity_check,
        lstm_summary=p13.lstm_summary,
        tcn_summary=p13.tcn_summary,
        length_profiles=p13.length_profiles,
    )
    assert "# Neural sequence model card (Phase 13)" in card_md
    assert LSTM_AE_MODEL_ID in card_md
    assert CAUSAL_TCN_MODEL_ID in card_md


# ---------------------------------------------------------------------------
# 4. Truth isolation, FeatureConsumerBoundary & static AST security guards
# ---------------------------------------------------------------------------

def test_phase13_boundary_rejection_and_static_ast_guards(compact_release) -> None:
    cfg = SequenceModelConfig(
        sequence_length=16,
        lstm_hidden_dim=16,
        lstm_latent_dim=8,
        lstm_epochs=2,
        tcn_channels=16,
        tcn_dilations=(1, 2),
        tcn_epochs=2,
        seeds=(1301,),
    )
    proto = BenchmarkProtocolConfig(bootstrap_replicates=20)
    p13 = run_phase13_benchmark(compact_release, cfg, proto, profile_lengths=(16,))

    boundary = FeatureConsumerBoundary(
        tenant_id="SIM-BANK-01",
        decision_at=compact_release.manifest.chronological_splits.window_end_utc,
    )
    with pytest.raises(TruthLeakageError):
        boundary.admit(p13)

    # Static AST guard: observable modules never import training/runner/truth, and models never use pickle/torch.load
    forbidden_imports = (
        "geofintrust.models.training",
        "geofintrust.benchmarks.runner",
        "geofintrust.datasets.release",
        "geofintrust.simulation.truth",
        "geofintrust.simulation.incidents",
        "geofintrust.storage.truth_store",
        "pickle",
    )
    observable_files = [
        ROOT / "src" / "geofintrust" / "models" / "__init__.py",
        ROOT / "src" / "geofintrust" / "models" / "contracts.py",
        ROOT / "src" / "geofintrust" / "models" / "sequences.py",
        ROOT / "src" / "geofintrust" / "models" / "neural.py",
    ]
    for d_name in ("features", "dashboard", "contracts", "policies", "cases"):
        observable_files.extend(sorted((ROOT / "src" / "geofintrust" / d_name).rglob("*.py")))

    for path in observable_files:
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert not alias.name.startswith(forbidden_imports), (
                        f"Forbidden import {alias.name} in {path.relative_to(ROOT)}"
                    )
            elif isinstance(node, ast.ImportFrom) and node.module:
                assert not node.module.startswith(forbidden_imports), (
                    f"Forbidden import {node.module} in {path.relative_to(ROOT)}"
                )

    # Ensure zero torch.load or pickle anywhere in src/geofintrust/models/
    for path in sorted((ROOT / "src" / "geofintrust" / "models").rglob("*.py")):
        src_text = path.read_text(encoding="utf-8")
        assert "torch.load(" not in src_text, f"Forbidden torch.load in {path.relative_to(ROOT)}"
        assert "import pickle" not in src_text, f"Forbidden pickle in {path.relative_to(ROOT)}"

def test_phase13_prefix_is_independent_of_future_channels_and_artifact_metadata() -> None:
    from geofintrust.models.neural import (
        export_safe_model_artifact,
        load_safe_model_artifact,
    )
    from geofintrust.models.sequences import NUM_CONTINUOUS

    torch.manual_seed(101)
    model = CausalTcnClassifier(channels=16, dilations=(1, 2, 4)).eval()
    x = torch.randn(3, 24, STEP_INPUT_DIM)
    altered = x.clone()
    altered[:, 12:, 0] += 10.0
    with torch.no_grad():
        torch.testing.assert_close(
            model.forward_sequence_logits(x)[:, :12],
            model.forward_sequence_logits(altered)[:, :12],
            atol=1e-6,
            rtol=0.0,
        )
    artifact = export_safe_model_artifact(
        model, model_id=CAUSAL_TCN_MODEL_ID, sequence_length=24, selected_threshold=0.5,
        scaler_means=(0.0,) * NUM_CONTINUOUS, scaler_stds=(1.0,) * NUM_CONTINUOUS,
        architecture_params={"channels": 16},
    )
    restored = type(artifact).model_validate_json(artifact.model_dump_json())
    load_safe_model_artifact(model, restored)
    incompatible = CausalTcnClassifier(channels=16, dilations=(1, 3, 5))
    with pytest.raises(ValueError, match="dilation"):
        load_safe_model_artifact(incompatible, restored)
    for change in ({"selected_threshold": 0.8}, {"architecture_params": {"channels": 32}}):
        with pytest.raises(ValueError, match="integrity"):
            load_safe_model_artifact(model, artifact.model_copy(update=change))


def test_phase13_regional_refit_and_frozen_external_scoring(compact_release, geo_service) -> None:
    config = SequenceModelConfig(lstm_epochs=2, tcn_epochs=2, seeds=(1301,))
    proto = BenchmarkProtocolConfig(bootstrap_replicates=20)
    other = build_dataset_release(
        geo_service,
        DatasetReleaseConfig(
            dataset_id="GFT-SEQ-TRANSFER", base_tenant_id="SIM-SEQ-TRANSFER", seed_offset=100
        ),
    )
    swapped = other.model_copy(update={"private_manifest": compact_release.private_manifest})
    with pytest.raises(ValueError, match="Evaluation inputs"):
        run_phase13_benchmark(compact_release, config, proto, new_population=swapped)
    changed = compact_release.model_copy(update={"event_labels": other.event_labels})
    with pytest.raises(ValueError, match="Evaluation inputs"):
        run_phase13_benchmark(changed, config, proto)
    fit = run_phase13_benchmark(compact_release, config, proto, by_region=True)
    scored = run_phase13_benchmark(compact_release, config, proto, by_region=True, new_population=other)
    assert scored.by_region and scored.transfer_dataset_id == other.manifest.dataset_id
    _, reserved = compact_release.subject_holdout_indices(by_region=True)
    for primary, transfer in (
        (fit.lstm_summary, scored.lstm_summary),
        (fit.tcn_summary, scored.tcn_summary),
    ):
        before, after = primary.seed_runs[0], transfer.seed_runs[0]
        assert before.artifact_sha256 == after.artifact_sha256
        assert before.selected_threshold == after.selected_threshold
        assert before.test_metrics == after.test_metrics
        assert before.non_train_eval_metrics == after.non_train_eval_metrics
        assert after.customer_disjoint_metrics is None
        assert after.unseen_region_metrics.total_events == len(reserved)
        assert after.new_seed_metrics.total_events == other.manifest.chronological_splits.partition_event_counts["test"]


def test_phase13_unusable_configurations_fail_before_training() -> None:
    for override in ({"seeds": ()}, {"seeds": (-1,)}, {"tcn_dilations": ()}):
        with pytest.raises(ValueError):
            SequenceModelConfig.model_validate(override)
    with pytest.raises(ValueError, match="Sequence length"):
        SequenceWindowBuilder(sequence_length=0)


def replay_supported_comparison():
    """Opt-in synthetic R2c replay. Return aggregate-only records for both research phases."""
    geo = GeographyService(bundles=(load_verified_bundle(BUNDLE_DIR),))

    def release(arm, offset):
        cfg = DatasetReleaseConfig(
            preset="custom",
            dataset_id=f"GFT-R2-{arm}",
            base_tenant_id=f"SIM-R2-{arm}",
            num_shards=48,
            customers_per_shard=16,
            num_days=15,
            replicates_per_pair=1,
            train_day_fraction=8 / 15,
            validation_day_fraction=3 / 15,
            calibration_day_fraction=1 / 15,
            purge_window_hours=6,
            label_embargo_hours=24,
            seed_offset=offset,
            max_total_events=70_000,
        )
        result = build_dataset_release(geo, cfg)
        assert result.manifest.ledger_reconciliation.reconciled
        assert result.manifest.leakage_audit.all_checks_passed
        return result

    a, b = release("A", 42), release("B", 142)
    arms = (("A-customer", a, False, b), ("A-region", a, True, None), ("B-customer", b, False, None))
    for name, run, region, _ in arms:
        manifest = run.private_manifest
        reserved = set(manifest.unseen_region_subjects if region else manifest.customer_holdout_subjects)
        scenarios = set(manifest.scenario_holdout_subjects)
        positive = {
            (label.tenant_id, label.source, label.event_id): label.catalogue_entry_id
            for label in run.event_labels if label.provenance.pair_role == "incident"
        }
        gates = {"validation": [], "test": [], "reserved": []}
        if run is b:
            gates["transfer"] = []
        for event, assignment in zip(run.observable_events, run.event_partition_assignments, strict=True):
            part = assignment[3]
            if part == "purged":
                continue
            subject = f"{event.tenant_id}:{event.subject_ref}"
            row = (subject, positive.get(assignment[:3]))
            if subject in reserved:
                gates["reserved"].append(row)
            elif subject not in scenarios and part in ("validation", "test"):
                gates[part].append(row)
            if run is b and part == "test":
                gates["transfer"].append(row)
        for group, rows in gates.items():
            n_subjects = len({s for s, episode in rows if episode})
            n_episodes = len({(s.split(":")[0], episode) for s, episode in rows if episode})
            negatives = sum(ep is None for _, ep in rows)
            if n_subjects < 5 or n_episodes < 8 or negatives < 100:
                raise ValueError(f"Insufficient support in {name} {group}")

    def metrics(record):
        return record.model_dump(mode="json", include={
            "fit_wall_seconds", "initial_train_loss", "final_train_loss", "final_validation_loss",
            "process_peak_rss_mib", "median_inference_microseconds_per_event", "selected_threshold",
            "validation_metrics", "test_metrics", "customer_disjoint_metrics", "unseen_region_metrics",
            "new_seed_metrics", "unseen_scenario_metrics", "per_incident_family", "subgroups",
        }, exclude_none=True)

    for name, run, region, transfer in arms:
        baseline = run_phase12_benchmark(run, by_region=region, new_population=transfer)
        for model in baseline.baselines:
            yield name, model.model_id, metrics(model)
        neural = run_phase13_benchmark(run, by_region=region, new_population=transfer)
        yield name, "profiles", [p.model_dump() for p in neural.length_profiles]
        for group in (neural.lstm_summary, neural.tcn_summary):
            for index, fit in enumerate(group.seed_runs, 1):
                yield name, group.model_id, {
                    "run": index,
                    "representative": fit.seed == group.representative_seed,
                    **metrics(fit),
                }
