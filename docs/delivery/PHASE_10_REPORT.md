# Phase 10 Completion Record — Map, Timeline and First Complete Demonstration

- **Date (UTC):** 2026-12-30
- **Phase:** `10` — Map, timeline and first complete demonstration (`T05`)
- **Owner role:** Frontend and QA Engineering
- **Reviewer role:** Pending independent read-only review and owner review of proposed `ADR-20`
- **Execution mode:** `cpu-only` (default; zero accelerators, zero new external Python or browser packages, zero database migrations)
- **Software versions:** Python `3.12.16` (locked isolated runtime/dev tracks per `ADR-12`), PostgreSQL `17` / PostGIS `3.7` (pinned digest `sha256:c4c424f996dad4a871e94ec161c8cebe9721e7654d5cef36a3d2b0b94be5d30a`), Alembic `1.20.1`, FastAPI `0.170.3`, Pydantic `2.14.4`, SQLAlchemy `2.1.10`, `psycopg` `3.3.11`, `uvicorn` `0.58.0`, `pytest` `9.2.0`, `ruff` `0.17.8`
- **Status / verdict:** `PASS WITH LIMITATIONS`

## Phase ID, prerequisites and objective

Phase 10 delivers the first complete analyst demonstration across Phases `04`–`09` under the [Foundation roadmap](ROADMAP.md), Acceptance Test [T05](ACCEPTANCE.md), and [SIMULATION_GIS.md](../research/SIMULATION_GIS.md):

- Build an offline **map**, **time slider**, **chronological event list**, and **case inspector** displaying network endpoints (distinct diamond symbols and dashed non-flight relations), location confidence and uncertainty radii, physical observations where available (server-side coarsened circles), transfer status and intent binding, server-verified user permissions, and immutable evidence IDs using **deterministic rules (`DEMO-PAY@1`) only**.
- Replay **two snapshots of the same case (`GF-017` at `2026-11-03T08:07:00Z` and `2026-11-03T08:12:00Z`)** (`T05`) producing two reproducible point-in-time states, one unified timeline, explicit source times (`occurred_at`, `received_at`, `available_at`) and historical completeness watermarks, late-arriving verification receipt inspection (`EV-105`), structured VPN uncertainty guidance, unverified control gap tracking (`C-VERIFY: INSUFFICIENT_EVIDENCE -> PASS` while `C-REVIEW` stays `INSUFFICIENT_EVIDENCE`), linked runbook `RB-TRANSFER@1`, and explicit synthetic-data and deterministic inference-source labels.
- Enable a reviewer to pause/step/scrub the replay, select the transfer, inspect the late-arriving receipt, identify unresolved gaps, toggle an accessible tabular alternative, clear view state on logout, and export a redacted **minimal case JSON bundle** — while guaranteeing missing geographic evidence never appears at a fabricated coordinate.
- **Dependencies & migrations:** **Zero** new external packages (`supply_chain/locks/browser.lock.json` remains empty) and **zero** new database migrations.

## Running the offline demonstration

```python
from geofintrust.dashboard import create_dashboard_app, render_standalone_dashboard_html
```

- **HTTP read-only dashboard:** Mount `create_dashboard_app(case_service, dashboard_service, geo_service, authority)` and serve `GET /v1/dashboard` locally (with `X-GFT-Execution-Context` required on `/v1/dashboard/cases`, `/snapshot`, `/replay`, and `/export`).
- **Self-contained offline HTML:** Call `render_standalone_dashboard_html(base_map=..., replay_bundle=..., case_queue=..., minimal_export=...)` for a single-file offline HTML demonstration with embedded `GF-017` two-cutoff replay and zero external assets.

## Changes and affected contracts

- `src/geofintrust/dashboard/models.py` (contract version `dash-1.0`) — Frozen read-only Pydantic v1 contracts: `InferenceSourceTag`, `UserPermissionsView`, `MapPointFeature`, `MapRelationEdge`, `MissingGeoEvidenceItem`, `VpnUncertaintyContext`, `ControlGapSummary`, `DashboardTimelineItem`, `DashboardCaseQueueItem`, `DashboardSnapshotState`, `ControlTransitionItem`, `SnapshotDiffSummary`, `DashboardReplayBundle` (`T05`), and `MinimalCaseExport`.
- `src/geofintrust/dashboard/service.py` — `DashboardService` wired strictly to `CaseReadService`, `ReaderRepository` (`gft_reader_role`), `GeographyService`, and `TenantContextAuthority`, enforcing `FeatureConsumerBoundary`, server-side coordinate coarsening (~110 m grid, 100 m display uncertainty floor), zero phantom markers, `T05` two-cutoff replay (`state_sha256` independent of wall-clock `queried_at`), case queue sorting (`time`, `severity`, `evidence_quality`), and redacted minimal case export.
- `src/geofintrust/dashboard/web.py`, `src/geofintrust/dashboard/__init__.py`, `src/geofintrust/dashboard/assets/dashboard.css`, and `src/geofintrust/dashboard/assets/dashboard.js` — Read-only FastAPI router (`/v1/dashboard`, `/assets/*`, `/map-base`, `/cases`, `/cases/{id}/snapshot`, `/cases/{id}/replay`, `/cases/{id}/export`), unified `create_dashboard_app()`, strict offline CSP, `Cache-Control: no-store`, accessible keyboard controls, tabular map alternative, and logout view-state clearing.
- `tests/test_phase10_dashboard.py` — `5` permanent automated tests covering `T05` two-cutoff `GF-017` replay in live PostGIS, `GF-018` missing observations & case queue sorting & `MinimalCaseExport`, Phase 09 `PAIR-06` feasible travel coarsening & physical-vs-network separation, loopback HTTP/CSP/auth (`401`/`403`/`404`/`405`) & standalone offline HTML verification, and static AST truth-isolation + negative contract guards.
- `supply_chain/policy.json` (`clean_build_manifest`: `93` files), `tools/check_kit.py` (`PHASE_10_REPORT` registered), [DECISIONS.md](../decisions/DECISIONS.md) (proposed `ADR-20`), [SIMULATION_GIS.md](../research/SIMULATION_GIS.md), [DATA.md](../architecture/DATA.md), [PROJECT_STATUS.md](../../PROJECT_STATUS.md), [README.md](../../README.md), and [GeoFinTrust-Full-Plan.md](../../GeoFinTrust-Full-Plan.md) mirror.

## Verification commands and measured outcomes

| Command | Expected | Measured outcome |
|---|---|---|
| `node --check src/geofintrust/dashboard/assets/dashboard.js` | Valid offline JS syntax | Passed (`JS SYNTAX OK`) |
| `ruff check --no-cache src migrations tests tools/check_supply_chain.py` | Zero lint/security warnings | Passed (`All checks passed!`) |
| `GFT_REQUIRE_LIVE_DB=1 python -B -m pytest -p no:cacheprovider -v tests/test_phase10_dashboard.py` | All 5 Phase 10 (`T05` + HTTP + live PostGIS) tests pass | `5 passed in 5.27s` (`0 failed, 0 skipped`) |
| `GFT_REQUIRE_LIVE_DB=1 python -B -m pytest -p no:cacheprovider -q tests` | Full repository regression suite (all 12 phase modules) passes with live PostGIS | `187 passed in 147.38s` (`0 failed, 0 skipped`) |
| `python3 -I -B tools/read_demo.py first` / `update` / `compare` | Offline exercise passes cleanly | Passed (`READ_DEMO OK`) |
| `python3 -I -B tools/check_kit.py` | All Markdown links, roadmap phases, full-plan mirror pass | Passed (`OK: 70 Markdown files, 602 local links, 40 phases, offline case checks`) |
| `python3 -I -B tools/check_privacy.py` | All Git ignore probes and static Docker policy pass | `Git probes: 106 passed, 0 failed (88 exclusions, 18 eligible)`; `Docker static policy only: PASS` |
| `python -I -B tools/check_supply_chain.py all` | Lock verification, 93-file deterministic rebuild, SBOM, isolated checks and tamper rejections pass | Passed (`6` separated locks valid; deterministic `sha256=37792bcaa507e82b07fceb9c729ab4cfb97d59b3fb318c3d506a18492491f554`, `93` files; CycloneDX 1.5 SBOM; `5` isolated CPU-only checks; `27` negative/tamper rejections + `1` approved-lock check) |
| `git diff --check` | Zero whitespace errors or conflict markers | Passed cleanly (zero staged files) |

## Security, data rights, safety and privacy review

- **T05 & ADR-13 non-fabrication:** `GF-017` Snapshot 1 (`08:07:00Z`) and Snapshot 2 (`08:12:00Z`) reproduce identical `state_sha256` and `bundle_sha256` digests across repeated queries. `EV-102` (Münster) and `EV-103` (Singapore) remain explicitly listed in `missing_geo_evidence` (`physical_location_status="unknown"`, `physical_travel_status="unestablished"`), Singapore renders strictly in the out-of-corridor international inset, dashed network relations enforce `establishes_physical_travel=False` and `implied_minimum_speed_mps=None`, and `GF-018` renders zero phantom markers.
- **Offline CSP, auth & truth isolation:** `GET /v1/dashboard` enforces `STRICT_OFFLINE_CSP`, `X-Content-Type-Options: nosniff`, and `Referrer-Policy: no-referrer` with zero inline `style=` attributes, zero external URLs in HTML/CSS, and only the W3C SVG namespace URI in JS. Interactive API docs return `404`. Authenticated dashboard endpoints enforce `reader`-only contexts (`401`/`403`/`404`/`405`) and `Cache-Control: no-store`. Static AST guards confirm zero imports of `simulation.truth`, `simulation.banking`, `simulation.observations`, `simulation.incidents`, or `storage.truth_store` anywhere in `src/geofintrust/dashboard/`.
- **Supply-chain & privacy hygiene:** Zero unapproved Python or npm packages installed; all 6 lockfiles and pinned PostGIS digest unchanged; zero developer identities, local paths, real customer/device data, or host inventory in repository files or this report.

## Limitations, residual risks and rollback

- **Synthetic rules-only milestone:** Uses deterministic `DEMO-PAY@1` rules and synthetic fixtures only; learned models (Phases `11`–`17`), real Keycloak login (Phase `18`), and institutional enforcement (Phases `33`–`35`) remain planned.
- **Headless browser rendering:** Offline JS syntax (`node --check`), DOM/CSP/asset invariants, and standalone HTML payload structure are verified automatically without installing unapproved browser automation packages (`Playwright` remains empty in `supply_chain/locks/`).
- **Pending review & ADR:** Independent read-only review of Phase 10 and owner review/acceptance of proposed `ADR-20` (and `ADR-19`) in [DECISIONS.md](../decisions/DECISIONS.md) remain open.
- **Rollback:** No database migrations or lockfile changes were added. Phase 10 can be cleanly reverted by removing `src/geofintrust/dashboard/`, `tests/test_phase10_dashboard.py`, and this report, and restoring `supply_chain/policy.json`, `tools/check_kit.py`, and documentation entries without affecting Phases `00`–`09` or database state.

## Next permitted milestone and owner decision

- **Next planned milestone:** **Phase 11 · Dataset release and quality review** (depends on Phases `09`–`10`, awaiting separate explicit owner authorization).
- **Owner decisions requested:** Review and accept proposed `ADR-19` (Phase 09) and proposed `ADR-20` (Phase 10), decide whether to authorize Phase 11, and indicate whether any Git staging or commit action is desired (no Git operation has been performed).
