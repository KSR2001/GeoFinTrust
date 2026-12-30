"""Bounded deterministic regional road graph and Dijkstra router.

DESIGN GUARANTEES:
- Pure Python standard-library ``heapq`` Dijkstra with deterministic tie-breaking
  ``(total_distance_meters, hop_count, node_id)`` over edges sorted by ``(to_node_id, edge_id)``.
- Respects directional one-way edges and declared access restrictions for ``motor_vehicle``.
- Bounded memory and search budget (``max_visited_nodes`` and ``max_snap_distance_meters``).
- Never returns a zero-length connected route for an unreachable destination.
- Reserves ``same_point`` strictly for genuinely identical endpoints
  (``<= SAME_POINT_TOLERANCE_METERS``). Distinct locations that snap to the same
  arterial node return explicit ``same_snapped_node`` with ``road_distance_meters=None``
  and ``estimated_duration_seconds=None`` (never false ``0.0 m`` / ``0.0 s``).
- Never silently replaces an unavailable road route with a straight-line geodesic route.
  Optional geodesic fallback is labelled separately while preserving the failure status.
"""

from __future__ import annotations

import heapq
import math
from collections import defaultdict, deque
from collections.abc import Sequence

from geofintrust.geography.coordinates import (
    BoundingBox,
    OptionalCoordinate,
    Wgs84Coordinate,
    is_likely_swapped_for_bbox,
)
from geofintrust.geography.distance import geodesic_distance_meters
from geofintrust.geography.models import RoadEdgeRecord, RoadNodeRecord, RoadRouteResult
from geofintrust.geography.provenance import (
    DatasetTemporalityResolution,
    RoutingProfileSpec,
)

DEFAULT_ROUTING_PROFILE = RoutingProfileSpec(
    profile_id="motor_vehicle_regional_v1",
    transport_mode="motor_vehicle",
    cost_metric="road_distance_meters",
    allowed_road_classes=(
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
    ),
    excluded_access_values=("no", "private"),
    respects_oneway=True,
    max_snap_distance_meters=1500.0,
    max_visited_nodes=50_000,
    default_speeds_kph={
        "motorway": 110.0,
        "motorway_link": 60.0,
        "trunk": 90.0,
        "trunk_link": 50.0,
        "primary": 70.0,
        "primary_link": 45.0,
        "secondary": 60.0,
        "secondary_link": 40.0,
        "tertiary": 50.0,
        "tertiary_link": 35.0,
    },
    limitations=(
        "OSM turn-restriction relations (type=restriction) are not modelled.",
        "Conditional time-of-day, seasonal, toll and vehicle-dimension restrictions are excluded.",
        "Estimated duration uses static posted or road-class default speeds without live traffic.",
        (
            "Residential and service streets below tertiary class are excluded by bounded extract scope; "
            "endpoints snap to the nearest regional arterial junction within max_snap_distance_meters."
        ),
        (
            "Road routing covers motor_vehicle arterial travel only; pedestrian, cycling and rail routing "
            "are out of Phase 05 scope."
        ),
    ),
)

_GRID_CELL_DEGREES = 0.02
SAME_POINT_TOLERANCE_METERS = 0.01
_GEODESIC_FALLBACK_NOTE = (
    "Separate WGS 84 geodesic straight-line reference only; NOT a drivable road route."
)


class RoadGraph:
    """Immutable in-memory regional road graph with bounded spatial grid snapping."""

    def __init__(
        self,
        *,
        dataset_version_id: str,
        coverage_bbox: BoundingBox,
        nodes: Sequence[RoadNodeRecord],
        edges: Sequence[RoadEdgeRecord],
        profile: RoutingProfileSpec = DEFAULT_ROUTING_PROFILE,
    ) -> None:
        self.dataset_version_id = dataset_version_id
        self.coverage_bbox = coverage_bbox
        self.profile = profile

        self._nodes: dict[str, RoadNodeRecord] = {}
        for node in nodes:
            if node.node_id in self._nodes:
                raise ValueError(f"Duplicate road node_id: {node.node_id}")
            self._nodes[node.node_id] = node

        self._edges: dict[str, RoadEdgeRecord] = {}
        adj_tmp: dict[str, list[RoadEdgeRecord]] = defaultdict(list)
        undirected: dict[str, list[str]] = defaultdict(list)
        for edge in edges:
            if edge.edge_id in self._edges:
                raise ValueError(f"Duplicate road edge_id: {edge.edge_id}")
            if edge.from_node_id not in self._nodes or edge.to_node_id not in self._nodes:
                raise ValueError(
                    f"Road edge {edge.edge_id} references unknown node(s): "
                    f"{edge.from_node_id} -> {edge.to_node_id}"
                )
            self._edges[edge.edge_id] = edge
            adj_tmp[edge.from_node_id].append(edge)
            undirected[edge.from_node_id].append(edge.to_node_id)
            undirected[edge.to_node_id].append(edge.from_node_id)

        # Deterministic sorted outgoing adjacency lists
        self._adj: dict[str, tuple[RoadEdgeRecord, ...]] = {
            nid: tuple(sorted(elist, key=lambda e: (e.to_node_id, e.edge_id)))
            for nid, elist in adj_tmp.items()
        }

        # Precompute weakly connected components to distinguish disconnected vs one-way unreachable
        self._weak_component: dict[str, int] = {}
        comp_id = 0
        for nid in sorted(self._nodes):
            if nid in self._weak_component:
                continue
            queue: deque[str] = deque([nid])
            self._weak_component[nid] = comp_id
            while queue:
                curr = queue.popleft()
                for nbr in undirected.get(curr, ()):
                    if nbr not in self._weak_component:
                        self._weak_component[nbr] = comp_id
                        queue.append(nbr)
            comp_id += 1

        # Spatial bucket grid for fast, bounded nearest-node snapping
        grid_tmp: dict[tuple[int, int], list[str]] = defaultdict(list)
        for nid in sorted(self._nodes):
            c = self._nodes[nid].coordinate
            grid_tmp[self._cell_for(c)].append(nid)
        self._grid: dict[tuple[int, int], tuple[str, ...]] = {
            k: tuple(v) for k, v in grid_tmp.items()
        }

    @property
    def node_count(self) -> int:
        return len(self._nodes)

    @property
    def edge_count(self) -> int:
        return len(self._edges)

    @property
    def component_count(self) -> int:
        return len(set(self._weak_component.values()))

    def get_node(self, node_id: str) -> RoadNodeRecord | None:
        return self._nodes.get(node_id)

    def get_edge(self, edge_id: str) -> RoadEdgeRecord | None:
        return self._edges.get(edge_id)

    def nodes(self) -> tuple[RoadNodeRecord, ...]:
        return tuple(self._nodes[k] for k in sorted(self._nodes))

    def edges(self) -> tuple[RoadEdgeRecord, ...]:
        return tuple(self._edges[k] for k in sorted(self._edges))

    @staticmethod
    def _cell_for(coord: Wgs84Coordinate) -> tuple[int, int]:
        return (
            math.floor(coord.longitude / _GRID_CELL_DEGREES),
            math.floor(coord.latitude / _GRID_CELL_DEGREES),
        )

    def nearest_node(
        self,
        coord: Wgs84Coordinate,
        *,
        max_snap_distance_meters: float | None = None,
    ) -> tuple[str | None, float | None]:
        """Snap ``coord`` to the deterministically closest graph node within radius.

        Returns ``(node_id, snap_distance_meters)`` if found within budget, or
        ``(None, closest_distance_meters)`` if the nearest node exceeds the budget
        (or ``(None, None)`` if the graph has no nodes).
        """
        if not self._nodes:
            return None, None
        limit = (
            max_snap_distance_meters
            if max_snap_distance_meters is not None
            else self.profile.max_snap_distance_meters
        )
        cx, cy = self._cell_for(coord)
        # Convert metre search radius conservatively into grid cell steps
        # At 52°N, 0.02° lon ≈ 1.37 km and 0.02° lat ≈ 2.22 km
        lat_rad = math.radians(max(-85.0, min(85.0, coord.latitude)))
        meters_per_deg_lon = max(10_000.0, 111_320.0 * math.cos(lat_rad))
        step_x = max(1, math.ceil((limit / meters_per_deg_lon) / _GRID_CELL_DEGREES) + 1)
        step_y = max(1, math.ceil((limit / 110_574.0) / _GRID_CELL_DEGREES) + 1)

        candidates: list[str] = []
        for gx in range(cx - step_x, cx + step_x + 1):
            for gy in range(cy - step_y, cy + step_y + 1):
                bucket = self._grid.get((gx, gy))
                if bucket:
                    candidates.extend(bucket)

        if not candidates:
            # Measure actual nearest node deterministically for diagnostic snap distance
            candidates = sorted(self._nodes)

        best_nid: str | None = None
        best_dist = float("inf")
        for nid in sorted(candidates):
            d = geodesic_distance_meters(coord, self._nodes[nid].coordinate).distance_meters
            if d < best_dist - 1e-9 or (abs(d - best_dist) <= 1e-9 and (best_nid is None or nid < best_nid)):
                best_dist = d
                best_nid = nid

        if best_nid is None:
            return None, None
        if best_dist > limit:
            return None, best_dist
        return best_nid, best_dist

    def _assumptions_tuple(self) -> tuple[str, ...]:
        return (
            f"profile={self.profile.profile_id}",
            f"transport_mode={self.profile.transport_mode}",
            f"cost_metric={self.profile.cost_metric}",
            f"respects_oneway={self.profile.respects_oneway}",
            f"same_point_tolerance_meters={SAME_POINT_TOLERANCE_METERS}",
            (
                "short_journey_resolution=distinct endpoints sharing a snapped arterial node "
                "return same_snapped_node with unknown road distance and duration"
            ),
            *self.profile.limitations,
        )

    def _failure_result(
        self,
        *,
        status: str,
        origin: OptionalCoordinate,
        destination: OptionalCoordinate,
        failure_reason: str,
        origin_node_id: str | None = None,
        destination_node_id: str | None = None,
        origin_snap_m: float | None = None,
        dest_snap_m: float | None = None,
        visited_count: int = 0,
        include_geodesic_fallback: bool = False,
        temporality: DatasetTemporalityResolution | None = None,
    ) -> RoadRouteResult:
        fallback = None
        fallback_note = None
        if (
            include_geodesic_fallback
            and origin.coordinate is not None
            and destination.coordinate is not None
        ):
            fallback = geodesic_distance_meters(origin.coordinate, destination.coordinate)
            fallback_note = _GEODESIC_FALLBACK_NOTE
        return RoadRouteResult(
            status=status,  # type: ignore[arg-type]
            dataset_version_id=self.dataset_version_id,
            routing_profile=self.profile.profile_id,
            origin=origin,
            destination=destination,
            origin_node_id=origin_node_id,
            destination_node_id=destination_node_id,
            origin_snap_distance_meters=origin_snap_m,
            destination_snap_distance_meters=dest_snap_m,
            visited_node_count=visited_count,
            failure_reason=failure_reason,
            routing_assumptions=self._assumptions_tuple(),
            geodesic_fallback_reference=fallback,
            geodesic_fallback_note=fallback_note,
            temporality=temporality,
        )

    def route(
        self,
        origin: OptionalCoordinate | Wgs84Coordinate | None,
        destination: OptionalCoordinate | Wgs84Coordinate | None,
        *,
        max_snap_distance_meters: float | None = None,
        max_visited_nodes: int | None = None,
        include_geodesic_fallback: bool = False,
        temporality: DatasetTemporalityResolution | None = None,
    ) -> RoadRouteResult:
        """Compute a deterministic shortest-distance road route with explicit failure handling."""
        orig_opt = _coerce_optional(origin, "origin_missing")
        dest_opt = _coerce_optional(destination, "destination_missing")

        if orig_opt.status == "missing" and dest_opt.status == "missing":
            return self._failure_result(
                status="missing_endpoints",
                origin=orig_opt,
                destination=dest_opt,
                failure_reason="Both origin and destination coordinates are missing.",
                temporality=temporality,
            )
        if orig_opt.status == "missing":
            return self._failure_result(
                status="missing_origin",
                origin=orig_opt,
                destination=dest_opt,
                failure_reason=f"Origin coordinate is missing ({orig_opt.missing_reason}).",
                temporality=temporality,
            )
        if dest_opt.status == "missing":
            return self._failure_result(
                status="missing_destination",
                origin=orig_opt,
                destination=dest_opt,
                failure_reason=f"Destination coordinate is missing ({dest_opt.missing_reason}).",
                temporality=temporality,
            )

        assert orig_opt.coordinate is not None and dest_opt.coordinate is not None
        o_coord = orig_opt.coordinate
        d_coord = dest_opt.coordinate

        o_in = self.coverage_bbox.contains(o_coord)
        d_in = self.coverage_bbox.contains(d_coord)
        if not o_in or not d_in:
            parts: list[str] = []
            if not o_in:
                hint = " (possible swapped lat/lon)" if is_likely_swapped_for_bbox(o_coord, self.coverage_bbox) else ""
                parts.append(f"origin outside regional graph coverage{hint}")
            if not d_in:
                hint = " (possible swapped lat/lon)" if is_likely_swapped_for_bbox(d_coord, self.coverage_bbox) else ""
                parts.append(f"destination outside regional graph coverage{hint}")
            return self._failure_result(
                status="out_of_coverage",
                origin=orig_opt,
                destination=dest_opt,
                failure_reason="; ".join(parts),
                include_geodesic_fallback=include_geodesic_fallback,
                temporality=temporality,
            )

        snap_limit = (
            max_snap_distance_meters
            if max_snap_distance_meters is not None
            else self.profile.max_snap_distance_meters
        )
        if snap_limit <= 0.0:
            raise ValueError("max_snap_distance_meters must be positive")
        visit_limit = (
            max_visited_nodes
            if max_visited_nodes is not None
            else self.profile.max_visited_nodes
        )
        if visit_limit <= 0:
            raise ValueError("max_visited_nodes must be positive")

        o_nid, o_snap = self.nearest_node(o_coord, max_snap_distance_meters=snap_limit)
        d_nid, d_snap = self.nearest_node(d_coord, max_snap_distance_meters=snap_limit)

        if o_nid is None or d_nid is None:
            reasons: list[str] = []
            if o_nid is None:
                reasons.append(
                    f"origin nearest node distance {o_snap:.1f}m exceeds limit {snap_limit:.1f}m"
                    if o_snap is not None
                    else "road graph contains no nodes"
                )
            if d_nid is None:
                reasons.append(
                    f"destination nearest node distance {d_snap:.1f}m exceeds limit {snap_limit:.1f}m"
                    if d_snap is not None
                    else "road graph contains no nodes"
                )
            return self._failure_result(
                status="snap_distance_exceeded",
                origin=orig_opt,
                destination=dest_opt,
                origin_node_id=o_nid,
                destination_node_id=d_nid,
                origin_snap_m=round(o_snap, 3) if o_snap is not None else None,
                dest_snap_m=round(d_snap, 3) if d_snap is not None else None,
                failure_reason="; ".join(reasons),
                include_geodesic_fallback=include_geodesic_fallback,
                temporality=temporality,
            )

        o_snap_r = round(o_snap, 3) if o_snap is not None else None
        d_snap_r = round(d_snap, 3) if d_snap is not None else None
        endpoint_geodesic_m = geodesic_distance_meters(o_coord, d_coord).distance_meters

        if endpoint_geodesic_m <= SAME_POINT_TOLERANCE_METERS:
            return RoadRouteResult(
                status="same_point",
                dataset_version_id=self.dataset_version_id,
                routing_profile=self.profile.profile_id,
                origin=orig_opt,
                destination=dest_opt,
                origin_node_id=o_nid,
                destination_node_id=d_nid,
                origin_snap_distance_meters=o_snap_r,
                destination_snap_distance_meters=d_snap_r,
                road_distance_meters=0.0,
                estimated_duration_seconds=0.0,
                path_node_ids=(o_nid,),
                path_edge_ids=(),
                route_geometry_lon_lat=(o_coord.to_geojson_position(),),
                visited_node_count=1,
                routing_assumptions=self._assumptions_tuple(),
                temporality=temporality,
            )

        if o_nid == d_nid:
            return self._failure_result(
                status="same_snapped_node",
                origin=orig_opt,
                destination=dest_opt,
                origin_node_id=o_nid,
                destination_node_id=d_nid,
                origin_snap_m=o_snap_r,
                dest_snap_m=d_snap_r,
                visited_count=1,
                failure_reason=(
                    f"Distinct origin and destination ({endpoint_geodesic_m:.2f} m geodesic separation) "
                    f"both snapped to arterial node {o_nid} "
                    f"(first-mile snap {o_snap_r:.1f} m, last-mile snap {d_snap_r:.1f} m); "
                    "arterial road graph resolution is insufficient to resolve road distance or duration."
                ),
                include_geodesic_fallback=include_geodesic_fallback,
                temporality=temporality,
            )

        if self._weak_component.get(o_nid) != self._weak_component.get(d_nid):
            return self._failure_result(
                status="disconnected",
                origin=orig_opt,
                destination=dest_opt,
                origin_node_id=o_nid,
                destination_node_id=d_nid,
                origin_snap_m=o_snap_r,
                dest_snap_m=d_snap_r,
                visited_count=0,
                failure_reason=(
                    f"Origin node {o_nid} and destination node {d_nid} lie in disconnected "
                    "road graph components."
                ),
                include_geodesic_fallback=include_geodesic_fallback,
                temporality=temporality,
            )

        # Deterministic Dijkstra with lexicographic tie-breaking:
        # (rounded_cost_mm, hop_count, path_edge_signature, node_id)
        # Store best state tuple per node: (cost_m, hops, last_edge_id)
        best_cost: dict[str, tuple[float, int, str]] = {o_nid: (0.0, 0, "")}
        prev_edge: dict[str, RoadEdgeRecord] = {}
        heap: list[tuple[float, int, str, str]] = [(0.0, 0, "", o_nid)]
        visited = 0

        while heap:
            cost_m, hops, last_eid, u = heapq.heappop(heap)
            best_u = best_cost.get(u)
            if best_u is None or (cost_m, hops, last_eid) > best_u:
                continue
            visited += 1
            if u == d_nid:
                return self._reconstruct_route(
                    origin=orig_opt,
                    destination=dest_opt,
                    origin_node_id=o_nid,
                    destination_node_id=d_nid,
                    origin_snap_m=o_snap,
                    dest_snap_m=d_snap,
                    prev_edge=prev_edge,
                    visited_count=visited,
                    temporality=temporality,
                )
            if visited >= visit_limit:
                return self._failure_result(
                    status="search_limit_exceeded",
                    origin=orig_opt,
                    destination=dest_opt,
                    origin_node_id=o_nid,
                    destination_node_id=d_nid,
                    origin_snap_m=o_snap_r,
                    dest_snap_m=d_snap_r,
                    visited_count=visited,
                    failure_reason=(
                        f"Bounded Dijkstra search limit exceeded after visiting {visited} nodes "
                        f"(max_visited_nodes={visit_limit})."
                    ),
                    include_geodesic_fallback=include_geodesic_fallback,
                    temporality=temporality,
                )
            for edge in self._adj.get(u, ()):
                v = edge.to_node_id
                cand = (round(cost_m + edge.length_meters, 6), hops + 1, edge.edge_id)
                existing = best_cost.get(v)
                if existing is None or cand < existing:
                    best_cost[v] = cand
                    prev_edge[v] = edge
                    heapq.heappush(heap, (cand[0], cand[1], cand[2], v))

        return self._failure_result(
            status="unreachable",
            origin=orig_opt,
            destination=dest_opt,
            origin_node_id=o_nid,
            destination_node_id=d_nid,
            origin_snap_m=o_snap_r,
            dest_snap_m=d_snap_r,
            visited_count=visited,
            failure_reason=(
                f"Destination node {d_nid} is unreachable from {o_nid} under directional "
                f"and access restrictions ({self.profile.profile_id})."
            ),
            include_geodesic_fallback=include_geodesic_fallback,
            temporality=temporality,
        )

    def route_raw(
        self,
        *,
        origin_latitude: object,
        origin_longitude: object,
        destination_latitude: object,
        destination_longitude: object,
        max_snap_distance_meters: float | None = None,
        max_visited_nodes: int | None = None,
        include_geodesic_fallback: bool = False,
        temporality: DatasetTemporalityResolution | None = None,
    ) -> RoadRouteResult:
        """Route from unvalidated raw inputs, returning explicit ``invalid_coordinates`` on errors."""
        try:
            origin = _parse_raw_endpoint(origin_latitude, origin_longitude, "origin")
            destination = _parse_raw_endpoint(
                destination_latitude, destination_longitude, "destination"
            )
        except (ValueError, TypeError) as exc:
            return self._failure_result(
                status="invalid_coordinates",
                origin=OptionalCoordinate.missing("invalid_or_rejected"),
                destination=OptionalCoordinate.missing("invalid_or_rejected"),
                failure_reason=str(exc),
                temporality=temporality,
            )
        return self.route(
            origin,
            destination,
            max_snap_distance_meters=max_snap_distance_meters,
            max_visited_nodes=max_visited_nodes,
            include_geodesic_fallback=include_geodesic_fallback,
            temporality=temporality,
        )

    def _reconstruct_route(
        self,
        *,
        origin: OptionalCoordinate,
        destination: OptionalCoordinate,
        origin_node_id: str,
        destination_node_id: str,
        origin_snap_m: float | None,
        dest_snap_m: float | None,
        prev_edge: dict[str, RoadEdgeRecord],
        visited_count: int,
        temporality: DatasetTemporalityResolution | None,
    ) -> RoadRouteResult:
        edges_rev: list[RoadEdgeRecord] = []
        nodes_rev: list[str] = [destination_node_id]
        curr = destination_node_id
        while curr != origin_node_id:
            edge = prev_edge[curr]
            edges_rev.append(edge)
            curr = edge.from_node_id
            nodes_rev.append(curr)
        edges_fwd = list(reversed(edges_rev))
        nodes_fwd = tuple(reversed(nodes_rev))

        total_length = round(sum(e.length_meters for e in edges_fwd), 3)
        total_duration = round(sum(e.estimated_duration_seconds for e in edges_fwd), 3)
        geom: list[tuple[float, float]] = []
        for edge in edges_fwd:
            for pt in edge.geometry_lon_lat:
                if not geom or geom[-1] != pt:
                    geom.append(pt)

        return RoadRouteResult(
            status="connected",
            dataset_version_id=self.dataset_version_id,
            routing_profile=self.profile.profile_id,
            origin=origin,
            destination=destination,
            origin_node_id=origin_node_id,
            destination_node_id=destination_node_id,
            origin_snap_distance_meters=round(origin_snap_m, 3) if origin_snap_m is not None else None,
            destination_snap_distance_meters=round(dest_snap_m, 3) if dest_snap_m is not None else None,
            road_distance_meters=total_length,
            estimated_duration_seconds=total_duration,
            path_node_ids=nodes_fwd,
            path_edge_ids=tuple(e.edge_id for e in edges_fwd),
            route_geometry_lon_lat=tuple(geom),
            visited_node_count=visited_count,
            routing_assumptions=self._assumptions_tuple(),
            temporality=temporality,
        )


def _coerce_optional(
    value: OptionalCoordinate | Wgs84Coordinate | None,
    missing_reason: str,
) -> OptionalCoordinate:
    if value is None:
        return OptionalCoordinate.missing(missing_reason)
    if isinstance(value, OptionalCoordinate):
        return value
    if isinstance(value, Wgs84Coordinate):
        return OptionalCoordinate(status="present", coordinate=value)
    raise TypeError("Expected OptionalCoordinate, Wgs84Coordinate, or None")


def _parse_raw_endpoint(lat: object, lon: object, label: str) -> OptionalCoordinate:
    if lat is None and lon is None:
        return OptionalCoordinate.missing(f"{label}_missing")
    if (lat is None) != (lon is None):
        raise ValueError(f"Partial {label} coordinate pair: both latitude and longitude required")
    return OptionalCoordinate.present(latitude=lat, longitude=lon)  # type: ignore[arg-type]
