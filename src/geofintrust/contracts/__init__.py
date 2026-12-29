"""Versioned v1 observable, governance, ingestion and feature-boundary contracts.

Evaluation-only truth schemas live in ``geofintrust.contracts.truth`` and are
intentionally NOT exported here so observable and feature consumers cannot
accidentally import ground-truth labels.
"""

from geofintrust.contracts.common import (
    ALLOWED_CURRENCIES,
    MAX_PAYLOAD_BYTES,
    SCHEMA_VERSION_V1,
    ContractModel,
    CurrencyCode,
    EvidenceId,
    OpaqueRef,
    PolicyRevision,
    PositiveMinorAmount,
    SourceId,
    TenantId,
    TraceId,
    UtcInstant,
    assert_no_secret_fields,
    is_visible_at_cutoff,
)
from geofintrust.contracts.events import (
    AuthenticationEvent,
    EventEnvelope,
    ObservationRecord,
    TransferIntentEvent,
)
from geofintrust.contracts.feature_boundary import (
    TRUTH_ONLY_FIELDS,
    CrossTenantBoundaryError,
    FeatureConsumerBoundary,
    TemporalLeakageError,
    TruthLeakageError,
)
from geofintrust.contracts.governance import (
    ControlAssessmentRecord,
    DecisionRecord,
    EvidencePointer,
    IncidentRecord,
    QueryReceiptRecord,
)
from geofintrust.contracts.ingestion import (
    HistoricalReplayContext,
    IngestionContext,
    IngestionResult,
    QuarantineRecord,
    ingest_historical_replay,
    ingest_record,
)

__all__ = [
    "ALLOWED_CURRENCIES",
    "MAX_PAYLOAD_BYTES",
    "SCHEMA_VERSION_V1",
    "TRUTH_ONLY_FIELDS",
    "AuthenticationEvent",
    "ContractModel",
    "ControlAssessmentRecord",
    "CrossTenantBoundaryError",
    "CurrencyCode",
    "DecisionRecord",
    "EventEnvelope",
    "EvidenceId",
    "EvidencePointer",
    "FeatureConsumerBoundary",
    "HistoricalReplayContext",
    "IncidentRecord",
    "IngestionContext",
    "IngestionResult",
    "ObservationRecord",
    "OpaqueRef",
    "PolicyRevision",
    "PositiveMinorAmount",
    "QuarantineRecord",
    "QueryReceiptRecord",
    "SourceId",
    "TemporalLeakageError",
    "TenantId",
    "TraceId",
    "TransferIntentEvent",
    "TruthLeakageError",
    "UtcInstant",
    "assert_no_secret_fields",
    "ingest_historical_replay",
    "ingest_record",
    "is_visible_at_cutoff",
]
