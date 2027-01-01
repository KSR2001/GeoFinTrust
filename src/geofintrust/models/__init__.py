"""Phase 13 observable-safe neural sequence contracts, windowing, and PyTorch CPU models.

NOTE: Evaluation-only training and label-joining orchestration
(``geofintrust.models.training``) is intentionally NOT re-exported from this package root
so online/observable packages cannot accidentally import evaluation harness code.
"""

from geofintrust.models.contracts import (
    CAUSAL_TCN_MODEL_ID,
    LSTM_AE_MODEL_ID,
    NEURAL_MODEL_REVISION,
    SEQUENCE_SCHEMA_VERSION,
    THREAT_LABEL_ORDER,
    MultiSeedAggregateSummary,
    SafeModelArtifact,
    SafeTensorSpec,
    SanityCheckResult,
    SeedRunSummary,
    SequenceLengthProfile,
    SequenceModelConfig,
    render_phase13_model_card_markdown,
)
from geofintrust.models.neural import (
    CausalTcnClassifier,
    MaskedLstmAutoencoder,
    count_parameters,
    export_safe_model_artifact,
    load_safe_model_artifact,
)
from geofintrust.models.sequences import (
    BINARY_FEATURE_NAMES,
    CONTINUOUS_FEATURE_NAMES,
    NUM_BINARY,
    NUM_CONTINUOUS,
    NUM_TIME,
    STEP_INPUT_DIM,
    TIME_FEATURE_NAMES,
    SequenceTensorBatch,
    SequenceWindowBuilder,
)

__all__ = [
    "BINARY_FEATURE_NAMES",
    "CAUSAL_TCN_MODEL_ID",
    "CONTINUOUS_FEATURE_NAMES",
    "LSTM_AE_MODEL_ID",
    "NEURAL_MODEL_REVISION",
    "NUM_BINARY",
    "NUM_CONTINUOUS",
    "NUM_TIME",
    "SEQUENCE_SCHEMA_VERSION",
    "STEP_INPUT_DIM",
    "THREAT_LABEL_ORDER",
    "TIME_FEATURE_NAMES",
    "CausalTcnClassifier",
    "MaskedLstmAutoencoder",
    "MultiSeedAggregateSummary",
    "SafeModelArtifact",
    "SafeTensorSpec",
    "SanityCheckResult",
    "SeedRunSummary",
    "SequenceLengthProfile",
    "SequenceModelConfig",
    "SequenceTensorBatch",
    "SequenceWindowBuilder",
    "count_parameters",
    "export_safe_model_artifact",
    "load_safe_model_artifact",
    "render_phase13_model_card_markdown",
]
