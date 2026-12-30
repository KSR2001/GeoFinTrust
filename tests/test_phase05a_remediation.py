"""Phase 05A permanent corrective regression suite.

Verifies complete remediation of all five independent review findings and both
resource-boundary hardening items while preserving ADR-13 and Phase 00-05 guarantees:

- H-01: Historical observation cutoff enforcement (occurred_at <= as_of AND available_at <= as_of)
- H-02: Explicit trusted tenant, subject and trace attribution (fail-closed)
- H-03: Authoritative dataset activation, rollback, historical activation history & concurrency
- M-01: Explicit same_snapped_node for distinct locations sharing an arterial node (no false 0m/0s)
- M-02: Contiguous OSM way splitting without bridging missing/invalid nodes
- Resource-Boundary Hardening A: Bounded decompression, ZIP safety and feature/vertex caps
- Resource-Boundary Hardening B: Explicit CPU-first observation and pair assessment budgets
"""

from __future__ import annotations

import concurrent.futures
import copy
import gzip
import itertools
import json
import os
import secrets
import shutil
import socket
import stat
import subprocess
import threading
import time
import zipfile
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

import pytest
import requests
import uvicorn
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import OperationalError, ProgrammingError

from geofintrust.contracts.events import ObservationRecord
from geofintrust.contracts.feature_boundary import (
    CrossTenantBoundaryError,
    TemporalLeakageError,
)
from geofintrust.geography import (
    DEFAULT_MAX_ASSESSMENT_OBSERVATIONS,
    DEFAULT_MAX_PAIR_ASSESSMENTS,
    PHASE05_CORRIDOR_BBOX,
    SAME_POINT_TOLERANCE_METERS,
    GeographicAssessmentScope,
    GeographicBudgetExceededError,
    GeographicScopeError,
    GeographyAdminRepository,
    GeographyImportError,
    GeographyReadRepository,
    GeographyService,
    HistoricalGeographyReplayContext,
    NetworkEndpointReference,
    NoActiveDatasetError,
    PublicPlaceRecord,
    RoadEdgeRecord,
    RoadGraph,
    Wgs84Coordinate,
    assess_physical_travel_pair,
    build_offline_viewer_scene,
    create_geography_app,
    geodesic_distance_meters,
    import_osm_road_graph_detailed,
    load_verified_bundle,
    require_utc_instant,
    resolve_dataset_temporality,
)
from geofintrust.geography.importers import (
    import_geonames_network_endpoints,
    import_nrw_dvg2_boundaries,
    import_osm_public_places,
    import_osm_road_graph,
)
from geofintrust.storage import apply_role_grants, provision_scoped_roles

ROOT = Path(__file__).resolve().parents[1]
BUNDLE_DIR = ROOT / "data" / "reference" / "phase05_muenster_dortmund"
SLICE_FIXTURE_PATH = ROOT / "tests" / "fixtures" / "phase04_vertical_slice.json"
POSTGIS_IMAGE = (
    "docker.io/postgis/postgis@"
    "sha256:c4c424f996dad4a871e94ec161c8cebe9721e7654d5cef36a3d2b0b94be5d30a"
)

MUENSTER_HBF = Wgs84Coordinate(latitude=51.95641, longitude=7.63579)
DORTMUND_HBF = Wgs84Coordinate(latitude=51.51789, longitude=7.45928)


def _require_live_db() -> bool:
    return os.environ.get("GFT_REQUIRE_LIVE_DB", "0") == "1"


def _free_loopback_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _pg_url(user: str, password: str, port: int, dbname: str) -> str:
    return f"postgresql+psycopg://{user}:{password}@127.0.0.1:{port}/{dbname}"


def _start_loopback_server(app) -> tuple[str, uvicorn.Server, threading.Thread]:
    port = _free_loopback_port()
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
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


def _run_alembic(db_url: str, action: str, target: str) -> None:
    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "migrations"))
    cfg.set_main_option("sqlalchemy.url", db_url)
    if action == "upgrade":
        command.upgrade(cfg, target)
    elif action == "downgrade":
        command.downgrade(cfg, target)
    else:
        raise ValueError(f"Unsupported Alembic action: {action}")


def _make_obs(
    *,
    event_id: str,
    tenant_id: str = "DEMO",
    trace_id: str = "CASE-05A",
    subject_ref: str = "S-05A",
    device_ref: str | None = "D-05A",
    event_type: str = "physical.estimate",
    occurred_at: datetime,
    received_at: datetime | None = None,
    available_at: datetime | None = None,
    lat: float | None = 51.95641,
    lon: float | None = 7.63579,
    precision_meters: float | None = 25.0,
    confidence: float | None = 0.95,
    physical_established: bool = True,
    endpoint_label: str | None = None,
    proxy_signal: str = "none",
) -> ObservationRecord:
    rec_at = received_at or (occurred_at + timedelta(seconds=1))
    avail_at = available_at or rec_at
    return ObservationRecord(
        tenant_id=tenant_id,
        source="demo-edge",
        event_id=event_id,
        event_type=event_type,  # type: ignore[arg-type]
        occurred_at=occurred_at,
        received_at=rec_at,
        available_at=avail_at,
        trace_id=trace_id,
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


def _make_distinguishable_variant_bundle(
    base_bundle,
    *,
    dataset_version: str,
    available_at: datetime,
    effective_from: datetime,
    marker_place_id: str,
    marker_place_name: str,
    extra_hub_id: str,
    extra_hub_label: str,
    edge_length_delta_meters: float,
    acquired_at: datetime | None = None,
    source_published_at: datetime | None = None,
    effective_until: datetime | None = None,
):
    """Build a measurably distinct dataset version (distinct place, hub, and road edge length)."""
    dv_id = f"{base_bundle.manifest.dataset_id}@{dataset_version}"
    manifest_updates: dict[str, object] = {
        "dataset_version": dataset_version,
        "dataset_version_id": dv_id,
        "available_at": available_at,
        "effective_from": effective_from,
        "effective_until": effective_until,
    }
    if acquired_at is not None:
        manifest_updates["acquired_at"] = acquired_at
    if source_published_at is not None:
        manifest_updates["source_published_at"] = source_published_at
    new_manifest = base_bundle.manifest.model_copy(update=manifest_updates)
    marker_place = PublicPlaceRecord(
        place_id=marker_place_id,
        name=marker_place_name,
        category="public_square",
        municipality="Münster",
        country_code="DE",
        source_dataset="synthetic_phase05a_version_test",
        source_feature_id=f"test/{marker_place_id}",
        licence_id="ODbL-1.0",
        attribution="© OpenStreetMap contributors (ODbL 1.0)",
        coordinate=MUENSTER_HBF,
    )
    extra_hub = NetworkEndpointReference(
        endpoint_ref_id=extra_hub_id,
        label=extra_hub_label,
        country_code="DE",
        timezone_name="Europe/Berlin",
        source_dataset="synthetic_phase05a_version_test",
        source_feature_id=f"test/{extra_hub_id}",
        licence_id="CC-BY-4.0",
        attribution="GeoNames (CC BY 4.0, subset extract)",
        coordinate=Wgs84Coordinate(latitude=50.9375, longitude=6.9603),
        representative_uncertainty_meters=15_000.0,
    )
    # Perturb every road edge length slightly by a deterministic positive delta so
    # intercity routing produces a measurably distinct road_distance_meters on this version.
    scaled_edges: list[RoadEdgeRecord] = []
    for edge in base_bundle.road_graph.edges():
        new_len = round(edge.length_meters + edge_length_delta_meters, 3)
        scaled_edges.append(edge.model_copy(update={"length_meters": new_len}))
    new_graph = RoadGraph(
        dataset_version_id=dv_id,
        coverage_bbox=new_manifest.coverage_bbox,
        nodes=base_bundle.road_graph.nodes(),
        edges=scaled_edges,
        profile=new_manifest.routing_profile,
    )
    variant = copy.copy(base_bundle)
    object.__setattr__(variant, "manifest", new_manifest)
    object.__setattr__(variant, "public_places", (*base_bundle.public_places, marker_place))
    object.__setattr__(variant, "network_endpoints", (*base_bundle.network_endpoints, extra_hub))
    object.__setattr__(variant, "road_graph", new_graph)
    return variant


@pytest.fixture(scope="module")
def verified_bundle():
    return load_verified_bundle(BUNDLE_DIR)


@pytest.fixture(scope="module")
def geo_service(verified_bundle) -> GeographyService:
    return GeographyService(bundles=(verified_bundle,))


@pytest.fixture(scope="module")
def pg_p05a_cluster() -> Iterator[dict]:
    """Launch an ephemeral loopback PostGIS 17/3.7 container for Phase 05A live DB tests."""
    if not shutil.which("docker"):
        if _require_live_db():
            pytest.fail("GFT_REQUIRE_LIVE_DB=1 requires Docker CLI for mandatory live PostGIS tests")
        pytest.skip("Docker CLI unavailable")

    port = _free_loopback_port()
    admin_pw = secrets.token_hex(16)
    role_pws = {
        "gft_ingest_role": secrets.token_hex(16),
        "gft_reader_role": secrets.token_hex(16),
        "gft_config_role": secrets.token_hex(16),
        "gft_eval_role": secrets.token_hex(16),
    }
    db_name = "gft_phase05a_geo"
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
            pytest.fail("PostGIS container did not become ready in time")

        _run_alembic(admin_url, "upgrade", "head")
        provision_scoped_roles(admin_engine, role_pws)
        apply_role_grants(admin_engine)

        engines = {
            "admin": admin_engine,
            "reader": create_engine(_pg_url("gft_reader_role", role_pws["gft_reader_role"], port, db_name)),
            "ingest": create_engine(_pg_url("gft_ingest_role", role_pws["gft_ingest_role"], port, db_name)),
            "config": create_engine(_pg_url("gft_config_role", role_pws["gft_config_role"], port, db_name)),
            "eval": create_engine(_pg_url("gft_eval_role", role_pws["gft_eval_role"], port, db_name)),
        }
        try:
            yield {"admin_url": admin_url, "engines": engines}
        finally:
            for eng in engines.values():
                eng.dispose()
    finally:
        subprocess.run(["docker", "rm", "-f", cid], capture_output=True, timeout=30, check=False)


# ===========================================================================
# H-01 — Historical Observation Cutoff Enforcement
# ===========================================================================


def test_h01_observation_cutoff_visibility_backdated_future_boundaries_and_invariance(
    geo_service: GeographyService,
) -> None:
    cutoff = datetime(2027, 1, 1, 10, 0, 0, tzinfo=UTC)
    scope = GeographicAssessmentScope(tenant_id="DEMO", trace_id="CASE-H01", subject_ref="S-H01")

    obs_visible_1 = _make_obs(
        event_id="EV-H01-1",
        trace_id="CASE-H01",
        subject_ref="S-H01",
        occurred_at=datetime(2027, 1, 1, 8, 0, 0, tzinfo=UTC),
        available_at=datetime(2027, 1, 1, 8, 0, 5, tzinfo=UTC),
        lat=MUENSTER_HBF.latitude,
        lon=MUENSTER_HBF.longitude,
    )
    obs_visible_2 = _make_obs(
        event_id="EV-H01-2",
        trace_id="CASE-H01",
        subject_ref="S-H01",
        occurred_at=datetime(2027, 1, 1, 9, 30, 0, tzinfo=UTC),
        available_at=datetime(2027, 1, 1, 9, 35, 0, tzinfo=UTC),
        lat=DORTMUND_HBF.latitude,
        lon=DORTMUND_HBF.longitude,
    )
    # Finding A: occurred BEFORE cutoff, available AFTER cutoff
    obs_late_avail = _make_obs(
        event_id="EV-H01-LATE-AVAIL",
        trace_id="CASE-H01",
        subject_ref="S-H01",
        occurred_at=datetime(2027, 1, 1, 9, 30, 0, tzinfo=UTC),
        received_at=datetime(2027, 1, 1, 10, 15, 0, tzinfo=UTC),
        available_at=datetime(2027, 1, 1, 10, 15, 0, tzinfo=UTC),
        lat=DORTMUND_HBF.latitude,
        lon=DORTMUND_HBF.longitude,
    )
    # Finding B: occurred AFTER cutoff
    obs_future_occ = _make_obs(
        event_id="EV-H01-FUTURE-OCC",
        trace_id="CASE-H01",
        subject_ref="S-H01",
        occurred_at=datetime(2027, 1, 1, 10, 30, 0, tzinfo=UTC),
        available_at=datetime(2027, 1, 1, 10, 31, 0, tzinfo=UTC),
        lat=DORTMUND_HBF.latitude,
        lon=DORTMUND_HBF.longitude,
    )
    # Future network endpoint and future missing-coordinate observations
    obs_future_net = _make_obs(
        event_id="EV-H01-FUTURE-NET",
        trace_id="CASE-H01",
        subject_ref="S-H01",
        event_type="network.endpoint",
        occurred_at=datetime(2027, 1, 1, 9, 50, 0, tzinfo=UTC),
        available_at=datetime(2027, 1, 1, 10, 5, 0, tzinfo=UTC),
        lat=None,
        lon=None,
        precision_meters=None,
        confidence=None,
        physical_established=False,
        endpoint_label="Singapore",
        proxy_signal="possible",
    )
    obs_future_missing = _make_obs(
        event_id="EV-H01-FUTURE-MISS",
        trace_id="CASE-H01",
        subject_ref="S-H01",
        occurred_at=datetime(2027, 1, 1, 11, 0, 0, tzinfo=UTC),
        available_at=datetime(2027, 1, 1, 11, 1, 0, tzinfo=UTC),
        lat=None,
        lon=None,
        precision_meters=None,
        confidence=None,
        physical_established=False,
    )

    # 1. All observations visible -> establishes physical travel & connected route
    all_vis = geo_service.assess_observations_context(
        [obs_visible_1, obs_visible_2], scope=scope, as_of=cutoff
    )
    assert all_vis.eligible_observation_count == 2
    assert all_vis.physical_travel_status == "observed_physical"
    assert all_vis.contextual_road_route is not None
    assert all_vis.contextual_road_route.status == "connected"

    # 2. Baseline with ONLY obs_visible_1
    base_only_1 = geo_service.assess_observations_context(
        [obs_visible_1], scope=scope, as_of=cutoff
    )
    assert base_only_1.eligible_observation_count == 1
    assert base_only_1.physical_location_status == "observed"
    assert base_only_1.physical_travel_status == "unestablished"
    assert base_only_1.contextual_road_route is None
    assert base_only_1.network_endpoints_resolved == ()
    assert base_only_1.missing_location_event_ids == ()

    # 3. Finding A (backdated occurred_at, future available_at) -> byte-identical to baseline!
    res_late = geo_service.assess_observations_context(
        [obs_visible_1, obs_late_avail], scope=scope, as_of=cutoff
    )
    assert res_late.model_dump_json() == base_only_1.model_dump_json()

    # 4. Finding B (future occurred_at) -> byte-identical to baseline!
    res_future = geo_service.assess_observations_context(
        [obs_visible_1, obs_future_occ], scope=scope, as_of=cutoff
    )
    assert res_future.model_dump_json() == base_only_1.model_dump_json()

    # 5. Mixed eligible + future physical + future network + future missing -> byte-identical!
    res_mixed = geo_service.assess_observations_context(
        [obs_visible_1, obs_late_avail, obs_future_occ, obs_future_net, obs_future_missing],
        scope=scope,
        as_of=cutoff,
    )
    assert res_mixed.model_dump_json() == base_only_1.model_dump_json()
    assert res_mixed.temporality.observation_available_at == obs_visible_1.available_at

    # 6. strict_temporal=True rejects ineligible observation loudly
    with pytest.raises(TemporalLeakageError):
        geo_service.assess_observations_context(
            [obs_visible_1, obs_late_avail], scope=scope, as_of=cutoff, strict_temporal=True
        )

    # 7. Exact boundary: occurred_at == as_of AND available_at == as_of is ELIGIBLE; +1us is EXCLUDED
    obs_exact = _make_obs(
        event_id="EV-H01-EXACT",
        trace_id="CASE-H01",
        subject_ref="S-H01",
        occurred_at=cutoff,
        received_at=cutoff,
        available_at=cutoff,
        lat=DORTMUND_HBF.latitude,
        lon=DORTMUND_HBF.longitude,
    )
    obs_plus_1us = _make_obs(
        event_id="EV-H01-PLUS1US",
        trace_id="CASE-H01",
        subject_ref="S-H01",
        occurred_at=cutoff,
        received_at=cutoff,
        available_at=cutoff + timedelta(microseconds=1),
        lat=DORTMUND_HBF.latitude,
        lon=DORTMUND_HBF.longitude,
    )
    exact_res = geo_service.assess_observations_context(
        [obs_visible_1, obs_exact], scope=scope, as_of=cutoff
    )
    assert exact_res.eligible_observation_count == 2
    assert exact_res.physical_travel_status == "observed_physical"

    plus1_res = geo_service.assess_observations_context(
        [obs_visible_1, obs_plus_1us], scope=scope, as_of=cutoff
    )
    assert plus1_res.model_dump_json() == base_only_1.model_dump_json()

    # 8. All observations unavailable -> clean unknown/unestablished assessment with None temporal fields
    all_unavail = geo_service.assess_observations_context(
        [obs_late_avail, obs_future_occ, obs_future_net], scope=scope, as_of=cutoff
    )
    assert all_unavail.eligible_observation_count == 0
    assert all_unavail.physical_location_status == "unknown"
    assert all_unavail.physical_travel_status == "unestablished"
    assert all_unavail.contextual_road_route is None
    assert all_unavail.network_endpoints_resolved == ()
    assert all_unavail.missing_location_event_ids == ()
    assert all_unavail.temporality.observation_occurred_at is None
    assert all_unavail.temporality.observation_available_at is None


def test_h01_retrospective_reference_never_leaks_future_observations_and_gf017_cutoff(
    geo_service: GeographyService,
) -> None:
    # Even when allow_retrospective_reference=True for an older cutoff (pre-map date),
    # future observations AFTER as_of must STILL be strictly excluded!
    old_cutoff = datetime(2026, 11, 3, 8, 7, 0, tzinfo=UTC)
    slice_data = json.loads(SLICE_FIXTURE_PATH.read_text(encoding="utf-8"))
    snap1_obs = [
        ObservationRecord.model_validate(ev)
        for ev in slice_data["case_gf017"]["snapshot_1_events"]
        if ev["event_type"] in ("network.endpoint", "physical.estimate")
    ]
    snap2_obs = [
        ObservationRecord.model_validate(ev)
        for ev in slice_data["case_gf017"]["snapshot_2_events"]
        if ev["event_type"] in ("network.endpoint", "physical.estimate")
    ]
    # Add a hypothetical future physical observation at 09:30Z after snapshot 1 cutoff
    future_phys = _make_obs(
        event_id="EV-GF017-FUTURE-PHYS",
        tenant_id="DEMO",
        trace_id="GF-017",
        subject_ref="S-017",
        occurred_at=datetime(2026, 11, 3, 9, 30, 0, tzinfo=UTC),
        available_at=datetime(2026, 11, 3, 9, 31, 0, tzinfo=UTC),
        lat=DORTMUND_HBF.latitude,
        lon=DORTMUND_HBF.longitude,
    )
    gf017_scope = GeographicAssessmentScope(tenant_id="DEMO", trace_id="GF-017", subject_ref="S-017")

    snap1_only = geo_service.assess_observations_context(
        snap1_obs,
        scope=gf017_scope,
        as_of=old_cutoff,
        allow_retrospective_reference=True,
    )
    snap1_plus_future = geo_service.assess_observations_context(
        [*snap1_obs, *snap2_obs, future_phys],
        scope=gf017_scope,
        as_of=old_cutoff,
        allow_retrospective_reference=True,
    )
    assert snap1_plus_future.model_dump_json() == snap1_only.model_dump_json()
    assert snap1_only.physical_location_status == "unknown"
    assert snap1_only.physical_travel_status == "unestablished"
    assert snap1_only.contextual_road_route is None


def test_h01_naive_and_non_utc_timestamps_rejected_everywhere(
    geo_service: GeographyService,
) -> None:
    naive_dt = datetime(2027, 1, 1, 10, 0, 0)
    plus2_dt = datetime(2027, 1, 1, 12, 0, 0, tzinfo=timezone(timedelta(hours=2)))
    scope = GeographicAssessmentScope(tenant_id="DEMO", trace_id="CASE-TZ", subject_ref="S-TZ")

    for bad_dt in (naive_dt, plus2_dt):
        with pytest.raises(ValueError, match="UTC"):
            require_utc_instant(bad_dt, "as_of")
        with pytest.raises(ValueError, match="UTC"):
            geo_service.resolve_dataset(as_of=bad_dt)
        with pytest.raises(ValueError, match="UTC"):
            geo_service.lookup_coordinate(MUENSTER_HBF, as_of=bad_dt)
        with pytest.raises(ValueError, match="UTC"):
            geo_service.route(MUENSTER_HBF, DORTMUND_HBF, as_of=bad_dt)
        with pytest.raises(ValueError, match="UTC"):
            geo_service.assess_observations_context([], scope=scope, as_of=bad_dt)


# ===========================================================================
# H-02 — Tenant, Subject and Trace Attribution
# ===========================================================================


def test_h02_tenant_subject_device_and_trace_attribution_enforcement(
    geo_service: GeographyService,
) -> None:
    t0 = datetime(2027, 1, 1, 8, 0, 0, tzinfo=UTC)
    t1 = datetime(2027, 1, 1, 9, 30, 0, tzinfo=UTC)
    as_of = datetime(2027, 1, 1, 10, 0, 0, tzinfo=UTC)

    obs_a = _make_obs(
        event_id="EV-T-A",
        tenant_id="DEMO",
        trace_id="TRACE-1",
        subject_ref="S-1",
        device_ref="D-1",
        occurred_at=t0,
        lat=MUENSTER_HBF.latitude,
        lon=MUENSTER_HBF.longitude,
    )
    obs_b_same = _make_obs(
        event_id="EV-T-B",
        tenant_id="DEMO",
        trace_id="TRACE-1",
        subject_ref="S-1",
        device_ref="D-1",
        occurred_at=t1,
        lat=DORTMUND_HBF.latitude,
        lon=DORTMUND_HBF.longitude,
    )
    # Same subject & device identifiers, DIFFERENT tenant_id!
    obs_other_tenant = _make_obs(
        event_id="EV-T-CROSS-TENANT",
        tenant_id="TENANT-B",
        trace_id="TRACE-1",
        subject_ref="S-1",
        device_ref="D-1",
        occurred_at=t1,
        lat=DORTMUND_HBF.latitude,
        lon=DORTMUND_HBF.longitude,
    )
    # Same tenant, subject & device, DIFFERENT trace_id!
    obs_other_trace = _make_obs(
        event_id="EV-T-CROSS-TRACE",
        tenant_id="DEMO",
        trace_id="TRACE-2",
        subject_ref="S-1",
        device_ref="D-1",
        occurred_at=t1,
        lat=DORTMUND_HBF.latitude,
        lon=DORTMUND_HBF.longitude,
    )
    obs_other_subject = _make_obs(
        event_id="EV-T-OTHER-SUBJ",
        tenant_id="DEMO",
        trace_id="TRACE-1",
        subject_ref="S-2",
        device_ref="D-1",
        occurred_at=t1,
        lat=DORTMUND_HBF.latitude,
        lon=DORTMUND_HBF.longitude,
    )
    obs_other_device = _make_obs(
        event_id="EV-T-OTHER-DEV",
        tenant_id="DEMO",
        trace_id="TRACE-1",
        subject_ref="S-1",
        device_ref="D-2",
        occurred_at=t1,
        lat=DORTMUND_HBF.latitude,
        lon=DORTMUND_HBF.longitude,
    )
    obs_net_other_tenant = _make_obs(
        event_id="EV-T-NET-OTHER",
        tenant_id="TENANT-B",
        trace_id="TRACE-1",
        subject_ref="S-1",
        device_ref="D-1",
        event_type="network.endpoint",
        occurred_at=t1,
        lat=None,
        lon=None,
        precision_meters=None,
        confidence=None,
        physical_established=False,
        endpoint_label="Singapore",
    )

    # 1. Missing scope fails closed (NEVER infers tenant/trace from first observation)
    with pytest.raises(GeographicScopeError):
        geo_service.assess_observations_context([obs_a, obs_b_same], scope=None, as_of=as_of)

    # 2. Invalid scope definitions rejected by model validator
    with pytest.raises(ValueError, match="trace_id"):
        GeographicAssessmentScope(tenant_id="DEMO", scope_mode="case_trace")
    with pytest.raises(ValueError, match="subject_ref"):
        GeographicAssessmentScope(tenant_id="DEMO", scope_mode="subject_multi_session")

    case_scope = GeographicAssessmentScope(
        tenant_id="DEMO", trace_id="TRACE-1", subject_ref="S-1"
    )

    # 3. Same tenant, subject, device, trace -> passes
    ok = geo_service.assess_observations_context([obs_a, obs_b_same], scope=case_scope, as_of=as_of)
    assert ok.tenant_id == "DEMO"
    assert ok.trace_id == "TRACE-1"
    assert ok.physical_travel_status == "observed_physical"
    assert ok.contextual_road_route is not None
    assert ok.contextual_road_route.status == "connected"

    # 4. Different tenant with identical subject/device -> rejected at BOTH service & low-level pair!
    with pytest.raises(CrossTenantBoundaryError):
        geo_service.assess_observations_context(
            [obs_a, obs_other_tenant], scope=case_scope, as_of=as_of
        )
    pair_tenant = assess_physical_travel_pair(obs_a, obs_other_tenant)
    assert pair_tenant.physical_travel_status == "unestablished"
    assert "TENANT_MISMATCH" in pair_tenant.suppression_reasons

    # 5. Same tenant, unrelated case trace -> rejected at service & suppressed at low-level pair!
    with pytest.raises(GeographicScopeError):
        geo_service.assess_observations_context(
            [obs_a, obs_other_trace], scope=case_scope, as_of=as_of
        )
    pair_trace = assess_physical_travel_pair(obs_a, obs_other_trace)
    assert pair_trace.physical_travel_status == "unestablished"
    assert "TRACE_MISMATCH" in pair_trace.suppression_reasons

    # 6. Different subject -> rejected by scoped service & suppressed at pair
    with pytest.raises(GeographicScopeError):
        geo_service.assess_observations_context(
            [obs_a, obs_other_subject], scope=case_scope, as_of=as_of
        )
    assert "SUBJECT_MISMATCH" in assess_physical_travel_pair(obs_a, obs_other_subject).suppression_reasons

    # 7. Different device -> ADR-13 suppresses physical travel and emits no route
    diff_dev = geo_service.assess_observations_context(
        [obs_a, obs_other_device], scope=case_scope, as_of=as_of
    )
    assert diff_dev.physical_travel_status == "unestablished"
    assert diff_dev.contextual_road_route is None

    # 8. Mixed network & physical observations across tenants rejected before network resolution
    with pytest.raises(CrossTenantBoundaryError):
        geo_service.assess_observations_context(
            [obs_a, obs_net_other_tenant], scope=case_scope, as_of=as_of
        )

    # 9. Explicitly authorized subject_multi_session scope allows authorized traces ONLY
    multi_scope = GeographicAssessmentScope(
        tenant_id="DEMO",
        scope_mode="subject_multi_session",
        subject_ref="S-1",
        authorized_trace_ids=("TRACE-1", "TRACE-2"),
    )
    multi_ok = geo_service.assess_observations_context(
        [obs_a, obs_other_trace], scope=multi_scope, as_of=as_of
    )
    assert multi_ok.scope_mode == "subject_multi_session"
    assert multi_ok.physical_travel_status == "observed_physical"
    assert multi_ok.contextual_road_route is not None
    assert multi_ok.contextual_road_route.status == "connected"

    # Unauthorized 3rd trace rejected even in subject_multi_session!
    obs_unauth_trace = _make_obs(
        event_id="EV-T-TRACE3",
        tenant_id="DEMO",
        trace_id="TRACE-3",
        subject_ref="S-1",
        device_ref="D-1",
        occurred_at=t1,
        lat=DORTMUND_HBF.latitude,
        lon=DORTMUND_HBF.longitude,
    )
    with pytest.raises(GeographicScopeError):
        geo_service.assess_observations_context(
            [obs_a, obs_unauth_trace], scope=multi_scope, as_of=as_of
        )
    # Cross-tenant still rejected in subject_multi_session AND in allow_cross_trace=True!
    with pytest.raises(CrossTenantBoundaryError):
        geo_service.assess_observations_context(
            [obs_a, obs_other_tenant], scope=multi_scope, as_of=as_of
        )
    assert (
        assess_physical_travel_pair(obs_a, obs_other_tenant, allow_cross_trace=True).physical_travel_status
        == "unestablished"
    )


# ===========================================================================
# H-03 — Dataset Activation, Rollback, Backdated Imports & Concurrency (LIVE DB)
# ===========================================================================


def test_h03_live_postgis_activation_staging_rollback_backdating_and_concurrency(
    pg_p05a_cluster: dict,
    verified_bundle,
) -> None:
    admin_eng: Engine = pg_p05a_cluster["engines"]["admin"]
    reader_eng: Engine = pg_p05a_cluster["engines"]["reader"]
    config_eng: Engine = pg_p05a_cluster["engines"]["config"]

    with admin_eng.begin() as conn:
        conn.execute(text("TRUNCATE geography.dataset_versions RESTART IDENTITY CASCADE"))

    # Use a deterministic thread-safe controlled clock (zero wall-clock or sleep assumptions)
    v1_avail = verified_bundle.manifest.available_at
    clock_lock = threading.Lock()
    clock_now = [v1_avail + timedelta(minutes=10)]

    def _clock() -> datetime:
        with clock_lock:
            return clock_now[0]

    def _advance(delta: timedelta) -> datetime:
        with clock_lock:
            clock_now[0] = clock_now[0] + delta
            return clock_now[0]

    admin_repo = GeographyAdminRepository(admin_eng, clock=_clock)
    reader_repo = GeographyReadRepository(reader_eng)
    db_service = GeographyService.from_repository(reader_repo)

    v1_id = verified_bundle.manifest.dataset_version_id
    v2_bundle = _make_distinguishable_variant_bundle(
        verified_bundle,
        dataset_version="2026.12.31-r2",
        available_at=v1_avail + timedelta(hours=24),
        effective_from=v1_avail + timedelta(hours=15),
        marker_place_id="PLC-V2-MARKER",
        marker_place_name="Phase05A V2 Reference Beacon",
        extra_hub_id="NET-V2-CGN",
        extra_hub_label="V2 Cologne Test Hub",
        edge_length_delta_meters=1.0,
    )
    v2_id = v2_bundle.manifest.dataset_version_id

    # 0. No active dataset -> explicit error/status everywhere (never fabricated fallback)
    with pytest.raises(NoActiveDatasetError):
        db_service.get_active_manifest()
    no_act_lookup = db_service.lookup_coordinate(MUENSTER_HBF)
    assert no_act_lookup.dataset_version_id is None
    assert no_act_lookup.temporality.reference_temporality == "no_active_dataset"
    no_act_route = db_service.route(MUENSTER_HBF, DORTMUND_HBF)
    assert no_act_route.status == "dataset_unavailable"

    # 1. Import V1 and activate it; stage V2 with activate=False
    assert admin_repo.import_bundle(verified_bundle, activate=True).is_active is True
    t_after_v1 = _advance(timedelta(minutes=5))

    _advance(timedelta(minutes=5))
    out_v2_staged = admin_repo.import_bundle(v2_bundle, activate=False)
    assert out_v2_staged.status == "imported" and out_v2_staged.is_active is False

    # Active manifest, default lookup, default route, endpoints, assessment & viewer ALL use V1!
    assert db_service.get_active_manifest().dataset_version_id == v1_id
    l_v1 = db_service.lookup_coordinate(MUENSTER_HBF)
    assert l_v1.dataset_version_id == v1_id
    assert l_v1.nearest_public_places[0].place.place_id != "PLC-V2-MARKER"
    assert db_service.resolve_network_endpoint("V2 Cologne Test Hub") is None
    r_v1 = db_service.route(MUENSTER_HBF, DORTMUND_HBF)
    assert r_v1.dataset_version_id == v1_id and r_v1.status == "connected"
    v1_route_dist = r_v1.road_distance_meters
    assert v1_route_dist is not None

    scene_v1 = build_offline_viewer_scene(db_service)
    assert scene_v1["dataset_version_id"] == v1_id
    assert all(sc["route"]["dataset_version_id"] == v1_id for sc in scene_v1["scenarios"])

    # Explicit version lookup of staged V2 (as_of=None) works cleanly without affecting active V1!
    l_v2_explicit = db_service.lookup_coordinate(MUENSTER_HBF, dataset_version_id=v2_id)
    assert l_v2_explicit.dataset_version_id == v2_id
    assert l_v2_explicit.temporality.reference_temporality == "explicit_version_pinned"
    assert l_v2_explicit.nearest_public_places[0].place.place_id == "PLC-V2-MARKER"
    r_v2_explicit = db_service.route(MUENSTER_HBF, DORTMUND_HBF, dataset_version_id=v2_id)
    assert r_v2_explicit.dataset_version_id == v2_id and r_v2_explicit.status == "connected"
    assert r_v2_explicit.road_distance_meters is not None
    assert r_v2_explicit.road_distance_meters > v1_route_dist  # measurably distinct V2 route!
    v2_route_dist = r_v2_explicit.road_distance_meters

    # 2. Activate V2 -> ALL default read services immediately use V2 and return V2 data!
    _advance(timedelta(minutes=5))
    admin_repo.activate_version(v2_id)
    assert db_service.get_active_manifest().dataset_version_id == v2_id
    assert db_service.lookup_coordinate(MUENSTER_HBF).nearest_public_places[0].place.place_id == "PLC-V2-MARKER"
    assert db_service.resolve_network_endpoint("V2 Cologne Test Hub") is not None
    r_active_v2 = db_service.route(MUENSTER_HBF, DORTMUND_HBF)
    assert r_active_v2.dataset_version_id == v2_id
    assert r_active_v2.road_distance_meters == v2_route_dist
    scene_v2 = build_offline_viewer_scene(db_service)
    assert scene_v2["dataset_version_id"] == v2_id
    assert all(sc["route"]["dataset_version_id"] == v2_id for sc in scene_v2["scenarios"])

    # 3. Rollback from V2 back to V1 -> ALL default read services restore V1 consistently!
    _advance(timedelta(minutes=5))
    admin_repo.activate_version(v1_id, is_rollback=True)
    assert db_service.get_active_manifest().dataset_version_id == v1_id
    l_rb = db_service.lookup_coordinate(MUENSTER_HBF)
    assert l_rb.dataset_version_id == v1_id
    assert l_rb.nearest_public_places[0].place.place_id != "PLC-V2-MARKER"
    assert db_service.resolve_network_endpoint("V2 Cologne Test Hub") is None
    r_rb = db_service.route(MUENSTER_HBF, DORTMUND_HBF)
    assert r_rb.dataset_version_id == v1_id
    assert r_rb.road_distance_meters == v1_route_dist

    # 4. Repeated activation of already-active V1 is idempotent (no duplicate history row)
    hist_before = reader_repo.list_activation_history()
    assert [h.action for h in hist_before] == ["activated", "activated", "rolled_back"]
    _advance(timedelta(minutes=1))
    admin_repo.activate_version(v1_id)
    assert len(reader_repo.list_activation_history()) == len(hist_before)

    # Verify least-privilege grants on new table geography.dataset_activation_history
    with pytest.raises(ProgrammingError), reader_eng.begin() as conn:
        conn.execute(text("DELETE FROM geography.dataset_activation_history"))
    with pytest.raises(ProgrammingError), config_eng.connect() as conn:
        conn.execute(text("SELECT count(*) FROM geography.dataset_activation_history"))

    # 5. Historical cutoff before V2 activation & backdated late import protection!
    _advance(timedelta(minutes=10))
    v3_backdated = _make_distinguishable_variant_bundle(
        verified_bundle,
        dataset_version="2025.06.01-backdated",
        source_published_at=datetime(2025, 6, 1, 0, 0, 0, tzinfo=UTC),
        acquired_at=datetime(2025, 6, 1, 0, 0, 0, tzinfo=UTC),
        available_at=datetime(2025, 6, 1, 0, 0, 0, tzinfo=UTC),
        effective_from=datetime(2025, 6, 1, 0, 0, 0, tzinfo=UTC),
        marker_place_id="PLC-V3-BACKDATED",
        marker_place_name="Backdated V3 Beacon",
        extra_hub_id="NET-V3-BACK",
        extra_hub_label="V3 Backdated Hub",
        edge_length_delta_meters=2.0,
    )
    admin_repo.import_bundle(v3_backdated, activate=True)
    # Even though V3 claims available_at=2025 and is currently active, historical query at
    # t_after_v1 MUST still resolve V1 because V3 was imported/activated AFTER t_after_v1!
    hist_lookup = db_service.lookup_coordinate(MUENSTER_HBF, as_of=t_after_v1)
    assert hist_lookup.dataset_version_id == v1_id
    assert hist_lookup.nearest_public_places[0].place.place_id != "PLC-V3-BACKDATED"

    # 6. Deactivating current version -> explicit HTTP 503 / NoActiveDatasetError
    _advance(timedelta(minutes=5))
    admin_repo.deactivate_active_version()
    with pytest.raises(NoActiveDatasetError):
        db_service.get_active_manifest()
    # Explicit version lookup (as_of=None) STILL works even when no dataset is currently active
    assert db_service.lookup_coordinate(MUENSTER_HBF, dataset_version_id=v2_id).dataset_version_id == v2_id

    # Verify FastAPI endpoints return HTTP 503 cleanly over loopback when no active dataset exists
    base_url, server, thread = _start_loopback_server(create_geography_app(db_service))
    try:
        assert requests.get(f"{base_url}/v1/geography/datasets/active", timeout=10).status_code == 503
        assert requests.get(f"{base_url}/v1/geography/viewer/data", timeout=10).status_code == 503
        assert requests.get(f"{base_url}/v1/geography/places", timeout=10).status_code == 503
        assert (
            requests.get(
                f"{base_url}/v1/geography/route",
                params={"origin_lat": 51.95, "origin_lon": 7.63},
                timeout=10,
            ).status_code
            == 503
        )
        # Explicit version query parameter still works cleanly even with no active dataset!
        explicit_http = requests.get(
            f"{base_url}/v1/geography/viewer/data",
            params={"dataset_version_id": v2_id},
            timeout=10,
        )
        assert explicit_http.status_code == 200
        assert explicit_http.json()["dataset_version_id"] == v2_id
    finally:
        _stop_loopback_server(server, thread)

    # 7. Concurrent activation switching & read consistency (pinned single version per call!)
    _advance(timedelta(minutes=5))
    admin_repo.activate_version(v1_id)
    start_barrier = threading.Barrier(3)

    def _toggle_activations() -> None:
        start_barrier.wait(timeout=10)
        for idx in range(12):
            _advance(timedelta(seconds=1))
            target = v2_id if idx % 2 == 0 else v1_id
            admin_repo.activate_version(target, is_rollback=(target == v1_id))

    def _concurrent_reader() -> None:
        start_barrier.wait(timeout=10)
        for _ in range(15):
            lk = db_service.lookup_coordinate(MUENSTER_HBF)
            assert lk.dataset_version_id in (v1_id, v2_id)
            top_pid = lk.nearest_public_places[0].place.place_id
            if lk.dataset_version_id == v2_id:
                assert top_pid == "PLC-V2-MARKER"
            else:
                assert top_pid != "PLC-V2-MARKER"

            rt = db_service.route(MUENSTER_HBF, DORTMUND_HBF)
            assert rt.status == "connected"
            if rt.dataset_version_id == v2_id:
                assert rt.road_distance_meters == v2_route_dist
            else:
                assert rt.road_distance_meters == v1_route_dist

            sc = build_offline_viewer_scene(db_service)
            pinned = sc["dataset_version_id"]
            assert pinned in (v1_id, v2_id)
            assert all(item["route"]["dataset_version_id"] == pinned for item in sc["scenarios"])

    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        futs = [
            pool.submit(_toggle_activations),
            pool.submit(_concurrent_reader),
            pool.submit(_concurrent_reader),
        ]
        for fut in futs:
            fut.result()


def test_h03_standalone_bundle_activation_and_rollback(verified_bundle) -> None:
    v1_id = verified_bundle.manifest.dataset_version_id
    v2_bundle = _make_distinguishable_variant_bundle(
        verified_bundle,
        dataset_version="2026.12.31-standalone-v2",
        available_at=datetime(2026, 12, 31, 9, 0, 0, tzinfo=UTC),
        effective_from=datetime(2026, 12, 31, 0, 0, 0, tzinfo=UTC),
        marker_place_id="PLC-STANDALONE-V2",
        marker_place_name="Standalone V2 Beacon",
        extra_hub_id="NET-ST-V2",
        extra_hub_label="Standalone V2 Hub",
        edge_length_delta_meters=1.0,
    )
    v2_id = v2_bundle.manifest.dataset_version_id

    svc = GeographyService(bundles=(verified_bundle, v2_bundle), active_dataset_version_id=v1_id)
    assert svc.get_active_manifest().dataset_version_id == v1_id
    assert svc.lookup_coordinate(MUENSTER_HBF).nearest_public_places[0].place.place_id != "PLC-STANDALONE-V2"

    svc.activate_bundle(v2_id)
    assert svc.lookup_coordinate(MUENSTER_HBF).nearest_public_places[0].place.place_id == "PLC-STANDALONE-V2"

    svc.activate_bundle(v1_id)
    assert svc.lookup_coordinate(MUENSTER_HBF).nearest_public_places[0].place.place_id != "PLC-STANDALONE-V2"

    svc.activate_bundle(None)
    with pytest.raises(NoActiveDatasetError):
        svc.get_active_manifest()
    assert svc.route(MUENSTER_HBF, DORTMUND_HBF).status == "dataset_unavailable"


# ===========================================================================
# M-01 — False Zero-Distance and Zero-Duration Routes
# ===========================================================================


def test_m01_distinct_endpoints_sharing_snapped_node_never_return_zero_duration(
    geo_service: GeographyService,
) -> None:
    places = geo_service.list_public_places()
    rathaus = next(p for p in places if p.municipality == "Dortmund" and p.name == "Rathaus")
    hansaplatz = next(p for p in places if p.municipality == "Dortmund" and p.name == "Hansaplatz")
    bezirks = next(p for p in places if p.municipality == "Dortmund" and p.name == "Bezirksverwaltungsstelle")
    hoerde = next(p for p in places if p.municipality == "Dortmund" and p.name == "Dortmund-Hörde")

    # 1. Identical original coordinates -> legitimate same_point (0.0 m / 0.0 s)
    same = geo_service.route(rathaus.coordinate, rathaus.coordinate)
    assert same.status == "same_point"
    assert same.road_distance_meters == 0.0
    assert same.estimated_duration_seconds == 0.0
    assert same.origin_snap_distance_meters is not None and same.origin_snap_distance_meters > 0.0
    assert same.destination_snap_distance_meters == same.origin_snap_distance_meters

    # 2. Real pair 1: Rathaus <-> Hansaplatz (~189.8 m apart, share arterial node)
    r_rh = geo_service.route(rathaus.coordinate, hansaplatz.coordinate, include_geodesic_fallback=True)
    assert r_rh.status == "same_snapped_node"
    assert r_rh.road_distance_meters is None
    assert r_rh.estimated_duration_seconds is None
    assert r_rh.path_edge_ids == ()
    assert r_rh.path_node_ids == ()
    assert r_rh.route_geometry_lon_lat == ()
    assert r_rh.origin_node_id is not None and r_rh.origin_node_id == r_rh.destination_node_id
    assert r_rh.origin_snap_distance_meters is not None and r_rh.origin_snap_distance_meters > 100.0
    assert r_rh.destination_snap_distance_meters is not None and r_rh.destination_snap_distance_meters > 100.0
    assert r_rh.geodesic_fallback_reference is not None
    assert 185.0 <= r_rh.geodesic_fallback_reference.distance_meters <= 195.0
    assert r_rh.geodesic_fallback_note is not None and "NOT a drivable road route" in r_rh.geodesic_fallback_note

    # 3. Real pair 2: Bezirksverwaltungsstelle <-> Dortmund-Hörde (~60.6 m apart)
    r_bh = geo_service.route(bezirks.coordinate, hoerde.coordinate, include_geodesic_fallback=True)
    assert r_bh.status == "same_snapped_node"
    assert r_bh.road_distance_meters is None
    assert r_bh.estimated_duration_seconds is None
    assert r_bh.origin_node_id == r_bh.destination_node_id
    assert r_bh.geodesic_fallback_reference is not None
    assert 55.0 <= r_bh.geodesic_fallback_reference.distance_meters <= 66.0

    # 4. Close but distinct endpoints (~2.2 m apart > SAME_POINT_TOLERANCE_METERS)
    close_b = Wgs84Coordinate(
        latitude=round(rathaus.coordinate.latitude + 0.00002, 6),
        longitude=rathaus.coordinate.longitude,
    )
    sep_close = geodesic_distance_meters(rathaus.coordinate, close_b).distance_meters
    assert sep_close > SAME_POINT_TOLERANCE_METERS
    r_close = geo_service.route(rathaus.coordinate, close_b)
    assert r_close.status == "same_snapped_node"
    assert r_close.road_distance_meters is None
    assert r_close.estimated_duration_seconds is None

    # 5. Connected routes strictly retain positive distance & positive duration
    conn_route = geo_service.route(MUENSTER_HBF, DORTMUND_HBF)
    assert conn_route.status == "connected"
    assert conn_route.road_distance_meters is not None and conn_route.road_distance_meters > 55_000.0
    assert conn_route.estimated_duration_seconds is not None and conn_route.estimated_duration_seconds > 1_500.0

    # 6. Offline viewer explicitly includes & formats unresolved short journey scenario
    scene = build_offline_viewer_scene(geo_service)
    sc_map = {s["scenario_id"]: s for s in scene["scenarios"]}
    assert "short_unresolved_same_snapped_node" in sc_map
    short_sc = sc_map["short_unresolved_same_snapped_node"]
    assert short_sc["route"]["status"] == "same_snapped_node"
    assert short_sc["route"]["road_distance_meters"] is None
    assert short_sc["route"]["estimated_duration_seconds"] is None
    assert short_sc["route"]["route_geometry_lon_lat"] == []
    assert short_sc["route"]["geodesic_fallback_reference"] is not None


# ===========================================================================
# M-02 — Missing Road Nodes and Fabricated Connectivity
# ===========================================================================


def _write_osm_json(path: Path, elements: list[dict]) -> Path:
    path.write_text(
        json.dumps(
            {
                "version": 0.6,
                "osm3s": {"timestamp_osm_base": "2026-12-30T08:00:00Z"},
                "elements": elements,
            }
        ),
        encoding="utf-8",
    )
    return path


def _osm_node(nid: int, lat: float, lon: float) -> dict:
    return {"type": "node", "id": nid, "lat": lat, "lon": lon}


def _osm_way(wid: int, node_ids: list, *, highway: str = "secondary", oneway: str | None = None) -> dict:
    tags: dict[str, str] = {"highway": highway}
    if oneway is not None:
        tags["oneway"] = oneway
    return {"type": "way", "id": wid, "nodes": node_ids, "tags": tags}


def test_m02_incomplete_ways_split_without_bridging_gaps_and_preserve_topology(
    tmp_path: Path,
) -> None:
    # 1. Missing intermediate node: way [1, 2, 3] with nodes {1, 3} -> ZERO edges!
    p1 = _write_osm_json(
        tmp_path / "missing_mid.json",
        [
            _osm_node(1, 51.950, 7.620),
            _osm_node(3, 51.952, 7.620),
            _osm_way(101, [1, 2, 3]),
        ],
    )
    r1 = import_osm_road_graph_detailed(p1, dataset_version_id="M02-1@1")
    assert r1.imported_count == 0
    assert r1.edges == ()
    assert r1.nodes == ()
    assert r1.rejection_reasons["missing_node_reference"] == 1
    assert r1.rejection_reasons["incomplete_way_no_valid_segment"] == 1
    assert r1.rejected_count == sum(r1.rejection_reasons.values())

    # 2. Missing first node: way [1, 2, 3] with {2, 3} -> ONLY segment 2-3
    p2 = _write_osm_json(
        tmp_path / "missing_first.json",
        [
            _osm_node(2, 51.951, 7.620),
            _osm_node(3, 51.952, 7.620),
            _osm_way(102, [1, 2, 3]),
        ],
    )
    r2 = import_osm_road_graph_detailed(p2, dataset_version_id="M02-2@1")
    assert {(e.from_node_id, e.to_node_id) for e in r2.edges} == {
        ("OSM-N-2", "OSM-N-3"),
        ("OSM-N-3", "OSM-N-2"),
    }
    assert r2.rejection_reasons["missing_node_reference"] == 1

    # 3. Missing final node: way [1, 2, 3] with {1, 2} -> ONLY segment 1-2
    p3 = _write_osm_json(
        tmp_path / "missing_last.json",
        [
            _osm_node(1, 51.950, 7.620),
            _osm_node(2, 51.951, 7.620),
            _osm_way(103, [1, 2, 3]),
        ],
    )
    r3 = import_osm_road_graph_detailed(p3, dataset_version_id="M02-3@1")
    assert {(e.from_node_id, e.to_node_id) for e in r3.edges} == {
        ("OSM-N-1", "OSM-N-2"),
        ("OSM-N-2", "OSM-N-1"),
    }
    assert r3.rejection_reasons["missing_node_reference"] == 1

    # 4. Multiple gaps: way [1, 2, 3, 4, 5, 6] with {1, 3, 4, 6} -> ONLY segment 3-4!
    p4 = _write_osm_json(
        tmp_path / "multi_gap.json",
        [
            _osm_node(1, 51.950, 7.620),
            _osm_node(3, 51.952, 7.620),
            _osm_node(4, 51.953, 7.620),
            _osm_node(6, 51.955, 7.620),
            _osm_way(104, [1, 2, 3, 4, 5, 6]),
        ],
    )
    r4 = import_osm_road_graph_detailed(p4, dataset_version_id="M02-4@1")
    assert {(e.from_node_id, e.to_node_id) for e in r4.edges} == {
        ("OSM-N-3", "OSM-N-4"),
        ("OSM-N-4", "OSM-N-3"),
    }
    assert r4.rejection_reasons["missing_node_reference"] == 2

    # 5. Invalid node geometry (lat=999) and malformed node reference ("bad", True) split cleanly
    p5 = _write_osm_json(
        tmp_path / "invalid_and_malformed.json",
        [
            _osm_node(1, 51.950, 7.620),
            _osm_node(2, 999.0, 7.620),  # invalid latitude
            _osm_node(3, 51.952, 7.620),
            _osm_node(4, 51.953, 7.620),
            _osm_way(105, [1, 2, 3]),
            _osm_way(106, [1, "bad", True, 3, 4]),
        ],
    )
    r5 = import_osm_road_graph_detailed(p5, dataset_version_id="M02-5@1")
    assert {(e.from_node_id, e.to_node_id) for e in r5.edges} == {
        ("OSM-N-3", "OSM-N-4"),
        ("OSM-N-4", "OSM-N-3"),
    }
    assert r5.rejection_reasons["invalid_node_geometry"] == 1
    assert r5.rejection_reasons["malformed_node_reference"] == 2

    # 6. One-way forward & reverse ways with gap preserve direction without bridging
    p6 = _write_osm_json(
        tmp_path / "oneway_gap.json",
        [
            _osm_node(1, 51.950, 7.620),
            _osm_node(2, 51.951, 7.620),
            _osm_node(4, 51.953, 7.620),
            _osm_node(5, 51.954, 7.620),
            _osm_way(107, [1, 2, 3, 4, 5], oneway="yes"),
        ],
    )
    r6 = import_osm_road_graph_detailed(p6, dataset_version_id="M02-6@1")
    assert {(e.from_node_id, e.to_node_id) for e in r6.edges} == {
        ("OSM-N-1", "OSM-N-2"),
        ("OSM-N-4", "OSM-N-5"),
    }
    assert all(e.is_oneway for e in r6.edges)
    # Disconnected halves stay strictly disconnected in RoadGraph!
    g6 = RoadGraph(
        dataset_version_id="M02-6@1",
        coverage_bbox=PHASE05_CORRIDOR_BBOX,
        nodes=r6.nodes,
        edges=r6.edges,
    )
    assert g6.component_count == 2
    assert g6.route(g6.get_node("OSM-N-1").coordinate, g6.get_node("OSM-N-5").coordinate).status == "disconnected"  # type: ignore[union-attr]

    p7 = _write_osm_json(
        tmp_path / "oneway_rev_gap.json",
        [
            _osm_node(1, 51.950, 7.620),
            _osm_node(2, 51.951, 7.620),
            _osm_node(4, 51.953, 7.620),
            _osm_node(5, 51.954, 7.620),
            _osm_way(108, [1, 2, 3, 4, 5], oneway="-1"),
        ],
    )
    r7 = import_osm_road_graph_detailed(p7, dataset_version_id="M02-7@1")
    assert {(e.from_node_id, e.to_node_id) for e in r7.edges} == {
        ("OSM-N-2", "OSM-N-1"),
        ("OSM-N-5", "OSM-N-4"),
    }

    # 7. Contraction must NOT contract away a gap-boundary node shared with another way
    p8 = _write_osm_json(
        tmp_path / "contraction_gap_boundary.json",
        [
            _osm_node(3, 51.952, 7.620),
            _osm_node(4, 51.953, 7.620),
            _osm_node(5, 51.954, 7.620),
            _osm_way(109, [2, 3, 4]),  # node 2 missing -> node 3 is a gap boundary!
            _osm_way(110, [3, 5]),  # complete way sharing node 3 with identical road class
        ],
    )
    r8 = import_osm_road_graph_detailed(p8, dataset_version_id="M02-8@1")
    node_ids_8 = {n.node_id for n in r8.nodes}
    assert "OSM-N-3" in node_ids_8
    assert "OSM-N-4" in node_ids_8
    assert "OSM-N-5" in node_ids_8
    # Determinism check across repeated runs & compatibility tuple wrapper
    t8 = import_osm_road_graph(p8, dataset_version_id="M02-8@1")
    assert t8[0] == r8.nodes and t8[1] == r8.edges and t8[3] == r8.rejected_count


# ===========================================================================
# Resource-Boundary Hardening A — Bounded Decompression & Archive Safety
# ===========================================================================


def test_resource_hardening_a_bounded_gzip_zip_traversal_symlinks_and_counts(
    tmp_path: Path,
) -> None:
    # 1. Highly compressible gzip payload (tiny compressed file, oversized decompressed payload)
    gz_path = tmp_path / "oversized_roads.json.gz"
    big_padding = " " * 20_000
    raw_json = f'{{"elements": [], "pad": "{big_padding}"}}'.encode()
    with gzip.open(gz_path, "wb") as gz:
        gz.write(raw_json)
    assert gz_path.stat().st_size < 512  # compressed is tiny!
    with pytest.raises(GeographyImportError, match="decompressed payload exceeds"):
        import_osm_road_graph_detailed(
            gz_path, dataset_version_id="BOMB@1", max_decompressed_bytes=4096
        )

    # Same bounded decompressed cap enforced inside load_verified_bundle on real bundle
    with pytest.raises(GeographyImportError, match="decompressed payload exceeds"):
        load_verified_bundle(BUNDLE_DIR, max_decompressed_road_bytes=4096)

    # 2. ZIP path traversal rejected (NRW DVG2 & GeoNames)
    trav_zip = tmp_path / "traversal.zip"
    with zipfile.ZipFile(trav_zip, "w") as zf:
        zf.writestr("../escape.txt", "nope")
    with pytest.raises(GeographyImportError, match="path traversal"):
        import_nrw_dvg2_boundaries(trav_zip)
    with pytest.raises(GeographyImportError, match="path traversal"):
        import_geonames_network_endpoints(
            trav_zip, source_published_at=datetime(2026, 12, 30, tzinfo=UTC)
        )

    # 3. ZIP symbolic link entry rejected
    sym_zip = tmp_path / "symlink.zip"
    with zipfile.ZipFile(sym_zip, "w") as zf:
        zi = zipfile.ZipInfo("cities15000.txt")
        zi.external_attr = (stat.S_IFLNK | 0o777) << 16
        zf.writestr(zi, "/etc/passwd")
    with pytest.raises(GeographyImportError, match="Symbolic link"):
        import_geonames_network_endpoints(
            sym_zip, source_published_at=datetime(2026, 12, 30, tzinfo=UTC)
        )

    # 4. ZIP excessive entry count rejected early
    many_zip = tmp_path / "many.zip"
    with zipfile.ZipFile(many_zip, "w") as zf:
        for i in range(5):
            zf.writestr(f"f{i}.txt", "ok")
    with pytest.raises(GeographyImportError, match="ZIP entries"):
        import_nrw_dvg2_boundaries(many_zip, max_zip_entries=3)

    # 5. ZIP oversized decompressed member rejected early (tiny compressed, large inflated)
    inflated_zip = tmp_path / "inflated_geo.zip"
    with zipfile.ZipFile(inflated_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("cities15000.txt", ("1880252\t" + "x" * 100 + "\n") * 100)
    assert inflated_zip.stat().st_size < 1024
    with pytest.raises(GeographyImportError, match="exceeds"):
        import_geonames_network_endpoints(
            inflated_zip,
            source_published_at=datetime(2026, 12, 30, tzinfo=UTC),
            max_decompressed_bytes=1024,
        )

    # 6. GeoNames excessive line count rejected early
    lines_zip = tmp_path / "lines_geo.zip"
    with zipfile.ZipFile(lines_zip, "w") as zf:
        zf.writestr("cities15000.txt", "a\tb\n" * 10)
    with pytest.raises(GeographyImportError, match="line count"):
        import_geonames_network_endpoints(
            lines_zip,
            source_published_at=datetime(2026, 12, 30, tzinfo=UTC),
            max_lines=5,
        )

    # 7. OSM element-count and bundle vertex/feature count limits enforced early
    many_elems = _write_osm_json(
        tmp_path / "many_elems.json",
        [_osm_node(i, 51.95 + i * 0.0001, 7.62) for i in range(1, 10)],
    )
    with pytest.raises(GeographyImportError, match="element count"):
        import_osm_road_graph_detailed(many_elems, dataset_version_id="ELEM@1", max_elements=5)
    with pytest.raises(GeographyImportError, match="element count"):
        import_osm_public_places(many_elems, boundaries=(), max_elements=5)
    with pytest.raises(GeographyImportError, match="vertex count"):
        load_verified_bundle(BUNDLE_DIR, max_boundary_vertices=50)


# ===========================================================================
# Resource-Boundary Hardening B — Observation Assessment Scalability Budgets
# ===========================================================================


def test_resource_hardening_b_observation_and_pair_budgets_fail_explicitly(
    geo_service: GeographyService,
) -> None:
    assert DEFAULT_MAX_ASSESSMENT_OBSERVATIONS == 500
    assert DEFAULT_MAX_PAIR_ASSESSMENTS == 2_000

    base_t = datetime(2027, 1, 1, 8, 0, 0, tzinfo=UTC)
    as_of = datetime(2027, 1, 1, 12, 0, 0, tzinfo=UTC)
    scope = GeographicAssessmentScope(tenant_id="DEMO", trace_id="CASE-BUDGET", subject_ref="S-BUDGET")

    obs_list = [
        _make_obs(
            event_id=f"EV-B-{i:03d}",
            trace_id="CASE-BUDGET",
            subject_ref="S-BUDGET",
            occurred_at=base_t + timedelta(minutes=i),
            lat=MUENSTER_HBF.latitude if i % 2 == 0 else DORTMUND_HBF.latitude,
            lon=MUENSTER_HBF.longitude if i % 2 == 0 else DORTMUND_HBF.longitude,
        )
        for i in range(6)
    ]

    # 1. Exceeding max_observations raises GeographicBudgetExceededError (NEVER silently truncates!)
    with pytest.raises(GeographicBudgetExceededError, match="Observation count"):
        geo_service.assess_observations_context(
            obs_list, scope=scope, as_of=as_of, max_observations=5
        )

    # 2. Exceeding max_pair_assessments raises GeographicBudgetExceededError (6 phys obs -> 15 pairs)
    with pytest.raises(GeographicBudgetExceededError, match="Candidate observation pairs"):
        geo_service.assess_observations_context(
            obs_list, scope=scope, as_of=as_of, max_observations=10, max_pair_assessments=10
        )

    # 3. Exact budget boundary succeeds deterministically in chronological order
    ok = geo_service.assess_observations_context(
        list(reversed(obs_list)),
        scope=scope,
        as_of=as_of,
        max_observations=6,
        max_pair_assessments=15,
    )
    assert ok.eligible_observation_count == 6
    assert len(ok.physical_travel_assessments) == 15
    assert ok.physical_travel_status == "observed_physical"
    # Identical result regardless of input ordering
    ok_fwd = geo_service.assess_observations_context(
        obs_list,
        scope=scope,
        as_of=as_of,
        max_observations=6,
        max_pair_assessments=15,
    )
    assert ok.model_dump_json() == ok_fwd.model_dump_json()


# ===========================================================================
# R-01 — Explicit Geographical Version Historical Eligibility
# ===========================================================================


def test_r01_explicit_version_historical_eligibility_standalone_and_gf017(
    verified_bundle,
) -> None:
    manifest = verified_bundle.manifest
    dv_id = manifest.dataset_version_id
    svc = GeographyService(bundles=(verified_bundle,))

    # 1. Exact reproduction: GF-017 cutoff (2026-11-03T08:07:00Z) vs Dec 2026 dataset
    gf017_cutoff = datetime(2026, 11, 3, 8, 7, 0, tzinfo=UTC)
    m_exp, t_exp = resolve_dataset_temporality(
        (manifest,), as_of=gf017_cutoff, explicit_dataset_version_id=dv_id
    )
    assert m_exp is None
    assert t_exp.dataset_version_id is None
    assert t_exp.reference_temporality == "historical_reference_unavailable"
    assert t_exp.historical_existence_unproven is True
    assert t_exp.requested_as_of == gf017_cutoff

    # Service-level lookup, routing, and assessment MUST NOT bypass as_of when explicit ID passed
    lk_strict = svc.lookup_coordinate(MUENSTER_HBF, dataset_version_id=dv_id, as_of=gf017_cutoff)
    assert lk_strict.dataset_version_id is None
    assert lk_strict.temporality is not None
    assert lk_strict.temporality.reference_temporality == "historical_reference_unavailable"
    assert lk_strict.temporality.historical_existence_unproven is True

    rt_strict = svc.route(MUENSTER_HBF, DORTMUND_HBF, dataset_version_id=dv_id, as_of=gf017_cutoff)
    assert rt_strict.status == "dataset_unavailable"
    assert rt_strict.road_distance_meters is None

    # 2. Explicit retrospective permission labels retrospective_modern_extract & unproven=True
    #    AND NEVER authorizes future customer observations!
    slice_data = json.loads(SLICE_FIXTURE_PATH.read_text(encoding="utf-8"))
    gf017_obs = [
        ObservationRecord.model_validate(ev)
        for ev in slice_data["case_gf017"]["snapshot_1_events"]
        if ev["event_type"] == "network.endpoint"
    ]
    future_phys = _make_obs(
        event_id="EV-R01-FUTURE",
        tenant_id="DEMO",
        trace_id="GF-017",
        subject_ref="S-017",
        occurred_at=datetime(2026, 11, 3, 9, 0, 0, tzinfo=UTC),
        available_at=datetime(2026, 11, 3, 9, 1, 0, tzinfo=UTC),
        lat=DORTMUND_HBF.latitude,
        lon=DORTMUND_HBF.longitude,
    )
    gf017_scope = GeographicAssessmentScope(tenant_id="DEMO", trace_id="GF-017", subject_ref="S-017")

    ctx_strict = svc.assess_observations_context(
        gf017_obs, scope=gf017_scope, as_of=gf017_cutoff, dataset_version_id=dv_id
    )
    assert ctx_strict.dataset_version_id is None
    assert ctx_strict.temporality.reference_temporality == "historical_reference_unavailable"
    assert ctx_strict.temporality.historical_existence_unproven is True

    ctx_retro = svc.assess_observations_context(
        [*gf017_obs, future_phys],
        scope=gf017_scope,
        as_of=gf017_cutoff,
        dataset_version_id=dv_id,
        allow_retrospective_reference=True,
    )
    assert ctx_retro.dataset_version_id == dv_id
    assert ctx_retro.temporality.reference_temporality == "retrospective_modern_extract"
    assert ctx_retro.temporality.historical_existence_unproven is True
    assert ctx_retro.temporality.requested_as_of == gf017_cutoff
    assert ctx_retro.eligible_observation_count == len(gf017_obs)
    assert ctx_retro.physical_location_status == "unknown"
    assert ctx_retro.physical_travel_status == "unestablished"

    # 3. Acquired after cutoff, outside effective_from / effective_until, and exact boundaries
    #    Also confirm an ineligible explicit version NEVER silently substitutes an eligible one!
    eligible_bundle = _make_distinguishable_variant_bundle(
        verified_bundle,
        dataset_version="2026.06.01-eligible",
        source_published_at=datetime(2026, 6, 1, 0, 0, 0, tzinfo=UTC),
        acquired_at=datetime(2026, 6, 1, 1, 0, 0, tzinfo=UTC),
        available_at=datetime(2026, 6, 1, 2, 0, 0, tzinfo=UTC),
        effective_from=datetime(2026, 6, 1, 0, 0, 0, tzinfo=UTC),
        effective_until=datetime(2026, 7, 1, 0, 0, 0, tzinfo=UTC),
        marker_place_id="PLC-R01-ELIG",
        marker_place_name="R01 Eligible Place",
        extra_hub_id="NET-R01-ELIG",
        extra_hub_label="R01 Eligible Hub",
        edge_length_delta_meters=1.0,
    )
    acq_after_bundle = _make_distinguishable_variant_bundle(
        verified_bundle,
        dataset_version="2026.06.15-acq-late",
        source_published_at=datetime(2026, 6, 1, 0, 0, 0, tzinfo=UTC),
        acquired_at=datetime(2026, 6, 15, 0, 0, 0, tzinfo=UTC),
        available_at=datetime(2026, 6, 15, 1, 0, 0, tzinfo=UTC),
        effective_from=datetime(2026, 6, 1, 0, 0, 0, tzinfo=UTC),
        marker_place_id="PLC-R01-ACQ",
        marker_place_name="R01 Late Acq Place",
        extra_hub_id="NET-R01-ACQ",
        extra_hub_label="R01 Late Acq Hub",
        edge_length_delta_meters=2.0,
    )
    multi_svc = GeographyService(bundles=(eligible_bundle, acq_after_bundle))
    elig_id = eligible_bundle.manifest.dataset_version_id
    acq_id = acq_after_bundle.manifest.dataset_version_id

    # Cutoff 2026-06-10: eligible_bundle IS eligible, acq_after_bundle was acquired AFTER cutoff
    t_mid = datetime(2026, 6, 10, 0, 0, 0, tzinfo=UTC)
    m_ok, t_ok = multi_svc.resolve_dataset(dataset_version_id=elig_id, as_of=t_mid)
    assert m_ok is not None and m_ok.dataset_version_id == elig_id
    assert t_ok.reference_temporality == "point_in_time_available"
    assert t_ok.historical_existence_unproven is False

    # Asking explicitly for acq_id at t_mid MUST return None (NEVER substitute eligible_bundle!)
    m_no_sub, t_no_sub = multi_svc.resolve_dataset(dataset_version_id=acq_id, as_of=t_mid)
    assert m_no_sub is None
    assert t_no_sub.reference_temporality == "historical_reference_unavailable"
    assert "acquired_at after cutoff" in t_no_sub.note

    # Exact boundaries on eligible_bundle:
    # - available_at == as_of -> ELIGIBLE
    # - available_at - 1us -> INELIGIBLE
    # - effective_until - 1us -> ELIGIBLE
    # - effective_until == as_of (half-open) -> INELIGIBLE
    t_avail = eligible_bundle.manifest.available_at
    t_until = eligible_bundle.manifest.effective_until
    assert t_until is not None
    assert multi_svc.resolve_dataset(dataset_version_id=elig_id, as_of=t_avail)[0] is not None
    assert multi_svc.resolve_dataset(dataset_version_id=elig_id, as_of=t_avail - timedelta(microseconds=1))[0] is None
    assert multi_svc.resolve_dataset(dataset_version_id=elig_id, as_of=t_until - timedelta(microseconds=1))[0] is not None
    m_exp_end, t_exp_end = multi_svc.resolve_dataset(dataset_version_id=elig_id, as_of=t_until)
    assert m_exp_end is None
    assert t_exp_end.reference_temporality == "historical_reference_unavailable"
    assert "effective_until" in t_exp_end.note


def test_r01_live_postgis_explicit_version_historical_eligibility_staged_imported_and_retrospective(
    pg_p05a_cluster: dict,
    verified_bundle,
) -> None:
    admin_eng: Engine = pg_p05a_cluster["engines"]["admin"]
    reader_eng: Engine = pg_p05a_cluster["engines"]["reader"]
    with admin_eng.begin() as conn:
        conn.execute(text("TRUNCATE geography.dataset_versions RESTART IDENTITY CASCADE"))

    v1_avail = verified_bundle.manifest.available_at
    clock_now = [v1_avail + timedelta(minutes=10)]
    admin_repo = GeographyAdminRepository(admin_eng, clock=lambda: clock_now[0])
    reader_repo = GeographyReadRepository(reader_eng)
    db_svc = GeographyService.from_repository(reader_repo)

    # Import and activate V1 at t1 = v1_avail + 10m
    t1 = clock_now[0]
    v1_id = verified_bundle.manifest.dataset_version_id
    admin_repo.import_bundle(verified_bundle, activate=True)

    # Stage V2 at t2 = t1 + 5m (activate=False; manifest claims availability at v1_avail)
    clock_now[0] = t1 + timedelta(minutes=5)
    t2 = clock_now[0]
    v2_staged = _make_distinguishable_variant_bundle(
        verified_bundle,
        dataset_version="2026.12.30-r2-staged",
        available_at=v1_avail,
        effective_from=verified_bundle.manifest.effective_from,
        marker_place_id="PLC-R01-STAGED",
        marker_place_name="R01 Staged Place",
        extra_hub_id="NET-R01-STAGED",
        extra_hub_label="R01 Staged Hub",
        edge_length_delta_meters=1.0,
    )
    v2_id = v2_staged.manifest.dataset_version_id
    admin_repo.import_bundle(v2_staged, activate=False)

    # Import & activate V3 later at t3 = t2 + 10m (imported AFTER t2!)
    clock_now[0] = t2 + timedelta(minutes=10)
    t3 = clock_now[0]
    v3_late = _make_distinguishable_variant_bundle(
        verified_bundle,
        dataset_version="2026.12.30-r3-late",
        available_at=v1_avail,
        effective_from=verified_bundle.manifest.effective_from,
        marker_place_id="PLC-R01-LATE",
        marker_place_name="R01 Late Place",
        extra_hub_id="NET-R01-LATE",
        extra_hub_label="R01 Late Hub",
        edge_length_delta_meters=2.0,
    )
    v3_id = v3_late.manifest.dataset_version_id
    admin_repo.import_bundle(v3_late, activate=True)

    # A. Administrative inspection of staged V2 (as_of=None) STILL works explicitly
    m_insp, t_insp = db_svc.resolve_dataset(dataset_version_id=v2_id)
    assert m_insp is not None and m_insp.dataset_version_id == v2_id
    assert t_insp.reference_temporality == "explicit_version_pinned"

    # B. Explicit staged V2 during historical assessment (as_of=t3) -> INELIGIBLE (never activated!)
    m_st_hist, t_st_hist = db_svc.resolve_dataset(dataset_version_id=v2_id, as_of=t3)
    assert m_st_hist is None
    assert t_st_hist.reference_temporality == "historical_reference_unavailable"
    assert "not operationally activated" in t_st_hist.note
    assert db_svc.route(MUENSTER_HBF, DORTMUND_HBF, dataset_version_id=v2_id, as_of=t3).status == "dataset_unavailable"

    # C. Explicit V3 imported/activated at t3 queried at earlier cutoff t2 -> INELIGIBLE (never substitutes V1!)
    m_late_hist, t_late_hist = db_svc.resolve_dataset(dataset_version_id=v3_id, as_of=t2)
    assert m_late_hist is None
    assert t_late_hist.reference_temporality == "historical_reference_unavailable"
    assert "imported_at after cutoff" in t_late_hist.note

    # D. Explicit V1 at exact boundary t1 -> ELIGIBLE (imported_at == activated_at == t1)
    m_v1_exact, t_v1_exact = db_svc.resolve_dataset(dataset_version_id=v1_id, as_of=t1)
    assert m_v1_exact is not None and m_v1_exact.dataset_version_id == v1_id
    assert t_v1_exact.reference_temporality == "point_in_time_available"
    assert t_v1_exact.historical_existence_unproven is False
    # 1 microsecond before t1 -> INELIGIBLE
    assert db_svc.resolve_dataset(dataset_version_id=v1_id, as_of=t1 - timedelta(microseconds=1))[0] is None

    # E. Explicit retrospective permission on V3 at t2 -> retrospective_modern_extract + unproven=True
    m_retro, t_retro = db_svc.resolve_dataset(
        dataset_version_id=v3_id, as_of=t2, allow_retrospective_reference=True
    )
    assert m_retro is not None and m_retro.dataset_version_id == v3_id
    assert t_retro.reference_temporality == "retrospective_modern_extract"
    assert t_retro.historical_existence_unproven is True
    assert t_retro.requested_as_of == t2


# ===========================================================================
# R-02 — Trusted Platform Import and Activation Times (LIVE PostGIS)
# ===========================================================================


def test_r02_live_postgis_trusted_platform_clock_replay_future_and_concurrency(
    pg_p05a_cluster: dict,
    verified_bundle,
) -> None:
    admin_eng: Engine = pg_p05a_cluster["engines"]["admin"]
    reader_eng: Engine = pg_p05a_cluster["engines"]["reader"]
    with admin_eng.begin() as conn:
        conn.execute(text("TRUNCATE geography.dataset_versions RESTART IDENTITY CASCADE"))

    v1_avail = verified_bundle.manifest.available_at
    clock_lock = threading.Lock()
    clock_now = [v1_avail + timedelta(hours=1)]

    def _clock() -> datetime:
        with clock_lock:
            return clock_now[0]

    def _set_clock(dt: datetime) -> datetime:
        with clock_lock:
            clock_now[0] = dt
            return clock_now[0]

    admin_repo = GeographyAdminRepository(admin_eng, clock=_clock)
    reader_repo = GeographyReadRepository(reader_eng)
    db_svc = GeographyService.from_repository(reader_repo)

    t1 = _clock()
    v1_id = verified_bundle.manifest.dataset_version_id

    # 1. Direct backdated AND direct future imported_at arguments rejected before any DB write
    with pytest.raises(ValueError, match="Caller-supplied imported_at is prohibited"):
        admin_repo.import_bundle(verified_bundle, imported_at=t1 - timedelta(days=30))
    with pytest.raises(ValueError, match="Caller-supplied imported_at is prohibited"):
        admin_repo.import_bundle(verified_bundle, imported_at=t1 + timedelta(days=30))
    assert reader_repo.list_dataset_versions() == ()

    # 2. Future-effective activated_at rejected (cannot become active before its effective time!)
    with pytest.raises(ValueError, match="Future-effective activated_at"):
        admin_repo.import_bundle(verified_bundle, activate=True, activated_at=t1 + timedelta(hours=2))
    assert reader_repo.list_dataset_versions() == ()

    # 3. Ordinary caller backdated activated_at rejected without HistoricalGeographyReplayContext
    with pytest.raises(ValueError, match="Backdated activated_at"):
        admin_repo.import_bundle(verified_bundle, activate=True, activated_at=t1 - timedelta(minutes=5))
    assert reader_repo.list_dataset_versions() == ()

    # 4. Normal import of V1 stamps imported_at == activated_at == recorded_at == trusted t1
    out1 = admin_repo.import_bundle(verified_bundle, activate=True)
    assert out1.status == "imported" and out1.is_active is True
    _, v1_sum = reader_repo.get_dataset_record(v1_id)
    assert v1_sum.imported_at == t1
    assert v1_sum.activated_at == t1
    hist1 = reader_repo.list_activation_history()
    assert len(hist1) == 1
    assert hist1[0].activated_at == t1 and hist1[0].recorded_at == t1

    # Repeated idempotent import at later clock time preserves original imported_at & history
    _set_clock(t1 + timedelta(minutes=5))
    out1_dup = admin_repo.import_bundle(verified_bundle, activate=True)
    assert out1_dup.status == "already_imported"
    assert reader_repo.get_dataset_record(v1_id)[1].imported_at == t1
    assert len(reader_repo.list_activation_history()) == 1

    # 5. Backdated source metadata (2025) staged at t2, then activated via repeat import at t3
    t2 = _set_clock(t1 + timedelta(minutes=15))
    v2_backdated_src = _make_distinguishable_variant_bundle(
        verified_bundle,
        dataset_version="2025.05.01-backdated-src",
        source_published_at=datetime(2025, 5, 1, 0, 0, 0, tzinfo=UTC),
        acquired_at=datetime(2025, 5, 1, 1, 0, 0, tzinfo=UTC),
        available_at=datetime(2025, 5, 1, 2, 0, 0, tzinfo=UTC),
        effective_from=datetime(2025, 5, 1, 0, 0, 0, tzinfo=UTC),
        marker_place_id="PLC-R02-V2",
        marker_place_name="R02 Backdated Source Place",
        extra_hub_id="NET-R02-V2",
        extra_hub_label="R02 V2 Hub",
        edge_length_delta_meters=1.0,
    )
    v2_id = v2_backdated_src.manifest.dataset_version_id
    # Stage with activate=False (rejects activated_at when activate=False)
    with pytest.raises(ValueError, match="activate=False"):
        admin_repo.import_bundle(v2_backdated_src, activate=False, activated_at=t2)
    admin_repo.import_bundle(v2_backdated_src, activate=False)
    _, v2_sum = reader_repo.get_dataset_record(v2_id)
    assert v2_sum.imported_at == t2  # Trusted clock t2, NOT 2025 source metadata!
    assert v2_sum.activated_at is None

    # Staged version re-import with activate=True at t3 preserves imported_at=t2 & stamps recorded_at=t3
    t3 = _set_clock(t2 + timedelta(minutes=10))
    # Direct future activated_at on activate_version also rejected
    with pytest.raises(ValueError, match="Future-effective activated_at"):
        admin_repo.activate_version(v2_id, activated_at=t3 + timedelta(minutes=1))
    out2_act = admin_repo.import_bundle(v2_backdated_src, activate=True)
    assert out2_act.status == "already_imported" and out2_act.is_active is True
    _, v2_sum_after = reader_repo.get_dataset_record(v2_id)
    assert v2_sum_after.imported_at == t2
    assert v2_sum_after.activated_at == t3
    hist_v2 = reader_repo.list_activation_history()[-1]
    assert hist_v2.dataset_version_id == v2_id
    assert hist_v2.activated_at == t3 and hist_v2.recorded_at == t3

    # Exact activation/recording cutoff boundary:
    # - t3 - 1us -> still resolves V1 (V2 was not recorded/activated yet!)
    # - t3       -> resolves V2!
    assert db_svc.resolve_dataset(as_of=t3 - timedelta(microseconds=1))[0].dataset_version_id == v1_id  # type: ignore[union-attr]
    assert db_svc.resolve_dataset(as_of=t3)[0].dataset_version_id == v2_id  # type: ignore[union-attr]

    # 6. Authorized HistoricalGeographyReplayContext: backdated activated_at allowed,
    #    but recorded_at MUST still be stamped unconditionally as trusted platform clock t4!
    t4 = _set_clock(t3 + timedelta(minutes=10))
    v3_replay = _make_distinguishable_variant_bundle(
        verified_bundle,
        dataset_version="2025.04.01-replay",
        source_published_at=datetime(2025, 4, 1, 0, 0, 0, tzinfo=UTC),
        acquired_at=datetime(2025, 4, 1, 1, 0, 0, tzinfo=UTC),
        available_at=datetime(2025, 4, 1, 2, 0, 0, tzinfo=UTC),
        effective_from=datetime(2025, 4, 1, 0, 0, 0, tzinfo=UTC),
        marker_place_id="PLC-R02-V3",
        marker_place_name="R02 Replay Place",
        extra_hub_id="NET-R02-V3",
        extra_hub_label="R02 V3 Hub",
        edge_length_delta_meters=2.0,
    )
    v3_id = v3_replay.manifest.dataset_version_id
    replay_ctx = HistoricalGeographyReplayContext(
        authorized_by="ROLE-GEO-ADMIN",
        reason="authorized_historical_audit_replay",
        replayed_at=t4,
    )
    # Historical effective activation claims t1 + 1m (before t3!), recorded at t4!
    admin_repo.import_bundle(
        v3_replay,
        activate=True,
        activated_at=t1 + timedelta(minutes=1),
        replay_context=replay_ctx,
    )
    _, v3_sum = reader_repo.get_dataset_record(v3_id)
    assert v3_sum.imported_at == t4  # Actual platform import time t4
    assert v3_sum.activated_at == t1 + timedelta(minutes=1)
    hist_v3 = reader_repo.list_activation_history()[-1]
    assert hist_v3.activated_at == t1 + timedelta(minutes=1)
    assert hist_v3.recorded_at == t4  # NEVER backdated to activated_at!

    # Crucial guarantee: historical lookup at t1 + 2m (BEFORE t4) MUST STILL resolve V1,
    # NEVER V3, because V3 was not known to the platform until t4!
    assert db_svc.resolve_dataset(as_of=t1 + timedelta(minutes=2))[0].dataset_version_id == v1_id  # type: ignore[union-attr]

    # 7. Explicit rollback to V1 at t5, then deactivation at t6 (rejecting future deactivated_at)
    t5 = _set_clock(t4 + timedelta(minutes=10))
    assert admin_repo.activate_version(v1_id, is_rollback=True) is True
    assert db_svc.resolve_dataset(as_of=t5)[0].dataset_version_id == v1_id  # type: ignore[union-attr]

    t6 = _set_clock(t5 + timedelta(minutes=10))
    with pytest.raises(ValueError, match="Future-effective deactivated_at"):
        admin_repo.deactivate_active_version(deactivated_at=t6 + timedelta(seconds=1))
    assert admin_repo.deactivate_active_version() == v1_id
    # Before deactivation (t6 - 1us) -> V1; at/after deactivation (t6) -> unavailable!
    assert db_svc.resolve_dataset(as_of=t6 - timedelta(microseconds=1))[0].dataset_version_id == v1_id  # type: ignore[union-attr]
    m_after_deact, t_after_deact = db_svc.resolve_dataset(as_of=t6)
    assert m_after_deact is None
    assert t_after_deact.reference_temporality == "historical_reference_unavailable"

    # 8. Concurrent activation ordering under advisory lock yields strictly non-decreasing recorded_at
    _set_clock(t6 + timedelta(minutes=5))
    tick_lock = threading.Lock()
    tick_time = [_clock()]

    def _monotonic_clock() -> datetime:
        with tick_lock:
            tick_time[0] = tick_time[0] + timedelta(seconds=1)
            return tick_time[0]

    conc_admin = GeographyAdminRepository(admin_eng, clock=_monotonic_clock)
    barrier = threading.Barrier(2)

    def _worker(target_list: list[str]) -> None:
        barrier.wait(timeout=10)
        for dv in target_list:
            conc_admin.activate_version(dv)

    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(_worker, [v1_id, v2_id, v1_id, v2_id])
        f2 = pool.submit(_worker, [v2_id, v1_id, v2_id, v1_id])
        f1.result()
        f2.result()

    all_hist = reader_repo.list_activation_history()
    # Serialized advisory-locked writes have strictly non-decreasing recorded_at in id order
    by_id = sorted(all_hist, key=lambda r: r.history_id)
    assert all(
        by_id[i].recorded_at <= by_id[i + 1].recorded_at for i in range(len(by_id) - 1)
    )


# ===========================================================================
# R-03 — Deterministic Observation Ordering & Source-Scoped Identity
# ===========================================================================


def test_r03_deterministic_observation_ordering_permutations_simultaneous_and_duplicates(
    geo_service: GeographyService,
) -> None:
    t0 = datetime(2027, 1, 1, 9, 0, 0, tzinfo=UTC)
    t1 = datetime(2027, 1, 1, 10, 30, 0, tzinfo=UTC)
    t2 = datetime(2027, 1, 1, 12, 0, 0, tzinfo=UTC)
    as_of = datetime(2027, 1, 1, 13, 0, 0, tzinfo=UTC)
    scope = GeographicAssessmentScope(tenant_id="DEMO", trace_id="TR-R03", subject_ref="S-R03")

    # 1. Exact reproduction: same timestamps & event_id across distinct sources (London vs Singapore)
    net_a = ObservationRecord(
        tenant_id="DEMO",
        source="source-alpha",
        event_id="EV-SAME",
        event_type="network.endpoint",
        occurred_at=t0,
        received_at=t0,
        available_at=t0,
        trace_id="TR-R03",
        subject_ref="S-R03",
        endpoint_label="London",
        proxy_signal="possible",
        physical_position_established=False,
    )
    net_b = ObservationRecord(
        tenant_id="DEMO",
        source="source-beta",
        event_id="EV-SAME",
        event_type="network.endpoint",
        occurred_at=t0,
        received_at=t0,
        available_at=t0,
        trace_id="TR-R03",
        subject_ref="S-R03",
        endpoint_label="Singapore",
        proxy_signal="possible",
        physical_position_established=False,
    )
    net_c = ObservationRecord(
        tenant_id="DEMO",
        source="source-gamma",
        event_id="EV-SAME",
        event_type="network.endpoint",
        occurred_at=t0,
        received_at=t0,
        available_at=t0,
        trace_id="TR-R03",
        subject_ref="S-R03",
        endpoint_label="Tokyo",
        proxy_signal="possible",
        physical_position_established=False,
    )

    ab = geo_service.assess_observations_context([net_a, net_b], scope=scope, as_of=as_of)
    ba = geo_service.assess_observations_context([net_b, net_a], scope=scope, as_of=as_of)
    assert ab.model_dump_json() == ba.model_dump_json()
    assert ab.eligible_observation_count == 2
    assert len(ab.network_endpoint_separations) == 1
    sep0 = ab.network_endpoint_separations[0]
    assert sep0.temporal_relation == "simultaneous_undirected"
    assert sep0.establishes_physical_travel is False
    assert sep0.origin_endpoint_label == "London"
    assert sep0.destination_endpoint_label == "Singapore"
    assert ab.missing_location_source_event_refs == ("source-alpha:EV-SAME", "source-beta:EV-SAME")

    # Even if labels are reversed vs source order (source-alpha=Singapore, source-beta=London),
    # simultaneous undirected canonicalization is symmetric by label (London <-> Singapore)!
    net_a_sg = net_a.model_copy(update={"endpoint_label": "Singapore"})
    net_b_lon = net_b.model_copy(update={"endpoint_label": "London"})
    rev_lbl = geo_service.assess_observations_context([net_a_sg, net_b_lon], scope=scope, as_of=as_of)
    assert rev_lbl.network_endpoint_separations[0].temporal_relation == "simultaneous_undirected"
    assert rev_lbl.network_endpoint_separations[0].origin_endpoint_label == "London"
    assert rev_lbl.network_endpoint_separations[0].destination_endpoint_label == "Singapore"

    # All 6 permutations of 3 simultaneous colliding-event-id network records are byte-identical!
    perm_jsons = {
        geo_service.assess_observations_context(list(perm), scope=scope, as_of=as_of).model_dump_json()
        for perm in itertools.permutations([net_a, net_b, net_c])
    }
    assert len(perm_jsons) == 1

    # 2. Simultaneous physical observations across distinct sources with colliding event_id
    #    NEVER establish physical travel despite deterministic tie-breaking!
    phys_sim_1 = _make_obs(
        event_id="EV-PHYS-SAME",
        trace_id="TR-R03",
        subject_ref="S-R03",
        occurred_at=t0,
        received_at=t0,
        available_at=t0,
        lat=MUENSTER_HBF.latitude,
        lon=MUENSTER_HBF.longitude,
    ).model_copy(update={"source": "gps-feed-a"})
    phys_sim_2 = _make_obs(
        event_id="EV-PHYS-SAME",
        trace_id="TR-R03",
        subject_ref="S-R03",
        occurred_at=t0,
        received_at=t0,
        available_at=t0,
        lat=DORTMUND_HBF.latitude,
        lon=DORTMUND_HBF.longitude,
    ).model_copy(update={"source": "gps-feed-b"})
    ps_12 = geo_service.assess_observations_context([phys_sim_1, phys_sim_2], scope=scope, as_of=as_of)
    ps_21 = geo_service.assess_observations_context([phys_sim_2, phys_sim_1], scope=scope, as_of=as_of)
    assert ps_12.model_dump_json() == ps_21.model_dump_json()
    assert ps_12.physical_travel_status == "unestablished"
    assert ps_12.contextual_road_route is None
    assert ps_12.physical_travel_assessments[0].earlier_source == "gps-feed-a"
    assert ps_12.physical_travel_assessments[0].later_source == "gps-feed-b"
    assert "NON_STRICT_CHRONOLOGICAL_ORDER" in ps_12.physical_travel_assessments[0].suppression_reasons

    # 3. Multiple eligible physical pairs + mixed network observations: ALL 24 permutations byte-identical!
    phys_t1 = _make_obs(
        event_id="EV-P-T1",
        trace_id="TR-R03",
        subject_ref="S-R03",
        occurred_at=t1,
        lat=DORTMUND_HBF.latitude,
        lon=DORTMUND_HBF.longitude,
    ).model_copy(update={"source": "gps-feed-a"})
    phys_t2 = _make_obs(
        event_id="EV-P-T2",
        trace_id="TR-R03",
        subject_ref="S-R03",
        occurred_at=t2,
        lat=MUENSTER_HBF.latitude,
        lon=MUENSTER_HBF.longitude,
    ).model_copy(update={"source": "gps-feed-b"})
    mixed_set = [net_a, net_b, phys_sim_1, phys_t1]
    mixed_outputs = {
        geo_service.assess_observations_context(list(p), scope=scope, as_of=as_of).model_dump_json()
        for p in itertools.permutations(mixed_set)
    }
    assert len(mixed_outputs) == 1
    mixed_sample = geo_service.assess_observations_context(mixed_set, scope=scope, as_of=as_of)
    assert mixed_sample.physical_travel_status == "observed_physical"
    assert mixed_sample.contextual_road_route is not None
    assert mixed_sample.contextual_road_route.status == "connected"

    # Multiple chronological physical pairs select identical contextual route across all permutations
    phys_multi = [phys_sim_1, phys_t1, phys_t2]
    multi_outputs = {
        geo_service.assess_observations_context(
            list(p), scope=scope, as_of=as_of, max_observations=3, max_pair_assessments=3
        ).model_dump_json()
        for p in itertools.permutations(phys_multi)
    }
    assert len(multi_outputs) == 1

    # 4. Duplicate deliveries (same tenant, source, event_id):
    #    - Identical logical replay (even with later available_at) deduplicates deterministically
    net_a_replay = net_a.model_copy(
        update={
            "received_at": t0 + timedelta(seconds=10),
            "available_at": t0 + timedelta(seconds=15),
        }
    )
    dup_fwd = geo_service.assess_observations_context([net_a, net_a_replay, net_b], scope=scope, as_of=as_of)
    dup_rev = geo_service.assess_observations_context([net_b, net_a_replay, net_a], scope=scope, as_of=as_of)
    assert dup_fwd.model_dump_json() == dup_rev.model_dump_json()
    assert dup_fwd.model_dump_json() == ab.model_dump_json()
    assert dup_fwd.eligible_observation_count == 2

    #    - Conflicting logical duplicate for SAME (tenant, source, event_id) is explicitly rejected!
    net_a_conflict = net_a.model_copy(update={"endpoint_label": "Frankfurt am Main"})
    with pytest.raises(ValueError, match="Conflicting duplicate observation"):
        geo_service.assess_observations_context([net_a, net_a_conflict], scope=scope, as_of=as_of)


# ===========================================================================
# R-04 — Date-Independent Live PostGIS Regression Verification
# ===========================================================================


@pytest.mark.parametrize(
    "simulated_start_utc",
    [
        datetime(2026, 12, 30, 10, 0, 0, tzinfo=UTC),  # before legacy fixed cutoff
        datetime(2026, 12, 30, 18, 0, 0, tzinfo=UTC),  # after legacy fixed cutoff
        datetime(2028, 6, 15, 14, 30, 0, tzinfo=UTC),  # later calendar year
    ],
)
def test_r04_live_postgis_date_independence_across_simulated_execution_years(
    pg_p05a_cluster: dict,
    verified_bundle,
    simulated_start_utc: datetime,
) -> None:
    """Verify historical V1-before-V2 isolation and rollback identically in any execution year."""
    admin_eng: Engine = pg_p05a_cluster["engines"]["admin"]
    reader_eng: Engine = pg_p05a_cluster["engines"]["reader"]
    with admin_eng.begin() as conn:
        conn.execute(text("TRUNCATE geography.dataset_versions RESTART IDENTITY CASCADE"))

    sim_clock = [simulated_start_utc]
    admin_repo = GeographyAdminRepository(admin_eng, clock=lambda: sim_clock[0])
    reader_repo = GeographyReadRepository(reader_eng)
    db_svc = GeographyService.from_repository(reader_repo)

    v1_id = verified_bundle.manifest.dataset_version_id
    assert admin_repo.import_bundle(verified_bundle, activate=True).is_active is True

    # Historical cutoff after V1 activation and strictly before V2 availability/import
    hist_cutoff = simulated_start_utc + timedelta(minutes=30)
    v2_avail = hist_cutoff + timedelta(hours=1)
    sim_clock[0] = v2_avail + timedelta(minutes=5)

    v2_bundle = _make_distinguishable_variant_bundle(
        verified_bundle,
        dataset_version="2028.06.16-r2",
        available_at=v2_avail,
        effective_from=v2_avail,
        marker_place_id="PLC-R04-V2",
        marker_place_name="R04 Future-Year V2 Beacon",
        extra_hub_id="NET-R04-V2",
        extra_hub_label="R04 V2 Hub",
        edge_length_delta_meters=1.0,
    )
    v2_id = v2_bundle.manifest.dataset_version_id
    assert admin_repo.import_bundle(v2_bundle, activate=True).is_active is True

    # Current operational query resolves V2
    assert db_svc.lookup_coordinate(MUENSTER_HBF).dataset_version_id == v2_id
    assert db_svc.lookup_coordinate(MUENSTER_HBF).nearest_public_places[0].place.place_id == "PLC-R04-V2"

    # Historical cutoff resolves V1 cleanly regardless of whether execution year is 2026 or 2028!
    hist_m, hist_t = db_svc.resolve_dataset(as_of=hist_cutoff)
    assert hist_m is not None and hist_m.dataset_version_id == v1_id
    assert hist_t.reference_temporality == "point_in_time_available"
    assert db_svc.lookup_coordinate(MUENSTER_HBF, as_of=hist_cutoff).nearest_public_places[0].place.place_id != "PLC-R04-V2"

    # Rollback to V1 restores V1 consistently
    sim_clock[0] = sim_clock[0] + timedelta(minutes=5)
    assert admin_repo.activate_version(v1_id, is_rollback=True) is True
    assert db_svc.get_active_manifest().dataset_version_id == v1_id
    assert db_svc.lookup_coordinate(MUENSTER_HBF).nearest_public_places[0].place.place_id != "PLC-R04-V2"


# ===========================================================================
# F-01 — Operational and Historical Activation Consistency (LIVE PostGIS)
# ===========================================================================


def test_f01_live_postgis_replay_timeline_boundaries_rollback_deactivation_and_all_interfaces(
    pg_p05a_cluster: dict,
    verified_bundle,
) -> None:
    """Verify operational & historical activation agreement across the exact F-01 timeline."""
    admin_eng: Engine = pg_p05a_cluster["engines"]["admin"]
    reader_eng: Engine = pg_p05a_cluster["engines"]["reader"]
    with admin_eng.begin() as conn:
        conn.execute(text("TRUNCATE geography.dataset_versions RESTART IDENTITY CASCADE"))

    # Exact synthetic UTC timeline from F-01 review
    t_base = datetime(2026, 12, 30, 9, 20, 0, tzinfo=UTC)
    t_eff_src = datetime(2025, 11, 12, 0, 0, 0, tzinfo=UTC)
    t_v1 = datetime(2026, 12, 30, 10, 1, 0, tzinfo=UTC)
    t_v2 = datetime(2026, 12, 30, 10, 26, 0, tzinfo=UTC)
    t_v3_stage = datetime(2026, 12, 30, 10, 30, 0, tzinfo=UTC)
    t_v3_eff = datetime(2026, 12, 30, 10, 2, 0, tzinfo=UTC)
    t_v3_rec = datetime(2026, 12, 30, 10, 36, 0, tzinfo=UTC)
    t_rb_v1 = datetime(2026, 12, 30, 10, 40, 0, tzinfo=UTC)
    t_deact = datetime(2026, 12, 30, 10, 45, 0, tzinfo=UTC)
    t_react_v2 = datetime(2026, 12, 30, 10, 50, 0, tzinfo=UTC)
    t_react_v1_replay = datetime(2026, 12, 30, 10, 52, 0, tzinfo=UTC)

    sim_clock = [t_v1]
    admin_repo = GeographyAdminRepository(admin_eng, clock=lambda: sim_clock[0])
    reader_repo = GeographyReadRepository(reader_eng)
    svc = GeographyService.from_repository(reader_repo)

    # Three meaningfully distinguishable datasets (distinct places, network hubs, and road lengths)
    v1_bundle = verified_bundle
    v1_id = v1_bundle.manifest.dataset_version_id
    v2_bundle = _make_distinguishable_variant_bundle(
        verified_bundle,
        dataset_version="2026.12.30-f01-v2",
        source_published_at=t_eff_src,
        acquired_at=t_base,
        available_at=t_base,
        effective_from=t_eff_src,
        marker_place_id="PLC-F01-V2",
        marker_place_name="F01 V2 Beacon",
        extra_hub_id="NET-F01-V2",
        extra_hub_label="F01 V2 Hub",
        edge_length_delta_meters=1.0,
    )
    v2_id = v2_bundle.manifest.dataset_version_id
    v3_bundle = _make_distinguishable_variant_bundle(
        verified_bundle,
        dataset_version="2026.12.30-f01-v3",
        source_published_at=t_eff_src,
        acquired_at=t_base,
        available_at=t_base,
        effective_from=t_eff_src,
        marker_place_id="PLC-F01-V3",
        marker_place_name="F01 V3 Beacon",
        extra_hub_id="NET-F01-V3",
        extra_hub_label="F01 V3 Hub",
        edge_length_delta_meters=2.0,
    )
    v3_id = v3_bundle.manifest.dataset_version_id

    # 0. No active version & no historically eligible version
    with pytest.raises(NoActiveDatasetError):
        svc.get_active_manifest()
    assert svc.resolve_dataset(as_of=t_v1)[0] is None

    # 1. Sequential activation of V1 (10:01) and V2 (10:26)
    assert admin_repo.import_bundle(v1_bundle, activate=True).is_active is True
    v1_dist = svc.route(MUENSTER_HBF, DORTMUND_HBF).road_distance_meters
    assert v1_dist is not None

    # Repeated idempotent import & activation of V1 adds zero extra history rows
    assert admin_repo.import_bundle(v1_bundle, activate=True).status == "already_imported"
    assert admin_repo.activate_version(v1_id) is False
    assert len(reader_repo.list_activation_history()) == 1

    sim_clock[0] = t_v2
    assert admin_repo.import_bundle(v2_bundle, activate=True).is_active is True
    v2_dist = svc.route(MUENSTER_HBF, DORTMUND_HBF).road_distance_meters
    assert v2_dist is not None and v2_dist > v1_dist

    # 2. Stage V3 at 10:30 without activating it -> V2 stays operational and historical
    sim_clock[0] = t_v3_stage
    assert admin_repo.import_bundle(v3_bundle, activate=False).is_active is False
    assert svc.get_active_manifest().dataset_version_id == v2_id
    assert svc.lookup_coordinate(MUENSTER_HBF, as_of=t_v3_stage).dataset_version_id == v2_id
    # Explicit pin of staged V3 at historical cutoff 10:30 is ineligible (R-01 preserved)
    assert svc.resolve_dataset(dataset_version_id=v3_id, as_of=t_v3_stage)[0] is None

    # 3. Authorized V3 replay at 10:36 with earlier effective activation 10:02
    sim_clock[0] = t_v3_rec
    replay_ctx = HistoricalGeographyReplayContext(
        authorized_by="ROLE-GEO-ADMIN",
        reason="authorized_f01_replay",
        replayed_at=t_v3_rec,
    )
    assert (
        admin_repo.activate_version(v3_id, activated_at=t_v3_eff, replay_context=replay_ctx)
        is True
    )
    v3_dist = svc.route(MUENSTER_HBF, DORTMUND_HBF).road_distance_meters
    assert v3_dist is not None and v3_dist > v2_dist

    # 4-7. Verify exact F-01 historical timeline & microsecond boundaries (both IDs AND content!)
    # Before V1 (10:00:59.999999) -> unavailable
    assert svc.resolve_dataset(as_of=t_v1 - timedelta(microseconds=1))[0] is None

    expected_timeline = [
        (t_v1, v1_id, None, v1_dist),
        (datetime(2026, 12, 30, 10, 3, 0, tzinfo=UTC), v1_id, None, v1_dist),
        (t_v2, v2_id, "PLC-F01-V2", v2_dist),
        (datetime(2026, 12, 30, 10, 35, 0, tzinfo=UTC), v2_id, "PLC-F01-V2", v2_dist),
        (t_v3_rec - timedelta(microseconds=1), v2_id, "PLC-F01-V2", v2_dist),
        (t_v3_rec, v3_id, "PLC-F01-V3", v3_dist),
        (datetime(2026, 12, 30, 10, 37, 0, tzinfo=UTC), v3_id, "PLC-F01-V3", v3_dist),
    ]
    for cutoff_dt, exp_dv, exp_marker_pid, exp_dist in expected_timeline:
        m, t_res = svc.resolve_dataset(as_of=cutoff_dt)
        assert m is not None and m.dataset_version_id == exp_dv, f"Mismatch at {cutoff_dt}"
        assert t_res.reference_temporality == "point_in_time_available"
        lk = svc.lookup_coordinate(MUENSTER_HBF, as_of=cutoff_dt)
        assert lk.dataset_version_id == exp_dv
        top_pid = lk.nearest_public_places[0].place.place_id
        if exp_marker_pid is None:
            assert top_pid not in {"PLC-F01-V2", "PLC-F01-V3"}
        else:
            assert top_pid == exp_marker_pid
        rt = svc.route(MUENSTER_HBF, DORTMUND_HBF, as_of=cutoff_dt)
        assert rt.status == "connected" and rt.dataset_version_id == exp_dv
        assert rt.road_distance_meters == exp_dist

    # Confirm V3 resolution preserves BOTH effective activation (10:02) AND recording time (10:36)
    _, t_v3_at_rec = svc.resolve_dataset(as_of=t_v3_rec)
    assert t_v3_at_rec.dataset_activated_at == t_v3_eff
    assert t_v3_at_rec.dataset_activation_recorded_at == t_v3_rec

    # 8 & 21. Agreement across ALL service interfaces at the current operational moment (V3)
    assert svc.get_active_manifest().dataset_version_id == v3_id
    cur_lk = svc.lookup_coordinate(MUENSTER_HBF)
    hist_lk = svc.lookup_coordinate(MUENSTER_HBF, as_of=t_v3_rec)
    assert cur_lk.dataset_version_id == hist_lk.dataset_version_id == v3_id
    assert cur_lk.nearest_public_places[0].place.place_id == "PLC-F01-V3"
    assert any(p.place_id == "PLC-F01-V3" for p in svc.list_public_places())
    assert svc.resolve_network_endpoint("F01 V3 Hub") is not None
    assert svc.resolve_network_endpoint("F01 V2 Hub") is None
    assert svc.get_road_graph().dataset_version_id == v3_id
    cur_rt = svc.route(MUENSTER_HBF, DORTMUND_HBF)
    assert cur_rt.dataset_version_id == v3_id and cur_rt.road_distance_meters == v3_dist

    obs_scope = GeographicAssessmentScope(tenant_id="DEMO", trace_id="F01-TR", subject_ref="S-F01")
    obs_pair = [
        _make_obs(
            event_id="EV-F01-1",
            trace_id="F01-TR",
            subject_ref="S-F01",
            occurred_at=datetime(2026, 12, 30, 9, 30, 0, tzinfo=UTC),
            lat=MUENSTER_HBF.latitude,
            lon=MUENSTER_HBF.longitude,
        ),
        _make_obs(
            event_id="EV-F01-2",
            trace_id="F01-TR",
            subject_ref="S-F01",
            occurred_at=datetime(2026, 12, 30, 10, 30, 0, tzinfo=UTC),
            lat=DORTMUND_HBF.latitude,
            lon=DORTMUND_HBF.longitude,
        ),
    ]
    ctx_at_1035 = svc.assess_observations_context(
        obs_pair, scope=obs_scope, as_of=datetime(2026, 12, 30, 10, 35, 0, tzinfo=UTC)
    )
    ctx_at_1036 = svc.assess_observations_context(obs_pair, scope=obs_scope, as_of=t_v3_rec)
    ctx_current = svc.assess_observations_context(obs_pair, scope=obs_scope)
    assert ctx_at_1035.dataset_version_id == v2_id
    assert ctx_at_1035.contextual_road_route is not None
    assert ctx_at_1035.contextual_road_route.road_distance_meters == v2_dist
    assert ctx_at_1036.dataset_version_id == ctx_current.dataset_version_id == v3_id
    assert ctx_at_1036.contextual_road_route is not None and ctx_current.contextual_road_route is not None
    assert (
        ctx_at_1036.contextual_road_route.road_distance_meters
        == ctx_current.contextual_road_route.road_distance_meters
        == v3_dist
    )

    scene_v3 = build_offline_viewer_scene(svc)
    assert scene_v3["dataset_version_id"] == v3_id
    assert any(p["place_id"] == "PLC-F01-V3" for p in scene_v3["public_places"])
    assert scene_v3["scenarios"][0]["route"]["dataset_version_id"] == v3_id
    assert scene_v3["scenarios"][0]["route"]["road_distance_meters"] == v3_dist

    # 18. Explicit pin eligibility & retrospective reference preserved for V3 before vs at 10:36
    assert svc.resolve_dataset(dataset_version_id=v3_id, as_of=t_v3_rec - timedelta(microseconds=1))[0] is None
    m_retro, t_retro = svc.resolve_dataset(
        dataset_version_id=v3_id,
        as_of=t_v3_rec - timedelta(microseconds=1),
        allow_retrospective_reference=True,
    )
    assert m_retro is not None and m_retro.dataset_version_id == v3_id
    assert t_retro.reference_temporality == "retrospective_modern_extract"
    assert t_retro.historical_existence_unproven is True
    assert svc.resolve_dataset(dataset_version_id=v3_id, as_of=t_v3_rec)[0].dataset_version_id == v3_id  # type: ignore[union-attr]

    # 9-10. Explicit rollback from V3 to V1 at 10:40
    sim_clock[0] = t_rb_v1
    assert admin_repo.activate_version(v1_id, is_rollback=True) is True
    assert svc.get_active_manifest().dataset_version_id == v1_id
    assert svc.resolve_dataset(as_of=t_rb_v1 - timedelta(microseconds=1))[0].dataset_version_id == v3_id  # type: ignore[union-attr]
    assert svc.resolve_dataset(as_of=t_rb_v1)[0].dataset_version_id == v1_id  # type: ignore[union-attr]
    assert svc.route(MUENSTER_HBF, DORTMUND_HBF, as_of=t_rb_v1).road_distance_meters == v1_dist
    assert build_offline_viewer_scene(svc)["scenarios"][0]["route"]["road_distance_meters"] == v1_dist

    # 11-12. Explicit deactivation at 10:45 (never resurrects V1/V2/V3!)
    sim_clock[0] = t_deact
    assert admin_repo.deactivate_active_version() == v1_id
    with pytest.raises(NoActiveDatasetError):
        svc.get_active_manifest()
    assert svc.resolve_dataset(as_of=t_deact - timedelta(microseconds=1))[0].dataset_version_id == v1_id  # type: ignore[union-attr]
    assert svc.resolve_dataset(as_of=t_deact)[0] is None
    assert svc.resolve_dataset(as_of=t_deact + timedelta(minutes=1))[0] is None
    # Explicit pin of deactivated V1 at 10:45 is also ineligible
    assert svc.resolve_dataset(dataset_version_id=v1_id, as_of=t_deact)[0] is None

    # 13. Reactivation following deactivation (V2 at 10:50; then V1 via backdated replay at 10:52)
    sim_clock[0] = t_react_v2
    assert admin_repo.activate_version(v2_id) is True
    assert svc.resolve_dataset(as_of=t_react_v2 - timedelta(microseconds=1))[0] is None
    assert svc.resolve_dataset(as_of=t_react_v2)[0].dataset_version_id == v2_id  # type: ignore[union-attr]
    assert svc.get_active_manifest().dataset_version_id == v2_id

    sim_clock[0] = t_react_v1_replay
    assert (
        admin_repo.activate_version(
            v1_id,
            activated_at=t_v1,
            replay_context=HistoricalGeographyReplayContext(
                authorized_by="ROLE-GEO-ADMIN",
                reason="reactivate_after_deact_replay",
                replayed_at=t_react_v1_replay,
            ),
        )
        is True
    )
    assert svc.get_active_manifest().dataset_version_id == v1_id
    assert svc.resolve_dataset(as_of=t_react_v1_replay - timedelta(microseconds=1))[0].dataset_version_id == v2_id  # type: ignore[union-attr]
    assert svc.resolve_dataset(as_of=t_react_v1_replay)[0].dataset_version_id == v1_id  # type: ignore[union-attr]
    assert svc.resolve_dataset(dataset_version_id=v1_id, as_of=t_react_v1_replay)[0].dataset_version_id == v1_id  # type: ignore[union-attr]


def test_f01_live_postgis_same_timestamp_tiebreak_effective_expiry_and_no_obsolete_fallback(
    pg_p05a_cluster: dict,
    verified_bundle,
) -> None:
    """Verify same-recording-timestamp tie-breaking and effective_until expiry without silent fallback."""
    admin_eng: Engine = pg_p05a_cluster["engines"]["admin"]
    reader_eng: Engine = pg_p05a_cluster["engines"]["reader"]
    with admin_eng.begin() as conn:
        conn.execute(text("TRUNCATE geography.dataset_versions RESTART IDENTITY CASCADE"))

    t_base = datetime(2026, 12, 30, 9, 20, 0, tzinfo=UTC)
    t_eff_src = datetime(2025, 11, 12, 0, 0, 0, tzinfo=UTC)
    t_same = datetime(2026, 12, 30, 10, 55, 0, tzinfo=UTC)
    t_same_deact = datetime(2026, 12, 30, 10, 56, 0, tzinfo=UTC)
    t_exp_act = datetime(2026, 12, 30, 11, 0, 0, tzinfo=UTC)
    t_exp_until = datetime(2026, 12, 30, 11, 10, 0, tzinfo=UTC)
    t_exp_rb = datetime(2026, 12, 30, 11, 15, 0, tzinfo=UTC)

    sim_clock = [t_same]
    admin_repo = GeographyAdminRepository(admin_eng, clock=lambda: sim_clock[0])
    reader_repo = GeographyReadRepository(reader_eng)
    svc = GeographyService.from_repository(reader_repo)

    v1_id = verified_bundle.manifest.dataset_version_id
    v2_bundle = _make_distinguishable_variant_bundle(
        verified_bundle,
        dataset_version="2026.12.30-tie-v2",
        source_published_at=t_eff_src,
        acquired_at=t_base,
        available_at=t_base,
        effective_from=t_eff_src,
        marker_place_id="PLC-TIE-V2",
        marker_place_name="Tie V2",
        extra_hub_id="NET-TIE-V2",
        extra_hub_label="Tie V2 Hub",
        edge_length_delta_meters=1.0,
    )
    v2_id = v2_bundle.manifest.dataset_version_id
    v3_expiring = _make_distinguishable_variant_bundle(
        verified_bundle,
        dataset_version="2026.12.30-expiring-v3",
        source_published_at=t_eff_src,
        acquired_at=t_base,
        available_at=t_base,
        effective_from=t_eff_src,
        effective_until=t_exp_until,
        marker_place_id="PLC-EXP-V3",
        marker_place_name="Expiring V3",
        extra_hub_id="NET-EXP-V3",
        extra_hub_label="Expiring V3 Hub",
        edge_length_delta_meters=2.0,
    )
    v3_id = v3_expiring.manifest.dataset_version_id

    # 1. Multiple transitions sharing the EXACT same trusted recording timestamp (10:55:00):
    #    V1 activated -> V2 activated -> V1 rolled back (all recorded_at == 10:55:00).
    #    Monotonic history_id tie-breaking selects V1 for BOTH current AND historical @ 10:55:00!
    admin_repo.import_bundle(verified_bundle, activate=True)
    admin_repo.import_bundle(v2_bundle, activate=True)
    admin_repo.activate_version(v1_id, is_rollback=True)

    hist_same = reader_repo.list_activation_history()
    assert len(hist_same) == 3
    assert all(h.recorded_at == t_same for h in hist_same)
    assert svc.get_active_manifest().dataset_version_id == v1_id
    assert svc.resolve_dataset(as_of=t_same)[0].dataset_version_id == v1_id  # type: ignore[union-attr]

    # Activation followed by deactivation at the EXACT same timestamp (10:56:00) -> None
    sim_clock[0] = t_same_deact
    admin_repo.activate_version(v2_id)
    admin_repo.deactivate_active_version()
    with pytest.raises(NoActiveDatasetError):
        svc.get_active_manifest()
    assert svc.resolve_dataset(as_of=t_same_deact)[0] is None

    # 2. Effective-window expiry: activate V3 (effective_until=11:10) at 11:00.
    #    At 11:05 -> V3; at 11:10 (expired) -> MUST return None (NEVER fall back to obsolete V1/V2)!
    sim_clock[0] = t_exp_act
    admin_repo.import_bundle(v3_expiring, activate=True)
    lk_exp_ok = svc.lookup_coordinate(MUENSTER_HBF, as_of=t_exp_act + timedelta(minutes=5))
    assert lk_exp_ok.dataset_version_id == v3_id
    assert lk_exp_ok.nearest_public_places[0].place.place_id == "PLC-EXP-V3"

    m_exp, t_exp = svc.resolve_dataset(as_of=t_exp_until)
    assert m_exp is None
    assert t_exp.reference_temporality == "historical_reference_unavailable"
    assert svc.route(MUENSTER_HBF, DORTMUND_HBF, as_of=t_exp_until).status == "dataset_unavailable"

    # Explicit rollback to V2 at 11:15 restores V2 cleanly from 11:15 onward while 11:10 stays unavailable
    sim_clock[0] = t_exp_rb
    admin_repo.activate_version(v2_id, is_rollback=True)
    assert svc.resolve_dataset(as_of=t_exp_rb - timedelta(microseconds=1))[0] is None
    assert svc.lookup_coordinate(MUENSTER_HBF, as_of=t_exp_rb).nearest_public_places[0].place.place_id == "PLC-TIE-V2"


def test_f01_live_postgis_concurrent_replay_activation_and_pinned_read_consistency(
    pg_p05a_cluster: dict,
    verified_bundle,
) -> None:
    """Verify concurrent replays/rollbacks and concurrent reads stay version-pinned and consistent."""
    admin_eng: Engine = pg_p05a_cluster["engines"]["admin"]
    reader_eng: Engine = pg_p05a_cluster["engines"]["reader"]
    with admin_eng.begin() as conn:
        conn.execute(text("TRUNCATE geography.dataset_versions RESTART IDENTITY CASCADE"))

    t_base = datetime(2026, 12, 30, 9, 20, 0, tzinfo=UTC)
    t_eff_src = datetime(2025, 11, 12, 0, 0, 0, tzinfo=UTC)
    clock_lock = threading.Lock()
    clock_now = [datetime(2026, 12, 30, 10, 1, 0, tzinfo=UTC)]

    def _tick_clock() -> datetime:
        with clock_lock:
            clock_now[0] = clock_now[0] + timedelta(seconds=1)
            return clock_now[0]

    admin_repo = GeographyAdminRepository(admin_eng, clock=_tick_clock)
    reader_repo = GeographyReadRepository(reader_eng)
    svc = GeographyService.from_repository(reader_repo)

    v1_id = verified_bundle.manifest.dataset_version_id
    v2_bundle = _make_distinguishable_variant_bundle(
        verified_bundle,
        dataset_version="2026.12.30-conc-v2",
        source_published_at=t_eff_src,
        acquired_at=t_base,
        available_at=t_base,
        effective_from=t_eff_src,
        marker_place_id="PLC-CONC-V2",
        marker_place_name="Conc V2",
        extra_hub_id="NET-CONC-V2",
        extra_hub_label="Conc V2 Hub",
        edge_length_delta_meters=1.0,
    )
    v2_id = v2_bundle.manifest.dataset_version_id
    v3_bundle = _make_distinguishable_variant_bundle(
        verified_bundle,
        dataset_version="2026.12.30-conc-v3",
        source_published_at=t_eff_src,
        acquired_at=t_base,
        available_at=t_base,
        effective_from=t_eff_src,
        marker_place_id="PLC-CONC-V3",
        marker_place_name="Conc V3",
        extra_hub_id="NET-CONC-V3",
        extra_hub_label="Conc V3 Hub",
        edge_length_delta_meters=2.0,
    )
    v3_id = v3_bundle.manifest.dataset_version_id

    admin_repo.import_bundle(verified_bundle, activate=True)
    admin_repo.import_bundle(v2_bundle, activate=False)
    admin_repo.import_bundle(v3_bundle, activate=False)

    expected_place = {v1_id: None, v2_id: "PLC-CONC-V2", v3_id: "PLC-CONC-V3"}
    expected_dist = {
        dv: svc.route(MUENSTER_HBF, DORTMUND_HBF, dataset_version_id=dv).road_distance_meters
        for dv in (v1_id, v2_id, v3_id)
    }

    barrier = threading.Barrier(3)

    def _writer() -> None:
        barrier.wait(timeout=10)
        for i in range(9):
            if i % 3 == 0:
                admin_repo.activate_version(v2_id)
            elif i % 3 == 1:
                admin_repo.activate_version(
                    v3_id,
                    activated_at=datetime(2026, 12, 30, 10, 0, 0, tzinfo=UTC),
                    replay_context=HistoricalGeographyReplayContext(
                        authorized_by="ROLE-GEO-ADMIN",
                        reason="concurrent_replay_f01",
                    ),
                )
            else:
                admin_repo.activate_version(v1_id, is_rollback=True)

    def _reader() -> None:
        barrier.wait(timeout=10)
        for _ in range(12):
            lk = svc.lookup_coordinate(MUENSTER_HBF)
            dv = lk.dataset_version_id
            assert dv in expected_place
            top_pid = lk.nearest_public_places[0].place.place_id
            if expected_place[dv] is None:
                assert top_pid not in {"PLC-CONC-V2", "PLC-CONC-V3"}
            else:
                assert top_pid == expected_place[dv]

            rt = svc.route(MUENSTER_HBF, DORTMUND_HBF)
            assert rt.status == "connected" and rt.road_distance_meters == expected_dist[rt.dataset_version_id]

            sc = build_offline_viewer_scene(svc)
            pinned = sc["dataset_version_id"]
            assert pinned in expected_dist
            assert sc["scenarios"][0]["route"]["dataset_version_id"] == pinned
            assert sc["scenarios"][0]["route"]["road_distance_meters"] == expected_dist[pinned]

    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
        futs = [pool.submit(_writer), pool.submit(_reader), pool.submit(_reader)]
        for fut in futs:
            fut.result()

    # Final state: current operational manifest and historical reconstruction at latest recorded_at agree!
    final_active = svc.get_active_manifest().dataset_version_id
    latest_rec = reader_repo.list_activation_history()[-1].recorded_at
    assert svc.resolve_dataset(as_of=latest_rec)[0].dataset_version_id == final_active  # type: ignore[union-attr]
