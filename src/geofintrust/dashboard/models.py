"""Versioned v1 read-only Phase 10 dashboard, replay (T05) and minimal export contracts.

SECURITY & RESEARCH BOUNDARY:
- Strictly observable, read-only models (zero truth labels, seeds, scenario flags,
  raw secrets, or live action execution fields).
- Every deterministic inference carries an explicit ``InferenceSourceTag``.
- Missing geographic evidence is represented explicitly via ``MissingGeoEvidenceItem``
  and never assigned fabricated coordinates.
"""

from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import BeforeValidator, Field, model_validator

from geofintrust.cases.models import (
    CaseResponse,
    CaseSourceWatermark,
    CaseTransferSummary,
    CompletenessSummary,
    MissingEvidenceGap,
    NextStepRecommendation,
    Sha256Hex,
)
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
from geofintrust.geography.coordinates import Wgs84Coordinate

DASHBOARD_CONTRACT_VERSION = "dash-1.0"
SYNTHETIC_DATA_BANNER = (
    "SYNTHETIC DEMONSTRATION DATA ONLY — Deterministic rules (DEMO-PAY@1); "
    "no live bank connection, no ML score, no operational action executed."
)


def _to_tuple(value: Any) -> Any:
    if isinstance(value, (list, tuple)):
        return tuple(value)
    return value


class InferenceSourceTag(ContractModel):
    """Explicit attribution for every deterministic inference displayed in the dashboard."""

    source_kind: Literal[
        "deterministic_rule_engine",
        "geography_context_service",
        "source_completeness_watermark",
        "observed_event_contract",
        "vpn_uncertainty_guidance",
    ]
    engine_or_dataset_version: str = Field(min_length=2, max_length=128)
    basis: str = Field(min_length=4, max_length=256)
    uses_ml_or_llm: Literal[False] = False


class UserPermissionsView(ContractModel):
    """Server-verified operator permissions derived solely from TenantExecutionContext."""

    principal_id: OpaqueRef
    tenant_id: TenantId
    role_scope: Literal["reader"] = "reader"
    purpose: str = Field(min_length=3, max_length=128)
    read_only: Literal[True] = True
    can_read_cases: Literal[True] = True
    can_replay_snapshots: Literal[True] = True
    can_export_minimal_case: Literal[True] = True
    can_view_evaluation_truth: Literal[False] = False
    can_execute_actions: Literal[False] = False
    session_clears_on_logout: Literal[True] = True


class MapPointFeature(ContractModel):
    """Coarse, role-filtered map feature with strict visual separation by observation type."""

    evidence_id: EvidenceId
    source: SourceId
    event_type: Literal[
        "network.endpoint",
        "physical.estimate",
        "atm.terminal",
        "merchant.pos",
        "processor.event",
    ]
    symbol_kind: Literal[
        "network_diamond",
        "physical_circle",
        "merchant_square",
        "atm_triangle",
        "processor_hexagon",
    ]
    label: str = Field(min_length=2, max_length=160)
    coordinate: Wgs84Coordinate
    coarsened: bool = True
    precision_meters: float | None = Field(default=None, ge=0.0, le=5_000_000.0)
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    proxy_signal: Literal["none", "possible", "confirmed", "unknown"] = "unknown"
    physical_position_established: bool = False
    in_regional_corridor: bool = True
    international_inset: bool = False
    occurred_at: UtcInstant
    received_at: UtcInstant
    available_at: UtcInstant
    observed_device_ref: OpaqueRef | None = None
    inference_source: str = Field(min_length=3, max_length=128)

    @model_validator(mode="after")
    def _check_geo_separation(self) -> MapPointFeature:
        if self.event_type == "network.endpoint" and self.physical_position_established:
            raise ValueError("network.endpoint map feature cannot claim physical_position_established")
        if self.event_type == "network.endpoint" and self.symbol_kind != "network_diamond":
            raise ValueError("network.endpoint map feature must use network_diamond symbol")
        if self.event_type == "physical.estimate" and self.symbol_kind != "physical_circle":
            raise ValueError("physical.estimate map feature must use physical_circle symbol")
        return self


class MapRelationEdge(ContractModel):
    """Dashed visual relation between related observations (never an invented customer flight)."""

    relation_kind: Literal["network_endpoint_relation", "observed_physical_separation"]
    line_style: Literal["dashed"] = "dashed"
    from_evidence_id: EvidenceId
    to_evidence_id: EvidenceId
    from_label: str = Field(min_length=2, max_length=128)
    to_label: str = Field(min_length=2, max_length=128)
    from_coordinate: Wgs84Coordinate | None = None
    to_coordinate: Wgs84Coordinate | None = None
    geodesic_distance_meters: float | None = Field(default=None, ge=0.0)
    elapsed_seconds: float | None = Field(default=None, ge=0.0)
    implied_minimum_speed_mps: float | None = Field(default=None, ge=0.0)
    establishes_physical_travel: bool
    note: str = Field(min_length=4, max_length=256)

    @model_validator(mode="after")
    def _check_network_non_flight(self) -> MapRelationEdge:
        if self.relation_kind == "network_endpoint_relation" and self.establishes_physical_travel:
            raise ValueError("A network endpoint relation must never establish physical travel")
        if self.relation_kind == "network_endpoint_relation" and self.implied_minimum_speed_mps is not None:
            raise ValueError("A network endpoint relation must never report implied physical speed")
        return self


class MissingGeoEvidenceItem(ContractModel):
    """Explicit record for evidence lacking valid physical coordinates (zero phantom markers)."""

    evidence_id: EvidenceId
    source: SourceId
    event_type: str = Field(min_length=3, max_length=64)
    endpoint_label: str | None = Field(default=None, max_length=128)
    proxy_signal: Literal["none", "possible", "confirmed", "unknown"] = "unknown"
    reason: str = Field(min_length=4, max_length=256)


class VpnUncertaintyContext(ContractModel):
    """Structured explanation of why a customer may be using a VPN or proxy endpoint."""

    vpn_or_proxy_observed: bool
    proxy_signal: Literal["none", "possible", "confirmed", "unknown"]
    network_endpoints: ImmutableStrTuple = ()
    physical_location_status: Literal["observed", "unknown"]
    physical_travel_status: Literal["unestablished", "observed_physical"]
    summary: str = Field(min_length=8, max_length=320)
    plausible_benign_reasons: ImmutableStrTuple = Field(min_length=1, max_length=8)
    inference_source: str = Field(min_length=3, max_length=128)


class ControlGapSummary(ContractModel):
    """Inspector summary for one policy control showing verification state and remaining gaps."""

    control_id: EvidenceId
    policy_revision: PolicyRevision
    clause_locator: str = Field(min_length=1, max_length=64)
    outcome: Literal[
        "PASS",
        "FAIL",
        "INSUFFICIENT_EVIDENCE",
        "CONFLICT",
        "NOT_APPLICABLE",
        "UNMAPPED",
        "MANUAL_REVIEW",
    ]
    is_verified: bool
    evidence_ids: ImmutableEvidenceIds = ()
    gap_summary: str = Field(min_length=4, max_length=256)
    owner_role: str = Field(min_length=2, max_length=64)
    runbook_revision: PolicyRevision
    inference_source: str = Field(min_length=3, max_length=128)


class DashboardTimelineItem(ContractModel):
    """Chronological timeline entry with explicit source times, selection metadata and late-arrival flag."""

    evidence_id: EvidenceId
    source: SourceId
    event_type: str = Field(min_length=3, max_length=64)
    event_category: Literal["identity", "network", "physical", "transfer", "terminal_or_processor"]
    occurred_at: UtcInstant
    received_at: UtcInstant
    available_at: UtcInstant
    trace_id: TraceId
    subject_ref: OpaqueRef
    session_ref: OpaqueRef | None = None
    intent_ref: OpaqueRef | None = None
    observed_device_ref: OpaqueRef | None = None
    payload_sha256: Sha256Hex
    summary: str = Field(min_length=3, max_length=256)
    is_transfer_event: bool = False
    is_late_arriving_receipt: bool = False
    arrived_after_baseline_cutoff: bool = False
    availability_delay_seconds: float = Field(ge=0.0)
    amount_minor: int | None = Field(default=None, gt=0)
    currency: str | None = Field(default=None, min_length=3, max_length=3)
    beneficiary_ref: OpaqueRef | None = None
    channel: str | None = Field(default=None, max_length=32)
    new_beneficiary: bool | None = None
    endpoint_label: str | None = Field(default=None, max_length=128)
    proxy_signal: Literal["none", "possible", "confirmed", "unknown"] | None = None
    location_confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    precision_meters: float | None = Field(default=None, ge=0.0)
    physical_position_established: bool | None = None
    inference_source: str = Field(min_length=3, max_length=128)


class DashboardCaseQueueItem(ContractModel):
    """Left-sidebar case queue row sortable by time, severity, and evidence quality."""

    case_id: EvidenceId
    trace_id: TraceId
    as_of: UtcInstant
    latest_event_at: UtcInstant | None = None
    severity: Literal["low", "medium", "high", "critical"]
    severity_rank: int = Field(ge=1, le=4)
    evidence_quality: Literal["high", "medium", "low"]
    evidence_quality_rank: int = Field(ge=1, le=3)
    completeness_summary: CompletenessSummary
    transfer_status: Literal["requested", "confirmed", "posted", "refused", "reversed", "unknown"]
    transfer_amount_minor: int | None = Field(default=None, gt=0)
    transfer_currency: str | None = Field(default=None, min_length=3, max_length=3)
    unresolved_gap_count: int = Field(ge=0)
    unverified_control_count: int = Field(ge=0)
    has_vpn_signal: bool = False
    has_physical_observation: bool = False
    visible_event_count: int = Field(ge=0)
    summary_label: str = Field(min_length=4, max_length=160)


class DashboardSnapshotState(ContractModel):
    """Complete reproducible Phase 10 dashboard view at one exact ``as_of`` cutoff."""

    contract_version: Literal["dash-1.0"] = DASHBOARD_CONTRACT_VERSION
    schema_version: Literal["1.0"] = SCHEMA_VERSION_V1
    mode: Literal["synthetic"] = "synthetic"
    synthetic_banner: str = SYNTHETIC_DATA_BANNER
    snapshot_id: EvidenceId
    snapshot_label: str = Field(min_length=3, max_length=128)
    tenant_id: TenantId
    case_id: EvidenceId
    trace_id: TraceId
    as_of: UtcInstant
    dataset_version_id: str = Field(min_length=3, max_length=64)
    permissions: UserPermissionsView
    case: CaseResponse
    timeline_items: Annotated[tuple[DashboardTimelineItem, ...], BeforeValidator(_to_tuple)]
    map_points: Annotated[tuple[MapPointFeature, ...], BeforeValidator(_to_tuple)]
    map_relations: Annotated[tuple[MapRelationEdge, ...], BeforeValidator(_to_tuple)]
    missing_geo_evidence: Annotated[tuple[MissingGeoEvidenceItem, ...], BeforeValidator(_to_tuple)]
    vpn_context: VpnUncertaintyContext
    controls: Annotated[tuple[ControlGapSummary, ...], BeforeValidator(_to_tuple)]
    unresolved_gaps: Annotated[tuple[MissingEvidenceGap, ...], BeforeValidator(_to_tuple)]
    runbook_revision: PolicyRevision
    next_steps: Annotated[tuple[NextStepRecommendation, ...], BeforeValidator(_to_tuple)]
    inference_sources: Annotated[tuple[InferenceSourceTag, ...], BeforeValidator(_to_tuple)]
    state_sha256: Sha256Hex

    @model_validator(mode="after")
    def _check_snapshot_integrity(self) -> DashboardSnapshotState:
        if self.case.tenant_id != self.tenant_id or self.case.case_id != self.case_id:
            raise ValueError("Snapshot tenant/case must match embedded CaseResponse")
        if self.case.as_of != self.as_of:
            raise ValueError("Snapshot as_of must match embedded CaseResponse")
        if any(item.available_at > self.as_of for item in self.timeline_items):
            raise ValueError("Timeline contains evidence beyond the snapshot cutoff")
        if self.permissions.tenant_id != self.tenant_id:
            raise ValueError("Permissions tenant_id must match snapshot tenant_id")
        assert_no_secret_fields(self.model_dump(mode="json"))
        return self


class ControlTransitionItem(ContractModel):
    """Explicit control status transition between Snapshot 1 and Snapshot 2."""

    control_id: EvidenceId
    before_outcome: str = Field(min_length=2, max_length=32)
    after_outcome: str = Field(min_length=2, max_length=32)
    changed: bool
    newly_added_evidence_ids: ImmutableEvidenceIds = ()


class SnapshotDiffSummary(ContractModel):
    """Factual comparison between Snapshot 1 and Snapshot 2 in a T05 replay."""

    snapshot_1_as_of: UtcInstant
    snapshot_2_as_of: UtcInstant
    added_evidence_ids: ImmutableEvidenceIds = ()
    late_arriving_receipt_ids: ImmutableEvidenceIds = ()
    completeness_before: CompletenessSummary
    completeness_after: CompletenessSummary
    control_transitions: Annotated[tuple[ControlTransitionItem, ...], BeforeValidator(_to_tuple)]
    remaining_unresolved_gap_codes: ImmutableStrTuple = ()
    physical_travel_before: Literal["unestablished", "observed_physical"]
    physical_travel_after: Literal["unestablished", "observed_physical"]


class DashboardReplayBundle(ContractModel):
    """Acceptance Test T05 bundle: two reproducible states, one timeline, explicit source times."""

    contract_version: Literal["dash-1.0"] = DASHBOARD_CONTRACT_VERSION
    schema_version: Literal["1.0"] = SCHEMA_VERSION_V1
    mode: Literal["synthetic"] = "synthetic"
    synthetic_banner: str = SYNTHETIC_DATA_BANNER
    tenant_id: TenantId
    case_id: EvidenceId
    trace_id: TraceId
    dataset_version_id: str = Field(min_length=3, max_length=64)
    snapshot_1: DashboardSnapshotState
    snapshot_2: DashboardSnapshotState
    slider_steps: Annotated[tuple[DashboardSnapshotState, ...], BeforeValidator(_to_tuple)] = Field(
        min_length=2
    )
    diff: SnapshotDiffSummary
    bundle_sha256: Sha256Hex

    @model_validator(mode="after")
    def _check_t05_ordering(self) -> DashboardReplayBundle:
        if self.snapshot_1.as_of >= self.snapshot_2.as_of:
            raise ValueError("T05 replay requires snapshot_1.as_of < snapshot_2.as_of")
        if self.snapshot_1.case_id != self.case_id or self.snapshot_2.case_id != self.case_id:
            raise ValueError("Both replay snapshots must belong to the same case_id")
        if self.snapshot_1.tenant_id != self.tenant_id or self.snapshot_2.tenant_id != self.tenant_id:
            raise ValueError("Both replay snapshots must belong to the same tenant_id")
        cutoffs = [s.as_of for s in self.slider_steps]
        if any(
            step.tenant_id != self.tenant_id or step.case_id != self.case_id
            or step.trace_id != self.trace_id or step.dataset_version_id != self.dataset_version_id
            for step in self.slider_steps
        ):
            raise ValueError("Replay steps must match the bundle scope")
        if any(step.permissions != self.snapshot_1.permissions for step in self.slider_steps):
            raise ValueError("All replay steps must use the same verified reader permissions")
        if self.snapshot_1 not in self.slider_steps or self.slider_steps[-1] != self.snapshot_2:
            raise ValueError("Replay steps must include both snapshots and end at snapshot_2")
        if (self.diff.snapshot_1_as_of, self.diff.snapshot_2_as_of) != (
            self.snapshot_1.as_of, self.snapshot_2.as_of
        ):
            raise ValueError("Comparison cutoffs must match the replay snapshots")
        if cutoffs != sorted(set(cutoffs)):
            raise ValueError("slider_steps must be strictly ordered by as_of")
        assert_no_secret_fields(self.model_dump(mode="json"))
        return self


class MinimalCaseExport(ContractModel):
    """Privacy-restricted minimal case export for analyst handoff and audit review."""

    contract_version: Literal["dash-1.0"] = DASHBOARD_CONTRACT_VERSION
    schema_version: Literal["1.0"] = SCHEMA_VERSION_V1
    mode: Literal["synthetic"] = "synthetic"
    synthetic_banner: str = SYNTHETIC_DATA_BANNER
    tenant_id: TenantId
    case_id: EvidenceId
    trace_id: TraceId
    as_of: UtcInstant
    exported_at: UtcInstant
    exported_by_principal: OpaqueRef
    exported_by_role: Literal["reader"] = "reader"
    policy_revision: PolicyRevision
    runbook_revision: PolicyRevision
    completeness_summary: CompletenessSummary
    source_watermarks: Annotated[tuple[CaseSourceWatermark, ...], BeforeValidator(_to_tuple)]
    transfer_summary: CaseTransferSummary
    evidence_ids: ImmutableEvidenceIds = Field(min_length=1, max_length=256)
    controls: Annotated[tuple[ControlGapSummary, ...], BeforeValidator(_to_tuple)]
    unresolved_gaps: Annotated[tuple[MissingEvidenceGap, ...], BeforeValidator(_to_tuple)]
    vpn_uncertainty_summary: str = Field(min_length=8, max_length=320)
    missing_geo_evidence: Annotated[tuple[MissingGeoEvidenceItem, ...], BeforeValidator(_to_tuple)]
    physical_location_status: Literal["observed", "unknown"]
    physical_travel_status: Literal["unestablished", "observed_physical"]
    fraud_determination: Literal["undetermined"] = "undetermined"
    action_status: Literal["none"] = "none"
    actions_performed: ImmutableStrTuple = ()
    inference_sources: Annotated[tuple[InferenceSourceTag, ...], BeforeValidator(_to_tuple)]
    query_receipt_id: EvidenceId
    export_sha256: Sha256Hex

    @model_validator(mode="after")
    def _check_export_safety(self) -> MinimalCaseExport:
        if self.actions_performed:
            raise ValueError("Minimal read-only case export cannot report performed actions")
        if self.as_of > self.exported_at:
            raise ValueError("Export cutoff as_of cannot exceed exported_at")
        assert_no_secret_fields(self.model_dump(mode="json"))
        return self
