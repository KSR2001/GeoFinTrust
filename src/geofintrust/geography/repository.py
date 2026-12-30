"""PostgreSQL/PostGIS storage repositories for shared public geographical reference data.

BOUNDARY & PRIVILEGE DISCIPLINE:
- Operates exclusively on the ``geography`` schema (shared public reference datasets).
- Contains zero tenant-specific columns, customer records, or financial events.
- ``GeographyAdminRepository`` requires the migration/reference-data administrator role
  and enforces idempotent imports, version-conflict protection, transactional rollback,
  advisory-locked activation transitions, and append-only activation history.
- ``GeographyReadRepository`` operates strictly read-only (compatible with ``gft_reader_role``).
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Literal

from sqlalchemy import text
from sqlalchemy.engine import Engine

from geofintrust.geography.coordinates import Utm32nCoordinate, Wgs84Coordinate
from geofintrust.geography.importers import LoadedGeographyBundle
from geofintrust.geography.models import (
    AdminBoundaryRecord,
    NearestPublicPlace,
    NetworkEndpointReference,
    PublicPlaceRecord,
    RoadEdgeRecord,
    RoadNodeRecord,
)
from geofintrust.geography.provenance import (
    DatasetProvenanceManifest,
    require_utc_instant,
)
from geofintrust.geography.routing import RoadGraph

# Transaction-scoped PostgreSQL advisory lock key for atomic activation transitions
_GEO_ACTIVATION_LOCK_KEY = 72500501

ClockFn = Callable[[], datetime]


def _utc_now() -> datetime:
    return datetime.now(UTC)


class DatasetVersionConflictError(ValueError):
    """Raised when attempting to overwrite a registered dataset version with altered content."""


class DatasetVersionNotFoundError(LookupError):
    """Raised when a requested geographical dataset version does not exist."""


class NoActiveDatasetError(LookupError):
    """Raised when an operation requires an active geographical dataset and none is active."""


@dataclass(frozen=True)
class DatasetImportOutcome:
    dataset_version_id: str
    status: Literal["imported", "already_imported"]
    is_active: bool
    manifest_sha256: str
    boundaries_count: int
    public_places_count: int
    network_endpoints_count: int
    road_nodes_count: int
    road_edges_count: int


@dataclass(frozen=True)
class DatasetVersionSummary:
    dataset_version_id: str
    dataset_id: str
    dataset_version: str
    status: str
    is_active: bool
    manifest_sha256: str
    derived_bundle_sha256: str
    source_published_at: datetime
    acquired_at: datetime
    available_at: datetime
    effective_from: datetime
    effective_until: datetime | None
    imported_at: datetime
    activated_at: datetime | None


@dataclass(frozen=True)
class DatasetActivationRecord:
    history_id: int
    dataset_version_id: str
    action: Literal["activated", "rolled_back", "deactivated"]
    activated_at: datetime
    recorded_at: datetime
    previous_dataset_version_id: str | None
    reason: str


@dataclass(frozen=True)
class HistoricalGeographyReplayContext:
    """Explicitly authorized context for recording historical activation effective times.

    Platform ``recorded_at`` is ALWAYS stamped unconditionally from the repository's
    trusted platform clock (never backdated to ``activated_at``), ensuring historical
    replay never falsely claims earlier platform knowledge or rewrites prior cutoffs.
    """

    authorized_by: str
    reason: str
    replayed_at: datetime | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.authorized_by, str) or not self.authorized_by.strip():
            raise ValueError("HistoricalGeographyReplayContext.authorized_by cannot be empty")
        if not isinstance(self.reason, str) or not self.reason.strip():
            raise ValueError("HistoricalGeographyReplayContext.reason cannot be empty")
        if self.replayed_at is not None:
            require_utc_instant(self.replayed_at, "replayed_at")


class GeographyAdminRepository:
    """Privileged transactional importer and version lifecycle manager for ``geography.*``.

    Platform knowledge timestamps (``dataset_versions.imported_at`` and
    ``dataset_activation_history.recorded_at``) are stamped unconditionally from the
    repository's trusted UTC platform clock inside the serialized advisory-locked
    transaction, never from untrusted caller arguments or source dataset metadata.
    """

    def __init__(self, admin_engine: Engine, *, clock: ClockFn | None = None) -> None:
        if clock is not None and not callable(clock):
            raise TypeError("clock must be a callable returning a UTC datetime")
        self._engine = admin_engine
        self._clock: ClockFn = clock if clock is not None else _utc_now

    def current_time(self) -> datetime:
        """Return the trusted current UTC platform clock instant."""
        return require_utc_instant(self._clock(), "platform clock")

    @staticmethod
    def _resolve_effective_transition_time(
        *,
        requested_at: datetime | None,
        platform_now: datetime,
        label: str,
        replay_context: HistoricalGeographyReplayContext | None,
    ) -> datetime:
        """Validate effective activation/deactivation time against trusted ``platform_now``."""
        if requested_at is None:
            return platform_now
        req_utc = require_utc_instant(requested_at, label)
        if req_utc > platform_now:
            raise ValueError(
                f"Future-effective {label} ({req_utc.isoformat()}) exceeds trusted platform "
                f"clock ({platform_now.isoformat()}); a dataset cannot become operationally "
                "active or deactivated before its effective time."
            )
        if req_utc < platform_now and replay_context is None:
            raise ValueError(
                f"Backdated {label} ({req_utc.isoformat()}) before trusted platform clock "
                f"({platform_now.isoformat()}) is prohibited for ordinary operations; provide "
                "an explicit HistoricalGeographyReplayContext for authorized replay."
            )
        if (
            replay_context is not None
            and replay_context.replayed_at is not None
            and req_utc > replay_context.replayed_at
        ):
            raise ValueError(
                f"{label} ({req_utc.isoformat()}) cannot exceed HistoricalGeographyReplayContext.replayed_at"
            )
        return req_utc

    @staticmethod
    def _has_activation_history_table(conn: Any) -> bool:
        return bool(
            conn.execute(
                text(
                    "SELECT EXISTS ("
                    "SELECT 1 FROM information_schema.tables "
                    "WHERE table_schema = 'geography' "
                    "AND table_name = 'dataset_activation_history'"
                    ")"
                )
            ).scalar_one()
        )

    @classmethod
    def _record_activation_event(
        cls,
        conn: Any,
        *,
        dataset_version_id: str,
        action: Literal["activated", "rolled_back", "deactivated"],
        activated_at: datetime,
        recorded_at: datetime,
        previous_dataset_version_id: str | None,
        reason: str,
    ) -> None:
        if not cls._has_activation_history_table(conn):
            return
        if activated_at > recorded_at:
            raise ValueError("activated_at cannot be later than trusted recorded_at")
        conn.execute(
            text(
                "INSERT INTO geography.dataset_activation_history ("
                "dataset_version_id, action, activated_at, recorded_at, "
                "previous_dataset_version_id, reason"
                ") VALUES ("
                ":dv_id, :action, :activated_at, :recorded_at, :prev_dv_id, :reason"
                ")"
            ),
            {
                "dv_id": dataset_version_id,
                "action": action,
                "activated_at": activated_at,
                "recorded_at": recorded_at,
                "prev_dv_id": previous_dataset_version_id,
                "reason": reason[:128],
            },
        )

    def import_bundle(
        self,
        bundle: LoadedGeographyBundle,
        *,
        activate: bool = True,
        imported_at: datetime | None = None,
        activated_at: datetime | None = None,
        replay_context: HistoricalGeographyReplayContext | None = None,
        reason: str = "dataset_import_activated",
        before_commit_hook: Callable[[], None] | None = None,
    ) -> DatasetImportOutcome:
        """Idempotently import a verified bundle in one atomic serialized transaction.

        - ``imported_at`` and activation ``recorded_at`` are stamped unconditionally from the
          repository's trusted platform clock inside the advisory lock; passing caller-supplied
          ``imported_at`` raises ``ValueError``.
        - Future-effective ``activated_at`` (> platform clock) is rejected; backdated
          ``activated_at`` (< platform clock) requires an explicit
          ``HistoricalGeographyReplayContext`` while still recording ``recorded_at = platform_now``.
        - Repeated import of the exact same ``(dataset_version_id, manifest_sha256,
          derived_bundle_sha256)`` is a safe no-op returning ``already_imported``.
        - Attempting to reuse an existing ``dataset_version_id`` with a different checksum
          raises ``DatasetVersionConflictError`` without mutating existing rows.
        - Any error or interrupted import rolls back cleanly with zero partial writes.
        """
        if imported_at is not None:
            raise ValueError(
                "Caller-supplied imported_at is prohibited; dataset imported_at and "
                "activation recorded_at are stamped unconditionally from the trusted platform clock."
            )
        if not activate and activated_at is not None:
            raise ValueError("activated_at cannot be supplied when activate=False")

        manifest = bundle.manifest
        dv_id = manifest.dataset_version_id
        manifest_sha = manifest.canonical_manifest_sha256()

        with self._engine.begin() as conn:
            conn.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": _GEO_ACTIVATION_LOCK_KEY})
            platform_now = self.current_time()
            act_time = (
                self._resolve_effective_transition_time(
                    requested_at=activated_at,
                    platform_now=platform_now,
                    label="activated_at",
                    replay_context=replay_context,
                )
                if activate
                else None
            )

            existing = conn.execute(
                text(
                    "SELECT manifest_sha256, derived_bundle_sha256, is_active, status "
                    "FROM geography.dataset_versions "
                    "WHERE dataset_version_id = :dv_id FOR UPDATE"
                ),
                {"dv_id": dv_id},
            ).mappings().first()

            if existing is not None:
                if (
                    existing["manifest_sha256"] != manifest_sha
                    or existing["derived_bundle_sha256"] != manifest.derived_bundle_sha256
                ):
                    raise DatasetVersionConflictError(
                        f"Dataset version '{dv_id}' already exists with a different checksum; "
                        "refusing to overwrite a previously registered geographical version."
                    )
                is_active = bool(existing["is_active"])
                if activate and not is_active:
                    assert act_time is not None
                    prev_active = conn.execute(
                        text(
                            "SELECT dataset_version_id FROM geography.dataset_versions "
                            "WHERE is_active = true LIMIT 1"
                        )
                    ).scalar_one_or_none()
                    conn.execute(
                        text(
                            "UPDATE geography.dataset_versions "
                            "SET is_active = false, status = 'superseded' "
                            "WHERE is_active = true AND dataset_version_id <> :dv_id"
                        ),
                        {"dv_id": dv_id},
                    )
                    conn.execute(
                        text(
                            "UPDATE geography.dataset_versions "
                            "SET is_active = true, status = 'active', activated_at = :act "
                            "WHERE dataset_version_id = :dv_id"
                        ),
                        {"dv_id": dv_id, "act": act_time},
                    )
                    self._record_activation_event(
                        conn,
                        dataset_version_id=dv_id,
                        action="activated",
                        activated_at=act_time,
                        recorded_at=platform_now,
                        previous_dataset_version_id=prev_active,
                        reason=reason,
                    )
                    is_active = True
                counts = self._counts_for_version(conn, dv_id)
                return DatasetImportOutcome(
                    dataset_version_id=dv_id,
                    status="already_imported",
                    is_active=is_active,
                    manifest_sha256=manifest_sha,
                    **counts,
                )

            conn.execute(
                text(
                    "INSERT INTO geography.dataset_versions ("
                    "dataset_version_id, dataset_id, dataset_version, schema_version, "
                    "data_classification, manifest_sha256, derived_bundle_sha256, "
                    "original_crs_summary, destination_crs, axis_order_convention, "
                    "source_published_at, acquired_at, available_at, effective_from, effective_until, "
                    "status, is_active, manifest_json, imported_at, activated_at"
                    ") VALUES ("
                    ":dv_id, :dataset_id, :dataset_version, :schema_version, "
                    ":data_classification, :manifest_sha256, :derived_bundle_sha256, "
                    ":original_crs_summary, :destination_crs, :axis_order_convention, "
                    ":source_published_at, :acquired_at, :available_at, :effective_from, :effective_until, "
                    "'staging', false, CAST(:manifest_json AS jsonb), :imported_at, NULL"
                    ")"
                ),
                {
                    "dv_id": dv_id,
                    "dataset_id": manifest.dataset_id,
                    "dataset_version": manifest.dataset_version,
                    "schema_version": manifest.schema_version,
                    "data_classification": manifest.data_classification,
                    "manifest_sha256": manifest_sha,
                    "derived_bundle_sha256": manifest.derived_bundle_sha256,
                    "original_crs_summary": manifest.original_crs_summary,
                    "destination_crs": manifest.destination_crs,
                    "axis_order_convention": manifest.axis_order_convention,
                    "source_published_at": manifest.source_published_at,
                    "acquired_at": manifest.acquired_at,
                    "available_at": manifest.available_at,
                    "effective_from": manifest.effective_from,
                    "effective_until": manifest.effective_until,
                    "manifest_json": manifest.model_dump_json(),
                    "imported_at": platform_now,
                },
            )

            # 1. Administrative boundaries
            if bundle.boundaries:
                conn.execute(
                    text(
                        "INSERT INTO geography.administrative_boundaries ("
                        "dataset_version_id, boundary_code, name, admin_level, region_role, "
                        "country_code, source_dataset, source_feature_id, licence_id, attribution, "
                        "centroid_longitude, centroid_latitude, centroid_geog, area_sq_km, geom"
                        ") VALUES ("
                        ":dv_id, :boundary_code, :name, :admin_level, :region_role, "
                        ":country_code, :source_dataset, :source_feature_id, :licence_id, :attribution, "
                        ":clon, :clat, ST_SetSRID(ST_MakePoint(:clon, :clat), 4326)::geography, "
                        ":area_sq_km, ST_SetSRID(ST_GeomFromGeoJSON(:geojson), 4326)"
                        ")"
                    ),
                    [
                        {
                            "dv_id": dv_id,
                            "boundary_code": b.boundary_code,
                            "name": b.name,
                            "admin_level": b.admin_level,
                            "region_role": b.region_role,
                            "country_code": b.country_code,
                            "source_dataset": b.source_dataset,
                            "source_feature_id": b.source_feature_id,
                            "licence_id": b.licence_id,
                            "attribution": b.attribution,
                            "clon": b.centroid.longitude,
                            "clat": b.centroid.latitude,
                            "area_sq_km": b.area_sq_km,
                            "geojson": json.dumps(
                                {
                                    "type": "MultiPolygon",
                                    "coordinates": b.multipolygon_coordinates,
                                }
                            ),
                        }
                        for b in bundle.boundaries
                    ],
                )

            # 2. Public places
            if bundle.public_places:
                conn.execute(
                    text(
                        "INSERT INTO geography.public_places ("
                        "dataset_version_id, place_id, name, category, municipality, country_code, "
                        "source_dataset, source_feature_id, licence_id, attribution, "
                        "longitude, latitude, location_geog, iata_code"
                        ") VALUES ("
                        ":dv_id, :place_id, :name, :category, :municipality, :country_code, "
                        ":source_dataset, :source_feature_id, :licence_id, :attribution, "
                        ":lon, :lat, ST_SetSRID(ST_MakePoint(:lon, :lat), 4326)::geography, :iata"
                        ")"
                    ),
                    [
                        {
                            "dv_id": dv_id,
                            "place_id": p.place_id,
                            "name": p.name,
                            "category": p.category,
                            "municipality": p.municipality,
                            "country_code": p.country_code,
                            "source_dataset": p.source_dataset,
                            "source_feature_id": p.source_feature_id,
                            "licence_id": p.licence_id,
                            "attribution": p.attribution,
                            "lon": p.coordinate.longitude,
                            "lat": p.coordinate.latitude,
                            "iata": p.iata_code,
                        }
                        for p in bundle.public_places
                    ],
                )

            # 3. Separate international network endpoint references
            if bundle.network_endpoints:
                conn.execute(
                    text(
                        "INSERT INTO geography.network_endpoint_references ("
                        "dataset_version_id, endpoint_ref_id, label, country_code, region_type, "
                        "timezone_name, source_dataset, source_feature_id, licence_id, attribution, "
                        "longitude, latitude, location_geog, representative_uncertainty_meters"
                        ") VALUES ("
                        ":dv_id, :endpoint_ref_id, :label, :country_code, :region_type, "
                        ":timezone_name, :source_dataset, :source_feature_id, :licence_id, :attribution, "
                        ":lon, :lat, ST_SetSRID(ST_MakePoint(:lon, :lat), 4326)::geography, :unc"
                        ")"
                    ),
                    [
                        {
                            "dv_id": dv_id,
                            "endpoint_ref_id": e.endpoint_ref_id,
                            "label": e.label,
                            "country_code": e.country_code,
                            "region_type": e.region_type,
                            "timezone_name": e.timezone_name,
                            "source_dataset": e.source_dataset,
                            "source_feature_id": e.source_feature_id,
                            "licence_id": e.licence_id,
                            "attribution": e.attribution,
                            "lon": e.coordinate.longitude,
                            "lat": e.coordinate.latitude,
                            "unc": e.representative_uncertainty_meters,
                        }
                        for e in bundle.network_endpoints
                    ],
                )

            # 4. Road nodes (batched for bounded memory)
            nodes = bundle.road_graph.nodes()
            node_stmt = text(
                "INSERT INTO geography.road_nodes ("
                "dataset_version_id, node_id, source_node_id, longitude, latitude, location_geog"
                ") VALUES ("
                ":dv_id, :node_id, :source_node_id, :lon, :lat, "
                "ST_SetSRID(ST_MakePoint(:lon, :lat), 4326)::geography"
                ")"
            )
            for start in range(0, len(nodes), 1000):
                chunk = nodes[start : start + 1000]
                conn.execute(
                    node_stmt,
                    [
                        {
                            "dv_id": dv_id,
                            "node_id": n.node_id,
                            "source_node_id": n.source_node_id,
                            "lon": n.coordinate.longitude,
                            "lat": n.coordinate.latitude,
                        }
                        for n in chunk
                    ],
                )

            # 5. Road edges (batched for bounded memory)
            edges = bundle.road_graph.edges()
            edge_stmt = text(
                "INSERT INTO geography.road_edges ("
                "dataset_version_id, edge_id, source_way_ids, from_node_id, to_node_id, "
                "road_class, is_oneway, access_restriction, transport_mode, maxspeed_kph, "
                "length_meters, estimated_duration_seconds, road_ref, road_name, geom"
                ") VALUES ("
                ":dv_id, :edge_id, CAST(:source_way_ids AS jsonb), :from_node_id, :to_node_id, "
                ":road_class, :is_oneway, :access_restriction, :transport_mode, :maxspeed_kph, "
                ":length_meters, :estimated_duration_seconds, :road_ref, :road_name, "
                "ST_SetSRID(ST_GeomFromGeoJSON(:geojson), 4326)"
                ")"
            )
            for start in range(0, len(edges), 1000):
                chunk = edges[start : start + 1000]
                conn.execute(
                    edge_stmt,
                    [
                        {
                            "dv_id": dv_id,
                            "edge_id": e.edge_id,
                            "source_way_ids": json.dumps(list(e.source_way_ids)),
                            "from_node_id": e.from_node_id,
                            "to_node_id": e.to_node_id,
                            "road_class": e.road_class,
                            "is_oneway": e.is_oneway,
                            "access_restriction": e.access_restriction,
                            "transport_mode": e.transport_mode,
                            "maxspeed_kph": e.maxspeed_kph,
                            "length_meters": e.length_meters,
                            "estimated_duration_seconds": e.estimated_duration_seconds,
                            "road_ref": e.road_ref,
                            "road_name": e.road_name,
                            "geojson": json.dumps(
                                {
                                    "type": "LineString",
                                    "coordinates": [list(pt) for pt in e.geometry_lon_lat],
                                }
                            ),
                        }
                        for e in chunk
                    ],
                )

            if before_commit_hook is not None:
                before_commit_hook()

            if activate:
                assert act_time is not None
                prev_active = conn.execute(
                    text(
                        "SELECT dataset_version_id FROM geography.dataset_versions "
                        "WHERE is_active = true LIMIT 1"
                    )
                ).scalar_one_or_none()
                conn.execute(
                    text(
                        "UPDATE geography.dataset_versions "
                        "SET is_active = false, status = 'superseded' "
                        "WHERE is_active = true AND dataset_version_id <> :dv_id"
                    ),
                    {"dv_id": dv_id},
                )
                conn.execute(
                    text(
                        "UPDATE geography.dataset_versions "
                        "SET is_active = true, status = 'active', activated_at = :act "
                        "WHERE dataset_version_id = :dv_id"
                    ),
                    {"dv_id": dv_id, "act": act_time},
                )
                self._record_activation_event(
                    conn,
                    dataset_version_id=dv_id,
                    action="activated",
                    activated_at=act_time,
                    recorded_at=platform_now,
                    previous_dataset_version_id=prev_active,
                    reason=reason,
                )

            counts = self._counts_for_version(conn, dv_id)
            return DatasetImportOutcome(
                dataset_version_id=dv_id,
                status="imported",
                is_active=activate,
                manifest_sha256=manifest_sha,
                **counts,
            )

    def activate_version(
        self,
        dataset_version_id: str,
        *,
        activated_at: datetime | None = None,
        replay_context: HistoricalGeographyReplayContext | None = None,
        reason: str = "explicit_activation",
        is_rollback: bool = False,
    ) -> bool:
        """Atomically activate a registered dataset version while preserving prior versions.

        ``recorded_at`` is always stamped from the trusted platform clock inside the
        serialized advisory-locked transaction. Returns True if the active version changed,
        or False if ``dataset_version_id`` was already active (idempotent no-op).
        """
        with self._engine.begin() as conn:
            conn.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": _GEO_ACTIVATION_LOCK_KEY})
            platform_now = self.current_time()
            act_time = self._resolve_effective_transition_time(
                requested_at=activated_at,
                platform_now=platform_now,
                label="activated_at",
                replay_context=replay_context,
            )
            target = conn.execute(
                text(
                    "SELECT is_active, status FROM geography.dataset_versions "
                    "WHERE dataset_version_id = :dv_id FOR UPDATE"
                ),
                {"dv_id": dataset_version_id},
            ).mappings().first()
            if target is None:
                raise DatasetVersionNotFoundError(
                    f"Unknown geographical dataset version: {dataset_version_id}"
                )
            if bool(target["is_active"]) and target["status"] == "active":
                return False

            prev_active = conn.execute(
                text(
                    "SELECT dataset_version_id FROM geography.dataset_versions "
                    "WHERE is_active = true LIMIT 1"
                )
            ).scalar_one_or_none()
            prev_status = "rolled_back" if is_rollback else "superseded"
            conn.execute(
                text(
                    "UPDATE geography.dataset_versions "
                    "SET is_active = false, status = :prev_status "
                    "WHERE is_active = true AND dataset_version_id <> :dv_id"
                ),
                {"dv_id": dataset_version_id, "prev_status": prev_status},
            )
            conn.execute(
                text(
                    "UPDATE geography.dataset_versions "
                    "SET is_active = true, status = 'active', activated_at = :act "
                    "WHERE dataset_version_id = :dv_id"
                ),
                {"dv_id": dataset_version_id, "act": act_time},
            )
            self._record_activation_event(
                conn,
                dataset_version_id=dataset_version_id,
                action="rolled_back" if is_rollback else "activated",
                activated_at=act_time,
                recorded_at=platform_now,
                previous_dataset_version_id=prev_active,
                reason=reason,
            )
            return True

    def deactivate_active_version(
        self,
        *,
        deactivated_at: datetime | None = None,
        replay_context: HistoricalGeographyReplayContext | None = None,
        reason: str = "explicit_deactivation",
    ) -> str | None:
        """Atomically deactivate the current active version (leaving no active dataset)."""
        with self._engine.begin() as conn:
            conn.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": _GEO_ACTIVATION_LOCK_KEY})
            platform_now = self.current_time()
            deact_time = self._resolve_effective_transition_time(
                requested_at=deactivated_at,
                platform_now=platform_now,
                label="deactivated_at",
                replay_context=replay_context,
            )
            prev_active = conn.execute(
                text(
                    "SELECT dataset_version_id FROM geography.dataset_versions "
                    "WHERE is_active = true LIMIT 1 FOR UPDATE"
                )
            ).scalar_one_or_none()
            if prev_active is None:
                return None
            conn.execute(
                text(
                    "UPDATE geography.dataset_versions "
                    "SET is_active = false, status = 'superseded' "
                    "WHERE dataset_version_id = :dv_id"
                ),
                {"dv_id": prev_active},
            )
            self._record_activation_event(
                conn,
                dataset_version_id=prev_active,
                action="deactivated",
                activated_at=deact_time,
                recorded_at=platform_now,
                previous_dataset_version_id=prev_active,
                reason=reason,
            )
            return str(prev_active)

    @staticmethod
    def _counts_for_version(conn: Any, dv_id: str) -> dict[str, int]:
        return {
            "boundaries_count": int(
                conn.execute(
                    text(
                        "SELECT count(*) FROM geography.administrative_boundaries "
                        "WHERE dataset_version_id = :dv_id"
                    ),
                    {"dv_id": dv_id},
                ).scalar_one()
            ),
            "public_places_count": int(
                conn.execute(
                    text(
                        "SELECT count(*) FROM geography.public_places "
                        "WHERE dataset_version_id = :dv_id"
                    ),
                    {"dv_id": dv_id},
                ).scalar_one()
            ),
            "network_endpoints_count": int(
                conn.execute(
                    text(
                        "SELECT count(*) FROM geography.network_endpoint_references "
                        "WHERE dataset_version_id = :dv_id"
                    ),
                    {"dv_id": dv_id},
                ).scalar_one()
            ),
            "road_nodes_count": int(
                conn.execute(
                    text(
                        "SELECT count(*) FROM geography.road_nodes "
                        "WHERE dataset_version_id = :dv_id"
                    ),
                    {"dv_id": dv_id},
                ).scalar_one()
            ),
            "road_edges_count": int(
                conn.execute(
                    text(
                        "SELECT count(*) FROM geography.road_edges "
                        "WHERE dataset_version_id = :dv_id"
                    ),
                    {"dv_id": dv_id},
                ).scalar_one()
            ),
        }


class GeographyReadRepository:
    """Strictly read-only PostGIS spatial query repository for ``geography.*``."""

    def __init__(self, reader_engine: Engine) -> None:
        self._engine = reader_engine

    def list_dataset_versions(self) -> tuple[DatasetVersionSummary, ...]:
        with self._engine.connect() as conn:
            rows = conn.execute(
                text(
                    "SELECT dataset_version_id, dataset_id, dataset_version, status, is_active, "
                    "manifest_sha256, derived_bundle_sha256, source_published_at, acquired_at, "
                    "available_at, effective_from, effective_until, imported_at, activated_at "
                    "FROM geography.dataset_versions "
                    "ORDER BY available_at ASC, dataset_version_id ASC"
                )
            ).mappings().all()
        return tuple(DatasetVersionSummary(**dict(r)) for r in rows)

    def list_manifests(self) -> tuple[DatasetProvenanceManifest, ...]:
        with self._engine.connect() as conn:
            rows = conn.execute(
                text(
                    "SELECT manifest_json FROM geography.dataset_versions "
                    "ORDER BY available_at ASC, dataset_version_id ASC"
                )
            ).scalars().all()
        return tuple(DatasetProvenanceManifest.model_validate(m) for m in rows)

    def get_active_dataset_record(
        self,
    ) -> tuple[DatasetProvenanceManifest, DatasetVersionSummary] | None:
        """Return the explicitly active dataset version and its manifest, or None."""
        with self._engine.connect() as conn:
            row = conn.execute(
                text(
                    "SELECT dataset_version_id, dataset_id, dataset_version, status, is_active, "
                    "manifest_sha256, derived_bundle_sha256, source_published_at, acquired_at, "
                    "available_at, effective_from, effective_until, imported_at, activated_at, "
                    "manifest_json "
                    "FROM geography.dataset_versions "
                    "WHERE is_active = true AND status = 'active' LIMIT 1"
                )
            ).mappings().first()
        if row is None:
            return None
        row_dict = dict(row)
        manifest = DatasetProvenanceManifest.model_validate(row_dict.pop("manifest_json"))
        return manifest, DatasetVersionSummary(**row_dict)

    def get_active_manifest(self) -> DatasetProvenanceManifest | None:
        rec = self.get_active_dataset_record()
        return rec[0] if rec is not None else None

    def get_dataset_record(
        self,
        dataset_version_id: str,
    ) -> tuple[DatasetProvenanceManifest, DatasetVersionSummary]:
        with self._engine.connect() as conn:
            row = conn.execute(
                text(
                    "SELECT dataset_version_id, dataset_id, dataset_version, status, is_active, "
                    "manifest_sha256, derived_bundle_sha256, source_published_at, acquired_at, "
                    "available_at, effective_from, effective_until, imported_at, activated_at, "
                    "manifest_json "
                    "FROM geography.dataset_versions "
                    "WHERE dataset_version_id = :dv_id"
                ),
                {"dv_id": dataset_version_id},
            ).mappings().first()
        if row is None:
            raise DatasetVersionNotFoundError(
                f"Unknown geographical dataset version: {dataset_version_id}"
            )
        row_dict = dict(row)
        manifest = DatasetProvenanceManifest.model_validate(row_dict.pop("manifest_json"))
        return manifest, DatasetVersionSummary(**row_dict)

    def get_manifest(self, dataset_version_id: str) -> DatasetProvenanceManifest:
        return self.get_dataset_record(dataset_version_id)[0]

    def list_activation_history(self) -> tuple[DatasetActivationRecord, ...]:
        with self._engine.connect() as conn:
            rows = conn.execute(
                text(
                    "SELECT id AS history_id, dataset_version_id, action, activated_at, "
                    "recorded_at, previous_dataset_version_id, reason "
                    "FROM geography.dataset_activation_history "
                    "ORDER BY recorded_at ASC, id ASC"
                )
            ).mappings().all()
        return tuple(DatasetActivationRecord(**dict(r)) for r in rows)

    def get_latest_activation_record(
        self,
        dataset_version_id: str,
    ) -> DatasetActivationRecord | None:
        """Return the latest recorded history transition for ``dataset_version_id``, if any."""
        with self._engine.connect() as conn:
            has_hist = bool(
                conn.execute(
                    text(
                        "SELECT EXISTS ("
                        "SELECT 1 FROM information_schema.tables "
                        "WHERE table_schema = 'geography' "
                        "AND table_name = 'dataset_activation_history'"
                        ")"
                    )
                ).scalar_one()
            )
            if not has_hist:
                return None
            row = conn.execute(
                text(
                    "SELECT id AS history_id, dataset_version_id, action, activated_at, "
                    "recorded_at, previous_dataset_version_id, reason "
                    "FROM geography.dataset_activation_history "
                    "WHERE dataset_version_id = :dv_id "
                    "ORDER BY recorded_at DESC, id DESC "
                    "LIMIT 1"
                ),
                {"dv_id": dataset_version_id},
            ).mappings().first()
        if row is None:
            return None
        return DatasetActivationRecord(**dict(row))

    def resolve_dataset_version_for_cutoff(
        self,
        as_of: datetime,
    ) -> tuple[DatasetProvenanceManifest, DatasetVersionSummary, DatasetActivationRecord | None] | None:
        """Resolve the authoritative operational dataset version active and eligible at ``as_of``.

        Uses ``geography.dataset_activation_history`` (migration 0006) ordered by operational
        platform recording sequence ``(recorded_at DESC, id DESC)`` so:
        - Operational selection and historical reconstruction of the same operational instant
          always agree, including after authorized backdated replays (F-01).
        - Earlier cutoffs before a late replay's ``recorded_at`` remain completely unchanged.
        - Deactivations terminate active selection without resurrecting earlier versions.
        - If the operationally active version at ``as_of`` fails source/import/effective-window
          eligibility (e.g., expired ``effective_until``), returns ``None`` rather than silently
          falling back to an obsolete superseded version.
        - Staged (never-activated) datasets never leak into operational historical queries.
        """
        as_of_utc = require_utc_instant(as_of, "as_of")
        with self._engine.connect() as conn:
            has_hist = bool(
                conn.execute(
                    text(
                        "SELECT EXISTS ("
                        "SELECT 1 FROM information_schema.tables "
                        "WHERE table_schema = 'geography' "
                        "AND table_name = 'dataset_activation_history'"
                        ")"
                    )
                ).scalar_one()
            )
            if not has_hist:
                row = conn.execute(
                    text(
                        "SELECT dataset_version_id, dataset_id, dataset_version, status, is_active, "
                        "manifest_sha256, derived_bundle_sha256, source_published_at, acquired_at, "
                        "available_at, effective_from, effective_until, imported_at, activated_at, "
                        "manifest_json "
                        "FROM geography.dataset_versions "
                        "WHERE activated_at IS NOT NULL "
                        "AND activated_at <= :as_of "
                        "AND imported_at <= :as_of "
                        "AND source_published_at <= :as_of "
                        "AND acquired_at <= :as_of "
                        "AND available_at <= :as_of "
                        "AND effective_from <= :as_of "
                        "AND (effective_until IS NULL OR :as_of < effective_until) "
                        "ORDER BY activated_at DESC, available_at DESC, dataset_version_id DESC "
                        "LIMIT 1"
                    ),
                    {"as_of": as_of_utc},
                ).mappings().first()
                if row is None:
                    return None
                row_dict = dict(row)
                manifest = DatasetProvenanceManifest.model_validate(row_dict.pop("manifest_json"))
                return manifest, DatasetVersionSummary(**row_dict), None

            # Step 1: Identify the single latest operational transition recorded at or before as_of
            # (ordered strictly by platform recording time and monotonic history id).
            latest_event = conn.execute(
                text(
                    "SELECT id AS h_id, dataset_version_id, action AS h_action, "
                    "activated_at AS h_activated_at, recorded_at AS h_recorded_at, "
                    "previous_dataset_version_id AS h_prev_dv_id, reason AS h_reason "
                    "FROM geography.dataset_activation_history "
                    "WHERE recorded_at <= :as_of "
                    "  AND activated_at <= :as_of "
                    "ORDER BY recorded_at DESC, id DESC "
                    "LIMIT 1"
                ),
                {"as_of": as_of_utc},
            ).mappings().first()
            if latest_event is None or latest_event["h_action"] == "deactivated":
                return None

            # Step 2: Verify the operationally selected version is temporally eligible at as_of;
            # never fall back automatically to an obsolete superseded version if it is ineligible.
            dv_row = conn.execute(
                text(
                    "SELECT dataset_version_id, dataset_id, dataset_version, status, is_active, "
                    "manifest_sha256, derived_bundle_sha256, source_published_at, acquired_at, "
                    "available_at, effective_from, effective_until, imported_at, activated_at, "
                    "manifest_json "
                    "FROM geography.dataset_versions "
                    "WHERE dataset_version_id = :dv_id "
                    "  AND imported_at <= :as_of "
                    "  AND source_published_at <= :as_of "
                    "  AND acquired_at <= :as_of "
                    "  AND available_at <= :as_of "
                    "  AND effective_from <= :as_of "
                    "  AND (effective_until IS NULL OR :as_of < effective_until)"
                ),
                {"dv_id": latest_event["dataset_version_id"], "as_of": as_of_utc},
            ).mappings().first()
            if dv_row is None:
                return None

        manifest = DatasetProvenanceManifest.model_validate(dv_row["manifest_json"])
        summary = DatasetVersionSummary(
            dataset_version_id=dv_row["dataset_version_id"],
            dataset_id=dv_row["dataset_id"],
            dataset_version=dv_row["dataset_version"],
            status=dv_row["status"],
            is_active=bool(dv_row["is_active"]),
            manifest_sha256=dv_row["manifest_sha256"],
            derived_bundle_sha256=dv_row["derived_bundle_sha256"],
            source_published_at=dv_row["source_published_at"],
            acquired_at=dv_row["acquired_at"],
            available_at=dv_row["available_at"],
            effective_from=dv_row["effective_from"],
            effective_until=dv_row["effective_until"],
            imported_at=dv_row["imported_at"],
            activated_at=dv_row["activated_at"],
        )
        act_rec = DatasetActivationRecord(
            history_id=int(latest_event["h_id"]),
            dataset_version_id=latest_event["dataset_version_id"],
            action=latest_event["h_action"],
            activated_at=latest_event["h_activated_at"],
            recorded_at=latest_event["h_recorded_at"],
            previous_dataset_version_id=latest_event["h_prev_dv_id"],
            reason=latest_event["h_reason"],
        )
        return manifest, summary, act_rec

    def get_version_activation_at_cutoff(
        self,
        dataset_version_id: str,
        as_of: datetime,
    ) -> DatasetActivationRecord | None:
        """Return the latest operational activation for ``dataset_version_id`` at ``as_of``, or None.

        Orders transitions for ``dataset_version_id`` by ``(recorded_at DESC, id DESC)`` so
        staged versions, post-cutoff activations, and active deactivations return ``None``,
        while reactivations (including authorized replays) take effect cleanly at ``recorded_at``.
        """
        as_of_utc = require_utc_instant(as_of, "as_of")
        with self._engine.connect() as conn:
            has_hist = bool(
                conn.execute(
                    text(
                        "SELECT EXISTS ("
                        "SELECT 1 FROM information_schema.tables "
                        "WHERE table_schema = 'geography' "
                        "AND table_name = 'dataset_activation_history'"
                        ")"
                    )
                ).scalar_one()
            )
            if not has_hist:
                row_dv = conn.execute(
                    text(
                        "SELECT dataset_version_id, activated_at, imported_at "
                        "FROM geography.dataset_versions "
                        "WHERE dataset_version_id = :dv_id "
                        "  AND activated_at IS NOT NULL "
                        "  AND activated_at <= :as_of "
                        "  AND imported_at <= :as_of"
                    ),
                    {"dv_id": dataset_version_id, "as_of": as_of_utc},
                ).mappings().first()
                if row_dv is None:
                    return None
                return DatasetActivationRecord(
                    history_id=0,
                    dataset_version_id=row_dv["dataset_version_id"],
                    action="activated",
                    activated_at=row_dv["activated_at"],
                    recorded_at=max(row_dv["activated_at"], row_dv["imported_at"]),
                    previous_dataset_version_id=None,
                    reason="pre_0006_version_row",
                )

            latest = conn.execute(
                text(
                    "SELECT id AS history_id, dataset_version_id, action, activated_at, "
                    "recorded_at, previous_dataset_version_id, reason "
                    "FROM geography.dataset_activation_history "
                    "WHERE dataset_version_id = :dv_id "
                    "  AND recorded_at <= :as_of "
                    "  AND activated_at <= :as_of "
                    "ORDER BY recorded_at DESC, id DESC "
                    "LIMIT 1"
                ),
                {"dv_id": dataset_version_id, "as_of": as_of_utc},
            ).mappings().first()
            if latest is None or latest["action"] == "deactivated":
                return None

        return DatasetActivationRecord(**dict(latest))

    def list_boundaries(self, dataset_version_id: str) -> tuple[AdminBoundaryRecord, ...]:
        with self._engine.connect() as conn:
            rows = conn.execute(
                text(
                    "SELECT boundary_code, name, admin_level, region_role, country_code, "
                    "source_dataset, source_feature_id, licence_id, attribution, "
                    "centroid_longitude, centroid_latitude, area_sq_km, "
                    "ST_AsGeoJSON(geom) AS geom_geojson "
                    "FROM geography.administrative_boundaries "
                    "WHERE dataset_version_id = :dv_id "
                    "ORDER BY boundary_code ASC"
                ),
                {"dv_id": dataset_version_id},
            ).mappings().all()
        result: list[AdminBoundaryRecord] = []
        for r in rows:
            geom_obj = json.loads(r["geom_geojson"])
            result.append(
                AdminBoundaryRecord(
                    boundary_code=r["boundary_code"],
                    name=r["name"],
                    admin_level=r["admin_level"],
                    region_role=r["region_role"],
                    country_code=r["country_code"],
                    source_dataset=r["source_dataset"],
                    source_feature_id=r["source_feature_id"],
                    licence_id=r["licence_id"],
                    attribution=r["attribution"],
                    centroid=Wgs84Coordinate(
                        latitude=r["centroid_latitude"],
                        longitude=r["centroid_longitude"],
                    ),
                    area_sq_km=r["area_sq_km"],
                    multipolygon_coordinates=geom_obj["coordinates"],
                )
            )
        return tuple(result)

    def find_containing_boundary(
        self,
        dataset_version_id: str,
        coord: Wgs84Coordinate,
    ) -> tuple[str, str] | None:
        """Return ``(boundary_code, name)`` containing ``coord`` via PostGIS ``ST_Covers``."""
        with self._engine.connect() as conn:
            row = conn.execute(
                text(
                    "SELECT boundary_code, name "
                    "FROM geography.administrative_boundaries "
                    "WHERE dataset_version_id = :dv_id "
                    "AND ST_Covers(geom, ST_SetSRID(ST_MakePoint(:lon, :lat), 4326)) "
                    "ORDER BY boundary_code ASC LIMIT 1"
                ),
                {"dv_id": dataset_version_id, "lon": coord.longitude, "lat": coord.latitude},
            ).first()
        return (str(row[0]), str(row[1])) if row is not None else None

    def list_public_places(
        self,
        dataset_version_id: str,
        *,
        municipality: str | None = None,
        category: str | None = None,
    ) -> tuple[PublicPlaceRecord, ...]:
        clauses = ["dataset_version_id = :dv_id"]
        params: dict[str, Any] = {"dv_id": dataset_version_id}
        if municipality is not None:
            clauses.append("municipality = :municipality")
            params["municipality"] = municipality
        if category is not None:
            clauses.append("category = :category")
            params["category"] = category
        sql = (
            "SELECT place_id, name, category, municipality, country_code, "
            "source_dataset, source_feature_id, licence_id, attribution, "
            "longitude, latitude, iata_code "
            "FROM geography.public_places "
            f"WHERE {' AND '.join(clauses)} "
            "ORDER BY municipality ASC, category ASC, name ASC, place_id ASC"
        )
        with self._engine.connect() as conn:
            rows = conn.execute(text(sql), params).mappings().all()
        return tuple(
            PublicPlaceRecord(
                place_id=r["place_id"],
                name=r["name"],
                category=r["category"],
                municipality=r["municipality"],
                country_code=r["country_code"],
                source_dataset=r["source_dataset"],
                source_feature_id=r["source_feature_id"],
                licence_id=r["licence_id"],
                attribution=r["attribution"],
                coordinate=Wgs84Coordinate(latitude=r["latitude"], longitude=r["longitude"]),
                iata_code=r["iata_code"],
            )
            for r in rows
        )

    def find_nearest_public_places(
        self,
        dataset_version_id: str,
        coord: Wgs84Coordinate,
        *,
        limit: int = 5,
    ) -> tuple[NearestPublicPlace, ...]:
        """Find nearest public landmarks using PostGIS ``ST_Distance`` over WGS 84 geography."""
        capped_limit = max(1, min(limit, 50))
        with self._engine.connect() as conn:
            rows = conn.execute(
                text(
                    "SELECT place_id, name, category, municipality, country_code, "
                    "source_dataset, source_feature_id, licence_id, attribution, "
                    "longitude, latitude, iata_code, "
                    "ST_Distance(location_geog, ST_SetSRID(ST_MakePoint(:lon, :lat), 4326)::geography) "
                    "AS dist_m "
                    "FROM geography.public_places "
                    "WHERE dataset_version_id = :dv_id "
                    "ORDER BY dist_m ASC, place_id ASC "
                    "LIMIT :lim"
                ),
                {
                    "dv_id": dataset_version_id,
                    "lon": coord.longitude,
                    "lat": coord.latitude,
                    "lim": capped_limit,
                },
            ).mappings().all()
        return tuple(
            NearestPublicPlace(
                place=PublicPlaceRecord(
                    place_id=r["place_id"],
                    name=r["name"],
                    category=r["category"],
                    municipality=r["municipality"],
                    country_code=r["country_code"],
                    source_dataset=r["source_dataset"],
                    source_feature_id=r["source_feature_id"],
                    licence_id=r["licence_id"],
                    attribution=r["attribution"],
                    coordinate=Wgs84Coordinate(latitude=r["latitude"], longitude=r["longitude"]),
                    iata_code=r["iata_code"],
                ),
                geodesic_distance_meters=round(float(r["dist_m"]), 3),
            )
            for r in rows
        )

    def list_network_endpoints(
        self,
        dataset_version_id: str,
    ) -> tuple[NetworkEndpointReference, ...]:
        with self._engine.connect() as conn:
            rows = conn.execute(
                text(
                    "SELECT endpoint_ref_id, label, country_code, region_type, timezone_name, "
                    "source_dataset, source_feature_id, licence_id, attribution, "
                    "longitude, latitude, representative_uncertainty_meters "
                    "FROM geography.network_endpoint_references "
                    "WHERE dataset_version_id = :dv_id "
                    "ORDER BY endpoint_ref_id ASC"
                ),
                {"dv_id": dataset_version_id},
            ).mappings().all()
        return tuple(
            NetworkEndpointReference(
                endpoint_ref_id=r["endpoint_ref_id"],
                label=r["label"],
                country_code=r["country_code"],
                region_type=r["region_type"],
                timezone_name=r["timezone_name"],
                source_dataset=r["source_dataset"],
                source_feature_id=r["source_feature_id"],
                licence_id=r["licence_id"],
                attribution=r["attribution"],
                coordinate=Wgs84Coordinate(latitude=r["latitude"], longitude=r["longitude"]),
                representative_uncertainty_meters=r["representative_uncertainty_meters"],
            )
            for r in rows
        )

    def load_road_graph(self, dataset_version_id: str) -> RoadGraph:
        manifest = self.get_manifest(dataset_version_id)
        with self._engine.connect() as conn:
            node_rows = conn.execute(
                text(
                    "SELECT node_id, source_node_id, longitude, latitude "
                    "FROM geography.road_nodes "
                    "WHERE dataset_version_id = :dv_id "
                    "ORDER BY node_id ASC"
                ),
                {"dv_id": dataset_version_id},
            ).mappings().all()
            edge_rows = conn.execute(
                text(
                    "SELECT edge_id, source_way_ids, from_node_id, to_node_id, road_class, "
                    "is_oneway, access_restriction, transport_mode, maxspeed_kph, "
                    "length_meters, estimated_duration_seconds, road_ref, road_name, "
                    "ST_AsGeoJSON(geom) AS geom_geojson "
                    "FROM geography.road_edges "
                    "WHERE dataset_version_id = :dv_id "
                    "ORDER BY edge_id ASC"
                ),
                {"dv_id": dataset_version_id},
            ).mappings().all()

        nodes = tuple(
            RoadNodeRecord(
                node_id=r["node_id"],
                source_node_id=r["source_node_id"],
                coordinate=Wgs84Coordinate(latitude=r["latitude"], longitude=r["longitude"]),
            )
            for r in node_rows
        )
        edges = tuple(
            RoadEdgeRecord(
                edge_id=r["edge_id"],
                source_way_ids=tuple(r["source_way_ids"]),
                from_node_id=r["from_node_id"],
                to_node_id=r["to_node_id"],
                road_class=r["road_class"],
                is_oneway=bool(r["is_oneway"]),
                access_restriction=r["access_restriction"],
                transport_mode=r["transport_mode"],
                maxspeed_kph=float(r["maxspeed_kph"]),
                length_meters=float(r["length_meters"]),
                estimated_duration_seconds=float(r["estimated_duration_seconds"]),
                road_ref=r["road_ref"],
                road_name=r["road_name"],
                geometry_lon_lat=json.loads(r["geom_geojson"])["coordinates"],
            )
            for r in edge_rows
        )
        return RoadGraph(
            dataset_version_id=dataset_version_id,
            coverage_bbox=manifest.coverage_bbox,
            nodes=nodes,
            edges=edges,
            profile=manifest.routing_profile,
        )

    def postgis_geodesic_distance_meters(
        self,
        origin: Wgs84Coordinate,
        destination: Wgs84Coordinate,
    ) -> float:
        """Compute authoritative WGS 84 geodesic distance directly via PostGIS geography."""
        with self._engine.connect() as conn:
            val = conn.execute(
                text(
                    "SELECT ST_Distance("
                    "ST_SetSRID(ST_MakePoint(:lon1, :lat1), 4326)::geography, "
                    "ST_SetSRID(ST_MakePoint(:lon2, :lat2), 4326)::geography"
                    ")"
                ),
                {
                    "lon1": origin.longitude,
                    "lat1": origin.latitude,
                    "lon2": destination.longitude,
                    "lat2": destination.latitude,
                },
            ).scalar_one()
        return float(val)

    def postgis_transform_utm32n_to_wgs84(self, utm: Utm32nCoordinate) -> Wgs84Coordinate:
        """Cross-check ETRS89/UTM 32N -> WGS 84 conversion via PostGIS ``ST_Transform``."""
        with self._engine.connect() as conn:
            row = conn.execute(
                text(
                    "SELECT ST_X(p) AS lon, ST_Y(p) AS lat "
                    "FROM (SELECT ST_Transform(ST_SetSRID(ST_MakePoint(:e, :n), 25832), 4326) AS p) sub"
                ),
                {"e": utm.easting_meters, "n": utm.northing_meters},
            ).mappings().one()
        return Wgs84Coordinate(latitude=float(row["lat"]), longitude=float(row["lon"]))

    def verify_spatial_metadata(self) -> dict[str, Any]:
        """Inspect PostGIS SRIDs, geometry validity and GIST spatial indexes in ``geography``."""
        with self._engine.connect() as conn:
            indexes = conn.execute(
                text(
                    "SELECT tablename, indexname, indexdef "
                    "FROM pg_indexes "
                    "WHERE schemaname = 'geography' "
                    "ORDER BY tablename, indexname"
                )
            ).mappings().all()
            geom_cols = conn.execute(
                text(
                    "SELECT f_table_name, f_geometry_column, srid, type "
                    "FROM geometry_columns "
                    "WHERE f_table_schema = 'geography' "
                    "ORDER BY f_table_name, f_geometry_column"
                )
            ).mappings().all()
            geog_cols = conn.execute(
                text(
                    "SELECT f_table_name, f_geography_column, srid, type "
                    "FROM geography_columns "
                    "WHERE f_table_schema = 'geography' "
                    "ORDER BY f_table_name, f_geography_column"
                )
            ).mappings().all()
        return {
            "indexes": [dict(r) for r in indexes],
            "geometry_columns": [dict(r) for r in geom_cols],
            "geography_columns": [dict(r) for r in geog_cols],
        }
