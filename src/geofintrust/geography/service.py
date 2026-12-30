"""High-level Phase 05/05A geographical context service (bundle-backed or PostGIS-backed).

PHASE 05A CORRECTIVE GUARANTEES:
- H-01 (Historical Observation Cutoff Enforcement): Every observation passes through
  ``FeatureConsumerBoundary`` enforcing ``occurred_at <= as_of AND available_at <= as_of``
  before any geographical lookup, network separation, physical travel assessment, missing
  location list, temporal metadata, or route is derived. ``allow_retrospective_reference``
  never authorizes future customer observations. Strict UTC timestamps are required.
- H-02 (Tenant, Subject and Trace Attribution): ``assess_observations_context`` requires an
  explicit trusted ``GeographicAssessmentScope`` (never inferring tenant/trace from input
  records) and fails closed on cross-tenant, cross-trace, or mismatched-subject inputs.
- H-03 (Authoritative Dataset Activation & Version Pinning): Database-backed current queries
  strictly follow the explicitly activated dataset (never staged/superseded versions);
  historical ``as_of`` queries use ``dataset_activation_history``; each service operation pins
  one resolved ``dataset_version_id`` across all nested lookups and route calculations.
- Scalability Hardening B: Enforces explicit CPU-first observation and pairwise assessment
  budgets (``DEFAULT_MAX_ASSESSMENT_OBSERVATIONS``, ``DEFAULT_MAX_PAIR_ASSESSMENTS``),
  failing explicitly via ``GeographicBudgetExceededError`` rather than silently truncating.
"""

from __future__ import annotations

import json
import threading
from collections.abc import Sequence
from datetime import datetime
from pathlib import Path

from geofintrust.contracts.events import ObservationRecord
from geofintrust.contracts.feature_boundary import (
    CrossTenantBoundaryError,
    FeatureConsumerBoundary,
    TruthLeakageError,
)
from geofintrust.geography.coordinates import (
    OptionalCoordinate,
    Wgs84Coordinate,
    is_likely_swapped_for_bbox,
    point_in_multipolygon,
)
from geofintrust.geography.distance import (
    GeodesicMeasurement,
    NetworkEndpointSeparation,
    PhysicalTravelAssessment,
    assess_physical_travel_pair,
    calculate_network_endpoint_separation,
    geodesic_distance_meters,
)
from geofintrust.geography.importers import LoadedGeographyBundle, load_verified_bundle
from geofintrust.geography.models import (
    AdminBoundaryRecord,
    GeographicAssessmentScope,
    GeographicBudgetExceededError,
    GeographicContextAssessment,
    GeographicLookupResult,
    GeographicScopeError,
    NearestPublicPlace,
    NetworkEndpointReference,
    PublicPlaceRecord,
    RoadRouteResult,
)
from geofintrust.geography.provenance import (
    DatasetProvenanceManifest,
    DatasetTemporalityResolution,
    build_temporality_resolution,
    manifest_ineligibility_reasons,
    require_utc_instant,
    resolve_dataset_temporality,
)
from geofintrust.geography.repository import (
    DatasetVersionNotFoundError,
    GeographyReadRepository,
    NoActiveDatasetError,
)
from geofintrust.geography.routing import DEFAULT_ROUTING_PROFILE, RoadGraph

DEFAULT_MAX_ASSESSMENT_OBSERVATIONS = 500
DEFAULT_MAX_PAIR_ASSESSMENTS = 2_000


class GeographyService:
    """Unified offline-capable or PostGIS-backed Phase 05/05A geographical context service."""

    def __init__(
        self,
        *,
        bundles: Sequence[LoadedGeographyBundle] = (),
        active_dataset_version_id: str | None = None,
        read_repository: GeographyReadRepository | None = None,
    ) -> None:
        if not bundles and read_repository is None:
            raise ValueError("GeographyService requires at least one bundle or a read_repository")
        self._bundles: dict[str, LoadedGeographyBundle] = {
            b.manifest.dataset_version_id: b for b in bundles
        }
        self._repo = read_repository
        self._graph_cache: dict[str, RoadGraph] = {}
        self._cache_lock = threading.Lock()

        if active_dataset_version_id is not None:
            if active_dataset_version_id and active_dataset_version_id not in self._bundles:
                raise DatasetVersionNotFoundError(
                    f"Unknown active_dataset_version_id: {active_dataset_version_id}"
                )
            self._active_bundle_id: str | None = active_dataset_version_id
        elif len(self._bundles) == 1:
            self._active_bundle_id = next(iter(self._bundles))
        elif self._bundles:
            latest = max(
                self._bundles.values(),
                key=lambda b: (
                    b.manifest.available_at,
                    b.manifest.effective_from,
                    b.manifest.dataset_version_id,
                ),
            )
            self._active_bundle_id = latest.manifest.dataset_version_id
        else:
            self._active_bundle_id = None

    @classmethod
    def from_bundle_dir(cls, bundle_dir: Path) -> GeographyService:
        return cls(bundles=(load_verified_bundle(bundle_dir),))

    @classmethod
    def from_repository(cls, read_repository: GeographyReadRepository) -> GeographyService:
        return cls(read_repository=read_repository)

    def activate_bundle(self, dataset_version_id: str | None) -> None:
        """Explicitly set or clear the active dataset version for standalone bundle mode."""
        if self._repo is not None:
            raise RuntimeError("Use GeographyAdminRepository.activate_version() for DB-backed services")
        if dataset_version_id is None:
            self._active_bundle_id = ""
            return
        if dataset_version_id not in self._bundles:
            raise DatasetVersionNotFoundError(
                f"Unknown standalone bundle version: {dataset_version_id}"
            )
        self._active_bundle_id = dataset_version_id

    def _all_bundle_manifests(self) -> tuple[DatasetProvenanceManifest, ...]:
        return tuple(
            self._bundles[k].manifest
            for k in sorted(
                self._bundles,
                key=lambda k: (self._bundles[k].manifest.available_at, k),
            )
        )

    def get_active_manifest(self) -> DatasetProvenanceManifest:
        """Return the explicitly active dataset manifest, raising ``NoActiveDatasetError`` if none."""
        if self._repo is not None:
            active = self._repo.get_active_manifest()
            if active is None:
                raise NoActiveDatasetError("No geographical dataset version is currently active")
            return active
        if not self._active_bundle_id or self._active_bundle_id not in self._bundles:
            raise NoActiveDatasetError("No geographical dataset version is currently active")
        return self._bundles[self._active_bundle_id].manifest

    def resolve_dataset(
        self,
        *,
        dataset_version_id: str | None = None,
        as_of: datetime | None = None,
        observation_occurred_at: datetime | None = None,
        observation_available_at: datetime | None = None,
        allow_retrospective_reference: bool = False,
    ) -> tuple[DatasetProvenanceManifest | None, DatasetTemporalityResolution]:
        """Resolve one authoritative dataset version respecting explicit activation and UTC cutoffs."""
        as_of_utc = require_utc_instant(as_of, "as_of") if as_of is not None else None
        occ_utc = (
            require_utc_instant(observation_occurred_at, "observation_occurred_at")
            if observation_occurred_at is not None
            else None
        )
        avail_utc = (
            require_utc_instant(observation_available_at, "observation_available_at")
            if observation_available_at is not None
            else None
        )

        if self._repo is None:
            return resolve_dataset_temporality(
                self._all_bundle_manifests(),
                as_of=as_of_utc,
                observation_occurred_at=occ_utc,
                observation_available_at=avail_utc,
                allow_retrospective_reference=allow_retrospective_reference,
                active_dataset_version_id=self._active_bundle_id,
                explicit_dataset_version_id=dataset_version_id,
            )

        # 1. Explicit version lookup: preserves version-pinned inspection when as_of is None,
        #    and strictly enforces historical eligibility (source/acquisition/availability/import/
        #    effective-window/activation-history) whenever as_of is provided (R-01).
        if dataset_version_id is not None:
            manifest, summary = self._repo.get_dataset_record(dataset_version_id)
            if as_of_utc is None:
                latest_act = self._repo.get_latest_activation_record(dataset_version_id)
                return manifest, build_temporality_resolution(
                    manifest,
                    requested_as_of=None,
                    observation_occurred_at=occ_utc,
                    observation_available_at=avail_utc,
                    dataset_imported_at=summary.imported_at,
                    dataset_activated_at=summary.activated_at,
                    dataset_activation_recorded_at=(
                        latest_act.recorded_at if latest_act is not None else None
                    ),
                    explicit_pinned=True,
                )

            reasons = list(manifest_ineligibility_reasons(manifest, as_of_utc))
            if summary.imported_at > as_of_utc:
                reasons.append("imported_at after cutoff")
            act_rec = self._repo.get_version_activation_at_cutoff(dataset_version_id, as_of_utc)
            if act_rec is None:
                reasons.append("not operationally activated (or deactivated) by cutoff")

            if not reasons:
                return manifest, build_temporality_resolution(
                    manifest,
                    requested_as_of=as_of_utc,
                    observation_occurred_at=occ_utc,
                    observation_available_at=avail_utc,
                    dataset_imported_at=summary.imported_at,
                    dataset_activated_at=act_rec.activated_at if act_rec is not None else summary.activated_at,
                    dataset_activation_recorded_at=act_rec.recorded_at if act_rec is not None else None,
                )

            joined = "; ".join(reasons)
            if allow_retrospective_reference:
                latest_act = self._repo.get_latest_activation_record(dataset_version_id)
                return manifest, build_temporality_resolution(
                    manifest,
                    requested_as_of=as_of_utc,
                    observation_occurred_at=occ_utc,
                    observation_available_at=avail_utc,
                    dataset_imported_at=summary.imported_at,
                    dataset_activated_at=summary.activated_at,
                    dataset_activation_recorded_at=(
                        latest_act.recorded_at if latest_act is not None else None
                    ),
                    retrospective_override=True,
                    note_override=(
                        f"Retrospective contextual reference only: explicitly requested dataset "
                        f"'{manifest.dataset_version_id}' is ineligible at cutoff "
                        f"{as_of_utc.isoformat()} ({joined}); newer map data does not prove historical existence."
                    ),
                )

            return None, DatasetTemporalityResolution(
                requested_as_of=as_of_utc,
                observation_occurred_at=occ_utc,
                observation_available_at=avail_utc,
                dataset_version_id=None,
                reference_temporality="historical_reference_unavailable",
                historical_existence_unproven=True,
                note=(
                    f"Explicitly requested dataset '{manifest.dataset_version_id}' is ineligible at "
                    f"cutoff {as_of_utc.isoformat()} ({joined}); refusing to substitute another dataset."
                ),
            )

        # 2. Current operational query (as_of=None): strictly follow explicitly activated dataset
        if as_of_utc is None:
            active_rec = self._repo.get_active_dataset_record()
            if active_rec is None:
                return None, DatasetTemporalityResolution(
                    requested_as_of=None,
                    observation_occurred_at=occ_utc,
                    observation_available_at=avail_utc,
                    reference_temporality="no_active_dataset",
                    historical_existence_unproven=True,
                    note="No geographical reference dataset version is currently active.",
                )
            manifest, summary = active_rec
            latest_act = self._repo.get_latest_activation_record(manifest.dataset_version_id)
            return manifest, build_temporality_resolution(
                manifest,
                requested_as_of=None,
                observation_occurred_at=occ_utc,
                observation_available_at=avail_utc,
                dataset_imported_at=summary.imported_at,
                dataset_activated_at=summary.activated_at,
                dataset_activation_recorded_at=(
                    latest_act.recorded_at if latest_act is not None else None
                ),
            )

        # 3. Historical point-in-time query (as_of provided): resolve via operational activation history
        hist_rec = self._repo.resolve_dataset_version_for_cutoff(as_of_utc)
        if hist_rec is not None:
            manifest, summary, act_rec = hist_rec
            return manifest, build_temporality_resolution(
                manifest,
                requested_as_of=as_of_utc,
                observation_occurred_at=occ_utc,
                observation_available_at=avail_utc,
                dataset_imported_at=summary.imported_at,
                dataset_activated_at=act_rec.activated_at if act_rec is not None else summary.activated_at,
                dataset_activation_recorded_at=act_rec.recorded_at if act_rec is not None else None,
            )

        if allow_retrospective_reference:
            active_rec = self._repo.get_active_dataset_record()
            if active_rec is None:
                return None, DatasetTemporalityResolution(
                    requested_as_of=as_of_utc,
                    observation_occurred_at=occ_utc,
                    observation_available_at=avail_utc,
                    reference_temporality="no_active_dataset",
                    historical_existence_unproven=True,
                    note="No active geographical dataset is available for retrospective contextualization.",
                )
            manifest, summary = active_rec
            latest_act = self._repo.get_latest_activation_record(manifest.dataset_version_id)
            return manifest, build_temporality_resolution(
                manifest,
                requested_as_of=as_of_utc,
                observation_occurred_at=occ_utc,
                observation_available_at=avail_utc,
                dataset_imported_at=summary.imported_at,
                dataset_activated_at=summary.activated_at,
                dataset_activation_recorded_at=(
                    latest_act.recorded_at if latest_act is not None else None
                ),
                retrospective_override=True,
            )

        return None, DatasetTemporalityResolution(
            requested_as_of=as_of_utc,
            observation_occurred_at=occ_utc,
            observation_available_at=avail_utc,
            reference_temporality="historical_reference_unavailable",
            historical_existence_unproven=True,
            note=(
                "Historical geographical coverage unavailable at requested cutoff "
                "(no activated dataset version was imported, available and effective by cutoff)."
            ),
        )

    def list_boundaries(self, dataset_version_id: str | None = None) -> tuple[AdminBoundaryRecord, ...]:
        dv_id = dataset_version_id or self.get_active_manifest().dataset_version_id
        if self._repo is not None:
            return self._repo.list_boundaries(dv_id)
        return self._bundles[dv_id].boundaries

    def list_public_places(
        self,
        *,
        dataset_version_id: str | None = None,
        municipality: str | None = None,
        category: str | None = None,
    ) -> tuple[PublicPlaceRecord, ...]:
        dv_id = dataset_version_id or self.get_active_manifest().dataset_version_id
        if self._repo is not None:
            return self._repo.list_public_places(dv_id, municipality=municipality, category=category)
        items = self._bundles[dv_id].public_places
        if municipality is not None:
            items = tuple(p for p in items if p.municipality == municipality)
        if category is not None:
            items = tuple(p for p in items if p.category == category)
        return items

    def list_network_endpoints(
        self,
        *,
        dataset_version_id: str | None = None,
    ) -> tuple[NetworkEndpointReference, ...]:
        dv_id = dataset_version_id or self.get_active_manifest().dataset_version_id
        if self._repo is not None:
            return self._repo.list_network_endpoints(dv_id)
        return self._bundles[dv_id].network_endpoints

    def resolve_network_endpoint(
        self,
        label: str,
        *,
        dataset_version_id: str | None = None,
    ) -> NetworkEndpointReference | None:
        normalized = label.strip().lower()
        for ep in self.list_network_endpoints(dataset_version_id=dataset_version_id):
            if ep.label.lower() == normalized or ep.endpoint_ref_id.lower() == normalized:
                return ep
        return None

    def get_road_graph(self, dataset_version_id: str | None = None) -> RoadGraph:
        dv_id = dataset_version_id or self.get_active_manifest().dataset_version_id
        if dv_id in self._bundles:
            return self._bundles[dv_id].road_graph
        with self._cache_lock:
            cached = self._graph_cache.get(dv_id)
        if cached is not None:
            return cached
        assert self._repo is not None
        loaded = self._repo.load_road_graph(dv_id)
        with self._cache_lock:
            self._graph_cache[dv_id] = loaded
        return loaded

    @staticmethod
    def measure_geodesic_distance(
        origin: Wgs84Coordinate,
        destination: Wgs84Coordinate,
    ) -> GeodesicMeasurement:
        return geodesic_distance_meters(origin, destination)

    def lookup_coordinate(
        self,
        coord_or_opt: OptionalCoordinate | Wgs84Coordinate | None,
        *,
        dataset_version_id: str | None = None,
        as_of: datetime | None = None,
        observation_occurred_at: datetime | None = None,
        allow_retrospective_reference: bool = False,
        nearest_limit: int = 3,
    ) -> GeographicLookupResult:
        """Resolve regional administrative boundary and nearest public places for a coordinate."""
        manifest, temporality = self.resolve_dataset(
            dataset_version_id=dataset_version_id,
            as_of=as_of,
            observation_occurred_at=observation_occurred_at,
            allow_retrospective_reference=allow_retrospective_reference,
        )
        opt = (
            OptionalCoordinate.missing("coordinate_none")
            if coord_or_opt is None
            else (
                coord_or_opt
                if isinstance(coord_or_opt, OptionalCoordinate)
                else OptionalCoordinate(status="present", coordinate=coord_or_opt)
            )
        )
        if opt.status == "missing" or opt.coordinate is None:
            return GeographicLookupResult(
                dataset_version_id=manifest.dataset_version_id if manifest else None,
                coordinate_status="missing",
                coordinate=None,
                within_corridor_coverage=False,
                temporality=temporality,
                note=(
                    f"Location coordinate is missing ({opt.missing_reason}); "
                    "no fallback coordinate or inferred place assigned."
                ),
            )
        if manifest is None:
            return GeographicLookupResult(
                dataset_version_id=None,
                coordinate_status="present",
                coordinate=opt.coordinate,
                within_corridor_coverage=False,
                temporality=temporality,
                note=temporality.note,
            )

        pinned_dv_id = manifest.dataset_version_id
        coord = opt.coordinate
        in_bbox = manifest.coverage_bbox.contains(coord)
        swapped = is_likely_swapped_for_bbox(coord, manifest.coverage_bbox)
        if not in_bbox:
            hint = " Coordinates appear to have swapped latitude and longitude." if swapped else ""
            return GeographicLookupResult(
                dataset_version_id=pinned_dv_id,
                coordinate_status="present",
                coordinate=coord,
                within_corridor_coverage=False,
                likely_swapped_axes=swapped,
                temporality=temporality,
                note=f"Coordinate lies outside the bounded Münster-Dortmund regional corridor.{hint}",
            )

        muni_code: str | None = None
        muni_name: str | None = None
        if self._repo is not None:
            hit = self._repo.find_containing_boundary(pinned_dv_id, coord)
            if hit is not None:
                muni_code, muni_name = hit
            nearest = self._repo.find_nearest_public_places(
                pinned_dv_id, coord, limit=nearest_limit
            )
        else:
            bundle = self._bundles[pinned_dv_id]
            for bnd in bundle.boundaries:
                if point_in_multipolygon(coord, bnd.multipolygon_coordinates):
                    muni_code, muni_name = bnd.boundary_code, bnd.name
                    break
            ranked = sorted(
                (
                    NearestPublicPlace(
                        place=p,
                        geodesic_distance_meters=round(
                            geodesic_distance_meters(coord, p.coordinate).distance_meters, 3
                        ),
                    )
                    for p in bundle.public_places
                ),
                key=lambda item: (item.geodesic_distance_meters, item.place.place_id),
            )
            nearest = tuple(ranked[: max(1, min(nearest_limit, 20))])

        return GeographicLookupResult(
            dataset_version_id=pinned_dv_id,
            coordinate_status="present",
            coordinate=coord,
            within_corridor_coverage=True,
            municipality_code=muni_code,
            municipality_name=muni_name,
            nearest_public_places=nearest,
            temporality=temporality,
            note=(
                f"Resolved within {muni_name} ({muni_code}); nearest public places are contextual "
                "reference points only and do not establish customer physical identity."
                if muni_name
                else "Within corridor bounding box outside imported municipal boundary polygons."
            ),
        )

    def route(
        self,
        origin: OptionalCoordinate | Wgs84Coordinate | None,
        destination: OptionalCoordinate | Wgs84Coordinate | None,
        *,
        dataset_version_id: str | None = None,
        as_of: datetime | None = None,
        observation_occurred_at: datetime | None = None,
        allow_retrospective_reference: bool = False,
        max_snap_distance_meters: float | None = None,
        max_visited_nodes: int | None = None,
        include_geodesic_fallback: bool = False,
    ) -> RoadRouteResult:
        """Compute deterministic road route under one pinned, temporally resolved dataset version."""
        manifest, temporality = self.resolve_dataset(
            dataset_version_id=dataset_version_id,
            as_of=as_of,
            observation_occurred_at=observation_occurred_at,
            allow_retrospective_reference=allow_retrospective_reference,
        )
        if manifest is None:
            o_opt = (
                OptionalCoordinate.missing("origin_missing")
                if origin is None
                else (
                    origin
                    if isinstance(origin, OptionalCoordinate)
                    else OptionalCoordinate(status="present", coordinate=origin)
                )
            )
            d_opt = (
                OptionalCoordinate.missing("destination_missing")
                if destination is None
                else (
                    destination
                    if isinstance(destination, OptionalCoordinate)
                    else OptionalCoordinate(status="present", coordinate=destination)
                )
            )
            return RoadRouteResult(
                status="dataset_unavailable",
                dataset_version_id="UNAVAILABLE",
                routing_profile=DEFAULT_ROUTING_PROFILE.profile_id,
                origin=o_opt,
                destination=d_opt,
                failure_reason=temporality.note,
                temporality=temporality,
            )

        graph = self.get_road_graph(manifest.dataset_version_id)
        return graph.route(
            origin,
            destination,
            max_snap_distance_meters=max_snap_distance_meters,
            max_visited_nodes=max_visited_nodes,
            include_geodesic_fallback=include_geodesic_fallback,
            temporality=temporality,
        )

    @staticmethod
    def _logical_observation_signature(obs: ObservationRecord) -> str:
        """Canonical logical payload excluding delivery timestamps (mirrors Phase 03 deduplication)."""
        return json.dumps(
            obs.model_dump(mode="json", exclude={"received_at", "available_at"}),
            sort_keys=True,
            separators=(",", ":"),
        )

    def _validate_and_filter_observations(
        self,
        observations: Sequence[ObservationRecord],
        *,
        scope: GeographicAssessmentScope,
        as_of: datetime | None,
        strict_temporal: bool,
        max_observations: int,
    ) -> list[ObservationRecord]:
        """Enforce input budget, tenant/trace/subject scope, truth isolation, deduplication & ordering."""
        if max_observations <= 0:
            raise ValueError("max_observations must be strictly positive")
        if len(observations) > max_observations:
            raise GeographicBudgetExceededError(
                f"Observation count ({len(observations)}) exceeds bounded assessment limit "
                f"({max_observations}); reduce scope explicitly rather than silently truncating."
            )

        # Validate every record's contract type, tenant scope, trace/subject attribution,
        # and (when as_of is provided) point-in-time visibility BEFORE any derivation.
        boundary: FeatureConsumerBoundary | None = None
        if as_of is not None:
            boundary = FeatureConsumerBoundary(tenant_id=scope.tenant_id, decision_at=as_of)

        by_logical_key: dict[tuple[str, str, str], tuple[ObservationRecord, str]] = {}
        for obs in observations:
            if not isinstance(obs, ObservationRecord):
                raise TruthLeakageError(
                    "Geographical assessment accepts only validated ObservationRecord contracts"
                )
            if obs.tenant_id != scope.tenant_id:
                raise CrossTenantBoundaryError(
                    "Observation tenant_id disagrees with authorized GeographicAssessmentScope"
                )
            if scope.scope_mode == "case_trace":
                if obs.trace_id != scope.trace_id:
                    raise GeographicScopeError(
                        "Observation trace_id disagrees with case_trace GeographicAssessmentScope"
                    )
                if scope.subject_ref is not None and obs.subject_ref != scope.subject_ref:
                    raise GeographicScopeError(
                        "Observation subject_ref disagrees with expected GeographicAssessmentScope"
                    )
            else:
                # Explicitly authorized subject_multi_session scope
                if obs.subject_ref != scope.subject_ref:
                    raise GeographicScopeError(
                        "Observation subject_ref disagrees with subject_multi_session scope"
                    )
                if (
                    scope.authorized_trace_ids is not None
                    and obs.trace_id not in scope.authorized_trace_ids
                ):
                    raise GeographicScopeError(
                        "Observation trace_id is outside authorized_trace_ids for subject scope"
                    )

            if not (obs.occurred_at <= obs.received_at <= obs.available_at):
                raise ValueError(f"Observation {obs.event_id} violates occurred <= received <= available")

            if boundary is not None:
                admitted = boundary.admit(obs, strict_temporal=strict_temporal)
                if admitted is None:
                    continue
                assert isinstance(admitted, ObservationRecord)
                candidate = admitted
            else:
                candidate = obs

            logical_key = (candidate.tenant_id, candidate.source, candidate.event_id)
            sig = self._logical_observation_signature(candidate)
            existing = by_logical_key.get(logical_key)
            if existing is None:
                by_logical_key[logical_key] = (candidate, sig)
            else:
                prev_obs, prev_sig = existing
                if prev_sig != sig:
                    raise ValueError(
                        f"Conflicting duplicate observation for source-scoped key "
                        f"({candidate.tenant_id}, {candidate.source}, {candidate.event_id})"
                    )
                # Identical duplicate replay: keep deterministic earliest-available canonical copy
                if (candidate.available_at, candidate.received_at) < (
                    prev_obs.available_at,
                    prev_obs.received_at,
                ):
                    by_logical_key[logical_key] = (candidate, sig)

        eligible = [entry[0] for entry in by_logical_key.values()]
        # Complete strict total order consistent with source-scoped (tenant_id, source, event_id)
        eligible.sort(
            key=lambda o: (
                o.occurred_at,
                o.available_at,
                o.received_at,
                o.tenant_id,
                o.source,
                o.event_id,
            )
        )
        return eligible

    def assess_observations_context(
        self,
        observations: Sequence[ObservationRecord],
        *,
        scope: GeographicAssessmentScope | None = None,
        as_of: datetime | None = None,
        dataset_version_id: str | None = None,
        allow_retrospective_reference: bool = False,
        strict_temporal: bool = False,
        max_observations: int = DEFAULT_MAX_ASSESSMENT_OBSERVATIONS,
        max_pair_assessments: int = DEFAULT_MAX_PAIR_ASSESSMENTS,
    ) -> GeographicContextAssessment:
        """Contextualize Phase 02/04 observations under trusted scope, as_of cutoff, and ADR-13.

        - Requires an explicit ``GeographicAssessmentScope`` (fails closed if omitted).
        - Enforces ``occurred_at <= as_of AND available_at <= as_of`` BEFORE all derivations;
          ``allow_retrospective_reference`` governs reference geography only, NEVER observations.
        - Pins a single resolved ``dataset_version_id`` across boundaries, endpoints, and routing.
        - Enforces bounded CPU/memory limits (``max_observations``, ``max_pair_assessments``)
          explicitly without silent truncation.
        """
        if not isinstance(scope, GeographicAssessmentScope):
            raise GeographicScopeError(
                "assess_observations_context requires an explicit trusted GeographicAssessmentScope"
            )
        if max_pair_assessments <= 0:
            raise ValueError("max_pair_assessments must be strictly positive")

        as_of_utc = require_utc_instant(as_of, "as_of") if as_of is not None else None

        # 1. Fail-closed tenant/trace/subject attribution and point-in-time observation filtering
        ordered_obs = self._validate_and_filter_observations(
            observations,
            scope=scope,
            as_of=as_of_utc,
            strict_temporal=strict_temporal,
            max_observations=max_observations,
        )

        # 2. Enforce pairwise assessment scalability budget BEFORE allocating pair objects
        phys_count = sum(1 for o in ordered_obs if o.event_type == "physical.estimate")
        non_phys_count = len(ordered_obs) - phys_count
        candidate_pairs = (phys_count * (phys_count - 1)) // 2 + (phys_count * non_phys_count)
        if candidate_pairs > max_pair_assessments:
            raise GeographicBudgetExceededError(
                f"Candidate observation pairs ({candidate_pairs}) exceed bounded assessment limit "
                f"({max_pair_assessments}); narrow the time window or scope explicitly."
            )

        # 3. Compute temporal metadata strictly from ELIGIBLE observations only
        earliest_occ = min((o.occurred_at for o in ordered_obs), default=None)
        latest_avail = max((o.available_at for o in ordered_obs), default=None)

        # 4. Resolve and PIN one single geographical dataset version for the entire assessment
        manifest, temporality = self.resolve_dataset(
            dataset_version_id=dataset_version_id,
            as_of=as_of_utc,
            observation_occurred_at=earliest_occ,
            observation_available_at=latest_avail,
            allow_retrospective_reference=allow_retrospective_reference,
        )
        pinned_dv_id = manifest.dataset_version_id if manifest is not None else None

        missing_ids = tuple(
            o.event_id for o in ordered_obs if o.latitude is None or o.longitude is None
        )
        missing_source_refs = tuple(
            f"{o.source}:{o.event_id}" for o in ordered_obs if o.latitude is None or o.longitude is None
        )

        # 5. Resolve separate network endpoint references using pinned_dv_id only
        resolved_net_refs: list[NetworkEndpointReference] = []
        seen_net_ids: set[str] = set()
        net_entries: list[tuple[datetime, str, str, str, Wgs84Coordinate]] = []

        if pinned_dv_id is not None:
            boundaries = self.list_boundaries(pinned_dv_id)
            b_by_name = {b.name.lower(): b for b in boundaries}
            for obs in ordered_obs:
                if obs.event_type != "network.endpoint" or not obs.endpoint_label:
                    continue
                ep = self.resolve_network_endpoint(
                    obs.endpoint_label, dataset_version_id=pinned_dv_id
                )
                if ep is not None:
                    if ep.endpoint_ref_id not in seen_net_ids:
                        seen_net_ids.add(ep.endpoint_ref_id)
                        resolved_net_refs.append(ep)
                    net_entries.append((obs.occurred_at, obs.source, obs.event_id, ep.label, ep.coordinate))
                elif obs.endpoint_label.strip().lower() in b_by_name:
                    bnd = b_by_name[obs.endpoint_label.strip().lower()]
                    net_entries.append((obs.occurred_at, obs.source, obs.event_id, bnd.name, bnd.centroid))

        net_seps: list[NetworkEndpointSeparation] = []
        for idx in range(len(net_entries) - 1):
            t1, src1, eid1, l1, c1 = net_entries[idx]
            t2, src2, eid2, l2, c2 = net_entries[idx + 1]
            if l1 != l2:
                rel = "simultaneous_undirected" if t1 == t2 else "chronological_pair"
                net_seps.append(
                    calculate_network_endpoint_separation(
                        origin_endpoint_label=l1,
                        origin_coordinate=c1,
                        destination_endpoint_label=l2,
                        destination_coordinate=c2,
                        temporal_relation=rel,
                        origin_source=src1,
                        origin_event_id=eid1,
                        destination_source=src2,
                        destination_event_id=eid2,
                    )
                )

        # 6. Evaluate eligible physical observations strictly under ADR-13 + scope rules
        phys_established = [o for o in ordered_obs if o.physical_position_established]
        phys_status = "observed" if phys_established else "unknown"

        allow_cross_trace = scope.scope_mode == "subject_multi_session"
        assessments: list[PhysicalTravelAssessment] = []
        supported_pair: tuple[ObservationRecord, ObservationRecord] | None = None
        for idx, earlier in enumerate(ordered_obs):
            for later in ordered_obs[idx + 1 :]:
                if earlier.event_type == "physical.estimate" or later.event_type == "physical.estimate":
                    res = assess_physical_travel_pair(
                        earlier,
                        later,
                        expected_tenant_id=scope.tenant_id,
                        expected_subject_ref=scope.subject_ref,
                        expected_trace_id=scope.trace_id if not allow_cross_trace else None,
                        allow_cross_trace=allow_cross_trace,
                    )
                    assessments.append(res)
                    if res.physical_travel_status == "observed_physical" and supported_pair is None:
                        supported_pair = (earlier, later)

        travel_status = "observed_physical" if supported_pair is not None else "unestablished"

        # 7. Compute contextual road route using the exact PINNED dataset_version_id
        contextual_route: RoadRouteResult | None = None
        if supported_pair is not None and pinned_dv_id is not None:
            e1, e2 = supported_pair
            assert e1.latitude is not None and e1.longitude is not None
            assert e2.latitude is not None and e2.longitude is not None
            graph = self.get_road_graph(pinned_dv_id)
            contextual_route = graph.route(
                Wgs84Coordinate(latitude=e1.latitude, longitude=e1.longitude),
                Wgs84Coordinate(latitude=e2.latitude, longitude=e2.longitude),
                include_geodesic_fallback=True,
                temporality=temporality,
            )

        return GeographicContextAssessment(
            tenant_id=scope.tenant_id,
            scope_mode=scope.scope_mode,
            trace_id=scope.trace_id,
            subject_ref=scope.subject_ref,
            eligible_observation_count=len(ordered_obs),
            dataset_version_id=pinned_dv_id,
            temporality=temporality,
            physical_location_status=phys_status,  # type: ignore[arg-type]
            physical_travel_status=travel_status,  # type: ignore[arg-type]
            network_endpoints_resolved=tuple(resolved_net_refs),
            network_endpoint_separations=tuple(net_seps),
            physical_travel_assessments=tuple(assessments),
            contextual_road_route=contextual_route,
            missing_location_event_ids=missing_ids,
            missing_location_source_event_refs=missing_source_refs,
            attributions=manifest.required_attributions() if manifest is not None else (),
        )
