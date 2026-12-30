"""Versioned Geo-v1 contracts for boundaries, places, network endpoints, roads and routing."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import Field, field_validator, model_validator

from geofintrust.contracts.common import (
    ContractModel,
    ImmutableStrTuple,
    OpaqueRef,
    TenantId,
    TraceId,
)
from geofintrust.geography.coordinates import (
    WGS84_CRS,
    OptionalCoordinate,
    Wgs84Coordinate,
)
from geofintrust.geography.distance import (
    GeodesicMeasurement,
    NetworkEndpointSeparation,
    PhysicalTravelAssessment,
)
from geofintrust.geography.provenance import DatasetTemporalityResolution

GEO_CONTRACT_VERSION = "geo-1.0"

PlaceCategory = Literal[
    "railway_station",
    "university",
    "public_square",
    "airport",
    "municipal_facility",
    "transit_hub",
    "public_landmark",
]

RoadClass = Literal[
    "motorway",
    "motorway_link",
    "trunk",
    "trunk_link",
    "primary",
    "primary_link",
    "secondary",
    "secondary_link",
    "tertiary",
    "tertiary_link",
]

RouteStatus = Literal[
    "connected",
    "same_point",
    "same_snapped_node",
    "missing_origin",
    "missing_destination",
    "missing_endpoints",
    "invalid_coordinates",
    "out_of_coverage",
    "snap_distance_exceeded",
    "disconnected",
    "unreachable",
    "search_limit_exceeded",
    "dataset_unavailable",
]

_FAILURE_ROUTE_STATUSES = frozenset(
    {
        "same_snapped_node",
        "missing_origin",
        "missing_destination",
        "missing_endpoints",
        "invalid_coordinates",
        "out_of_coverage",
        "snap_distance_exceeded",
        "disconnected",
        "unreachable",
        "search_limit_exceeded",
        "dataset_unavailable",
    }
)


class GeographicScopeError(PermissionError):
    """Raised when an observation assessment lacks or violates a trusted tenant/trace/subject scope."""


class GeographicBudgetExceededError(ValueError):
    """Raised when geographical assessment inputs exceed bounded CPU/memory processing budgets."""


class GeographicAssessmentScope(ContractModel):
    """Explicit trusted scope governing tenant, trace and subject attribution for assessments.

    - ``case_trace`` mode (default): requires both ``tenant_id`` and ``trace_id`` so unrelated
      traces or tenants can never be combined into a case assessment. Optional ``subject_ref``
      further restricts admitted observations to a single subject when supplied.
    - ``subject_multi_session`` mode: explicitly authorized subject-level mobility scope
      requiring both ``tenant_id`` and ``subject_ref`` (with optional ``authorized_trace_ids``
      allowlist), never implicitly triggered by untrusted observation inputs.
    """

    tenant_id: TenantId
    scope_mode: Literal["case_trace", "subject_multi_session"] = "case_trace"
    trace_id: TraceId | None = None
    subject_ref: OpaqueRef | None = None
    authorized_trace_ids: tuple[TraceId, ...] | None = None
    purpose: str = Field(default="geographical_context_assessment", min_length=3, max_length=128)

    @field_validator("authorized_trace_ids", mode="before")
    @classmethod
    def _coerce_trace_tuple(cls, value: Any) -> Any:
        if isinstance(value, (list, tuple)):
            return tuple(value)
        return value

    @model_validator(mode="after")
    def _check_scope_invariants(self) -> GeographicAssessmentScope:
        if self.scope_mode == "case_trace":
            if self.trace_id is None:
                raise ValueError("case_trace scope requires an explicit trace_id")
            if self.authorized_trace_ids is not None:
                raise ValueError("authorized_trace_ids applies only to subject_multi_session scope")
        else:
            if self.subject_ref is None:
                raise ValueError("subject_multi_session scope requires an explicit subject_ref")
            if self.trace_id is not None:
                raise ValueError(
                    "subject_multi_session scope uses subject_ref (and optional authorized_trace_ids), "
                    "not a single trace_id"
                )
            if self.authorized_trace_ids is not None and len(self.authorized_trace_ids) == 0:
                raise ValueError("authorized_trace_ids cannot be empty when specified")
        return self


class AdminBoundaryRecord(ContractModel):
    """Licensed public administrative boundary polygon in WGS 84 (EPSG:4326)."""

    boundary_code: str = Field(min_length=2, max_length=64)
    name: str = Field(min_length=2, max_length=128)
    admin_level: Literal["municipality", "district", "state"] = "municipality"
    region_role: Literal["core_city", "corridor_municipality"]
    country_code: str = Field(min_length=2, max_length=2, pattern=r"^[A-Z]{2}$")
    source_dataset: str = Field(min_length=2, max_length=64)
    source_feature_id: str = Field(min_length=1, max_length=128)
    licence_id: str = Field(min_length=2, max_length=64)
    attribution: str = Field(min_length=4, max_length=256)
    centroid: Wgs84Coordinate
    area_sq_km: float = Field(gt=0.0)
    # MultiPolygon coordinates in strict RFC 7946 GeoJSON [lon, lat] order
    multipolygon_coordinates: tuple[tuple[tuple[tuple[float, float], ...], ...], ...] = Field(
        min_length=1
    )

    @field_validator("multipolygon_coordinates", mode="before")
    @classmethod
    def _coerce_multipolygon(cls, value: Any) -> Any:
        if isinstance(value, (list, tuple)):
            return tuple(
                tuple(tuple((float(pt[0]), float(pt[1])) for pt in ring) for ring in poly)
                for poly in value
            )
        return value


class PublicPlaceRecord(ContractModel):
    """Licensed public landmark reference (excludes residential addresses and private data)."""

    place_id: str = Field(min_length=3, max_length=64)
    name: str = Field(min_length=2, max_length=256)
    category: PlaceCategory
    municipality: str = Field(min_length=2, max_length=64)
    country_code: str = Field(min_length=2, max_length=2, pattern=r"^[A-Z]{2}$")
    source_dataset: str = Field(min_length=2, max_length=64)
    source_feature_id: str = Field(min_length=1, max_length=128)
    licence_id: str = Field(min_length=2, max_length=64)
    attribution: str = Field(min_length=4, max_length=256)
    coordinate: Wgs84Coordinate
    iata_code: str | None = Field(default=None, min_length=3, max_length=3, pattern=r"^[A-Z]{3}$")


class NetworkEndpointReference(ContractModel):
    """Separate international network endpoint reference location (never a physical observation)."""

    endpoint_ref_id: str = Field(min_length=3, max_length=64)
    label: str = Field(min_length=2, max_length=128)
    country_code: str = Field(min_length=2, max_length=2, pattern=r"^[A-Z]{2}$")
    region_type: Literal["network_endpoint_reference"] = "network_endpoint_reference"
    timezone_name: str = Field(min_length=3, max_length=64)
    source_dataset: str = Field(min_length=2, max_length=64)
    source_feature_id: str = Field(min_length=1, max_length=128)
    licence_id: str = Field(min_length=2, max_length=64)
    attribution: str = Field(min_length=4, max_length=256)
    coordinate: Wgs84Coordinate
    representative_uncertainty_meters: float = Field(gt=0.0, le=500_000.0)


class RoadNodeRecord(ContractModel):
    """Stable junction or endpoint node in the bounded regional road graph."""

    node_id: str = Field(min_length=3, max_length=64)
    source_node_id: str = Field(min_length=1, max_length=64)
    coordinate: Wgs84Coordinate


class RoadEdgeRecord(ContractModel):
    """Directed road segment with WGS 84 geometry, geodesic length and routing attributes."""

    edge_id: str = Field(min_length=3, max_length=96)
    source_way_ids: ImmutableStrTuple = Field(min_length=1)
    from_node_id: str = Field(min_length=3, max_length=64)
    to_node_id: str = Field(min_length=3, max_length=64)
    road_class: RoadClass
    is_oneway: bool
    access_restriction: Literal["public", "destination"] = "public"
    transport_mode: Literal["motor_vehicle"] = "motor_vehicle"
    maxspeed_kph: float = Field(gt=0.0, le=150.0)
    length_meters: float = Field(gt=0.0)
    estimated_duration_seconds: float = Field(gt=0.0)
    road_ref: str | None = Field(default=None, max_length=64)
    road_name: str | None = Field(default=None, max_length=128)
    # Polyline coordinates in strict GeoJSON [lon, lat] order
    geometry_lon_lat: tuple[tuple[float, float], ...] = Field(min_length=2)

    @field_validator("geometry_lon_lat", mode="before")
    @classmethod
    def _coerce_line(cls, value: Any) -> Any:
        if isinstance(value, (list, tuple)):
            return tuple((float(pt[0]), float(pt[1])) for pt in value)
        return value


class RoadRouteResult(ContractModel):
    """Explicit deterministic road routing outcome separating road routes from access/geodesic distances."""

    contract_version: Literal["geo-1.0"] = GEO_CONTRACT_VERSION
    status: RouteStatus
    dataset_version_id: str = Field(min_length=3, max_length=64)
    routing_profile: str = Field(min_length=3, max_length=64)
    transport_mode: Literal["motor_vehicle"] = "motor_vehicle"
    crs: Literal["EPSG:4326"] = WGS84_CRS
    distance_units: Literal["meters"] = "meters"
    duration_units: Literal["seconds"] = "seconds"
    origin: OptionalCoordinate
    destination: OptionalCoordinate
    origin_node_id: str | None = None
    destination_node_id: str | None = None
    origin_snap_distance_meters: float | None = Field(default=None, ge=0.0)
    destination_snap_distance_meters: float | None = Field(default=None, ge=0.0)
    road_distance_meters: float | None = Field(default=None, ge=0.0)
    estimated_duration_seconds: float | None = Field(default=None, ge=0.0)
    path_node_ids: ImmutableStrTuple = ()
    path_edge_ids: ImmutableStrTuple = ()
    route_geometry_lon_lat: tuple[tuple[float, float], ...] = ()
    visited_node_count: int = Field(default=0, ge=0)
    failure_reason: str | None = None
    routing_assumptions: ImmutableStrTuple = ()
    geodesic_fallback_reference: GeodesicMeasurement | None = None
    geodesic_fallback_note: str | None = None
    temporality: DatasetTemporalityResolution | None = None

    @field_validator("route_geometry_lon_lat", mode="before")
    @classmethod
    def _coerce_route_geom(cls, value: Any) -> Any:
        if isinstance(value, (list, tuple)):
            return tuple((float(pt[0]), float(pt[1])) for pt in value)
        return value

    @model_validator(mode="after")
    def _check_route_invariants(self) -> RoadRouteResult:
        if self.status == "connected":
            if self.road_distance_meters is None or self.road_distance_meters <= 0.0:
                raise ValueError("Connected route must have strictly positive road_distance_meters")
            if self.estimated_duration_seconds is None or self.estimated_duration_seconds <= 0.0:
                raise ValueError("Connected route must have strictly positive estimated_duration_seconds")
            if not self.path_edge_ids or len(self.path_node_ids) < 2:
                raise ValueError("Connected route must list path nodes and edges")
            if self.failure_reason is not None:
                raise ValueError("Connected route must not set failure_reason")
        elif self.status == "same_point":
            if self.road_distance_meters != 0.0 or self.estimated_duration_seconds != 0.0:
                raise ValueError("same_point route must have zero distance and zero duration")
            if self.path_edge_ids:
                raise ValueError("same_point route must have empty path_edge_ids")
        elif self.status in _FAILURE_ROUTE_STATUSES:
            if self.road_distance_meters is not None or self.estimated_duration_seconds is not None:
                raise ValueError("Unavailable route MUST NOT populate road_distance_meters or duration")
            if self.path_edge_ids or self.route_geometry_lon_lat:
                raise ValueError("Unavailable route MUST NOT populate road path edges or geometry")
            if not self.failure_reason:
                raise ValueError("Unavailable route requires an explicit failure_reason")
        return self


class NearestPublicPlace(ContractModel):
    """Nearest public place context entry with explicit geodesic distance in metres."""

    place: PublicPlaceRecord
    geodesic_distance_meters: float = Field(ge=0.0)


class GeographicLookupResult(ContractModel):
    """Point lookup against regional administrative boundaries and public reference places."""

    contract_version: Literal["geo-1.0"] = GEO_CONTRACT_VERSION
    dataset_version_id: str | None = None
    coordinate_status: Literal["present", "missing"]
    coordinate: Wgs84Coordinate | None = None
    within_corridor_coverage: bool
    likely_swapped_axes: bool = False
    municipality_code: str | None = None
    municipality_name: str | None = None
    nearest_public_places: tuple[NearestPublicPlace, ...] = ()
    temporality: DatasetTemporalityResolution | None = None
    note: str = Field(min_length=4, max_length=256)


class GeographicContextAssessment(ContractModel):
    """Contextual geographic enrichment bounded by trusted scope and point-in-time cutoff."""

    contract_version: Literal["geo-1.0"] = GEO_CONTRACT_VERSION
    tenant_id: TenantId
    scope_mode: Literal["case_trace", "subject_multi_session"] = "case_trace"
    trace_id: TraceId | None = None
    subject_ref: OpaqueRef | None = None
    eligible_observation_count: int = Field(ge=0)
    dataset_version_id: str | None = None
    temporality: DatasetTemporalityResolution
    physical_location_status: Literal["observed", "unknown"]
    physical_travel_status: Literal["observed_physical", "unestablished"]
    network_endpoints_resolved: tuple[NetworkEndpointReference, ...] = ()
    network_endpoint_separations: tuple[NetworkEndpointSeparation, ...] = ()
    physical_travel_assessments: tuple[PhysicalTravelAssessment, ...] = ()
    contextual_road_route: RoadRouteResult | None = None
    missing_location_event_ids: ImmutableStrTuple = ()
    missing_location_source_event_refs: ImmutableStrTuple = ()
    attributions: ImmutableStrTuple = ()
    evidence_disclaimer: str = Field(
        default=(
            "Geographical reference data contextualizes observations only and never "
            "manufactures customer physical presence or physical travel (ADR-13)."
        )
    )
