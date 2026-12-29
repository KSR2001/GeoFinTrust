"""Frozen v1 read-only case, feed-health, finding-resolution and trace response contracts."""

from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import BeforeValidator, Field, model_validator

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
    TraceId,
    UtcInstant,
    assert_no_secret_fields,
)
from geofintrust.contracts.governance import (
    ControlAssessmentRecord,
    DecisionRecord,
    EvidencePointer,
    QueryReceiptRecord,
)


def _to_tuple(value: Any) -> Any:
    if isinstance(value, (list, tuple)):
        return tuple(value)
    return value


Sha256Hex = Annotated[str, Field(min_length=64, max_length=64, pattern=r"^[0-9a-f]{64}$")]
CompletenessSummary = Literal[
    "complete_for_cutoff",
    "fresh_partial_coverage",
    "partial_or_stale",
    "incomplete_unknown",
]


class CaseTraceBinding(ContractModel):
    """Server-owned tenant-scoped binding linking a canonical case ID to its trace ID."""

    tenant_id: TenantId
    case_id: EvidenceId
    trace_id: TraceId


class CasePolicyContext(ContractModel):
    """Declared policy metadata attached to a read-only case response."""

    policy_revision: PolicyRevision
    policy_status: Literal["declared_example", "unmapped"]
    effective_from: UtcInstant | None = None
    effective_until: UtcInstant | None = None
    scope: str = Field(min_length=3, max_length=256)
    runbook_revision: PolicyRevision
    rule_engine_version: str = Field(min_length=1, max_length=64)


class CaseSourceWatermark(ContractModel):
    """Historical point-in-time completeness watermark for a single source at ``as_of``."""

    source: SourceId
    source_role: Literal["identity", "network", "bank", "verification", "additional"]
    as_of: UtcInstant
    completeness_status: Literal["unknown", "confirmed", "stale"]
    complete_through_at: UtcInstant | None = None
    confirmed_at: UtcInstant | None = None
    available_at: UtcInstant | None = None
    manifest_ref: str | None = Field(default=None, min_length=1, max_length=128)
    freshness_budget_seconds: int | None = Field(default=None, ge=0, le=86_400)
    is_stale_for_budget: bool = False
    covers_cutoff: bool = False
    coverage_gap_seconds: float | None = Field(default=None, ge=0.0)

    @model_validator(mode="after")
    def _check_coverage_semantics(self) -> CaseSourceWatermark:
        if self.complete_through_at is None:
            if self.covers_cutoff or self.coverage_gap_seconds is not None:
                raise ValueError(
                    "Unconfirmed watermark with complete_through_at=None cannot cover cutoff "
                    "or declare numeric coverage_gap_seconds"
                )
        else:
            if self.covers_cutoff and (
                self.completeness_status != "confirmed"
                or self.is_stale_for_budget
                or self.complete_through_at < self.as_of
                or self.coverage_gap_seconds != 0.0
            ):
                raise ValueError(
                    "covers_cutoff=True requires confirmed, non-stale completeness "
                    "with complete_through_at >= as_of and zero coverage gap"
                )
            if self.complete_through_at < self.as_of and (
                self.coverage_gap_seconds is None or self.coverage_gap_seconds <= 0.0
            ):
                raise ValueError(
                    "coverage_gap_seconds must be positive when complete_through_at < as_of"
                )
        return self


class CaseTimelineEntry(ContractModel):
    """Chronological factual entry tied to a persisted observable event."""

    evidence_id: EvidenceId
    source: SourceId
    event_type: str = Field(min_length=3, max_length=64)
    occurred_at: UtcInstant
    received_at: UtcInstant
    available_at: UtcInstant
    trace_id: TraceId
    subject_ref: OpaqueRef
    session_ref: OpaqueRef | None = None
    intent_ref: OpaqueRef | None = None
    payload_sha256: Sha256Hex
    summary: str = Field(min_length=3, max_length=256)


class CaseEvidenceReference(ContractModel):
    """Immutable evidence pointer paired with trace, availability and payload integrity metadata."""

    pointer: EvidencePointer
    trace_id: TraceId
    available_at: UtcInstant
    payload_sha256: Sha256Hex


class CaseIdentitySummary(ContractModel):
    """Factual summary of visible identity session events at ``as_of``."""

    status: Literal["observed", "unknown"]
    subject_ref: OpaqueRef | None = None
    session_ref: OpaqueRef | None = None
    verification_class: Literal["aal1", "aal2", "aal3", "unknown"] = "unknown"
    auth_result: Literal["succeeded", "failed", "challenged", "revoked", "unknown"] = "unknown"
    observed_device_ref: OpaqueRef | None = None
    mfa_fresh: bool | None = None
    recovery_or_revocation_observed: bool = False
    evidence_ids: ImmutableEvidenceIds = ()


class CaseObservationsSummary(ContractModel):
    """Factual summary of visible network and physical observations with explicit uncertainty."""

    network_observation_status: Literal["observed", "unknown"]
    physical_location_status: Literal["observed", "unknown"]
    physical_travel_status: Literal["unestablished", "observed_physical"]
    network_endpoints: ImmutableStrTuple = ()
    proxy_signal: Literal["none", "possible", "confirmed", "unknown"] = "unknown"
    observed_device_refs: ImmutableStrTuple = ()
    evidence_ids: ImmutableEvidenceIds = ()

    @model_validator(mode="after")
    def _check_geo_discipline(self) -> CaseObservationsSummary:
        if (
            self.physical_location_status == "unknown"
            and self.physical_travel_status != "unestablished"
        ):
            raise ValueError(
                "physical_travel_status must remain 'unestablished' when physical location is unknown"
            )
        return self


class CaseTransferSummary(ContractModel):
    """Factual summary of visible transfer intent, confirmation and execution events at ``as_of``."""

    status: Literal["requested", "confirmed", "posted", "refused", "reversed", "unknown"]
    intent_ref: OpaqueRef | None = None
    intent_version: int | None = Field(default=None, ge=1, le=1000)
    account_ref: OpaqueRef | None = None
    beneficiary_ref: OpaqueRef | None = None
    amount_minor: int | None = Field(default=None, gt=0)
    currency: str | None = Field(default=None, min_length=3, max_length=3)
    channel: Literal["web", "mobile", "api", "branch_sim"] | None = None
    new_beneficiary: bool | None = None
    intent_binding_consistent: bool | None = None
    verification_matched: bool | None = None
    evidence_ids: ImmutableEvidenceIds = ()


class CaseQualityFindingAliasRef(ContractModel):
    """Historical consolidated finding alias separating detection time from consolidation time."""

    historical_finding_id: EvidenceId
    original_detected_at: UtcInstant
    consolidated_at: UtcInstant
    consolidation_migration: str = Field(min_length=3, max_length=64)


class CaseQualityFindingRef(ContractModel):
    """Immutable point-in-time conflict finding facts visible at ``as_of``."""

    finding_id: EvidenceId
    source: SourceId
    event_id: EvidenceId
    finding_type: str = Field(min_length=3, max_length=64)
    detected_at: UtcInstant
    existing_payload_sha256: Sha256Hex
    conflicting_payload_sha256: Sha256Hex
    historical_finding_ids: ImmutableEvidenceIds = ()
    historical_aliases: Annotated[
        tuple[CaseQualityFindingAliasRef, ...], BeforeValidator(_to_tuple)
    ] = ()

    @model_validator(mode="after")
    def _check_alias_consistency(self) -> CaseQualityFindingRef:
        if self.historical_finding_ids != self.alias_ids():
            raise ValueError("historical_finding_ids must match historical_aliases ordering exactly")
        return self

    def alias_ids(self) -> tuple[str, ...]:
        return tuple(a.historical_finding_id for a in self.historical_aliases)


class MissingEvidenceGap(ContractModel):
    """Explicit gap describing missing, delayed, stale or unconfirmed evidence."""

    gap_code: str = Field(min_length=3, max_length=64)
    description: str = Field(min_length=3, max_length=256)
    owner_role: str = Field(min_length=2, max_length=64)
    source: SourceId | None = None


class NextStepRecommendation(ContractModel):
    """Advisory next step bound to a runbook revision and accountable human owner."""

    runbook_revision: PolicyRevision
    step: str = Field(min_length=3, max_length=256)
    owner_role: str = Field(min_length=2, max_length=64)
    requires_human_authorization: bool = True


class CaseResponse(ContractModel):
    """Frozen read-only Phase 04/04A case response shared identically by CLI and HTTP."""

    schema_version: Literal["1.0"] = SCHEMA_VERSION_V1
    mode: Literal["synthetic"] = "synthetic"
    environment: Literal["synthetic_local"] = "synthetic_local"
    tenant_id: TenantId
    case_id: EvidenceId
    trace_id: TraceId
    as_of: UtcInstant
    policy: CasePolicyContext
    source_watermarks: Annotated[tuple[CaseSourceWatermark, ...], BeforeValidator(_to_tuple)]
    effective_complete_through_at: UtcInstant | None = None
    completeness_summary: CompletenessSummary
    identity_summary: CaseIdentitySummary
    observations_summary: CaseObservationsSummary
    transfer_summary: CaseTransferSummary
    timeline: Annotated[tuple[CaseTimelineEntry, ...], BeforeValidator(_to_tuple)]
    evidence_pointers: Annotated[tuple[CaseEvidenceReference, ...], BeforeValidator(_to_tuple)]
    decision: DecisionRecord
    control_assessments: Annotated[tuple[ControlAssessmentRecord, ...], BeforeValidator(_to_tuple)]
    quality_findings: Annotated[tuple[CaseQualityFindingRef, ...], BeforeValidator(_to_tuple)] = ()
    missing_evidence: Annotated[tuple[MissingEvidenceGap, ...], BeforeValidator(_to_tuple)] = ()
    next_steps: Annotated[tuple[NextStepRecommendation, ...], BeforeValidator(_to_tuple)] = ()
    physical_location_status: Literal["observed", "unknown"]
    physical_travel_status: Literal["unestablished", "observed_physical"]
    fraud_determination: Literal["undetermined"] = "undetermined"
    action_status: Literal["none"] = "none"
    actions_performed: ImmutableStrTuple = ()
    query_receipt: QueryReceiptRecord

    @model_validator(mode="after")
    def _check_contract_invariants(self) -> CaseResponse:
        if self.actions_performed:
            raise ValueError("Read-only case response cannot report performed actions")
        if self.physical_location_status != self.observations_summary.physical_location_status:
            raise ValueError("physical_location_status must match observations_summary")
        if self.physical_travel_status != self.observations_summary.physical_travel_status:
            raise ValueError("physical_travel_status must match observations_summary")
        if self.completeness_summary == "complete_for_cutoff" and (
            self.effective_complete_through_at is None
            or self.effective_complete_through_at < self.as_of
        ):
            raise ValueError(
                "completeness_summary='complete_for_cutoff' requires "
                "effective_complete_through_at >= as_of"
            )
        if self.query_receipt.tenant_id != self.tenant_id:
            raise ValueError("query_receipt tenant_id must match case tenant_id")
        if self.query_receipt.case_id != self.case_id:
            raise ValueError("query_receipt case_id must match case_id")
        if self.query_receipt.as_of != self.as_of:
            raise ValueError("query_receipt as_of must match case as_of")
        assert_no_secret_fields(self.model_dump(mode="json"))
        return self


class FeedHealthResponse(ContractModel):
    """Read-only per-source completeness health view shared identically by CLI and HTTP."""

    schema_version: Literal["1.0"] = SCHEMA_VERSION_V1
    mode: Literal["synthetic"] = "synthetic"
    tenant_id: TenantId
    as_of: UtcInstant
    queried_at: UtcInstant
    effective_complete_through_at: UtcInstant | None = None
    completeness_summary: CompletenessSummary
    covers_cutoff: bool = False
    feeds: Annotated[tuple[CaseSourceWatermark, ...], BeforeValidator(_to_tuple)]

    @model_validator(mode="after")
    def _check_times(self) -> FeedHealthResponse:
        if self.as_of > self.queried_at:
            raise ValueError("as_of cannot exceed queried_at")
        if self.completeness_summary == "complete_for_cutoff" and (
            self.effective_complete_through_at is None
            or self.effective_complete_through_at < self.as_of
        ):
            raise ValueError(
                "completeness_summary='complete_for_cutoff' requires "
                "effective_complete_through_at >= as_of"
            )
        if self.covers_cutoff != (self.completeness_summary == "complete_for_cutoff"):
            raise ValueError("covers_cutoff must agree with completeness_summary")
        assert_no_secret_fields(self.model_dump(mode="json"))
        return self


class ResolvedQualityFindingResponse(ContractModel):
    """Read-only alias-aware quality finding view shared identically by CLI and HTTP."""

    schema_version: Literal["1.0"] = SCHEMA_VERSION_V1
    tenant_id: TenantId
    queried_finding_id: EvidenceId
    canonical_finding_id: EvidenceId
    resolved_via_alias: bool
    source: SourceId
    event_id: EvidenceId
    finding_type: str = Field(min_length=3, max_length=64)
    detected_at: UtcInstant
    last_seen_at: UtcInstant
    occurrence_count: int = Field(ge=1)
    status: str = Field(min_length=2, max_length=32)
    existing_payload_sha256: Sha256Hex
    conflicting_payload_sha256: Sha256Hex
    historical_finding_ids: ImmutableEvidenceIds = ()
    alias_original_detected_at: UtcInstant | None = None
    alias_original_status: str | None = None
    alias_consolidated_at: UtcInstant | None = None
    alias_consolidation_migration: str | None = None

    @model_validator(mode="after")
    def _check_redaction(self) -> ResolvedQualityFindingResponse:
        assert_no_secret_fields(self.model_dump(mode="json"))
        return self


class LayerTraceStep(ContractModel):
    """Trace record proving one request flowed cleanly through a single architectural layer."""

    layer: Literal[
        "validation",
        "storage",
        "point_in_time_read",
        "deterministic_rules",
        "read_only_case_response",
    ]
    status: Literal["ok", "quarantined", "conflict"]
    detail: str = Field(min_length=3, max_length=256)
    evidence_ids: ImmutableEvidenceIds = ()


class VerticalSliceTraceReceipt(ContractModel):
    """End-to-end trace receipt across validation, storage, rules, pointers and case output."""

    schema_version: Literal["1.0"] = SCHEMA_VERSION_V1
    tenant_id: TenantId
    case_id: EvidenceId
    trace_id: TraceId
    as_of: UtcInstant
    policy_revision: PolicyRevision
    ingested_statuses: ImmutableStrTuple = ()
    visible_evidence_ids: ImmutableEvidenceIds = ()
    decision_id: EvidenceId
    query_receipt_id: EvidenceId
    layers: Annotated[tuple[LayerTraceStep, ...], BeforeValidator(_to_tuple)]
