"""Phase 05 permanent automated tests — Real geographical context (Acceptance Test T02).

Covers:
A. Coordinate validation, axis order, explicit missing coordinates, (0, 0), CRS round trips.
B. WGS 84 ellipsoidal geodesic distances, independent benchmarks, symmetry, anti-meridian.
C. Bounded deterministic road routing (real OSM Münster-Dortmund corridor + edge cases).
D. Geographical uncertainty, ADR-13 preservation, GF-017 non-fabrication & point-in-time datasets.
E. Licensed dataset provenance, checksum tampering rejection, malformed features & rollback.
F. Mandatory live PostGIS storage, spatial indexes, SRIDs, migrations, RLS & read-only grants.
G. Offline geographical viewer HTTP/CSP/zero-external-asset & broken-route/missing-point checks.
H. Bounded resource limits, determinism and static boundary guards.
"""

from __future__ import annotations

import ast
import copy
import json
import math
import os
import re
import secrets
import shutil
import socket
import subprocess
import threading
import time
import zipfile
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
import requests
import uvicorn
from alembic import command
from alembic.config import Config
from pydantic import ValidationError
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError, OperationalError, ProgrammingError

from geofintrust.contracts import IngestionContext, ObservationRecord
from geofintrust.geography import (
    DEFAULT_ROUTING_PROFILE,
    PHASE05_CORRIDOR_BBOX,
    STRICT_OFFLINE_CSP,
    BoundingBox,
    DatasetVersionConflictError,
    GeographicAssessmentScope,
    GeographyAdminRepository,
    GeographyImportError,
    GeographyReadRepository,
    GeographyService,
    ProvenanceError,
    RoadEdgeRecord,
    RoadGraph,
    RoadNodeRecord,
    Wgs84Coordinate,
    assess_physical_travel_pair,
    create_geography_app,
    from_geojson_position,
    geodesic_distance_meters,
    is_likely_swapped_for_bbox,
    load_and_verify_manifest,
    load_verified_bundle,
    parse_lat_lon_pair,
    render_standalone_offline_html,
    to_geojson_position,
    to_postgis_wkt_point,
    utm32n_to_wgs84,
    wgs84_to_utm32n,
)
from geofintrust.geography.importers import import_nrw_dvg2_boundaries
from geofintrust.geography.provenance import compute_bundle_digest, compute_file_sha256
from geofintrust.storage import (
    ReaderRepository,
    StorageRepository,
    TenantContextAuthority,
    apply_role_grants,
    provision_scoped_roles,
)

ROOT = Path(__file__).resolve().parents[1]
BUNDLE_DIR = ROOT / "data" / "reference" / "phase05_muenster_dortmund"
SLICE_FIXTURE_PATH = ROOT / "tests" / "fixtures" / "phase04_vertical_slice.json"
V1_FIXTURE_PATH = ROOT / "tests" / "fixtures" / "v1_login_transfer.json"
POSTGIS_IMAGE = (
    "docker.io/postgis/postgis@"
    "sha256:c4c424f996dad4a871e94ec161c8cebe9721e7654d5cef36a3d2b0b94be5d30a"
)

# Independent GeoNames WGS 84 reference coordinates (CC BY 4.0)
MUENSTER_REF = Wgs84Coordinate(latitude=51.96236, longitude=7.62571)
DORTMUND_REF = Wgs84Coordinate(latitude=51.51494, longitude=7.46600)
SINGAPORE_REF = Wgs84Coordinate(latitude=1.28967, longitude=103.85007)

# Independent published WGS 84 benchmark (Vincenty 1975 Table 1: Flinders Peak <-> Buninyong = 54972.271 m)
FLINDERS_PEAK = Wgs84Coordinate(latitude=-37.9510334167, longitude=144.4248678889)
BUNINYONG = Wgs84Coordinate(latitude=-37.6528211389, longitude=143.9264955278)
VINCENTY_BENCHMARK_METERS = 54_972.271


def _free_loopback_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _pg_url(user: str, password: str, port: int, db: str) -> str:
    return f"postgresql+psycopg://{user}:{password}@127.0.0.1:{port}/{db}"


def _run_alembic(admin_url: str, action: str, revision: str) -> None:
    old_env = os.environ.get("GFT_DATABASE_URL")
    os.environ["GFT_DATABASE_URL"] = admin_url
    try:
        cfg = Config(str(ROOT / "alembic.ini"))
        cfg.set_main_option("script_location", str(ROOT / "migrations"))
        cfg.set_main_option("sqlalchemy.url", admin_url)
        if action == "upgrade":
            command.upgrade(cfg, revision)
        elif action == "downgrade":
            command.downgrade(cfg, revision)
        else:
            raise ValueError(f"Unsupported alembic action: {action}")
    finally:
        if old_env is None:
            os.environ.pop("GFT_DATABASE_URL", None)
        else:
            os.environ["GFT_DATABASE_URL"] = old_env


def _require_live_db() -> bool:
    return os.environ.get("GFT_REQUIRE_LIVE_DB", "").strip().lower() in ("1", "true", "yes")


def _start_loopback_server(app) -> tuple[str, uvicorn.Server, threading.Thread]:
    port = _free_loopback_port()
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 15.0
    while not server.started and time.monotonic() < deadline:
        time.sleep(0.05)
    assert server.started, "Loopback geography server did not start in time"
    return f"http://127.0.0.1:{port}", server, thread


def _stop_loopback_server(server: uvicorn.Server, thread: threading.Thread) -> None:
    server.should_exit = True
    thread.join(timeout=10.0)


@pytest.fixture(scope="module")
def verified_bundle():
    return load_verified_bundle(BUNDLE_DIR)


@pytest.fixture(scope="module")
def geo_service(verified_bundle) -> GeographyService:
    return GeographyService(bundles=(verified_bundle,))


@pytest.fixture(scope="module")
def pg_geo_cluster() -> Iterator[dict]:
    """Launch an ephemeral loopback PostGIS 17/3.7 container using the approved pinned digest."""
    if not shutil.which("docker"):
        if _require_live_db():
            pytest.fail("GFT_REQUIRE_LIVE_DB=1 requires Docker CLI for mandatory live PostGIS tests")
        pytest.skip("Docker CLI unavailable (set GFT_REQUIRE_LIVE_DB=1 for strict acceptance mode)")

    port = _free_loopback_port()
    admin_pw = secrets.token_hex(16)
    role_pws = {
        "gft_ingest_role": secrets.token_hex(16),
        "gft_reader_role": secrets.token_hex(16),
        "gft_config_role": secrets.token_hex(16),
        "gft_eval_role": secrets.token_hex(16),
    }
    db_name = "gft_phase05_geo"
    admin_user = "gft_migrator"

    run = subprocess.run(
        [
            "docker", "run", "-d", "--rm",
            "-p", f"127.0.0.1:{port}:5432",
            "-e", f"POSTGRES_DB={db_name}",
            "-e", f"POSTGRES_USER={admin_user}",
            "-e", f"POSTGRES_PASSWORD={admin_pw}",
            POSTGIS_IMAGE,
        ],
        capture_output=True, text=True, timeout=60, check=False,
    )
    if run.returncode != 0 or not run.stdout.strip():
        pytest.fail(f"PostGIS container startup failed (exit={run.returncode})")
    cid = run.stdout.strip()

    try:
        admin_url = _pg_url(admin_user, admin_pw, port, db_name)
        admin_engine = create_engine(admin_url, pool_pre_ping=True)
        ready = False
        for _ in range(80):
            try:
                with admin_engine.connect() as conn:
                    if conn.execute(text("SELECT 1")).scalar_one() == 1:
                        ready = True
                        break
            except OperationalError:
                time.sleep(0.5)
        if not ready:
            pytest.fail("Ephemeral PostGIS container did not become ready in time")

        provision_scoped_roles(admin_engine, role_pws)
        _run_alembic(admin_url, "upgrade", "head")
        apply_role_grants(admin_engine)

        engines = {
            "admin": admin_engine,
            "ingest": create_engine(_pg_url("gft_ingest_role", role_pws["gft_ingest_role"], port, db_name)),
            "reader": create_engine(_pg_url("gft_reader_role", role_pws["gft_reader_role"], port, db_name)),
            "config": create_engine(_pg_url("gft_config_role", role_pws["gft_config_role"], port, db_name)),
            "eval": create_engine(_pg_url("gft_eval_role", role_pws["gft_eval_role"], port, db_name)),
        }
        try:
            yield {
                "cid": cid,
                "port": port,
                "db_name": db_name,
                "admin_user": admin_user,
                "admin_pw": admin_pw,
                "admin_url": admin_url,
                "role_pws": role_pws,
                "engines": engines,
            }
        finally:
            for eng in engines.values():
                eng.dispose()
    finally:
        subprocess.run(["docker", "rm", "-f", cid], capture_output=True, timeout=30, check=False)


def _reset_geo_tables(admin_engine: Engine) -> None:
    with admin_engine.begin() as conn:
        conn.execute(text("TRUNCATE geography.dataset_versions RESTART IDENTITY CASCADE"))


# ===========================================================================
# A. Coordinate validation, axis order, missingness, (0, 0), CRS round trips
# ===========================================================================


def test_a_coordinate_validation_axis_order_missing_zero_and_crs_roundtrip(
    geo_service: GeographyService,
) -> None:
    # Valid Münster and Dortmund coordinates + explicit axis-order boundaries
    assert PHASE05_CORRIDOR_BBOX.contains(MUENSTER_REF)
    assert PHASE05_CORRIDOR_BBOX.contains(DORTMUND_REF)
    assert to_geojson_position(MUENSTER_REF) == (7.62571, 51.96236)
    assert from_geojson_position([7.62571, 51.96236]) == MUENSTER_REF
    assert to_postgis_wkt_point(MUENSTER_REF) == "SRID=4326;POINT(7.62571000 51.96236000)"

    # Swapped coordinates that remain numerically valid WGS 84 are flagged out_of_coverage & likely swapped
    swapped_ms = Wgs84Coordinate(latitude=7.62571, longitude=51.96236)
    assert not PHASE05_CORRIDOR_BBOX.contains(swapped_ms)
    assert is_likely_swapped_for_bbox(swapped_ms, PHASE05_CORRIDOR_BBOX)
    lookup_swapped = geo_service.lookup_coordinate(swapped_ms)
    assert not lookup_swapped.within_corridor_coverage
    assert lookup_swapped.likely_swapped_axes is True
    assert lookup_swapped.municipality_name is None

    # Invalid coordinate ranges, non-finite values, booleans and malformed pairs rejected
    for bad_lat, bad_lon in [
        (90.0001, 7.62),
        (-90.0001, 7.62),
        (51.96, 180.0001),
        (51.96, -180.0001),
        (math.nan, 7.62),
        (51.96, math.inf),
        (51.96, -math.inf),
        (True, 7.62),
        (51.96, False),
        ("51.96", 7.62),
    ]:
        with pytest.raises((ValidationError, ValueError)):
            Wgs84Coordinate(latitude=bad_lat, longitude=bad_lon)  # type: ignore[arg-type]

    for bad_pos in ([7.62], [7.62, 51.96, 0.0], "7.62,51.96", [math.nan, 51.96]):
        with pytest.raises((ValueError, TypeError)):
            from_geojson_position(bad_pos)

    # Partial coordinate pairs rejected; absent pairs stay explicitly missing (never (0, 0))
    with pytest.raises(ValueError, match="Partial"):
        parse_lat_lon_pair(latitude=51.96, longitude=None)
    with pytest.raises(ValueError, match="Partial"):
        parse_lat_lon_pair(latitude=None, longitude=7.62)

    missing_opt = parse_lat_lon_pair(latitude=None, longitude=None, missing_reason="gps_absent")
    assert missing_opt.status == "missing"
    assert missing_opt.coordinate is None
    assert missing_opt.missing_reason == "gps_absent"
    missing_lookup = geo_service.lookup_coordinate(missing_opt)
    assert missing_lookup.coordinate_status == "missing"
    assert missing_lookup.coordinate is None
    assert missing_lookup.municipality_name is None

    # Explicit valid (0.0, 0.0) coordinate is preserved cleanly
    origin_zero = parse_lat_lon_pair(latitude=0.0, longitude=0.0)
    assert origin_zero.status == "present"
    assert origin_zero.coordinate == Wgs84Coordinate(latitude=0.0, longitude=0.0)

    # EPSG:4326 <-> EPSG:25832 (ETRS89 / UTM 32N) round-trip accuracy < 1 mm across Münster & Dortmund
    for pt in (MUENSTER_REF, DORTMUND_REF, Wgs84Coordinate(latitude=51.75, longitude=7.55)):
        utm = wgs84_to_utm32n(pt)
        back = utm32n_to_wgs84(utm)
        err_m = geodesic_distance_meters(pt, back).distance_meters
        assert err_m < 0.001, f"CRS round-trip error {err_m} m exceeds 1 mm"


# ===========================================================================
# B. Geodesic calculations (independent benchmarks, symmetry, anti-meridian)
# ===========================================================================


def test_b_geodesic_calculations_independent_benchmarks_symmetry_and_antimeridian() -> None:
    # 1. Independent Vincenty 1975 Table 1 published WGS 84 benchmark (tolerance ±0.01 m)
    bench = geodesic_distance_meters(FLINDERS_PEAK, BUNINYONG)
    assert bench.method == "wgs84_vincenty_ellipsoid"
    assert bench.units == "meters"
    assert abs(bench.distance_meters - VINCENTY_BENCHMARK_METERS) <= 0.01

    # 2. Münster <-> Dortmund (~50.985 km) and symmetry
    ms_do = geodesic_distance_meters(MUENSTER_REF, DORTMUND_REF)
    do_ms = geodesic_distance_meters(DORTMUND_REF, MUENSTER_REF)
    assert ms_do.distance_meters == do_ms.distance_meters
    assert 50_950.0 <= ms_do.distance_meters <= 51_020.0

    # 3. Münster <-> Singapore (~10,322 km) and symmetry
    ms_sg = geodesic_distance_meters(MUENSTER_REF, SINGAPORE_REF)
    sg_ms = geodesic_distance_meters(SINGAPORE_REF, MUENSTER_REF)
    assert ms_sg.distance_meters == sg_ms.distance_meters
    assert 10_315_000.0 <= ms_sg.distance_meters <= 10_330_000.0

    # 4. Identical points == exact 0.0 m
    same = geodesic_distance_meters(MUENSTER_REF, MUENSTER_REF)
    assert same.distance_meters == 0.0
    assert same.method == "identical_point"

    # 5. Short distance (~111 m for 0.001° latitude at 51.96°N on WGS 84 ellipsoid ≈ 111.27 m)
    north_step = Wgs84Coordinate(latitude=51.96336, longitude=7.62571)
    short_d = geodesic_distance_meters(MUENSTER_REF, north_step).distance_meters
    assert 111.0 <= short_d <= 111.6

    # 6. Anti-meridian crossing (1.0° along equator = ~111,319.49 m, NEVER ~39,963 km!)
    am_west = Wgs84Coordinate(latitude=0.0, longitude=179.5)
    am_east = Wgs84Coordinate(latitude=0.0, longitude=-179.5)
    am_d = geodesic_distance_meters(am_west, am_east)
    assert abs(am_d.distance_meters - 111_319.491) <= 0.1
    assert am_d.distance_meters == geodesic_distance_meters(am_east, am_west).distance_meters

    # 7. Confirm Web Mercator planar distance severely distorts NRW ground distances (>50% error)
    def _web_mercator_xy(c: Wgs84Coordinate) -> tuple[float, float]:
        r = 6_378_137.0
        x = r * math.radians(c.longitude)
        y = r * math.log(math.tan(math.pi / 4.0 + math.radians(c.latitude) / 2.0))
        return x, y

    x1, y1 = _web_mercator_xy(MUENSTER_REF)
    x2, y2 = _web_mercator_xy(DORTMUND_REF)
    mercator_planar = math.hypot(x2 - x1, y2 - y1)
    assert mercator_planar > ms_do.distance_meters * 1.50  # Proves Mercator is unsuitable


# ===========================================================================
# C. Road routing (real OSM Münster-Dortmund + synthetic edge-case graphs)
# ===========================================================================


def test_c_real_osm_urban_and_intercity_routing_and_failures(
    geo_service: GeographyService,
) -> None:
    places = geo_service.list_public_places()
    ms_hbf = next(p for p in places if p.municipality == "Münster" and "Hauptbahnhof" in p.name)
    ms_uni = next(p for p in places if p.name == "Universität Münster")
    do_hbf = next(p for p in places if p.name == "Dortmund Hbf")
    do_tu = next(p for p in places if p.name == "Technische Universität Dortmund")
    dtm = next(p for p in places if p.iata_code == "DTM")

    # Intercity Münster Hbf <-> Dortmund Hbf
    r_ms_do = geo_service.route(ms_hbf.coordinate, do_hbf.coordinate)
    r_do_ms = geo_service.route(do_hbf.coordinate, ms_hbf.coordinate)
    geod_ms_do = geodesic_distance_meters(ms_hbf.coordinate, do_hbf.coordinate).distance_meters

    assert r_ms_do.status == "connected"
    assert r_do_ms.status == "connected"
    assert r_ms_do.road_distance_meters is not None
    assert r_do_ms.road_distance_meters is not None
    assert geod_ms_do < r_ms_do.road_distance_meters < 80_000.0
    assert geod_ms_do < r_do_ms.road_distance_meters < 80_000.0

    # Exact path length aggregation against stored edges
    graph = geo_service.get_road_graph()
    summed = round(
        sum(graph.get_edge(eid).length_meters for eid in r_ms_do.path_edge_ids),  # type: ignore[union-attr]
        3,
    )
    assert r_ms_do.road_distance_meters == summed

    # Deterministic repeated routing produces byte-identical JSON
    r_repeat = geo_service.route(ms_hbf.coordinate, do_hbf.coordinate)
    assert r_ms_do.model_dump_json() == r_repeat.model_dump_json()

    # Valid urban routes within Münster and Dortmund
    r_ms_urban = geo_service.route(ms_hbf.coordinate, ms_uni.coordinate)
    r_do_urban = geo_service.route(do_hbf.coordinate, do_tu.coordinate)
    r_do_dtm = geo_service.route(do_hbf.coordinate, dtm.coordinate)
    assert r_ms_urban.status == "connected" and 1_000.0 < r_ms_urban.road_distance_meters < 8_000.0  # type: ignore[operator]
    assert r_do_urban.status == "connected" and 3_000.0 < r_do_urban.road_distance_meters < 12_000.0  # type: ignore[operator]
    assert r_do_dtm.status == "connected" and 8_000.0 < r_do_dtm.road_distance_meters < 20_000.0  # type: ignore[operator]

    # Same origin and destination -> explicit same_point (0.0 m)
    r_same = geo_service.route(ms_hbf.coordinate, ms_hbf.coordinate)
    assert r_same.status == "same_point"
    assert r_same.road_distance_meters == 0.0
    assert r_same.estimated_duration_seconds == 0.0

    # Missing endpoints
    assert geo_service.route(None, do_hbf.coordinate).status == "missing_origin"
    assert geo_service.route(ms_hbf.coordinate, None).status == "missing_destination"
    assert geo_service.route(None, None).status == "missing_endpoints"

    # Invalid coordinates via route_raw
    assert (
        graph.route_raw(
            origin_latitude=math.nan,
            origin_longitude=7.62,
            destination_latitude=51.51,
            destination_longitude=7.46,
        ).status
        == "invalid_coordinates"
    )
    assert (
        graph.route_raw(
            origin_latitude=51.96,
            origin_longitude=None,
            destination_latitude=51.51,
            destination_longitude=7.46,
        ).status
        == "invalid_coordinates"
    )

    # Out of coverage (Singapore + swapped Münster) with separately labelled geodesic fallback
    r_sg = geo_service.route(ms_hbf.coordinate, SINGAPORE_REF, include_geodesic_fallback=True)
    assert r_sg.status == "out_of_coverage"
    assert r_sg.road_distance_meters is None
    assert r_sg.estimated_duration_seconds is None
    assert r_sg.path_edge_ids == ()
    assert r_sg.geodesic_fallback_reference is not None
    assert r_sg.geodesic_fallback_reference.distance_meters > 10_000_000.0
    assert r_sg.geodesic_fallback_note is not None and "NOT a drivable road route" in r_sg.geodesic_fallback_note

    r_swapped = geo_service.route(
        Wgs84Coordinate(latitude=7.62571, longitude=51.96236),
        do_hbf.coordinate,
    )
    assert r_swapped.status == "out_of_coverage"
    assert "swapped" in (r_swapped.failure_reason or "").lower()

    # Excessive graph-snapping distance rejected explicitly
    r_snap = geo_service.route(ms_hbf.coordinate, do_hbf.coordinate, max_snap_distance_meters=10.0)
    assert r_snap.status == "snap_distance_exceeded"
    assert r_snap.road_distance_meters is None

    # Bounded search limit enforced
    r_limit = geo_service.route(ms_hbf.coordinate, do_hbf.coordinate, max_visited_nodes=5)
    assert r_limit.status == "search_limit_exceeded"
    assert r_limit.road_distance_meters is None
    assert r_limit.visited_node_count == 5


def test_c_synthetic_oneway_disconnected_and_equal_cost_determinism() -> None:
    """Verify directional one-way unreachability, disconnected components, and equal-cost tie-breaking."""
    bbox = BoundingBox(min_longitude=7.50, min_latitude=51.90, max_longitude=7.70, max_latitude=52.00)
    n_a = RoadNodeRecord(node_id="N-A", source_node_id="1", coordinate=Wgs84Coordinate(latitude=51.950, longitude=7.600))
    n_b = RoadNodeRecord(node_id="N-B", source_node_id="2", coordinate=Wgs84Coordinate(latitude=51.955, longitude=7.605))
    n_c = RoadNodeRecord(node_id="N-C", source_node_id="3", coordinate=Wgs84Coordinate(latitude=51.945, longitude=7.605))
    n_d = RoadNodeRecord(node_id="N-D", source_node_id="4", coordinate=Wgs84Coordinate(latitude=51.950, longitude=7.610))
    n_iso = RoadNodeRecord(node_id="N-ISO", source_node_id="5", coordinate=Wgs84Coordinate(latitude=51.980, longitude=7.650))

    # Diamond A -> {B, C} -> D of strictly equal cost (1000.0 m each) and strictly one-way!
    edges = [
        RoadEdgeRecord(
            edge_id="E-AC", source_way_ids=("10",), from_node_id="N-A", to_node_id="N-C",
            road_class="secondary", is_oneway=True, maxspeed_kph=50.0,
            length_meters=500.0, estimated_duration_seconds=36.0,
            geometry_lon_lat=(n_a.coordinate.to_geojson_position(), n_c.coordinate.to_geojson_position()),
        ),
        RoadEdgeRecord(
            edge_id="E-CD", source_way_ids=("11",), from_node_id="N-C", to_node_id="N-D",
            road_class="secondary", is_oneway=True, maxspeed_kph=50.0,
            length_meters=500.0, estimated_duration_seconds=36.0,
            geometry_lon_lat=(n_c.coordinate.to_geojson_position(), n_d.coordinate.to_geojson_position()),
        ),
        RoadEdgeRecord(
            edge_id="E-AB", source_way_ids=("12",), from_node_id="N-A", to_node_id="N-B",
            road_class="secondary", is_oneway=True, maxspeed_kph=50.0,
            length_meters=500.0, estimated_duration_seconds=36.0,
            geometry_lon_lat=(n_a.coordinate.to_geojson_position(), n_b.coordinate.to_geojson_position()),
        ),
        RoadEdgeRecord(
            edge_id="E-BD", source_way_ids=("13",), from_node_id="N-B", to_node_id="N-D",
            road_class="secondary", is_oneway=True, maxspeed_kph=50.0,
            length_meters=500.0, estimated_duration_seconds=36.0,
            geometry_lon_lat=(n_b.coordinate.to_geojson_position(), n_d.coordinate.to_geojson_position()),
        ),
    ]

    g1 = RoadGraph(dataset_version_id="SYN-GRAPH@1", coverage_bbox=bbox, nodes=(n_a, n_b, n_c, n_d, n_iso), edges=edges)
    g2 = RoadGraph(dataset_version_id="SYN-GRAPH@1", coverage_bbox=bbox, nodes=(n_iso, n_d, n_c, n_b, n_a), edges=list(reversed(edges)))

    # Equal-cost alternative chooses deterministic lexicographic winner regardless of insertion order
    fwd1 = g1.route(n_a.coordinate, n_d.coordinate)
    fwd2 = g2.route(n_a.coordinate, n_d.coordinate)
    assert fwd1.status == "connected"
    assert fwd1.road_distance_meters == 1000.0
    assert fwd1.path_edge_ids == ("E-AB", "E-BD")
    assert fwd1.path_edge_ids == fwd2.path_edge_ids

    # Reverse against one-way edges -> unreachable (NEVER connected or 0.0 m!)
    rev = g1.route(n_d.coordinate, n_a.coordinate, include_geodesic_fallback=True)
    assert rev.status == "unreachable"
    assert rev.road_distance_meters is None
    assert rev.path_edge_ids == ()
    assert rev.geodesic_fallback_reference is not None

    # Disconnected component -> explicit disconnected status
    disc = g1.route(n_a.coordinate, n_iso.coordinate, include_geodesic_fallback=True)
    assert disc.status == "disconnected"
    assert disc.road_distance_meters is None
    assert disc.path_edge_ids == ()
    assert disc.geodesic_fallback_reference is not None


# ===========================================================================
# D. Geographical uncertainty, ADR-13 preservation, GF-017 & point-in-time
# ===========================================================================


def _make_obs(
    *,
    event_id: str,
    event_type: str = "physical.estimate",
    occurred_at: datetime,
    subject_ref: str = "S-017",
    device_ref: str | None = "D-7",
    lat: float | None = 51.9607,
    lon: float | None = 7.6261,
    precision_meters: float | None = 25.0,
    confidence: float | None = 0.95,
    physical_established: bool = True,
    endpoint_label: str | None = None,
    proxy_signal: str = "none",
) -> ObservationRecord:
    return ObservationRecord(
        tenant_id="DEMO",
        source="demo-edge",
        event_id=event_id,
        event_type=event_type,  # type: ignore[arg-type]
        occurred_at=occurred_at,
        received_at=occurred_at + timedelta(seconds=1),
        available_at=occurred_at + timedelta(seconds=1),
        trace_id="GF-017",
        subject_ref=subject_ref,
        observed_device_ref=device_ref,
        endpoint_label=endpoint_label,
        proxy_signal=proxy_signal,  # type: ignore[arg-type]
        latitude=lat,
        longitude=lon,
        precision_meters=precision_meters,
        confidence=confidence,
        physical_position_established=physical_established,
    )


def test_d_adr13_uncertainty_and_gf017_non_fabrication_and_temporality(
    geo_service: GeographyService,
) -> None:
    t0 = datetime(2026, 11, 3, 8, 0, 0, tzinfo=UTC)
    t1 = t0 + timedelta(minutes=60)

    # 1. Overlapping uncertainty regions -> unestablished
    o1 = _make_obs(event_id="EV-U1", occurred_at=t0, lat=51.9607, lon=7.6261, precision_meters=500.0)
    o2 = _make_obs(event_id="EV-U2", occurred_at=t1, lat=51.9640, lon=7.6261, precision_meters=500.0)
    res_overlap = assess_physical_travel_pair(o1, o2)
    assert res_overlap.physical_travel_status == "unestablished"
    assert "OVERLAPPING_UNCERTAINTY_OR_JITTER_MARGIN" in res_overlap.suppression_reasons
    assert res_overlap.implied_minimum_speed_mps is None

    # 2. Coordinate jitter within 100 m anti-jitter margin -> unestablished
    j1 = _make_obs(event_id="EV-J1", occurred_at=t0, lat=51.9607, lon=7.6261, precision_meters=20.0)
    j2 = _make_obs(event_id="EV-J2", occurred_at=t1, lat=51.9615, lon=7.6261, precision_meters=20.0)
    assert assess_physical_travel_pair(j1, j2).physical_travel_status == "unestablished"

    # 3. Identical timestamps -> unestablished
    s1 = _make_obs(event_id="EV-T1", occurred_at=t0, lat=51.9607, lon=7.6261)
    s2 = _make_obs(event_id="EV-T2", occurred_at=t0, lat=51.5136, lon=7.4653)
    res_same_t = assess_physical_travel_pair(s1, s2)
    assert res_same_t.physical_travel_status == "unestablished"
    assert "NON_STRICT_CHRONOLOGICAL_ORDER" in res_same_t.suppression_reasons

    # 4. Missing precision, missing/low confidence (< 0.80), different subject, different/missing device
    assert assess_physical_travel_pair(
        _make_obs(event_id="EV-P1", occurred_at=t0, precision_meters=None),
        _make_obs(event_id="EV-P2", occurred_at=t1, lat=51.5136, lon=7.4653),
    ).physical_travel_status == "unestablished"
    assert assess_physical_travel_pair(
        _make_obs(event_id="EV-C1", occurred_at=t0, confidence=0.79),
        _make_obs(event_id="EV-C2", occurred_at=t1, lat=51.5136, lon=7.4653),
    ).physical_travel_status == "unestablished"
    assert assess_physical_travel_pair(
        _make_obs(event_id="EV-S1", occurred_at=t0, subject_ref="S-017"),
        _make_obs(event_id="EV-S2", occurred_at=t1, subject_ref="S-999", lat=51.5136, lon=7.4653),
    ).physical_travel_status == "unestablished"
    assert assess_physical_travel_pair(
        _make_obs(event_id="EV-D1", occurred_at=t0, device_ref="D-7"),
        _make_obs(event_id="EV-D2", occurred_at=t1, device_ref="D-8", lat=51.5136, lon=7.4653),
    ).physical_travel_status == "unestablished"

    # 5. Non-physical types (network.endpoint, merchant.pos, atm.terminal, processor.event) NEVER establish travel
    for obs_type in ("network.endpoint", "merchant.pos", "atm.terminal", "processor.event"):
        a = _make_obs(
            event_id="EV-NP1",
            event_type=obs_type,
            occurred_at=t0,
            lat=51.9607 if obs_type != "network.endpoint" else None,
            lon=7.6261 if obs_type != "network.endpoint" else None,
            physical_established=(obs_type != "network.endpoint"),
            endpoint_label="Münster",
            proxy_signal="confirmed" if obs_type == "network.endpoint" else "none",
        )
        b = _make_obs(
            event_id="EV-NP2",
            event_type=obs_type,
            occurred_at=t1,
            lat=51.5136 if obs_type != "network.endpoint" else None,
            lon=7.4653 if obs_type != "network.endpoint" else None,
            physical_established=(obs_type != "network.endpoint"),
            endpoint_label="Singapore",
            proxy_signal="possible" if obs_type == "network.endpoint" else "none",
        )
        assert assess_physical_travel_pair(a, b).physical_travel_status == "unestablished"

    # 6. Genuine GF-017 scenario fixture: Münster + Singapore network endpoints -> NO physical travel!
    slice_data = json.loads(SLICE_FIXTURE_PATH.read_text(encoding="utf-8"))
    gf017_obs = [
        ObservationRecord.model_validate(ev)
        for ev in slice_data["case_gf017"]["snapshot_1_events"]
        if ev["event_type"] == "network.endpoint"
    ]
    gf017_as_of = datetime(2026, 11, 3, 8, 7, 0, tzinfo=UTC)

    gf017_scope = GeographicAssessmentScope(
        tenant_id="DEMO", trace_id="GF-017", subject_ref="S-017"
    )

    # Strict historical cutoff before Dec 2026 map acquisition -> explicit historical_reference_unavailable
    strict_ctx = geo_service.assess_observations_context(
        gf017_obs, scope=gf017_scope, as_of=gf017_as_of
    )
    assert strict_ctx.temporality.reference_temporality == "historical_reference_unavailable"
    assert strict_ctx.temporality.historical_existence_unproven is True
    assert strict_ctx.physical_location_status == "unknown"
    assert strict_ctx.physical_travel_status == "unestablished"

    # Explicit retrospective contextualization resolves Singapore & warns historical_existence_unproven=True
    retro_ctx = geo_service.assess_observations_context(
        gf017_obs,
        scope=gf017_scope,
        as_of=gf017_as_of,
        allow_retrospective_reference=True,
    )
    assert retro_ctx.temporality.reference_temporality == "retrospective_modern_extract"
    assert retro_ctx.temporality.historical_existence_unproven is True
    assert retro_ctx.physical_location_status == "unknown"
    assert retro_ctx.physical_travel_status == "unestablished"
    assert retro_ctx.contextual_road_route is None
    assert any(ep.label == "Singapore" for ep in retro_ctx.network_endpoints_resolved)
    assert len(retro_ctx.network_endpoint_separations) == 1
    assert retro_ctx.network_endpoint_separations[0].establishes_physical_travel is False
    assert retro_ctx.network_endpoint_separations[0].geodesic.distance_meters > 10_000_000.0
    assert set(retro_ctx.missing_location_event_ids) == {"EV-102", "EV-103"}

    # 7. Supported Münster -> Dortmund physical pair establishes physical travel + regional road context
    valid_a = _make_obs(event_id="EV-OK1", occurred_at=t0, lat=51.95641, lon=7.63579, precision_meters=25.0, confidence=0.95)
    valid_b = _make_obs(event_id="EV-OK2", occurred_at=t1, lat=51.51789, lon=7.45928, precision_meters=25.0, confidence=0.95)
    ok_ctx = geo_service.assess_observations_context(
        [valid_a, valid_b],
        scope=gf017_scope,
        as_of=datetime(2026, 12, 30, 10, 0, 0, tzinfo=UTC),
    )
    assert ok_ctx.physical_location_status == "observed"
    assert ok_ctx.physical_travel_status == "observed_physical"
    assert ok_ctx.contextual_road_route is not None
    assert ok_ctx.contextual_road_route.status == "connected"
    assert ok_ctx.contextual_road_route.road_distance_meters > 55_000.0  # type: ignore[operator]


# ===========================================================================
# E. Dataset ingestion, provenance verification, tamper & schema rejection
# ===========================================================================


def test_e_bundle_provenance_checksum_tamper_malformed_and_unsupported_crs(tmp_path: Path) -> None:
    # 1. Verified real Phase 05 bundle passes full provenance & checksum verification
    manifest = load_and_verify_manifest(BUNDLE_DIR)
    assert manifest.data_classification == "public_licensed_reference"
    assert manifest.destination_crs == "EPSG:4326"
    licences = {s.licence_id for s in manifest.sources}
    assert licences == {"dl-de/zero-2-0", "ODbL-1.0", "CC-BY-4.0"}
    assert (BUNDLE_DIR / "LICENSES_AND_ATTRIBUTION.txt").is_file()

    # 2. Tampering 1 byte in derived artifact triggers ProvenanceError checksum mismatch
    tampered_dir = tmp_path / "tampered_bundle"
    shutil.copytree(BUNDLE_DIR, tampered_dir)
    places_path = tampered_dir / "public_places.geojson"
    places_path.write_bytes(places_path.read_bytes() + b" ")
    with pytest.raises(ProvenanceError, match="(size mismatch|Checksum mismatch)"):
        load_verified_bundle(tampered_dir)

    # Same-size byte flip -> exact Checksum mismatch
    same_size_dir = tmp_path / "same_size_tamper"
    shutil.copytree(BUNDLE_DIR, same_size_dir)
    net_path = same_size_dir / "network_endpoints.geojson"
    raw_bytes = bytearray(net_path.read_bytes())
    raw_bytes[-2] = ord(" ") if raw_bytes[-2] != ord(" ") else ord("\t")
    net_path.write_bytes(bytes(raw_bytes))
    with pytest.raises(ProvenanceError, match="Checksum mismatch"):
        load_verified_bundle(same_size_dir)

    # 3. Missing manifest rejected
    missing_dir = tmp_path / "no_manifest"
    missing_dir.mkdir()
    with pytest.raises(ProvenanceError, match="Missing or invalid dataset manifest"):
        load_verified_bundle(missing_dir)

    # 4. Unsupported CRS in manifest rejected
    bad_crs_dir = tmp_path / "bad_crs"
    shutil.copytree(BUNDLE_DIR, bad_crs_dir)
    m_raw = json.loads((bad_crs_dir / "manifest.json").read_text(encoding="utf-8"))
    m_raw["destination_crs"] = "EPSG:3857"
    (bad_crs_dir / "manifest.json").write_text(json.dumps(m_raw), encoding="utf-8")
    with pytest.raises(ProvenanceError):
        load_verified_bundle(bad_crs_dir)

    # 5. Unclosed invalid polygon geometry (even with recomputed checksum) rejected by loader
    bad_geom_dir = tmp_path / "bad_geom"
    shutil.copytree(BUNDLE_DIR, bad_geom_dir)
    bnd_path = bad_geom_dir / "admin_boundaries.geojson"
    bnd_json = json.loads(bnd_path.read_text(encoding="utf-8"))
    bnd_json["features"][0]["geometry"]["coordinates"][0][0].pop()  # break ring closure
    bnd_path.write_text(json.dumps(bnd_json), encoding="utf-8")
    m_raw = json.loads((bad_geom_dir / "manifest.json").read_text(encoding="utf-8"))
    for art in m_raw["derived_artifacts"]:
        if art["artifact_id"] == "admin_boundaries":
            art["size_bytes"] = bnd_path.stat().st_size
            art["sha256"] = compute_file_sha256(bnd_path)
    from geofintrust.geography.provenance import DerivedArtifactRecord

    arts = tuple(DerivedArtifactRecord.model_validate(a) for a in m_raw["derived_artifacts"])
    m_raw["derived_bundle_sha256"] = compute_bundle_digest(arts)
    (bad_geom_dir / "manifest.json").write_text(json.dumps(m_raw), encoding="utf-8")
    with pytest.raises(GeographyImportError, match="Unclosed or degenerate"):
        load_verified_bundle(bad_geom_dir)


# ===========================================================================
# F. Mandatory live PostGIS storage, spatial indexes, migrations & RBAC/RLS
# ===========================================================================


def test_f_live_postgis_import_idempotency_rollback_versions_spatial_and_cross_checks(
    pg_geo_cluster: dict,
    verified_bundle,
) -> None:
    admin_eng: Engine = pg_geo_cluster["engines"]["admin"]
    reader_eng: Engine = pg_geo_cluster["engines"]["reader"]
    ingest_eng: Engine = pg_geo_cluster["engines"]["ingest"]
    config_eng: Engine = pg_geo_cluster["engines"]["config"]
    eval_eng: Engine = pg_geo_cluster["engines"]["eval"]
    _reset_geo_tables(admin_eng)

    # Use an explicitly controlled trusted clock derived from v1 availability so this
    # historical isolation test remains deterministic regardless of execution calendar date (R-04).
    v1_manifest = verified_bundle.manifest
    sim_clock = [v1_manifest.available_at + timedelta(minutes=15)]
    admin_repo = GeographyAdminRepository(admin_eng, clock=lambda: sim_clock[0])
    reader_repo = GeographyReadRepository(reader_eng)

    # 1. Interrupted import rolls back atomically with ZERO partial rows
    def _abort() -> None:
        raise RuntimeError("Simulated mid-import failure")

    with pytest.raises(RuntimeError, match="Simulated mid-import failure"):
        admin_repo.import_bundle(verified_bundle, before_commit_hook=_abort)
    assert reader_repo.list_dataset_versions() == ()

    # 2. First import succeeds, second identical import is idempotent with zero duplicates
    out1 = admin_repo.import_bundle(verified_bundle, activate=True)
    assert out1.status == "imported"
    assert out1.is_active is True
    assert out1.boundaries_count == 15
    assert out1.public_places_count == 38
    assert out1.network_endpoints_count == 7
    assert out1.road_nodes_count == verified_bundle.road_graph.node_count
    assert out1.road_edges_count == verified_bundle.road_graph.edge_count

    out2 = admin_repo.import_bundle(verified_bundle, activate=True)
    assert out2.status == "already_imported"
    assert out2.boundaries_count == 15
    assert out2.road_edges_count == out1.road_edges_count

    # 3. Attempting to overwrite existing dataset_version_id with altered manifest fails
    altered_manifest = verified_bundle.manifest.model_copy(
        update={"axis_order_convention": "mutated_attempt_must_fail"}
    )
    altered_bundle = copy.copy(verified_bundle)
    object.__setattr__(altered_bundle, "manifest", altered_manifest)
    with pytest.raises(DatasetVersionConflictError):
        admin_repo.import_bundle(altered_bundle)

    # 4. Spatial metadata: verify SRID=4326 and GIST spatial indexes across all 5 spatial tables
    meta = reader_repo.verify_spatial_metadata()
    gist_tables = {idx["tablename"] for idx in meta["indexes"] if "USING gist" in idx["indexdef"]}
    assert gist_tables == {
        "administrative_boundaries",
        "public_places",
        "network_endpoint_references",
        "road_nodes",
        "road_edges",
    }
    assert all(col["srid"] == 4326 for col in meta["geometry_columns"])
    assert all(col["srid"] == 4326 for col in meta["geography_columns"])

    # 5. Cross-validate pure-Python WGS 84 Vincenty & UTM 32N transform directly against PostGIS 3.7!
    for label, a, b, tol_m in [
        ("Münster-Dortmund", MUENSTER_REF, DORTMUND_REF, 0.05),
        ("Münster-Singapore", MUENSTER_REF, SINGAPORE_REF, 1.0),
        ("Flinders-Buninyong", FLINDERS_PEAK, BUNINYONG, 0.05),
        ("Anti-meridian", Wgs84Coordinate(latitude=0.0, longitude=179.5), Wgs84Coordinate(latitude=0.0, longitude=-179.5), 0.05),
    ]:
        py_m = geodesic_distance_meters(a, b).distance_meters
        pg_m = reader_repo.postgis_geodesic_distance_meters(a, b)
        assert abs(py_m - pg_m) <= tol_m, f"{label}: Python={py_m} vs PostGIS={pg_m}"

    # ETRS89/UTM 32N -> WGS 84 cross-check against PostGIS ST_Transform (< 0.02 m agreement)
    utm_ms = wgs84_to_utm32n(MUENSTER_REF)
    pg_wgs = reader_repo.postgis_transform_utm32n_to_wgs84(utm_ms)
    py_wgs = utm32n_to_wgs84(utm_ms)
    assert geodesic_distance_meters(py_wgs, pg_wgs).distance_meters < 0.02

    # 6. PostGIS spatial containment, nearest places & PostGIS-backed routing parity
    dv_id = verified_bundle.manifest.dataset_version_id
    assert reader_repo.find_containing_boundary(dv_id, MUENSTER_REF) == ("05515000", "Münster")
    assert reader_repo.find_containing_boundary(dv_id, DORTMUND_REF) == ("05913000", "Dortmund")
    assert reader_repo.find_containing_boundary(dv_id, SINGAPORE_REF) is None

    db_service = GeographyService.from_repository(reader_repo)
    ms_hbf = next(p for p in db_service.list_public_places(municipality="Münster") if "Hauptbahnhof" in p.name)
    do_hbf = next(p for p in db_service.list_public_places(municipality="Dortmund") if p.name == "Dortmund Hbf")

    db_route = db_service.route(ms_hbf.coordinate, do_hbf.coordinate)
    bundle_route = GeographyService(bundles=(verified_bundle,)).route(ms_hbf.coordinate, do_hbf.coordinate)
    assert db_route.status == "connected"
    assert db_route.road_distance_meters == bundle_route.road_distance_meters
    assert db_route.path_edge_ids == bundle_route.path_edge_ids

    # 7. Dataset version isolation & historical reproducibility (import v2 while keeping v1 intact)
    hist_cutoff = sim_clock[0] + timedelta(minutes=30)
    v2_available = hist_cutoff + timedelta(hours=1)
    sim_clock[0] = v2_available + timedelta(minutes=10)
    v2_manifest = v1_manifest.model_copy(
        update={
            "dataset_version": "2026.12.31-r2",
            "dataset_version_id": "GEO-NRW-MS-DO@2026.12.31-r2",
            "available_at": v2_available,
            "effective_from": v2_available,
        }
    )
    v2_bundle = copy.copy(verified_bundle)
    object.__setattr__(v2_bundle, "manifest", v2_manifest)
    out_v2 = admin_repo.import_bundle(v2_bundle, activate=True)
    assert out_v2.status == "imported" and out_v2.is_active is True

    versions = {v.dataset_version_id: v for v in reader_repo.list_dataset_versions()}
    assert versions[dv_id].status == "superseded" and versions[dv_id].is_active is False
    assert versions["GEO-NRW-MS-DO@2026.12.31-r2"].status == "active"

    # Historical as_of query between V1 activation and V2 import resolves v1 even though v2 is active!
    hist_manifest, hist_temp = db_service.resolve_dataset(as_of=hist_cutoff)
    assert hist_manifest is not None and hist_manifest.dataset_version_id == dv_id
    assert hist_temp.reference_temporality == "point_in_time_available"

    # Explicit rollback activation back to v1 preserves both versions cleanly
    sim_clock[0] = sim_clock[0] + timedelta(minutes=5)
    admin_repo.activate_version(dv_id, is_rollback=True)
    assert reader_repo.get_active_manifest().dataset_version_id == dv_id  # type: ignore[union-attr]

    # 8. Least-privilege access control & public-reference vs tenant-specific separation
    # Zero tenant_id columns in geography schema
    with admin_eng.connect() as conn:
        tenant_cols = conn.execute(
            text(
                "SELECT table_name FROM information_schema.columns "
                "WHERE table_schema = 'geography' AND column_name = 'tenant_id'"
            )
        ).fetchall()
        assert tenant_cols == []

    # Application roles CANNOT write to geography.*
    for role_eng in (reader_eng, ingest_eng, eval_eng):
        # Read allowed
        with role_eng.connect() as conn:
            assert int(conn.execute(text("SELECT count(*) FROM geography.public_places")).scalar_one()) >= 38
        # Write denied
        with pytest.raises(ProgrammingError), role_eng.begin() as conn:
            conn.execute(text("DELETE FROM geography.public_places"))

    # gft_config_role denied even SELECT on geography.*
    with pytest.raises(ProgrammingError), config_eng.connect() as conn:
        conn.execute(text("SELECT count(*) FROM geography.public_places"))

    # DB geometry CHECK constraint rejects invalid self-intersecting bowtie polygon
    with pytest.raises(IntegrityError), admin_eng.begin() as conn:
        bowtie = {
            "type": "MultiPolygon",
            "coordinates": [[[[7.5, 51.5], [7.6, 51.6], [7.6, 51.5], [7.5, 51.6], [7.5, 51.5]]]],
        }
        conn.execute(
            text(
                "INSERT INTO geography.administrative_boundaries ("
                "dataset_version_id, boundary_code, name, admin_level, region_role, country_code, "
                "source_dataset, source_feature_id, licence_id, attribution, "
                "centroid_longitude, centroid_latitude, centroid_geog, area_sq_km, geom"
                ") VALUES ("
                ":dv_id, 'BAD-01', 'Bowtie', 'municipality', 'corridor_municipality', 'DE', "
                "'test', 'bad', 'dl-de/zero-2-0', 'test', 7.55, 51.55, "
                "ST_SetSRID(ST_MakePoint(7.55, 51.55), 4326)::geography, 1.0, "
                "ST_SetSRID(ST_GeomFromGeoJSON(:gj), 4326))"
            ),
            {"dv_id": dv_id, "gj": json.dumps(bowtie)},
        )


def test_f_live_populated_migration_0004_to_0005_and_downgrade_preserves_tenant_isolation(
    pg_geo_cluster: dict,
    verified_bundle,
) -> None:
    """Verify populated DB upgrade 0004 -> 0005 and rollback 0005 -> 0004 preserve tenant data & RLS."""
    admin_url = pg_geo_cluster["admin_url"]
    admin_eng: Engine = pg_geo_cluster["engines"]["admin"]
    ingest_eng: Engine = pg_geo_cluster["engines"]["ingest"]
    reader_eng: Engine = pg_geo_cluster["engines"]["reader"]
    v1_fix = json.loads(V1_FIXTURE_PATH.read_text(encoding="utf-8"))

    # Downgrade to 0004 and populate tenant-scoped evidence
    _run_alembic(admin_url, "downgrade", "0004_phase03a_availability")
    apply_role_grants(admin_eng)

    with admin_eng.begin() as conn:
        conn.execute(text("TRUNCATE evidence.observable_events, operations.outbox_events, operations.source_watermarks RESTART IDENTITY CASCADE"))

    t0 = datetime(2026, 11, 3, 8, 6, 0, tzinfo=UTC)
    auth = TenantContextAuthority(clock=lambda: t0)
    writer = StorageRepository(ingest_eng, auth)
    reader = ReaderRepository(reader_eng, auth)
    ingest_demo = auth.issue(tenant_id="DEMO", principal_id="SVC-1", role_scope="ingest", purpose="mig-test")
    reader_demo = auth.issue(tenant_id="DEMO", principal_id="ANALYST-1", role_scope="reader", purpose="mig-test")
    reader_b = auth.issue(tenant_id="TENANT-B", principal_id="ANALYST-2", role_scope="reader", purpose="mig-test")

    assert writer.ingest_and_store(
        v1_fix["transfer_requested"],
        IngestionContext(tenant_id="DEMO", authenticated_source="demo-bank", received_at=t0),
        ingest_demo,
    ).status == "accepted"

    # Upgrade populated DB 0004 -> 0005 (head)
    _run_alembic(admin_url, "upgrade", "head")
    apply_role_grants(admin_eng)

    # Tenant data and cross-tenant RLS stay completely intact
    assert reader.get_event(reader_demo, "demo-bank", "EV-104") is not None
    assert reader.get_event(reader_b, "demo-bank", "EV-104") is None

    # Geography import works cleanly on upgraded populated DB
    admin_repo = GeographyAdminRepository(admin_eng)
    assert admin_repo.import_bundle(verified_bundle, activate=True).status == "imported"

    # Downgrade 0005 -> 0004 removes geography schema while leaving tenant evidence intact
    _run_alembic(admin_url, "downgrade", "0004_phase03a_availability")
    apply_role_grants(admin_eng)
    assert reader.get_event(reader_demo, "demo-bank", "EV-104") is not None
    assert reader.get_event(reader_b, "demo-bank", "EV-104") is None

    # Restore cluster cleanly to head (0005)
    _run_alembic(admin_url, "upgrade", "head")
    apply_role_grants(admin_eng)


# ===========================================================================
# G. Offline map viewer HTTP, CSP, zero external requests & broken states
# ===========================================================================


def test_g_offline_map_viewer_csp_zero_external_assets_and_api_endpoints(
    geo_service: GeographyService,
) -> None:
    app = create_geography_app(geo_service)
    base_url, server, thread = _start_loopback_server(app)
    try:
        # 1. Viewer HTML headers enforce strict offline CSP and zero external doc CDNs
        resp = requests.get(f"{base_url}/v1/geography/viewer", timeout=10)
        assert resp.status_code == 200
        assert resp.headers.get("content-security-policy") == STRICT_OFFLINE_CSP
        html = resp.text
        assert "style=" not in html.lower()
        assert "https://" not in html and "http://" not in html

        # External Swagger/ReDoc disabled
        assert requests.get(f"{base_url}/docs", timeout=5).status_code == 404
        assert requests.get(f"{base_url}/redoc", timeout=5).status_code == 404

        # Read-only boundary: POST rejected with 405
        assert requests.post(f"{base_url}/v1/geography/viewer/data", timeout=5).status_code == 405

        # 2. Local CSS and JS assets contain zero external URLs or remote tile/font/CDN links
        css_resp = requests.get(f"{base_url}/v1/geography/assets/map_viewer.css", timeout=10)
        js_resp = requests.get(f"{base_url}/v1/geography/assets/map_viewer.js", timeout=10)
        assert css_resp.status_code == 200 and js_resp.status_code == 200
        assert "http://" not in css_resp.text and "https://" not in css_resp.text
        assert "@import" not in css_resp.text
        # Only standard W3C SVG namespace URI is permitted in map_viewer.js; zero tile/API URLs
        js_urls = re.findall(r"https?://[^\s'\"`]+", js_resp.text)
        assert js_urls == ["http://www.w3.org/2000/svg"]

        # 3. Local JSON scene verifies all required map features, attribution, broken route & missing locations
        data_resp = requests.get(f"{base_url}/v1/geography/viewer/data", timeout=10)
        assert data_resp.status_code == 200
        scene = data_resp.json()
        assert len(scene["boundaries"]) == 15
        bnd_names = {b["name"] for b in scene["boundaries"]}
        assert "Münster" in bnd_names and "Dortmund" in bnd_names
        assert len(scene["public_places"]) == 38
        assert len(scene["network_endpoints"]) == 7
        assert any(ep["label"] == "Singapore" for ep in scene["network_endpoints"])
        assert len(scene["road_segments"]) > 1000
        attr_joined = " | ".join(scene["attributions"])
        assert "OpenStreetMap" in attr_joined and "ODbL 1.0" in attr_joined
        assert "Geobasis NRW" in attr_joined and "dl-de/zero-2-0" in attr_joined
        assert "GeoNames" in attr_joined and "CC BY 4.0" in attr_joined

        sc_by_id = {s["scenario_id"]: s for s in scene["scenarios"]}
        assert sc_by_id["muenster_dortmund_route"]["route"]["status"] == "connected"
        assert sc_by_id["gf017_network_uncertainty"]["route"]["status"] == "out_of_coverage"
        assert sc_by_id["gf017_network_uncertainty"]["physical_observations"] == []
        assert sc_by_id["gf017_network_uncertainty"]["international_network_links"][0]["establishes_physical_travel"] is False
        assert sc_by_id["missing_and_broken_route"]["route"]["status"] == "missing_destination"
        assert sc_by_id["missing_and_broken_route"]["physical_observations"][0]["coordinate"] is None

        # 4. Geography API distance & route endpoints
        dist_resp = requests.get(
            f"{base_url}/v1/geography/distance",
            params={"origin_lat": 51.96236, "origin_lon": 7.62571, "dest_lat": 51.51494, "dest_lon": 7.46600},
            timeout=10,
        )
        assert dist_resp.status_code == 200
        assert 50_950.0 <= dist_resp.json()["distance_meters"] <= 51_020.0

        bad_dist = requests.get(
            f"{base_url}/v1/geography/distance",
            params={"origin_lat": 99.0, "origin_lon": 7.62, "dest_lat": 51.51, "dest_lon": 7.46},
            timeout=10,
        )
        assert bad_dist.status_code == 400

        broken_route = requests.get(
            f"{base_url}/v1/geography/route",
            params={"origin_lat": 51.95641, "origin_lon": 7.63579},
            timeout=10,
        )
        assert broken_route.status_code == 200
        assert broken_route.json()["status"] == "missing_destination"
        assert broken_route.json()["road_distance_meters"] is None

        # 5. Standalone single-file offline HTML renders cleanly with zero external URLs
        standalone = render_standalone_offline_html(geo_service)
        assert "GeoFinTrust Phase 05" in standalone
        assert "gft-embedded-scene" in standalone
        standalone_urls = set(re.findall(r"https?://[^\s'\"`<>]+", standalone))
        assert standalone_urls == {"http://www.w3.org/2000/svg"}
    finally:
        _stop_loopback_server(server, thread)


# ===========================================================================
# H. Resource usage, determinism & architectural boundary guards
# ===========================================================================


def test_h_geography_package_boundary_guard_and_bounded_determinism(
    verified_bundle,
) -> None:
    """Ensure geography modules never import truth tables, LLMs, MCP or unapproved GIS libs."""
    forbidden_modules = (
        "contracts.truth",
        "truth_store",
        "geopandas",
        "shapely",
        "osmnx",
        "networkx",
        "pyproj",
        "simpy",
        "torch",
        "openai",
        "anthropic",
        "mcp",
    )
    geo_dir = ROOT / "src" / "geofintrust" / "geography"
    for py_file in sorted(geo_dir.glob("*.py")):
        tree = ast.parse(py_file.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    for bad in forbidden_modules:
                        assert bad not in alias.name, f"Forbidden import {alias.name} in {py_file.name}"
            elif isinstance(node, ast.ImportFrom):
                mod = node.module or ""
                for bad in forbidden_modules:
                    assert bad not in mod, f"Forbidden import {mod} in {py_file.name}"

    # Verify bounded counts and deterministic profile
    assert verified_bundle.road_graph.profile == DEFAULT_ROUTING_PROFILE
    assert verified_bundle.road_graph.node_count <= 25_000
    assert verified_bundle.road_graph.edge_count <= 50_000
    assert len(verified_bundle.boundaries) <= 64
    assert len(verified_bundle.public_places) <= 200
    assert len(verified_bundle.network_endpoints) <= 64


def test_e_raw_shapefile_unsupported_crs_rejected(tmp_path: Path) -> None:
    """Unsupported source CRS in NRW DVG2 .prj is rejected before geometry parsing."""
    bad_zip = tmp_path / "bad_crs_dvg2.zip"
    with zipfile.ZipFile(bad_zip, "w") as zf:
        zf.writestr("dvg2gem_nw.prj", 'PROJCS["WGS_84_Pseudo_Mercator",EPSG:3857]')
        zf.writestr("dvg2gem_nw.dbf", b"")
        zf.writestr("dvg2gem_nw.shp", b"")
    with pytest.raises(GeographyImportError, match="Unsupported source CRS"):
        import_nrw_dvg2_boundaries(bad_zip)


def test_f_live_postgis_fresh_migration_0005_downgrade_reupgrade(pg_geo_cluster: dict) -> None:
    """Verify reversible migrations 0004 <-> 0005 <-> 0006 (head) on clean PostGIS DB."""
    admin_url = pg_geo_cluster["admin_url"]
    admin_eng: Engine = pg_geo_cluster["engines"]["admin"]

    _run_alembic(admin_url, "downgrade", "0004_phase03a_availability")
    with admin_eng.connect() as conn:
        exists_after_down = conn.execute(
            text("SELECT 1 FROM information_schema.schemata WHERE schema_name = 'geography'")
        ).scalar_one_or_none()
        assert exists_after_down is None

    _run_alembic(admin_url, "upgrade", "0005_phase05_geography")
    apply_role_grants(admin_eng)
    with admin_eng.connect() as conn:
        tables_0005 = {
            r[0]
            for r in conn.execute(
                text(
                    "SELECT table_name FROM information_schema.tables "
                    "WHERE table_schema = 'geography'"
                )
            ).fetchall()
        }
        assert tables_0005 == {
            "dataset_versions",
            "administrative_boundaries",
            "public_places",
            "network_endpoint_references",
            "road_nodes",
            "road_edges",
        }

    _run_alembic(admin_url, "upgrade", "head")
    apply_role_grants(admin_eng)
    with admin_eng.connect() as conn:
        tables_head = {
            r[0]
            for r in conn.execute(
                text(
                    "SELECT table_name FROM information_schema.tables "
                    "WHERE table_schema = 'geography'"
                )
            ).fetchall()
        }
        assert tables_head == {
            "dataset_versions",
            "dataset_activation_history",
            "administrative_boundaries",
            "public_places",
            "network_endpoint_references",
            "road_nodes",
            "road_edges",
        }

    # Verify reversible 0006 -> 0005 -> head transition preserves schema integrity
    _run_alembic(admin_url, "downgrade", "0005_phase05_geography")
    with admin_eng.connect() as conn:
        has_hist = conn.execute(
            text(
                "SELECT 1 FROM information_schema.tables "
                "WHERE table_schema = 'geography' AND table_name = 'dataset_activation_history'"
            )
        ).scalar_one_or_none()
        assert has_hist is None
    _run_alembic(admin_url, "upgrade", "head")
    apply_role_grants(admin_eng)
