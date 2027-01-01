"""Phase 13 observable-safe neural sequence contracts, safe weight manifests, and model cards.

SECURITY & RESEARCH BOUNDARY:
- All contracts in this module are observable-safe (zero private seeds, zero truth labels,
  zero secrets, zero host/OS inventory — only generic execution mode ``cpu-only``).
- Model weights are packaged strictly as verified non-executable JSON float arrays with
  SHA-256 integrity digests (zero ``pickle`` or untrusted executable objects).
- Evaluation-only training and label-joining orchestration lives exclusively in
  ``geofintrust.models.training`` with ``_evaluation_only = True``.
"""

from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import BeforeValidator, Field, model_validator

from geofintrust.benchmarks.protocol import (
    BinaryBenchmarkMetrics,
    PerIncidentFamilyMetric,
    Sha256Hex,
    SubgroupMetric,
)
from geofintrust.contracts.common import ContractModel, assert_no_secret_fields

SEQUENCE_SCHEMA_VERSION = "seq-1.0"
NEURAL_MODEL_REVISION = "13.1"

LSTM_AE_MODEL_ID = "NEURAL-LSTM-AE-V1"
CAUSAL_TCN_MODEL_ID = "NEURAL-CAUSAL-TCN-V1"

THREAT_LABEL_ORDER: tuple[str, ...] = (
    "identity_compromise",
    "suspicious_session",
    "new_beneficiary_fraud",
    "inconsistent_device_observations",
    "unusual_transfer_activity",
    "coordinated_accounts",
)


def _to_tuple(value: Any) -> Any:
    if isinstance(value, (list, tuple)):
        return tuple(value)
    return value


class SequenceModelConfig(ContractModel):
    """Explicitly bounded CPU-first configuration for Phase 13 sequence models."""

    sequence_schema_version: Literal["seq-1.0"] = SEQUENCE_SCHEMA_VERSION
    execution_mode: Literal["cpu-only"] = "cpu-only"
    device: Literal["cpu"] = "cpu"
    num_workers: Literal[0] = 0
    cpu_threads: int = Field(default=2, ge=1, le=8)
    sequence_length: int = Field(default=32, ge=4, le=64)
    batch_size: int = Field(default=32, ge=4, le=256)
    lstm_hidden_dim: int = Field(default=32, ge=8, le=128)
    lstm_latent_dim: int = Field(default=12, ge=4, le=64)
    lstm_epochs: int = Field(default=12, ge=2, le=100)
    lstm_learning_rate: float = Field(default=0.005, gt=0.0, le=0.1)
    tcn_channels: int = Field(default=32, ge=8, le=128)
    tcn_kernel_size: int = Field(default=3, ge=2, le=5)
    tcn_dilations: Annotated[tuple[int, ...], BeforeValidator(_to_tuple)] = (1, 2, 4, 8)
    tcn_dropout: float = Field(default=0.10, ge=0.0, le=0.5)
    tcn_epochs: int = Field(default=14, ge=2, le=100)
    tcn_learning_rate: float = Field(default=0.004, gt=0.0, le=0.1)
    seeds: Annotated[tuple[int, ...], BeforeValidator(_to_tuple)] = (1301, 1302, 1303)
    weight_decay: float = Field(default=1e-4, ge=0.0, le=0.1)

    @model_validator(mode="after")
    def _check_dimensions(self) -> SequenceModelConfig:
        if not self.seeds or len(self.seeds) > 10 or any(seed < 0 or seed >= 2**32 for seed in self.seeds):
            raise ValueError("Provide one to ten valid unsigned 32-bit seeds")
        if not self.tcn_dilations or len(self.tcn_dilations) > 8 or max(self.tcn_dilations) > 64:
            raise ValueError("Provide one to eight dilations bounded by 64")
        if len(set(self.seeds)) != len(self.seeds):
            raise ValueError("seeds must be distinct")
        if self.lstm_latent_dim >= self.lstm_hidden_dim:
            raise ValueError("lstm_latent_dim must be strictly smaller than lstm_hidden_dim")
        if any(d < 1 for d in self.tcn_dilations):
            raise ValueError("tcn_dilations must all be >= 1")
        return self


class SafeTensorSpec(ContractModel):
    """Shape and numeric payload for one named parameter tensor (non-executable JSON)."""

    name: str = Field(min_length=1, max_length=128)
    shape: Annotated[tuple[int, ...], BeforeValidator(_to_tuple)]
    dtype: Literal["float32"] = "float32"
    values_flat: Annotated[tuple[float, ...], BeforeValidator(_to_tuple)]


class SafeModelArtifact(ContractModel):
    """Verified non-pickle model artifact binding schema, scaler, threshold, and weights digest."""

    artifact_format: Literal["geofintrust-safe-json-weights-v2"] = (
        "geofintrust-safe-json-weights-v2"
    )
    model_id: str = Field(min_length=3, max_length=64, pattern=r"^[A-Z0-9][A-Z0-9._-]*$")
    implementation_revision: str = Field(default=NEURAL_MODEL_REVISION, min_length=1, max_length=32)
    sequence_schema_version: Literal["seq-1.0"] = SEQUENCE_SCHEMA_VERSION
    feature_schema_version: Literal["feat-1.0"] = "feat-1.0"
    sequence_length: int = Field(ge=4, le=64)
    input_dim: int = Field(ge=1)
    score_semantics: Literal["unsupervised_anomaly", "uncalibrated_probability"]
    selected_threshold: float = Field(ge=0.0, le=1.000001)
    scaler_means: Annotated[tuple[float, ...], BeforeValidator(_to_tuple)]
    scaler_stds: Annotated[tuple[float, ...], BeforeValidator(_to_tuple)]
    architecture_params: dict[str, Any]
    tensors: Annotated[tuple[SafeTensorSpec, ...], BeforeValidator(_to_tuple)]
    weights_sha256: Sha256Hex

    @model_validator(mode="after")
    def _check_hygiene(self) -> SafeModelArtifact:
        assert_no_secret_fields(
            {
                "model_id": self.model_id,
                "architecture_params": self.architecture_params,
            }
        )
        return self


class SequenceLengthProfile(ContractModel):
    """CPU memory and duration profile comparing sequence lengths (e.g., 32 vs 64)."""

    sequence_length: int = Field(ge=4, le=128)
    sample_count: int = Field(ge=1)
    window_build_seconds: float = Field(ge=0.0)
    lstm_one_epoch_seconds: float = Field(ge=0.0)
    tcn_one_epoch_seconds: float = Field(ge=0.0)
    tracemalloc_peak_mib: float = Field(ge=0.0)
    process_peak_rss_mib: float = Field(ge=0.0)


class SeedRunSummary(ContractModel):
    """Complete per-seed training and evaluation record for one Phase 13 neural model."""

    seed: int = Field(ge=0)
    parameter_count: int = Field(ge=1)
    fit_wall_seconds: float = Field(ge=0.0)
    tracemalloc_peak_mib: float = Field(ge=0.0)
    process_peak_rss_mib: float = Field(ge=0.0)
    initial_train_loss: float = Field(ge=0.0)
    final_train_loss: float = Field(ge=0.0)
    final_validation_loss: float = Field(ge=0.0)
    selected_threshold: float = Field(ge=0.0, le=1.000001)
    artifact_sha256: Sha256Hex
    median_inference_microseconds_per_event: float = Field(ge=0.0)
    p95_inference_microseconds_per_event: float = Field(ge=0.0)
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
    per_threat_pr_auc: dict[str, float | None] = Field(default_factory=dict)


class MultiSeedAggregateSummary(ContractModel):
    """Aggregated variability across independent training seeds for one Phase 13 model."""

    model_id: str = Field(min_length=3, max_length=64)
    variant: str = Field(min_length=2, max_length=64)
    implementation_revision: str = Field(default=NEURAL_MODEL_REVISION)
    score_semantics: Literal["unsupervised_anomaly", "uncalibrated_probability"]
    parameter_count: int = Field(ge=1)
    seed_runs: Annotated[tuple[SeedRunSummary, ...], BeforeValidator(_to_tuple)] = Field(
        min_length=1
    )
    representative_seed: int = Field(ge=0)
    mean_non_train_pr_auc: float = Field(ge=0.0, le=1.0)
    std_non_train_pr_auc: float = Field(ge=0.0)
    mean_non_train_f1: float = Field(ge=0.0, le=1.0)
    mean_non_train_recall: float = Field(ge=0.0, le=1.0)
    mean_alerts_per_1000_benign: float = Field(ge=0.0)
    mean_fit_wall_seconds: float = Field(ge=0.0)
    max_tracemalloc_peak_mib: float = Field(ge=0.0)
    max_process_peak_rss_mib: float = Field(ge=0.0)


class SanityCheckResult(ContractModel):
    """Separable synthetic sequence sanity check proving both models learn non-trivial signal."""

    sequence_length: int = Field(ge=4)
    train_sequences: int = Field(ge=1)
    eval_sequences: int = Field(ge=1)
    eval_positives: int = Field(ge=1)
    lstm_initial_loss: float = Field(ge=0.0)
    lstm_final_loss: float = Field(ge=0.0)
    lstm_eval_pr_auc: float = Field(ge=0.0, le=1.0)
    lstm_passed: bool
    tcn_initial_loss: float = Field(ge=0.0)
    tcn_final_loss: float = Field(ge=0.0)
    tcn_eval_pr_auc: float = Field(ge=0.0, le=1.0)
    tcn_multilabel_mean_pr_auc: float = Field(ge=0.0, le=1.0)
    tcn_causal_invariance_max_diff: float = Field(ge=0.0)
    tcn_passed: bool
    safe_artifact_roundtrip_verified: bool
    tampered_artifact_rejected: bool
    all_passed: bool


def render_phase13_model_card_markdown(
    *,
    dataset_id: str,
    dataset_manifest_sha256: str,
    protocol_id: str,
    config: SequenceModelConfig,
    sanity: SanityCheckResult,
    lstm_summary: MultiSeedAggregateSummary,
    tcn_summary: MultiSeedAggregateSummary,
    length_profiles: tuple[SequenceLengthProfile, ...],
) -> str:
    """Render a check_kit-compliant Model Card aligned with templates/MODEL_CARD.md."""
    rep_lstm = next(r for r in lstm_summary.seed_runs if r.seed == lstm_summary.representative_seed)
    rep_tcn = next(r for r in tcn_summary.seed_runs if r.seed == tcn_summary.representative_seed)
    lines = [
        "# Neural sequence model card (Phase 13)",
        "",
        ("This model card documents the Phase 13 CPU-only neural sequence models "
        f"(`{LSTM_AE_MODEL_ID}` and `{CAUSAL_TCN_MODEL_ID}`) under the "
        "[deep learning design](DEEP_LEARNING.md), [evaluation protocol](EVALUATION.md), and "
        "[model evaluation register](MODEL_EVALUATION_REGISTER.md). All results are strictly "
        "**synthetic** (zero real customer data, zero empirical institutional detection claims)."),
        "",
        "## Intended use, owner and unsupported uses",
        "",
        ("- **Intended use:** Controlled synthetic research comparison of unsupervised recurrent "
        "reconstruction (`NEURAL-LSTM-AE-V1`) versus supervised causal dilated convolution "
        "(`NEURAL-CAUSAL-TCN-V1`) over matched causal event point-in-time histories against Phase 12 "
        "rule, statistical, and tabular baselines."),
        "- **Accountable role:** ML Research Owner / Independent Model Reviewer (synthetic phase).",
        ("- **Unsupported uses:** Production payment blocking, autonomous account freezing, "
        "identity verification overrides, calibrated fraud-probability reporting without Phase 16 "
        "calibration, or inference on real institutional customer feeds."),
        "",
        "## Input rights, synthetic assumptions and source coverage",
        "",
        (f"- **Dataset:** Synthetic Phase 11 release `{dataset_id}` ([Data Card](DATA_CARD_PHASE11.md)) "
        "combining synthetic customer/banking/observation/incident streams with licensed public "
        "regional NRW geography (`dl-de/zero-2-0`, `ODbL-1.0`, `CC-BY-4.0`)."),
        ("- **Observable-only boundary:** Inputs derive exclusively from `PointInTimeFeatureVector` "
        "(`feat-1.0`) admitted by `FeatureConsumerBoundary` with zero truth fields, zero future "
        "outcomes, and explicit missing/inapplicable masks."),
        "",
        "## Dataset manifest, schema, split and seed IDs",
        "",
        f"- **Dataset manifest SHA-256:** `{dataset_manifest_sha256}`",
        (f"- **Schemas:** Event contracts `1.0`, features `feat-1.0`, sequence tensors "
        f"`{config.sequence_schema_version}`, protocol `{protocol_id}`."),
        (f"- **Independent seeds evaluated:** `{', '.join(str(s) for s in config.seeds)}` "
        f"(representative seeds: LSTM `{lstm_summary.representative_seed}`, "
        f"TCN `{tcn_summary.representative_seed}`)."),
        "",
        "## Time cutoffs, missingness and leakage controls",
        "",
        ("- **Causal windowing:** Each sequence window ending at event `t` contains strictly "
        "`occurred_at <= t.occurred_at AND available_at <= t.available_at` same-tenant, "
        f"same-subject events, left-padded to `sequence_length = {config.sequence_length}` with explicit `valid_mask`."),
        ("- **Missingness preservation:** Continuous and binary fields carry explicit binary "
        "presence masks (`1.0` observed, `0.0` missing/inapplicable); LSTM reconstruction loss "
        "evaluates strictly over observed non-padded entries."),
        ("- **Leakage safeguards:** Scaler mean/std fit strictly on `train` (excluding purged "
        "boundaries, `customer_disjoint_holdout`, and `unseen_scenario_holdout`); LSTM trains "
        "strictly on benign `train` windows; thresholds chosen on `validation` only; TCN causal "
        f"future-perturbation max diff `{sanity.tcn_causal_invariance_max_diff:.2e}`."),
        "",
        "## Model, calibrator, thresholds, training and artifact versions",
        "",
        (f"- **`{LSTM_AE_MODEL_ID}`:** Masked Seq2Seq LSTM Autoencoder (`hidden={config.lstm_hidden_dim}`, "
        f"`latent={config.lstm_latent_dim}`, params `{lstm_summary.parameter_count}`, "
        f"epochs `{config.lstm_epochs}`, lr `{config.lstm_learning_rate}`, score semantics "
        "`unsupervised_anomaly` — NOT a fraud probability). Representative artifact SHA-256 "
        f"`{rep_lstm.artifact_sha256[:16]}`, validation threshold `{rep_lstm.selected_threshold:.6f}`."),
        (f"- **`{CAUSAL_TCN_MODEL_ID}`:** Residual Causal Dilated TCN (`channels={config.tcn_channels}`, "
        f"`kernel={config.tcn_kernel_size}`, `dilations={list(config.tcn_dilations)}`, "
        f"params `{tcn_summary.parameter_count}`, epochs `{config.tcn_epochs}`, "
        f"lr `{config.tcn_learning_rate}`, 6 threat-family heads + overall incident head, score "
        "semantics `uncalibrated_probability`, pending Phase 16 calibration). Representative "
        f"artifact SHA-256 `{rep_tcn.artifact_sha256[:16]}`, validation threshold "
        f"`{rep_tcn.selected_threshold:.6f}`."),
        ("- **Safe serialization:** Non-executable JSON float-array manifest "
        "(`geofintrust-safe-json-weights-v2`) with SHA-256 verification; roundtrip verified "
        f"(`{sanity.safe_artifact_roundtrip_verified}`) and tamper rejected "
        f"(`{sanity.tampered_artifact_rejected}`)."),
        "",
        "## Matched baselines, prevalence, metrics and uncertainty",
        "",
        (f"- **Separable sanity check:** LSTM AE `PR-AUC = {sanity.lstm_eval_pr_auc:.4f}` "
        f"(loss `{sanity.lstm_initial_loss:.4f} -> {sanity.lstm_final_loss:.4f}`), "
        f"Causal TCN `PR-AUC = {sanity.tcn_eval_pr_auc:.4f}` "
        f"(multi-label mean `PR-AUC = {sanity.tcn_multilabel_mean_pr_auc:.4f}`, "
        f"loss `{sanity.tcn_initial_loss:.4f} -> {sanity.tcn_final_loss:.4f}`)."),
        (f"- **`{LSTM_AE_MODEL_ID}` ({len(config.seeds)}-seed mean ± std on `non_train_eval`):** "
        f"`PR-AUC = {lstm_summary.mean_non_train_pr_auc:.4f} ± {lstm_summary.std_non_train_pr_auc:.4f}`, "
        f"`R = {lstm_summary.mean_non_train_recall:.4f}`, `F1 = {lstm_summary.mean_non_train_f1:.4f}`, "
        f"`alerts/1k_benign = {lstm_summary.mean_alerts_per_1000_benign:.2f}`."),
        (f"- **`{CAUSAL_TCN_MODEL_ID}` ({len(config.seeds)}-seed mean ± std on `non_train_eval`):** "
        f"`PR-AUC = {tcn_summary.mean_non_train_pr_auc:.4f} ± {tcn_summary.std_non_train_pr_auc:.4f}`, "
        f"`R = {tcn_summary.mean_non_train_recall:.4f}`, `F1 = {tcn_summary.mean_non_train_f1:.4f}`, "
        f"`alerts/1k_benign = {tcn_summary.mean_alerts_per_1000_benign:.2f}`, "
        f"representative `Brier = {rep_tcn.non_train_eval_metrics.brier_score}`."),
        ("- Matched against `BASE-RULE-TRAVEL-V1`, `BASE-STAT-ROBUST-MAD-V1`, and "
        "`BASE-TAB-LOGREG-V1` on matching chronological targets in "
        "[MODEL_EVALUATION_REGISTER.md](MODEL_EVALUATION_REGISTER.md) and "
        "[PHASE_13_REPORT.md](../delivery/PHASE_13_REPORT.md)."),
        "",
        "## Subgroup results, abstention and failure examples",
        "",
        ("- Review subgroup counts and uncertainty in each run. A selected threshold greater "
        "than one disables alerts. A validation split missing either class cannot select a threshold."),
        "- Single-subject windows cannot establish cross-account coordination.",
        "",
        "## Generic execution mode, peak application memory, throughput and tail latency",
        "",
        (f"- **Execution mode:** `{config.execution_mode}` (`cpu_threads = {config.cpu_threads}`, "
        f"`num_workers = {config.num_workers}`, `torch==2.16.0+cpu`, `numpy==2.6.0`)."),
        (f"- **Training duration & memory (`seq_len = {config.sequence_length}`):** "
        f"LSTM mean fit `{lstm_summary.mean_fit_wall_seconds:.2f} s` (peak RSS "
        f"`{lstm_summary.max_process_peak_rss_mib:.1f} MiB`, median inference "
        f"`{rep_lstm.median_inference_microseconds_per_event:.1f} us/event`, p95 "
        f"`{rep_lstm.p95_inference_microseconds_per_event:.1f} us/event`); "
        f"TCN mean fit `{tcn_summary.mean_fit_wall_seconds:.2f} s` (peak RSS "
        f"`{tcn_summary.max_process_peak_rss_mib:.1f} MiB`, median inference "
        f"`{rep_tcn.median_inference_microseconds_per_event:.1f} us/event`, p95 "
        f"`{rep_tcn.p95_inference_microseconds_per_event:.1f} us/event`)."),
    ]
    for prof in length_profiles:
        lines.append(
            f"- **Sequence-length profile (`L = {prof.sequence_length}`, `n = {prof.sample_count}`):** "
            f"build `{prof.window_build_seconds:.3f} s`, LSTM 1-epoch `{prof.lstm_one_epoch_seconds:.3f} s`, "
            f"TCN 1-epoch `{prof.tcn_one_epoch_seconds:.3f} s`, tracemalloc peak "
            f"`{prof.tracemalloc_peak_mib:.2f} MiB`, process peak RSS `{prof.process_peak_rss_mib:.1f} MiB`."
        )
    lines.extend(
        [
            "",
            "## Monitoring, retraining and rollback triggers",
            "",
            ("- Research-only artifacts; not deployed to live operations. Retraining requires "
            "offline approved data splits, frozen protocol replay, independent validation, and "
            "Phase 16 calibration before any candidate promotion. Rollback reverts to deterministic "
            "rules (`DEMO-PAY@1` / `BASE-RULE-TRAVEL-V1`)."),
            "",
            "## Scope of approval and review date",
            "",
            ("- **Approval status:** Synthetic research evaluation only (Phase 13). "
            "no live institutional deployment or regulatory mapping authorized. Next review due "
            "at Phase 16 selection gate."),
            "",
        ]
    )
    return "\n".join(lines)
