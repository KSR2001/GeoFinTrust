# Phase 10 Completion Record — Map, Timeline and First Complete Demonstration

> **2027-01-01 UTC · Passed with limitations for synthetic research.** The owner accepted ADR-20 and the applicable amendments. The [synthetic research closure](PHASE_13_REPORT.md#synthetic-research-closure) records the independent technical review and supersedes earlier open gates.

> **Review correction · 2026-12-31 UTC.** T05 passed the synthetic service and integration checks. The synthetic graphical walkthrough passed. [Review evidence and limitations](PHASE_13_REPORT.md#corrective-review-of-phases-09-through-13) supersede earlier acceptance claims and affected measurements below. The original run description is retained for comparison.

- **Original run date (UTC):** 2026-12-30
- **Phase:** `10` — Map, timeline and first complete demonstration (`T05`)
- **Owner role:** Frontend and QA Engineering
- **Reviewer role:** Independent dashboard code and visual reviewers for synthetic research
- **Execution mode:** `cpu-only` (default; zero accelerators, zero new external Python or browser packages, zero database migrations)
- **Software versions:** Python `3.12.16` (locked isolated runtime/dev tracks per `ADR-12`), PostgreSQL `17` / PostGIS `3.7` (pinned digest `sha256:c4c424f996dad4a871e94ec161c8cebe9721e7654d5cef36a3d2b0b94be5d30a`), Alembic `1.20.1`, FastAPI `0.170.3`, Pydantic `2.14.4`, SQLAlchemy `2.1.10`, `psycopg` `3.3.11`, `uvicorn` `0.58.0`, `pytest` `9.2.0`, `ruff` `0.17.8`
- **Status / verdict:** `PASS WITH LIMITATIONS`

## T05 graphical walkthrough

QA engineering exercised the standalone synthetic replay in the built-in browser using the live synthetic database fixture and bundled reference geography. The local Firefox launcher had no usable runtime. No browser dependency was added. The observations cover the rendered interface and the minimal JSON preview. The table uses UTC throughout. The authenticated export route has separate HTTP coverage.

| Synthetic cutoff or interaction | Observed result |
|---|---|
| 2026-11-03 08:07 UTC | Started and paused replay. Selected the transfer. Five events were available. Verification and review both lacked evidence. The preview contained five evidence references and excluded the late receipt. |
| 2026-11-03 08:12 UTC | Advanced the slider and inspected the sixth event. The receipt occurred at 08:04 and became available at 08:10 after a 360-second delay. Verification passed. The review still needed a fraud lead. Physical location remained unknown for the VPN observation. |
| Export and rewind | The later preview contained six references and no action. The earlier cutoff cleared that preview. Regenerating it excluded the later receipt. |
| Logout | Queue, timeline, map marks and preview text cleared. This check covers offline view state. The file still contains the two synthetic snapshots. |

### Dashboard evidence inventory

| Record | Application | Synthetic state and filter | Capture UTC | QA result and retention |
|---|---|---|---|---|
| T05 early | dash-1.0 | Transfer selected at 08:07 UTC on the replay date | 2026-12-31 | Receipt withheld, export inspected in memory |
| T05 late | dash-1.0 | Receipt selected at 08:12 UTC on the replay date | 2026-12-31 | Verification changed, review pending, inspected in memory |
| T05 cleared | dash-1.0 | Rewound and signed out | 2026-12-31 | Checked queue, timeline, preview and SVG state |

### Browser recheck after the second-pass findings

**2026-12-31 UTC · dashboard 1.0 · synthetic fixture only · implementation QA.** The original clips containing unrelated interface areas were rejected. A clean run used the fixture in `tests/test_phase10_dashboard.py`, two real application snapshots, the approved map and a queue deliberately obtained after both cutoffs. The browser used a synthetic read service and local map assets. The first HTTP harness routed all views to an anonymous response. A later request for the second case correctly returned 404 before its first observable event. Both attempts were excluded from the reader comparison. The corrected harness kept the authorized reader scope on the service side and used separate local origins per state. The live integration fixture exercised authentication, queue, snapshot and export routes without new dependencies.

| Figure | Synthetic view and cutoff | Measured result |
|---|---|---|
| T05-R1 | Active case at 08:07 UTC, stale verification source | One matching queue row with low evidence quality. Timeline and inspector both showed 1250.00 EUR. Verification was unknown. Five evidence references were available. |
| T05-R2 | Same case at 08:12 UTC, receipt selected | Six-minute receipt delay. Evidence quality changed to medium. Both transfer labels agreed. Verification passed and review remained unresolved. |
| T05-R3 | Rewind and logout | Rewind removed the later preview, receipt and comparison. Re-export returned five references versus six at the later cutoff. Both receipts retained 125000 minor units and recorded zero actions. Logout cleared the case, map, queue, evidence and preview. |
| T05-R4 | Map table at 08:07 UTC | Accessible alternative opened. The legend distinguished network endpoints from physical observations. |
| T05-R5 | HTTP, reader scope missing or role denied | The synthetic API returned 401 or 403. The browser displayed the appropriate access message, no case evidence and disabled playback and export. |
| T05-R6 | HTTP, authorized empty queue | Verified read-only access and zero cases. The reference map remained available. |
| T05-R7 | HTTP, queue and map unavailable | A controlled 503 response for each service produced separate failure messages. Map data and case evidence were absent. |
| T05-R8 | HTTP, verified synthetic queue at fixture query time | Two rows. The selected case opened at the exact queue cutoff. The first preview contained six references. Switching cleared it. The second showed 500.00 EUR in both places and a two-reference preview. Both reported no action. |

The UTC replay date is 2026-11-03. Reproduce the two snapshots with the authenticated route test and the offline renderer below. Capture the dashboard viewport after the permission message and map have settled. Exclude JSON previews containing implementation metadata. Check both cases under the authorized synthetic reader fixture. Exercise the missing and denied cases with the actual 401 and 403 route responses. Use the empty result and controlled service-unavailable fixtures for the remaining states.

### Independent visual recheck

**2027-01-01 UTC · dashboard 1.0 · synthetic fixture · T05 passed with limitations.** Two independent technical reviewers inspected application-only screenshots in memory. The first reviewer passed the eight inventory rows above with limitations. The follow-up reviewer checked the updated receipt selection and rewind.

- **T05-R1 to R4.** The reviewer saw consistent amounts at both cutoffs, a cleared display after logout and the table alternative open. The table header and first row were visible. The interaction check also confirmed the accessible table role.
- **T05-R5 to R7.** Separate captures distinguished a missing reader from an unauthorized role, an empty authorized queue and simultaneous map and case-service failures. The inspector displayed no case evidence in any of these states.
- **T05-R8.** The authorized HTTP image showed the second case and its matching amount. Interactive checks covered the first case, both export counts and the policy notice on the HTTP views.

The in-memory marker scan found only the standard JPEG interchange header among optional markers. Independent reviewers checked the pixels and marker summary. The images stayed out of the repository. Any later inclusion would require separate inspection of the original bytes and publication rights.

The first review found the receipt selected in the inspector but outside the visible part of the timeline. Rendering now selects the evidence before building the list, then scrolls that list to the selected row. An older embedded copy still showed the previous behavior. Regenerating the standalone file made the highlighted receipt visible at 08:12 UTC. Rewind restored unknown verification and stale completeness at 08:07 UTC. The final rewind clip showed the controls and verification result. The row above that viewport was checked through the selection state. The earlier and later previews contained five and six references. Rewind removed the later preview, switching cases cleared the HTTP preview and logout cleared the settled display.

Independent code review exposed a one-microsecond future queue leak. The queue now orders normalized UTC instants to six fractional digits. Snapshot and export responses must match the requested case, trace and instant. Exports must also match tenant scope. Initial selection, different transfer amounts and currencies, mismatched scopes and rewind passed isolated JavaScript checks. Timeline amounts describe the selected events. The adjacent case summary is labelled separately.

### Strict style policy

The HTTP fixture loaded its local stylesheet. A bare HTML control without dashboard code or authored styles reproduced one blocked inline style before interaction. Both pages showed an empty styled element directly under the document root outside the application body. The injector remains unidentified.

The dashboard keeps the local-asset indicator separate from the amber policy status, reports the directive and counts every block. The independent visual reviewer found the notice legible and unobtrusive. The regression test sends an inline style block followed by a connection block and verifies both notices and the separate asset label. The same-origin restriction and inline-style prohibition remain enforced. The standalone synthetic replay recorded zero policy events. The instrumented HTTP browser still reports one block.

### Corrected behavior

The selected event uses that event's own integer amount and currency. The case summary describes the transfer at the cutoff. The demo uses two decimal places for EUR and whole units for JPY. The raw export retains integer minor units. An initial correction changed the frozen Phase 04 evidence summary and failed the response-parity regression. Restricting presentation to the dashboard restored the earlier contract. Each replay step now supplies its authorized queue row. Sorting retains the latest visible row per case and excludes future rows.

The HTTP shell checks the same-origin reader queue separately from the public map. The authorized service must supply the verified execution context on each protected request. A queue click requests a single snapshot at its recorded cutoff. The protected export route supplies its preview. Switching cases clears the previous preview. The time slider remains a standalone replay control. Authentication failures, an empty authorized result and a service outage each have a visible end state. Late responses cannot repopulate a cleared view. Logout clears local view state. The original demonstration file still embeds the synthetic replay, and the HTTP reader service controls any server session.

### Final verification after the dashboard and feature corrections

**2026-12-31 UTC · synthetic CPU-only QA · research and frontend engineering.** The amount and duplicate replay regressions initially failed as expected. After the initial fix both passed. The focused dashboard and point-in-time suites then passed 14 tests. The first complete regression run passed 207 tests and failed the frozen Phase 04 parity check. Moving currency presentation to the dashboard restored the contract. The three selected parity, replay and offline integration tests passed. One subsequent suite process exited with status 143 without a summary. The clean repeat **passed all 208 tests in 201.20 seconds** with live synthetic PostGIS required and zero failures or skips. Five additional amount probes passed, covering cents, both fixture transfers, JPY and the upper bound. Browser inspection confirmed the corrected amount in both selected-event summaries after the compatibility fix.

```bash
GFT_REQUIRE_LIVE_DB=1 .venv/bin/python -B -m pytest -p no:cacheprovider -q --tb=short tests
node --check src/geofintrust/dashboard/assets/dashboard.js
.venv/bin/ruff check --no-cache src tests migrations tools/check_supply_chain.py
.venv/bin/python -I -B tools/check_kit.py
.venv/bin/python -I -B tools/check_privacy.py
.venv/bin/python -I -B tools/check_supply_chain.py all
git diff --check
```

The offline checks, linter, syntax and whitespace checks passed. For rollback, restore the matching dashboard service, HTML renderer and assets together and regenerate the synthetic file. Keep the existing reader restrictions. The independent check and accepted ADR-20 are recorded above.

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

## Historical evidence · Verification commands and measured outcomes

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
- **Rollback:** No database migrations or lockfile changes were added. Phase 10 can be cleanly reverted by removing `src/geofintrust/dashboard/`, `tests/test_phase10_dashboard.py`, and this report, and restoring `supply_chain/policy.json`, `tools/check_kit.py`, and documentation entries without affecting Phases `00`–`09` or database state.
