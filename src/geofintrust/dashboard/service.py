"""Read-only Phase 10 dashboard, T05 two-cutoff replay, and minimal case export service.

SECURITY & RESEARCH BOUNDARY:
- Wired strictly to ``CaseReadService`` and ``ReaderRepository`` (``gft_reader_role``),
  ``GeographyService`` (read-only public reference data), and ``TenantContextAuthority``.
- NEVER imports evaluation-only truth modules (``simulation.truth``, ``simulation.banking``,
  ``simulation.observations``, ``simulation.incidents``, ``storage.truth_store``).
- Enforces ``FeatureConsumerBoundary`` and server-side coordinate coarsening before any
  payload reaches the browser.
- Uses strictly deterministic rules (``DEMO-PAY@1``); zero LLMs, zero ML scores, zero actions.
"""

from __future__ import annotations

import hashlib
import itertools
import json
from collections.abc import Sequence
from datetime import datetime
from typing import Any, Literal

from geofintrust.cases.models import CaseResponse
from geofintrust.cases.service import CaseReadService, parse_optional_utc
from geofintrust.contracts.events import (
    AuthenticationEvent,
    ObservationRecord,
    TransferIntentEvent,
)
from geofintrust.contracts.feature_boundary import (
    FeatureConsumerBoundary,
    ObservableRecord,
)
from geofintrust.dashboard.models import (
    ControlGapSummary,
    ControlTransitionItem,
    DashboardCaseQueueItem,
    DashboardReplayBundle,
    DashboardSnapshotState,
    DashboardTimelineItem,
    InferenceSourceTag,
    MapPointFeature,
    MapRelationEdge,
    MinimalCaseExport,
    MissingGeoEvidenceItem,
    SnapshotDiffSummary,
    UserPermissionsView,
    VpnUncertaintyContext,
)
from geofintrust.geography.coordinates import Wgs84Coordinate
from geofintrust.geography.distance import calculate_network_endpoint_separation
from geofintrust.geography.models import GeographicAssessmentScope
from geofintrust.geography.service import GeographyService
from geofintrust.policies.demo_pay import DEMO_PAY_V1, RULE_ENGINE_VERSION
from geofintrust.storage.context import TenantContextAuthority, TenantExecutionContext
from geofintrust.storage.repository import ReaderRepository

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

_PLAUSIBLE_VPN_REASONS: tuple[str, ...] = (
    "Customer enabled a personal commercial privacy VPN on an enrolled device.",
    "Employer corporate remote-access gateway or VPN tunnel routed traffic through another city.",
    "Mobile carrier CGNAT or regional PoP routing surfaced a distant network exit without customer travel.",
    "Shared NAT or third-party proxy heuristics can emit mistaken proxy_signal='possible' flags.",
)

_NO_VPN_GUIDANCE: tuple[str, ...] = (
    "No proxy or VPN indicator is currently flagged, yet network IP endpoints still do not establish physical presence.",
    "Missed VPN detection (proxy_signal='none' under active VPN) remains possible and requires corroborating evidence.",
)


def _canonical_sha256(payload: Any) -> str:
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _deserialize_observable(payload: dict[str, Any]) -> ObservableRecord:
    ev_type = payload.get("event_type")
    if ev_type in _AUTH_TYPES:
        return AuthenticationEvent.model_validate(payload)
    if ev_type in _OBS_TYPES:
        return ObservationRecord.model_validate(payload)
    if ev_type in _TRANSFER_TYPES:
        return TransferIntentEvent.model_validate(payload)
    raise ValueError(f"Unsupported persisted observable event_type: {ev_type!r}")


def _coarsen_coordinate(coord: Wgs84Coordinate, *, decimals: int = 3) -> Wgs84Coordinate:
    """Coarsen WGS 84 coordinates server-side (~110 m grid at 3 decimals) before browser delivery."""
    return Wgs84Coordinate(
        latitude=round(coord.latitude, decimals),
        longitude=round(coord.longitude, decimals),
    )


def _event_category(
    record: ObservableRecord,
) -> Literal["identity", "network", "physical", "transfer", "terminal_or_processor"]:
    if isinstance(record, AuthenticationEvent):
        return "identity"
    if isinstance(record, TransferIntentEvent):
        return "transfer"
    if record.event_type == "network.endpoint":
        return "network"
    if record.event_type == "physical.estimate":
        return "physical"
    return "terminal_or_processor"


def _severity_for_case(case: CaseResponse) -> tuple[Literal["low", "medium", "high", "critical"], int]:
    if case.quality_findings or any(c.outcome in ("FAIL", "CONFLICT") for c in case.control_assessments):
        return "critical", 4
    if case.decision.decision in ("deny", "review") and (
        case.observations_summary.proxy_signal in ("confirmed", "possible")
        or case.transfer_summary.new_beneficiary
    ):
        return "high", 3
    if case.decision.decision in ("step_up", "review") or case.missing_evidence:
        return "medium", 2
    return "low", 1


def _evidence_quality_for_case(case: CaseResponse) -> tuple[Literal["high", "medium", "low"], int]:
    if case.completeness_summary == "complete_for_cutoff" and not case.missing_evidence:
        return "high", 3
    if case.completeness_summary in ("complete_for_cutoff", "fresh_partial_coverage"):
        return "medium", 2
    return "low", 1


def _display_amount(minor: int, currency: str) -> str:
    """Format the contract's integer amounts without converting to floating point."""
    if currency == "JPY":
        return f"{minor} {currency}"
    units, cents = divmod(minor, 100)
    return f"{units}.{cents:02d} {currency}"


def _transfer_summary(event: TransferIntentEvent) -> str:
    """Format the selected transfer using its own evidence, retaining the case v1 contract."""
    amount = _display_amount(event.amount_minor, event.currency)
    return (
        f"{event.event_type} (intent={event.intent_ref} v{event.intent_version}, "
        f"{amount} to {event.beneficiary_ref} via {event.channel}, "
        f"new_beneficiary={event.new_beneficiary})"
    )


def queue_item_for_case(case: CaseResponse) -> DashboardCaseQueueItem:
    """Summarize only evidence visible at this authorized case cutoff."""
    severity, sev_rank = _severity_for_case(case)
    ev_quality, qual_rank = _evidence_quality_for_case(case)
    latest_at = max((e.occurred_at for e in case.timeline), default=None)
    unverified = sum(1 for c in case.control_assessments if c.outcome != "PASS")
    net_eps = ", ".join(case.observations_summary.network_endpoints) or "no network endpoint"
    label = (
        f"{case.case_id} · {case.transfer_summary.status} · {net_eps}"
        if len(f"{case.case_id} · {case.transfer_summary.status} · {net_eps}") <= 160
        else f"{case.case_id} · {case.transfer_summary.status}"
    )
    return DashboardCaseQueueItem(
        case_id=case.case_id,
        trace_id=case.trace_id,
        as_of=case.as_of,
        latest_event_at=latest_at,
        severity=severity,
        severity_rank=sev_rank,
        evidence_quality=ev_quality,
        evidence_quality_rank=qual_rank,
        completeness_summary=case.completeness_summary,
        transfer_status=case.transfer_summary.status,
        transfer_amount_minor=case.transfer_summary.amount_minor,
        transfer_currency=case.transfer_summary.currency,
        unresolved_gap_count=len(case.missing_evidence),
        unverified_control_count=unverified,
        has_vpn_signal=case.observations_summary.proxy_signal in ("confirmed", "possible"),
        has_physical_observation=case.physical_location_status == "observed",
        visible_event_count=len(case.timeline),
        summary_label=label,
    )


class DashboardService:
    """Read-only Phase 10 investigation dashboard, T05 replay, and minimal export service."""

    def __init__(
        self,
        case_service: CaseReadService,
        reader: ReaderRepository,
        geo_service: GeographyService,
        authority: TenantContextAuthority,
        *,
        workload_id: str = "WL-PHASE10-DASHBOARD",
        coarse_decimals: int = 3,
    ) -> None:
        self._case_service = case_service
        self._reader = reader
        self._geo_service = geo_service
        self._authority = authority
        self._workload_id = workload_id
        self._coarse_decimals = coarse_decimals

    def _build_permissions(self, verified: TenantExecutionContext) -> UserPermissionsView:
        return UserPermissionsView(
            principal_id=verified.principal_id,
            tenant_id=verified.tenant_id,
            role_scope="reader",
            purpose=verified.purpose,
        )

    def _resolve_reference_coord(
        self,
        label: str | None,
        *,
        dataset_version_id: str,
    ) -> tuple[Wgs84Coordinate | None, bool, float | None]:
        """Resolve a named network reference endpoint against Phase 05 geography (reference-only)."""
        if not label:
            return None, False, None
        lower = label.strip().lower()
        # 1. Check international network endpoints (GeoNames CC BY 4.0)
        ep = self._geo_service.resolve_network_endpoint(label, dataset_version_id=dataset_version_id)
        if ep is None:
            for cand in self._geo_service.list_network_endpoints(dataset_version_id=dataset_version_id):
                if cand.label.lower() in lower or cand.endpoint_ref_id.lower() in lower:
                    ep = cand
                    break
        if ep is not None:
            manifest = self._geo_service.get_active_manifest()
            in_corridor = manifest.coverage_bbox.contains(ep.coordinate)
            return ep.coordinate, in_corridor, ep.representative_uncertainty_meters

        # 2. Check NRW administrative boundary centroids (Geobasis NRW DVG2)
        for bnd in self._geo_service.list_boundaries(dataset_version_id):
            if bnd.name.lower() == lower or bnd.name.lower() in lower:
                return bnd.centroid, True, 8_000.0
        return None, False, None

    def build_base_map_context(
        self,
        *,
        dataset_version_id: str | None = None,
    ) -> dict[str, Any]:
        """Return bounded offline Phase 05 vector layers and required attributions (zero customer data)."""
        manifest = (
            self._geo_service.resolve_dataset(dataset_version_id=dataset_version_id)[0]
            if dataset_version_id is not None
            else self._geo_service.get_active_manifest()
        )
        if manifest is None:
            raise ValueError("No active geographical dataset available for dashboard map")
        dv_id = manifest.dataset_version_id
        boundaries = self._geo_service.list_boundaries(dv_id)
        places = self._geo_service.list_public_places(dataset_version_id=dv_id)
        endpoints = self._geo_service.list_network_endpoints(dataset_version_id=dv_id)
        road_graph = self._geo_service.get_road_graph(dv_id)

        seen_undirected: set[tuple[str, str, str]] = set()
        road_segments: list[dict[str, Any]] = []
        for edge in road_graph.edges():
            a, b = sorted((edge.from_node_id, edge.to_node_id))
            key = (a, b, edge.road_class)
            if key in seen_undirected:
                continue
            seen_undirected.add(key)
            road_segments.append(
                {
                    "edge_id": edge.edge_id,
                    "road_class": edge.road_class,
                    "road_ref": edge.road_ref,
                    "geometry_lon_lat": [list(pt) for pt in edge.geometry_lon_lat],
                }
            )

        return {
            "schema_version": "1.0",
            "dataset_version_id": dv_id,
            "manifest_sha256": manifest.canonical_manifest_sha256(),
            "crs": manifest.destination_crs,
            "coverage_bbox": manifest.coverage_bbox.model_dump(mode="json"),
            "attributions": list(manifest.required_attributions()),
            "boundaries": [b.model_dump(mode="json") for b in boundaries],
            "public_places": [p.model_dump(mode="json") for p in places],
            "network_endpoints": [e.model_dump(mode="json") for e in endpoints],
            "road_segments": road_segments,
        }

    def list_cases(
        self,
        exec_ctx: TenantExecutionContext,
        *,
        case_ids: Sequence[str],
        as_of: datetime | str | None = None,
        policy_revision: str = DEMO_PAY_V1.policy_revision,
        sort_by: Literal["time", "severity", "evidence_quality"] = "time",
    ) -> tuple[DashboardCaseQueueItem, ...]:
        """Return a role-scoped, sortable case queue for the left analyst sidebar."""
        verified = self._authority.verify(exec_ctx, expected_role="reader")
        items: list[DashboardCaseQueueItem] = []
        for cid in case_ids:
            case = self._case_service.get_case(
                verified,
                case_id=cid,
                as_of=as_of,
                policy_revision=policy_revision,
                workload_id=self._workload_id,
            )
            items.append(queue_item_for_case(case))

        if sort_by == "severity":
            items.sort(key=lambda i: (-i.severity_rank, i.case_id))
        elif sort_by == "evidence_quality":
            items.sort(key=lambda i: (i.evidence_quality_rank, -i.unresolved_gap_count, i.case_id))
        else:
            items.sort(
                key=lambda i: (
                    i.latest_event_at.timestamp() if i.latest_event_at is not None else -1.0,
                    i.case_id,
                ),
                reverse=True,
            )
        return tuple(items)

    def get_case_snapshot(
        self,
        exec_ctx: TenantExecutionContext,
        *,
        case_id: str,
        as_of: datetime | str | None = None,
        policy_revision: str = DEMO_PAY_V1.policy_revision,
        trace_id: str | None = None,
        snapshot_id: str = "SNAP-1",
        snapshot_label: str | None = None,
        baseline_evidence_ids: frozenset[str] | None = None,
        dataset_version_id: str | None = None,
    ) -> DashboardSnapshotState:
        """Build one reproducible, coarse, role-filtered Phase 10 dashboard snapshot at ``as_of``."""
        verified = self._authority.verify(exec_ctx, expected_role="reader")
        case = self._case_service.get_case(
            verified,
            case_id=case_id,
            as_of=as_of,
            policy_revision=policy_revision,
            trace_id=trace_id,
            workload_id=self._workload_id,
        )
        manifest = (
            self._geo_service.resolve_dataset(dataset_version_id=dataset_version_id)[0]
            if dataset_version_id is not None
            else self._geo_service.get_active_manifest()
        )
        if manifest is None:
            raise ValueError("No active geographical dataset available")
        dv_id = manifest.dataset_version_id
        bbox = manifest.coverage_bbox

        # Read visible persisted observable events strictly through FeatureConsumerBoundary
        raw_rows = self._reader.list_events(
            verified,
            trace_id=case.trace_id,
            cutoff_at=case.as_of,
        )
        boundary = FeatureConsumerBoundary(tenant_id=verified.tenant_id, decision_at=case.as_of)
        records: list[ObservableRecord] = []
        records_by_id: dict[str, ObservableRecord] = {}
        for row in raw_rows:
            rec = _deserialize_observable(row["payload_json"])
            admitted = boundary.admit(rec, strict_temporal=True)
            if admitted is not None:
                records.append(admitted)
                records_by_id[admitted.event_id] = admitted

        # Build timeline items enriched with explicit source times, selection details & late flags
        timeline_items: list[DashboardTimelineItem] = []
        for entry in case.timeline:
            rec = records_by_id.get(entry.evidence_id)
            delay_s = max(0.0, (entry.available_at - entry.occurred_at).total_seconds())
            is_transfer = isinstance(rec, TransferIntentEvent)
            arrived_after_base = (
                baseline_evidence_ids is not None and entry.evidence_id not in baseline_evidence_ids
            )
            is_late_receipt = (
                is_transfer
                and (
                    entry.event_type == "transfer.confirmed"
                    or (entry.received_at - entry.occurred_at).total_seconds() >= 60.0
                    or delay_s >= 60.0
                )
            )
            timeline_items.append(
                DashboardTimelineItem(
                    evidence_id=entry.evidence_id,
                    source=entry.source,
                    event_type=entry.event_type,
                    event_category=_event_category(rec) if rec is not None else "identity",
                    occurred_at=entry.occurred_at,
                    received_at=entry.received_at,
                    available_at=entry.available_at,
                    trace_id=entry.trace_id,
                    subject_ref=entry.subject_ref,
                    session_ref=entry.session_ref,
                    intent_ref=entry.intent_ref,
                    observed_device_ref=getattr(rec, "observed_device_ref", None) if rec else None,
                    payload_sha256=entry.payload_sha256,
                    summary=_transfer_summary(rec) if isinstance(rec, TransferIntentEvent) else entry.summary,
                    is_transfer_event=is_transfer,
                    is_late_arriving_receipt=is_late_receipt,
                    arrived_after_baseline_cutoff=arrived_after_base,
                    availability_delay_seconds=round(delay_s, 3),
                    amount_minor=rec.amount_minor if isinstance(rec, TransferIntentEvent) else None,
                    currency=rec.currency if isinstance(rec, TransferIntentEvent) else None,
                    beneficiary_ref=(
                        rec.beneficiary_ref if isinstance(rec, TransferIntentEvent) else None
                    ),
                    channel=rec.channel if isinstance(rec, TransferIntentEvent) else None,
                    new_beneficiary=(
                        rec.new_beneficiary if isinstance(rec, TransferIntentEvent) else None
                    ),
                    endpoint_label=(
                        rec.endpoint_label if isinstance(rec, ObservationRecord) else None
                    ),
                    proxy_signal=rec.proxy_signal if isinstance(rec, ObservationRecord) else None,
                    location_confidence=(
                        rec.confidence if isinstance(rec, ObservationRecord) else None
                    ),
                    precision_meters=(
                        rec.precision_meters if isinstance(rec, ObservationRecord) else None
                    ),
                    physical_position_established=(
                        rec.physical_position_established
                        if isinstance(rec, ObservationRecord)
                        else None
                    ),
                    inference_source=f"observed_event_contract ({entry.source})",
                )
            )

        # Build coarse map points & missing geographic evidence list (ZERO phantom markers!)
        map_points: list[MapPointFeature] = []
        missing_geo: list[MissingGeoEvidenceItem] = []
        obs_records = [r for r in records if isinstance(r, ObservationRecord)]
        network_points: list[MapPointFeature] = []

        for obs in obs_records:
            if obs.event_type == "network.endpoint":
                # Network endpoints NEVER establish physical position.
                if obs.longitude is None or obs.latitude is None:
                    missing_geo.append(
                        MissingGeoEvidenceItem(
                            evidence_id=obs.event_id,
                            source=obs.source,
                            event_type=obs.event_type,
                            endpoint_label=obs.endpoint_label,
                            proxy_signal=obs.proxy_signal,
                            reason=(
                                f"network.endpoint ({obs.endpoint_label or 'unknown'}, "
                                f"proxy_signal={obs.proxy_signal}): physical_position=null — "
                                "reference endpoint only, never plotted as customer physical position."
                            ),
                        )
                    )
                    ref_coord, in_corr, ref_prec = self._resolve_reference_coord(
                        obs.endpoint_label, dataset_version_id=dv_id
                    )
                    if ref_coord is not None:
                        coarse = _coarsen_coordinate(ref_coord, decimals=self._coarse_decimals)
                        feat = MapPointFeature(
                            evidence_id=obs.event_id,
                            source=obs.source,
                            event_type="network.endpoint",
                            symbol_kind="network_diamond",
                            label=obs.endpoint_label or obs.event_id,
                            coordinate=coarse,
                            coarsened=True,
                            precision_meters=obs.precision_meters or ref_prec,
                            confidence=obs.confidence,
                            proxy_signal=obs.proxy_signal,
                            physical_position_established=False,
                            in_regional_corridor=in_corr,
                            international_inset=not in_corr,
                            occurred_at=obs.occurred_at,
                            received_at=obs.received_at,
                            available_at=obs.available_at,
                            observed_device_ref=obs.observed_device_ref,
                            inference_source=f"geography_context_service ({dv_id})",
                        )
                        map_points.append(feat)
                        network_points.append(feat)
                else:
                    raw_c = Wgs84Coordinate(latitude=obs.latitude, longitude=obs.longitude)
                    coarse = _coarsen_coordinate(raw_c, decimals=self._coarse_decimals)
                    in_corr = bbox.contains(coarse)
                    feat = MapPointFeature(
                        evidence_id=obs.event_id,
                        source=obs.source,
                        event_type="network.endpoint",
                        symbol_kind="network_diamond",
                        label=obs.endpoint_label or obs.event_id,
                        coordinate=coarse,
                        coarsened=True,
                        precision_meters=obs.precision_meters,
                        confidence=obs.confidence,
                        proxy_signal=obs.proxy_signal,
                        physical_position_established=False,
                        in_regional_corridor=in_corr,
                        international_inset=not in_corr,
                        occurred_at=obs.occurred_at,
                        received_at=obs.received_at,
                        available_at=obs.available_at,
                        observed_device_ref=obs.observed_device_ref,
                        inference_source=f"observed_event_contract ({obs.source})",
                    )
                    map_points.append(feat)
                    network_points.append(feat)

            elif obs.event_type == "physical.estimate":
                if (
                    obs.longitude is None
                    or obs.latitude is None
                    or not obs.physical_position_established
                ):
                    missing_geo.append(
                        MissingGeoEvidenceItem(
                            evidence_id=obs.event_id,
                            source=obs.source,
                            event_type=obs.event_type,
                            endpoint_label=obs.endpoint_label,
                            proxy_signal=obs.proxy_signal,
                            reason=(
                                "physical.estimate has absent coordinates (longitude=null, latitude=null); "
                                "zero phantom markers rendered."
                            ),
                        )
                    )
                else:
                    raw_c = Wgs84Coordinate(latitude=obs.latitude, longitude=obs.longitude)
                    coarse = _coarsen_coordinate(raw_c, decimals=self._coarse_decimals)
                    in_corr = bbox.contains(coarse)
                    # Enforce a conservative coarsening uncertainty floor (~100 m)
                    prec_m = max(obs.precision_meters or 0.0, 100.0)
                    map_points.append(
                        MapPointFeature(
                            evidence_id=obs.event_id,
                            source=obs.source,
                            event_type="physical.estimate",
                            symbol_kind="physical_circle",
                            label=f"Physical estimate ({obs.event_id})",
                            coordinate=coarse,
                            coarsened=True,
                            precision_meters=prec_m,
                            confidence=obs.confidence,
                            proxy_signal="none",
                            physical_position_established=True,
                            in_regional_corridor=in_corr,
                            international_inset=not in_corr,
                            occurred_at=obs.occurred_at,
                            received_at=obs.received_at,
                            available_at=obs.available_at,
                            observed_device_ref=obs.observed_device_ref,
                            inference_source=f"observed_event_contract ({obs.source})",
                        )
                    )
            else:
                if obs.longitude is None or obs.latitude is None:
                    missing_geo.append(
                        MissingGeoEvidenceItem(
                            evidence_id=obs.event_id,
                            source=obs.source,
                            event_type=obs.event_type,
                            endpoint_label=obs.endpoint_label,
                            proxy_signal=obs.proxy_signal,
                            reason=f"{obs.event_type} missing coordinates; omitted from map canvas.",
                        )
                    )
                else:
                    raw_c = Wgs84Coordinate(latitude=obs.latitude, longitude=obs.longitude)
                    coarse = _coarsen_coordinate(raw_c, decimals=self._coarse_decimals)
                    in_corr = bbox.contains(coarse)
                    sym_map: dict[str, Literal["merchant_square", "atm_triangle", "processor_hexagon"]] = {
                        "merchant.pos": "merchant_square",
                        "atm.terminal": "atm_triangle",
                        "processor.event": "processor_hexagon",
                    }
                    map_points.append(
                        MapPointFeature(
                            evidence_id=obs.event_id,
                            source=obs.source,
                            event_type=obs.event_type,
                            symbol_kind=sym_map[obs.event_type],
                            label=obs.endpoint_label or obs.event_id,
                            coordinate=coarse,
                            coarsened=True,
                            precision_meters=obs.precision_meters,
                            confidence=obs.confidence,
                            proxy_signal=obs.proxy_signal,
                            physical_position_established=False,
                            in_regional_corridor=in_corr,
                            international_inset=not in_corr,
                            occurred_at=obs.occurred_at,
                            received_at=obs.received_at,
                            available_at=obs.available_at,
                            observed_device_ref=obs.observed_device_ref,
                            inference_source=f"observed_event_contract ({obs.source})",
                        )
                    )

        if not obs_records:
            missing_geo.append(
                MissingGeoEvidenceItem(
                    evidence_id=case.timeline[0].evidence_id if case.timeline else case.case_id,
                    source="demo-edge",
                    event_type="observation.absent",
                    endpoint_label=None,
                    proxy_signal="unknown",
                    reason="No network or physical location observations recorded by this cutoff.",
                )
            )

        # Build dashed map relations (network endpoints NEVER claim physical travel)
        map_relations: list[MapRelationEdge] = []
        if len(network_points) >= 2:
            for a, b in itertools.pairwise(network_points):
                sep = calculate_network_endpoint_separation(
                    origin_endpoint_label=a.label,
                    origin_coordinate=a.coordinate,
                    destination_endpoint_label=b.label,
                    destination_coordinate=b.coordinate,
                )
                map_relations.append(
                    MapRelationEdge(
                        relation_kind="network_endpoint_relation",
                        from_evidence_id=a.evidence_id,
                        to_evidence_id=b.evidence_id,
                        from_label=a.label,
                        to_label=b.label,
                        from_coordinate=a.coordinate if a.in_regional_corridor else None,
                        to_coordinate=b.coordinate if b.in_regional_corridor else None,
                        geodesic_distance_meters=round(sep.geodesic.distance_meters, 1),
                        elapsed_seconds=round(
                            max(0.0, (b.occurred_at - a.occurred_at).total_seconds()), 3
                        ),
                        implied_minimum_speed_mps=None,
                        establishes_physical_travel=False,
                        note=(
                            "Dashed network relation only — NOT an observed physical journey or "
                            "customer flight (ADR-13 / T04)."
                        ),
                    )
                )

        # Evaluate physical separation via Phase 05 GeographyService when physical estimates exist
        phys_obs = [
            o for o in obs_records
            if o.event_type == "physical.estimate" and o.physical_position_established
        ]
        if len(phys_obs) >= 2:
            geo_assess = self._geo_service.assess_observations_context(
                phys_obs,
                scope=GeographicAssessmentScope(
                    tenant_id=verified.tenant_id,
                    scope_mode="case_trace",
                    trace_id=case.trace_id,
                    subject_ref=phys_obs[0].subject_ref,
                ),
                as_of=case.as_of,
                dataset_version_id=dv_id,
                allow_retrospective_reference=True,
            )
            pts_by_id = {p.evidence_id: p for p in map_points}
            for pair in geo_assess.physical_travel_assessments:
                if pair.physical_travel_status != "observed_physical":
                    continue
                p_early = pts_by_id.get(pair.earlier_event_id)
                p_late = pts_by_id.get(pair.later_event_id)
                map_relations.append(
                    MapRelationEdge(
                        relation_kind="observed_physical_separation",
                        from_evidence_id=pair.earlier_event_id,
                        to_evidence_id=pair.later_event_id,
                        from_label=p_early.label if p_early else pair.earlier_event_id,
                        to_label=p_late.label if p_late else pair.later_event_id,
                        from_coordinate=p_early.coordinate if p_early else None,
                        to_coordinate=p_late.coordinate if p_late else None,
                        geodesic_distance_meters=round(pair.geodesic_distance_meters or 0.0, 1),
                        elapsed_seconds=pair.elapsed_seconds,
                        implied_minimum_speed_mps=pair.implied_minimum_speed_mps,
                        establishes_physical_travel=True,
                        note=(
                            f"Conservative physical separation ({pair.implied_minimum_speed_mps:.1f} m/s "
                            f"over {pair.elapsed_seconds:.0f} s; ADR-13 high-confidence physical estimates)."
                            if pair.implied_minimum_speed_mps is not None and pair.elapsed_seconds is not None
                            else "Observed physical separation between high-confidence device estimates."
                        ),
                    )
                )

        # Build VPN uncertainty context card
        proxy_sig = case.observations_summary.proxy_signal
        vpn_observed = proxy_sig in ("possible", "confirmed") or len(
            case.observations_summary.network_endpoints
        ) >= 2
        if vpn_observed:
            vpn_summary = (
                f"Observed network endpoints ({', '.join(case.observations_summary.network_endpoints) or 'unknown'}) "
                f"with proxy_signal='{proxy_sig}'. Physical location remains '{case.physical_location_status}' "
                f"and physical travel remains '{case.physical_travel_status}'. A distant exit does not prove fraud."
            )
            vpn_reasons = _PLAUSIBLE_VPN_REASONS
        else:
            vpn_summary = (
                f"No proxy or VPN indicator is flagged (proxy_signal='{proxy_sig}'). "
                f"Physical location status is '{case.physical_location_status}' and physical travel "
                f"status is '{case.physical_travel_status}'."
            )
            vpn_reasons = _NO_VPN_GUIDANCE

        vpn_context = VpnUncertaintyContext(
            vpn_or_proxy_observed=vpn_observed,
            proxy_signal=proxy_sig,
            network_endpoints=case.observations_summary.network_endpoints,
            physical_location_status=case.physical_location_status,
            physical_travel_status=case.physical_travel_status,
            summary=vpn_summary,
            plausible_benign_reasons=vpn_reasons,
            inference_source=f"vpn_uncertainty_guidance ({RULE_ENGINE_VERSION})",
        )

        # Summarize controls & unverified gaps
        controls: list[ControlGapSummary] = []
        for ctrl in case.control_assessments:
            is_verified = ctrl.outcome == "PASS"
            if is_verified:
                gap_msg = f"Control verified ({ctrl.outcome}) with {len(ctrl.evidence_ids)} cited evidence record(s)."
            elif ctrl.control_id == "C-VERIFY":
                gap_msg = (
                    "Verification receipt missing or incompatible at this cutoff; "
                    "check delayed verification feed watermark before concluding failure."
                )
            elif ctrl.control_id == "C-REVIEW":
                gap_msg = (
                    "Human analyst disposition has not been recorded; "
                    "control remains unverified and requires accountable reviewer action."
                )
            else:
                gap_msg = f"Control status is {ctrl.outcome}; supporting evidence remains incomplete."
            controls.append(
                ControlGapSummary(
                    control_id=ctrl.control_id,
                    policy_revision=ctrl.policy_revision,
                    clause_locator=ctrl.clause_locator,
                    outcome=ctrl.outcome,
                    is_verified=is_verified,
                    evidence_ids=ctrl.evidence_ids,
                    gap_summary=gap_msg,
                    owner_role=ctrl.reviewer_role,
                    runbook_revision=case.policy.runbook_revision,
                    inference_source=f"deterministic_rule_engine ({case.policy.rule_engine_version})",
                )
            )

        inference_sources = (
            InferenceSourceTag(
                source_kind="deterministic_rule_engine",
                engine_or_dataset_version=f"{case.policy.policy_revision} / {case.policy.rule_engine_version}",
                basis="Point-in-time transfer, identity, and control evaluation using deterministic rules only.",
            ),
            InferenceSourceTag(
                source_kind="geography_context_service",
                engine_or_dataset_version=dv_id,
                basis="Bounded NRW DVG2 boundaries, OSM regional road graph, GeoNames reference hubs, and ADR-13 travel thresholds.",
            ),
            InferenceSourceTag(
                source_kind="source_completeness_watermark",
                engine_or_dataset_version="storage-watermarks-v1",
                basis="Confirmed per-source complete_through_at and knowledge-time availability watermarks visible at as_of.",
            ),
            InferenceSourceTag(
                source_kind="vpn_uncertainty_guidance",
                engine_or_dataset_version="adr-13-t04-v1",
                basis="Network endpoints are visually and logically separated from physical device observations.",
            ),
        )

        # Compute deterministic state digest independent of wall-clock queried_at
        stable_case_dump = case.model_dump(mode="json")
        stable_case_dump.pop("query_receipt", None)
        state_sha256 = _canonical_sha256(
            {
                "tenant_id": verified.tenant_id,
                "case_id": case.case_id,
                "as_of": case.as_of.isoformat(),
                "dataset_version_id": dv_id,
                "case": stable_case_dump,
                "timeline_ids": [t.evidence_id for t in timeline_items],
                "map_point_ids": [p.evidence_id for p in map_points],
                "missing_geo_ids": [m.evidence_id for m in missing_geo],
            }
        )

        return DashboardSnapshotState(
            snapshot_id=snapshot_id,
            snapshot_label=snapshot_label or f"Cutoff {case.as_of.strftime('%Y-%m-%d %H:%M:%SZ')}",
            tenant_id=verified.tenant_id,
            case_id=case.case_id,
            trace_id=case.trace_id,
            as_of=case.as_of,
            dataset_version_id=dv_id,
            permissions=self._build_permissions(verified),
            case=case,
            timeline_items=tuple(timeline_items),
            map_points=tuple(map_points),
            map_relations=tuple(map_relations),
            missing_geo_evidence=tuple(missing_geo),
            vpn_context=vpn_context,
            controls=tuple(controls),
            unresolved_gaps=case.missing_evidence,
            runbook_revision=case.policy.runbook_revision,
            next_steps=case.next_steps,
            inference_sources=inference_sources,
            state_sha256=state_sha256,
        )

    def get_case_replay(
        self,
        exec_ctx: TenantExecutionContext,
        *,
        case_id: str,
        snapshot_1_as_of: datetime | str,
        snapshot_2_as_of: datetime | str,
        policy_revision: str = DEMO_PAY_V1.policy_revision,
        trace_id: str | None = None,
        dataset_version_id: str | None = None,
    ) -> DashboardReplayBundle:
        """Build Acceptance Test T05 two-cutoff replay bundle with time-slider steps and explicit diff."""
        verified = self._authority.verify(exec_ctx, expected_role="reader")
        cutoff_1 = parse_optional_utc(snapshot_1_as_of, "snapshot_1_as_of")
        cutoff_2 = parse_optional_utc(snapshot_2_as_of, "snapshot_2_as_of")
        if cutoff_1 is None or cutoff_2 is None or cutoff_1 >= cutoff_2:
            raise ValueError("snapshot_1_as_of must be strictly earlier than snapshot_2_as_of")

        snap_1 = self.get_case_snapshot(
            verified,
            case_id=case_id,
            as_of=cutoff_1,
            policy_revision=policy_revision,
            trace_id=trace_id,
            snapshot_id="SNAP-1",
            snapshot_label=f"Snapshot 1 ({cutoff_1.strftime('%H:%M:%SZ')})",
            dataset_version_id=dataset_version_id,
        )
        base_ids = frozenset(item.evidence_id for item in snap_1.timeline_items)
        snap_2 = self.get_case_snapshot(
            verified,
            case_id=case_id,
            as_of=cutoff_2,
            policy_revision=policy_revision,
            trace_id=trace_id,
            snapshot_id="SNAP-2",
            snapshot_label=f"Snapshot 2 ({cutoff_2.strftime('%H:%M:%SZ')})",
            baseline_evidence_ids=base_ids,
            dataset_version_id=dataset_version_id,
        )

        # Build chronological slider steps from distinct event availability instants plus both cutoffs
        distinct_instants = sorted(
            {item.available_at for item in snap_2.timeline_items} | {cutoff_1, cutoff_2}
        )
        # Bound slider steps to 12 while always retaining the earliest instant, cutoff_1, and cutoff_2
        if len(distinct_instants) > 12:
            pinned = {distinct_instants[0], cutoff_1, cutoff_2}
            others = [t for t in distinct_instants if t not in pinned]
            step = max(1, len(others) // 9)
            sampled = others[::step][:9]
            distinct_instants = sorted(pinned | set(sampled))

        slider_steps: list[DashboardSnapshotState] = []
        for idx, ts in enumerate(distinct_instants, start=1):
            if ts == cutoff_1:
                slider_steps.append(snap_1)
            elif ts == cutoff_2:
                slider_steps.append(snap_2)
            else:
                slider_steps.append(
                    self.get_case_snapshot(
                        verified,
                        case_id=case_id,
                        as_of=ts,
                        policy_revision=policy_revision,
                        trace_id=trace_id,
                        snapshot_id=f"STEP-{idx:02d}",
                        snapshot_label=f"Step {idx} ({ts.strftime('%H:%M:%SZ')})",
                        baseline_evidence_ids=base_ids if ts > cutoff_1 else None,
                        dataset_version_id=dataset_version_id,
                    )
                )

        # Compute explicit Snapshot 1 -> Snapshot 2 diff
        s1_ids = {item.evidence_id for item in snap_1.timeline_items}
        added_ids = tuple(
            item.evidence_id for item in snap_2.timeline_items if item.evidence_id not in s1_ids
        )
        late_receipt_ids = tuple(
            item.evidence_id
            for item in snap_2.timeline_items
            if item.evidence_id not in s1_ids and item.is_late_arriving_receipt
        )
        ctrl_before = {c.control_id: c for c in snap_1.controls}
        transitions: list[ControlTransitionItem] = []
        for after_c in snap_2.controls:
            before_c = ctrl_before.get(after_c.control_id)
            b_out = before_c.outcome if before_c else "UNMAPPED"
            b_ev = set(before_c.evidence_ids) if before_c else set()
            transitions.append(
                ControlTransitionItem(
                    control_id=after_c.control_id,
                    before_outcome=b_out,
                    after_outcome=after_c.outcome,
                    changed=(b_out != after_c.outcome),
                    newly_added_evidence_ids=tuple(
                        eid for eid in after_c.evidence_ids if eid not in b_ev
                    ),
                )
            )

        diff = SnapshotDiffSummary(
            snapshot_1_as_of=cutoff_1,
            snapshot_2_as_of=cutoff_2,
            added_evidence_ids=added_ids,
            late_arriving_receipt_ids=late_receipt_ids,
            completeness_before=snap_1.case.completeness_summary,
            completeness_after=snap_2.case.completeness_summary,
            control_transitions=tuple(transitions),
            remaining_unresolved_gap_codes=tuple(g.gap_code for g in snap_2.unresolved_gaps),
            physical_travel_before=snap_1.case.physical_travel_status,
            physical_travel_after=snap_2.case.physical_travel_status,
        )

        bundle_sha256 = _canonical_sha256(
            {
                "tenant_id": verified.tenant_id,
                "case_id": snap_2.case_id,
                "snapshot_1_sha256": snap_1.state_sha256,
                "snapshot_2_sha256": snap_2.state_sha256,
                "slider_step_sha256s": [s.state_sha256 for s in slider_steps],
                "diff": diff.model_dump(mode="json"),
            }
        )

        return DashboardReplayBundle(
            tenant_id=verified.tenant_id,
            case_id=snap_2.case_id,
            trace_id=snap_2.trace_id,
            dataset_version_id=snap_2.dataset_version_id,
            snapshot_1=snap_1,
            snapshot_2=snap_2,
            slider_steps=tuple(slider_steps),
            diff=diff,
            bundle_sha256=bundle_sha256,
        )

    def export_minimal_case(
        self,
        exec_ctx: TenantExecutionContext,
        *,
        case_id: str,
        as_of: datetime | str | None = None,
        policy_revision: str = DEMO_PAY_V1.policy_revision,
        trace_id: str | None = None,
        dataset_version_id: str | None = None,
    ) -> MinimalCaseExport:
        """Build a restricted, privacy-redacted minimal case JSON export for analyst handoff."""
        verified = self._authority.verify(exec_ctx, expected_role="reader")
        snap = self.get_case_snapshot(
            verified,
            case_id=case_id,
            as_of=as_of,
            policy_revision=policy_revision,
            trace_id=trace_id,
            snapshot_id="EXPORT",
            dataset_version_id=dataset_version_id,
        )
        exported_at = self._authority.current_time()
        evidence_ids = tuple(item.evidence_id for item in snap.timeline_items)
        export_body = {
            "tenant_id": snap.tenant_id,
            "case_id": snap.case_id,
            "trace_id": snap.trace_id,
            "as_of": snap.as_of.isoformat(),
            "policy_revision": snap.case.policy.policy_revision,
            "runbook_revision": snap.runbook_revision,
            "completeness_summary": snap.case.completeness_summary,
            "evidence_ids": list(evidence_ids),
            "transfer_summary": snap.case.transfer_summary.model_dump(mode="json"),
            "controls": [c.model_dump(mode="json") for c in snap.controls],
            "unresolved_gaps": [g.model_dump(mode="json") for g in snap.unresolved_gaps],
            "physical_location_status": snap.case.physical_location_status,
            "physical_travel_status": snap.case.physical_travel_status,
        }
        return MinimalCaseExport(
            tenant_id=snap.tenant_id,
            case_id=snap.case_id,
            trace_id=snap.trace_id,
            as_of=snap.as_of,
            exported_at=exported_at,
            exported_by_principal=verified.principal_id,
            exported_by_role="reader",
            policy_revision=snap.case.policy.policy_revision,
            runbook_revision=snap.runbook_revision,
            completeness_summary=snap.case.completeness_summary,
            source_watermarks=snap.case.source_watermarks,
            transfer_summary=snap.case.transfer_summary,
            evidence_ids=evidence_ids,
            controls=snap.controls,
            unresolved_gaps=snap.unresolved_gaps,
            vpn_uncertainty_summary=snap.vpn_context.summary,
            missing_geo_evidence=snap.missing_geo_evidence,
            physical_location_status=snap.case.physical_location_status,
            physical_travel_status=snap.case.physical_travel_status,
            inference_sources=snap.inference_sources,
            query_receipt_id=snap.case.query_receipt.receipt_id,
            export_sha256=_canonical_sha256(export_body),
        )
