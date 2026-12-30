"""WGS 84 ellipsoidal geodesic distances and ADR-13-preserving travel assessments.

DESIGN & EVIDENCE BOUNDARIES:
- All geodesic distances are computed on the WGS 84 ellipsoid (Vincenty inverse formula,
  accurate to ~0.5 mm for non-antipodal pairs, with explicit spherical fallback for
  near-antipodal pairs) and returned strictly in metres.
- Coordinate differences in degrees and Web Mercator planar distances are NEVER treated
  as ground distances in metres.
- Geodesic distance, road network distance, estimated route duration, measurement
  uncertainty, network endpoint separation, and observed physical movement remain
  distinct typed outputs.
- Preserves all five owner-accepted ADR-13 physical-travel requirements verbatim:
  strict chronology, compatible subject/device attribution, ``physical.estimate`` type,
  explicit ``precision_meters``, ``confidence >= 0.80``, and conservative non-overlapping
  uncertainty separation (``>= precision_1 + precision_2 + 100.0 m``).
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from typing import Literal

from pydantic import Field

from geofintrust.cases.rules import (
    EARTH_MEAN_RADIUS_METERS,
    MIN_PHYSICAL_TRAVEL_CONFIDENCE,
    MIN_PHYSICAL_TRAVEL_SEPARATION_METERS,
    SPHERE_TO_ELLIPSOID_CONSERVATIVE_FACTOR,
)
from geofintrust.contracts.common import ContractModel
from geofintrust.contracts.events import ObservationRecord
from geofintrust.geography.coordinates import WGS84_CRS, Wgs84Coordinate

# Official WGS 84 ellipsoid parameters (NGA.STND.0036_1.0.0_WGS84)
WGS84_SEMI_MAJOR_METERS = 6_378_137.0
WGS84_FLATTENING = 1.0 / 298.257223563
WGS84_SEMI_MINOR_METERS = WGS84_SEMI_MAJOR_METERS * (1.0 - WGS84_FLATTENING)

_VINCENTY_MAX_ITERATIONS = 200
_VINCENTY_TOLERANCE = 1e-12


class GeodesicMeasurement(ContractModel):
    """Explicit geodesic ground-surface distance measurement in metres."""

    origin: Wgs84Coordinate
    destination: Wgs84Coordinate
    distance_meters: float = Field(ge=0.0)
    units: Literal["meters"] = "meters"
    crs: Literal["EPSG:4326"] = WGS84_CRS
    ellipsoid: Literal["WGS84"] = "WGS84"
    method: Literal["wgs84_vincenty_ellipsoid", "spherical_antipodal_fallback", "identical_point"]


class NetworkEndpointSeparation(ContractModel):
    """Separation between two network endpoint reference coordinates.

    Explicitly separates IP/network-endpoint geodesic separation from physical customer travel,
    and distinguishes chronologically ordered pairs from simultaneous undirected pairs.
    """

    origin_endpoint_label: str = Field(min_length=1, max_length=128)
    destination_endpoint_label: str = Field(min_length=1, max_length=128)
    origin_source: str | None = Field(default=None, min_length=1, max_length=64)
    origin_event_id: str | None = Field(default=None, min_length=1, max_length=64)
    destination_source: str | None = Field(default=None, min_length=1, max_length=64)
    destination_event_id: str | None = Field(default=None, min_length=1, max_length=64)
    temporal_relation: Literal[
        "chronological_pair",
        "simultaneous_undirected",
        "unspecified",
    ] = "unspecified"
    geodesic: GeodesicMeasurement
    establishes_physical_travel: Literal[False] = False
    interpretation_note: str = Field(
        default=(
            "Geodesic separation between network endpoint references only; "
            "does NOT establish customer physical location or physical travel (ADR-13)."
        )
    )


class PhysicalTravelAssessment(ContractModel):
    """ADR-13-compliant physical movement evaluation between two observations."""

    earlier_event_id: str = Field(min_length=1, max_length=64)
    later_event_id: str = Field(min_length=1, max_length=64)
    earlier_source: str | None = Field(default=None, min_length=1, max_length=64)
    later_source: str | None = Field(default=None, min_length=1, max_length=64)
    physical_travel_status: Literal["observed_physical", "unestablished"]
    geodesic_distance_meters: float | None = Field(default=None, ge=0.0)
    conservative_haversine_meters: float | None = Field(default=None, ge=0.0)
    combined_uncertainty_meters: float | None = Field(default=None, ge=0.0)
    minimum_required_separation_meters: float | None = Field(default=None, ge=0.0)
    conservative_net_separation_meters: float | None = Field(default=None, ge=0.0)
    elapsed_seconds: float | None = None
    implied_minimum_speed_mps: float | None = Field(default=None, ge=0.0)
    distance_units: Literal["meters"] = "meters"
    speed_units: Literal["meters_per_second"] = "meters_per_second"
    suppression_reasons: tuple[str, ...] = ()
    adr_reference: Literal["ADR-13"] = "ADR-13"


def haversine_distance_meters(origin: Wgs84Coordinate, destination: Wgs84Coordinate) -> float:
    """Compute spherical great-circle distance in metres (exact match with Phase 04A math)."""
    phi1 = math.radians(origin.latitude)
    phi2 = math.radians(destination.latitude)
    dphi = math.radians(destination.latitude - origin.latitude)
    dlam = math.radians(destination.longitude - origin.longitude)
    a = math.sin(dphi / 2.0) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlam / 2.0) ** 2
    c = 2.0 * math.asin(min(1.0, math.sqrt(a)))
    return EARTH_MEAN_RADIUS_METERS * c


def geodesic_distance_meters(
    origin: Wgs84Coordinate,
    destination: Wgs84Coordinate,
) -> GeodesicMeasurement:
    """Compute exact WGS 84 ellipsoidal geodesic distance in metres via Vincenty's inverse formula.

    Handles anti-meridian wraparound, guarantees symmetry, and falls back deterministically to
    spherical distance only for near-antipodal non-convergent pairs.
    """
    if origin.latitude == destination.latitude and origin.longitude == destination.longitude:
        return GeodesicMeasurement(
            origin=origin,
            destination=destination,
            distance_meters=0.0,
            method="identical_point",
        )

    # Canonicalize ordering internally to guarantee bit-level symmetry d(A, B) == d(B, A)
    p1, p2 = (
        (origin, destination)
        if (origin.latitude, origin.longitude) <= (destination.latitude, destination.longitude)
        else (destination, origin)
    )

    phi1 = math.radians(p1.latitude)
    phi2 = math.radians(p2.latitude)
    u1 = math.atan((1.0 - WGS84_FLATTENING) * math.tan(phi1))
    u2 = math.atan((1.0 - WGS84_FLATTENING) * math.tan(phi2))

    # Normalize longitude difference to [-pi, pi] for exact anti-meridian handling
    dlon_deg = ((p2.longitude - p1.longitude + 180.0) % 360.0) - 180.0
    if dlon_deg == -180.0 and (p2.longitude - p1.longitude) > 0.0:
        dlon_deg = 180.0
    lon_diff = math.radians(dlon_deg)

    sin_u1, cos_u1 = math.sin(u1), math.cos(u1)
    sin_u2, cos_u2 = math.sin(u2), math.cos(u2)

    lam = lon_diff
    converged = False
    sin_sigma = 0.0
    cos_sigma = 0.0
    sigma = 0.0
    cos_sq_alpha = 0.0
    cos_2sigma_m = 0.0

    for _ in range(_VINCENTY_MAX_ITERATIONS):
        sin_lam = math.sin(lam)
        cos_lam = math.cos(lam)
        t1 = cos_u2 * sin_lam
        t2 = cos_u1 * sin_u2 - sin_u1 * cos_u2 * cos_lam
        sin_sigma = math.hypot(t1, t2)
        if sin_sigma == 0.0:
            return GeodesicMeasurement(
                origin=origin,
                destination=destination,
                distance_meters=0.0,
                method="identical_point",
            )
        cos_sigma = sin_u1 * sin_u2 + cos_u1 * cos_u2 * cos_lam
        sigma = math.atan2(sin_sigma, cos_sigma)
        sin_alpha = (cos_u1 * cos_u2 * sin_lam) / sin_sigma
        cos_sq_alpha = max(0.0, 1.0 - sin_alpha * sin_alpha)
        cos_2sigma_m = (
            cos_sigma - (2.0 * sin_u1 * sin_u2 / cos_sq_alpha)
            if cos_sq_alpha > 0.0
            else 0.0
        )
        c_val = (
            (WGS84_FLATTENING / 16.0)
            * cos_sq_alpha
            * (4.0 + WGS84_FLATTENING * (4.0 - 3.0 * cos_sq_alpha))
        )
        lam_next = lon_diff + (1.0 - c_val) * WGS84_FLATTENING * sin_alpha * (
            sigma
            + c_val
            * sin_sigma
            * (cos_2sigma_m + c_val * cos_sigma * (-1.0 + 2.0 * cos_2sigma_m * cos_2sigma_m))
        )
        if abs(lam_next - lam) <= _VINCENTY_TOLERANCE:
            lam = lam_next
            converged = True
            break
        lam = lam_next

    if not converged:
        return GeodesicMeasurement(
            origin=origin,
            destination=destination,
            distance_meters=haversine_distance_meters(origin, destination),
            method="spherical_antipodal_fallback",
        )

    u_sq = (
        cos_sq_alpha
        * (WGS84_SEMI_MAJOR_METERS**2 - WGS84_SEMI_MINOR_METERS**2)
        / (WGS84_SEMI_MINOR_METERS**2)
    )
    a_coeff = 1.0 + (u_sq / 16384.0) * (
        4096.0 + u_sq * (-768.0 + u_sq * (320.0 - 175.0 * u_sq))
    )
    b_coeff = (u_sq / 1024.0) * (256.0 + u_sq * (-128.0 + u_sq * (74.0 - 47.0 * u_sq)))
    delta_sigma = (
        b_coeff
        * sin_sigma
        * (
            cos_2sigma_m
            + (b_coeff / 4.0)
            * (
                cos_sigma * (-1.0 + 2.0 * cos_2sigma_m * cos_2sigma_m)
                - (b_coeff / 6.0)
                * cos_2sigma_m
                * (-3.0 + 4.0 * sin_sigma * sin_sigma)
                * (-3.0 + 4.0 * cos_2sigma_m * cos_2sigma_m)
            )
        )
    )
    distance = WGS84_SEMI_MINOR_METERS * a_coeff * (sigma - delta_sigma)
    return GeodesicMeasurement(
        origin=origin,
        destination=destination,
        distance_meters=distance,
        method="wgs84_vincenty_ellipsoid",
    )


def polyline_geodesic_length_meters(coords: Sequence[Wgs84Coordinate]) -> float:
    """Compute exact total WGS 84 geodesic length in metres along an ordered coordinate sequence."""
    if len(coords) < 2:
        return 0.0
    total = 0.0
    for idx in range(len(coords) - 1):
        total += geodesic_distance_meters(coords[idx], coords[idx + 1]).distance_meters
    return total


def calculate_network_endpoint_separation(
    *,
    origin_endpoint_label: str,
    origin_coordinate: Wgs84Coordinate,
    destination_endpoint_label: str,
    destination_coordinate: Wgs84Coordinate,
    temporal_relation: Literal[
        "chronological_pair",
        "simultaneous_undirected",
        "unspecified",
    ] = "unspecified",
    origin_source: str | None = None,
    origin_event_id: str | None = None,
    destination_source: str | None = None,
    destination_event_id: str | None = None,
) -> NetworkEndpointSeparation:
    """Measure geodesic separation between two network endpoints without implying physical travel.

    When ``temporal_relation == "simultaneous_undirected"``, endpoints are canonicalized
    symmetrically by ``(label, latitude, longitude, source, event_id)`` so simultaneous
    observations never imply a directional journey or depend on input order.
    """
    o_lbl, o_coord, o_src, o_eid = (
        origin_endpoint_label,
        origin_coordinate,
        origin_source,
        origin_event_id,
    )
    d_lbl, d_coord, d_src, d_eid = (
        destination_endpoint_label,
        destination_coordinate,
        destination_source,
        destination_event_id,
    )
    if temporal_relation == "simultaneous_undirected":
        key_o = (o_lbl.casefold(), o_lbl, o_coord.latitude, o_coord.longitude, o_src or "", o_eid or "")
        key_d = (d_lbl.casefold(), d_lbl, d_coord.latitude, d_coord.longitude, d_src or "", d_eid or "")
        if key_d < key_o:
            o_lbl, d_lbl = d_lbl, o_lbl
            o_coord, d_coord = d_coord, o_coord
            o_src, d_src = d_src, o_src
            o_eid, d_eid = d_eid, o_eid
        note = (
            "Simultaneous undirected geodesic separation between concurrent network endpoint "
            "references; identical timestamps establish neither direction nor physical travel (ADR-13)."
        )
    else:
        note = (
            "Geodesic separation between network endpoint references only; "
            "does NOT establish customer physical location or physical travel (ADR-13)."
        )

    geodesic = geodesic_distance_meters(o_coord, d_coord)
    return NetworkEndpointSeparation(
        origin_endpoint_label=o_lbl,
        destination_endpoint_label=d_lbl,
        origin_source=o_src,
        origin_event_id=o_eid,
        destination_source=d_src,
        destination_event_id=d_eid,
        temporal_relation=temporal_relation,
        geodesic=geodesic,
        establishes_physical_travel=False,
        interpretation_note=note,
    )


def assess_physical_travel_pair(
    earlier: ObservationRecord,
    later: ObservationRecord,
    *,
    expected_tenant_id: str | None = None,
    expected_subject_ref: str | None = None,
    expected_trace_id: str | None = None,
    allow_cross_trace: bool = False,
) -> PhysicalTravelAssessment:
    """Evaluate two observations strictly under owner-accepted ADR-13 and tenant/trace isolation.

    Never relaxes ADR-13 thresholds and never links observations across tenants or unrelated traces:
    - Identical ``tenant_id`` (matching ``expected_tenant_id`` when given).
    - Identical ``trace_id`` (matching ``expected_trace_id`` when given) unless ``allow_cross_trace=True``
      under an explicitly authorized subject-level mobility scope.
    - Both records must be ``physical.estimate`` with ``physical_position_established=True``.
    - Same ``subject_ref`` (matching ``expected_subject_ref`` when given) and same non-null
      ``observed_device_ref``.
    - Strict chronological ordering ``earlier.occurred_at < later.occurred_at`` and valid
      observation timing ``occurred_at <= received_at <= available_at``.
    - Explicit ``precision_meters`` and ``confidence >= 0.80`` on both observations.
    - Conservative non-overlapping separation satisfying BOTH the ADR-13 haversine bound
      (``haversine * 0.995 >= p1 + p2 + 100.0``) AND WGS 84 geodesic separation
      (``geodesic >= p1 + p2 + 100.0``).
    """
    reasons: list[str] = []

    if earlier.tenant_id != later.tenant_id:
        reasons.append("TENANT_MISMATCH")
    if expected_tenant_id is not None and (
        earlier.tenant_id != expected_tenant_id or later.tenant_id != expected_tenant_id
    ):
        reasons.append("UNEXPECTED_TENANT")

    if not allow_cross_trace and earlier.trace_id != later.trace_id:
        reasons.append("TRACE_MISMATCH")
    if expected_trace_id is not None and (
        earlier.trace_id != expected_trace_id or later.trace_id != expected_trace_id
    ):
        reasons.append("UNEXPECTED_TRACE")

    if not (
        earlier.occurred_at <= earlier.received_at <= earlier.available_at
        and later.occurred_at <= later.received_at <= later.available_at
    ):
        reasons.append("INVALID_OBSERVATION_TIMING")

    if earlier.event_type != "physical.estimate" or later.event_type != "physical.estimate":
        reasons.append("NON_PHYSICAL_OBSERVATION_TYPE")
    if not earlier.physical_position_established or not later.physical_position_established:
        reasons.append("PHYSICAL_POSITION_NOT_ESTABLISHED")

    has_coords = (
        earlier.longitude is not None
        and earlier.latitude is not None
        and later.longitude is not None
        and later.latitude is not None
    )
    if not has_coords:
        reasons.append("MISSING_COORDINATES")

    if earlier.subject_ref != later.subject_ref:
        reasons.append("SUBJECT_MISMATCH")
    if expected_subject_ref is not None and (
        earlier.subject_ref != expected_subject_ref or later.subject_ref != expected_subject_ref
    ):
        reasons.append("UNEXPECTED_SUBJECT")

    if (
        earlier.observed_device_ref is None
        or later.observed_device_ref is None
        or earlier.observed_device_ref != later.observed_device_ref
    ):
        reasons.append("DEVICE_ATTRIBUTION_MISSING_OR_MISMATCHED")

    elapsed = (later.occurred_at - earlier.occurred_at).total_seconds()
    if elapsed <= 0.0:
        reasons.append("NON_STRICT_CHRONOLOGICAL_ORDER")

    if earlier.precision_meters is None or later.precision_meters is None:
        reasons.append("MISSING_PRECISION_METERS")

    if (
        earlier.confidence is None
        or later.confidence is None
        or earlier.confidence < MIN_PHYSICAL_TRAVEL_CONFIDENCE
        or later.confidence < MIN_PHYSICAL_TRAVEL_CONFIDENCE
    ):
        reasons.append("INSUFFICIENT_OR_MISSING_CONFIDENCE")

    geodesic_m: float | None = None
    conservative_hav_m: float | None = None
    if has_coords:
        c1 = Wgs84Coordinate(latitude=earlier.latitude, longitude=earlier.longitude)  # type: ignore[arg-type]
        c2 = Wgs84Coordinate(latitude=later.latitude, longitude=later.longitude)  # type: ignore[arg-type]
        geodesic_m = geodesic_distance_meters(c1, c2).distance_meters
        conservative_hav_m = (
            haversine_distance_meters(c1, c2) * SPHERE_TO_ELLIPSOID_CONSERVATIVE_FACTOR
        )

    combined_unc: float | None = None
    min_req_sep: float | None = None
    net_sep: float | None = None
    if earlier.precision_meters is not None and later.precision_meters is not None:
        combined_unc = earlier.precision_meters + later.precision_meters
        min_req_sep = combined_unc + MIN_PHYSICAL_TRAVEL_SEPARATION_METERS
        if geodesic_m is not None and conservative_hav_m is not None:
            effective_dist = min(geodesic_m, conservative_hav_m)
            net_sep = max(0.0, effective_dist - combined_unc)
            if effective_dist < min_req_sep:
                reasons.append("OVERLAPPING_UNCERTAINTY_OR_JITTER_MARGIN")

    if reasons:
        return PhysicalTravelAssessment(
            earlier_event_id=earlier.event_id,
            later_event_id=later.event_id,
            earlier_source=earlier.source,
            later_source=later.source,
            physical_travel_status="unestablished",
            geodesic_distance_meters=geodesic_m,
            conservative_haversine_meters=conservative_hav_m,
            combined_uncertainty_meters=combined_unc,
            minimum_required_separation_meters=min_req_sep,
            conservative_net_separation_meters=net_sep,
            elapsed_seconds=elapsed,
            implied_minimum_speed_mps=None,
            suppression_reasons=tuple(dict.fromkeys(reasons)),
        )

    assert net_sep is not None and elapsed > 0.0
    return PhysicalTravelAssessment(
        earlier_event_id=earlier.event_id,
        later_event_id=later.event_id,
        earlier_source=earlier.source,
        later_source=later.source,
        physical_travel_status="observed_physical",
        geodesic_distance_meters=geodesic_m,
        conservative_haversine_meters=conservative_hav_m,
        combined_uncertainty_meters=combined_unc,
        minimum_required_separation_meters=min_req_sep,
        conservative_net_separation_meters=net_sep,
        elapsed_seconds=elapsed,
        implied_minimum_speed_mps=net_sep / elapsed,
        suppression_reasons=(),
    )
