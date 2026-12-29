"""Versioned v1 decision, evidence, control assessment, incident and query-receipt contracts."""

from __future__ import annotations

from typing import Literal

from pydantic import Field, model_validator

from geofintrust.contracts.common import (
    SCHEMA_VERSION_V1,
    ContractModel,
    EvidenceId,
    ImmutableEvidenceIds,
    ImmutableStrTuple,
    OpaqueRef,
    PolicyRevision,
    SourceId,
    TenantId,
    UtcInstant,
    assert_no_secret_fields,
)

ControlOutcome = Literal[
    "PASS",
    "FAIL",
    "INSUFFICIENT_EVIDENCE",
    "CONFLICT",
    "NOT_APPLICABLE",
    "UNMAPPED",
    "MANUAL_REVIEW",
]


class EvidencePointer(ContractModel):
    """Immutable pointer to a tenant-scoped evidence record."""

    schema_version: Literal["1.0"] = SCHEMA_VERSION_V1
    evidence_id: EvidenceId
    tenant_id: TenantId
    source: SourceId
    record_kind: str = Field(min_length=3, max_length=64)
    occurred_at: UtcInstant
    received_at: UtcInstant
    sensitivity_class: Literal["public", "synthetic", "confidential", "restricted"]
    retention_class: Literal["short_triage", "standard_audit", "extended_regulatory"]

    @model_validator(mode="after")
    def _check_times(self) -> EvidencePointer:
        if self.occurred_at > self.received_at:
            raise ValueError("occurred_at cannot be later than received_at")
        return self


class DecisionRecord(ContractModel):
    """Point-in-time risk and policy decision receipt."""

    schema_version: Literal["1.0"] = SCHEMA_VERSION_V1
    decision_id: EvidenceId
    tenant_id: TenantId
    case_id: EvidenceId
    intent_ref: OpaqueRef | None = None
    evidence_ids: ImmutableEvidenceIds = Field(min_length=1, max_length=256)
    features_version: str = Field(min_length=1, max_length=64)
    decision_at: UtcInstant
    score_status: Literal["available", "unavailable", "degraded", "not_applicable"]
    score_kind: Literal["rule", "statistical", "ml", "none"]
    score_value: float | None = Field(default=None, ge=0.0, le=1.0)
    uncertainty: float | None = Field(default=None, ge=0.0, le=1.0)
    policy_revision: PolicyRevision
    decision: Literal["allow", "step_up", "review", "deny", "unavailable"]
    reason_codes: ImmutableStrTuple = Field(min_length=1, max_length=32)

    @model_validator(mode="after")
    def _check_score_semantics(self) -> DecisionRecord:
        if len(set(self.evidence_ids)) != len(self.evidence_ids):
            raise ValueError("evidence_ids must not contain duplicates")
        if any(not code.strip() for code in self.reason_codes) or len(
            set(self.reason_codes)
        ) != len(self.reason_codes):
            raise ValueError("reason_codes must be non-empty unique strings")
        if self.score_kind == "none":
            if self.score_status == "available" or self.score_value is not None or self.uncertainty is not None:
                raise ValueError("score_kind='none' cannot carry an available score or uncertainty")
        elif self.score_status == "available":
            if self.score_value is None:
                raise ValueError("score_value is required when score_status is available")
        else:
            if self.score_value is not None:
                raise ValueError(
                    "score_value must be None when score_status is not available "
                    "(never coerce missing scores to 0.0)"
                )
            if self.score_status in ("unavailable", "not_applicable") and self.uncertainty is not None:
                raise ValueError("uncertainty must be None when score is unavailable or not_applicable")
        assert_no_secret_fields(self.model_dump())
        return self


class ControlAssessmentRecord(ContractModel):
    """Effective-dated GRC control assessment bound to explicit evidence and population."""

    schema_version: Literal["1.0"] = SCHEMA_VERSION_V1
    assessment_id: EvidenceId
    tenant_id: TenantId
    control_id: EvidenceId
    policy_revision: PolicyRevision
    clause_locator: str = Field(min_length=1, max_length=64)
    effective_from: UtcInstant
    effective_until: UtcInstant
    scope: str = Field(min_length=3, max_length=256)
    population_count: int = Field(ge=0)
    period_start: UtcInstant
    period_end: UtcInstant
    evidence_ids: ImmutableEvidenceIds = Field(default=(), max_length=512)
    exception_ref: OpaqueRef | None = None
    test_version: str = Field(min_length=1, max_length=64)
    outcome: ControlOutcome
    reviewer_role: str = Field(min_length=2, max_length=64)
    assessed_at: UtcInstant

    @model_validator(mode="after")
    def _check_invariants(self) -> ControlAssessmentRecord:
        if self.effective_from >= self.effective_until:
            raise ValueError("effective_from must precede effective_until")
        if self.period_start > self.period_end:
            raise ValueError("period_start cannot exceed period_end")
        if self.assessed_at < self.period_end:
            raise ValueError("assessed_at cannot precede period_end")
        if len(set(self.evidence_ids)) != len(self.evidence_ids):
            raise ValueError("evidence_ids must not contain duplicates")
        if self.outcome not in ("NOT_APPLICABLE", "UNMAPPED") and (
            self.period_start < self.effective_from or self.period_end > self.effective_until
        ):
            raise ValueError("Assessed period falls outside policy effective window")
        if self.outcome in ("PASS", "FAIL") and (not self.evidence_ids or self.population_count == 0):
            raise ValueError("PASS and FAIL outcomes require non-empty evidence and positive population")
        if self.outcome == "CONFLICT" and not self.evidence_ids:
            raise ValueError("CONFLICT outcome requires at least one cited evidence record")
        assert_no_secret_fields(self.model_dump())
        return self


class IncidentRecord(ContractModel):
    """Operational investigation incident record (distinct from evaluation ground truth)."""

    schema_version: Literal["1.0"] = SCHEMA_VERSION_V1
    incident_id: EvidenceId
    tenant_id: TenantId
    case_id: EvidenceId
    opened_at: UtcInstant
    updated_at: UtcInstant
    window_start: UtcInstant
    window_end: UtcInstant
    category: Literal[
        "identity_compromise",
        "suspicious_session",
        "new_beneficiary_transfer",
        "device_inconsistency",
        "recovery_anomaly",
        "control_gap",
    ]
    severity: Literal["low", "medium", "high", "critical"]
    status: Literal["open", "under_review", "escalated", "closed"]
    evidence_ids: ImmutableEvidenceIds = Field(min_length=1, max_length=256)
    owner_role: str = Field(min_length=2, max_length=64)
    provenance: str = Field(min_length=3, max_length=128)
    action_status: Literal["none", "draft_only", "confirmed_receipt"] = "none"

    @model_validator(mode="after")
    def _check_windows(self) -> IncidentRecord:
        if self.updated_at < self.opened_at:
            raise ValueError("updated_at cannot precede opened_at")
        if self.window_start > self.window_end:
            raise ValueError("window_start cannot exceed window_end")
        if self.window_end > self.updated_at:
            raise ValueError("window_end cannot exceed updated_at")
        if len(set(self.evidence_ids)) != len(self.evidence_ids):
            raise ValueError("evidence_ids must not contain duplicates")
        assert_no_secret_fields(self.model_dump())
        return self


class QueryReceiptRecord(ContractModel):
    """Redacted audit receipt for scoped operator or assistant queries."""

    schema_version: Literal["1.0"] = SCHEMA_VERSION_V1
    receipt_id: EvidenceId
    tenant_id: TenantId
    purpose: str = Field(min_length=3, max_length=128)
    subject_ref: OpaqueRef
    workload_id: OpaqueRef
    role_scope: str = Field(min_length=2, max_length=64)
    case_id: EvidenceId
    operation: str = Field(min_length=3, max_length=64)
    returned_field_classes: ImmutableStrTuple = Field(max_length=32)
    queried_at: UtcInstant
    as_of: UtcInstant
    result: Literal["allowed", "denied", "partial"]

    @model_validator(mode="after")
    def _check_redaction(self) -> QueryReceiptRecord:
        if self.as_of > self.queried_at:
            raise ValueError("as_of cutoff cannot exceed queried_at")
        if self.result == "denied" and self.returned_field_classes:
            raise ValueError("denied query receipt cannot return field classes")
        if any(not f.strip() for f in self.returned_field_classes) or len(
            set(self.returned_field_classes)
        ) != len(self.returned_field_classes):
            raise ValueError("returned_field_classes must be non-empty unique strings")
        assert_no_secret_fields(self.model_dump())
        return self
