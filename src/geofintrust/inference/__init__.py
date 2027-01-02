"""Phase 17 CPU-first local inference worker and replay parity package (Acceptance Test T08).

SECURITY & BOUNDARY GUARANTEES:
- Strictly observable-only: zero evaluation truth, zero training loops, zero pickle/PyTorch.
- Verifies provenance, digests, feature schema, policy, geography version, and limits before
  returning any prediction; fails closed with explicit ``unavailable`` / ``degraded`` states.
"""

from geofintrust.inference.http_app import (
    ScoreFeatureRequest,
    create_local_inference_app,
)
from geofintrust.inference.loader import (
    DEFAULT_FROZEN_BUNDLE_DIR,
    PROVENANCE_FILENAME,
    InferenceProvenanceError,
    LoadedInferenceArtifact,
    compute_observable_uncertainty,
    load_verified_inference_bundle,
    score_and_explain_rule_vector,
    write_frozen_rule_bundle,
)
from geofintrust.inference.models import (
    DEFAULT_GEOGRAPHY_DATASET_VERSION,
    DEFAULT_POLICY_VERSION,
    INFERENCE_CONTRACT_VERSION,
    BundleFileEntry,
    DeterministicRuleArtifact,
    InferenceBundleProvenance,
    InferenceFailureCode,
    InferenceLimits,
    InferencePerformanceReport,
    InferencePredictionReceipt,
    InferenceRecommendedAction,
    InferenceScoreSemantics,
    InferenceScoreStatus,
    InferenceServiceHealth,
    InferenceServiceStatus,
    InferenceUncertaintySummary,
    ProvenanceVerificationResult,
    ReplayParityReport,
    VerifiedLabCandidateManifest,
    VerifiedPlattCalibrator,
    canonical_inference_sha256,
)
from geofintrust.inference.service import (
    LocalInferenceService,
    benchmark_local_inference,
    verify_offline_online_parity,
)

__all__ = [
    "DEFAULT_FROZEN_BUNDLE_DIR",
    "DEFAULT_GEOGRAPHY_DATASET_VERSION",
    "DEFAULT_POLICY_VERSION",
    "INFERENCE_CONTRACT_VERSION",
    "PROVENANCE_FILENAME",
    "BundleFileEntry",
    "DeterministicRuleArtifact",
    "InferenceBundleProvenance",
    "InferenceFailureCode",
    "InferenceLimits",
    "InferencePerformanceReport",
    "InferencePredictionReceipt",
    "InferenceProvenanceError",
    "InferenceRecommendedAction",
    "InferenceScoreSemantics",
    "InferenceScoreStatus",
    "InferenceServiceHealth",
    "InferenceServiceStatus",
    "InferenceUncertaintySummary",
    "LoadedInferenceArtifact",
    "LocalInferenceService",
    "ProvenanceVerificationResult",
    "ReplayParityReport",
    "ScoreFeatureRequest",
    "VerifiedLabCandidateManifest",
    "VerifiedPlattCalibrator",
    "benchmark_local_inference",
    "canonical_inference_sha256",
    "compute_observable_uncertainty",
    "create_local_inference_app",
    "load_verified_inference_bundle",
    "score_and_explain_rule_vector",
    "verify_offline_online_parity",
    "write_frozen_rule_bundle",
]
