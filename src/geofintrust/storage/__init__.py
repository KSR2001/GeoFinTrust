"""PostgreSQL/PostGIS storage layer with verified tenant context, RLS and atomic outbox.

Evaluation-only truth storage lives in ``geofintrust.storage.truth_store`` and
is intentionally NOT exported here so application and feature readers never
import ground-truth persistence helpers.
"""

from geofintrust.storage.context import (
    CrossTenantContextError,
    TenantContextAuthority,
    TenantExecutionContext,
    UnauthorizedContextError,
    decode_execution_context,
    encode_execution_context,
)
from geofintrust.storage.fingerprint import canonical_payload_sha256
from geofintrust.storage.models import METADATA, GeographyPoint
from geofintrust.storage.repository import (
    ALLOWED_PURGE_REASONS,
    ConfigRepository,
    PurgeReasonCode,
    ReaderRepository,
    ReconciliationReport,
    SourceCompletenessSnapshot,
    StorageRepository,
    StoreOutcome,
)
from geofintrust.storage.roles import apply_role_grants, provision_scoped_roles

__all__ = [
    "ALLOWED_PURGE_REASONS",
    "METADATA",
    "ConfigRepository",
    "CrossTenantContextError",
    "GeographyPoint",
    "PurgeReasonCode",
    "ReaderRepository",
    "ReconciliationReport",
    "SourceCompletenessSnapshot",
    "StorageRepository",
    "StoreOutcome",
    "TenantContextAuthority",
    "TenantExecutionContext",
    "UnauthorizedContextError",
    "apply_role_grants",
    "canonical_payload_sha256",
    "decode_execution_context",
    "encode_execution_context",
    "provision_scoped_roles",
]
