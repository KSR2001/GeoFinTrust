"""Versioned v1 Phase 11 synthetic dataset release, split, quality and reconciliation contracts.

SECURITY & RESEARCH BOUNDARY:
- All models in this module are observable-safe release metadata (zero private seeds,
  zero exact simulator truth coordinates, zero secrets, zero host inventory).
- Private evaluation manifests and truth partitions live exclusively in
  ``geofintrust.datasets.release`` with ``_evaluation_only = True``.
"""

from __future__ import annotations

from datetime import date
from typing import Annotated, Any, Literal

from pydantic import BeforeValidator, Field, model_validator

from geofintrust.contracts.common import (
    SCHEMA_VERSION_V1,
    ContractModel,
    ImmutableStrTuple,
    TenantId,
    UtcInstant,
    assert_no_secret_fields,
)
from geofintrust.simulation.config import (
    DEFAULT_LOCAL_TIMEZONE,
    DEFAULT_START_LOCAL_DATE,
)

DATASET_CONTRACT_VERSION = "ds-1.0"
DATASET_GENERATOR_REVISION = "11.1"
SYNTHETIC_DATASET_NOTICE = (
    "SYNTHETIC DATASET ONLY — Generated deterministically from GeoFinTrust Phases 05-11 "
    "with licensed public regional geography; contains zero real customer records, zero real "
    "bank accounts, and establishes no empirical institutional detection performance."
)


def _to_tuple(value: Any) -> Any:
    if isinstance(value, (list, tuple)):
        return tuple(value)
    return value


Sha256Hex = Annotated[str, Field(min_length=64, max_length=64, pattern=r"^[0-9a-f]{64}$")]
DatasetScalePreset = Literal["compact_ci", "dev_baseline", "full_1000c_90d", "custom"]
ChronologicalPartition = Literal["train", "validation", "calibration", "test", "purged"]


class DatasetReleaseConfig(ContractModel):
    """Bounded CPU-first configuration for deterministic Phase 11 synthetic dataset releases."""

    contract_version: Literal["ds-1.0"] = DATASET_CONTRACT_VERSION
    dataset_id: str = Field(
        default="GFT-SYNTH-P11-V1",
        min_length=3,
        max_length=64,
        pattern=r"^[A-Z0-9][A-Z0-9._-]*$",
    )
    dataset_version: str = Field(
        default="1.0.0",
        min_length=3,
        max_length=32,
        pattern=r"^[0-9]+\.[0-9]+\.[0-9]+(?:-[a-z0-9.]+)?$",
    )
    preset: DatasetScalePreset = "compact_ci"
    base_tenant_id: TenantId = "SIM-BANK-01"
    local_timezone: str = Field(default=DEFAULT_LOCAL_TIMEZONE, min_length=3, max_length=64)
    start_local_date: date = DEFAULT_START_LOCAL_DATE
    num_shards: int = Field(default=1, ge=1, le=48)
    customers_per_shard: int = Field(default=18, ge=6, le=500)
    num_days: int = Field(default=15, ge=10, le=180)
    replicates_per_pair: int = Field(default=1, ge=1, le=10)
    include_unseen_holdout_scenarios: bool = True
    seed_offset: int = Field(default=0, ge=0, le=1_000_000, exclude=True)
    customer_holdout_fraction: float = Field(default=0.20, ge=0.05, le=0.40)
    unseen_region_municipalities: ImmutableStrTuple = ("Dortmund",)
    train_day_fraction: float = Field(default=0.60, ge=0.40, le=0.75)
    validation_day_fraction: float = Field(default=0.1334, ge=0.05, le=0.25)
    calibration_day_fraction: float = Field(default=0.10, ge=0.05, le=0.20)
    purge_window_hours: int = Field(default=6, ge=1, le=72)
    label_embargo_hours: int = Field(default=24, ge=1, le=168)
    max_total_events: int = Field(default=750_000, ge=500, le=2_000_000)

    @model_validator(mode="after")
    def _check_fractions(self) -> DatasetReleaseConfig:
        total_pre_test = (
            self.train_day_fraction + self.validation_day_fraction + self.calibration_day_fraction
        )
        if total_pre_test >= 0.95:
            raise ValueError("Chronological split fractions must leave positive test window")
        if self.num_shards * self.customers_per_shard > 2_000:
            raise ValueError("Total synthetic customers exceed bounded Phase 11 CPU ceiling (2,000)")
        return self

    @property
    def total_customers(self) -> int:
        return self.num_shards * self.customers_per_shard

    @classmethod
    def from_preset(
        cls,
        preset: Literal["compact_ci", "dev_baseline", "full_1000c_90d"],
        *,
        dataset_id: str | None = None,
        seed_offset: int = 0,
    ) -> DatasetReleaseConfig:
        if preset == "compact_ci":
            return cls(
                dataset_id=dataset_id or "GFT-SYNTH-P11-CI-18C-15D",
                preset="compact_ci",
                num_shards=1,
                customers_per_shard=18,
                num_days=15,
                replicates_per_pair=1,
                purge_window_hours=4,
                label_embargo_hours=24,
                seed_offset=seed_offset,
            )
        if preset == "dev_baseline":
            return cls(
                dataset_id=dataset_id or "GFT-SYNTH-P11-DEV-100C-30D",
                preset="dev_baseline",
                num_shards=1,
                customers_per_shard=100,
                num_days=30,
                replicates_per_pair=2,
                purge_window_hours=12,
                label_embargo_hours=48,
                seed_offset=seed_offset,
            )
        if preset != "full_1000c_90d":
            raise ValueError("Unknown release preset")
        return cls(
            dataset_id=dataset_id or "GFT-SYNTH-P11-FULL-1000C-90D",
            preset="full_1000c_90d",
            num_shards=10,
            customers_per_shard=100,
            num_days=90,
            replicates_per_pair=3,
            purge_window_hours=24,
            label_embargo_hours=72,
            seed_offset=seed_offset,
        )


class ChronologicalSplitSpec(ContractModel):
    """Exact UTC feature cutoffs, purge gaps and embargo windows for chronological splits."""

    window_start_utc: UtcInstant
    window_end_utc: UtcInstant
    train_end_utc: UtcInstant
    validation_start_utc: UtcInstant
    validation_end_utc: UtcInstant
    calibration_start_utc: UtcInstant
    calibration_end_utc: UtcInstant
    test_start_utc: UtcInstant
    test_end_utc: UtcInstant
    purge_window_hours: int = Field(ge=1)
    label_embargo_hours: int = Field(ge=1)
    train_days: int = Field(ge=1)
    validation_days: int = Field(ge=1)
    calibration_days: int = Field(ge=1)
    test_days: int = Field(ge=1)
    partition_event_counts: dict[str, int]
    partition_incident_episode_counts: dict[str, int]

    @model_validator(mode="after")
    def _check_order(self) -> ChronologicalSplitSpec:
        if not (
            self.window_start_utc
            < self.train_end_utc
            < self.validation_start_utc
            < self.validation_end_utc
            < self.calibration_start_utc
            < self.calibration_end_utc
            < self.test_start_utc
            < self.test_end_utc
            <= self.window_end_utc
        ):
            raise ValueError("Chronological split boundaries and purge gaps must be strictly ordered")
        return self


class HoldoutSliceSummary(ContractModel):
    """Observable-safe summary of one independent evaluation holdout slice."""

    slice_name: Literal[
        "customer_disjoint_holdout",
        "unseen_region_holdout",
        "unseen_scenario_holdout",
        "new_seed_holdout",
    ]
    description: str = Field(min_length=8, max_length=256)
    subject_count: int = Field(ge=0)
    event_count: int = Field(ge=0)
    incident_episode_count: int = Field(ge=0)
    benign_episode_count: int = Field(ge=0)
    subject_overlap_with_train: int | None = Field(ge=0)


class PrevalenceSummary(ContractModel):
    """Explicit separation between research-balanced scenario pairs and documented-prevalence evaluation."""

    research_balanced_incident_episodes: int = Field(ge=0)
    research_balanced_benign_episodes: int = Field(ge=0)
    research_balanced_episode_prevalence: float = Field(ge=0.0, le=1.0)
    research_balanced_event_count: int = Field(ge=0)
    evaluation_total_events: int = Field(ge=0)
    evaluation_incident_events: int = Field(ge=0)
    evaluation_event_prevalence: float = Field(ge=0.0, le=1.0)
    evaluation_total_sessions_and_episodes: int = Field(ge=0)
    evaluation_incident_episodes: int = Field(ge=0)
    evaluation_episode_prevalence: float = Field(ge=0.0, le=1.0)
    prevalence_note: str = Field(min_length=8, max_length=256)


class LedgerReconciliationReport(ContractModel):
    """Complete double-entry synthetic EUR ledger reconciliation across all release shards."""

    shards_reconciled: int = Field(ge=1)
    customer_accounts_count: int = Field(ge=1)
    receipts_count: int = Field(ge=0)
    journals_count: int = Field(ge=0)
    settled_journals_count: int = Field(ge=0)
    reversed_journals_count: int = Field(ge=0)
    unbalanced_journals_count: int = Field(ge=0)
    negative_customer_accounts_count: int = Field(ge=0)
    orphan_reversals_count: int = Field(ge=0)
    net_closing_balance_minor: int
    currencies_observed: ImmutableStrTuple
    reconciled: bool

    @model_validator(mode="after")
    def _check_reconciled(self) -> LedgerReconciliationReport:
        expected_ok = (
            self.unbalanced_journals_count == 0
            and self.negative_customer_accounts_count == 0
            and self.orphan_reversals_count == 0
            and self.net_closing_balance_minor == 0
        )
        if self.reconciled != expected_ok:
            raise ValueError("reconciled flag disagrees with ledger reconciliation counters")
        return self


class MissingnessSummary(ContractModel):
    """Measured missingness and availability-lag quality distributions across observable streams."""

    total_observations: int = Field(ge=0)
    missing_coordinate_observations: int = Field(ge=0)
    missing_coordinate_rate: float = Field(ge=0.0, le=1.0)
    missing_device_observations: int = Field(ge=0)
    missing_device_rate: float = Field(ge=0.0, le=1.0)
    delayed_availability_events: int = Field(ge=0)
    delayed_availability_rate: float = Field(ge=0.0, le=1.0)
    availability_lag_p50_seconds: float = Field(ge=0.0)
    availability_lag_p95_seconds: float = Field(ge=0.0)
    availability_lag_max_seconds: float = Field(ge=0.0)


class DataQualityReport(ContractModel):
    """End-to-end structural, temporal, missingness, and boundary quality audit."""

    total_observable_events: int = Field(ge=0)
    unique_event_keys: int = Field(ge=0)
    duplicate_or_conflicting_keys: int = Field(ge=0)
    distinct_composite_subjects: int = Field(ge=0)
    counts_by_type: dict[str, int]
    counts_by_source: dict[str, int]
    missingness: MissingnessSummary
    all_timestamps_utc_ordered: bool
    feature_boundary_passed: bool
    zero_truth_fields_in_observable: bool
    zero_leakage_tokens_in_observable: bool


class LeakageAuditReport(ContractModel):
    """Formal split-integrity and leakage audit required before Phase 12 benchmarking."""

    zero_customer_overlap_in_holdout: bool
    zero_future_events_in_train: bool
    zero_split_incidents_across_partitions: bool
    purge_window_respected: bool
    embargo_window_respected: bool
    zero_truth_in_observable: bool
    purged_boundary_event_count: int = Field(ge=0)
    embargoed_train_outcome_count: int = Field(ge=0)
    all_checks_passed: bool

    @model_validator(mode="after")
    def _check_all_passed(self) -> LeakageAuditReport:
        expected = (
            self.zero_customer_overlap_in_holdout
            and self.zero_future_events_in_train
            and self.zero_split_incidents_across_partitions
            and self.purge_window_respected
            and self.embargo_window_respected
            and self.zero_truth_in_observable
        )
        if self.all_checks_passed != expected:
            raise ValueError("all_checks_passed disagrees with individual leakage checks")
        return self


class PartitionArtifactRef(ContractModel):
    """Integrity metadata for one compressed JSONL partition written to local storage."""

    relative_path: str = Field(min_length=3, max_length=256)
    partition_kind: Literal[
        "observable_evaluation_stream",
        "observable_research_balanced",
        "private_eval_labels",
        "private_eval_truth",
        "private_eval_outcomes",
    ]
    record_count: int = Field(ge=0)
    sha256: Sha256Hex
    byte_size: int = Field(ge=0)
    compression: Literal["gzip"] = "gzip"


class DatasetReleaseManifest(ContractModel):
    """Observable-safe Phase 11 dataset manifest aligned with REPORT_PROTOCOL.md registers."""

    contract_version: Literal["ds-1.0"] = DATASET_CONTRACT_VERSION
    schema_version: Literal["1.0"] = SCHEMA_VERSION_V1
    dataset_id: str = Field(min_length=3, max_length=64)
    dataset_version: str = Field(min_length=3, max_length=32)
    synthetic_only: Literal[True] = True
    synthetic_notice: str = SYNTHETIC_DATASET_NOTICE
    source_classification: Literal["synthetic"] = "synthetic"
    generation_commit: str = Field(min_length=4, max_length=64, pattern=r"^[a-zA-Z][a-zA-Z0-9._-]*$")
    generator_revisions: dict[str, str]
    geography_dataset_version_id: str = Field(min_length=3, max_length=64)
    config_summary: DatasetReleaseConfig
    chronological_splits: ChronologicalSplitSpec
    holdout_slices: Annotated[tuple[HoldoutSliceSummary, ...], BeforeValidator(_to_tuple)]
    prevalence: PrevalenceSummary
    ledger_reconciliation: LedgerReconciliationReport
    quality_report: DataQualityReport
    leakage_audit: LeakageAuditReport
    observable_partitions: Annotated[tuple[PartitionArtifactRef, ...], BeforeValidator(_to_tuple)] = ()
    observable_stream_sha256: Sha256Hex
    research_balanced_sha256: Sha256Hex
    rights_and_attributions: ImmutableStrTuple
    public_dataset_separation_note: str = Field(
        default=(
            "Public reference datasets (e.g., PaySim, LANL) are evaluated separately where useful "
            "and are never identity-joined with GeoFinTrust synthetic customers."
        )
    )
    manifest_sha256: Sha256Hex

    @model_validator(mode="after")
    def _check_manifest_hygiene(self) -> DatasetReleaseManifest:
        assert_no_secret_fields(self.model_dump(mode="json"))
        return self
