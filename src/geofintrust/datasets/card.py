"""Observable-safe Markdown Data Card generator for Phase 11 synthetic dataset releases."""

from __future__ import annotations

from geofintrust.datasets.models import DatasetReleaseManifest


def render_dataset_card_markdown(manifest: DatasetReleaseManifest) -> str:
    """Render a reviewed, anonymous Data Card labelling the dataset explicitly synthetic."""
    cfg = manifest.config_summary
    splits = manifest.chronological_splits
    prev = manifest.prevalence
    ledger = manifest.ledger_reconciliation
    qual = manifest.quality_report
    miss = qual.missingness
    leak = manifest.leakage_audit

    holdout_rows = "\n".join(
        f"| `{h.slice_name}` | {h.subject_count} | {h.event_count} | "
        f"{h.incident_episode_count} | {h.benign_episode_count} | {h.subject_overlap_with_train if h.subject_overlap_with_train is not None else "unmeasured"} | {h.description} |"
        for h in manifest.holdout_slices
    )
    type_rows = "\n".join(
        f"| `{k}` | {v} |" for k, v in sorted(qual.counts_by_type.items())
    )
    source_rows = "\n".join(
        f"| `{k}` | {v} |" for k, v in sorted(qual.counts_by_source.items())
    )
    part_rows = (
        "\n".join(
            f"| `{p.relative_path}` | `{p.partition_kind}` | {p.record_count} | `{p.sha256}` |"
            for p in manifest.observable_partitions
        )
        if manifest.observable_partitions
        else "| `(in-memory verification)` | `observable_evaluation_stream` | "
        f"{qual.total_observable_events} | `{manifest.observable_stream_sha256}` |"
    )
    attr_bullets = "\n".join(f"- {a}" for a in manifest.rights_and_attributions)

    return f"""# Synthetic Dataset Data Card — `{manifest.dataset_id}` (`v{manifest.dataset_version}`)

> **SYNTHETIC DATA NOTICE:** {manifest.synthetic_notice}

## Dataset identity and provenance

| Field | Value |
|---|---|
| Dataset ID | `{manifest.dataset_id}` |
| Dataset version | `{manifest.dataset_version}` |
| Contract / Schema version | `{manifest.contract_version}` / v`{manifest.schema_version}` |
| Source classification | `{manifest.source_classification}` (`synthetic_only = {manifest.synthetic_only}`) |
| Synthetic generator revision | `{manifest.generation_commit}` |
| Regional geography dataset | `{manifest.geography_dataset_version_id}` |
| Scale profile | `{cfg.preset}` (`{cfg.total_customers}` synthetic customers across `{cfg.num_shards}` shard(s), `{cfg.num_days}` local days in `{cfg.local_timezone}`) |
| Observable evaluation stream SHA-256 | `{manifest.observable_stream_sha256}` |
| Research-balanced scenario SHA-256 | `{manifest.research_balanced_sha256}` |
| Manifest SHA-256 | `{manifest.manifest_sha256}` |

## Research-balanced scenario set versus documented-prevalence evaluation set

| View | Metric | Measured value |
|---|---|---|
| Research-balanced scenario set | Controlled incident episodes / benign lookalike episodes | `{prev.research_balanced_incident_episodes}` / `{prev.research_balanced_benign_episodes}` (episode prevalence `{prev.research_balanced_episode_prevalence:.4f}`) |
| Research-balanced scenario set | Total observable v1 events | `{prev.research_balanced_event_count}` |
| Documented-prevalence evaluation set | Incident events / total observable events | `{prev.evaluation_incident_events}` / `{prev.evaluation_total_events}` (event prevalence `{prev.evaluation_event_prevalence:.6f}`) |
| Documented-prevalence evaluation set | Incident episodes / total sessions & episodes | `{prev.evaluation_incident_episodes}` / `{prev.evaluation_total_sessions_and_episodes}` (episode prevalence `{prev.evaluation_episode_prevalence:.6f}`) |

Note: {prev.prevalence_note}

## Chronological feature cutoffs, purge gaps and embargo

| Partition | Window (UTC) | Days | Observable events | Incident episodes |
|---|---|---:|---:|---:|
| `train` | `{splits.window_start_utc.isoformat()}` → `{splits.train_end_utc.isoformat()}` | {splits.train_days} | {splits.partition_event_counts.get("train", 0)} | {splits.partition_incident_episode_counts.get("train", 0)} |
| `validation` | `{splits.validation_start_utc.isoformat()}` → `{splits.validation_end_utc.isoformat()}` | {splits.validation_days} | {splits.partition_event_counts.get("validation", 0)} | {splits.partition_incident_episode_counts.get("validation", 0)} |
| `calibration` | `{splits.calibration_start_utc.isoformat()}` → `{splits.calibration_end_utc.isoformat()}` | {splits.calibration_days} | {splits.partition_event_counts.get("calibration", 0)} | {splits.partition_incident_episode_counts.get("calibration", 0)} |
| `test` | `{splits.test_start_utc.isoformat()}` → `{splits.test_end_utc.isoformat()}` | {splits.test_days} | {splits.partition_event_counts.get("test", 0)} | {splits.partition_incident_episode_counts.get("test", 0)} |
| `purged` | Inter-partition `{splits.purge_window_hours}h` purge buffers + boundary-straddling episodes | — | {splits.partition_event_counts.get("purged", 0)} | {splits.partition_incident_episode_counts.get("purged", 0)} |

Label embargo window: `{splits.label_embargo_hours}h` after the last available episode event, with adjudication required by each development cutoff. Test labels are retrospective only. Late retrospective outcomes arriving after a cutoff are strictly excluded from earlier training windows.

## Holdout slices

Customer and geographic experiments require separate fits. Compute row assignments with
`subject_holdout_indices` on the evaluation-only run. The scenario protocol reserves the full
history of each participant. A new-seed slice requires another generation run. A placeholder
with zero rows supplies no measured overlap or model performance.

| Slice | Subjects | Events | Incident episodes | Benign episodes | Train overlap | Description |
|---|---:|---:|---:|---:|---:|---|
{holdout_rows}

## Ledger reconciliation

| Check | Measured value |
|---|---|
| Reconciled | `{ledger.reconciled}` |
| Shards / customer accounts | `{ledger.shards_reconciled}` / `{ledger.customer_accounts_count}` |
| Receipts / total journals | `{ledger.receipts_count}` / `{ledger.journals_count}` (`{ledger.settled_journals_count}` settled, `{ledger.reversed_journals_count}` reversed) |
| Unbalanced journals | `{ledger.unbalanced_journals_count}` |
| Negative customer accounts | `{ledger.negative_customer_accounts_count}` |
| Orphan reversals | `{ledger.orphan_reversals_count}` |
| Net closing balance (minor units) | `{ledger.net_closing_balance_minor}` (`{", ".join(ledger.currencies_observed)}`) |

## Quality, missingness and leakage audit

| Check | Measured value |
|---|---|
| Total observable events / unique keys | `{qual.total_observable_events}` / `{qual.unique_event_keys}` (duplicates/conflicts: `{qual.duplicate_or_conflicting_keys}`) |
| Missing coordinate observations | `{miss.missing_coordinate_observations}` / `{miss.total_observations}` (`{miss.missing_coordinate_rate:.4f}`) |
| Missing device observations | `{miss.missing_device_observations}` / `{miss.total_observations}` (`{miss.missing_device_rate:.4f}`) |
| Delayed availability events | `{miss.delayed_availability_events}` / `{qual.total_observable_events}` (`{miss.delayed_availability_rate:.4f}`; p50 `{miss.availability_lag_p50_seconds}s`, p95 `{miss.availability_lag_p95_seconds}s`, max `{miss.availability_lag_max_seconds}s`) |
| `FeatureConsumerBoundary` admitted 100% | `{qual.feature_boundary_passed}` |
| Zero truth fields / zero leakage tokens | `{qual.zero_truth_fields_in_observable}` / `{qual.zero_leakage_tokens_in_observable}` |
| Zero customer overlap in customer holdout | `{leak.zero_customer_overlap_in_holdout}` |
| Zero future events in training window | `{leak.zero_future_events_in_train}` |
| Zero split incidents across partitions | `{leak.zero_split_incidents_across_partitions}` |
| Purge & embargo respected | `{leak.purge_window_respected}` / `{leak.embargo_window_respected}` (purged boundary events: `{leak.purged_boundary_event_count}`, embargoed train outcomes: `{leak.embargoed_train_outcome_count}`) |

### Event counts by type

| Event type | Count |
|---|---:|
{type_rows}

### Event counts by source

| Source | Count |
|---|---:|
{source_rows}

## Observable partitions

| Relative path | Kind | Records | SHA-256 |
|---|---|---:|---|
{part_rows}

## Public dataset separation, rights and limitations

- **Public datasets:** {manifest.public_dataset_separation_note}
- **Truth isolation:** Evaluation labels, private seeds, scenario names, exact truth coordinates, and retrospective outcomes stay strictly in evaluation-only storage (`_evaluation_only = True` / `private_eval/` outside Git) and are never included in observable feature partitions.
- **Rights and regional geography attribution:**
{attr_bullets}
- **Limitations:** All customer identities, accounts, EUR balances, movement trajectories, observation noise parameters, and incident episodes are synthetic engineering fixtures. Metrics measured on this dataset cannot establish real-world fraud detection performance, regulatory compliance, or institutional production readiness.
"""
