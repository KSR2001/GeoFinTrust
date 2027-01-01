"""Phase 11 permanent automated tests — Dataset release and quality review.

Covers:
1. Bit-for-bit regeneration determinism, double-entry EUR ledger reconciliation,
   quality/missingness distributions, and research-balanced vs documented-prevalence separation.
2. Chronological split integrity (train/validation/calibration/test + purge + embargo),
   zero customer identity overlap in customer holdouts, zero future information in training
   windows, and zero split incidents across partitions.
3. Multi-shard customer-disjoint scaling (composite tenant:subject identity), independent
   new-seed holdout generation, and full 1,000-customer / 90-day preset geometry (54/12/9/15 days).
4. Deterministic gzip-compressed JSONL disk partition writing, SHA-256 verification, tamper
   rejection, strict observable/ vs private_eval/ directory separation, and synthetic Data Card.
5. Truth isolation, FeatureConsumerBoundary rejection, budget enforcement without silent
   truncation, and static AST import guards.
"""

from __future__ import annotations

import ast
import json
from datetime import timedelta
from pathlib import Path

import pytest

from geofintrust.contracts import FeatureConsumerBoundary, TruthLeakageError
from geofintrust.datasets import (
    DATASET_CONTRACT_VERSION,
    SYNTHETIC_DATASET_NOTICE,
    DatasetReleaseConfig,
    render_dataset_card_markdown,
)
from geofintrust.datasets.release import (
    DatasetReleaseRun,
    build_dataset_release,
    verify_dataset_regeneration,
    verify_written_partitions,
)
from geofintrust.geography import GeographyService, load_verified_bundle
from geofintrust.simulation import SimulationBudgetExceededError

ROOT = Path(__file__).resolve().parents[1]
BUNDLE_DIR = ROOT / "data" / "reference" / "phase05_muenster_dortmund"


@pytest.fixture(scope="module")
def geo_service() -> GeographyService:
    return GeographyService(bundles=(load_verified_bundle(BUNDLE_DIR),))


@pytest.fixture(scope="module")
def compact_release(geo_service: GeographyService):
    cfg = DatasetReleaseConfig.from_preset("compact_ci")
    return build_dataset_release(geo_service, cfg, generation_commit="p11-test-commit")


# ---------------------------------------------------------------------------
# 1. Regeneration determinism, ledger reconciliation, quality & prevalence
# ---------------------------------------------------------------------------

def test_phase11_holdout_rejects_replaced_release_components(compact_release) -> None:
    pm = compact_release.private_manifest
    altered = pm.model_copy(update={"customer_holdout_subjects": ()})
    assert pm.customer_holdout_subjects
    for changes in (
        {"private_manifest": altered},
        {"event_partition_assignments": compact_release.event_partition_assignments[::-1]},
        {"later_outcomes": ()},
        {"research_balanced_events": ()},
    ):
        with pytest.raises(ValueError, match="Evaluation inputs"):
            compact_release.model_copy(update=changes).subject_holdout_indices()


def test_phase11_regeneration_ledger_reconciliation_and_quality_distributions(
    geo_service: GeographyService,
) -> None:
    cfg = DatasetReleaseConfig.from_preset("compact_ci")
    run, matched = verify_dataset_regeneration(
        geo_service, cfg, generation_commit="p11-repro-check"
    )
    assert matched is True
    m = run.manifest
    assert m.contract_version == DATASET_CONTRACT_VERSION
    assert m.synthetic_only is True
    assert m.source_classification == "synthetic"
    assert m.synthetic_notice == SYNTHETIC_DATASET_NOTICE

    # Double-entry EUR ledger checks pass cleanly
    lr = m.ledger_reconciliation
    assert lr.reconciled is True
    assert lr.shards_reconciled == 1
    assert lr.customer_accounts_count == cfg.total_customers
    assert lr.unbalanced_journals_count == 0
    assert lr.negative_customer_accounts_count == 0
    assert lr.orphan_reversals_count == 0
    assert lr.net_closing_balance_minor == 0
    assert "EUR" in lr.currencies_observed

    # Quality & missingness distributions
    qr = m.quality_report
    assert qr.total_observable_events == len(run.observable_events)
    assert qr.unique_event_keys == qr.total_observable_events
    assert qr.duplicate_or_conflicting_keys == 0
    assert qr.distinct_composite_subjects == cfg.total_customers
    assert qr.all_timestamps_utc_ordered is True
    assert qr.feature_boundary_passed is True
    assert qr.zero_truth_fields_in_observable is True
    assert qr.zero_leakage_tokens_in_observable is True
    assert qr.missingness.total_observations > 0
    assert qr.missingness.missing_coordinate_observations > 0
    assert qr.missingness.delayed_availability_events > 0
    assert qr.missingness.availability_lag_max_seconds >= qr.missingness.availability_lag_p95_seconds

    # Research-balanced (1:1 pairs) vs documented-prevalence evaluation set
    prev = m.prevalence
    assert prev.research_balanced_incident_episodes == prev.research_balanced_benign_episodes == 8
    assert prev.research_balanced_episode_prevalence == pytest.approx(0.5)
    assert prev.evaluation_total_events > prev.research_balanced_event_count
    assert 0.0 < prev.evaluation_event_prevalence < 0.25
    assert 0.0 < prev.evaluation_episode_prevalence < prev.research_balanced_episode_prevalence


# ---------------------------------------------------------------------------
# 2. Zero customer overlap, zero future info in train, purge & embargo
# ---------------------------------------------------------------------------

def _assert_subject_folds(release: DatasetReleaseRun) -> None:
    pm = release.private_manifest
    scenarios = set(pm.scenario_holdout_subjects)
    keys = [(ev.tenant_id, ev.subject_ref) for ev in release.observable_events]
    for by_region in (False, True):
        reserved = set(pm.unseen_region_subjects if by_region else pm.customer_holdout_subjects)
        excluded = reserved | scenarios
        train, held = release.subject_holdout_indices(by_region=by_region)
        assert train and held
        assert {keys[i] for i in train}.isdisjoint({keys[i] for i in held})
        for i in train:
            assert release.event_partition_assignments[i][3] == "train"
            assert ":".join(keys[i]) not in excluded
        for i in held:
            assert release.event_partition_assignments[i][3] != "purged"
            assert ":".join(keys[i]) in reserved


def test_phase11_zero_customer_overlap_zero_future_in_train_and_atomic_incidents(
    compact_release,
) -> None:
    m = compact_release.manifest
    splits = m.chronological_splits
    audit = m.leakage_audit

    assert audit.all_checks_passed is True
    assert audit.zero_customer_overlap_in_holdout is True
    assert audit.zero_future_events_in_train is True
    assert audit.zero_split_incidents_across_partitions is True
    assert audit.purge_window_respected is True
    assert audit.embargo_window_respected is True
    assert audit.zero_truth_in_observable is True

    # Independently verify every event assigned to "train" has occurred_at <= train_end AND available_at <= train_end
    part_by_key = {(t, s, eid): p for t, s, eid, p in compact_release.event_partition_assignments}
    train_count = 0
    for ev in compact_release.observable_events:
        p = part_by_key[(ev.tenant_id, ev.source, ev.event_id)]
        if p == "train":
            train_count += 1
            assert ev.occurred_at <= splits.train_end_utc
            assert ev.available_at <= splits.train_end_utc
        elif p == "validation":
            assert splits.validation_start_utc <= ev.occurred_at <= splits.validation_end_utc
            assert ev.available_at <= splits.validation_end_utc
        elif p == "calibration":
            assert splits.calibration_start_utc <= ev.occurred_at <= splits.calibration_end_utc
            assert ev.available_at <= splits.calibration_end_utc
        elif p == "test":
            assert splits.test_start_utc <= ev.occurred_at <= splits.test_end_utc
            assert ev.available_at <= splits.test_end_utc
    assert train_count > 0

    # Independently verify zero incident episodes split across partitions
    for inc in compact_release.incident_labels:
        parts = {
            part_by_key[(inc.tenant_id, ev.source, ev.event_id)]
            for ev in compact_release.observable_events
            if ev.tenant_id == inc.tenant_id and ev.event_id in inc.event_ids
        }
        assert len(parts) == 1

    cutoffs = {
        "train": splits.train_end_utc,
        "validation": splits.validation_end_utc,
        "calibration": splits.calibration_end_utc,
    }
    for label in compact_release.event_labels:
        part = part_by_key[label.tenant_id, label.source, label.event_id]
        if part in cutoffs:
            assert label.label_available_at <= cutoffs[part]
            assert label.effective_at + timedelta(hours=splits.label_embargo_hours) <= cutoffs[part]

    # Verify live assignments independently of the manifest's overlap counts.
    _assert_subject_folds(compact_release)

    # Separate measured subject-disjoint folds from the pending new-seed protocol.
    slices_by_name = {h.slice_name: h for h in m.holdout_slices}
    assert set(slices_by_name) == {
        "customer_disjoint_holdout",
        "unseen_region_holdout",
        "unseen_scenario_holdout",
        "new_seed_holdout",
    }
    assert slices_by_name["customer_disjoint_holdout"].subject_overlap_with_train == 0
    assert slices_by_name["unseen_scenario_holdout"].incident_episode_count >= 1
    assert slices_by_name["unseen_scenario_holdout"].subject_overlap_with_train == 0
    assert slices_by_name["unseen_region_holdout"].subject_overlap_with_train == 0
    assert slices_by_name["new_seed_holdout"].subject_overlap_with_train is None


# ---------------------------------------------------------------------------
# 3. Multi-shard customer-disjoint scaling, new-seed holdout & 1000c/90d preset
# ---------------------------------------------------------------------------

def test_phase11_multi_shard_scaling_new_seed_holdout_and_full_preset_geometry(
    geo_service: GeographyService,
) -> None:
    # Multi-shard release (2 shards x 8 customers = 16 distinct composite customers)
    cfg_2s = DatasetReleaseConfig(
        dataset_id="GFT-P11-2SHARD-16C-12D",
        preset="custom",
        num_shards=2,
        customers_per_shard=8,
        num_days=12,
        purge_window_hours=4,
        label_embargo_hours=24,
    )
    run_2s = build_dataset_release(geo_service, cfg_2s, generation_commit="p11-2shard")
    assert run_2s.manifest.ledger_reconciliation.reconciled is True
    assert run_2s.manifest.ledger_reconciliation.shards_reconciled == 2
    assert run_2s.manifest.quality_report.duplicate_or_conflicting_keys == 0
    assert run_2s.manifest.quality_report.distinct_composite_subjects == 16
    assert run_2s.manifest.leakage_audit.all_checks_passed is True
    _assert_subject_folds(run_2s)

    # Independent new-seed holdout replicate has disjoint event keys and distinct stream digest
    cfg_new_seed = cfg_2s.model_copy(update={"seed_offset": 100})
    run_new_seed = build_dataset_release(geo_service, cfg_new_seed, generation_commit="p11-2shard")
    assert "seed_offset" not in run_new_seed.manifest.model_dump()["config_summary"]
    assert run_new_seed.private_manifest.seed_offset == 100
    assert run_new_seed.manifest.observable_stream_sha256 != run_2s.manifest.observable_stream_sha256
    keys_a = {(e.tenant_id, e.source, e.event_id) for e in run_2s.observable_events}
    keys_b = {(e.tenant_id, e.source, e.event_id) for e in run_new_seed.observable_events}
    assert keys_a.isdisjoint(keys_b)

    # Full 1,000-customer / 90-day preset matches EVALUATION.md 54 / 12 / 9 / 15 day split geometry
    full_cfg = DatasetReleaseConfig.from_preset("full_1000c_90d")
    with pytest.raises(ValueError, match="Unknown release preset"):
        DatasetReleaseConfig.from_preset("invalid")  # type: ignore[arg-type]
    # R2c uses independent shards while preserving the overall release budget.
    assert DatasetReleaseConfig(num_shards=48, customers_per_shard=16).total_customers == 768
    with pytest.raises(ValueError):
        DatasetReleaseConfig(num_shards=49, customers_per_shard=16)
    with pytest.raises(ValueError, match="2,000"):
        DatasetReleaseConfig(num_shards=48, customers_per_shard=42)
    assert full_cfg.total_customers == 1_000
    assert full_cfg.num_shards == 10
    assert full_cfg.customers_per_shard == 100
    assert full_cfg.num_days == 90
    assert int(full_cfg.num_days * full_cfg.train_day_fraction) == 54
    assert int(full_cfg.num_days * full_cfg.validation_day_fraction) == 12
    assert int(full_cfg.num_days * full_cfg.calibration_day_fraction) == 9
    assert full_cfg.num_days - 54 - 12 - 9 == 15
    assert full_cfg.purge_window_hours == 24
    assert full_cfg.label_embargo_hours == 72


# ---------------------------------------------------------------------------
# 4. Deterministic compressed partitions, tamper rejection & Data Card
# ---------------------------------------------------------------------------

def test_phase11_disk_partitions_determinism_tamper_rejection_and_data_card(
    geo_service: GeographyService,
    tmp_path: Path,
) -> None:
    cfg = DatasetReleaseConfig.from_preset("compact_ci")
    dir_a = tmp_path / "release_a"
    dir_b = tmp_path / "release_b"

    run_a = build_dataset_release(
        geo_service, cfg, output_dir=dir_a, generation_commit="p11-disk-check"
    )
    run_b = build_dataset_release(
        geo_service, cfg, output_dir=dir_b, generation_commit="p11-disk-check"
    )

    assert len(run_a.manifest.observable_partitions) == 2
    assert len(run_a.private_manifest.private_partitions) == 3
    assert [p.sha256 for p in run_a.manifest.observable_partitions] == [
        p.sha256 for p in run_b.manifest.observable_partitions
    ]
    assert [p.sha256 for p in run_a.private_manifest.private_partitions] == [
        p.sha256 for p in run_b.private_manifest.private_partitions
    ]
    assert verify_written_partitions(dir_a, run_a.manifest) is True
    with pytest.raises(ValueError, match="fresh"):
        build_dataset_release(geo_service, cfg, output_dir=dir_a)
    assert verify_written_partitions(dir_a, run_a.manifest)

    # Observable directory contains zero private seed/truth/label filenames
    obs_names = {p.name for p in (dir_a / "observable").iterdir()}
    assert obs_names == {
        "evaluation_stream_part-0001.jsonl.gz",
        "research_balanced_part-0001.jsonl.gz",
        "manifest.json",
        "DATA_CARD.md",
    }

    with pytest.raises(ValueError, match="integrity"):
        verify_written_partitions(
            dir_a, run_a.manifest.model_copy(update={"observable_partitions": ()})
        )

    observable = dir_a / "observable"
    manifest_file = observable / "manifest.json"
    original_manifest = manifest_file.read_bytes()
    manifest_file.write_bytes(b'{"dataset_id":"SYNTHETIC-EXTRA",' + original_manifest[1:])
    assert json.loads(manifest_file.read_bytes()) == json.loads(original_manifest)
    with pytest.raises(ValueError, match="Written manifest"):
        verify_written_partitions(dir_a, run_a.manifest)
    manifest_file.write_bytes(original_manifest)
    extra = observable / "unexpected.jsonl.gz"
    extra.write_bytes(b"synthetic extra data")
    with pytest.raises(ValueError, match="directory contents"):
        verify_written_partitions(dir_a, run_a.manifest)
    extra.unlink()
    card = observable / "DATA_CARD.md"
    original_card = card.read_bytes()
    card.write_text("Wrong synthetic release", encoding="utf-8")
    with pytest.raises(ValueError, match="dataset card"):
        verify_written_partitions(dir_a, run_a.manifest)
    card.unlink()
    with pytest.raises(ValueError, match="directory contents"):
        verify_written_partitions(dir_a, run_a.manifest)
    card.symlink_to(dir_b / "observable" / "DATA_CARD.md")
    with pytest.raises(ValueError, match="regular observable"):
        verify_written_partitions(dir_a, run_a.manifest)
    card.unlink()
    card.write_bytes(original_card)
    assert verify_written_partitions(dir_a, run_a.manifest)

    # Tampering with a written partition is detected immediately
    tampered_path = dir_a / run_a.manifest.observable_partitions[0].relative_path
    orig_bytes = tampered_path.read_bytes()
    tampered_path.write_bytes(orig_bytes[:-1] + bytes([orig_bytes[-1] ^ 0xFF]))
    with pytest.raises(ValueError, match="SHA-256 checksum mismatch"):
        verify_written_partitions(dir_a, run_a.manifest)

    # Data Card clearly labels the dataset synthetic and includes all required sections
    card_text = render_dataset_card_markdown(run_a.manifest)
    assert "SYNTHETIC DATASET ONLY" in card_text
    assert run_a.manifest.dataset_id in card_text
    assert run_a.manifest.observable_stream_sha256 in card_text
    assert "Chronological feature cutoffs" in card_text
    assert "Ledger reconciliation" in card_text
    assert "Holdout slices" in card_text
    assert "PaySim" in card_text
    # Ensure written manifest JSON matches in-memory manifest
    loaded_manifest = json.loads((dir_a / "observable" / "manifest.json").read_text(encoding="utf-8"))
    assert loaded_manifest["manifest_sha256"] == run_a.manifest.manifest_sha256


# ---------------------------------------------------------------------------
# 5. Truth isolation, budget enforcement & static AST import guard
# ---------------------------------------------------------------------------

def test_phase11_truth_isolation_budget_enforcement_and_static_ast_guard(
    geo_service: GeographyService,
    compact_release,
) -> None:
    boundary = FeatureConsumerBoundary(
        tenant_id=compact_release.manifest.config_summary.base_tenant_id,
        decision_at=compact_release.manifest.chronological_splits.window_end_utc,
    )
    for forbidden in (compact_release, compact_release.private_manifest):
        with pytest.raises(TruthLeakageError):
            boundary.admit(forbidden)

    # Budget ceiling fails explicitly without silent event dropping
    tight_cfg = DatasetReleaseConfig.from_preset("compact_ci").model_copy(
        update={"max_total_events": 500}
    )
    with pytest.raises(SimulationBudgetExceededError):
        build_dataset_release(geo_service, tight_cfg, generation_commit="p11-budget")

    # Static AST guard: online/observable packages NEVER import datasets.release
    for pkg in (
        "contracts",
        "cases",
        "policies",
        "integrations",
        "operator_cli",
        "geography",
        "ledger_demo",
        "storage",
        "dashboard",
    ):
        pkg_dir = ROOT / "src" / "geofintrust" / pkg
        for py_file in sorted(pkg_dir.rglob("*.py")):
            tree = ast.parse(py_file.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        assert "datasets.release" not in alias.name
                elif isinstance(node, ast.ImportFrom):
                    mod = node.module or ""
                    assert "datasets.release" not in mod

    ds_init_tree = ast.parse(
        (ROOT / "src" / "geofintrust" / "datasets" / "__init__.py").read_text(encoding="utf-8")
    )
    for node in ast.walk(ds_init_tree):
        if isinstance(node, ast.ImportFrom):
            assert "datasets.release" not in (node.module or "")
        elif isinstance(node, ast.Import):
            for alias in node.names:
                assert "datasets.release" not in alias.name
    import geofintrust.datasets as ds_pkg

    for forbidden_name in ("build_dataset_release", "DatasetReleaseRun", "PrivateEvaluationManifest"):
        assert forbidden_name not in ds_pkg.__all__
