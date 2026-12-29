"""Isolated evaluation-only simulation truth and delayed outcome contracts.

SECURITY BOUNDARY: This module must NEVER be imported by online ingestion,
feature extraction, serving inference, or operational UI modules. Only isolated
offline evaluation harnesses may read these records.
"""

from __future__ import annotations

from typing import ClassVar, Literal

from pydantic import Field, model_validator

from geofintrust.contracts.common import (
    SCHEMA_VERSION_V1,
    ContractModel,
    EvidenceId,
    OpaqueRef,
    SourceId,
    TenantId,
    UtcInstant,
)


class LaterOutcomeRecord(ContractModel):
    """Retrospective adjudicated outcome, unavailable to earlier predictions."""

    _evaluation_only: ClassVar[bool] = True

    schema_version: Literal["1.0"] = SCHEMA_VERSION_V1
    outcome_id: EvidenceId
    tenant_id: TenantId
    subject_ref: OpaqueRef
    intent_ref: OpaqueRef
    source: SourceId
    effective_at: UtcInstant
    observed_at: UtcInstant
    label: Literal["legitimate", "fraud", "compromise", "disputed", "unadjudicated"]
    label_confidence: float = Field(ge=0.0, le=1.0)
    dispute_window_days: int = Field(ge=0, le=365)

    @model_validator(mode="after")
    def _check_order(self) -> LaterOutcomeRecord:
        if self.observed_at < self.effective_at:
            raise ValueError("observed_at cannot precede effective_at")
        return self


class SimulationTruthRecord(ContractModel):
    """Private simulator ground truth strictly isolated from observable features."""

    _evaluation_only: ClassVar[bool] = True

    schema_version: Literal["1.0"] = SCHEMA_VERSION_V1
    truth_id: EvidenceId
    tenant_id: TenantId
    subject_ref: OpaqueRef
    simulator_clock: UtcInstant
    seed_id: str = Field(min_length=1, max_length=64)
    scenario_name: str = Field(min_length=1, max_length=64)
    is_compromised_truth: bool
    is_fraud_truth: bool
    true_longitude: float = Field(ge=-180.0, le=180.0)
    true_latitude: float = Field(ge=-90.0, le=90.0)
    incident_truth_id: EvidenceId | None = None
