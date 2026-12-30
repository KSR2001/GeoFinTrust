"""Household-independent synthetic regional zones and long-distance travel catalog.

PRIVACY & GEOGRAPHY BOUNDARIES:
- Home and work zones are coarse, household-independent catchment zones (600m-2200m radius)
  generated strictly inside the official Phase 05 NRW administrative boundary polygons and
  verified against the largest connected component of the regional road graph.
- ZERO real residential addresses, street numbers, or personal customer locations exist.
- Long-distance domestic and international destinations are explicitly separated from the
  Münster-Dortmund road graph and use supported rail/air travel-time distributions with
  hub access and transfer delays — NEVER intercontinental road routing.
"""

from __future__ import annotations

import math
from typing import Literal

from pydantic import Field

from geofintrust.contracts.common import ContractModel
from geofintrust.geography.coordinates import (
    Wgs84Coordinate,
    point_in_multipolygon,
)
from geofintrust.geography.distance import geodesic_distance_meters
from geofintrust.geography.models import (
    AdminBoundaryRecord,
    NetworkEndpointReference,
    PublicPlaceRecord,
)
from geofintrust.geography.routing import RoadGraph
from geofintrust.geography.service import GeographyService

ZoneKind = Literal["residential_coarse", "employment_hub", "transit_hub", "mixed_district"]
LongDistanceMode = Literal["rail_intercity", "air_commercial"]


class RegionalZone(ContractModel):
    """Coarse household-independent synthetic zone anchored in the Phase 05 NRW corridor."""

    zone_id: str = Field(min_length=3, max_length=64)
    label: str = Field(min_length=3, max_length=128)
    municipality_code: str = Field(min_length=2, max_length=64)
    municipality_name: str = Field(min_length=2, max_length=64)
    region_role: Literal["core_city", "corridor_municipality"]
    zone_kind: ZoneKind
    center: Wgs84Coordinate
    zone_radius_meters: float = Field(ge=600.0, le=3_000.0)
    snapped_road_node_id: str = Field(min_length=3, max_length=64)
    snap_distance_meters: float = Field(ge=0.0, le=1_500.0)
    anchor_place_id: str | None = None
    population_weight: float = Field(gt=0.0)
    employment_weight: float = Field(gt=0.0)


class LongDistanceDestination(ContractModel):
    """Out-of-corridor destination reachable via rail or commercial air (never road-routed)."""

    destination_id: str = Field(min_length=3, max_length=64)
    label: str = Field(min_length=2, max_length=128)
    country_code: str = Field(min_length=2, max_length=2, pattern=r"^[A-Z]{2}$")
    coordinate: Wgs84Coordinate
    supported_mode: LongDistanceMode
    departure_hub_municipality: Literal["Münster", "Dortmund"]
    cruise_speed_kph_min: float = Field(gt=30.0, le=950.0)
    cruise_speed_kph_max: float = Field(gt=30.0, le=950.0)
    transfer_delay_seconds_min: int = Field(ge=600, le=18_000)
    transfer_delay_seconds_max: int = Field(ge=600, le=18_000)
    local_network_label: str = Field(min_length=2, max_length=128)
    network_uncertainty_meters: float = Field(ge=5_000.0, le=100_000.0)


class RegionalIspEndpoint(ContractModel):
    """Coarse regional ISP network endpoint reference (non-VPN domestic traffic)."""

    endpoint_id: str = Field(min_length=3, max_length=64)
    label: str = Field(min_length=2, max_length=128)
    municipality_name: str = Field(min_length=2, max_length=64)
    coordinate: Wgs84Coordinate
    uncertainty_meters: float = Field(ge=3_000.0, le=50_000.0)


class ZoneCatalog:
    """Verified spatial catalog built from Phase 05 geography for Phase 06 simulation."""

    def __init__(
        self,
        *,
        dataset_version_id: str,
        zones: tuple[RegionalZone, ...],
        boundaries: tuple[AdminBoundaryRecord, ...],
        places: tuple[PublicPlaceRecord, ...],
        network_endpoints: tuple[NetworkEndpointReference, ...],
        regional_isps: tuple[RegionalIspEndpoint, ...],
        long_distance_destinations: tuple[LongDistanceDestination, ...],
        road_graph: RoadGraph,
        rail_hub_zones: dict[str, RegionalZone],
        airport_zone: RegionalZone,
    ) -> None:
        if len(zones) < 6:
            raise ValueError(f"ZoneCatalog requires at least 6 routable regional zones, got {len(zones)}")
        self.dataset_version_id = dataset_version_id
        self.zones = zones
        self.zones_by_id: dict[str, RegionalZone] = {z.zone_id: z for z in zones}
        self.boundaries = boundaries
        self.places = places
        self.network_endpoints = network_endpoints
        self.network_endpoints_by_id: dict[str, NetworkEndpointReference] = {
            ep.endpoint_ref_id: ep for ep in network_endpoints
        }
        self.regional_isps = regional_isps
        self.regional_isp_by_municipality: dict[str, RegionalIspEndpoint] = {
            isp.municipality_name: isp for isp in regional_isps
        }
        self.long_distance_destinations = long_distance_destinations
        self.long_distance_by_id: dict[str, LongDistanceDestination] = {
            d.destination_id: d for d in long_distance_destinations
        }
        self.road_graph = road_graph
        self.rail_hub_zones = rail_hub_zones
        self.airport_zone = airport_zone

    def home_zones(self) -> tuple[RegionalZone, ...]:
        return tuple(z for z in self.zones if z.population_weight > 0.0)

    def work_zones(self) -> tuple[RegionalZone, ...]:
        return tuple(z for z in self.zones if z.employment_weight > 0.0)

    def isp_for_municipality(self, municipality_name: str) -> RegionalIspEndpoint:
        if municipality_name in self.regional_isp_by_municipality:
            return self.regional_isp_by_municipality[municipality_name]
        return self.regional_isps[0]


# Supported long-distance domestic rail and European/international air destinations
# (explicitly outside the Münster-Dortmund corridor; NEVER routed on the regional road graph).
_DEFAULT_LONG_DISTANCE_DESTINATIONS: tuple[LongDistanceDestination, ...] = (
    LongDistanceDestination(
        destination_id="LD-DE-FRA-RAIL",
        label="Frankfurt am Main (Intercity Rail)",
        country_code="DE",
        coordinate=Wgs84Coordinate(latitude=50.1071, longitude=8.6638),
        supported_mode="rail_intercity",
        departure_hub_municipality="Dortmund",
        cruise_speed_kph_min=115.0,
        cruise_speed_kph_max=155.0,
        transfer_delay_seconds_min=1_500,
        transfer_delay_seconds_max=3_000,
        local_network_label="Frankfurt am Main (Regional ISP)",
        network_uncertainty_meters=15_000.0,
    ),
    LongDistanceDestination(
        destination_id="LD-DE-HAM-RAIL",
        label="Hamburg (Intercity Rail)",
        country_code="DE",
        coordinate=Wgs84Coordinate(latitude=53.5529, longitude=10.0067),
        supported_mode="rail_intercity",
        departure_hub_municipality="Münster",
        cruise_speed_kph_min=120.0,
        cruise_speed_kph_max=160.0,
        transfer_delay_seconds_min=1_500,
        transfer_delay_seconds_max=2_700,
        local_network_label="Hamburg (Regional ISP)",
        network_uncertainty_meters=15_000.0,
    ),
    LongDistanceDestination(
        destination_id="LD-DE-BER-RAIL",
        label="Berlin (Intercity Rail)",
        country_code="DE",
        coordinate=Wgs84Coordinate(latitude=52.5251, longitude=13.3694),
        supported_mode="rail_intercity",
        departure_hub_municipality="Dortmund",
        cruise_speed_kph_min=130.0,
        cruise_speed_kph_max=175.0,
        transfer_delay_seconds_min=1_800,
        transfer_delay_seconds_max=3_300,
        local_network_label="Berlin (Regional ISP)",
        network_uncertainty_meters=18_000.0,
    ),
    LongDistanceDestination(
        destination_id="LD-DE-MUC-AIR",
        label="Munich (Commercial Air via DTM)",
        country_code="DE",
        coordinate=Wgs84Coordinate(latitude=48.3538, longitude=11.7861),
        supported_mode="air_commercial",
        departure_hub_municipality="Dortmund",
        cruise_speed_kph_min=620.0,
        cruise_speed_kph_max=760.0,
        transfer_delay_seconds_min=5_400,
        transfer_delay_seconds_max=8_400,
        local_network_label="Munich (Regional ISP)",
        network_uncertainty_meters=20_000.0,
    ),
    LongDistanceDestination(
        destination_id="LD-GB-LON-AIR",
        label="London (Commercial Air via DTM)",
        country_code="GB",
        coordinate=Wgs84Coordinate(latitude=51.50853, longitude=-0.12574),
        supported_mode="air_commercial",
        departure_hub_municipality="Dortmund",
        cruise_speed_kph_min=600.0,
        cruise_speed_kph_max=740.0,
        transfer_delay_seconds_min=6_000,
        transfer_delay_seconds_max=9_600,
        local_network_label="London",
        network_uncertainty_meters=25_000.0,
    ),
    LongDistanceDestination(
        destination_id="LD-CH-ZRH-AIR",
        label="Zürich (Commercial Air via DTM)",
        country_code="CH",
        coordinate=Wgs84Coordinate(latitude=47.36667, longitude=8.55),
        supported_mode="air_commercial",
        departure_hub_municipality="Dortmund",
        cruise_speed_kph_min=580.0,
        cruise_speed_kph_max=720.0,
        transfer_delay_seconds_min=5_400,
        transfer_delay_seconds_max=8_400,
        local_network_label="Zürich",
        network_uncertainty_meters=15_000.0,
    ),
)

# Deterministic coarse district offsets (east_m, north_m, tag, zone_kind, pop_w, emp_w, radius_m)
# around Münster and Dortmund urban centers, filtered by point_in_multipolygon() & road reachability.
_CORE_CITY_COARSE_SECTORS: dict[str, tuple[tuple[float, float, str, ZoneKind, float, float, float], ...]] = {
    "Münster": (
        (0.0, 0.0, "Central", "mixed_district", 3.2, 5.0, 900.0),
        (-2_200.0, 1_900.0, "Northwest", "residential_coarse", 4.5, 2.5, 1_200.0),
        (2_300.0, 1_600.0, "Northeast", "residential_coarse", 4.0, 2.2, 1_200.0),
        (-2_100.0, -2_000.0, "Southwest", "mixed_district", 3.8, 3.4, 1_100.0),
        (2_100.0, -2_100.0, "Southeast", "employment_hub", 2.8, 4.2, 1_100.0),
    ),
    "Dortmund": (
        (0.0, 0.0, "Central", "mixed_district", 3.2, 5.5, 950.0),
        (-3_000.0, 2_200.0, "Northwest", "residential_coarse", 4.2, 2.6, 1_300.0),
        (3_100.0, 2_000.0, "Northeast", "residential_coarse", 4.0, 2.4, 1_300.0),
        (-2_800.0, -2_400.0, "Southwest", "employment_hub", 3.4, 4.5, 1_200.0),
        (3_200.0, -1_800.0, "Southeast", "mixed_district", 3.6, 3.8, 1_250.0),
    ),
}


def offset_wgs84_meters(
    origin: Wgs84Coordinate,
    *,
    east_meters: float,
    north_meters: float,
) -> Wgs84Coordinate:
    """Shift a WGS 84 coordinate by small local metric offsets (east, north)."""
    lat_rad = math.radians(origin.latitude)
    dlat = north_meters / 111_132.0
    dlon = east_meters / max(10_000.0, 111_320.0 * math.cos(lat_rad))
    return Wgs84Coordinate(
        latitude=max(-89.999, min(89.999, round(origin.latitude + dlat, 6))),
        longitude=max(-179.999, min(179.999, round(origin.longitude + dlon, 6))),
    )


def _largest_strong_component(graph: RoadGraph) -> set[str]:
    """Identify the largest strongly connected component (Kosaraju iterative) of the road graph.

    Guarantees every pair of snapped regional zones is mutually bidirectionally drivable
    under OSM oneway rules, eliminating dead-end ramp or stub snapping.
    """
    all_nodes = sorted(graph._nodes)
    if not all_nodes:
        return set()

    # Build deterministic forward and reverse adjacency lists
    fwd: dict[str, list[str]] = {nid: [] for nid in all_nodes}
    rev: dict[str, list[str]] = {nid: [] for nid in all_nodes}
    for nid in all_nodes:
        for edge in graph._adj.get(nid, ()):
            fwd[nid].append(edge.to_node_id)
            rev[edge.to_node_id].append(nid)

    visited: set[str] = set()
    finish_order: list[str] = []
    for start in all_nodes:
        if start in visited:
            continue
        stack: list[tuple[str, int]] = [(start, 0)]
        visited.add(start)
        while stack:
            node, idx = stack[-1]
            nbrs = fwd[node]
            if idx < len(nbrs):
                stack[-1] = (node, idx + 1)
                nxt = nbrs[idx]
                if nxt not in visited:
                    visited.add(nxt)
                    stack.append((nxt, 0))
            else:
                stack.pop()
                finish_order.append(node)

    visited_rev: set[str] = set()
    best_scc: set[str] = set()
    for start in reversed(finish_order):
        if start in visited_rev:
            continue
        comp: set[str] = set()
        stack_r: list[str] = [start]
        visited_rev.add(start)
        while stack_r:
            curr = stack_r.pop()
            comp.add(curr)
            for nxt in rev[curr]:
                if nxt not in visited_rev:
                    visited_rev.add(nxt)
                    stack_r.append(nxt)
        if len(comp) > len(best_scc) or (
            len(comp) == len(best_scc) and comp and best_scc and min(comp) < min(best_scc)
        ):
            best_scc = comp

    return best_scc


def _nearest_main_component_node(
    graph: RoadGraph,
    coord: Wgs84Coordinate,
    main_component_nodes: set[str],
    *,
    max_snap_distance_meters: float = 1_500.0,
) -> tuple[str | None, float | None, Wgs84Coordinate | None]:
    """Return ``(node_id, snap_m, anchor_coord)`` guaranteed to snap inside ``main_component_nodes``."""
    nid, snap_m = graph.nearest_node(coord, max_snap_distance_meters=max_snap_distance_meters)
    if nid is not None and nid in main_component_nodes:
        return nid, snap_m, coord
    # If the closest graph node was a one-way stub/ramp outside the SCC, anchor cleanly onto
    # the nearest SCC node within budget so RoadGraph.route() always snaps to the SCC node.
    best_nid: str | None = None
    best_dist = float("inf")
    for cand in sorted(main_component_nodes):
        node = graph.get_node(cand)
        if node is None:
            continue
        d = geodesic_distance_meters(coord, node.coordinate).distance_meters
        if d < best_dist - 1e-9 or (abs(d - best_dist) <= 1e-9 and (best_nid is None or cand < best_nid)):
            best_dist = d
            best_nid = cand
    if best_nid is None or best_dist > max_snap_distance_meters:
        return None, None, None
    scc_node = graph.get_node(best_nid)
    assert scc_node is not None
    return best_nid, 0.0, scc_node.coordinate


def build_zone_catalog(
    geo_service: GeographyService,
    *,
    dataset_version_id: str | None = None,
) -> ZoneCatalog:
    """Build a deterministic, routable, household-independent zone catalog from Phase 05 geography."""
    manifest, _ = geo_service.resolve_dataset(dataset_version_id=dataset_version_id)
    if manifest is None:
        raise RuntimeError("No active Phase 05 geographical dataset available for simulation")
    pinned_version = manifest.dataset_version_id

    boundaries = geo_service.list_boundaries(dataset_version_id=pinned_version)
    places = geo_service.list_public_places(dataset_version_id=pinned_version)
    network_endpoints = geo_service.list_network_endpoints(dataset_version_id=pinned_version)
    road_graph = geo_service.get_road_graph(dataset_version_id=pinned_version)
    main_comp = _largest_strong_component(road_graph)

    boundaries_by_name = {b.name: b for b in boundaries}
    zones: list[RegionalZone] = []
    seen_zone_ids: set[str] = set()

    # 1. Core city coarse catchment zones (Münster and Dortmund)
    for city_name in ("Münster", "Dortmund"):
        boundary = boundaries_by_name.get(city_name)
        if boundary is None:
            continue
        for east_m, north_m, tag, zkind, pop_w, emp_w, radius_m in _CORE_CITY_COARSE_SECTORS[city_name]:
            candidate = offset_wgs84_meters(
                boundary.centroid, east_meters=east_m, north_meters=north_m
            )
            if not point_in_multipolygon(candidate, boundary.multipolygon_coordinates):
                candidate = boundary.centroid
            nid, snap_m, anchor_coord = _nearest_main_component_node(road_graph, candidate, main_comp)
            if nid is None or snap_m is None or anchor_coord is None:
                continue
            z_id = f"ZONE-{boundary.boundary_code}-{tag.upper()}"
            if z_id in seen_zone_ids:
                continue
            seen_zone_ids.add(z_id)
            zones.append(
                RegionalZone(
                    zone_id=z_id,
                    label=f"{city_name} {tag} Synthetic Zone",
                    municipality_code=boundary.boundary_code,
                    municipality_name=boundary.name,
                    region_role="core_city",
                    zone_kind=zkind,
                    center=anchor_coord,
                    zone_radius_meters=radius_m,
                    snapped_road_node_id=nid,
                    snap_distance_meters=round(snap_m, 3),
                    population_weight=pop_w,
                    employment_weight=emp_w,
                )
            )

    # 2. Corridor municipality coarse zones (13 NRW corridor towns between Münster & Dortmund)
    for boundary in sorted(boundaries, key=lambda b: (b.boundary_code, b.name)):
        if boundary.region_role != "corridor_municipality":
            continue
        candidate = boundary.centroid
        nid, snap_m, anchor_coord = _nearest_main_component_node(road_graph, candidate, main_comp)
        if nid is None or snap_m is None or anchor_coord is None:
            # Find any strongly-connected road node physically inside the municipality polygon
            in_poly_nodes: list[tuple[float, str, Wgs84Coordinate]] = []
            for cand_nid in sorted(main_comp):
                node = road_graph.get_node(cand_nid)
                if node is None:
                    continue
                if point_in_multipolygon(node.coordinate, boundary.multipolygon_coordinates):
                    d = geodesic_distance_meters(boundary.centroid, node.coordinate).distance_meters
                    in_poly_nodes.append((d, cand_nid, node.coordinate))
            if not in_poly_nodes:
                continue
            in_poly_nodes.sort(key=lambda item: (item[0], item[1]))
            _, nid, anchor_coord = in_poly_nodes[0]
            snap_m = 0.0
        z_id = f"ZONE-{boundary.boundary_code}-TOWN"
        if z_id in seen_zone_ids:
            continue
        seen_zone_ids.add(z_id)
        zones.append(
            RegionalZone(
                zone_id=z_id,
                label=f"{boundary.name} Corridor Zone",
                municipality_code=boundary.boundary_code,
                municipality_name=boundary.name,
                region_role="corridor_municipality",
                zone_kind="mixed_district",
                center=anchor_coord,
                zone_radius_meters=1_600.0,
                snapped_road_node_id=nid,
                snap_distance_meters=round(snap_m, 3),
                population_weight=1.4,
                employment_weight=1.1,
            )
        )

    # 3. Curated transit and employment hubs anchored at real public places (railway stations,
    #    universities, airport DTM) — never residential addresses.
    rail_hub_zones: dict[str, RegionalZone] = {}
    airport_zone: RegionalZone | None = None

    for place in sorted(places, key=lambda p: (p.municipality, p.category, p.place_id)):
        if place.category not in ("railway_station", "airport", "university"):
            continue
        boundary = boundaries_by_name.get(place.municipality)
        if boundary is None:
            continue
        nid, snap_m, anchor_coord = _nearest_main_component_node(road_graph, place.coordinate, main_comp)
        if nid is None or snap_m is None or anchor_coord is None:
            continue
        z_id = f"ZONE-HUB-{place.place_id}"
        if z_id in seen_zone_ids:
            continue
        is_airport = place.category == "airport"
        is_main_rail = place.category == "railway_station" and (
            "hauptbahnhof" in place.name.casefold() or "hbf" in place.name.casefold()
        )
        # Keep transit hubs concise: include Hauptbahnhöfe, Dortmund Airport, and primary universities
        if not (is_airport or is_main_rail or place.category == "university"):
            continue
        seen_zone_ids.add(z_id)
        hub_zone = RegionalZone(
            zone_id=z_id,
            label=f"{place.name} ({place.municipality})",
            municipality_code=boundary.boundary_code,
            municipality_name=boundary.name,
            region_role=boundary.region_role,
            zone_kind="transit_hub" if (is_airport or is_main_rail) else "employment_hub",
            center=anchor_coord,
            zone_radius_meters=750.0,
            snapped_road_node_id=nid,
            snap_distance_meters=round(snap_m, 3),
            anchor_place_id=place.place_id,
            population_weight=0.25 if place.category == "university" else 0.05,
            employment_weight=3.2 if place.category == "university" else 1.8,
        )
        zones.append(hub_zone)
        if is_main_rail and place.municipality not in rail_hub_zones:
            rail_hub_zones[place.municipality] = hub_zone
        if is_airport and airport_zone is None:
            airport_zone = hub_zone

    # Fallbacks for rail/airport hubs if a custom test bundle has fewer public places
    for city in ("Münster", "Dortmund"):
        if city not in rail_hub_zones:
            city_zones = [z for z in zones if z.municipality_name == city]
            if city_zones:
                rail_hub_zones[city] = city_zones[0]
    if airport_zone is None:
        airport_zone = rail_hub_zones.get("Dortmund") or zones[0]

    # 4. Coarse regional ISP network endpoints (non-VPN local traffic)
    regional_isps: list[RegionalIspEndpoint] = []
    for boundary in sorted(boundaries, key=lambda b: (b.region_role != "core_city", b.boundary_code)):
        regional_isps.append(
            RegionalIspEndpoint(
                endpoint_id=f"ISP-DE-{boundary.boundary_code}",
                label=f"{boundary.name} (Regional ISP)",
                municipality_name=boundary.name,
                coordinate=boundary.centroid,
                uncertainty_meters=8_000.0 if boundary.region_role == "core_city" else 14_000.0,
            )
        )

    return ZoneCatalog(
        dataset_version_id=pinned_version,
        zones=tuple(sorted(zones, key=lambda z: z.zone_id)),
        boundaries=boundaries,
        places=places,
        network_endpoints=network_endpoints,
        regional_isps=tuple(regional_isps),
        long_distance_destinations=_DEFAULT_LONG_DISTANCE_DESTINATIONS,
        road_graph=road_graph,
        rail_hub_zones=rail_hub_zones,
        airport_zone=airport_zone,
    )
