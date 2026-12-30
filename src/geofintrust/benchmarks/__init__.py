"""Phase 12 observable-safe benchmark protocol, baselines, and register exports.

NOTE: Evaluation-only benchmark execution (``geofintrust.benchmarks.runner``) is intentionally
NOT re-exported from this package root so observable/online consumers cannot accidentally
import label-joining harness code.
"""

from geofintrust.benchmarks.baselines import (
    RULE_BASELINE_MODEL_ID,
    STAT_BASELINE_MODEL_ID,
    STATISTICAL_BASELINE_JUSTIFICATION,
    TABULAR_BASELINE_MODEL_ID,
    DeterministicTravelRuleBaseline,
    RobustMadAnomalyBaseline,
    TabularLogisticBaseline,
    compute_pr_auc,
    evaluate_threshold,
    select_validation_threshold,
)
from geofintrust.benchmarks.protocol import (
    BENCHMARK_GENERATOR_REVISION,
    BENCHMARK_PROTOCOL_VERSION,
    BaselineEvaluationSummary,
    BenchmarkProtocolConfig,
    BinaryBenchmarkMetrics,
    BootstrapInterval,
    ConfusionCounts,
    HyperparameterTrialRecord,
    ModelDisposition,
    ModelEvaluationRegister,
    ModelEvaluationRegisterEntry,
    ModelFamilyKind,
    PerIncidentFamilyMetric,
    ScoreSemantics,
    SubgroupMetric,
    render_model_register_markdown,
)

__all__ = [
    "BENCHMARK_GENERATOR_REVISION",
    "BENCHMARK_PROTOCOL_VERSION",
    "RULE_BASELINE_MODEL_ID",
    "STATISTICAL_BASELINE_JUSTIFICATION",
    "STAT_BASELINE_MODEL_ID",
    "TABULAR_BASELINE_MODEL_ID",
    "BaselineEvaluationSummary",
    "BenchmarkProtocolConfig",
    "BinaryBenchmarkMetrics",
    "BootstrapInterval",
    "ConfusionCounts",
    "DeterministicTravelRuleBaseline",
    "HyperparameterTrialRecord",
    "ModelDisposition",
    "ModelEvaluationRegister",
    "ModelEvaluationRegisterEntry",
    "ModelFamilyKind",
    "PerIncidentFamilyMetric",
    "RobustMadAnomalyBaseline",
    "ScoreSemantics",
    "SubgroupMetric",
    "TabularLogisticBaseline",
    "compute_pr_auc",
    "evaluate_threshold",
    "render_model_register_markdown",
    "select_validation_threshold",
]
