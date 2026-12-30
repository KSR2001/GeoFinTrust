"""Versioned v1 observable event, authentication, observation and transfer contracts."""

from __future__ import annotations

import hashlib
import json
from types import MappingProxyType
from typing import Literal

from pydantic import Field, model_validator

from geofintrust.contracts.common import (
    SCHEMA_VERSION_V1,
    ContractModel,
    CurrencyCode,
    EvidenceId,
    ImmutableScalarAttrs,
    OpaqueRef,
    PositiveMinorAmount,
    SourceId,
    TenantId,
    TraceId,
    UtcInstant,
    assert_no_secret_fields,
)

ScalarAttr = str | int | float | bool | None


class EventEnvelope(ContractModel):
    """Common v1 normalized event envelope with deeply immutable attributes."""

    schema_version: Literal["1.0"] = SCHEMA_VERSION_V1
    tenant_id: TenantId
    source: SourceId
    event_id: EvidenceId
    event_type: str = Field(min_length=3, max_length=64, pattern=r"^[a-z][a-z0-9_.]*$")
    occurred_at: UtcInstant
    received_at: UtcInstant
    available_at: UtcInstant
    trace_id: TraceId
    subject_ref: OpaqueRef
    session_ref: OpaqueRef | None = None
    intent_ref: OpaqueRef | None = None
    attrs: ImmutableScalarAttrs = Field(default_factory=lambda: MappingProxyType({}))

    @model_validator(mode="after")
    def _check_invariants(self) -> EventEnvelope:
        if self.occurred_at > self.received_at:
            raise ValueError("occurred_at cannot be later than received_at")
        if self.available_at < self.received_at:
            raise ValueError("available_at cannot precede received_at")
        assert_no_secret_fields(self.attrs)
        return self


class AuthenticationEvent(ContractModel):
    """Normalized v1 authentication, step-up, recovery and session-lifecycle event."""

    schema_version: Literal["1.0"] = SCHEMA_VERSION_V1
    tenant_id: TenantId
    source: SourceId
    event_id: EvidenceId
    event_type: Literal[
        "auth.login",
        "auth.step_up",
        "auth.recovery_requested",
        "auth.recovery_completed",
        "auth.session_revoked",
    ]
    occurred_at: UtcInstant
    received_at: UtcInstant
    available_at: UtcInstant
    trace_id: TraceId
    issuer: str = Field(min_length=3, max_length=128)
    subject_ref: OpaqueRef
    session_ref: OpaqueRef
    verification_class: Literal["aal1", "aal2", "aal3"]
    result: Literal["succeeded", "failed", "challenged", "revoked"]
    observed_device_ref: OpaqueRef | None = None
    mfa_fresh: bool = False

    @model_validator(mode="after")
    def _check_invariants(self) -> AuthenticationEvent:
        if self.occurred_at > self.received_at:
            raise ValueError("occurred_at cannot be later than received_at")
        if self.available_at < self.received_at:
            raise ValueError("available_at cannot precede received_at")
        assert_no_secret_fields(self.model_dump())
        return self


class ObservationRecord(ContractModel):
    """Normalized v1 network or physical observation with explicit uncertainty."""

    schema_version: Literal["1.0"] = SCHEMA_VERSION_V1
    tenant_id: TenantId
    source: SourceId
    event_id: EvidenceId
    event_type: Literal[
        "network.endpoint",
        "physical.estimate",
        "atm.terminal",
        "merchant.pos",
        "processor.event",
    ]
    occurred_at: UtcInstant
    received_at: UtcInstant
    available_at: UtcInstant
    trace_id: TraceId
    subject_ref: OpaqueRef
    session_ref: OpaqueRef | None = None
    observed_device_ref: OpaqueRef | None = None
    endpoint_label: str | None = Field(default=None, min_length=1, max_length=128)
    proxy_signal: Literal["none", "possible", "confirmed", "unknown"] = "unknown"
    longitude: float | None = Field(default=None, ge=-180.0, le=180.0)
    latitude: float | None = Field(default=None, ge=-90.0, le=90.0)
    precision_meters: float | None = Field(default=None, ge=0.0, le=5_000_000.0)
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    physical_position_established: bool = False

    @model_validator(mode="after")
    def _check_invariants(self) -> ObservationRecord:
        if self.occurred_at > self.received_at:
            raise ValueError("occurred_at cannot be later than received_at")
        if self.available_at < self.received_at:
            raise ValueError("available_at cannot precede received_at")
        has_lon = self.longitude is not None
        has_lat = self.latitude is not None
        if has_lon != has_lat:
            raise ValueError("longitude and latitude must both be present or both be None")
        if self.event_type == "network.endpoint" and self.physical_position_established:
            raise ValueError("network.endpoint observations cannot establish physical position")
        if self.physical_position_established and not (has_lon and has_lat):
            raise ValueError("physical_position_established requires valid WGS 84 coordinates")
        assert_no_secret_fields(self.model_dump())
        return self


class TransferIntentEvent(ContractModel):
    """Normalized v1 transfer intent and lifecycle event with strict intent binding."""

    schema_version: Literal["1.0"] = SCHEMA_VERSION_V1
    tenant_id: TenantId
    source: SourceId
    event_id: EvidenceId
    event_type: Literal[
        "transfer.requested",
        "transfer.confirmed",
        "transfer.posted",
        "transfer.refused",
        "transfer.reversed",
    ]
    occurred_at: UtcInstant
    received_at: UtcInstant
    available_at: UtcInstant
    trace_id: TraceId
    subject_ref: OpaqueRef
    session_ref: OpaqueRef
    account_ref: OpaqueRef
    beneficiary_ref: OpaqueRef
    intent_ref: OpaqueRef
    intent_version: int = Field(ge=1, le=1000)
    amount_minor: PositiveMinorAmount
    currency: CurrencyCode
    channel: Literal["web", "mobile", "api", "branch_sim"]
    idempotency_key: OpaqueRef
    expires_at: UtcInstant
    new_beneficiary: bool = False

    @model_validator(mode="after")
    def _check_invariants(self) -> TransferIntentEvent:
        if self.occurred_at > self.received_at:
            raise ValueError("occurred_at cannot be later than received_at")
        if self.available_at < self.received_at:
            raise ValueError("available_at cannot precede received_at")
        # Expiry closes the authorization window. A refusal or compensating
        # reversal can be recorded later and must retain the original deadline.
        if self.event_type not in ("transfer.refused", "transfer.reversed") and self.expires_at <= self.occurred_at:
            raise ValueError("expires_at must be later than occurred_at for an active transfer")
        assert_no_secret_fields(self.model_dump())
        return self

    def intent_binding_digest(self) -> str:
        """Canonical SHA-256 binding over immutable payment intent attributes."""
        canonical = json.dumps(
            {
                "tenant_id": self.tenant_id,
                "account_ref": self.account_ref,
                "beneficiary_ref": self.beneficiary_ref,
                "intent_ref": self.intent_ref,
                "intent_version": self.intent_version,
                "amount_minor": self.amount_minor,
                "currency": self.currency,
            },
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
        return hashlib.sha256(canonical).hexdigest()

    def matches_intent(self, other: TransferIntentEvent) -> bool:
        """Return True only when tenant, account, payee, amount, currency and version match."""
        return self.intent_binding_digest() == other.intent_binding_digest()
