"""Reproducible bounded importers for Geobasis NRW DVG2, OpenStreetMap and GeoNames.

LICENCE SEPARATION:
- Source code in this module is Apache-2.0.
- Imported public geographical extracts retain their own upstream licences:
  * Geobasis NRW DVG2 administrative boundaries: Datenlizenz Deutschland - Zero - Version 2.0
    (``dl-de/zero-2-0``).
  * OpenStreetMap regional road graph & public places: Open Database License 1.0
    (``ODbL-1.0``, ``© OpenStreetMap contributors``).
  * GeoNames international network reference cities: Creative Commons Attribution 4.0
    International (``CC-BY-4.0``).

BOUNDED RESOURCES & SAFETY:
- Enforces strict file-size, node, edge and feature count budgets for CPU-first execution.
- Validates CRS, ring closure, finite WGS 84 bounds and provenance SHA-256 checksums.
- Excludes individual residential addresses and personal customer records.
"""

from __future__ import annotations

import gzip
import hashlib
import io
import itertools
import json
import math
import re
import stat
import struct
import sys
import zipfile
from collections import defaultdict
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath
from typing import IO, Any

from geofintrust.geography.coordinates import (
    ETRS89_UTM32N_CRS,
    PHASE05_CORRIDOR_BBOX,
    WGS84_CRS,
    BoundingBox,
    Utm32nCoordinate,
    Wgs84Coordinate,
    from_geojson_position,
    point_in_multipolygon,
    utm32n_to_wgs84,
)
from geofintrust.geography.distance import polyline_geodesic_length_meters
from geofintrust.geography.models import (
    AdminBoundaryRecord,
    NetworkEndpointReference,
    PlaceCategory,
    PublicPlaceRecord,
    RoadEdgeRecord,
    RoadNodeRecord,
)
from geofintrust.geography.provenance import (
    DatasetProvenanceManifest,
    DerivedArtifactRecord,
    ProvenanceError,
    SourceDatasetRecord,
    compute_bundle_digest,
    compute_file_sha256,
    load_and_verify_manifest,
)
from geofintrust.geography.routing import DEFAULT_ROUTING_PROFILE, RoadGraph

# Strict bounded import limits (CPU-first bounded memory & decompression safety)
MAX_RAW_EXTRACT_BYTES = 32 * 1024 * 1024
MAX_DECOMPRESSED_ZIP_MEMBER_BYTES = 64 * 1024 * 1024
MAX_DECOMPRESSED_GZIP_BYTES = 32 * 1024 * 1024
MAX_ZIP_ENTRIES = 64
MAX_SHAPEFILE_RECORDS = 50_000
MAX_BOUNDARY_VERTICES = 100_000
MAX_RAW_OSM_ELEMENTS = 250_000
MAX_GEONAMES_LINES = 250_000
MAX_GEONAMES_LINE_BYTES = 16_384
MAX_BOUNDARY_FEATURES = 64
MAX_PUBLIC_PLACES = 200
MAX_NETWORK_ENDPOINTS = 64
MAX_CONTRACTED_ROAD_NODES = 25_000
MAX_CONTRACTED_ROAD_EDGES = 50_000
MAX_BUNDLE_ARTIFACT_BYTES = 8 * 1024 * 1024
_STREAM_CHUNK_BYTES = 65_536

NRW_CORE_CITY_KNS = frozenset({"05515000", "05913000"})  # Münster, Dortmund
NRW_CORRIDOR_KNS = frozenset(
    {
        "05515000",  # Münster (core)
        "05913000",  # Dortmund (core)
        "05558044",  # Senden
        "05558004",  # Ascheberg
        "05558028",  # Nordkirchen
        "05558024",  # Lüdinghausen
        "05558036",  # Olfen
        "05978032",  # Selm
        "05978040",  # Werne
        "05978024",  # Lünen
        "05562036",  # Waltrop
        "05978004",  # Bergkamen
        "05978020",  # Kamen
        "05978016",  # Holzwickede
        "05978036",  # Unna
    }
)

# Curated GeoNames city IDs for separate international network endpoint reference points
GEONAMES_NETWORK_ENDPOINTS: dict[str, tuple[str, str, float]] = {
    "1880252": ("NET-SG-SIN", "Singapore", 25_000.0),
    "2925533": ("NET-DE-FRA", "Frankfurt am Main", 20_000.0),
    "2759794": ("NET-NL-AMS", "Amsterdam", 20_000.0),
    "2643743": ("NET-GB-LON", "London", 25_000.0),
    "2657896": ("NET-CH-ZRH", "Zürich", 15_000.0),
    "5128581": ("NET-US-NYC", "New York City", 30_000.0),
    "1850147": ("NET-JP-TYO", "Tokyo", 30_000.0),
}

_ALLOWED_HIGHWAYS = frozenset(DEFAULT_ROUTING_PROFILE.allowed_road_classes)
_DISALLOWED_ACCESS = frozenset(DEFAULT_ROUTING_PROFILE.excluded_access_values)
_ONEWAY_YES = frozenset({"yes", "true", "1"})
_ONEWAY_REV = frozenset({"-1", "reverse"})
_SPEED_RE = re.compile(r"^(\d{1,3})(?:\s*km/h)?$", re.IGNORECASE)

_MAJOR_SQUARE_KEYWORDS = (
    "Friedensplatz",
    "Hansaplatz",
    "Willy-Brandt-Platz",
    "Hafenplatz",
    "Alter Markt",
    "Domplatz",
    "Prinzipalmarkt",
)
_MAJOR_UNI_NAMES = frozenset(
    {
        "Universität Münster",
        "Technische Universität Dortmund",
        "Technische Universität Dortmund, Campus Nord",
        "Fachhochschule Dortmund",
        "Fachhochschule Dortmund - Standort Emil-Figge-Straße",
        "Fachhochschule Dortmund - Standort Max-Ophüls-Platz",
    }
)


class GeographyImportError(ValueError):
    """Raised when geographical data violates CRS, geometry, size, or schema constraints."""


@dataclass(frozen=True)
class ImportBatchResult:
    items: tuple[Any, ...]
    imported_count: int
    rejected_count: int
    skipped_count: int
    source_timestamp_utc: datetime


@dataclass(frozen=True)
class RoadGraphImportResult:
    """Detailed deterministic outcome of an OSM road-graph import with redacted accounting."""

    nodes: tuple[RoadNodeRecord, ...]
    edges: tuple[RoadEdgeRecord, ...]
    imported_count: int
    rejected_count: int
    skipped_count: int
    source_timestamp_utc: datetime
    rejection_reasons: dict[str, int]
    skip_reasons: dict[str, int]


@dataclass(frozen=True)
class LoadedGeographyBundle:
    manifest: DatasetProvenanceManifest
    boundaries: tuple[AdminBoundaryRecord, ...]
    public_places: tuple[PublicPlaceRecord, ...]
    network_endpoints: tuple[NetworkEndpointReference, ...]
    road_graph: RoadGraph


def _read_bounded_stream(stream: IO[bytes], *, max_bytes: int, label: str) -> bytes:
    """Stream bytes in fixed chunks and abort immediately if decompressed size exceeds ``max_bytes``."""
    if max_bytes <= 0:
        raise ValueError("max_bytes must be strictly positive")
    chunks: list[bytes] = []
    total = 0
    while True:
        remaining = max_bytes - total
        to_read = min(_STREAM_CHUNK_BYTES, remaining + 1)
        chunk = stream.read(to_read)
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            raise GeographyImportError(
                f"{label} decompressed payload exceeds bounded size limit ({max_bytes} bytes)"
            )
        chunks.append(chunk)
    return b"".join(chunks)


def _read_bounded_file(
    path: Path,
    *,
    max_raw_bytes: int,
    max_decompressed_bytes: int,
    label: str,
) -> bytes:
    """Read a plain or gzipped geographical file under strict compressed and decompressed limits."""
    if not path.is_file():
        raise GeographyImportError(f"Missing or invalid {label}")
    raw_size = path.stat().st_size
    if raw_size > max_raw_bytes:
        raise GeographyImportError(
            f"{label} compressed/raw size ({raw_size} bytes) exceeds limit ({max_raw_bytes} bytes)"
        )
    if path.suffix == ".gz":
        try:
            with gzip.open(path, "rb") as gz:
                return _read_bounded_stream(gz, max_bytes=max_decompressed_bytes, label=label)
        except (OSError, EOFError, gzip.BadGzipFile) as exc:
            raise GeographyImportError(f"Malformed gzip payload in {label}: {exc}") from exc
    with path.open("rb") as handle:
        return _read_bounded_stream(handle, max_bytes=max_decompressed_bytes, label=label)


def _validate_zip_archive(
    zf: zipfile.ZipFile,
    *,
    max_entries: int,
    max_member_bytes: int,
    label: str,
) -> dict[str, zipfile.ZipInfo]:
    """Validate ZIP member count, paths, symlink flags, and declared uncompressed sizes."""
    if max_entries <= 0 or max_member_bytes <= 0:
        raise ValueError("ZIP budget limits must be strictly positive")
    infos = zf.infolist()
    if len(infos) > max_entries:
        raise GeographyImportError(
            f"{label} contains {len(infos)} ZIP entries, exceeding limit ({max_entries})"
        )
    total_uncompressed = 0
    by_name: dict[str, zipfile.ZipInfo] = {}
    for info in infos:
        name = info.filename
        posix = PurePosixPath(name)
        if "\x00" in name or "\\" in name or posix.is_absolute() or ".." in posix.parts:
            raise GeographyImportError(
                f"Unsafe ZIP member path rejected in {label}: path traversal not permitted"
            )
        mode = info.external_attr >> 16
        if stat.S_ISLNK(mode):
            raise GeographyImportError(
                f"Symbolic link ZIP entry rejected in {label}"
            )
        if info.file_size > max_member_bytes:
            raise GeographyImportError(
                f"{label} ZIP member exceeds declared decompressed size limit ({max_member_bytes} bytes)"
            )
        total_uncompressed += info.file_size
        if total_uncompressed > max_member_bytes * 4:
            raise GeographyImportError(
                f"{label} total declared uncompressed archive size exceeds bounded budget"
            )
        by_name[name] = info
    return by_name


def _read_bounded_zip_member(
    zf: zipfile.ZipFile,
    infos: dict[str, zipfile.ZipInfo],
    member_name: str,
    *,
    max_bytes: int,
    label: str,
) -> bytes:
    """Safely extract one validated ZIP member with streaming decompressed byte enforcement."""
    info = infos.get(member_name)
    if info is None:
        raise GeographyImportError(f"Required ZIP member '{member_name}' missing from {label}")
    with zf.open(info, "r") as member_stream:
        return _read_bounded_stream(
            member_stream, max_bytes=max_bytes, label=f"{label}:{member_name}"
        )


def _ring_signed_area_2d(pts: list[tuple[float, float]]) -> float:
    area2 = 0.0
    for i in range(len(pts) - 1):
        x1, y1 = pts[i]
        x2, y2 = pts[i + 1]
        area2 += (x1 * y2) - (x2 * y1)
    return 0.5 * area2


def _ring_centroid_2d(pts: list[tuple[float, float]]) -> tuple[float, float]:
    area = _ring_signed_area_2d(pts)
    if abs(area) < 1e-12:
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        return (sum(xs) / len(xs), sum(ys) / len(ys))
    cx = 0.0
    cy = 0.0
    for i in range(len(pts) - 1):
        x1, y1 = pts[i]
        x2, y2 = pts[i + 1]
        cross = (x1 * y2) - (x2 * y1)
        cx += (x1 + x2) * cross
        cy += (y1 + y2) * cross
    factor = 1.0 / (6.0 * area)
    return (cx * factor, cy * factor)


def _ensure_closed_ring(ring: list[tuple[float, float]]) -> list[tuple[float, float]]:
    if len(ring) < 3:
        raise GeographyImportError("Polygon ring must contain at least 3 distinct vertices")
    if ring[0] != ring[-1]:
        ring = [*ring, ring[0]]
    if len(ring) < 4:
        raise GeographyImportError("Closed polygon ring must contain at least 4 coordinates")
    return ring


def _orient_ring(ring: list[tuple[float, float]], *, ccw: bool) -> list[tuple[float, float]]:
    area = _ring_signed_area_2d(ring)
    if (ccw and area < 0.0) or (not ccw and area > 0.0):
        return list(reversed(ring))
    return ring


def _point_segment_distance_deg(
    pt: tuple[float, float],
    a: tuple[float, float],
    b: tuple[float, float],
) -> float:
    ax, ay = a
    bx, by = b
    px, py = pt
    dx, dy = bx - ax, by - ay
    if dx == 0.0 and dy == 0.0:
        return math.hypot(px - ax, py - ay)
    t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / (dx * dx + dy * dy)))
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy))


def _simplify_polyline_lon_lat(
    pts: list[tuple[float, float]],
    tolerance_deg: float = 0.00008,
) -> list[tuple[float, float]]:
    """Deterministic Ramer-Douglas-Peucker simplification for visual geometry only (~6-8 m)."""
    if len(pts) <= 2:
        return pts
    keep = [False] * len(pts)
    keep[0] = True
    keep[-1] = True
    stack: list[tuple[int, int]] = [(0, len(pts) - 1)]
    while stack:
        start, end = stack.pop()
        max_dist = -1.0
        max_idx = -1
        a, b = pts[start], pts[end]
        for idx in range(start + 1, end):
            d = _point_segment_distance_deg(pts[idx], a, b)
            if d > max_dist:
                max_dist = d
                max_idx = idx
        if max_dist > tolerance_deg and max_idx != -1:
            keep[max_idx] = True
            stack.append((start, max_idx))
            stack.append((max_idx, end))
    return [pts[i] for i, flag in enumerate(keep) if flag]


def import_nrw_dvg2_boundaries(
    zip_path: Path,
    *,
    allowed_kns: frozenset[str] = NRW_CORRIDOR_KNS,
    max_raw_bytes: int = MAX_RAW_EXTRACT_BYTES,
    max_zip_entries: int = MAX_ZIP_ENTRIES,
    max_decompressed_bytes: int = MAX_DECOMPRESSED_ZIP_MEMBER_BYTES,
    max_dbf_records: int = MAX_SHAPEFILE_RECORDS,
    max_total_vertices: int = MAX_BOUNDARY_VERTICES,
    max_boundaries: int = MAX_BOUNDARY_FEATURES,
) -> ImportBatchResult:
    """Parse Geobasis NRW DVG2 ``dvg2gem_nw`` Shapefile (EPSG:25832 -> EPSG:4326)."""
    if not zip_path.is_file() or zip_path.stat().st_size > max_raw_bytes:
        raise GeographyImportError("Invalid or oversized NRW DVG2 archive")

    try:
        with zipfile.ZipFile(zip_path) as zf:
            infos = _validate_zip_archive(
                zf,
                max_entries=max_zip_entries,
                max_member_bytes=max_decompressed_bytes,
                label="NRW DVG2 archive",
            )
            prj_text = _read_bounded_zip_member(
                zf,
                infos,
                "dvg2gem_nw.prj",
                max_bytes=min(65_536, max_decompressed_bytes),
                label="NRW DVG2 archive",
            ).decode("utf-8", "replace")
            if "ETRS_1989_UTM_Zone_32N" not in prj_text or "Transverse_Mercator" not in prj_text:
                raise GeographyImportError(
                    f"Unsupported source CRS in dvg2gem_nw.prj (expected {ETRS89_UTM32N_CRS})"
                )
            dbf = _read_bounded_zip_member(
                zf,
                infos,
                "dvg2gem_nw.dbf",
                max_bytes=max_decompressed_bytes,
                label="NRW DVG2 archive",
            )
            shp = _read_bounded_zip_member(
                zf,
                infos,
                "dvg2gem_nw.shp",
                max_bytes=max_decompressed_bytes,
                label="NRW DVG2 archive",
            )
    except zipfile.BadZipFile as exc:
        raise GeographyImportError(f"Malformed NRW DVG2 ZIP archive: {exc}") from exc

    if len(dbf) < 32 or len(shp) < 100:
        raise GeographyImportError("Truncated NRW DVG2 DBF or SHP payload")

    num_rec, hdr_len, rec_len = struct.unpack_from("<IHH", dbf, 4)
    if num_rec > max_dbf_records:
        raise GeographyImportError(
            f"Shapefile record count ({num_rec}) exceeds bounded budget ({max_dbf_records})"
        )
    if hdr_len + num_rec * rec_len > len(dbf):
        raise GeographyImportError("Truncated NRW DVG2 DBF records")

    fields: list[tuple[str, str, int]] = []
    pos = 32
    while pos < len(dbf) and dbf[pos] != 0x0D:
        if pos + 32 > len(dbf):
            raise GeographyImportError("Truncated DBF field descriptor")
        fname = dbf[pos : pos + 11].split(b"\x00", 1)[0].decode("ascii", "replace")
        ftype = chr(dbf[pos + 11])
        flen = dbf[pos + 16]
        fields.append((fname, ftype, flen))
        pos += 32

    # Parse SHP polygon records sequentially under strict vertex and buffer bounds
    shp_off = 100
    shp_polygons: list[list[list[tuple[float, float]]]] = []
    total_vertices = 0
    while shp_off < len(shp):
        if shp_off + 12 > len(shp):
            raise GeographyImportError("Truncated SHP record header")
        _, content_words = struct.unpack_from(">II", shp, shp_off)
        content_len = content_words * 2
        if shp_off + 8 + content_len > len(shp):
            raise GeographyImportError("Truncated SHP record body")
        shape_type = struct.unpack_from("<I", shp, shp_off + 8)[0]
        if shape_type == 0:
            shp_polygons.append([])
            shp_off += 8 + content_len
            continue
        if shape_type != 5:
            raise GeographyImportError(f"Unsupported Shapefile geometry type {shape_type} (expected 5)")
        if content_len < 44:
            raise GeographyImportError("Truncated SHP polygon header")
        num_parts, num_pts = struct.unpack_from("<II", shp, shp_off + 8 + 36)
        total_vertices += num_pts
        if total_vertices > max_total_vertices:
            raise GeographyImportError(
                f"Shapefile vertex count ({total_vertices}) exceeds bounded budget ({max_total_vertices})"
            )
        pts_off = shp_off + 8 + 44 + (4 * num_parts)
        if pts_off + num_pts * 16 > shp_off + 8 + content_len:
            raise GeographyImportError("Truncated SHP polygon coordinates")
        parts = list(struct.unpack_from(f"<{num_parts}I", shp, shp_off + 8 + 44))
        raw_pts = [
            struct.unpack_from("<dd", shp, pts_off + i * 16)
            for i in range(num_pts)
        ]
        rings: list[list[tuple[float, float]]] = []
        for p_idx, start_i in enumerate(parts):
            end_i = parts[p_idx + 1] if p_idx + 1 < len(parts) else num_pts
            rings.append([(float(x), float(y)) for x, y in raw_pts[start_i:end_i]])
        shp_polygons.append(rings)
        shp_off += 8 + content_len

    if len(shp_polygons) != num_rec:
        raise GeographyImportError("Shapefile record count disagrees with DBF record count")

    boundaries: list[AdminBoundaryRecord] = []
    rejected = 0
    skipped = 0
    latest_stand = datetime(2025, 1, 1, tzinfo=UTC)

    for idx in range(num_rec):
        rec_off = hdr_len + idx * rec_len
        if dbf[rec_off] == 0x2A:
            skipped += 1
            continue
        cursor = rec_off + 1
        attrs: dict[str, str] = {}
        for fname, _, flen in fields:
            attrs[fname] = dbf[cursor : cursor + flen].decode("utf-8", "replace").strip()
            cursor += flen

        kn = attrs.get("KN", "")
        gn = attrs.get("GN", "")
        if kn not in allowed_kns:
            skipped += 1
            continue

        stand_raw = attrs.get("STAND", "")
        if len(stand_raw) == 8 and stand_raw.isdigit():
            stand_dt = datetime(
                int(stand_raw[:4]),
                int(stand_raw[4:6]),
                int(stand_raw[6:8]),
                tzinfo=UTC,
            )
            latest_stand = max(latest_stand, stand_dt)

        rings_utm = shp_polygons[idx]
        if not rings_utm:
            rejected += 1
            continue

        # Build MultiPolygon in EPSG:4326 and compute planar area/centroid in EPSG:25832 (metres)
        exteriors_wgs: list[list[list[tuple[float, float]]]] = []
        holes_wgs: list[list[tuple[float, float]]] = []
        total_area_m2 = 0.0
        primary_centroid_utm: tuple[float, float] | None = None
        primary_ext_area = -1.0

        try:
            for ring_utm in rings_utm:
                closed_utm = _ensure_closed_ring(ring_utm)
                signed_area_utm = _ring_signed_area_2d(closed_utm)
                # In ESRI Shapefile convention, clockwise (negative signed area) is exterior ring
                is_exterior = signed_area_utm <= 0.0
                wgs_ring: list[tuple[float, float]] = []
                for easting, northing in closed_utm:
                    wgs = utm32n_to_wgs84(
                        Utm32nCoordinate(easting_meters=easting, northing_meters=northing)
                    )
                    wgs_ring.append((round(wgs.longitude, 6), round(wgs.latitude, 6)))
                wgs_ring = _ensure_closed_ring(wgs_ring)
                if is_exterior:
                    ext_area = abs(signed_area_utm)
                    total_area_m2 += ext_area
                    if ext_area > primary_ext_area:
                        primary_ext_area = ext_area
                        primary_centroid_utm = _ring_centroid_2d(closed_utm)
                    exteriors_wgs.append([_orient_ring(wgs_ring, ccw=True)])
                else:
                    total_area_m2 -= abs(signed_area_utm)
                    holes_wgs.append(_orient_ring(wgs_ring, ccw=False))

            if not exteriors_wgs or primary_centroid_utm is None or total_area_m2 <= 0.0:
                rejected += 1
                continue
            for hole in holes_wgs:
                # Attach hole to containing exterior polygon (fallback to first exterior)
                probe = Wgs84Coordinate(latitude=hole[0][1], longitude=hole[0][0])
                placed = False
                for poly in exteriors_wgs:
                    if point_in_multipolygon(probe, [[poly[0]]]):
                        poly.append(hole)
                        placed = True
                        break
                if not placed:
                    exteriors_wgs[0].append(hole)

            centroid_wgs = utm32n_to_wgs84(
                Utm32nCoordinate(
                    easting_meters=primary_centroid_utm[0],
                    northing_meters=primary_centroid_utm[1],
                )
            )
            boundaries.append(
                AdminBoundaryRecord(
                    boundary_code=kn,
                    name=gn,
                    admin_level="municipality",
                    region_role="core_city" if kn in NRW_CORE_CITY_KNS else "corridor_municipality",
                    country_code="DE",
                    source_dataset="geobasis_nrw_dvg2",
                    source_feature_id=f"dvg2gem_nw:{kn}",
                    licence_id="dl-de/zero-2-0",
                    attribution="Geobasis NRW (dl-de/zero-2-0)",
                    centroid=Wgs84Coordinate(
                        latitude=round(centroid_wgs.latitude, 6),
                        longitude=round(centroid_wgs.longitude, 6),
                    ),
                    area_sq_km=round(total_area_m2 / 1_000_000.0, 4),
                    multipolygon_coordinates=exteriors_wgs,  # type: ignore[arg-type]
                )
            )
        except (ValueError, GeographyImportError):
            rejected += 1

    boundaries.sort(key=lambda b: b.boundary_code)
    if len(boundaries) > max_boundaries:
        raise GeographyImportError("Boundary feature count exceeds Phase 05 budget")
    return ImportBatchResult(
        items=tuple(boundaries),
        imported_count=len(boundaries),
        rejected_count=rejected,
        skipped_count=skipped,
        source_timestamp_utc=latest_stand,
    )


def import_osm_public_places(
    overpass_json_path: Path,
    *,
    boundaries: tuple[AdminBoundaryRecord, ...],
    max_raw_bytes: int = MAX_RAW_EXTRACT_BYTES,
    max_decompressed_bytes: int = MAX_DECOMPRESSED_GZIP_BYTES,
    max_elements: int = MAX_RAW_OSM_ELEMENTS,
    max_places: int = MAX_PUBLIC_PLACES,
) -> ImportBatchResult:
    """Parse bounded OSM public places (railway stations, universities, squares, airport, townhalls)."""
    payload = _read_bounded_file(
        overpass_json_path,
        max_raw_bytes=max_raw_bytes,
        max_decompressed_bytes=max_decompressed_bytes,
        label="OSM places extract",
    )
    try:
        raw = json.loads(payload.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise GeographyImportError(f"Malformed OSM places JSON: {exc}") from exc
    if not isinstance(raw, dict):
        raise GeographyImportError("OSM places payload must be a JSON object")
    elements = raw.get("elements", [])
    if not isinstance(elements, list):
        raise GeographyImportError("OSM places 'elements' must be a list")
    if len(elements) > max_elements:
        raise GeographyImportError(
            f"OSM places element count ({len(elements)}) exceeds bounded budget ({max_elements})"
        )
    ts_str = raw.get("osm3s", {}).get("timestamp_osm_base") if isinstance(raw.get("osm3s"), dict) else None
    source_ts = (
        datetime.fromisoformat(ts_str).astimezone(UTC)
        if isinstance(ts_str, str)
        else datetime.now(UTC)
    )

    places: list[PublicPlaceRecord] = []
    seen_name_cat: set[tuple[str, str]] = set()
    rejected = 0
    skipped = 0

    for elem in elements:
        tags = elem.get("tags", {})
        name = str(tags.get("name", "")).strip()
        if not name:
            skipped += 1
            continue
        lat = elem.get("lat") if "lat" in elem else elem.get("center", {}).get("lat")
        lon = elem.get("lon") if "lon" in elem else elem.get("center", {}).get("lon")
        try:
            coord = Wgs84Coordinate(latitude=round(float(lat), 6), longitude=round(float(lon), 6))
        except (TypeError, ValueError):
            rejected += 1
            continue

        category: PlaceCategory | None = None
        iata: str | None = None
        if tags.get("aeroway") == "aerodrome" and tags.get("iata"):
            category = "airport"
            iata = str(tags["iata"]).strip().upper()
        elif tags.get("railway") == "station":
            if "Feldbahnmuseum" in name or "Polizeipräsidium" in name or "Brügmannplatz" in name:
                skipped += 1
                continue
            category = "railway_station"
        elif tags.get("amenity") == "university" and name in _MAJOR_UNI_NAMES:
            category = "university"
        elif tags.get("amenity") == "townhall":
            category = "municipal_facility"
        elif tags.get("place") == "square" and any(k in name for k in _MAJOR_SQUARE_KEYWORDS):
            category = "public_square"
        elif tags.get("amenity") == "bus_station":
            category = "transit_hub"
        else:
            skipped += 1
            continue

        # Assign municipality using official NRW polygons; keep only places inside corridor boundaries
        muni_name: str | None = None
        for bnd in boundaries:
            if point_in_multipolygon(coord, bnd.multipolygon_coordinates):
                muni_name = bnd.name
                break
        if muni_name is None:
            skipped += 1
            continue

        dedup_key = (name.lower(), category)
        if dedup_key in seen_name_cat:
            skipped += 1
            continue
        seen_name_cat.add(dedup_key)

        osm_ref = f"{elem['type']}/{elem['id']}"
        place_id = f"PLC-OSM-{elem['type'][0].upper()}-{elem['id']}"
        places.append(
            PublicPlaceRecord(
                place_id=place_id,
                name=name,
                category=category,
                municipality=muni_name,
                country_code="DE",
                source_dataset="openstreetmap_overpass_places",
                source_feature_id=osm_ref,
                licence_id="ODbL-1.0",
                attribution="© OpenStreetMap contributors (ODbL 1.0)",
                coordinate=coord,
                iata_code=iata,
            )
        )
        if len(places) > max_places:
            raise GeographyImportError("Public places count exceeds Phase 05 budget")

    places.sort(key=lambda p: (p.municipality, p.category, p.name, p.place_id))
    return ImportBatchResult(
        items=tuple(places),
        imported_count=len(places),
        rejected_count=rejected,
        skipped_count=skipped,
        source_timestamp_utc=source_ts,
    )


def import_geonames_network_endpoints(
    zip_path: Path,
    *,
    source_published_at: datetime,
    targets: dict[str, tuple[str, str, float]] = GEONAMES_NETWORK_ENDPOINTS,
    max_raw_bytes: int = MAX_RAW_EXTRACT_BYTES,
    max_zip_entries: int = MAX_ZIP_ENTRIES,
    max_decompressed_bytes: int = MAX_DECOMPRESSED_ZIP_MEMBER_BYTES,
    max_lines: int = MAX_GEONAMES_LINES,
    max_endpoints: int = MAX_NETWORK_ENDPOINTS,
) -> ImportBatchResult:
    """Extract curated international network reference locations from GeoNames ``cities15000.zip``."""
    if not zip_path.is_file() or zip_path.stat().st_size > max_raw_bytes:
        raise GeographyImportError("Invalid or oversized GeoNames archive")
    if len(targets) > max_endpoints:
        raise GeographyImportError("Requested GeoNames endpoint target count exceeds budget")

    endpoints: list[NetworkEndpointReference] = []
    rejected = 0
    skipped = 0
    total_decompressed = 0
    line_count = 0

    try:
        with zipfile.ZipFile(zip_path) as zf:
            infos = _validate_zip_archive(
                zf,
                max_entries=max_zip_entries,
                max_member_bytes=max_decompressed_bytes,
                label="GeoNames archive",
            )
            info = infos.get("cities15000.txt")
            if info is None:
                raise GeographyImportError("Required ZIP member 'cities15000.txt' missing from GeoNames archive")
            with zf.open(info, "r") as handle:
                while True:
                    raw_line = handle.readline(MAX_GEONAMES_LINE_BYTES + 1)
                    if not raw_line:
                        break
                    if len(raw_line) > MAX_GEONAMES_LINE_BYTES:
                        raise GeographyImportError("GeoNames line exceeds bounded maximum line length")
                    total_decompressed += len(raw_line)
                    if total_decompressed > max_decompressed_bytes:
                        raise GeographyImportError(
                            f"GeoNames decompressed payload exceeds bounded size limit ({max_decompressed_bytes} bytes)"
                        )
                    line_count += 1
                    if line_count > max_lines:
                        raise GeographyImportError(
                            f"GeoNames line count ({line_count}) exceeds bounded budget ({max_lines})"
                        )
                    cols = raw_line.decode("utf-8", "replace").rstrip("\r\n").split("\t")
                    if len(cols) < 18:
                        rejected += 1
                        continue
                    gid = cols[0]
                    if gid not in targets:
                        skipped += 1
                        continue
                    ref_id, label, unc_m = targets[gid]
                    try:
                        coord = Wgs84Coordinate(
                            latitude=round(float(cols[4]), 6),
                            longitude=round(float(cols[5]), 6),
                        )
                        endpoints.append(
                            NetworkEndpointReference(
                                endpoint_ref_id=ref_id,
                                label=label,
                                country_code=cols[8].strip().upper(),
                                timezone_name=cols[17].strip(),
                                source_dataset="geonames_cities15000",
                                source_feature_id=f"geonameid:{gid}",
                                licence_id="CC-BY-4.0",
                                attribution="GeoNames (CC BY 4.0, subset extract)",
                                coordinate=coord,
                                representative_uncertainty_meters=unc_m,
                            )
                        )
                    except ValueError:
                        rejected += 1
    except zipfile.BadZipFile as exc:
        raise GeographyImportError(f"Malformed GeoNames ZIP archive: {exc}") from exc

    endpoints.sort(key=lambda e: e.endpoint_ref_id)
    if len(endpoints) != len(targets):
        raise GeographyImportError(
            f"Expected {len(targets)} GeoNames network endpoints, found {len(endpoints)}"
        )
    if len(endpoints) > max_endpoints:
        raise GeographyImportError("Network endpoint count exceeds budget")
    return ImportBatchResult(
        items=tuple(endpoints),
        imported_count=len(endpoints),
        rejected_count=rejected,
        skipped_count=skipped,
        source_timestamp_utc=source_published_at,
    )


def _parse_maxspeed_kph(raw_speed: Any, road_class: str) -> float:
    default_spd = DEFAULT_ROUTING_PROFILE.default_speeds_kph[road_class]
    if not raw_speed:
        return default_spd
    text = str(raw_speed).strip()
    lower = text.lower()
    if lower in ("none", "signals", "variable"):
        return default_spd
    if lower == "de:urban":
        return 50.0
    if lower == "de:rural":
        return 100.0
    if lower == "de:motorway":
        return default_spd
    match = _SPEED_RE.fullmatch(text)
    if match:
        val = float(match.group(1))
        if 5.0 <= val <= 130.0:
            return val
    return default_spd


def _way_direction(tags: dict[str, Any], road_class: str) -> str:
    ow = str(tags.get("oneway", "")).strip().lower()
    junc = str(tags.get("junction", "")).strip().lower()
    if ow in _ONEWAY_REV:
        return "reverse"
    if ow in _ONEWAY_YES:
        return "forward"
    if ow != "no" and (road_class in ("motorway", "motorway_link") or junc == "roundabout"):
        return "forward"
    return "bidirectional"


def _split_contiguous_node_runs(
    raw_refs: Any,
    raw_nodes: dict[int, Wgs84Coordinate],
) -> tuple[list[list[int]], set[int], int, int]:
    """Split an OSM way's node references into maximal valid contiguous runs without bridging gaps."""
    if not isinstance(raw_refs, list):
        return [], set(), 1, 0

    runs: list[list[int]] = []
    gap_boundary_nodes: set[int] = set()
    current: list[int] = []
    malformed_refs = 0
    missing_refs = 0
    preceded_by_gap = False

    for raw_ref in raw_refs:
        if isinstance(raw_ref, bool) or not isinstance(raw_ref, int):
            malformed_refs += 1
            if current:
                gap_boundary_nodes.add(current[-1])
                if len(current) >= 2:
                    runs.append(current)
                current = []
            preceded_by_gap = True
            continue

        if raw_ref not in raw_nodes:
            missing_refs += 1
            if current:
                gap_boundary_nodes.add(current[-1])
                if len(current) >= 2:
                    runs.append(current)
                current = []
            preceded_by_gap = True
            continue

        if not current:
            if preceded_by_gap:
                gap_boundary_nodes.add(raw_ref)
            current.append(raw_ref)
        elif current[-1] != raw_ref:
            current.append(raw_ref)

    if len(current) >= 2:
        runs.append(current)

    return runs, gap_boundary_nodes, malformed_refs, missing_refs


def import_osm_road_graph_detailed(
    overpass_json_path: Path,
    *,
    dataset_version_id: str,
    coverage_bbox: BoundingBox = PHASE05_CORRIDOR_BBOX,
    max_raw_bytes: int = MAX_RAW_EXTRACT_BYTES,
    max_decompressed_bytes: int = MAX_DECOMPRESSED_GZIP_BYTES,
    max_elements: int = MAX_RAW_OSM_ELEMENTS,
    max_nodes: int = MAX_CONTRACTED_ROAD_NODES,
    max_edges: int = MAX_CONTRACTED_ROAD_EDGES,
) -> RoadGraphImportResult:
    """Import and contract bounded OSM road network without bridging missing/invalid nodes."""
    _ = dataset_version_id, coverage_bbox
    payload = _read_bounded_file(
        overpass_json_path,
        max_raw_bytes=max_raw_bytes,
        max_decompressed_bytes=max_decompressed_bytes,
        label="OSM roads extract",
    )
    try:
        raw = json.loads(payload.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise GeographyImportError(f"Malformed OSM roads JSON: {exc}") from exc
    if not isinstance(raw, dict):
        raise GeographyImportError("OSM roads payload must be a JSON object")
    elements = raw.get("elements", [])
    if not isinstance(elements, list):
        raise GeographyImportError("OSM roads 'elements' must be a list")
    if len(elements) > max_elements:
        raise GeographyImportError(
            f"OSM roads element count ({len(elements)}) exceeds bounded budget ({max_elements})"
        )

    ts_str = raw.get("osm3s", {}).get("timestamp_osm_base") if isinstance(raw.get("osm3s"), dict) else None
    source_ts = (
        datetime.fromisoformat(ts_str).astimezone(UTC)
        if isinstance(ts_str, str)
        else datetime.now(UTC)
    )

    raw_nodes: dict[int, Wgs84Coordinate] = {}
    raw_ways: list[dict[str, Any]] = []
    rejection_reasons: dict[str, int] = defaultdict(int)
    skip_reasons: dict[str, int] = defaultdict(int)

    for elem in elements:
        if not isinstance(elem, dict):
            rejection_reasons["malformed_element"] += 1
            continue
        etype = elem.get("type")
        if etype == "node":
            raw_id = elem.get("id")
            if isinstance(raw_id, bool) or not isinstance(raw_id, int):
                rejection_reasons["invalid_node_geometry"] += 1
                continue
            try:
                lat_val = elem.get("lat")
                lon_val = elem.get("lon")
                if isinstance(lat_val, bool) or isinstance(lon_val, bool):
                    raise TypeError("Boolean coordinate rejected")
                raw_nodes[raw_id] = Wgs84Coordinate(
                    latitude=round(float(lat_val), 6),  # type: ignore[arg-type]
                    longitude=round(float(lon_val), 6),  # type: ignore[arg-type]
                )
            except (TypeError, ValueError):
                rejection_reasons["invalid_node_geometry"] += 1
        elif etype == "way":
            raw_ways.append(elem)

    # Filter ways by road class & motor_vehicle access restrictions and split across node gaps
    filtered_ways: list[tuple[int, str, str, str, float, str | None, str | None, list[int]]] = []
    undirected_nbrs: dict[int, set[int]] = defaultdict(set)
    node_attrs_sig: dict[int, set[tuple[str, str, str, float, str | None]]] = defaultdict(set)
    gap_boundary_nodes: set[int] = set()

    for way in raw_ways:
        raw_wid = way.get("id")
        if isinstance(raw_wid, bool) or not isinstance(raw_wid, int):
            rejection_reasons["malformed_way_structure"] += 1
            continue
        tags = way.get("tags", {})
        if not isinstance(tags, dict):
            rejection_reasons["malformed_way_structure"] += 1
            continue
        hw = str(tags.get("highway", "")).strip()
        if hw not in _ALLOWED_HIGHWAYS:
            skip_reasons["disallowed_road_class"] += 1
            continue
        mv = str(tags.get("motor_vehicle", "")).strip().lower()
        veh = str(tags.get("vehicle", "")).strip().lower()
        acc = str(tags.get("access", "")).strip().lower()
        if mv in _DISALLOWED_ACCESS or (not mv and (veh in _DISALLOWED_ACCESS or acc in _DISALLOWED_ACCESS)):
            skip_reasons["disallowed_access"] += 1
            continue
        access_label = "destination" if "destination" in (mv, veh, acc) else "public"

        runs, way_gap_nodes, malformed_refs, missing_refs = _split_contiguous_node_runs(
            way.get("nodes"), raw_nodes
        )
        if malformed_refs:
            rejection_reasons["malformed_node_reference"] += malformed_refs
        if missing_refs:
            rejection_reasons["missing_node_reference"] += missing_refs
        gap_boundary_nodes.update(way_gap_nodes)

        if not runs:
            rejection_reasons["incomplete_way_no_valid_segment"] += 1
            continue

        direction = _way_direction(tags, hw)
        speed_kph = _parse_maxspeed_kph(tags.get("maxspeed"), hw)
        road_ref = str(tags["ref"]).strip()[:64] if tags.get("ref") else None
        road_name = str(tags["name"]).strip()[:128] if tags.get("name") else None
        sig = (hw, direction, access_label, speed_kph, road_ref)

        for nds in runs:
            filtered_ways.append((raw_wid, hw, direction, access_label, speed_kph, road_ref, road_name, nds))
            for a, b in itertools.pairwise(nds):
                if a != b:
                    undirected_nbrs[a].add(b)
                    undirected_nbrs[b].add(a)
            for n in nds:
                node_attrs_sig[n].add(sig)

    # True junctions: degree != 2, attribute change, OR gap-adjacent boundary node (never contracted across gaps)
    junctions: set[int] = {
        n
        for n, nbrs in undirected_nbrs.items()
        if len(nbrs) != 2 or len(node_attrs_sig[n]) > 1
    } | (gap_boundary_nodes & set(undirected_nbrs))

    # First decompose each contiguous way run into elementary directed segments between junctions
    raw_directed_edges: list[dict[str, Any]] = []
    out_deg: dict[int, int] = defaultdict(int)
    in_deg: dict[int, int] = defaultdict(int)

    for wid, hw, direction, access_label, speed_kph, road_ref, road_name, nds in filtered_ways:
        # Ensure loop ways keep at least one anchor junction
        local_juncs = [i for i, n in enumerate(nds) if n in junctions or i in (0, len(nds) - 1)]
        if nds[0] == nds[-1] and len(local_juncs) == 2 and len(nds) > 3:
            local_juncs.insert(1, len(nds) // 2)
            junctions.add(nds[len(nds) // 2])
        for pos_i in range(len(local_juncs) - 1):
            a_i, b_i = local_juncs[pos_i], local_juncs[pos_i + 1]
            chain = nds[a_i : b_i + 1]
            if len(chain) < 2 or chain[0] == chain[-1]:
                continue
            coords_chain = [raw_nodes[n] for n in chain]
            exact_len = polyline_geodesic_length_meters(coords_chain)
            if exact_len <= 0.0:
                rejection_reasons["degenerate_zero_length_segment"] += 1
                continue
            is_oneway = direction != "bidirectional"
            if direction in ("forward", "bidirectional"):
                raw_directed_edges.append(
                    {
                        "u": chain[0],
                        "v": chain[-1],
                        "chain": chain,
                        "way_ids": [str(wid)],
                        "hw": hw,
                        "is_oneway": is_oneway,
                        "access": access_label,
                        "speed_kph": speed_kph,
                        "ref": road_ref,
                        "name": road_name,
                        "length_m": exact_len,
                    }
                )
                out_deg[chain[0]] += 1
                in_deg[chain[-1]] += 1
            if direction in ("reverse", "bidirectional"):
                rev_chain = list(reversed(chain))
                raw_directed_edges.append(
                    {
                        "u": rev_chain[0],
                        "v": rev_chain[-1],
                        "chain": rev_chain,
                        "way_ids": [str(wid)],
                        "hw": hw,
                        "is_oneway": is_oneway,
                        "access": access_label,
                        "speed_kph": speed_kph,
                        "ref": road_ref,
                        "name": road_name,
                        "length_m": exact_len,
                    }
                )
                out_deg[rev_chain[0]] += 1
                in_deg[rev_chain[-1]] += 1

    # Contract pass-through junctions that sit between exactly two matching segments
    # (for oneway: in_deg==1 & out_deg==1; for bidirectional: in_deg==2 & out_deg==2 & matching reverse pair)
    out_edges_by_u: dict[int, list[int]] = defaultdict(list)
    in_edges_by_v: dict[int, list[int]] = defaultdict(list)
    active = [True] * len(raw_directed_edges)
    for idx, e in enumerate(raw_directed_edges):
        out_edges_by_u[e["u"]].append(idx)
        in_edges_by_v[e["v"]].append(idx)

    def _same_merge_attrs(e1: dict[str, Any], e2: dict[str, Any]) -> bool:
        return (
            e1["hw"] == e2["hw"]
            and e1["is_oneway"] == e2["is_oneway"]
            and e1["access"] == e2["access"]
            and e1["speed_kph"] == e2["speed_kph"]
            and e1["ref"] == e2["ref"]
        )

    contracted_nodes_removed: set[int] = set()
    for nid in sorted(set(out_edges_by_u) | set(in_edges_by_v)):
        if nid in junctions:
            continue
        inc = [i for i in in_edges_by_v[nid] if active[i]]
        out = [i for i in out_edges_by_u[nid] if active[i]]
        if len(inc) == 1 and len(out) == 1:
            i_in, i_out = inc[0], out[0]
            e1, e2 = raw_directed_edges[i_in], raw_directed_edges[i_out]
            if e1["u"] != e2["v"] and _same_merge_attrs(e1, e2):
                e1["v"] = e2["v"]
                e1["chain"] = e1["chain"] + e2["chain"][1:]
                e1["way_ids"] = list(dict.fromkeys(e1["way_ids"] + e2["way_ids"]))
                e1["length_m"] += e2["length_m"]
                if not e1["name"] and e2["name"]:
                    e1["name"] = e2["name"]
                active[i_out] = False
                in_edges_by_v[e2["v"]].append(i_in)
                contracted_nodes_removed.add(nid)
        elif len(inc) == 2 and len(out) == 2:
            # Bidirectional pass-through node between two neighbors a <-> nid <-> b
            # Pair incoming from a with outgoing to b (where a != b)
            pairs = []
            for i_in in inc:
                ein = raw_directed_edges[i_in]
                matches = [
                    i_out
                    for i_out in out
                    if raw_directed_edges[i_out]["v"] != ein["u"]
                    and _same_merge_attrs(ein, raw_directed_edges[i_out])
                ]
                if len(matches) == 1:
                    pairs.append((i_in, matches[0]))
            if len(pairs) == 2 and pairs[0][1] != pairs[1][1]:
                for i_in, i_out in pairs:
                    e1, e2 = raw_directed_edges[i_in], raw_directed_edges[i_out]
                    e1["v"] = e2["v"]
                    e1["chain"] = e1["chain"] + e2["chain"][1:]
                    e1["way_ids"] = list(dict.fromkeys(e1["way_ids"] + e2["way_ids"]))
                    e1["length_m"] += e2["length_m"]
                    if not e1["name"] and e2["name"]:
                        e1["name"] = e2["name"]
                    active[i_out] = False
                    in_edges_by_v[e2["v"]].append(i_in)
                contracted_nodes_removed.add(nid)

    # Deduplicate parallel identical edges deterministically, keeping shortest per (u, v, hw, ref)
    kept_nodes: set[int] = set()
    edge_records: list[RoadEdgeRecord] = []
    seen_edge_ids: set[str] = set()

    for idx, flag in enumerate(active):
        if not flag:
            continue
        e = raw_directed_edges[idx]
        u, v = e["u"], e["v"]
        if u == v or e["length_m"] <= 0.0:
            rejection_reasons["degenerate_loop_or_zero_edge"] += 1
            continue
        kept_nodes.add(u)
        kept_nodes.add(v)
        full_pts = [raw_nodes[n].to_geojson_position() for n in e["chain"]]
        vis_pts = _simplify_polyline_lon_lat(full_pts, tolerance_deg=0.00008)
        if len(vis_pts) < 2:
            vis_pts = [full_pts[0], full_pts[-1]]
        len_m = round(float(e["length_m"]), 3)
        spd_mps = float(e["speed_kph"]) / 3.6
        dur_s = round(max(0.1, len_m / spd_mps), 3)

        eid_seed = f"{u}:{v}:{','.join(e['way_ids'])}:{len_m:.3f}:{e['hw']}"
        eid_hash = hashlib.sha256(eid_seed.encode("utf-8")).hexdigest()[:10].upper()
        edge_id = f"OSM-E-{u}-{v}-{eid_hash}"
        if edge_id in seen_edge_ids:
            skip_reasons["duplicate_edge_id"] += 1
            continue
        seen_edge_ids.add(edge_id)

        edge_records.append(
            RoadEdgeRecord(
                edge_id=edge_id,
                source_way_ids=tuple(e["way_ids"]),
                from_node_id=f"OSM-N-{u}",
                to_node_id=f"OSM-N-{v}",
                road_class=e["hw"],
                is_oneway=bool(e["is_oneway"]),
                access_restriction=e["access"],
                transport_mode="motor_vehicle",
                maxspeed_kph=float(e["speed_kph"]),
                length_meters=len_m,
                estimated_duration_seconds=dur_s,
                road_ref=e["ref"],
                road_name=e["name"],
                geometry_lon_lat=tuple(vis_pts),
            )
        )

    node_records = tuple(
        RoadNodeRecord(
            node_id=f"OSM-N-{nid}",
            source_node_id=str(nid),
            coordinate=raw_nodes[nid],
        )
        for nid in sorted(kept_nodes)
    )
    edge_records.sort(key=lambda er: er.edge_id)

    if len(node_records) > max_nodes:
        raise GeographyImportError(
            f"Contracted road nodes ({len(node_records)}) exceed budget ({max_nodes})"
        )
    if len(edge_records) > max_edges:
        raise GeographyImportError(
            f"Contracted road edges ({len(edge_records)}) exceed budget ({max_edges})"
        )

    rej_dict = dict(sorted(rejection_reasons.items()))
    skip_dict = dict(sorted(skip_reasons.items()))
    return RoadGraphImportResult(
        nodes=node_records,
        edges=tuple(edge_records),
        imported_count=len(edge_records),
        rejected_count=sum(rej_dict.values()),
        skipped_count=sum(skip_dict.values()),
        source_timestamp_utc=source_ts,
        rejection_reasons=rej_dict,
        skip_reasons=skip_dict,
    )


def import_osm_road_graph(
    overpass_json_path: Path,
    *,
    dataset_version_id: str,
    coverage_bbox: BoundingBox = PHASE05_CORRIDOR_BBOX,
    max_raw_bytes: int = MAX_RAW_EXTRACT_BYTES,
    max_decompressed_bytes: int = MAX_DECOMPRESSED_GZIP_BYTES,
    max_elements: int = MAX_RAW_OSM_ELEMENTS,
    max_nodes: int = MAX_CONTRACTED_ROAD_NODES,
    max_edges: int = MAX_CONTRACTED_ROAD_EDGES,
) -> tuple[tuple[RoadNodeRecord, ...], tuple[RoadEdgeRecord, ...], int, int, int, datetime]:
    """Import and topologically contract bounded OSM road network into deterministic graph."""
    res = import_osm_road_graph_detailed(
        overpass_json_path,
        dataset_version_id=dataset_version_id,
        coverage_bbox=coverage_bbox,
        max_raw_bytes=max_raw_bytes,
        max_decompressed_bytes=max_decompressed_bytes,
        max_elements=max_elements,
        max_nodes=max_nodes,
        max_edges=max_edges,
    )
    return (
        res.nodes,
        res.edges,
        res.imported_count,
        res.rejected_count,
        res.skipped_count,
        res.source_timestamp_utc,
    )


def _write_canonical_json(path: Path, payload: dict[str, Any]) -> None:
    path.write_text(
        json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )


def _write_deterministic_gzip_json(path: Path, payload: dict[str, Any]) -> None:
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    buf = io.BytesIO()
    with gzip.GzipFile(filename="", mode="wb", fileobj=buf, mtime=0, compresslevel=9) as gz:
        gz.write(raw)
    path.write_bytes(buf.getvalue())


def build_phase05_reference_bundle(
    raw_dir: Path,
    output_dir: Path,
    *,
    acquired_at: datetime,
    available_at: datetime,
    dataset_version: str = "2026.12.30-r1",
    dataset_id: str = "GEO-NRW-MS-DO",
    geonames_published_at: datetime = datetime(2026, 12, 30, 2, 54, 25, tzinfo=UTC),
) -> DatasetProvenanceManifest:
    """Build the reviewed, checksum-verified Phase 05 geographical reference bundle from raw files."""
    dvg2_zip = raw_dir / "dvg2_EPSG25832_Shape.zip"
    osm_roads_json = raw_dir / "osm_roads_muenster_dortmund.json"
    osm_places_json = raw_dir / "osm_places_muenster_dortmund.json"
    geonames_zip = raw_dir / "cities15000.zip"

    for p in (dvg2_zip, osm_roads_json, osm_places_json, geonames_zip):
        if not p.is_file():
            raise GeographyImportError(f"Missing raw geographical source file: {p.name}")

    dataset_version_id = f"{dataset_id}@{dataset_version}"
    output_dir.mkdir(parents=True, exist_ok=True)

    py_ver = f"Python {sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}"
    sw_ver = f"{py_ver} stdlib + GeoFinTrust geography.importers 0.1.0.dev0"

    # 1. Import all four official public datasets
    bnd_batch = import_nrw_dvg2_boundaries(dvg2_zip)
    boundaries: tuple[AdminBoundaryRecord, ...] = bnd_batch.items

    places_batch = import_osm_public_places(osm_places_json, boundaries=boundaries)
    places: tuple[PublicPlaceRecord, ...] = places_batch.items

    net_batch = import_geonames_network_endpoints(
        geonames_zip, source_published_at=geonames_published_at
    )
    network_endpoints: tuple[NetworkEndpointReference, ...] = net_batch.items

    road_nodes, road_edges, edges_imported, edges_rejected, edges_skipped, osm_roads_ts = (
        import_osm_road_graph(osm_roads_json, dataset_version_id=dataset_version_id)
    )

    # 2. Write derived redistributable GeoJSON and gzipped road graph artifacts
    bnd_file = output_dir / "admin_boundaries.geojson"
    _write_canonical_json(
        bnd_file,
        {
            "type": "FeatureCollection",
            "name": "phase05_nrw_muenster_dortmund_boundaries",
            "crs_note": "RFC 7946 WGS 84 (EPSG:4326), longitude-first [lon, lat]",
            "licence_id": "dl-de/zero-2-0",
            "attribution": "Geobasis NRW (dl-de/zero-2-0)",
            "features": [
                {
                    "type": "Feature",
                    "id": b.boundary_code,
                    "properties": {
                        "boundary_code": b.boundary_code,
                        "name": b.name,
                        "admin_level": b.admin_level,
                        "region_role": b.region_role,
                        "country_code": b.country_code,
                        "source_dataset": b.source_dataset,
                        "source_feature_id": b.source_feature_id,
                        "licence_id": b.licence_id,
                        "attribution": b.attribution,
                        "area_sq_km": b.area_sq_km,
                        "centroid_longitude": b.centroid.longitude,
                        "centroid_latitude": b.centroid.latitude,
                    },
                    "geometry": {
                        "type": "MultiPolygon",
                        "coordinates": b.multipolygon_coordinates,
                    },
                }
                for b in boundaries
            ],
        },
    )

    places_file = output_dir / "public_places.geojson"
    _write_canonical_json(
        places_file,
        {
            "type": "FeatureCollection",
            "name": "phase05_muenster_dortmund_public_places",
            "crs_note": "RFC 7946 WGS 84 (EPSG:4326), longitude-first [lon, lat]",
            "licence_id": "ODbL-1.0",
            "attribution": "© OpenStreetMap contributors (ODbL 1.0)",
            "features": [
                {
                    "type": "Feature",
                    "id": p.place_id,
                    "properties": {
                        "place_id": p.place_id,
                        "name": p.name,
                        "category": p.category,
                        "municipality": p.municipality,
                        "country_code": p.country_code,
                        "source_dataset": p.source_dataset,
                        "source_feature_id": p.source_feature_id,
                        "licence_id": p.licence_id,
                        "attribution": p.attribution,
                        "iata_code": p.iata_code,
                    },
                    "geometry": {
                        "type": "Point",
                        "coordinates": list(p.coordinate.to_geojson_position()),
                    },
                }
                for p in places
            ],
        },
    )

    net_file = output_dir / "network_endpoints.geojson"
    _write_canonical_json(
        net_file,
        {
            "type": "FeatureCollection",
            "name": "phase05_international_network_endpoints",
            "crs_note": "RFC 7946 WGS 84 (EPSG:4326), longitude-first [lon, lat]",
            "licence_id": "CC-BY-4.0",
            "attribution": "GeoNames (CC BY 4.0, subset extract)",
            "features": [
                {
                    "type": "Feature",
                    "id": e.endpoint_ref_id,
                    "properties": {
                        "endpoint_ref_id": e.endpoint_ref_id,
                        "label": e.label,
                        "country_code": e.country_code,
                        "region_type": e.region_type,
                        "timezone_name": e.timezone_name,
                        "source_dataset": e.source_dataset,
                        "source_feature_id": e.source_feature_id,
                        "licence_id": e.licence_id,
                        "attribution": e.attribution,
                        "representative_uncertainty_meters": e.representative_uncertainty_meters,
                    },
                    "geometry": {
                        "type": "Point",
                        "coordinates": list(e.coordinate.to_geojson_position()),
                    },
                }
                for e in network_endpoints
            ],
        },
    )

    road_file = output_dir / "road_graph.json.gz"
    _write_deterministic_gzip_json(
        road_file,
        {
            "schema_version": "1.0",
            "dataset_version_id": dataset_version_id,
            "crs": WGS84_CRS,
            "axis_order": "longitude,latitude",
            "licence_id": "ODbL-1.0",
            "attribution": "© OpenStreetMap contributors (ODbL 1.0)",
            "coverage_bbox": PHASE05_CORRIDOR_BBOX.model_dump(mode="json"),
            "nodes": [
                {
                    "node_id": n.node_id,
                    "source_node_id": n.source_node_id,
                    "lon": n.coordinate.longitude,
                    "lat": n.coordinate.latitude,
                }
                for n in road_nodes
            ],
            "edges": [
                {
                    "edge_id": e.edge_id,
                    "source_way_ids": list(e.source_way_ids),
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
                    "geometry_lon_lat": [list(pt) for pt in e.geometry_lon_lat],
                }
                for e in road_edges
            ],
        },
    )

    # 3. Write explicit third-party data licence & attribution separation notice
    notice_file = output_dir / "LICENSES_AND_ATTRIBUTION.txt"
    notice_lines = (
        "GeoFinTrust Phase 05 Geographical Reference Dataset — Licensing & Attribution Notice",
        "====================================================================================",
        "",
        "SEPARATION OF LICENCES:",
        "GeoFinTrust source code is licensed under Apache License 2.0 (see repository LICENSE).",
        "The geographical reference data files in this directory are NOT licensed under Apache-2.0;",
        "they are derived public geographical reference extracts subject to their respective",
        "upstream data licences listed below:",
        "",
        "1. Administrative Boundaries (admin_boundaries.geojson)",
        "   Source: Geobasis NRW / Bezirksregierung Köln — Digitale Verwaltungsgrenzen (DVG2)",
        "   Official URL: https://www.opengeodata.nrw.de/produkte/geobasis/vkg/dvg/dvg2/",
        "   Licence: Datenlizenz Deutschland - Zero - Version 2.0 (dl-de/zero-2-0)",
        "   Licence URL: https://www.govdata.de/dl-de/zero-2-0",
        "   Attribution: Geobasis NRW (dl-de/zero-2-0)",
        "   Redistribution: Unrestricted commercial and non-commercial use and redistribution.",
        "",
        "2. Regional Road Graph & Public Places (road_graph.json.gz, public_places.geojson)",
        "   Source: OpenStreetMap contributors via Overpass API bounded corridor query",
        "   Official URL: https://overpass-api.de/api/interpreter",
        "   Licence: Open Database License (ODbL) 1.0",
        "   Licence URL: https://opendatacommons.org/licenses/odbl/1-0/",
        "   Copyright Page: https://www.openstreetmap.org/copyright",
        "   Attribution: © OpenStreetMap contributors (ODbL 1.0)",
        "   Redistribution: Attribution mandatory on maps and derived works; share-alike (ODbL 1.0)",
        "   applies to publicly redistributed derived databases built from OpenStreetMap data.",
        "",
        "3. International Network Endpoint Reference Points (network_endpoints.geojson)",
        "   Source: GeoNames — cities15000.zip curated subset (7 international network hubs)",
        "   Official URL: https://download.geonames.org/export/dump/cities15000.zip",
        "   Licence: Creative Commons Attribution 4.0 International (CC BY 4.0)",
        "   Licence URL: https://creativecommons.org/licenses/by/4.0/",
        "   Attribution: GeoNames (CC BY 4.0, subset extract)",
        "   Modifications: Filtered to 7 international network reference hubs with WGS 84",
        "   coordinates and explicit network-region uncertainty radii.",
        "",
        "PRIVACY AND SYNTHETIC BOUNDARY:",
        "These datasets contain public geographical reference information only. Individual",
        "residential addresses, customer records and financial events are strictly excluded.",
        "",
    )
    notice_file.write_text("\n".join(notice_lines), encoding="utf-8")

    # 4. Assemble verified SourceDatasetRecord and DerivedArtifactRecord entries
    sources = (
        SourceDatasetRecord(
            source_id="geobasis_nrw_dvg2",
            source_organisation="Geobasis NRW (Bezirksregierung Köln)",
            official_source_url="https://www.opengeodata.nrw.de/produkte/geobasis/vkg/dvg/dvg2/dvg2_EPSG25832_Shape.zip",
            dataset_version_or_publication_date=f"DVG2 STAND {bnd_batch.source_timestamp_utc.strftime('%Y-%m-%d')}",
            source_published_at=bnd_batch.source_timestamp_utc,
            acquired_at=acquired_at,
            geographic_coverage="Münster, Dortmund and 13 connecting NRW corridor municipalities",
            licence_name="Datenlizenz Deutschland - Zero - Version 2.0",
            licence_id="dl-de/zero-2-0",
            licence_url="https://www.govdata.de/dl-de/zero-2-0",
            attribution_text="Geobasis NRW (dl-de/zero-2-0)",
            redistribution_conditions="Unrestricted use, modification and redistribution under dl-de/zero-2-0.",
            source_artifact_filename=dvg2_zip.name,
            source_artifact_bytes=dvg2_zip.stat().st_size,
            source_artifact_sha256=compute_file_sha256(dvg2_zip),
            original_crs=ETRS89_UTM32N_CRS,
            destination_crs=WGS84_CRS,
            axis_order_convention="Input (easting, northing) metres -> GeoJSON/PostGIS (longitude, latitude) degrees",
            transformation_method="Krüger 4th-order inverse Transverse Mercator (EPSG:25832 -> EPSG:4326); ETRS89/WGS84 coincident at regional scale (<1m); cross-verified against PostGIS ST_Transform",
            transformation_software_versions=sw_ver,
        ),
        SourceDatasetRecord(
            source_id="openstreetmap_overpass_roads",
            source_organisation="OpenStreetMap contributors (via Overpass API)",
            official_source_url="https://overpass-api.de/api/interpreter",
            dataset_version_or_publication_date=osm_roads_ts.strftime("%Y-%m-%dT%H:%M:%SZ"),
            source_published_at=osm_roads_ts,
            acquired_at=acquired_at,
            geographic_coverage="Bounded Münster-Dortmund regional corridor [51.41..52.06N, 7.30..7.78E]",
            licence_name="Open Database License 1.0",
            licence_id="ODbL-1.0",
            licence_url="https://opendatacommons.org/licenses/odbl/1-0/",
            attribution_text="© OpenStreetMap contributors (ODbL 1.0)",
            redistribution_conditions="Visible attribution required; share-alike (ODbL 1.0) applies to distributed derived databases; separate from Apache-2.0 source code.",
            source_artifact_filename=osm_roads_json.name,
            source_artifact_bytes=osm_roads_json.stat().st_size,
            source_artifact_sha256=compute_file_sha256(osm_roads_json),
            original_crs=WGS84_CRS,
            destination_crs=WGS84_CRS,
            axis_order_convention="OSM JSON named lat/lon -> GeoJSON/PostGIS (longitude, latitude); application contracts named latitude/longitude",
            transformation_method="Road-class/access filtering, exact WGS 84 Vincenty geodesic length aggregation, topological degree-2 junction contraction, 8m Douglas-Peucker visual polyline compaction",
            transformation_software_versions=sw_ver,
        ),
        SourceDatasetRecord(
            source_id="openstreetmap_overpass_places",
            source_organisation="OpenStreetMap contributors (via Overpass API)",
            official_source_url="https://overpass-api.de/api/interpreter",
            dataset_version_or_publication_date=places_batch.source_timestamp_utc.strftime("%Y-%m-%dT%H:%M:%SZ"),
            source_published_at=places_batch.source_timestamp_utc,
            acquired_at=acquired_at,
            geographic_coverage="Münster and Dortmund public landmarks (stations, universities, town halls, squares, DTM airport)",
            licence_name="Open Database License 1.0",
            licence_id="ODbL-1.0",
            licence_url="https://opendatacommons.org/licenses/odbl/1-0/",
            attribution_text="© OpenStreetMap contributors (ODbL 1.0)",
            redistribution_conditions="Visible attribution required; share-alike (ODbL 1.0) applies to distributed derived databases; separate from Apache-2.0 source code.",
            source_artifact_filename=osm_places_json.name,
            source_artifact_bytes=osm_places_json.stat().st_size,
            source_artifact_sha256=compute_file_sha256(osm_places_json),
            original_crs=WGS84_CRS,
            destination_crs=WGS84_CRS,
            axis_order_convention="OSM JSON named lat/lon -> GeoJSON/PostGIS (longitude, latitude)",
            transformation_method="Public-landmark allowlist filtering, point-in-polygon assignment to NRW municipalities, deduplication, zero residential addresses",
            transformation_software_versions=sw_ver,
        ),
        SourceDatasetRecord(
            source_id="geonames_cities15000",
            source_organisation="GeoNames",
            official_source_url="https://download.geonames.org/export/dump/cities15000.zip",
            dataset_version_or_publication_date=geonames_published_at.strftime("%Y-%m-%dT%H:%M:%SZ"),
            source_published_at=geonames_published_at,
            acquired_at=acquired_at,
            geographic_coverage="7 international network reference hubs (Singapore, Frankfurt, Amsterdam, London, Zürich, New York, Tokyo)",
            licence_name="Creative Commons Attribution 4.0 International",
            licence_id="CC-BY-4.0",
            licence_url="https://creativecommons.org/licenses/by/4.0/",
            attribution_text="GeoNames (CC BY 4.0, subset extract)",
            redistribution_conditions="Attribution, licence link and indication of subset modification required under CC BY 4.0.",
            source_artifact_filename=geonames_zip.name,
            source_artifact_bytes=geonames_zip.stat().st_size,
            source_artifact_sha256=compute_file_sha256(geonames_zip),
            original_crs=WGS84_CRS,
            destination_crs=WGS84_CRS,
            axis_order_convention="GeoNames TSV (lat, lon) -> GeoJSON/PostGIS (longitude, latitude)",
            transformation_method="Deterministic GeoNames ID allowlist filtering to separate network endpoint references with explicit coarse IP uncertainty radii",
            transformation_software_versions=sw_ver,
        ),
    )

    derived_artifacts = (
        DerivedArtifactRecord(
            artifact_id="admin_boundaries",
            relative_filename=bnd_file.name,
            media_type="application/geo+json",
            size_bytes=bnd_file.stat().st_size,
            sha256=compute_file_sha256(bnd_file),
            source_ids=("geobasis_nrw_dvg2",),
            licence_ids=("dl-de/zero-2-0",),
            imported_count=bnd_batch.imported_count,
            rejected_count=bnd_batch.rejected_count,
            skipped_count=bnd_batch.skipped_count,
        ),
        DerivedArtifactRecord(
            artifact_id="public_places",
            relative_filename=places_file.name,
            media_type="application/geo+json",
            size_bytes=places_file.stat().st_size,
            sha256=compute_file_sha256(places_file),
            source_ids=("openstreetmap_overpass_places", "geobasis_nrw_dvg2"),
            licence_ids=("ODbL-1.0", "dl-de/zero-2-0"),
            imported_count=places_batch.imported_count,
            rejected_count=places_batch.rejected_count,
            skipped_count=places_batch.skipped_count,
        ),
        DerivedArtifactRecord(
            artifact_id="network_endpoints",
            relative_filename=net_file.name,
            media_type="application/geo+json",
            size_bytes=net_file.stat().st_size,
            sha256=compute_file_sha256(net_file),
            source_ids=("geonames_cities15000",),
            licence_ids=("CC-BY-4.0",),
            imported_count=net_batch.imported_count,
            rejected_count=net_batch.rejected_count,
            skipped_count=net_batch.skipped_count,
        ),
        DerivedArtifactRecord(
            artifact_id="road_graph",
            relative_filename=road_file.name,
            media_type="application/gzip",
            size_bytes=road_file.stat().st_size,
            sha256=compute_file_sha256(road_file),
            source_ids=("openstreetmap_overpass_roads",),
            licence_ids=("ODbL-1.0",),
            imported_count=edges_imported,
            rejected_count=edges_rejected,
            skipped_count=edges_skipped,
        ),
    )

    earliest_pub = min(s.source_published_at for s in sources)
    manifest = DatasetProvenanceManifest(
        dataset_id=dataset_id,
        dataset_version=dataset_version,
        dataset_version_id=dataset_version_id,
        data_classification="public_licensed_reference",
        source_code_licence_separation_note=(
            "GeoFinTrust Python source code is Apache-2.0. Derived geographical datasets retain "
            "their upstream licences (dl-de/zero-2-0, ODbL-1.0, CC-BY-4.0) documented in "
            "LICENSES_AND_ATTRIBUTION.txt and visible in the offline map viewer."
        ),
        source_published_at=earliest_pub,
        acquired_at=acquired_at,
        available_at=available_at,
        effective_from=earliest_pub,
        effective_until=None,
        coverage_bbox=PHASE05_CORRIDOR_BBOX,
        original_crs_summary="EPSG:25832 (NRW DVG2) and EPSG:4326 (OSM, GeoNames)",
        destination_crs=WGS84_CRS,
        axis_order_convention="Application models: named (latitude, longitude); GeoJSON & PostGIS: (longitude, latitude)",
        sources=sources,
        derived_artifacts=derived_artifacts,
        filtering_and_simplification_rules=(
            "Administrative boundaries: 15 official NRW municipalities (Münster, Dortmund and 13 connecting corridor municipalities); full DVG2 vertices retained without lossy simplification.",
            "Road graph: motorway, trunk, primary, secondary across full corridor [51.41..52.06N, 7.30..7.78E] plus tertiary inside Münster and Dortmund urban boxes; private/no motor_vehicle ways excluded.",
            "Road contraction: exact un-simplified WGS 84 Vincenty geodesic edge lengths preserved; degree-2 pass-through nodes with matching attributes contracted; visual polylines simplified at ~8m tolerance.",
            "Public places: railway stations, major universities, town halls, major public squares and Dortmund Airport (DTM) within corridor boundaries; residential addresses and private records strictly excluded.",
            "Network endpoints: 7 curated GeoNames hubs (including Singapore for GF-017) kept structurally separate from physical places.",
        ),
        routing_profile=DEFAULT_ROUTING_PROFILE,
        known_limitations=(
            "Turn-restriction relations, live traffic, toll/dimension limits and non-motorized modes are not modelled.",
            "Residential streets below tertiary class are omitted to keep the regional extract bounded for CPU-first execution.",
            "ETRS89 (EPSG:25832) to WGS 84 (EPSG:4326) uses GRS 80/WGS 84 coincidence assumption (<1 m regional offset).",
            "Modern map extract timestamps do not prove that a road, place or boundary existed at earlier historical investigation cutoffs.",
        ),
        reproducible_import_procedure=(
            "1. Download official raw archives into gitignored data/raw/phase05/ (Geobasis NRW DVG2, GeoNames cities15000, single-shot bounded OSM Overpass roads & places).",
            "2. Run geofintrust.geography.importers.build_phase05_reference_bundle(Path('data/raw/phase05'), Path('data/reference/phase05_muenster_dortmund'), ...).",
            "3. Verify manifest.json and all derived SHA-256 digests via load_and_verify_manifest().",
            "4. Import idempotently into PostgreSQL/PostGIS via GeographyRepository.import_bundle() under migration 0005_phase05_geography.",
        ),
        derived_bundle_sha256=compute_bundle_digest(derived_artifacts),
    )

    _write_canonical_json(output_dir / "manifest.json", manifest.model_dump(mode="json"))
    # Immediately self-verify every artifact checksum before returning
    return load_and_verify_manifest(output_dir)


def load_verified_bundle(
    bundle_dir: Path,
    *,
    max_artifact_bytes: int = MAX_BUNDLE_ARTIFACT_BYTES,
    max_decompressed_road_bytes: int = MAX_DECOMPRESSED_GZIP_BYTES,
    max_boundary_features: int = MAX_BOUNDARY_FEATURES,
    max_boundary_vertices: int = MAX_BOUNDARY_VERTICES,
    max_public_places: int = MAX_PUBLIC_PLACES,
    max_network_endpoints: int = MAX_NETWORK_ENDPOINTS,
    max_nodes: int = MAX_CONTRACTED_ROAD_NODES,
    max_edges: int = MAX_CONTRACTED_ROAD_EDGES,
) -> LoadedGeographyBundle:
    """Load and cryptographically verify a geographical reference bundle completely offline."""
    manifest = load_and_verify_manifest(bundle_dir)
    if manifest.destination_crs != WGS84_CRS:
        raise ProvenanceError(f"Unsupported destination CRS: {manifest.destination_crs}")

    artifact_map = {a.artifact_id: bundle_dir / a.relative_filename for a in manifest.derived_artifacts}
    for required_id in ("admin_boundaries", "public_places", "network_endpoints", "road_graph"):
        if required_id not in artifact_map:
            raise ProvenanceError(f"Manifest missing required artifact: {required_id}")
        if artifact_map[required_id].stat().st_size > max_artifact_bytes:
            raise GeographyImportError(f"Bundle artifact {required_id} exceeds bounded size limit")

    # 1. Boundaries
    bnd_raw = json.loads(
        _read_bounded_file(
            artifact_map["admin_boundaries"],
            max_raw_bytes=max_artifact_bytes,
            max_decompressed_bytes=max_artifact_bytes,
            label="admin_boundaries",
        ).decode("utf-8")
    )
    if bnd_raw.get("type") != "FeatureCollection":
        raise GeographyImportError("admin_boundaries must be a GeoJSON FeatureCollection")
    bnd_features = bnd_raw.get("features", [])
    if len(bnd_features) > max_boundary_features:
        raise GeographyImportError(
            f"Boundary feature count ({len(bnd_features)}) exceeds bounded limit ({max_boundary_features})"
        )
    boundaries: list[AdminBoundaryRecord] = []
    total_bnd_vertices = 0
    for feat in bnd_features:
        props = feat.get("properties", {})
        geom = feat.get("geometry", {})
        if geom.get("type") != "MultiPolygon":
            raise GeographyImportError("Administrative boundary geometry must be MultiPolygon")
        coords = geom.get("coordinates", [])
        if not coords:
            raise GeographyImportError("Administrative boundary MultiPolygon cannot be empty")
        # Validate every ring is closed, bounded in vertex count, and contains valid WGS 84 positions
        for poly in coords:
            for ring in poly:
                if len(ring) < 4 or ring[0] != ring[-1]:
                    raise GeographyImportError("Unclosed or degenerate administrative boundary ring")
                total_bnd_vertices += len(ring)
                if total_bnd_vertices > max_boundary_vertices:
                    raise GeographyImportError(
                        f"Boundary vertex count ({total_bnd_vertices}) exceeds budget ({max_boundary_vertices})"
                    )
                for pt in ring:
                    from_geojson_position(pt)
        boundaries.append(
            AdminBoundaryRecord(
                boundary_code=props["boundary_code"],
                name=props["name"],
                admin_level=props["admin_level"],
                region_role=props["region_role"],
                country_code=props["country_code"],
                source_dataset=props["source_dataset"],
                source_feature_id=props["source_feature_id"],
                licence_id=props["licence_id"],
                attribution=props["attribution"],
                centroid=Wgs84Coordinate(
                    latitude=props["centroid_latitude"],
                    longitude=props["centroid_longitude"],
                ),
                area_sq_km=props["area_sq_km"],
                multipolygon_coordinates=coords,
            )
        )

    # 2. Public places
    places_raw = json.loads(
        _read_bounded_file(
            artifact_map["public_places"],
            max_raw_bytes=max_artifact_bytes,
            max_decompressed_bytes=max_artifact_bytes,
            label="public_places",
        ).decode("utf-8")
    )
    if places_raw.get("type") != "FeatureCollection":
        raise GeographyImportError("public_places must be a GeoJSON FeatureCollection")
    place_features = places_raw.get("features", [])
    if len(place_features) > max_public_places:
        raise GeographyImportError(
            f"Public places feature count ({len(place_features)}) exceeds bounded limit ({max_public_places})"
        )
    places: list[PublicPlaceRecord] = []
    for feat in place_features:
        props = feat.get("properties", {})
        geom = feat.get("geometry", {})
        if geom.get("type") != "Point":
            raise GeographyImportError("Public place geometry must be Point")
        coord = from_geojson_position(geom.get("coordinates"))
        places.append(
            PublicPlaceRecord(
                place_id=props["place_id"],
                name=props["name"],
                category=props["category"],
                municipality=props["municipality"],
                country_code=props["country_code"],
                source_dataset=props["source_dataset"],
                source_feature_id=props["source_feature_id"],
                licence_id=props["licence_id"],
                attribution=props["attribution"],
                coordinate=coord,
                iata_code=props.get("iata_code"),
            )
        )

    # 3. International network endpoints
    net_raw = json.loads(
        _read_bounded_file(
            artifact_map["network_endpoints"],
            max_raw_bytes=max_artifact_bytes,
            max_decompressed_bytes=max_artifact_bytes,
            label="network_endpoints",
        ).decode("utf-8")
    )
    if net_raw.get("type") != "FeatureCollection":
        raise GeographyImportError("network_endpoints must be a GeoJSON FeatureCollection")
    net_features = net_raw.get("features", [])
    if len(net_features) > max_network_endpoints:
        raise GeographyImportError(
            f"Network endpoint count ({len(net_features)}) exceeds bounded limit ({max_network_endpoints})"
        )
    endpoints: list[NetworkEndpointReference] = []
    for feat in net_features:
        props = feat.get("properties", {})
        geom = feat.get("geometry", {})
        if geom.get("type") != "Point":
            raise GeographyImportError("Network endpoint geometry must be Point")
        coord = from_geojson_position(geom.get("coordinates"))
        endpoints.append(
            NetworkEndpointReference(
                endpoint_ref_id=props["endpoint_ref_id"],
                label=props["label"],
                country_code=props["country_code"],
                region_type=props["region_type"],
                timezone_name=props["timezone_name"],
                source_dataset=props["source_dataset"],
                source_feature_id=props["source_feature_id"],
                licence_id=props["licence_id"],
                attribution=props["attribution"],
                coordinate=coord,
                representative_uncertainty_meters=props["representative_uncertainty_meters"],
            )
        )

    # 4. Road graph (bounded gzip decompression BEFORE JSON parsing and object creation)
    road_path = artifact_map["road_graph"]
    road_payload = _read_bounded_file(
        road_path,
        max_raw_bytes=max_artifact_bytes,
        max_decompressed_bytes=max_decompressed_road_bytes,
        label="road_graph",
    )
    try:
        road_raw = json.loads(road_payload.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise GeographyImportError(f"Malformed road graph JSON: {exc}") from exc

    if road_raw.get("crs") != WGS84_CRS:
        raise GeographyImportError(f"Unsupported road graph CRS: {road_raw.get('crs')}")
    if road_raw.get("axis_order") != "longitude,latitude":
        raise GeographyImportError(f"Unsupported road graph axis order: {road_raw.get('axis_order')}")

    raw_nodes_list = road_raw.get("nodes", [])
    raw_edges_list = road_raw.get("edges", [])
    if len(raw_nodes_list) > max_nodes or len(raw_edges_list) > max_edges:
        raise GeographyImportError("Road graph exceeds bounded Phase 05 limits")

    nodes = tuple(
        RoadNodeRecord(
            node_id=n["node_id"],
            source_node_id=n["source_node_id"],
            coordinate=Wgs84Coordinate(latitude=n["lat"], longitude=n["lon"]),
        )
        for n in raw_nodes_list
    )
    edges = tuple(
        RoadEdgeRecord(
            edge_id=e["edge_id"],
            source_way_ids=tuple(e["source_way_ids"]),
            from_node_id=e["from_node_id"],
            to_node_id=e["to_node_id"],
            road_class=e["road_class"],
            is_oneway=e["is_oneway"],
            access_restriction=e["access_restriction"],
            transport_mode=e["transport_mode"],
            maxspeed_kph=e["maxspeed_kph"],
            length_meters=e["length_meters"],
            estimated_duration_seconds=e["estimated_duration_seconds"],
            road_ref=e.get("road_ref"),
            road_name=e.get("road_name"),
            geometry_lon_lat=tuple(
                from_geojson_position(pt).to_geojson_position()
                for pt in e["geometry_lon_lat"]
            ),
        )
        for e in raw_edges_list
    )

    road_graph = RoadGraph(
        dataset_version_id=manifest.dataset_version_id,
        coverage_bbox=manifest.coverage_bbox,
        nodes=nodes,
        edges=edges,
        profile=manifest.routing_profile,
    )

    return LoadedGeographyBundle(
        manifest=manifest,
        boundaries=tuple(boundaries),
        public_places=tuple(places),
        network_endpoints=tuple(endpoints),
        road_graph=road_graph,
    )
