"""Versioned v1 point-in-time feature contracts shared identically by offline and online paths.

SECURITY & RESEARCH BOUNDARY:
- Strictly observable-only features (zero truth labels, seeds, scenario flags,
  future outcomes, or simulator-only coordinates).
- Missing and inapplicable fields remain explicitly ``None`` alongside explicit presence
  masks rather than being silently coerced to ``0.0``.
- Physical separation and implied minimum speed strictly follow ADR-13 / T04 and are
  NEVER computed from network endpoints or missing physical coordinates.
"""

from __future__ import annotations

import hashlib
import json
import math
from datetime import datetime
from typing import Annotated, Literal

from pydantic import Field, model_validator

from geofintrust.contracts.common import (
    ContractModel,
    EvidenceId,
    OpaqueRef,
    SourceId,
    TenantId,
    TraceId,
    UtcInstant,
)

FEATURE_SCHEMA_VERSION = "feat-1.0"
Sha256Hex = Annotated[str, Field(min_length=64, max_length=64, pattern=r"^[0-9a-f]{64}$")]

LocationSourceKind = Literal[
    "physical_estimate",
    "network_endpoint",
    "merchant_pos",
    "atm_terminal",
    "processor_event",
    "none",
]

ProxySignalCode = Literal["none", "possible", "confirmed", "unknown", "inapplicable"]


class PointInTimeFeatureVector(ContractModel):
    """Immutable point-in-time feature vector computed strictly from past visible evidence."""

    feature_schema_version: Literal["feat-1.0"] = FEATURE_SCHEMA_VERSION
    tenant_id: TenantId
    subject_ref: OpaqueRef
    source: SourceId
    event_id: EvidenceId
    event_type: str = Field(min_length=3, max_length=64)
    trace_id: TraceId
    session_ref: OpaqueRef | None = None
    intent_ref: OpaqueRef | None = None
    occurred_at: UtcInstant
    available_at: UtcInstant
    decision_at: UtcInstant

    # 1. History & cold-start context
    prior_event_count_total: int = Field(ge=0)
    prior_event_count_1h: int = Field(ge=0)
    prior_event_count_24h: int = Field(ge=0)
    prior_event_count_7d: int = Field(ge=0)
    is_cold_start: bool

    # 2. Past device enrollment & authentication context
    observed_device_present: bool
    device_seen_before: bool | None = None
    prior_distinct_devices_count: int = Field(ge=0)
    device_changed_from_prev_event: bool | None = None
    device_prior_event_count: int = Field(ge=0)
    auth_verification_level: int | None = Field(default=None, ge=1, le=3)
    auth_mfa_fresh: bool | None = None
    prior_failed_auth_count_1h: int = Field(ge=0)
    prior_recovery_event_count_24h: int = Field(ge=0)

    # 3. Financial amount deviations & beneficiary familiarity
    is_transfer_event: bool
    amount_minor: int | None = Field(default=None, gt=0)
    prior_transfer_count_30d: int = Field(ge=0)
    prior_transfer_mean_minor: float | None = Field(default=None, gt=0.0)
    amount_deviation_zscore: float | None = None
    amount_ratio_to_prior_mean: float | None = Field(default=None, gt=0.0)
    new_beneficiary_flag: bool | None = None
    beneficiary_prior_count: int | None = Field(default=None, ge=0)
    beneficiary_familiar: bool | None = None
    prior_distinct_intents_10m: int = Field(ge=0)

    # 4. Time gaps & temporal context
    seconds_since_prev_event: float | None = Field(default=None, ge=0.0)
    seconds_since_prev_session_event: float | None = Field(default=None, ge=0.0)
    availability_lag_seconds: float = Field(ge=0.0)
    utc_hour_of_day: int = Field(ge=0, le=23)
    is_nocturnal_utc: bool

    # 5. Observed region transitions & location source confidence (ADR-13 / T04 safe)
    location_source_kind: LocationSourceKind
    physical_position_present: bool
    physical_confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    physical_precision_meters: float | None = Field(default=None, ge=0.0)
    network_endpoint_present: bool
    proxy_signal_code: ProxySignalCode
    network_endpoint_seen_before: bool | None = None
    observed_region_transition_count_24h: int = Field(ge=0)
    conservative_physical_separation_meters: float | None = Field(default=None, ge=0.0)
    implied_min_physical_speed_mps: float | None = Field(default=None, ge=0.0)
    physical_speed_suppression_reason: str | None = Field(default=None, max_length=64)

    # Deterministic feature content digest for T06 & offline/online parity verification
    feature_sha256: Sha256Hex

    @model_validator(mode="after")
    def _check_finite_floats(self) -> PointInTimeFeatureVector:
        for field_name in type(self).model_fields:
            val = getattr(self, field_name)
            if isinstance(val, float) and not math.isfinite(val):
                raise ValueError(f"Feature field {field_name!r} must be finite (got {val!r})")
        return self

    def compute_feature_sha256(self) -> str:
        """Compute canonical SHA-256 matching ``PointInTimeFeatureExtractor``."""
        raw = self.model_dump(
            mode="python", exclude={"feature_schema_version", "feature_sha256"}
        )
        digest_payload = {
            k: (v.isoformat() if isinstance(v, datetime) else v) for k, v in raw.items()
        }
        encoded = json.dumps(
            digest_payload, sort_keys=True, separators=(",", ":"), allow_nan=False
        ).encode("utf-8")
        return hashlib.sha256(encoded).hexdigest()

    def verify_integrity(self) -> None:
        """Verify all float fields are finite and ``feature_sha256`` matches canonical fields."""
        for field_name in type(self).model_fields:
            val = getattr(self, field_name)
            if isinstance(val, float) and not math.isfinite(val):
                raise ValueError(f"Non-finite float in feature field {field_name!r}")
        if self.occurred_at > self.decision_at or self.available_at > self.decision_at:
            raise ValueError("Feature evidence is outside the decision cutoff")
        if self.implied_min_physical_speed_mps is not None and (
            self.location_source_kind == "network_endpoint"
            or not self.physical_position_present
            or self.physical_speed_suppression_reason is not None
            or self.physical_confidence is None
            or self.physical_confidence < 0.80
            or self.physical_precision_meters is None
            or self.conservative_physical_separation_meters is None
        ):
            raise ValueError("Physical speed requires unsuppressed physical evidence")
        expected = self.compute_feature_sha256()
        if self.feature_sha256 != expected:
            raise ValueError("PointInTimeFeatureVector feature_sha256 integrity verification failed")
