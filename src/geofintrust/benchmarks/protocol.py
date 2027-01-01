"""Phase 12 observable-safe benchmark protocol, metrics, and model evaluation register contracts.

SECURITY & RESEARCH BOUNDARY:
- All models in this module are observable-safe protocol/report contracts (zero private seeds,
  zero exact simulator truth coordinates, zero secrets, zero host inventory).
- Evaluation-only benchmark execution that joins private ground-truth labels lives exclusively
  in ``geofintrust.benchmarks.runner`` with ``_evaluation_only = True``.
"""

from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import BeforeValidator, Field, model_validator

from geofintrust.contracts.common import ContractModel, assert_no_secret_fields

BENCHMARK_PROTOCOL_VERSION = "bench-1.1"
BENCHMARK_GENERATOR_REVISION = "12"

Sha256Hex = Annotated[str, Field(min_length=64, max_length=64, pattern=r"^[0-9a-f]{64}$")]
ModelFamilyKind = Literal["rule", "statistical", "classical", "neural"]
ScoreSemantics = Literal["rule_severity", "unsupervised_anomaly", "uncalibrated_probability"]
ModelDisposition = Literal[
    "Evaluated successfully",
    "Evaluated with limitations",
    "Evaluation failed",
    "Implementation failed",
    "Evaluation unavailable",
    "Deferred with justification",
]


def _to_tuple(value: Any) -> Any:
    if isinstance(value, (list, tuple)):
        return tuple(value)
    return value


class BenchmarkProtocolConfig(ContractModel):
    """Frozen Phase 12 benchmark protocol with predefined budgets and uncertainty settings."""

    contract_version: Literal["bench-1.1"] = BENCHMARK_PROTOCOL_VERSION
    protocol_id: str = Field(
        default="GFT-BENCH-P12-V1.1",
        min_length=3,
        max_length=64,
        pattern=r"^[A-Z0-9][A-Z0-9._-]*$",
    )
    max_alerts_per_1000_benign: float = Field(default=50.0, gt=0.0, le=500.0)
    bootstrap_replicates: int = Field(default=200, ge=20, le=2000)
    bootstrap_seed: int = Field(default=120_120, ge=0, le=(1 << 31) - 1)
    confidence_level: float = Field(default=0.95, ge=0.80, le=0.99)
    independent_sampling_unit: Literal["composite_subject"] = "composite_subject"
    rule_speed_threshold_grid_mps: Annotated[tuple[float, ...], BeforeValidator(_to_tuple)] = (
        35.0,
        75.0,
        150.0,
    )
    stat_z_clip_grid: Annotated[tuple[float, ...], BeforeValidator(_to_tuple)] = (4.0, 6.0, 8.0)
    logistic_l2_grid: Annotated[tuple[float, ...], BeforeValidator(_to_tuple)] = (
        0.01,
        0.1,
        1.0,
        10.0,
    )
    logistic_max_epochs: int = Field(default=60, ge=10, le=500)
    logistic_learning_rate: float = Field(default=0.15, gt=0.0, le=2.0)


class BootstrapInterval(ContractModel):
    """Non-parametric percentile bootstrap confidence interval by independent sampling unit."""

    low: float = Field(ge=0.0, le=1.0)
    high: float = Field(ge=0.0, le=1.0)
    confidence_level: float = Field(ge=0.80, le=0.99)
    replicates: int = Field(ge=1)
    sampling_unit: str = Field(min_length=3, max_length=64)

    @model_validator(mode="after")
    def _check_order(self) -> BootstrapInterval:
        if self.low > self.high:
            raise ValueError("BootstrapInterval.low cannot exceed high")
        return self


class ConfusionCounts(ContractModel):
    """Explicit binary confusion matrix denominators."""

    tp: int = Field(ge=0)
    fp: int = Field(ge=0)
    tn: int = Field(ge=0)
    fn: int = Field(ge=0)


class BinaryBenchmarkMetrics(ContractModel):
    """Slice-level binary detection metrics with explicit denominators and uncertainty intervals."""

    slice_name: str = Field(min_length=2, max_length=64)
    total_events: int = Field(ge=0)
    eligible_events: int = Field(ge=0)
    scored_events: int = Field(ge=0)
    positive_events: int = Field(ge=0)
    negative_events: int = Field(ge=0)
    coverage: float = Field(ge=0.0, le=1.0)
    threshold: float = Field(ge=0.0, le=1.000001)
    confusion: ConfusionCounts
    precision: float = Field(ge=0.0, le=1.0)
    recall: float = Field(ge=0.0, le=1.0)
    f1: float = Field(ge=0.0, le=1.0)
    pr_auc: float = Field(ge=0.0, le=1.0)
    alert_count: int = Field(ge=0)
    alerts_per_1000_benign: float = Field(ge=0.0)
    brier_score: float | None = Field(default=None, ge=0.0, le=1.0)
    precision_ci: BootstrapInterval | None = None
    recall_ci: BootstrapInterval | None = None
    pr_auc_ci: BootstrapInterval | None = None

    @property
    def has_class_support(self) -> bool:
        """Ranking comparisons require evidence of both outcomes."""
        return self.positive_events > 0 and self.negative_events > 0


class PerIncidentFamilyMetric(ContractModel):
    """Per-incident-family episode and event recall with explicit denominators."""

    incident_family: str = Field(min_length=3, max_length=64)
    total_episodes: int = Field(ge=0)
    detected_episodes: int = Field(ge=0)
    episode_recall: float | None = Field(default=None, ge=0.0, le=1.0)
    total_events: int = Field(ge=0)
    detected_events: int = Field(ge=0)
    event_recall: float | None = Field(default=None, ge=0.0, le=1.0)
    mean_detection_delay_seconds: float | None = Field(default=None, ge=0.0)


class SubgroupMetric(ContractModel):
    """Subgroup false-challenge and recall audit with explicit denominators."""

    subgroup_name: str = Field(min_length=3, max_length=64)
    eligible_events: int = Field(ge=0)
    positive_events: int = Field(ge=0)
    legitimate_events: int = Field(ge=0)
    challenged_legitimate_events: int = Field(ge=0)
    false_challenge_rate: float | None = Field(default=None, ge=0.0, le=1.0)
    false_challenge_rate_ci: BootstrapInterval | None = None
    positive_recall: float | None = Field(default=None, ge=0.0, le=1.0)
    coverage: float = Field(ge=0.0, le=1.0)


class HyperparameterTrialRecord(ContractModel):
    """Audit trail of one predefined validation-only hyperparameter trial."""

    trial_index: int = Field(ge=1)
    params_summary: str = Field(min_length=3, max_length=256)
    validation_pr_auc: float = Field(ge=0.0, le=1.0)
    validation_f1_at_budget: float = Field(ge=0.0, le=1.0)
    validation_alerts_per_1000_benign: float = Field(ge=0.0)
    selected_threshold: float = Field(ge=0.0, le=1.000001)
    is_selected: bool


class BaselineEvaluationSummary(ContractModel):
    """Complete observable-safe benchmark summary for one registered Phase 12 baseline."""

    model_id: str = Field(min_length=3, max_length=64, pattern=r"^[A-Z0-9][A-Z0-9._-]*$")
    variant: str = Field(min_length=2, max_length=64)
    implementation_revision: str = Field(min_length=1, max_length=32)
    model_family: ModelFamilyKind
    score_semantics: ScoreSemantics
    selected_params_summary: str = Field(min_length=3, max_length=256)
    selected_threshold: float = Field(ge=0.0, le=1.000001)
    artifact_sha256: Sha256Hex
    trials: Annotated[tuple[HyperparameterTrialRecord, ...], BeforeValidator(_to_tuple)]
    validation_metrics: BinaryBenchmarkMetrics
    calibration_metrics: BinaryBenchmarkMetrics
    test_metrics: BinaryBenchmarkMetrics
    customer_disjoint_metrics: BinaryBenchmarkMetrics | None
    unseen_region_metrics: BinaryBenchmarkMetrics | None = None
    new_seed_metrics: BinaryBenchmarkMetrics | None = None
    unseen_scenario_metrics: BinaryBenchmarkMetrics
    non_train_eval_metrics: BinaryBenchmarkMetrics
    per_incident_family: Annotated[tuple[PerIncidentFamilyMetric, ...], BeforeValidator(_to_tuple)]
    subgroups: Annotated[tuple[SubgroupMetric, ...], BeforeValidator(_to_tuple)]
    fit_wall_seconds: float = Field(ge=0.0)
    median_inference_microseconds_per_event: float = Field(ge=0.0)


class ModelEvaluationRegisterEntry(ContractModel):
    """One model variant record aligned with templates/MODEL_EVALUATION_REGISTER.md (T25)."""

    model_id: str = Field(min_length=3, max_length=64, pattern=r"^[A-Z0-9][A-Z0-9._-]*$")
    variant: str = Field(min_length=2, max_length=64)
    implementation_revision: str = Field(min_length=1, max_length=32)
    predecessor_model_id: str = Field(default="None (initial Phase 12 baseline)", max_length=128)
    model_family: str = Field(min_length=3, max_length=128)
    research_objective: str = Field(min_length=8, max_length=512)
    implementation_status: str = Field(min_length=5, max_length=256)
    dataset_and_split_references: str = Field(min_length=8, max_length=512)
    experiment_references: str = Field(min_length=8, max_length=512)
    evaluation_metrics: str = Field(min_length=8, max_length=1024)
    comparison_baseline: str = Field(min_length=5, max_length=256)
    disposition: ModelDisposition
    evaluation_outcome: str = Field(min_length=8, max_length=512)
    failure_reason: str = Field(default="Not applicable — evaluation completed.", max_length=256)
    known_limitations: str = Field(min_length=8, max_length=512)
    negative_results: str = Field(min_length=8, max_length=512)
    reproducibility_status: str = Field(min_length=8, max_length=512)
    figures_and_tables: str = Field(min_length=5, max_length=256)

    @model_validator(mode="after")
    def _check_hygiene(self) -> ModelEvaluationRegisterEntry:
        assert_no_secret_fields(self.model_dump(mode="json"))
        return self


class ModelEvaluationRegister(ContractModel):
    """Reconciled register enforcing unique model IDs and complete fields (Acceptance Test T25)."""

    contract_version: Literal["bench-1.1"] = BENCHMARK_PROTOCOL_VERSION
    protocol_id: str = Field(min_length=3, max_length=64)
    dataset_id: str = Field(min_length=3, max_length=64)
    entries: Annotated[tuple[ModelEvaluationRegisterEntry, ...], BeforeValidator(_to_tuple)] = Field(
        min_length=1
    )

    @model_validator(mode="after")
    def _check_unique_model_ids(self) -> ModelEvaluationRegister:
        ids = [entry.model_id for entry in self.entries]
        if len(ids) != len(set(ids)):
            duplicates = sorted({mid for mid in ids if ids.count(mid) > 1})
            raise ValueError(f"Duplicate model_id values violate T25: {', '.join(duplicates)}")
        return self


def render_model_register_markdown(
    register: ModelEvaluationRegister,
    *,
    statistical_baseline_justification: str,
    protocol_summary: str,
) -> str:
    """Render a check_kit-compliant Markdown model evaluation register (non-numeric headings)."""
    lines: list[str] = [
        "# Model evaluation register",
        "",
        (
            "This register tracks every GeoFinTrust baseline and model variant from implementation "
            "start through final reconciliation under the [report protocol](REPORT_PROTOCOL.md) "
            "and [evaluation protocol](EVALUATION.md). All measurements are strictly **synthetic** "
            "(zero real customer data, zero production claims), computed on `cpu-only` execution."
        ),
        "",
        "## Protocol and frozen statistical baseline",
        "",
        protocol_summary,
        "",
        statistical_baseline_justification,
        "",
        "## Registered model summary",
        "",
        "| Model ID | Family | Status | Disposition | Comparison baseline |",
        "|---|---|---|---|---|",
    ]
    for entry in register.entries:
        lines.append(
            f"| `{entry.model_id}` | {entry.model_family} | {entry.implementation_status} "
            f"| **{entry.disposition}** | {entry.comparison_baseline} |"
        )
    lines.append("")

    for entry in register.entries:
        lines.extend(
            [
                f"## Model record — {entry.model_id}",
                "",
                "| Field | Entry |",
                "|---|---|",
                (
                    f"| Model identifier | `{entry.model_id}` (variant `{entry.variant}`, "
                    f"rev `{entry.implementation_revision}`; "
                    f"predecessor: {entry.predecessor_model_id}) |"
                ),
                f"| Model family | {entry.model_family} |",
                f"| Research objective | {entry.research_objective} |",
                f"| Implementation status | {entry.implementation_status} |",
                f"| Dataset and split references | {entry.dataset_and_split_references} |",
                f"| Experiment references | {entry.experiment_references} |",
                f"| Evaluation metrics | {entry.evaluation_metrics} |",
                f"| Comparison baseline | {entry.comparison_baseline} |",
                f"| Evaluation outcome | **{entry.disposition}** — {entry.evaluation_outcome} |",
                f"| Failure reason | {entry.failure_reason} |",
                f"| Known limitations | {entry.known_limitations} |",
                f"| Negative results | {entry.negative_results} |",
                f"| Reproducibility status | {entry.reproducibility_status} |",
                f"| Figures and tables | {entry.figures_and_tables} |",
                "",
            ]
        )

    return "\n".join(lines).rstrip() + "\n"
