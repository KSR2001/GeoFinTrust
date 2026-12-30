# Phase 05 completion record — Real geographical context

## Executive summary and final verdict

**Verdict — Phase 05 · Real geographical context (Acceptance Test T02): COMPLETE, PASS WITH LIMITATIONS.**

Phase 05 implements the authorized real geographical context layer for GeoFinTrust covering Münster, Dortmund, and 13 connecting North Rhine-Westphalia corridor municipalities using official, verified, publicly licensed geographical extracts alongside separate international network endpoint reference hubs (including Singapore for `GF-017` compatibility), WGS 84 ellipsoidal geodesic calculations, `EPSG:25832 ↔ EPSG:4326` CRS transformations, bounded deterministic regional road routing, PostgreSQL/PostGIS spatial storage (`migrations/versions/0005_phase05_geography.py`), point-in-time dataset temporality, preserved ADR-13 non-fabrication safeguards, and a strictly offline local-asset vector/SVG geographical viewer verified in a real Chromium browser with zero external requests and zero CSP violations.

All Phase 00–04A foundations and prior corrections remain fully intact. The entire 93-test baseline plus 12 new Phase 05 tests (`105 passed, 0 failed, 0 skipped`) passed under `GFT_REQUIRE_LIVE_DB=1` against the approved digest-pinned PostgreSQL 17 / PostGIS 3.7 container. **Zero unapproved external packages were installed, zero dependency locks were changed, zero historical phase reports or migrations `0001`–`0004` were modified, zero persistent databases were altered, zero stray containers remain, zero Git staging/commits/pushes/config changes were performed, and Phase 06 has not begun.**

- **Owner role:** GIS (with Backend, Data, Security, and QA verification).
- **Review date:** 2026-12-30 UTC (engineering implementation and verification complete; independent read-only human review and owner acceptance of proposed [ADR-14](../decisions/DECISIONS.md) remain pending).

## Authorized scope and prerequisites

- **Authorized milestone:** Phase 05 (`Real geographical context`, acceptance test `T02`) per [the foundation roadmap](ROADMAP.md) and [the release acceptance matrix](ACCEPTANCE.md), stopping strictly at Phase 05 completion.
- **Verified prerequisites:**
  - Phase 00 (`PASS WITH LIMITATIONS`, [PHASE_00D_REPORT.md](PHASE_00D_REPORT.md), accepted [ADR-11](../decisions/DECISIONS.md)).
  - Phase 01 / 01B (`PASS WITH LIMITATIONS`, [PHASE_01B_REPORT.md](PHASE_01B_REPORT.md), accepted [ADR-12](../decisions/DECISIONS.md), [DEPENDENCY_PROPOSAL_01.md](DEPENDENCY_PROPOSAL_01.md)).
  - Phase 02 (`PASS WITH LIMITATIONS`, [PHASE_02_REPORT.md](PHASE_02_REPORT.md)).
  - Phase 03 / 03A (`PASS WITH LIMITATIONS`, [PHASE_03A_FINAL_CORRECTION_REPORT.md](PHASE_03A_FINAL_CORRECTION_REPORT.md)).
  - Phase 04 / 04A (`PASS WITH LIMITATIONS`, [PHASE_04_REPORT.md](PHASE_04_REPORT.md), [PHASE_04A_REPORT.md](PHASE_04A_REPORT.md), [PHASE_04A_ADDENDUM_REPORT.md](PHASE_04A_ADDENDUM_REPORT.md), accepted [ADR-13](../decisions/DECISIONS.md)).
- **Preserved historical records (unmodified):** All prior phase reports (`PHASE_00_REPORT.md` through `PHASE_04A_ADDENDUM_REPORT.md`) and migrations `0001`–`0004` remain untouched.

## Baseline verification results

Before modifying any project file, the pre-existing baseline was independently verified in an isolated hash-locked Python `3.12.16` virtual environment installed strictly with `--require-hashes --only-binary=:all: --no-deps` from `supply_chain/locks/runtime.lock.txt` and `supply_chain/locks/development.lock.txt`:

- Working tree status: clean (`0` pre-existing dirty files).
- `python3 -I -B tools/read_demo.py {first,update,compare}`: `3/3` passed (`exit 0`).
- `python3 -I -B tools/check_kit.py`: `OK: 58 Markdown files, 446 local links, 40 phases, offline case checks`.
- `python3 -I -B tools/check_privacy.py`: `106/106` Git probes passed (`88` exclusions, `18` eligible); Docker static policy `PASS`.
- `python3 -I -B tools/check_supply_chain.py all`: 6 locks valid (`52` Python, `0` browser, `1` image), 55-file archive verified, CycloneDX 1.5 SBOM verified, `5/5` isolated offline checks, `27` negative + `1` positive selftests passed.
- `ruff check src migrations tests tools/check_supply_chain.py`: `All checks passed!` (`0` errors).
- `GFT_REQUIRE_LIVE_DB=1 python -m pytest -v tests`: **`93 passed, 0 failed, 0 skipped`** (`15.51s`). Zero baseline discrepancies were observed.

## Architecture and implementation decisions

- **Dependency evaluation (zero new packages required):** Phase 05 was evaluated against the existing approved Foundation lockset, Python `3.12` standard library, and approved PostGIS `3.7` digest before considering new packages. All Phase 05 capabilities — coordinate validation, `EPSG:25832 ↔ EPSG:4326` Krüger Transverse Mercator projection, WGS 84 Vincenty ellipsoidal geodesics, binary ESRI Shapefile/DBF, Overpass JSON and GeoNames TSV ingestion, bounded deterministic `heapq` Dijkstra road routing, PostGIS spatial storage, and offline SVG map viewing — are implemented cleanly and maintainably with **zero new external Python or npm dependencies**. Therefore `DEPENDENCY_PROPOSAL_05.md` is not required; deferred GIS and browser libraries (`GeoPandas`, `Shapely`, `pyproj`, `OSMnx`, `NetworkX`, `MapLibre GL JS`, `Playwright`, `SimPy`) remain empty in `supply_chain/locks/` pending justified future phases (`06–10`).
- **Modular geographical architecture (`src/geofintrust/geography/`):** Separated into typed, independently testable modules (`coordinates.py`, `distance.py`, `provenance.py`, `models.py`, `routing.py`, `importers.py`, `repository.py`, `service.py`, `viewer.py`, plus local static assets `assets/map_viewer.css` and `assets/map_viewer.js`).
- **Shared public schema versus tenant-scoped schemas:** Reversible migration `0005_phase05_geography` creates a dedicated `geography` schema with 6 spatially indexed tables containing zero `tenant_id` or customer columns. Application roles (`gft_reader_role`, `gft_ingest_role`, `gft_eval_role`) receive strictly read-only `SELECT` grants; `gft_config_role` and `PUBLIC` receive none. Existing `SCOPED_ROLES` and migrations `0001`–`0004` remain fully backward-compatible.
- **Zero breaking changes to Phase 02 and Phase 04/04A contracts:** All Phase 05 contracts use a separate versioned namespace (`geo-1.0`) and standalone read-only routes (`create_geography_router` / `create_geography_app`), leaving `CaseResponse`, `FeedHealthResponse`, `DecisionRecord`, `ControlAssessmentRecord`, `CaseTraceRegistry`, `GF-017`/`GF-018` frozen fixtures, and existing HTTP/CLI endpoints untouched.
- **Architectural record:** Documented in [GEOGRAPHY.md](../architecture/GEOGRAPHY.md) and proposed [ADR-14](../decisions/DECISIONS.md).

## Created and modified files

Created 20 reviewed files in Phase 05:

- `src/geofintrust/geography/__init__.py` — public Phase 05 package exports.
- `src/geofintrust/geography/coordinates.py` — WGS 84 validation, explicit missingness (`OptionalCoordinate`), RFC 7946/PostGIS axis-order boundaries, swapped-coordinate detection, `EPSG:25832 ↔ EPSG:4326` Krüger Transverse Mercator transforms, and point-in-multipolygon containment.
- `src/geofintrust/geography/distance.py` — WGS 84 Vincenty ellipsoidal geodesic distance, anti-meridian wraparound, symmetry, polyline geodesic length, separate `NetworkEndpointSeparation`, and ADR-13-compliant `assess_physical_travel_pair()`.
- `src/geofintrust/geography/provenance.py` — manifest schema, SHA-256 verification (`load_and_verify_manifest()`), and point-in-time dataset temporality resolution (`resolve_dataset_temporality()`).
- `src/geofintrust/geography/models.py` — versioned `geo-1.0` Pydantic contracts (`AdminBoundaryRecord`, `PublicPlaceRecord`, `NetworkEndpointReference`, `RoadNodeRecord`, `RoadEdgeRecord`, `RoadRouteResult`, `GeographicLookupResult`, `GeographicContextAssessment`).
- `src/geofintrust/geography/routing.py` — bounded deterministic `RoadGraph` and Dijkstra router (`motor_vehicle_regional_v1`) with explicit failure statuses and separate optional geodesic fallback.
- `src/geofintrust/geography/importers.py` — reproducible bounded importers for Geobasis NRW DVG2 Shapefile, OSM Overpass road network & public places, GeoNames `cities15000.zip`, topological degree-2 contraction, bundle builder, and verified offline loader.
- `src/geofintrust/geography/repository.py` — PostGIS `GeographyAdminRepository` (atomic transactional import, idempotency, overwrite protection, version activation/rollback) and read-only `GeographyReadRepository` (`ST_Covers`, `ST_Distance`, `ST_Transform`, spatial metadata checks).
- `src/geofintrust/geography/service.py` — unified bundle-backed or PostGIS-backed `GeographyService` with temporal resolution and ADR-13 contextual observation assessment.
- `src/geofintrust/geography/viewer.py` — read-only offline FastAPI router/app (`STRICT_OFFLINE_CSP`, zero CDN docs), JSON vector scene builder, and single-file standalone offline HTML renderer.
- `src/geofintrust/geography/assets/map_viewer.css` — local offline stylesheet using system-safe fonts only.
- `src/geofintrust/geography/assets/map_viewer.js` — local offline SVG renderer, zoom/layer/scenario controls, zero external requests, zero phantom markers.
- `migrations/versions/0005_phase05_geography.py` — reversible Alembic migration (`down_revision = 0004_phase03a_availability`) creating the `geography` schema, 6 PostGIS tables, GIST indexes, validity/SRID checks, and read-only application role grants.
- `data/reference/phase05_muenster_dortmund/manifest.json` — machine-readable provenance manifest with verified raw and derived SHA-256 digests (`GEO-NRW-MS-DO@2026.12.30-r1`).
- `data/reference/phase05_muenster_dortmund/LICENSES_AND_ATTRIBUTION.txt` — licence separation and attribution register.
- `data/reference/phase05_muenster_dortmund/admin_boundaries.geojson` — 15 NRW municipal boundaries (`dl-de/zero-2-0`).
- `data/reference/phase05_muenster_dortmund/public_places.geojson` — 38 curated public landmarks (`ODbL-1.0`).
- `data/reference/phase05_muenster_dortmund/network_endpoints.geojson` — 7 international network reference hubs (`CC-BY-4.0`).
- `data/reference/phase05_muenster_dortmund/road_graph.json.gz` — bounded regional road graph (`5,168` nodes, `9,587` directed edges, `ODbL-1.0`).
- `tests/test_phase05_geography.py` — 12 permanent Phase 05 unit, provenance, routing, ADR-13, offline HTTP/CSP, and mandatory live PostGIS integration tests.
- `docs/architecture/GEOGRAPHY.md` and `docs/delivery/PHASE_05_REPORT.md` — modular geographical architecture specification and this completion record (22 total new files).

Modified existing files in Phase 05:

- `src/geofintrust/storage/roles.py` — added schema-existence-guarded read-only `geography` grants in `apply_role_grants()` preserving compatibility across revisions `0001`–`0005`.
- `src/geofintrust/__init__.py` — updated package summary docstring.
- [supply_chain/policy.json](../../supply_chain/policy.json) — added all 19 reviewed Phase 05 code, migration, static asset, and reference bundle files to `clean_build_manifest` (`74` total files; zero changes to approved dependency locks).
- `tools/check_kit.py` — registered `docs/architecture/GEOGRAPHY.md`, `docs/delivery/PHASE_05_REPORT.md`, `data/reference/phase05_muenster_dortmund/manifest.json`, and `data/reference/phase05_muenster_dortmund/LICENSES_AND_ATTRIBUTION.txt`.
- [PROJECT_STATUS.md](../../PROJECT_STATUS.md), [README.md](../../README.md), [SYSTEM.md](../architecture/SYSTEM.md), [DATA.md](../architecture/DATA.md), [THREAT_MODEL.md](../architecture/THREAT_MODEL.md), [STORAGE_OPERATIONS.md](../runbooks/STORAGE_OPERATIONS.md), [SOURCES.md](../guides/SOURCES.md), [DECISIONS.md](../decisions/DECISIONS.md), and [GeoFinTrust-Full-Plan.md](../../GeoFinTrust-Full-Plan.md).

## Geographical dataset inventory

Dataset version ID: `GEO-NRW-MS-DO@2026.12.30-r1` (`data_classification = public_licensed_reference`) · Canonical manifest SHA-256: `efebcd8b6b0888f878be002d7efd2b4137fe9bfa58b711739e1e9a0388dd09fa` · Derived bundle SHA-256: `00e535e0703030996eb84616c55852e74397c705818df976748d87447b6b8faa`.

| Artifact | Relative path | Bytes | Derived SHA-256 | Features imported |
|---|---|---:|---|---:|
| Administrative boundaries | `data/reference/phase05_muenster_dortmund/admin_boundaries.geojson` | `387,333` | `dad6f094603fbf4ca9ecf54095b0ac9a129652b1aa113106045a07f6f6068312` | `15` municipalities (`Münster`, `Dortmund`, + `13` corridor) |
| Public places | `data/reference/phase05_muenster_dortmund/public_places.geojson` | `25,045` | `7880d831a18b6e4c6ab2eb3e45ce06c5ee3efd6d184f0aff988bd60c1b19589a` | `38` public landmarks (`8` Münster, `27` Dortmund, `3` corridor) |
| Network endpoint refs | `data/reference/phase05_muenster_dortmund/network_endpoints.geojson` | `4,951` | `e3172f25cea2d63f785e1d7c97c9387d68439e0f3c75f0a087423dd8d6f0c5fe` | `7` international hubs (`Singapore`, `Frankfurt am Main`, `Amsterdam`, `London`, `Zürich`, `New York City`, `Tokyo`) |
| Regional road graph | `data/reference/phase05_muenster_dortmund/road_graph.json.gz` | `820,515` | `3c769c2f094c7d0ac32af918f08c456f0c8ee38a111025da65308091551958a6` | `5,168` junction nodes, `9,587` directed road edges (`8` components) |

All four derived artifact digests and byte sizes are verified automatically against [manifest.json](../../data/reference/phase05_muenster_dortmund/manifest.json) on every offline load via `load_and_verify_manifest()`.

## Verified source provenance and licensing

All four upstream sources were acquired cleanly from official public endpoints on `2026-12-30T09:08:00Z` into gitignored `data/raw/phase05/` (removed after verified bundle build so large raw extracts remain excluded from tracked files):

| Source ID | Organisation and official URL | Publication / data timestamp | Raw artifact bytes and SHA-256 | Licence and attribution |
|---|---|---|---|---|
| `geobasis_nrw_dvg2` | Geobasis NRW (`https://www.opengeodata.nrw.de/produkte/geobasis/vkg/dvg/dvg2/dvg2_EPSG25832_Shape.zip`) | `2025-11-12T00:00:00Z` (`STAND=20251112`) | `2,617,474 B` · `345d09336a0e80dbd76080a286414daa1c303afce2eb602149a3848f605ac5ff` | `dl-de/zero-2-0` · `Geobasis NRW (dl-de/zero-2-0)` |
| `openstreetmap_overpass_roads` | OpenStreetMap via Overpass API (`https://overpass-api.de/api/interpreter`) | `2026-12-30T09:05:06Z` | `17,356,688 B` · `2f97f85afd8e6c7d2dc3d2cee572a0c1ba293c82d3c57c66ec1f948498f11445` | `ODbL-1.0` · `© OpenStreetMap contributors (ODbL 1.0)` |
| `openstreetmap_overpass_places` | OpenStreetMap via Overpass API (`https://overpass-api.de/api/interpreter`) | `2026-12-30T09:05:06Z` | `87,747 B` · `2264889e7cc6526a159959bf5167a0f2e099ba635bb8368d40d09e147509155d` | `ODbL-1.0` · `© OpenStreetMap contributors (ODbL 1.0)` |
| `geonames_cities15000` | GeoNames (`https://download.geonames.org/export/dump/cities15000.zip`) | `2026-12-30T02:54:25Z` | `3,374,920 B` · `4acc42e5dceb6354b4dcb726a6fff6bd36ffdcddf0397880f495346c6fd529a3` | `CC-BY-4.0` · `GeoNames (CC BY 4.0, subset extract)` |

**Licence separation:** GeoFinTrust source code remains under [Apache License 2.0](../../LICENSE). Derived geographical reference data under `data/reference/phase05_muenster_dortmund/` retains its upstream database/data licences as documented in [LICENSES_AND_ATTRIBUTION.txt](../../data/reference/phase05_muenster_dortmund/LICENSES_AND_ATTRIBUTION.txt) and displayed visibly on the offline map.

## Dataset import and processing results

| Artifact | Imported | Rejected | Skipped | Filtering and validation summary |
|---|---:|---:|---:|---|
| `admin_boundaries` | `15` | `0` | `381` | Retained Münster (`05515000`), Dortmund (`05913000`), and 13 corridor NRW municipalities; skipped remaining 381 NRW municipalities; full DVG2 vertices preserved; transformed `EPSG:25832 → EPSG:4326`; all `ST_IsValid = true` in PostGIS |
| `public_places` | `38` | `0` | `73` | Retained railway stations, major universities, town halls, major public squares, and Dortmund Airport (`DTM`) inside corridor boundaries; excluded minor rooms/non-landmark elements; zero residential addresses |
| `network_endpoints` | `7` | `0` | `34,315` | Retained 7 curated GeoNames hubs (including Singapore `geonameid:1880252`); tagged strictly `region_type = network_endpoint_reference` |
| `road_graph` | `9,587` edges (`5,168` nodes) | `0` | `20` ways | Excluded 20 `private`/`no` access ways; preserved exact un-simplified WGS 84 Vincenty lengths; topologically contracted degree-2 pass-through chains (`78,690` raw OSM nodes → `5,168` junction nodes); verified `0` geometry endpoint mismatches |

## CRS, coordinate ordering and measurement assumptions

- **Geographic CRS:** WGS 84 (`EPSG:4326`). Application models enforce named `latitude` (`[-90, 90]`) and `longitude` (`[-180, 180]`) fields; GeoJSON and PostGIS boundaries use `(longitude, latitude)` order.
- **Projected source CRS:** Geobasis NRW DVG2 native `EPSG:25832` (ETRS89 / UTM Zone 32N, GRS 80 ellipsoid, central meridian `9°E`, scale `0.9996`, false easting `500,000 m`). Transformed via 4th-order Krüger Transverse Mercator series assuming ETRS89/WGS 84 coincidence at regional scale (`< 1 m` tectonic offset).
  - Measured round-trip `EPSG:4326 → EPSG:25832 → EPSG:4326` error at Münster and Dortmund: **`0.000000 m`** (`< 0.001 m` tolerance).
  - Measured agreement against PostGIS 3.7 `ST_Transform(..., 25832 → 4326)`: **`< 0.02 m`**.
- **Measurement distinctions:** Geodesic ground distance (`GeodesicMeasurement`, metres on WGS 84 ellipsoid), road network distance (`RoadRouteResult.road_distance_meters`, metres along directed road edges), static estimated duration (`estimated_duration_seconds`), observation uncertainty radius (`precision_meters`), network endpoint separation (`NetworkEndpointSeparation`, `establishes_physical_travel = False`), and physical travel (`PhysicalTravelAssessment`, ADR-13) remain separate typed contracts. Degree differences and Web Mercator planar scaling (`> 50%` distortion at `52°N`) are never used as ground distances.

## Routing profile and limitations

- **Declared profile:** `motor_vehicle_regional_v1` (`transport_mode = motor_vehicle`, `cost_metric = road_distance_meters`, `respects_oneway = true`, `max_snap_distance_meters = 1500.0`, `max_visited_nodes = 50000`).
- **Allowed road classes:** `motorway`, `motorway_link`, `trunk`, `trunk_link`, `primary`, `primary_link`, `secondary`, `secondary_link`, `tertiary`, `tertiary_link`.
- **Excluded access:** `motor_vehicle` / `vehicle` / `access` in `{no, private}`.
- **Algorithm:** Pure-Python `heapq` Dijkstra with deterministic lexicographic tie-breaking `(cost_m, hop_count, edge_id)` over sorted outgoing edges.
- **Explicitly documented limitations:** OSM turn-restriction relations (`type=restriction`), conditional time-of-day/seasonal restrictions, toll/weight/height limits, live traffic congestion, pedestrian/cycling/rail modes, and local residential/service streets below `tertiary` class are excluded from the bounded Phase 05 regional extract.

## Known geographical point-pair test results

| Point pair | Origin `(lat, lon)` | Destination `(lat, lon)` | Road route status | Measured road distance | Estimated duration | Visited / edges |
|---|---|---|---|---:|---:|---|
| Münster Hbf → Dortmund Hbf | `(51.956410, 7.635790)` | `(51.517890, 7.459280)` | `connected` | `58,544.220 m` (`58.54 km`) | `3,467.6 s` (`57.8 min`) | `3,369` nodes / `142` edges |
| Dortmund Hbf → Münster Hbf | `(51.517890, 7.459280)` | `(51.956410, 7.635790)` | `connected` | `57,768 m` (`57.77 km`) | `56.6 min` | `4,323` nodes / `137` edges |
| Münster Hbf → Universität Münster | `(51.956410, 7.635790)` | `(51.958580, 7.610740)` | `connected` | `3.15 km` | `4.3 min` | `159` nodes / `17` edges |
| Dortmund Hbf → TU Dortmund | `(51.517890, 7.459280)` | `(51.488680, 7.411940)` | `connected` | `6.41 km` | `8.2 min` | `759` nodes / `29` edges |
| Dortmund Hbf → Flughafen Dortmund (`DTM`) | `(51.517890, 7.459280)` | `(51.517020, 7.613130)` | `connected` | `12.94 km` | `13.5 min` | `1,770` nodes / `51` edges |

## Expected versus measured distances and tolerances

Independent geodetic references were cross-checked without using the tested implementation to generate expected values (Vincenty 1975 Table 1 published WGS 84 benchmark + independent PostGIS 3.7 `ST_Distance(..., ::geography)` GeographicLib/Karney engine):

| Reference pair | Independent expected / PostGIS reference | Measured Python Vincenty | Declared tolerance | Result |
|---|---|---:|---:|---|
| Flinders Peak ↔ Buninyong (Vincenty 1975 Table 1) | `54,972.271 m` (published) & PostGIS `ST_Distance` | `54,972.271 m` | `±0.01 m` (published) / `±0.05 m` (PostGIS) | PASS |
| Münster ↔ Dortmund (GeoNames `2867543` ↔ `2935517`) | PostGIS `ST_Distance(..., ::geography)` | `50,988.802 m` | `±0.05 m` | PASS |
| Münster ↔ Singapore (GeoNames `2867543` ↔ `1880252`) | PostGIS `ST_Distance(..., ::geography)` | `10,323,149.796 m` | `±1.00 m` | PASS |
| Anti-meridian `(0.0, 179.5)` ↔ `(0.0, -179.5)` | `111,319.491 m` (WGS 84 equator `1°`) & PostGIS | `111,319.491 m` | `±0.05 m` | PASS |
| Identical point (`Münster` ↔ `Münster`) | `0.000 m` | `0.000 m` (`identical_point`) | exact `0.0` | PASS |

## Missing-location and broken-route results

| Negative / edge scenario | Observed status | Road distance | Separate fallback / safeguard |
|---|---|---:|---|
| Missing origin (`None → Dortmund`) | `missing_origin` | `None` | Never defaulted to `(0, 0)` |
| Missing destination (`Münster → None`) | `missing_destination` | `None` | Never defaulted to `(0, 0)` |
| Missing both endpoints (`None → None`) | `missing_endpoints` | `None` | Explicit failure reason |
| Non-finite (`NaN`) or partial pair (`route_raw`) | `invalid_coordinates` | `None` | Rejected before graph lookup |
| Münster Hbf → Singapore (intercontinental) | `out_of_coverage` | `None` | Separate geodesic fallback `10,322.53 km` explicitly labelled `NOT a drivable road route` |
| Swapped Münster `(7.62571, 51.96236)` → Dortmund | `out_of_coverage` | `None` | Flagged `likely_swapped_axes = True` |
| Tight snap budget (`10 m`) | `snap_distance_exceeded` | `None` | Exact nearest-node snap distance reported |
| Synthetic one-way reverse (`D → A`) | `unreachable` | `None` | Never returns `0.0 m` connected route |
| Synthetic disconnected component (`A → ISO`) | `disconnected` | `None` | Component-level separation detected |
| Bounded search budget (`max_visited_nodes = 5`) | `search_limit_exceeded` | `None` | Terminates deterministically at `5` visited nodes |
| Explicit valid `(0.0, 0.0)` coordinate | Valid `Wgs84Coordinate` | `out_of_coverage` for NRW | Preserved without conflation with missingness |

## Offline map verification evidence

The Phase 05 offline viewer (`GET /v1/geography/viewer`) was verified live over loopback (`127.0.0.1`) in a real Chromium webview browser **and** via automated HTTP/CSP regression tests (`test_g_offline_map_viewer_csp_zero_external_assets_and_api_endpoints`):

- **Host-verified browser origins:** Strictly `http://127.0.0.1:<loopback_port>` (`blocked_origins: none`). All `4` browser network requests (`document`, `stylesheet`, `script`, `fetch`) served HTTP `200 OK` from loopback with **zero** external tile servers, remote fonts, CDN scripts, geocoding APIs, or telemetry calls.
- **Strict Content-Security-Policy & console hygiene:** Initial live browser testing caught one inline `style="..."` attribute violating `style-src 'self'`; after moving that rule to `map_viewer.css`, live browser re-verification confirmed **`0` console errors and `0` CSP violations** under `Content-Security-Policy: default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; font-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'`.
- **Rendered features confirmed in live Chromium DOM & screenshot inspection:**
  - Scenario 1 (`Münster ↔ Dortmund Route`): `15` administrative boundary polygons (`Münster`, `Dortmund`, + `13` corridor municipalities), `6,868` rendered road segments (`9,587` directed edges in dataset), `38` public place markers, `1` connected route polyline (`58.54 km`, `57.8 min`, `142 edges`), `4` physical/uncertainty circles, and always-visible attribution (`Geobasis NRW (dl-de/zero-2-0) | © OpenStreetMap contributors (ODbL 1.0) | GeoNames (CC BY 4.0, subset extract)`).
  - Scenario 2 (`GF-017 Münster ↔ Singapore`): `status = out_of_coverage`, `0` route polylines, `0` physical observation circles, `1` distinct diamond network reference marker (`Münster`), explicit missing-location entries (`EV-102`, `EV-103`), and separate international network inset (`Singapore`, `10,323.38 km`, `establishes_physical_travel=false`).
  - Scenario 3 (`Missing Location & Broken Route`): `status = missing_destination`, `0` route polylines, **`0` physical markers** (`SYN-MISSING-OBS` produces zero phantom markers), explicit missing-location status card.
  - Scenario 4 (`Physical Uncertainty vs Network Ref`) & Zoom controls: verified distinct blue physical circle + dashed uncertainty radius versus purple network diamond, and interactive SVG `viewBox` zoom/reset updates.

## Database migration and rollback results

Verified live against ephemeral loopback PostgreSQL 17 + PostGIS 3.7 (`docker.io/postgis/postgis@sha256:c4c424f996dad4a871e94ec161c8cebe9721e7654d5cef36a3d2b0b94be5d30a`) under `GFT_REQUIRE_LIVE_DB=1`:

- **Fresh migration hops:** `0005_phase05_geography ↔ 0004_phase03a_availability ↔ 0003_phase03a_final_remediation ↔ 0002_phase03a_remediation ↔ 0001_initial_storage ↔ base ↔ head` all passed cleanly.
- **Populated database migration (`0004 → 0005 → 0004 → 0005`):** Tenant-scoped `evidence.observable_events` and cross-tenant `FORCE ROW LEVEL SECURITY` (`DEMO` vs `TENANT-B`) survived upgrade and downgrade without loss or leakage.
- **Populated legacy Phase 03 migration (`0001 → 0005`):** Preserved existing Phase 03A M-01 conflict consolidation, `quality_finding_aliases`, outbox references, and legacy quarantine purge reconciliation.
- **Spatial & access verification:** Confirmed `GIST` spatial indexes across all 5 spatial tables, exact `SRID = 4326`, PostGIS `ST_IsValid` CHECK constraint rejecting a self-intersecting bowtie polygon, read-only `SELECT` (and `DELETE` denial) for `gft_reader_role`/`gft_ingest_role`/`gft_eval_role`, full denial for `gft_config_role`, zero `tenant_id` columns in `geography.*`, idempotent re-import, version-overwrite rejection (`DatasetVersionConflictError`), interrupted-import atomic rollback, multi-version historical `as_of` reproducibility, and bit-for-bit routing parity between PostGIS-loaded and bundle-loaded road graphs.

## Previous correction preservation matrix

| Phase / correction | Safeguard invariant | Phase 05 verification result |
|---|---|---|
| Phase 00D / ADR-11 | Privacy hygiene & attribution boundaries | Preserved; `tools/check_privacy.py` (`106/106`) and privacy scan clean |
| Phase 01B / ADR-12 | Hash-pinned Foundation locks, pinned PostGIS digest, deterministic archive & SBOM | Preserved identically (zero lock/digest changes; `check_supply_chain.py all` identical across Python `3.14.4` and `3.12.16`; `6/6` Phase 01 tests pass) |
| Phase 02 | Strict v1 contracts, truth isolation, secret redaction, quarantine allowlisting | Preserved (`49/49` Phase 02 tests pass; AST guard confirms zero truth/LLM/MCP imports in `geography/`) |
| Phase 03 / 03A (incl. H-01, M-01) | Trusted auth clock, forced RLS, 4 roles, `T01` 100× replay, historical aliases, dual-timestamp completeness, atomic outbox, backup/restore | Preserved (`15/15` Phase 03/03A tests pass under `GFT_REQUIRE_LIVE_DB=1` including all 11 mandatory live PostGIS tests) |
| Phase 04 / 04A (H-01, H-02, H-03, M-01, M-02, R-01, R-02) & ADR-13 | Alias cutoffs, `CaseTraceRegistry`, conservative physical travel, missing-evidence transfer consistency, completeness-vs-freshness, pre-write cross-trace rejection, alias metadata parity, frozen HTTP/CLI JSON parity | Preserved (`11/11` Phase 04 + `12/12` Phase 04A tests pass identically; ADR-13 thresholds and `GF-017` non-fabrication explicitly verified in `test_phase05_geography.py`) |

## Complete test counts and actual outcomes

- **Generic execution mode:** `cpu-only (default)`. No host, hardware, network, or local path inventory collected.
- **Software versions verified:** Python `3.12.16` (isolated hash-locked Phase 01B venv), Python `3.14.4` (offline stdlib checks), PostgreSQL `17` + PostGIS `3.7` (`docker.io/postgis/postgis@sha256:c4c424f996dad4a871e94ec161c8cebe9721e7654d5cef36a3d2b0b94be5d30a`), `fastapi 0.170.3`, `uvicorn 0.58.0`, `pydantic 2.14.4`, `sqlalchemy 2.1.10`, `alembic 1.20.1`, `psycopg 3.3.11` (binary), `pytest 9.2.0`, `ruff 0.17.8`, `requests 2.34.2`, Docker CLI `29.10.2`, Git `2.53.0`.

| Suite / check | Passed | Failed | Skipped | Measured detail |
|---|---:|---:|---:|---|
| Full `pytest` suite (`GFT_REQUIRE_LIVE_DB=1`) | `105` | `0` | `0` | `test_phase01_supply_chain.py` (`6`), `test_phase02_contracts.py` (`49`), `test_phase03_storage.py` (`15`: 4 unit + 11 live PostGIS), `test_phase04_vertical_slice.py` (`11`: 6 unit + 5 live PostGIS/HTTP/CLI), `test_phase04a_remediation.py` (`12`: 9 unit + 3 live PostGIS/HTTP/CLI), `test_phase05_geography.py` (`12`: 9 unit/HTTP + 3 live PostGIS) |
| Live offline Chromium browser verification (`T02`) | `4` scenarios | `0` | `0` | `4` same-origin loopback requests, `0` external requests, `0` CSP/console errors, verified boundaries/roads/places/route/attribution/missing-location/broken-route/zoom |
| Static analysis (`ruff check src migrations tests tools/check_supply_chain.py`) | `1` | `0` | `0` | `All checks passed!` (`0` errors) |
| Supply-chain verifier (`check_supply_chain.py all`, Python `3.14.4` & `3.12.16`) | `2` | `0` | `0` | Both interpreters: 6 locks valid (`52` Python, `0` browser, `1` image), identical 74-file deterministic archive `sha256=0c454ed9be6b3e89afdc5d6b74552800128f68e532b82faf6769dcda53141caa`, verified 53-component CycloneDX 1.5 SBOM, `5/5` isolated offline checks, `27` negative + `1` positive checks |
| Kit & full-plan mirror check (`python3 -I -B tools/check_kit.py`) | `1` | `0` | `0` | Verified all registered Markdown files, local links, 40 ordered phases, exact 28-section full-plan mirror parity, and offline `GF-017` checks |
| Privacy & ignore policy check (`python3 -I -B tools/check_privacy.py`) | `106` | `0` | `0` | `88` exclusions + `18` eligible probes passed; Docker static deny-all `PASS` |
| Offline tabletop demo (`tools/read_demo.py {first,update,compare}`) | `3` | `0` | `0` | All 3 modes exited `0` |
| Git hygiene & cleanup (`git diff --check`, stray containers, privacy scan) | `1` | `0` | `0` | Whitespace clean, `0` staged files, `0` commits, `0` stray containers, raw cache removed, ephemeral venv removed |

## Security, privacy and supply-chain assessment

- **Supply chain:** Zero changes to `pyproject.toml`, `runtime.lock.txt`, `development.lock.txt`, `research-cpu.lock.txt`, `research-accel.lock.txt`, `browser.lock.json`, or `images.lock.json`. Clean-room deterministic build manifest expanded cleanly from `55` to `74` reviewed files with verified byte-identical `sha256=0c454ed9be6b3e89afdc5d6b74552800128f68e532b82faf6769dcda53141caa` across Python `3.14.4` and `3.12.16`.
- **Network & browser egress isolation:** Viewer enforces strict `Content-Security-Policy` (`default-src 'none'`, `'self'`-only scripts/styles/fetch), disables FastAPI CDN docs, and verified `0` external network calls in a real Chromium browser.
- **Database least privilege & isolation:** Shared public `geography.*` tables hold zero tenant or customer data, block all writes from application roles, and leave all 11 tenant-scoped RLS tables isolated.
- **Privacy & ADR-11 discipline:** Zero developer identities, Git values, local paths, device inventories, private books, real customer records, or residential addresses appear in code, geographical extracts, fixtures, or documentation.

## CPU and bounded-memory considerations

- **Execution profile:** `cpu-only (default)`; zero GPU or accelerator libraries required.
- **Measured CPU & memory budgets (local isolated Python `3.12.16`):**
  - Full verified bundle load (`15` boundaries + `38` places + `7` network hubs + `5,168` road nodes + `9,587` directed edges + SHA-256 verification of all 4 artifacts): **`781.0 ms`**, peak traced Python memory **`41.90 MB`** (`28.52 MB` steady-state).
  - Intercity shortest-path Dijkstra (`Münster Hbf → Dortmund Hbf`, `3,369` visited nodes, `142` edges): **`15.01 ms`**.
  - Explicit hard limits enforced in `importers.py` and `routing.py`: `MAX_RAW_EXTRACT_BYTES = 32 MiB`, `MAX_BUNDLE_ARTIFACT_BYTES = 8 MiB`, `MAX_CONTRACTED_ROAD_NODES = 25,000`, `MAX_CONTRACTED_ROAD_EDGES = 50,000`, `max_snap_distance_meters = 1,500 m`, `max_visited_nodes = 50,000`.

## Reproducibility instructions

```sh
# 1. Zero-dependency offline checks (Python 3.12-3.14 stdlib + local Git)
python3 -I -B tools/read_demo.py first
python3 -I -B tools/read_demo.py update
python3 -I -B tools/read_demo.py compare
python3 -I -B tools/check_kit.py
python3 -I -B tools/check_privacy.py
python3 -I -B tools/check_supply_chain.py all

# 2. Isolated hash-locked Python 3.12 environment + full live PostGIS test suite
python3.12 -m venv /tmp/gft_verify_venv
/tmp/gft_verify_venv/bin/pip install --require-hashes --only-binary=:all: --no-deps \
  -r supply_chain/locks/runtime.lock.txt -r supply_chain/locks/development.lock.txt
/tmp/gft_verify_venv/bin/ruff check src migrations tests tools/check_supply_chain.py
GFT_REQUIRE_LIVE_DB=1 /tmp/gft_verify_venv/bin/python -m pytest -v tests

# 3. Optional local offline geographical viewer launch (loopback only)
PYTHONPATH=src /tmp/gft_verify_venv/bin/python -c \
  "from pathlib import Path; import uvicorn; from geofintrust.geography import GeographyService, create_geography_app; \
   uvicorn.run(create_geography_app(GeographyService.from_bundle_dir(Path('data/reference/phase05_muenster_dortmund'))), host='127.0.0.1', port=18765)"
```

## Outstanding approvals, limitations and risks

- **Pending independent review & ADR acceptance:** Engineering self-verified Phase 05; independent read-only human review and owner acceptance of proposed [ADR-14](../decisions/DECISIONS.md) remain pending.
- **No pending dependency proposals for Phase 05:** Zero new packages were needed; future phases (`06` SimPy, `10` full interactive dashboard, `12+` ML) will follow [DEPENDENCIES.md](DEPENDENCIES.md) when authorized.
- **Routing and coverage scope limitations:** Regional road coverage is intentionally bounded to the Münster–Dortmund corridor (`motorway` through `secondary` corridor-wide plus `tertiary` in urban cores) without turn-restriction relations, live traffic, residential streets, or rail/pedestrian/cycling routing.
- **Historical geographical availability:** The acquired reference extract (`2026-12-30 UTC`) post-dates the fictional `GF-017` timestamp (`2026-11-03 UTC`); strict temporal resolution therefore reports `historical_reference_unavailable`, and retrospective contextualization explicitly sets `historical_existence_unproven = True`.
- **Upstream data-licence maintenance:** Redistribution of `data/reference/phase05_muenster_dortmund/` requires preserving [LICENSES_AND_ATTRIBUTION.txt](../../data/reference/phase05_muenster_dortmund/LICENSES_AND_ATTRIBUTION.txt) and visible map attribution for `ODbL-1.0` and `CC-BY-4.0`. Periodic `pip-audit` and PostGIS digest refreshes remain due by `2027-03-29 UTC`.

## Rollback procedure

1. On any database migrated to `0005_phase05_geography`, execute `alembic downgrade 0004_phase03a_availability` and re-apply `apply_role_grants()` (verified live to drop the `geography` schema cleanly while preserving all 11 tenant-scoped tables and RLS policies).
2. Because zero Git commits, zero dependency lock changes, and zero system Python modifications occurred, removing the new Phase 05 modules (`src/geofintrust/geography/`), migration (`migrations/versions/0005_phase05_geography.py`), reference bundle (`data/reference/phase05_muenster_dortmund/`), tests (`tests/test_phase05_geography.py`), and Phase 05 documentation/manifest edits restores the exact Phase 04A baseline.

## Phase 06 technical readiness assessment

- **Phase 05 verdict:** **`PASS WITH LIMITATIONS`** — all Phase 05 roadmap items and Acceptance Test `T02` requirements are verified with real licensed geographical extracts, live PostGIS spatial storage, real Chromium offline browser verification, and `105 passed, 0 failed, 0 skipped` tests under `GFT_REQUIRE_LIVE_DB=1`.
- **Technical readiness for Phase 06 (`Synthetic customers, devices and movement`):** **Technically ready** pending independent read-only human review of Phase 05, owner review of proposed [ADR-14](../decisions/DECISIONS.md), separate owner authorization for Phase 06, and dependency review/approval if `SimPy`/`NumPy` are introduced for Phase 06 simulation. **Phase 06 has not begun, and zero Git operations have been performed.**
