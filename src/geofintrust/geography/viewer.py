"""Offline Phase 05 geographical map viewer and read-only FastAPI geography endpoints.

OFFLINE & SECURITY GUARANTEES:
- Zero external CDNs, zero third-party tile servers, zero remote fonts, zero external
  geocoding or routing APIs, zero analytics/telemetry.
- Strict Content-Security-Policy header (`default-src 'none'; script-src 'self';
  style-src 'self'; connect-src 'self'; ...`) enforced on the browser viewer response.
- FastAPI interactive docs disabled (`docs_url=None`, `redoc_url=None`).
- All viewer routes are strictly read-only (`GET`).
- Missing coordinates are displayed explicitly in status cards and NEVER plotted as
  phantom markers at `(0, 0)` or any fabricated coordinate.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from fastapi import APIRouter, FastAPI, HTTPException, Query
from fastapi.responses import HTMLResponse, JSONResponse, Response

from geofintrust.geography.coordinates import OptionalCoordinate, Wgs84Coordinate
from geofintrust.geography.distance import calculate_network_endpoint_separation
from geofintrust.geography.repository import (
    DatasetVersionNotFoundError,
    NoActiveDatasetError,
)
from geofintrust.geography.service import GeographyService

ASSETS_DIR = Path(__file__).resolve().parent / "assets"

STRICT_OFFLINE_CSP = (
    "default-src 'none'; "
    "script-src 'self'; "
    "style-src 'self'; "
    "img-src 'self' data:; "
    "connect-src 'self'; "
    "font-src 'self'; "
    "object-src 'none'; "
    "base-uri 'none'; "
    "frame-ancestors 'none'"
)

_VIEWER_HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>GeoFinTrust Phase 05 — Offline Geographical Context Viewer</title>
  {style_tag}
</head>
<body data-gft-map-ready="false">
  <header class="gft-header">
    <div class="gft-title-group">
      <h1>GeoFinTrust Phase 05 · Offline Geographical Context Viewer</h1>
      <p class="gft-subtitle">Münster–Dortmund bounded regional corridor · Real licensed public reference data · Synthetic case demonstrations only</p>
    </div>
    <div class="gft-badges">
      <span class="gft-badge gft-badge-offline" id="gft-offline-status">Offline Local Assets Only · 0 External Tiles</span>
      <span class="gft-badge gft-badge-synthetic">Synthetic Investigation Scenarios (ADR-13)</span>
    </div>
  </header>

  <main class="gft-layout">
    <aside class="gft-card" aria-label="Controls and legend">
      <h2>Verification Scenarios</h2>
      <div class="gft-scenario-list" id="gft-scenario-list"></div>

      <h3>Map Layers</h3>
      <div class="gft-layer-toggles">
        <label><input type="checkbox" id="toggle-boundaries" checked> Administrative Boundaries (NRW DVG2)</label>
        <label><input type="checkbox" id="toggle-roads" checked> Regional Road Graph (OSM ODbL)</label>
        <label><input type="checkbox" id="toggle-places" checked> Public Places (OSM ODbL)</label>
        <label><input type="checkbox" id="toggle-route" checked> Calculated Road Route</label>
        <label><input type="checkbox" id="toggle-observations" checked> Physical Observations &amp; Uncertainty</label>
        <label><input type="checkbox" id="toggle-network-refs" checked> Regional Network Endpoint Refs</label>
      </div>

      <h3>Visual Legend (ADR-13 Separation)</h3>
      <div class="gft-legend">
        <div class="gft-legend-item"><span class="gft-swatch gft-swatch-circle"></span> Physical observation estimate (WGS 84)</div>
        <div class="gft-legend-item"><span class="gft-swatch gft-swatch-uncertainty"></span> Physical measurement uncertainty radius</div>
        <div class="gft-legend-item"><span class="gft-swatch gft-swatch-diamond"></span> Network endpoint ref (NOT physical presence)</div>
        <div class="gft-legend-item"><span class="gft-swatch gft-swatch-route"></span> Verified regional road route</div>
        <div class="gft-legend-item"><span class="gft-swatch gft-swatch-place"></span> Public landmark reference</div>
      </div>
    </aside>

    <section class="gft-map-stage" aria-label="Offline vector map canvas">
      <div class="gft-map-toolbar">
        <span id="gft-dataset-meta">Loading local geographical dataset…</span>
        <div class="gft-zoom-controls">
          <button type="button" class="gft-btn" id="btn-zoom-in" aria-label="Zoom in">+</button>
          <button type="button" class="gft-btn" id="btn-zoom-out" aria-label="Zoom out">-</button>
          <button type="button" class="gft-btn" id="btn-zoom-reset" aria-label="Reset zoom">Reset</button>
        </div>
      </div>
      <div class="gft-svg-wrap">
        <svg id="gft-map-svg" viewBox="0 0 900 680" role="img" aria-label="Offline vector map of Münster, Dortmund and connecting corridor"></svg>
        <div class="gft-attribution-bar" id="gft-attribution-bar">Attribution loading…</div>
      </div>
    </section>

    <aside class="gft-card" aria-label="Scenario inspector and international network references">
      <h2 id="gft-scenario-title">Scenario Inspector</h2>
      <p id="gft-scenario-desc" class="gft-scenario-desc"></p>

      <h3>Road Routing Status</h3>
      <div class="gft-status-box" id="gft-route-status-box">Loading…</div>

      <h3>Missing / Unavailable Locations</h3>
      <div class="gft-status-box" id="gft-missing-locations-box">Loading…</div>

      <h3>International Network Reference Context</h3>
      <div class="gft-network-inset" id="gft-network-inset-box">Loading…</div>

      <h3>International Network Hubs (GeoNames CC BY 4.0)</h3>
      <table class="gft-table" aria-label="International network reference endpoints">
        <thead>
          <tr><th>Hub</th><th>Lat, Lon (WGS 84)</th><th>Coarse Radius</th></tr>
        </thead>
        <tbody id="gft-network-table-body"></tbody>
      </table>
    </aside>
  </main>

  <footer class="gft-footer">
    <span>GeoFinTrust Phase 05 Offline Geographical Viewer · Apache-2.0 source code · Geographical database licences separate (see LICENSES_AND_ATTRIBUTION.txt)</span>
    <span>No third-party tile servers · No external geocoding · No remote fonts · Synthetic case overlays only</span>
  </footer>

  {embedded_scene_tag}
  {script_tag}
</body>
</html>
"""


def build_offline_viewer_scene(
    service: GeographyService,
    *,
    dataset_version_id: str | None = None,
) -> dict[str, Any]:
    """Build the bounded local JSON vector scene pinned to one single dataset version."""
    if dataset_version_id is not None:
        manifest, _ = service.resolve_dataset(dataset_version_id=dataset_version_id)
        if manifest is None:
            raise DatasetVersionNotFoundError(
                f"Unknown geographical dataset_version_id: {dataset_version_id}"
            )
    else:
        manifest = service.get_active_manifest()
    dv_id = manifest.dataset_version_id
    boundaries = service.list_boundaries(dv_id)
    places = service.list_public_places(dataset_version_id=dv_id)
    network_endpoints = service.list_network_endpoints(dataset_version_id=dv_id)
    road_graph = service.get_road_graph(dv_id)

    # Include corridor arterial road edges (deduplicating bidirectional pairs for clean rendering)
    seen_undirected: set[tuple[str, str, str]] = set()
    road_segments: list[dict[str, Any]] = []
    for edge in road_graph.edges():
        a, b = sorted((edge.from_node_id, edge.to_node_id))
        key = (a, b, edge.road_class)
        if key in seen_undirected:
            continue
        seen_undirected.add(key)
        road_segments.append(
            {
                "edge_id": edge.edge_id,
                "road_class": edge.road_class,
                "road_ref": edge.road_ref,
                "geometry_lon_lat": [list(pt) for pt in edge.geometry_lon_lat],
            }
        )

    # Locate real reference landmarks for demonstration scenarios (pinned to dv_id)
    ms_hbf = next(
        (p for p in places if p.municipality == "Münster" and "Hauptbahnhof" in p.name),
        places[0],
    )
    do_hbf = next(
        (p for p in places if p.municipality == "Dortmund" and p.name == "Dortmund Hbf"),
        places[-1],
    )
    do_rathaus = next(
        (p for p in places if p.municipality == "Dortmund" and p.name == "Rathaus"),
        None,
    )
    do_hansaplatz = next(
        (p for p in places if p.municipality == "Dortmund" and p.name == "Hansaplatz"),
        None,
    )
    ms_bnd = next((b for b in boundaries if b.name == "Münster"), boundaries[0])
    singapore = service.resolve_network_endpoint("Singapore", dataset_version_id=dv_id)

    # Scenario 1: Verified intercity route Münster Hbf -> Dortmund Hbf (pinned to dv_id)
    intercity_route = service.route(
        ms_hbf.coordinate, do_hbf.coordinate, dataset_version_id=dv_id
    )

    # Scenario 2: GF-017 synthetic network endpoints (Münster + Singapore) + explicit missing physical positions
    gf017_broken_route = service.route(
        ms_bnd.centroid,
        singapore.coordinate if singapore is not None else OptionalCoordinate.missing("singapore_unavailable"),
        dataset_version_id=dv_id,
        include_geodesic_fallback=True,
    )
    gf017_links: list[dict[str, Any]] = []
    if singapore is not None:
        sep = calculate_network_endpoint_separation(
            origin_endpoint_label="Münster",
            origin_coordinate=ms_bnd.centroid,
            destination_endpoint_label=singapore.label,
            destination_coordinate=singapore.coordinate,
        )
        gf017_links.append(
            {
                "origin_label": sep.origin_endpoint_label,
                "destination_label": sep.destination_endpoint_label,
                "geodesic_distance_meters": round(sep.geodesic.distance_meters, 3),
                "establishes_physical_travel": False,
                "note": "GF-017 proxy_signal=possible; physical_position=unknown; physical_travel=unestablished.",
            }
        )

    # Scenario 3: Explicit broken route (missing destination) & missing physical location
    missing_route = service.route(
        ms_hbf.coordinate,
        OptionalCoordinate.missing("destination_physical_coordinate_unavailable"),
        dataset_version_id=dv_id,
    )

    # Scenario 4: Supported physical observation pair with uncertainty circles (Münster -> Dortmund)
    supported_phys_route = intercity_route

    # Scenario 5 (Phase 05A M-01): Unresolved short urban journey sharing one arterial node
    if do_rathaus is not None and do_hansaplatz is not None:
        short_orig_label = f"{do_rathaus.name} (Dortmund)"
        short_dest_label = f"{do_hansaplatz.name} (Dortmund)"
        short_orig_coord = do_rathaus.coordinate
        short_dest_coord = do_hansaplatz.coordinate
    else:
        short_orig_label = f"{ms_hbf.name} (offset origin)"
        short_dest_label = f"{ms_hbf.name} (50 m north)"
        short_orig_coord = ms_hbf.coordinate
        short_dest_coord = Wgs84Coordinate(
            latitude=round(ms_hbf.coordinate.latitude + 0.00045, 6),
            longitude=ms_hbf.coordinate.longitude,
        )
    short_unresolved_route = service.route(
        short_orig_coord,
        short_dest_coord,
        dataset_version_id=dv_id,
        include_geodesic_fallback=True,
    )

    scenarios = [
        {
            "scenario_id": "muenster_dortmund_route",
            "short_label": "1. Münster ↔ Dortmund Route",
            "title": "Verified Intercity Road Route (Münster Hbf → Dortmund Hbf)",
            "description": (
                "Deterministic shortest-distance road route computed locally over the real "
                "OpenStreetMap Münster–Dortmund corridor graph (motor_vehicle_regional_v1)."
            ),
            "route": intercity_route.model_dump(mode="json"),
            "physical_observations": [
                {
                    "event_id": "SYN-PHYS-MS",
                    "label": "Synthetic physical estimate near Münster Hbf",
                    "coordinate": ms_hbf.coordinate.model_dump(mode="json"),
                    "precision_meters": 150.0,
                    "confidence": 0.94,
                },
                {
                    "event_id": "SYN-PHYS-DO",
                    "label": "Synthetic physical estimate near Dortmund Hbf",
                    "coordinate": do_hbf.coordinate.model_dump(mode="json"),
                    "precision_meters": 150.0,
                    "confidence": 0.95,
                },
            ],
            "regional_network_markers": [],
            "missing_locations": [],
            "international_network_links": [],
        },
        {
            "scenario_id": "gf017_network_uncertainty",
            "short_label": "2. GF-017 Münster ↔ Singapore (ADR-13)",
            "title": "GF-017 Synthetic Case — Network Endpoints vs Missing Physical Position",
            "description": (
                "Münster network endpoint and Singapore network endpoint (proxy_signal=possible) "
                "have physical_position=null. No physical travel is claimed and no intercontinental "
                "road route is fabricated."
            ),
            "route": gf017_broken_route.model_dump(mode="json"),
            "physical_observations": [],
            "regional_network_markers": [
                {
                    "label": "Münster",
                    "coordinate": ms_bnd.centroid.model_dump(mode="json"),
                }
            ],
            "missing_locations": [
                {
                    "event_id": "EV-102",
                    "reason": "network.endpoint (Münster): physical_position=null (not plotted as physical marker)",
                },
                {
                    "event_id": "EV-103",
                    "reason": "network.endpoint (Singapore, proxy_signal=possible): physical_position=null",
                },
            ],
            "international_network_links": gf017_links,
        },
        {
            "scenario_id": "missing_and_broken_route",
            "short_label": "3. Missing Location & Broken Route",
            "title": "Explicit Missing Destination & Broken Route Handling",
            "description": (
                "Demonstrates explicit unavailable-route state and missing physical coordinates "
                "without fabricating (0, 0) phantom markers or straight-line road routes."
            ),
            "route": missing_route.model_dump(mode="json"),
            "physical_observations": [
                {
                    "event_id": "SYN-MISSING-OBS",
                    "label": "Missing physical observation (must not appear on map)",
                    "coordinate": None,
                    "precision_meters": None,
                    "confidence": None,
                }
            ],
            "regional_network_markers": [],
            "missing_locations": [
                {
                    "event_id": "SYN-MISSING-OBS",
                    "reason": "Physical device coordinate unavailable (status=missing; zero phantom markers rendered)",
                }
            ],
            "international_network_links": [],
        },
        {
            "scenario_id": "uncertainty_vs_network",
            "short_label": "4. Physical Uncertainty vs Network Ref",
            "title": "Visual Distinction: Physical Uncertainty Circles vs Network Diamond",
            "description": (
                "Shows overlapping high-uncertainty physical estimate circle (1,800 m radius) "
                "distinct from a regional network endpoint reference diamond."
            ),
            "route": supported_phys_route.model_dump(mode="json"),
            "physical_observations": [
                {
                    "event_id": "SYN-UNC-1",
                    "label": "High-uncertainty physical estimate (Münster)",
                    "coordinate": ms_hbf.coordinate.model_dump(mode="json"),
                    "precision_meters": 1800.0,
                    "confidence": 0.85,
                }
            ],
            "regional_network_markers": [
                {
                    "label": "Dortmund",
                    "coordinate": do_hbf.coordinate.model_dump(mode="json"),
                }
            ],
            "missing_locations": [],
            "international_network_links": [],
        },
        {
            "scenario_id": "short_unresolved_same_snapped_node",
            "short_label": "5. Unresolved Short Journey (M-01)",
            "title": "Unresolved Short Urban Journey — Distinct Endpoints Sharing Arterial Node",
            "description": (
                f"{short_orig_label} and {short_dest_label} are geographically distinct but snap "
                "to the same regional arterial node. Road distance and duration remain unknown "
                "(never false 0 m / 0 s), with first/last-mile snaps and separate geodesic reference."
            ),
            "route": short_unresolved_route.model_dump(mode="json"),
            "physical_observations": [
                {
                    "event_id": "SYN-SHORT-A",
                    "label": f"Origin landmark: {short_orig_label}",
                    "coordinate": short_orig_coord.model_dump(mode="json"),
                    "precision_meters": 25.0,
                    "confidence": 0.95,
                },
                {
                    "event_id": "SYN-SHORT-B",
                    "label": f"Destination landmark: {short_dest_label}",
                    "coordinate": short_dest_coord.model_dump(mode="json"),
                    "precision_meters": 25.0,
                    "confidence": 0.95,
                },
            ],
            "regional_network_markers": [],
            "missing_locations": [],
            "international_network_links": [],
        },
    ]

    return {
        "schema_version": "1.0",
        "dataset_version_id": dv_id,
        "manifest_sha256": manifest.canonical_manifest_sha256(),
        "crs": manifest.destination_crs,
        "coverage_bbox": manifest.coverage_bbox.model_dump(mode="json"),
        "attributions": list(manifest.required_attributions()),
        "total_road_edges": road_graph.edge_count,
        "boundaries": [b.model_dump(mode="json") for b in boundaries],
        "public_places": [p.model_dump(mode="json") for p in places],
        "network_endpoints": [e.model_dump(mode="json") for e in network_endpoints],
        "road_segments": road_segments,
        "scenarios": scenarios,
    }


def render_viewer_html() -> str:
    """Render the local-asset HTML page served at ``GET /v1/geography/viewer``."""
    return _VIEWER_HTML_TEMPLATE.format(
        style_tag='<link rel="stylesheet" href="/v1/geography/assets/map_viewer.css">',
        embedded_scene_tag="",
        script_tag='<script src="/v1/geography/assets/map_viewer.js" defer></script>',
    )


def render_standalone_offline_html(
    service: GeographyService,
    *,
    dataset_version_id: str | None = None,
) -> str:
    """Render a self-contained single-file offline HTML viewer (zero external assets)."""
    css_text = (ASSETS_DIR / "map_viewer.css").read_text(encoding="utf-8")
    js_text = (ASSETS_DIR / "map_viewer.js").read_text(encoding="utf-8")
    scene_json = json.dumps(
        build_offline_viewer_scene(service, dataset_version_id=dataset_version_id),
        ensure_ascii=False,
    )
    # Prevent </script> injection inside embedded JSON
    safe_json = scene_json.replace("</", "<\\/")
    return _VIEWER_HTML_TEMPLATE.format(
        style_tag=f"<style>\n{css_text}\n</style>",
        embedded_scene_tag=f'<script id="gft-embedded-scene" type="application/json">{safe_json}</script>',
        script_tag=f"<script>\n{js_text}\n</script>",
    )


def create_geography_router(service: GeographyService) -> APIRouter:
    """Create read-only Phase 05 geographical API and offline map viewer routes."""
    router = APIRouter(prefix="/v1/geography", tags=["geography"])

    @router.get("/viewer", response_class=HTMLResponse)
    def get_viewer() -> HTMLResponse:
        return HTMLResponse(
            content=render_viewer_html(),
            headers={
                "Content-Security-Policy": STRICT_OFFLINE_CSP,
                "X-Content-Type-Options": "nosniff",
                "Referrer-Policy": "no-referrer",
            },
        )

    @router.get("/assets/map_viewer.css")
    def get_viewer_css() -> Response:
        return Response(
            content=(ASSETS_DIR / "map_viewer.css").read_text(encoding="utf-8"),
            media_type="text/css; charset=utf-8",
            headers={"X-Content-Type-Options": "nosniff"},
        )

    @router.get("/assets/map_viewer.js")
    def get_viewer_js() -> Response:
        return Response(
            content=(ASSETS_DIR / "map_viewer.js").read_text(encoding="utf-8"),
            media_type="application/javascript; charset=utf-8",
            headers={"X-Content-Type-Options": "nosniff"},
        )

    @router.get("/viewer/data")
    def get_viewer_data(
        dataset_version_id: str | None = Query(default=None),
    ) -> JSONResponse:
        try:
            scene = build_offline_viewer_scene(service, dataset_version_id=dataset_version_id)
        except NoActiveDatasetError as exc:
            raise HTTPException(
                status_code=503, detail={"error": "no_active_dataset", "detail": str(exc)}
            ) from exc
        except DatasetVersionNotFoundError as exc:
            raise HTTPException(
                status_code=404,
                detail={"error": "dataset_version_not_found", "detail": str(exc)},
            ) from exc
        return JSONResponse(content=scene)

    @router.get("/datasets/active")
    def get_active_dataset() -> JSONResponse:
        try:
            manifest = service.get_active_manifest()
        except NoActiveDatasetError as exc:
            raise HTTPException(
                status_code=503, detail={"error": "no_active_dataset", "detail": str(exc)}
            ) from exc
        return JSONResponse(content=manifest.model_dump(mode="json"))

    @router.get("/places")
    def list_places(
        dataset_version_id: str | None = Query(default=None),
        municipality: str | None = Query(default=None),
        category: str | None = Query(default=None),
    ) -> JSONResponse:
        try:
            dv_id = dataset_version_id or service.get_active_manifest().dataset_version_id
            places = service.list_public_places(
                dataset_version_id=dv_id, municipality=municipality, category=category
            )
        except NoActiveDatasetError as exc:
            raise HTTPException(
                status_code=503, detail={"error": "no_active_dataset", "detail": str(exc)}
            ) from exc
        except DatasetVersionNotFoundError as exc:
            raise HTTPException(
                status_code=404,
                detail={"error": "dataset_version_not_found", "detail": str(exc)},
            ) from exc
        return JSONResponse(
            content={
                "dataset_version_id": dv_id,
                "count": len(places),
                "places": [p.model_dump(mode="json") for p in places],
            }
        )

    @router.get("/network-endpoints")
    def list_network_endpoints(
        dataset_version_id: str | None = Query(default=None),
    ) -> JSONResponse:
        try:
            dv_id = dataset_version_id or service.get_active_manifest().dataset_version_id
            eps = service.list_network_endpoints(dataset_version_id=dv_id)
        except NoActiveDatasetError as exc:
            raise HTTPException(
                status_code=503, detail={"error": "no_active_dataset", "detail": str(exc)}
            ) from exc
        except DatasetVersionNotFoundError as exc:
            raise HTTPException(
                status_code=404,
                detail={"error": "dataset_version_not_found", "detail": str(exc)},
            ) from exc
        return JSONResponse(
            content={
                "dataset_version_id": dv_id,
                "count": len(eps),
                "network_endpoints": [e.model_dump(mode="json") for e in eps],
            }
        )

    @router.get("/distance")
    def get_distance(
        origin_lat: float = Query(...),
        origin_lon: float = Query(...),
        dest_lat: float = Query(...),
        dest_lon: float = Query(...),
    ) -> JSONResponse:
        try:
            origin = Wgs84Coordinate(latitude=origin_lat, longitude=origin_lon)
            dest = Wgs84Coordinate(latitude=dest_lat, longitude=dest_lon)
        except ValueError as exc:
            raise HTTPException(
                status_code=400,
                detail={"error": "invalid_coordinates", "detail": str(exc)},
            ) from exc
        result = service.measure_geodesic_distance(origin, dest)
        return JSONResponse(content=result.model_dump(mode="json"))

    @router.get("/route")
    def get_route(
        origin_lat: float | None = Query(default=None),
        origin_lon: float | None = Query(default=None),
        dest_lat: float | None = Query(default=None),
        dest_lon: float | None = Query(default=None),
        dataset_version_id: str | None = Query(default=None),
        include_geodesic_fallback: bool = Query(default=False),
    ) -> JSONResponse:
        try:
            manifest, temporality = service.resolve_dataset(dataset_version_id=dataset_version_id)
            if manifest is None:
                raise NoActiveDatasetError(temporality.note)
            graph = service.get_road_graph(manifest.dataset_version_id)
        except NoActiveDatasetError as exc:
            raise HTTPException(
                status_code=503, detail={"error": "no_active_dataset", "detail": str(exc)}
            ) from exc
        except DatasetVersionNotFoundError as exc:
            raise HTTPException(
                status_code=404,
                detail={"error": "dataset_version_not_found", "detail": str(exc)},
            ) from exc
        res = graph.route_raw(
            origin_latitude=origin_lat,
            origin_longitude=origin_lon,
            destination_latitude=dest_lat,
            destination_longitude=dest_lon,
            include_geodesic_fallback=include_geodesic_fallback,
            temporality=temporality,
        )
        return JSONResponse(content=res.model_dump(mode="json"))

    return router


def create_geography_app(service: GeographyService) -> FastAPI:
    """Create a standalone strictly offline read-only FastAPI app for Phase 05 geography."""
    app = FastAPI(
        title="GeoFinTrust Phase 05 Offline Geographical Context Service",
        version="0.1.0.dev0",
        docs_url=None,
        redoc_url=None,
    )
    app.include_router(create_geography_router(service))
    return app
