"""WGS 84 coordinate validation, axis-order boundaries and ETRS89/UTM 32N transforms.

CONVENTION:
- Application contracts ALWAYS use named ``latitude`` and ``longitude`` fields in WGS 84
  (``EPSG:4326``) decimal degrees.
- GeoJSON (RFC 7946) and PostGIS WKT/EWKT boundaries use ``(longitude, latitude)`` order
  (X = easting/longitude, Y = northing/latitude).
- Missing coordinates are represented explicitly via ``OptionalCoordinate(status="missing")``
  and are NEVER substituted with ``(0.0, 0.0)``.
- Explicitly provided ``(0.0, 0.0)`` coordinates remain valid WGS 84 coordinates.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from typing import Any, Literal

from pydantic import Field, field_validator, model_validator
from pydantic_core import PydanticCustomError

from geofintrust.contracts.common import ContractModel

WGS84_SRID = 4326
WGS84_CRS = "EPSG:4326"
ETRS89_UTM32N_SRID = 25832
ETRS89_UTM32N_CRS = "EPSG:25832"

SUPPORTED_SOURCE_CRS = frozenset({WGS84_CRS, ETRS89_UTM32N_CRS})

# GRS 80 / ETRS89 ellipsoid parameters (EPSG:25832); difference from WGS 84 flattening is < 0.1 mm.
_GRS80_A = 6_378_137.0
_GRS80_F = 1.0 / 298.257222101
_UTM_K0 = 0.9996
_UTM_FALSE_EASTING = 500_000.0
_UTM_FALSE_NORTHING = 0.0
_UTM32N_CENTRAL_MERIDIAN_RAD = math.radians(9.0)


def _require_finite_float(value: Any, label: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise PydanticCustomError("finite_float", "{label} must be a finite real number", {"label": label})
    numeric = float(value)
    if not math.isfinite(numeric):
        raise ValueError(f"{label} must be finite (NaN and infinity are rejected)")
    return numeric


class Wgs84Coordinate(ContractModel):
    """Strict WGS 84 (EPSG:4326) geographic coordinate with explicit named fields."""

    latitude: float
    longitude: float

    @field_validator("latitude", mode="before")
    @classmethod
    def _validate_latitude(cls, value: Any) -> float:
        lat = _require_finite_float(value, "latitude")
        if not (-90.0 <= lat <= 90.0):
            raise ValueError("latitude must be within [-90.0, 90.0] degrees")
        return lat

    @field_validator("longitude", mode="before")
    @classmethod
    def _validate_longitude(cls, value: Any) -> float:
        lon = _require_finite_float(value, "longitude")
        if not (-180.0 <= lon <= 180.0):
            raise ValueError("longitude must be within [-180.0, 180.0] degrees")
        return lon

    def to_geojson_position(self) -> tuple[float, float]:
        """Return RFC 7946 GeoJSON position in explicit ``(longitude, latitude)`` order."""
        return (self.longitude, self.latitude)

    def to_postgis_ewkt(self) -> str:
        """Return PostGIS EWKT POINT in explicit ``(longitude latitude)`` order."""
        return f"SRID={WGS84_SRID};POINT({self.longitude:.8f} {self.latitude:.8f})"


class Utm32nCoordinate(ContractModel):
    """Projected ETRS89 / UTM Zone 32N (EPSG:25832) coordinate in metres."""

    easting_meters: float
    northing_meters: float
    crs: Literal["EPSG:25832"] = ETRS89_UTM32N_CRS

    @field_validator("easting_meters", mode="before")
    @classmethod
    def _validate_easting(cls, value: Any) -> float:
        val = _require_finite_float(value, "easting_meters")
        if not (100_000.0 <= val <= 900_000.0):
            raise ValueError("easting_meters outside valid UTM zone 32N range [100000, 900000]")
        return val

    @field_validator("northing_meters", mode="before")
    @classmethod
    def _validate_northing(cls, value: Any) -> float:
        val = _require_finite_float(value, "northing_meters")
        if not (0.0 <= val <= 9_500_000.0):
            raise ValueError("northing_meters outside valid northern-hemisphere UTM range")
        return val


class OptionalCoordinate(ContractModel):
    """Explicit representation of present versus missing coordinates without (0, 0) fallback."""

    status: Literal["present", "missing"]
    coordinate: Wgs84Coordinate | None = None
    missing_reason: str | None = Field(default=None, min_length=1, max_length=128)

    @model_validator(mode="after")
    def _check_consistency(self) -> OptionalCoordinate:
        if self.status == "present":
            if self.coordinate is None:
                raise ValueError("status='present' requires a non-null Wgs84Coordinate")
            if self.missing_reason is not None:
                raise ValueError("status='present' must not set missing_reason")
        else:
            if self.coordinate is not None:
                raise ValueError("status='missing' must have coordinate=None")
        return self

    @classmethod
    def present(cls, latitude: float, longitude: float) -> OptionalCoordinate:
        return cls(
            status="present",
            coordinate=Wgs84Coordinate(latitude=latitude, longitude=longitude),
        )

    @classmethod
    def missing(cls, reason: str = "coordinate_unavailable") -> OptionalCoordinate:
        return cls(status="missing", coordinate=None, missing_reason=reason)


class BoundingBox(ContractModel):
    """Geographic bounding box in WGS 84 (EPSG:4326) degrees."""

    min_longitude: float
    min_latitude: float
    max_longitude: float
    max_latitude: float
    crs: Literal["EPSG:4326"] = WGS84_CRS

    @field_validator("min_longitude", "max_longitude", mode="before")
    @classmethod
    def _val_lon(cls, value: Any) -> float:
        lon = _require_finite_float(value, "longitude")
        if not (-180.0 <= lon <= 180.0):
            raise ValueError("longitude must be within [-180.0, 180.0]")
        return lon

    @field_validator("min_latitude", "max_latitude", mode="before")
    @classmethod
    def _val_lat(cls, value: Any) -> float:
        lat = _require_finite_float(value, "latitude")
        if not (-90.0 <= lat <= 90.0):
            raise ValueError("latitude must be within [-90.0, 90.0]")
        return lat

    @model_validator(mode="after")
    def _check_bounds(self) -> BoundingBox:
        if self.min_longitude >= self.max_longitude:
            raise ValueError("min_longitude must be strictly less than max_longitude")
        if self.min_latitude >= self.max_latitude:
            raise ValueError("min_latitude must be strictly less than max_latitude")
        return self

    def contains(self, coord: Wgs84Coordinate) -> bool:
        return (
            self.min_longitude <= coord.longitude <= self.max_longitude
            and self.min_latitude <= coord.latitude <= self.max_latitude
        )


# Bounded Phase 05 Münster-Dortmund regional corridor coverage box (WGS 84)
PHASE05_CORRIDOR_BBOX = BoundingBox(
    min_longitude=7.25,
    min_latitude=51.40,
    max_longitude=7.82,
    max_latitude=52.08,
)


def parse_lat_lon_pair(
    *,
    latitude: Any,
    longitude: Any,
    missing_reason: str = "coordinate_absent",
) -> OptionalCoordinate:
    """Parse named latitude/longitude values, rejecting partial pairs and non-finite inputs."""
    if latitude is None and longitude is None:
        return OptionalCoordinate.missing(missing_reason)
    if (latitude is None) != (longitude is None):
        raise ValueError("Partial coordinate pair rejected: latitude and longitude must both be set or both be None")
    return OptionalCoordinate.present(latitude=latitude, longitude=longitude)


def from_geojson_position(position: Any) -> Wgs84Coordinate:
    """Parse a strict 2D GeoJSON position ``[longitude, latitude]`` into ``Wgs84Coordinate``."""
    if isinstance(position, (str, bytes)) or not isinstance(position, Sequence):
        raise TypeError("GeoJSON position must be a 2-element numeric sequence [longitude, latitude]")
    if len(position) != 2:
        raise ValueError(
            f"GeoJSON position must contain exactly 2 coordinates [longitude, latitude], got {len(position)}"
        )
    lon = _require_finite_float(position[0], "geojson longitude")
    lat = _require_finite_float(position[1], "geojson latitude")
    return Wgs84Coordinate(latitude=lat, longitude=lon)


def to_geojson_position(coord: Wgs84Coordinate) -> tuple[float, float]:
    """Convert ``Wgs84Coordinate`` into RFC 7946 ``(longitude, latitude)`` order."""
    return coord.to_geojson_position()


def to_postgis_wkt_point(coord: Wgs84Coordinate) -> str:
    """Convert ``Wgs84Coordinate`` into PostGIS EWKT ``SRID=4326;POINT(lon lat)``."""
    return coord.to_postgis_ewkt()


def is_likely_swapped_for_bbox(coord: Wgs84Coordinate, bbox: BoundingBox) -> bool:
    """Detect numerically valid coordinates that fall outside ``bbox`` but inside if swapped."""
    if bbox.contains(coord):
        return False
    if -90.0 <= coord.longitude <= 90.0 and -180.0 <= coord.latitude <= 180.0:
        swapped = Wgs84Coordinate(latitude=coord.longitude, longitude=coord.latitude)
        return bbox.contains(swapped)
    return False


# ---------------------------------------------------------------------------
# ETRS89 / UTM Zone 32N (EPSG:25832) <-> WGS 84 (EPSG:4326) Krüger series
# Accuracy: < 1 mm across UTM Zone 32N (central meridian 9°E, ±3° longitude).
# ---------------------------------------------------------------------------

def _kruger_constants() -> tuple[float, float, tuple[float, ...], tuple[float, ...]]:
    n = _GRS80_F / (2.0 - _GRS80_F)
    n2 = n * n
    n3 = n2 * n
    n4 = n2 * n2
    a_bar = (_GRS80_A / (1.0 + n)) * (1.0 + n2 / 4.0 + n4 / 64.0)
    alpha = (
        0.5 * n - (2.0 / 3.0) * n2 + (5.0 / 16.0) * n3 + (41.0 / 180.0) * n4,
        (13.0 / 48.0) * n2 - (3.0 / 5.0) * n3 + (557.0 / 1440.0) * n4,
        (61.0 / 240.0) * n3 - (103.0 / 140.0) * n4,
        (49561.0 / 161280.0) * n4,
    )
    beta = (
        0.5 * n - (2.0 / 3.0) * n2 + (37.0 / 96.0) * n3 - (1.0 / 360.0) * n4,
        (1.0 / 48.0) * n2 + (1.0 / 15.0) * n3 - (437.0 / 1440.0) * n4,
        (17.0 / 480.0) * n3 - (37.0 / 840.0) * n4,
        (4397.0 / 161280.0) * n4,
    )
    delta = (
        2.0 * n - (2.0 / 3.0) * n2 - 2.0 * n3 + (116.0 / 45.0) * n4,
        (7.0 / 3.0) * n2 - (8.0 / 5.0) * n3 - (227.0 / 45.0) * n4,
        (56.0 / 15.0) * n3 - (136.0 / 35.0) * n4,
        (4279.0 / 630.0) * n4,
    )
    return n, a_bar, alpha, beta, delta  # type: ignore[return-value]


_N, _A_BAR, _ALPHA, _BETA, _DELTA = _kruger_constants()  # type: ignore[misc]
_E_ECC = 2.0 * math.sqrt(_N) / (1.0 + _N)


def wgs84_to_utm32n(coord: Wgs84Coordinate) -> Utm32nCoordinate:
    """Transform a WGS 84 / ETRS89 geographic coordinate to ETRS89 / UTM Zone 32N (EPSG:25832)."""
    phi = math.radians(coord.latitude)
    lam = math.radians(coord.longitude) - _UTM32N_CENTRAL_MERIDIAN_RAD

    t = math.sinh(math.asinh(math.tan(phi)) - _E_ECC * math.atanh(_E_ECC * math.sin(phi)))
    xi_p = math.atan2(t, math.cos(lam))
    eta_p = math.atanh(math.sin(lam) / math.hypot(1.0, t))

    xi = xi_p
    eta = eta_p
    for j, aj in enumerate(_ALPHA, start=1):
        xi += aj * math.sin(2.0 * j * xi_p) * math.cosh(2.0 * j * eta_p)
        eta += aj * math.cos(2.0 * j * xi_p) * math.sinh(2.0 * j * eta_p)

    easting = _UTM_FALSE_EASTING + _UTM_K0 * _A_BAR * eta
    northing = _UTM_FALSE_NORTHING + _UTM_K0 * _A_BAR * xi
    return Utm32nCoordinate(easting_meters=easting, northing_meters=northing)


def utm32n_to_wgs84(utm: Utm32nCoordinate) -> Wgs84Coordinate:
    """Transform an ETRS89 / UTM Zone 32N (EPSG:25832) coordinate to WGS 84 (EPSG:4326)."""
    xi = (utm.northing_meters - _UTM_FALSE_NORTHING) / (_UTM_K0 * _A_BAR)
    eta = (utm.easting_meters - _UTM_FALSE_EASTING) / (_UTM_K0 * _A_BAR)

    xi_p = xi
    eta_p = eta
    for j, bj in enumerate(_BETA, start=1):
        xi_p -= bj * math.sin(2.0 * j * xi) * math.cosh(2.0 * j * eta)
        eta_p -= bj * math.cos(2.0 * j * xi) * math.sinh(2.0 * j * eta)

    chi = math.asin(max(-1.0, min(1.0, math.sin(xi_p) / math.cosh(eta_p))))
    phi = chi
    for j, dj in enumerate(_DELTA, start=1):
        phi += dj * math.sin(2.0 * j * chi)

    lam = _UTM32N_CENTRAL_MERIDIAN_RAD + math.atan2(math.sinh(eta_p), math.cos(xi_p))
    return Wgs84Coordinate(
        latitude=math.degrees(phi),
        longitude=math.degrees(lam),
    )


def point_in_ring(coord: Wgs84Coordinate, ring_lon_lat: Sequence[Sequence[float]]) -> bool:
    """Deterministic ray-casting point-in-ring test over ``(longitude, latitude)`` vertices."""
    if len(ring_lon_lat) < 4:
        return False
    x, y = coord.longitude, coord.latitude
    inside = False
    for idx in range(len(ring_lon_lat) - 1):
        x1, y1 = float(ring_lon_lat[idx][0]), float(ring_lon_lat[idx][1])
        x2, y2 = float(ring_lon_lat[idx + 1][0]), float(ring_lon_lat[idx + 1][1])
        # Exact vertex or edge containment
        if min(x1, x2) - 1e-12 <= x <= max(x1, x2) + 1e-12 and min(y1, y2) - 1e-12 <= y <= max(y1, y2) + 1e-12:
            cross = (y - y1) * (x2 - x1) - (x - x1) * (y2 - y1)
            if abs(cross) <= 1e-12:
                return True
        if (y1 > y) != (y2 > y):
            x_intersect = x1 + (y - y1) * (x2 - x1) / (y2 - y1)
            if x < x_intersect:
                inside = not inside
    return inside


def point_in_multipolygon(
    coord: Wgs84Coordinate,
    multipolygon_lon_lat: Sequence[Sequence[Sequence[Sequence[float]]]],
) -> bool:
    """Return True iff ``coord`` lies inside any polygon exterior ring and outside all holes."""
    for polygon in multipolygon_lon_lat:
        if not polygon:
            continue
        exterior = polygon[0]
        if not point_in_ring(coord, exterior):
            continue
        if any(point_in_ring(coord, hole) for hole in polygon[1:]):
            continue
        return True
    return False
