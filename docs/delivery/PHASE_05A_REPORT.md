# Phase 05A Corrective Implementation and Regression Verification Report

- **Date (UTC):** 2026-12-30
- **Phase:** `05A` — Targeted corrective implementation and regression verification for Phase 05 (*Real geographical context*, acceptance test `T02`)
- **Owner role:** GIS / Platform Engineering
- **Execution mode:** `cpu-only` (default; zero accelerators, zero external GIS or browser dependencies added)
- **Software versions:** Python `3.12.16` (locked isolated runtime/dev tracks per `ADR-12`), PostgreSQL `17` / PostGIS `3.7` (pinned digest `sha256:c4c424f996dad4a871e94ec161c8cebe9721e7654d5cef36a3d2b0b94be5d30a`), Alembic `1.20.1`, FastAPI `0.170.3`, Pydantic `2.14.4`, SQLAlchemy `2.1.10`, `psycopg` `3.3.11`, `pytest` `9.2.0`, `ruff` `0.17.8`
- **Final verdict:** `PASS WITH LIMITATIONS`

## 1. Executive summary and final verdict

An independent read-only review of Phase 05 reproduced all 105 baseline tests (including mandatory live PostGIS verification) and identified five correctness findings (`H-01`, `H-02`, `H-03`, `M-01`, `M-02`) and two bounded-resource hardening concerns (compressed geographical inputs and observation assessment scalability).

Phase 05A independently reproduced all five findings with failing pre-fix probes (`5 failed`), implemented targeted fixes across `src/geofintrust/geography/` and a new reversible migration `migrations/versions/0006_phase05a_activation_history.py` (preserving migrations `0001`–`0005` and `PHASE_05_REPORT.md` intact), added 10 comprehensive permanent regression tests in `tests/test_phase05a_remediation.py`, and re-verified the updated offline geographical viewer in a real browser with zero external requests and zero CSP or console errors.

All 115 automated tests (105 baseline + 10 new Phase 05A regression tests) pass with `GFT_REQUIRE_LIVE_DB=1` (`115 passed, 0 failed, 0 skipped`). All offline governance, privacy, documentation mirror, and supply-chain checks pass without adding any external dependency or modifying approved locks.

Phase 05A achieves **`PASS WITH LIMITATIONS`**: all five independent findings and both resource-boundary hardening requirements are verified closed; remaining caveats are documented scope boundaries (arterial-only road resolution below tertiary streets, pending owner review of proposed `ADR-14`, and absence of Phase 18 IAM/Keycloak integration).

## 2. Independent findings and root-cause analysis

| ID | Severity | Finding summary | Root cause in Phase 05 baseline | Phase 05A remediation |
|---|---|---|---|---|
| `H-01` | High | Future or late-available observations (`occurred_at > as_of` or `available_at > as_of`) influenced geographical assessments, establishing physical travel and calculating connected routes at an earlier cutoff (`2027-01-01T10:00:00Z`). | `GeographyService.assess_observations_context()` applied `as_of` only to geographical dataset selection via `resolve_dataset()` and did not filter input `ObservationRecord` items through `FeatureConsumerBoundary` before deriving temporal bounds, network references, missing-location IDs, travel pairs, or routes. | Every observation passes through `FeatureConsumerBoundary(tenant_id=scope.tenant_id, decision_at=as_of)` enforcing `occurred_at <= as_of AND available_at <= as_of` before any derivation. Strict UTC validation (`require_utc_instant`) rejects naive and non-UTC timestamps everywhere. `allow_retrospective_reference` governs reference geography only and never admits future customer observations. |
| `H-02` | High | Two physical observations with identical `subject_ref` and `observed_device_ref` across different `tenant_id` values or unrelated `trace_id` values produced `physical_travel_status = "observed_physical"` and a connected road route. | `assess_observations_context()` accepted only optional `expected_subject_ref` without requiring a trusted tenant/trace scope, and `assess_physical_travel_pair()` did not verify `tenant_id` or `trace_id` compatibility. | Introduced explicit fail-closed `GeographicAssessmentScope` (`case_trace` default or explicitly authorized `subject_multi_session` with optional `authorized_trace_ids`). `assess_observations_context()` rejects `scope=None`, cross-tenant records (`CrossTenantBoundaryError`), cross-trace records (`GeographicScopeError`), and mismatched subjects before any processing. Low-level `assess_physical_travel_pair()` independently enforces `tenant_id` equality (`TENANT_MISMATCH`) and `trace_id` equality (`TRACE_MISMATCH`, unless `allow_cross_trace=True` is explicitly passed). |
| `H-03` | High | In live PostGIS, importing `V2` with `activate=False` (or rolling back from `V2` to `V1`) left `get_active_manifest()` reporting `V1`, while default `lookup_coordinate()` and `route()` resolved `V2`. | `GeographyService.resolve_dataset()` delegated `as_of=None` queries to `resolve_dataset_temporality(list_manifests())`, which selected the latest version by `(available_at, effective_from, dataset_version_id)` rather than the explicitly activated DB version. Viewer route helpers also omitted pinning `dataset_version_id`. | Added append-only `geography.dataset_activation_history` (`0006_phase05a_activation_history.py`) with PostgreSQL transaction-scoped advisory locks (`pg_advisory_xact_lock`). `resolve_dataset(as_of=None)` strictly follows `get_active_dataset_record()`, returning explicit `no_active_dataset` / `NoActiveDatasetError` (HTTP `503`) if none is active. Historical `as_of` queries resolve via `dataset_activation_history` checking `activated_at`, `recorded_at`, `imported_at`, `available_at`, `effective_from`, and subsequent deactivations, preventing staged or late backdated imports from altering historical results. Every service method and `build_offline_viewer_scene()` pins a single resolved `dataset_version_id` across all nested calls. |
| `M-01` | Medium | Distinct real public places (`Rathaus ↔ Hansaplatz`, `189.80 m` apart; `Bezirksverwaltungsstelle ↔ Dortmund-Hörde`, `60.59 m` apart) returned `status = "same_point"`, `road_distance_meters = 0.0`, `estimated_duration_seconds = 0.0`. | `RoadGraph.route()` combined coordinate equality and snapped-node equality in one branch: `if (lat1 == lat2 and lon1 == lon2) or o_nid == d_nid: return status="same_point"`. | Reserved `same_point` (`0.0 m`, `0.0 s`) strictly for genuinely identical coordinates within `SAME_POINT_TOLERANCE_METERS = 0.01` (1 cm WGS 84 geodesic). Distinct endpoints snapping to the same arterial node return explicit `status = "same_snapped_node"`, `road_distance_meters = None`, `estimated_duration_seconds = None`, empty route geometry, preserved `origin_snap_distance_meters` and `destination_snap_distance_meters`, and optional separately labelled `geodesic_fallback_reference`. Offline viewer Scenario 5 explicitly displays this state with zero fabricated road polylines. |
| `M-02` | Medium | An OSM way referencing nodes `[1, 2, 3]` with intermediate node `2` missing fabricated two directed edges connecting `1 ↔ 3`. | `import_osm_road_graph()` filtered missing nodes in place (`[int(n) for n in way.get("nodes", []) if int(n) in raw_nodes]`), collapsing non-adjacent surviving nodes into adjacent pairs. | Replaced in-place filtering with `_split_contiguous_node_runs()`, splitting every way at any missing, invalid-geometry, or malformed node reference into maximal contiguous runs of genuinely adjacent present nodes (`len >= 2`). Gap-adjacent boundary nodes are added to `junctions` so degree-2 contraction never merges across incomplete extraction boundaries. Added `RoadGraphImportResult` and `import_osm_road_graph_detailed()` with deterministic redacted `rejection_reasons` and `skip_reasons` accounting. |

## 3. Before-and-after regression evidence

Before applying any code edits, an ephemeral reproduction harness verified all five independent findings against the unmodified Phase 05 implementation (`5 failed in 5.01s`):

| Finding | Pre-fix observed defect | Post-fix verified behavior | Permanent regression test |
|---|---|---|---|
| `H-01` | `assess_observations_context(as_of=2027-01-01T10:00Z)` returned `observed_physical` and `connected` route when observation 2 had `available_at=10:15Z` or `occurred_at=10:30Z`. | Output with future/late-available physical, network, or missing-coordinate observations is byte-identical JSON to eligible-only baseline (`unestablished`, `contextual_road_route=None`, `eligible_observation_count=1`); `strict_temporal=True` raises `TemporalLeakageError`; naive/non-UTC timestamps raise `ValueError`. | `test_h01_observation_cutoff_visibility_backdated_future_boundaries_and_invariance`, `test_h01_retrospective_reference_never_leaks_future_observations_and_gf017_cutoff`, `test_h01_naive_and_non_utc_timestamps_rejected_everywhere` |
| `H-02` | Cross-tenant (`DEMO` vs `TENANT-B`) and cross-trace (`TRACE-1` vs `TRACE-2`) pairs with identical `subject_ref` and `observed_device_ref` returned `observed_physical` and `connected`. | Service rejects `scope=None` (`GeographicScopeError`), cross-tenant inputs (`CrossTenantBoundaryError`), and cross-trace inputs (`GeographicScopeError`); low-level `assess_physical_travel_pair()` emits `unestablished` with `TENANT_MISMATCH` / `TRACE_MISMATCH`; explicitly authorized `subject_multi_session` scope works only for authorized same-tenant traces. | `test_h02_tenant_subject_device_and_trace_attribution_enforcement` |
| `H-03` | Live PostGIS default `lookup_coordinate` and `route` returned staged `V2` (`activate=False`) while `V1` was active, and kept returning `V2` after rolling back to `V1`. | Default lookup, routing, endpoints, assessment, and offline viewer all follow the explicitly active version across staging, activation, rollback, repeated activation, deactivation (HTTP `503`), backdated late imports, explicit pinned queries, and concurrent multi-threaded switches — verified with measurably distinct `V1` vs `V2` places, hubs, and edge lengths. | `test_h03_live_postgis_activation_staging_rollback_backdating_and_concurrency`, `test_h03_standalone_bundle_activation_and_rollback` |
| `M-01` | Dortmund `Rathaus ↔ Hansaplatz` (`189.80 m`) and `Bezirksverwaltungsstelle ↔ Dortmund-Hörde` (`60.59 m`) returned `status="same_point"`, `road_distance_meters=0.0`, `estimated_duration_seconds=0.0`. | Both real pairs and close distinct points (`~2.2 m`) return `status="same_snapped_node"`, `road_distance_meters=None`, `estimated_duration_seconds=None`, empty route geometry, preserved snap distances (`224.2 m` / `346.6 m` on `OSM-N-21656180`), and separately labelled geodesic fallback (`189.80 m` / `60.59 m`); identical coordinates remain `same_point` (`0.0 m`, `0.0 s`). | `test_m01_distinct_endpoints_sharing_snapped_node_never_return_zero_duration` |
| `M-02` | Way `[1, 2, 3]` with missing node `2` produced 2 directed edges (`OSM-N-1 ↔ OSM-N-3`). | Produces `0` edges with `rejection_reasons={"incomplete_way_no_valid_segment": 1, "missing_node_reference": 1}`; handles missing first/last/multiple gaps, invalid node geometry, malformed node references, one-way forward/reverse gaps, gap-boundary contraction preservation, and disconnected component preservation. | `test_m02_incomplete_ways_split_without_bridging_gaps_and_preserve_topology` |

## 4. Resource-boundary hardening assessments

### A. Compressed geographical inputs (`src/geofintrust/geography/importers.py`)

- **Streaming bounded decompression:** Added `_read_bounded_stream()`, `_read_bounded_file()`, `_validate_zip_archive()`, and `_read_bounded_zip_member()` reading in `64 KiB` chunks and aborting immediately on exceeding explicit decompressed byte caps — protecting against gzip bombs and spoofed ZIP uncompressed-size headers before JSON or Shapefile parsing begins.
- **Explicit archive and parser budgets:**
  - `MAX_ZIP_ENTRIES = 64` (rejects excessive archive members)
  - `MAX_DECOMPRESSED_ZIP_MEMBER_BYTES = 64 MiB` (per member; total archive `<= 256 MiB`)
  - `MAX_DECOMPRESSED_GZIP_BYTES = 32 MiB` (real bundle `road_graph.json.gz` inflates to `5.12 MiB`)
  - `MAX_SHAPEFILE_RECORDS = 50,000`, `MAX_BOUNDARY_VERTICES = 100,000`
  - `MAX_RAW_OSM_ELEMENTS = 250,000`
  - `MAX_GEONAMES_LINES = 250,000`, `MAX_GEONAMES_LINE_BYTES = 16,384` (prevents unbounded single-line allocation)
- **Archive safety:** Rejects ZIP path traversal (`..`, absolute paths, backslashes, null bytes) and symbolic link entries (`S_ISLNK`).
- **Verification:** `test_resource_hardening_a_bounded_gzip_zip_traversal_symlinks_and_counts` verifies early rejection with tiny controlled synthetic fixtures and reduced test budgets while preserving full compatibility with `data/reference/phase05_muenster_dortmund/`.

### B. Observation assessment scalability (`src/geofintrust/geography/service.py`)

- **Explicit CPU-first budgets:** Added `DEFAULT_MAX_ASSESSMENT_OBSERVATIONS = 500` and `DEFAULT_MAX_PAIR_ASSESSMENTS = 2,000` (configurable per call via `max_observations` and `max_pair_assessments`).
- **Fail-explicitly without silent truncation:** Observation count is validated before scope/temporal scanning, and candidate physical-pair count (`phys * (phys - 1) // 2 + phys * non_phys`) is validated before allocating any `PhysicalTravelAssessment` objects. Exceeding either cap raises `GeographicBudgetExceededError` rather than silently truncating inputs and risking false `unestablished` or incomplete assessments.
- **Deterministic chronological ordering:** Eligible observations are sorted deterministically by `(occurred_at, available_at, event_id)`, ensuring byte-identical outputs regardless of input ordering.
- **Verification:** `test_resource_hardening_b_observation_and_pair_budgets_fail_explicitly` confirms explicit rejection above both thresholds and deterministic invariance at exact budget limits.

## 5. Dataset regeneration decision and empirical audit

An empirical audit of the existing Phase 05 real reference bundle (`GEO-NRW-MS-DO@2026.12.30-r1` under `data/reference/phase05_muenster_dortmund/`) established:

1. **Upstream acquisition integrity:** The Overpass road extraction used recursive descent `(._;>;); out body;`, retrieving 100% of referenced OSM nodes (`78,801` nodes) with `rejected_count = 0` recorded in `manifest.json`.
2. **Vertex-step topology inspection:** Scanning every consecutive vertex pair across all `9,587` directed edges in `road_graph.json.gz` (decompressed size `5,116,286 bytes` / `5.12 MiB`) found a maximum single vertex step of `3,297.99 m`, occurring strictly on the forward and reverse edges of `L 510` (`Altenberger Straße` / `Hohenhorst`, `length_meters = 3,297.997 m` vs direct geodesic `3,297.993 m` across four genuinely contiguous straight rural OSM ways `68008220`, `122071208`, `122073889`, `1309112340`). Zero fabricated node-gap bridges exist in the bundle.
3. **Decision:** Regeneration is **not required**. In accordance with immutability and provenance preservation rules, `GEO-NRW-MS-DO@2026.12.30-r1`, its SHA-256 digests, and `LICENSES_AND_ATTRIBUTION.txt` remain unmodified.

## 6. Files, contracts and database changes

### Created files

- `migrations/versions/0006_phase05a_activation_history.py` — Reversible Alembic migration adding append-only `geography.dataset_activation_history` (`id`, `dataset_version_id`, `action` in `{'activated', 'rolled_back', 'deactivated'}`, `activated_at`, `recorded_at`, `previous_dataset_version_id`, `reason`), backfilling prior activated `0005` rows, and applying read-only `SELECT` grants for `gft_reader_role`, `gft_ingest_role`, `gft_eval_role` (denied `gft_config_role` and `PUBLIC`). Migrations `0001`–`0005` remain completely untouched.
- `tests/test_phase05a_remediation.py` — 10 permanent automated tests covering `H-01`, `H-02`, `H-03` (including live PostGIS and concurrency), `M-01`, `M-02`, and Resource-Boundary Hardening A & B.
- `docs/delivery/PHASE_05A_REPORT.md` — This corrective verification report.

### Modified code, tests and manifests

- `src/geofintrust/geography/provenance.py` — Added `require_utc_instant()`, `build_temporality_resolution()`, `dataset_imported_at`/`dataset_activated_at`, and `explicit_version_pinned`/`no_active_dataset` temporality states.
- `src/geofintrust/geography/models.py` — Added `GeographicAssessmentScope`, `GeographicScopeError`, `GeographicBudgetExceededError`, `"same_snapped_node"` and `"dataset_unavailable"` route statuses, and scope/eligible-count fields on `GeographicContextAssessment`.
- `src/geofintrust/geography/distance.py` — Strengthened `assess_physical_travel_pair()` to enforce `tenant_id` match (`TENANT_MISMATCH`), `trace_id` match (`TRACE_MISMATCH`, with explicit opt-in `allow_cross_trace=False`), and `occurred_at <= received_at <= available_at`.
- `src/geofintrust/geography/repository.py` — Added `NoActiveDatasetError`, `DatasetActivationRecord`, advisory-locked (`pg_advisory_xact_lock`) atomic import/activation/rollback/deactivation, `get_active_dataset_record()`, `get_dataset_record()`, `list_activation_history()`, and `resolve_dataset_version_for_cutoff()` backed by `dataset_activation_history`.
- `src/geofintrust/geography/service.py` — Enforced fail-closed `GeographicAssessmentScope`, `FeatureConsumerBoundary` observation cutoff filtering, explicit CPU-first observation/pair budgets, authoritative active/historical dataset resolution, thread-safe graph cache locking, and single-version pinning across all nested lookups and routes.
- `src/geofintrust/geography/routing.py` — Added `SAME_POINT_TOLERANCE_METERS = 0.01`, reserved `same_point` strictly for identical coordinates, returned explicit `same_snapped_node` for distinct endpoints sharing an arterial node, and surfaced resolution assumptions on every `RoadRouteResult`.
- `src/geofintrust/geography/importers.py` — Implemented `_split_contiguous_node_runs()`, gap-boundary junction preservation, `RoadGraphImportResult` / `import_osm_road_graph_detailed()`, and bounded streaming decompression + ZIP safety across all importers and `load_verified_bundle()`.
- `src/geofintrust/geography/viewer.py` and `src/geofintrust/geography/assets/map_viewer.js` — Pinned one single `dataset_version_id` across all scene queries and routes, added Scenario 5 (`short_unresolved_same_snapped_node`, Dortmund `Rathaus ↔ Hansaplatz`), rendered snap offsets and explicit unavailable distance/duration with zero fabricated road polyline, and mapped `NoActiveDatasetError` to HTTP `503`.
- `src/geofintrust/geography/__init__.py` — Exported new public Phase 05A symbols.
- `tests/test_phase05_geography.py` — Minimal strengthening updates only: passed explicit `GeographicAssessmentScope` in the three `assess_observations_context()` calls in `test_d_adr13_uncertainty_and_gf017_non_fabrication_and_temporality`, and extended `test_f_live_postgis_fresh_migration_0005_downgrade_reupgrade` to verify exact 6 tables at `0005` AND exact 7 tables (including `dataset_activation_history`) at `head` (`0006`) plus reversible `0006 ↔ 0005 ↔ 0004 ↔ head`. All 105 original tests and meaningful assertions remain preserved.
- `supply_chain/policy.json`, `tools/check_kit.py`, `PROJECT_STATUS.md`, `README.md`, `docs/architecture/GEOGRAPHY.md`, `docs/architecture/DATA.md`, `docs/architecture/THREAT_MODEL.md`, `docs/runbooks/STORAGE_OPERATIONS.md`, `docs/decisions/DECISIONS.md` (proposed `ADR-14` updated, still `Proposed for owner review`), and `GeoFinTrust-Full-Plan.md` mirror.

## 7. Offline viewer verification evidence

The updated Phase 05A viewer was served from an ephemeral loopback Uvicorn process (`127.0.0.1:18557`, stopped immediately after verification) and inspected in a real browser:

- **Readiness & network isolation:** `body[data-gft-map-ready="true"]`, `4` total network requests (`GET /v1/geography/viewer`, `/v1/geography/assets/map_viewer.css`, `/v1/geography/assets/map_viewer.js`, `/v1/geography/viewer/data`), 100% same-origin loopback (`0` third-party tile, CDN, font, geocoding, or external API requests), `0` console errors, `0` CSP violations.
- **Scenario 1 (`muenster_dortmund_route`):** `15` boundary polygons (`Münster`, `Dortmund`, and 13 corridor municipalities), `6,868` rendered road paths, `38` public place markers, `1` connected route path, visible attribution bar (`Geobasis NRW (dl-de/zero-2-0) | © OpenStreetMap contributors (ODbL 1.0) | GeoNames (CC BY 4.0, subset extract)`).
- **Scenario 3 (`missing_and_broken_route`):** `0` route paths, `0` observation markers (zero phantom markers), explicit `missing_destination` inspector panel.
- **Scenario 5 (`short_unresolved_same_snapped_node`, M-01):** `0` route paths (zero fabricated polyline), `2` physical endpoint markers (`SYN-SHORT-A`, `SYN-SHORT-B`), inspector displaying `Route status: same_snapped_node`, `Road distance / duration: unavailable (insufficient arterial graph resolution; never 0 m / 0 s)`, `Access snaps (origin / destination): 224.2 m / 346.6 m (node OSM-N-21656180)`, and `Separate geodesic reference (NOT a road route): 189.8 m (0.190 km)`.

## 8. Complete verification commands and actual results

| Verification command | Actual outcome |
|---|---|
| `ruff check src migrations tests tools/check_supply_chain.py` | Passed (`All checks passed!`) |
| `GFT_REQUIRE_LIVE_DB=1 python -m pytest -v tests/test_phase05a_remediation.py` | `10 passed in 10.84s` (`0 failed, 0 skipped`) |
| `GFT_REQUIRE_LIVE_DB=1 python -m pytest -v tests` | `115 passed` (`0 failed, 0 skipped`; covers Phase 01, 02, 03/03A, 04/04A, 05, and 05A including live PostGIS `base ↔ 0006` migrations, RLS, RBAC, HTTP/CLI parity, and concurrency) |
| `python3 -I -B tools/read_demo.py first` / `update` / `compare` | Passed cleanly (offline synthetic `GF-017` unchanged) |
| `python3 -I -B tools/check_kit.py` | Passed (`OK: 61 Markdown files, 497 local links, 40 phases, offline case checks`) |
| `python3 -I -B tools/check_privacy.py` | Passed (`Git probes: 106 passed, 0 failed (88 exclusions, 18 eligible)`; `Docker static policy only: PASS`) |
| `python3 -I -B tools/check_supply_chain.py all` | Passed on Python `3.14.4` and `3.12.16` (`6` separated locks valid: `52` python, `0` browser, `1` images; deterministic archive `sha256=0dea03bdbe829dc80a96f7b9ffd1589f7f56ee938ebab1d52694af34e3d000b1`, `75` files; CycloneDX 1.5 SBOM verified; `27` tamper rejections passed) |
| `git diff --check` | Passed cleanly (zero whitespace/conflict markers, zero staged files) |

## 9. Previous Phase 00–04A safeguard preservation

All 93 Phase 01–04A tests and all 12 Phase 05 tests continue to pass without weakening any assertion, preserving:
- Trusted authorization clock separation, tenant isolation, forced PostgreSQL RLS, and least-privilege non-superuser roles (extended cleanly to `geography.dataset_activation_history`).
- Simulation truth isolation (`TruthLeakageError`) and `FeatureConsumerBoundary` point-in-time admission (`occurred_at <= as_of AND available_at <= as_of`).
- Historical source completeness availability (`confirmed_at <= as_of AND available_at <= as_of`), historical quality-finding alias cutoff visibility, server-owned `CaseTraceRegistry` attribution, pre-persistence batch trace validation (`R-01`), timestamped alias requirements (`R-02`), missing-evidence transfer consistency (`M-01`), freshness vs completeness separation (`M-02`), ADR-13 conservative physical travel thresholds, duplicate replay deduplication, quarantine privacy, atomic outbox/rollback, and backup/restore reconciliation.

## 10. Privacy, supply-chain and CPU/memory assessment

- **Dependencies & locks:** Zero external packages added. `pyproject.toml`, `supply_chain/locks/*`, and the pinned PostGIS digest remain untouched. Only `migrations/versions/0006_phase05a_activation_history.py` was added to `supply_chain/policy.json`'s `clean_build_manifest`.
- **Privacy & classification:** Zero live banking records, zero private books, zero secrets, zero developer identities or local paths introduced into tracked files or reports. Shared `geography.*` tables hold zero tenant columns.
- **CPU & bounded memory:** Full 115-test live PostGIS suite completes in ~35 seconds on CPU only. Bounded streaming decompression (`64 KiB` chunks), explicit ZIP/gzip/feature/vertex limits, bounded Dijkstra search (`max_visited_nodes = 50,000`), and explicit observation/pair assessment budgets (`500` observations / `2,000` candidate pairs) prevent unbounded memory growth.

## 11. Known limitations and outstanding decisions

- **Proposed `ADR-14`:** Updated in `docs/decisions/DECISIONS.md` to reflect Phase 05A architecture and behavior; remains `Proposed for owner review` (not owner-accepted).
- **Arterial road resolution (documented for Phase 06):** Because residential and service streets below `tertiary` class remain excluded by the bounded Phase 05 extract scope, short urban journeys whose distinct endpoints snap to the same arterial node return explicit `same_snapped_node` with unknown road distance/duration and preserved snap offsets rather than a street-level drivable route. Phase 06 synthetic mobility must respect this resolution boundary and avoid expecting arterial routes for sub-block urban hops.
- **Routing scope:** Turn-restriction relations, conditional/time-of-day access, toll/dimension limits, live traffic, and non-motorized transport modes remain outside Phase 05/05A scope.
- **IAM & dashboard:** Production IAM/Keycloak integration belongs to Phase 18 and the full investigation dashboard belongs to Phase 10.

## 12. Rollback procedure

1. On a database holding migration `0006_phase05a_activation`, back up first if preserving activation history is required, then run `alembic downgrade 0005_phase05_geography` (drops only `geography.dataset_activation_history`, leaving `0001`–`0005` tables and tenant evidence intact) or `alembic downgrade 0004_phase03a_availability` to remove the entire `geography` schema.
2. Application-level dataset rollback between registered geographical versions requires no schema downgrade: run `GeographyAdminRepository.activate_version(prior_version_id, is_rollback=True)`, which atomically restores prior active resolution while preserving the full activation audit trail.

## 13. Phase 06 technical readiness assessment

Phase 05A closes all five independent review findings (`H-01`, `H-02`, `H-03`, `M-01`, `M-02`) and both resource-boundary hardening items while preserving all 105 baseline tests, real licensed Münster–Dortmund reference geography, live PostGIS verification, and real-browser offline viewer guarantees. Subject to independent read-only review of Phase 05A and owner review of proposed `ADR-14`, the geographical foundation is **technically ready for separate Phase 06 owner authorization**. Phase 06 work has not begun.
