"""Phase 11 observable-safe synthetic dataset release contracts and Data Card renderer.

SECURITY BOUNDARY:
Evaluation-only release builders and private manifests live exclusively in
``geofintrust.datasets.release`` and are intentionally NOT exported here.
"""

from geofintrust.datasets.card import render_dataset_card_markdown
from geofintrust.datasets.models import (
    DATASET_CONTRACT_VERSION,
    DATASET_GENERATOR_REVISION,
    SYNTHETIC_DATASET_NOTICE,
    ChronologicalPartition,
    ChronologicalSplitSpec,
    DataQualityReport,
    DatasetReleaseConfig,
    DatasetReleaseManifest,
    DatasetScalePreset,
    HoldoutSliceSummary,
    LeakageAuditReport,
    LedgerReconciliationReport,
    MissingnessSummary,
    PartitionArtifactRef,
    PrevalenceSummary,
)

__all__ = [
    "DATASET_CONTRACT_VERSION",
    "DATASET_GENERATOR_REVISION",
    "SYNTHETIC_DATASET_NOTICE",
    "ChronologicalPartition",
    "ChronologicalSplitSpec",
    "DataQualityReport",
    "DatasetReleaseConfig",
    "DatasetReleaseManifest",
    "DatasetScalePreset",
    "HoldoutSliceSummary",
    "LeakageAuditReport",
    "LedgerReconciliationReport",
    "MissingnessSummary",
    "PartitionArtifactRef",
    "PrevalenceSummary",
    "render_dataset_card_markdown",
]
