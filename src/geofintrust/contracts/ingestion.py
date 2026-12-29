"""Authenticated v1 ingestion gateway validation, historical replay and redacted quarantine."""

from __future__ import annotations

import json
import re
import uuid
from datetime import datetime, timedelta
from typing import Any, Literal

from pydantic import Field, ValidationError, model_validator

from geofintrust.contracts.common import (
    ALLOWED_CURRENCIES,
    MAX_PAYLOAD_BYTES,
    SCHEMA_VERSION_V1,
    ContractModel,
    OpaqueRef,
    SecretFieldError,
    SourceId,
    TenantId,
    UtcInstant,
    assert_no_secret_fields,
)
from geofintrust.contracts.events import (
    AuthenticationEvent,
    ObservationRecord,
    TransferIntentEvent,
)

ObservableEvent = AuthenticationEvent | ObservationRecord | TransferIntentEvent

QuarantineReason = Literal[
    "PAYLOAD_TOO_LARGE",
    "MALFORMED_PAYLOAD",
    "UNSUPPORTED_SCHEMA_VERSION",
    "TENANT_MISMATCH",
    "SOURCE_MISMATCH",
    "FORBIDDEN_SECRET_FIELD",
    "AMBIGUOUS_CURRENCY",
    "INVALID_TIMESTAMP",
    "UNSUPPORTED_EVENT_TYPE",
    "SCHEMA_VALIDATION_ERROR",
]

_AUTH_TYPES = frozenset(
    {
        "auth.login",
        "auth.step_up",
        "auth.recovery_requested",
        "auth.recovery_completed",
        "auth.session_revoked",
    }
)
_OBS_TYPES = frozenset(
    {
        "network.endpoint",
        "physical.estimate",
        "atm.terminal",
        "merchant.pos",
        "processor.event",
    }
)
_TRANSFER_TYPES = frozenset(
    {
        "transfer.requested",
        "transfer.confirmed",
        "transfer.posted",
        "transfer.refused",
        "transfer.reversed",
    }
)
_SAFE_ID_RE = re.compile(r"^[A-Z0-9][A-Z0-9_-]{1,63}$")
_TIMESTAMP_FIELDS = frozenset({"occurred_at", "received_at", "available_at", "expires_at"})
# Allow event_id_hint strictly for authenticated in-tenant, in-source, v1, secret-free payloads
# that failed narrow content validation; suppress for oversized, cross-tenant, spoofed-source,
# unknown-version, unknown-type, malformed, or secret-bearing inputs.
_HINT_ALLOWED_REASONS: frozenset[str] = frozenset(
    {"AMBIGUOUS_CURRENCY", "INVALID_TIMESTAMP", "SCHEMA_VALIDATION_ERROR"}
)


class IngestionContext(ContractModel):
    """Server-derived authentication context for live gateway ingestion.

    ``received_at`` is strictly gateway-authoritative and ``feature_available_at``
    is independently governed by the platform (never by untrusted payloads).
    """

    tenant_id: TenantId
    authenticated_source: SourceId
    received_at: UtcInstant
    feature_available_at: UtcInstant | None = None
    max_payload_bytes: int = Field(default=MAX_PAYLOAD_BYTES, ge=256, le=MAX_PAYLOAD_BYTES)

    @model_validator(mode="after")
    def _check_availability(self) -> IngestionContext:
        if self.feature_available_at is not None and self.feature_available_at < self.received_at:
            raise ValueError("feature_available_at cannot precede gateway received_at")
        return self

    @property
    def effective_available_at(self) -> datetime:
        return self.feature_available_at if self.feature_available_at is not None else self.received_at


class HistoricalReplayContext(ContractModel):
    """Explicitly trusted historical replay context preserving validated historical timestamps.

    Must only be constructed by an authorized offline replay or backfill process.
    """

    tenant_id: TenantId
    authenticated_source: SourceId
    replay_authority: OpaqueRef
    replay_run_id: OpaqueRef
    replayed_at: UtcInstant
    feature_available_at: UtcInstant | None = None
    feature_availability_lag_seconds: int = Field(default=0, ge=0, le=86_400)
    max_payload_bytes: int = Field(default=MAX_PAYLOAD_BYTES, ge=256, le=MAX_PAYLOAD_BYTES)


class QuarantineRecord(ContractModel):
    """Minimal redacted quarantine pointer (never echoes untrusted field names or secret values)."""

    schema_version: Literal["1.0"] = SCHEMA_VERSION_V1
    quarantine_id: str = Field(min_length=6, max_length=64)
    tenant_id: TenantId
    authenticated_source: SourceId
    received_at: UtcInstant
    event_id_hint: str | None = None
    reason_code: QuarantineReason
    error_summary: str = Field(min_length=3, max_length=256)
    disposition: Literal["quarantined"] = "quarantined"


class IngestionResult(ContractModel):
    """Discriminated ingestion outcome."""

    status: Literal["accepted", "quarantined"]
    record: ObservableEvent | None = None
    quarantine: QuarantineRecord | None = None


def _safe_event_id_hint(raw: Any, *, reason: QuarantineReason) -> str | None:
    if reason not in _HINT_ALLOWED_REASONS or not isinstance(raw, dict):
        return None
    cand = raw.get("event_id")
    if isinstance(cand, str) and _SAFE_ID_RE.fullmatch(cand):
        return cand
    return None


def _quarantine(
    tenant_id: str,
    authenticated_source: str,
    received_at: datetime,
    raw: Any,
    reason: QuarantineReason,
    summary: str,
) -> IngestionResult:
    q = QuarantineRecord(
        quarantine_id="Q-" + uuid.uuid4().hex[:12].upper(),
        tenant_id=tenant_id,
        authenticated_source=authenticated_source,
        received_at=received_at,
        event_id_hint=_safe_event_id_hint(raw, reason=reason),
        reason_code=reason,
        error_summary=summary[:256],
    )
    return IngestionResult(status="quarantined", quarantine=q)


def _sanitized_validation_summary(
    exc: ValidationError,
    model_cls: type[ObservableEvent],
) -> tuple[QuarantineReason, str]:
    """Build a strictly allowlisted diagnostic summary free of untrusted keys or values."""
    known_fields = frozenset(model_cls.model_fields)
    categories: set[str] = set()
    has_timestamp_err = False

    for err in exc.errors():
        err_type = str(err.get("type", ""))
        loc = err.get("loc", ())
        msg = str(err.get("msg", ""))
        top = str(loc[0]) if loc else ""

        if err_type == "extra_forbidden" or (top and top not in known_fields):
            categories.add("unexpected_field")
        elif top in known_fields:
            categories.add(top)
            if top in _TIMESTAMP_FIELDS or "UTC" in msg:
                has_timestamp_err = True
        else:
            categories.add("model_invariant")
            if any(
                tok in msg
                for tok in ("occurred_at", "received_at", "available_at", "expires_at", "UTC")
            ):
                has_timestamp_err = True

    reason: QuarantineReason = "INVALID_TIMESTAMP" if has_timestamp_err else "SCHEMA_VALIDATION_ERROR"
    ordered = ", ".join(sorted(categories)) or "model_invariant"
    return reason, f"Validation failed for categories: {ordered}"


def _preflight_common(
    raw_payload: Any,
    *,
    tenant_id: str,
    authenticated_source: str,
    audit_received_at: datetime,
    max_payload_bytes: int,
) -> tuple[type[ObservableEvent] | None, IngestionResult | None]:
    if not isinstance(raw_payload, dict):
        return None, _quarantine(
            tenant_id,
            authenticated_source,
            audit_received_at,
            None,
            "MALFORMED_PAYLOAD",
            "Payload must be a JSON object",
        )

    try:
        serialized = json.dumps(raw_payload, default=str).encode("utf-8")
    except (TypeError, ValueError):
        return None, _quarantine(
            tenant_id,
            authenticated_source,
            audit_received_at,
            None,
            "MALFORMED_PAYLOAD",
            "Payload is not serializable",
        )
    if len(serialized) > max_payload_bytes:
        return None, _quarantine(
            tenant_id,
            authenticated_source,
            audit_received_at,
            raw_payload,
            "PAYLOAD_TOO_LARGE",
            f"Payload exceeded {max_payload_bytes} byte limit",
        )

    # Scan for forbidden secret keys & values BEFORE any schema inspection.
    try:
        assert_no_secret_fields(raw_payload)
    except SecretFieldError as exc:
        return None, _quarantine(
            tenant_id,
            authenticated_source,
            audit_received_at,
            raw_payload,
            "FORBIDDEN_SECRET_FIELD",
            str(exc),
        )

    version = raw_payload.get("schema_version")
    if not isinstance(version, str) or version != SCHEMA_VERSION_V1:
        return None, _quarantine(
            tenant_id,
            authenticated_source,
            audit_received_at,
            raw_payload,
            "UNSUPPORTED_SCHEMA_VERSION",
            f"Unsupported or missing schema_version (expected {SCHEMA_VERSION_V1})",
        )

    declared_tenant = raw_payload.get("tenant_id")
    if declared_tenant is not None and (
        not isinstance(declared_tenant, str) or declared_tenant != tenant_id
    ):
        return None, _quarantine(
            tenant_id,
            authenticated_source,
            audit_received_at,
            raw_payload,
            "TENANT_MISMATCH",
            "Payload tenant_id does not match authenticated gateway tenant",
        )

    declared_source = raw_payload.get("source")
    if declared_source is not None and (
        not isinstance(declared_source, str) or declared_source != authenticated_source
    ):
        return None, _quarantine(
            tenant_id,
            authenticated_source,
            audit_received_at,
            raw_payload,
            "SOURCE_MISMATCH",
            "Payload source does not match authenticated gateway source",
        )

    event_type = raw_payload.get("event_type")
    if not isinstance(event_type, str):
        return None, _quarantine(
            tenant_id,
            authenticated_source,
            audit_received_at,
            raw_payload,
            "UNSUPPORTED_EVENT_TYPE",
            "event_type must be a supported v1 string identifier",
        )
    if event_type in _AUTH_TYPES:
        model_cls: type[ObservableEvent] = AuthenticationEvent
    elif event_type in _OBS_TYPES:
        model_cls = ObservationRecord
    elif event_type in _TRANSFER_TYPES:
        model_cls = TransferIntentEvent
    else:
        return None, _quarantine(
            tenant_id,
            authenticated_source,
            audit_received_at,
            raw_payload,
            "UNSUPPORTED_EVENT_TYPE",
            "Unknown or unsupported v1 event_type",
        )

    if "currency" in raw_payload:
        cur = raw_payload.get("currency")
        if not isinstance(cur, str) or cur not in ALLOWED_CURRENCIES:
            return None, _quarantine(
                tenant_id,
                authenticated_source,
                audit_received_at,
                raw_payload,
                "AMBIGUOUS_CURRENCY",
                "Currency must be an explicit allowlisted uppercase ISO-4217 code",
            )

    return model_cls, None


def ingest_record(raw_payload: Any, context: IngestionContext) -> IngestionResult:
    """Validate an untrusted live v1 payload using gateway-authoritative timestamps.

    ``tenant_id``, ``source``, ``received_at`` and ``available_at`` are stamped
    authoritatively from ``context`` and can never be overridden by untrusted payloads.
    """
    if not isinstance(context, IngestionContext):
        raise TypeError("ingest_record requires an IngestionContext")

    model_cls, failure = _preflight_common(
        raw_payload,
        tenant_id=context.tenant_id,
        authenticated_source=context.authenticated_source,
        audit_received_at=context.received_at,
        max_payload_bytes=context.max_payload_bytes,
    )
    if failure is not None or model_cls is None:
        assert failure is not None
        return failure

    normalized = dict(raw_payload)
    normalized["tenant_id"] = context.tenant_id
    normalized["source"] = context.authenticated_source
    # Gateway-authoritative receive and independently governed feature availability times.
    normalized["received_at"] = context.received_at
    normalized["available_at"] = context.effective_available_at

    try:
        validated = model_cls.model_validate(normalized)
    except ValidationError as exc:
        reason, summary = _sanitized_validation_summary(exc, model_cls)
        return _quarantine(
            context.tenant_id,
            context.authenticated_source,
            context.received_at,
            raw_payload,
            reason,
            summary,
        )

    return IngestionResult(status="accepted", record=validated)


def ingest_historical_replay(
    raw_payload: Any,
    replay_context: HistoricalReplayContext,
) -> IngestionResult:
    """Validate a trusted historical archive record under an explicit replay authority.

    Requires valid historical ``received_at <= replay_context.replayed_at`` and applies
    independently governed feature availability rules (explicit override, configured lag,
    or validated historical ``available_at >= received_at``).
    """
    if not isinstance(replay_context, HistoricalReplayContext):
        raise TypeError("ingest_historical_replay requires a HistoricalReplayContext")

    model_cls, failure = _preflight_common(
        raw_payload,
        tenant_id=replay_context.tenant_id,
        authenticated_source=replay_context.authenticated_source,
        audit_received_at=replay_context.replayed_at,
        max_payload_bytes=replay_context.max_payload_bytes,
    )
    if failure is not None or model_cls is None:
        assert failure is not None
        return failure

    if "received_at" not in raw_payload or raw_payload.get("received_at") is None:
        return _quarantine(
            replay_context.tenant_id,
            replay_context.authenticated_source,
            replay_context.replayed_at,
            raw_payload,
            "INVALID_TIMESTAMP",
            "Historical replay requires an explicit historical received_at timestamp",
        )

    normalized = dict(raw_payload)
    normalized["tenant_id"] = replay_context.tenant_id
    normalized["source"] = replay_context.authenticated_source

    # Governed feature availability resolution for historical replay.
    if replay_context.feature_available_at is not None:
        normalized["available_at"] = replay_context.feature_available_at
    elif "available_at" not in normalized or normalized.get("available_at") is None:
        normalized["available_at"] = normalized["received_at"]

    try:
        validated = model_cls.model_validate(normalized)
    except ValidationError as exc:
        reason, summary = _sanitized_validation_summary(exc, model_cls)
        return _quarantine(
            replay_context.tenant_id,
            replay_context.authenticated_source,
            replay_context.replayed_at,
            raw_payload,
            reason,
            summary,
        )

    if validated.received_at > replay_context.replayed_at:
        return _quarantine(
            replay_context.tenant_id,
            replay_context.authenticated_source,
            replay_context.replayed_at,
            raw_payload,
            "INVALID_TIMESTAMP",
            "Historical received_at cannot exceed replay_context.replayed_at",
        )

    if replay_context.feature_available_at is None and replay_context.feature_availability_lag_seconds > 0:
        min_avail = validated.received_at + timedelta(
            seconds=replay_context.feature_availability_lag_seconds
        )
        if validated.available_at < min_avail:
            validated = validated.model_copy(update={"available_at": min_avail})

    return IngestionResult(status="accepted", record=validated)
