# Phase 06 Completion Record — Synthetic Customers, Devices and Movement

- **Date (UTC):** 2026-12-30
- **Phase:** `06` — Synthetic customers, devices and movement
- **Owner role:** Simulation / Platform Engineering
- **Reviewer role:** Pending independent read-only review and owner review of proposed `ADR-15` (and `ADR-14`)
- **Execution mode:** `cpu-only` (default; zero accelerators, zero new external packages or database migrations)
- **Software versions:** Python `3.12.16` (locked isolated runtime/dev tracks per `ADR-12`), Python `3.14.4` (offline stdlib kit verification), PostgreSQL `17` / PostGIS `3.7` (pinned digest `sha256:c4c424f996dad4a871e94ec161c8cebe9721e7654d5cef36a3d2b0b94be5d30a`), Alembic `1.20.1`, FastAPI `0.170.3`, Pydantic `2.14.4`, SQLAlchemy `2.1.10`, `psycopg` `3.3.11`, `pytest` `9.2.0`, `ruff` `0.17.8`
- **Status / verdict:** `PASS WITH LIMITATIONS`

## 1. Phase ID and objective

Phase 06 delivers the synthetic customer, device and movement simulation engine over the Phase 05 real Münster–Dortmund geographical context (`GEO-NRW-MS-DO@2026.12.30-r1`), fulfilling the [Foundation roadmap](ROADMAP.md) exit criteria:

- Synthesize **100 pseudonymous customers over 7 days** with schedules, household-independent coarse home/work zones, enrolled devices, travel preferences, banking frequencies, remote work and changing routines.
- Use **four strictly separated random seeds** (`population_seed`, `mobility_seed`, `network_noise_seed`, `incident_selection_seed`).
- Simulate daily activity in **local time (`Europe/Berlin`)** with deterministic DST handling and record strict **UTC** instants.
- Sample feasible, non-overlapping regional road journeys (on the Phase 05 Münster–Dortmund road graph) and long-distance rail/air journeys with transfer delays (zero intercontinental road routing), including weekends and exception days, with **zero real home addresses or customer identities**.
- Reproduce identical **ordered event fingerprints** for identical configurations across processes and between offline bundle geography and live PostGIS geography, produce different plausible distributions for changed seeds, and include **normal travel, repeat VPN users and low-history customers**.

## 2. Status, unmet prerequisites and dependencies

- **Prerequisites verified:** Phases `00`–`05A` verified (`125/125` existing tests passing prior to Phase 06 additions). Phase 05A closure report recorded in [the Phase 05A closure record](PHASE_05A_CLOSURE_REPORT.md).
- **Dependencies introduced:** **Zero.** All Phase 06 simulation modules operate strictly on Python `3.12` standard library (`heapq`, `random`, `hashlib`, `zoneinfo`, `math`, `datetime`) and the owner-approved Phase 01B Foundation lockset (`pydantic`, `sqlalchemy`, `psycopg`). Deferred simulation packages (`SimPy`, `NumPy`, `Faker`) remain empty in `supply_chain/locks/research-cpu.lock.txt` until justified and approved under [the dependency security policy](DEPENDENCIES.md).
- **Database migrations:** **Zero** new migrations required; migrations `0001`–`0006` remain untouched. Observable events ingest directly into `observable_events` via `StorageRepository` (`gft_ingest_role`), while evaluation-only `SimulationTruthRecord` entries persist into `simulation_truth` via `EvaluationTruthRepository` (`gft_eval_role`).

## 3. Changes and affected contracts

### New simulation package (`src/geofintrust/simulation/`, contract version `sim-1.0`)

- `src/geofintrust/simulation/seeds.py` — `SimulationSeeds` (`population_seed`, `mobility_seed`, `network_noise_seed`, `incident_selection_seed`) and `SeededStreamFactory` deriving cross-process deterministic PRNGs via `SHA-256` (independent of `PYTHONHASHSEED`).
- `src/geofintrust/simulation/config.py` — `SimulationConfig`, `SimulationLimits`, `SimulationBudgetExceededError`, and DST-safe `local_wall_to_utc()` supporting `Europe/Berlin` spring-forward gap adjustment and deterministic fall-back `fold` resolution.
- `src/geofintrust/simulation/zones.py` — `ZoneCatalog` and `build_zone_catalog()` constructing `32` verified household-independent coarse regional zones (`>= 600 m` radius) anchored inside official Phase 05 NRW administrative boundaries on the **largest strongly connected component** (Kosaraju iterative SCC) of the regional road graph, plus regional ISP endpoints and `6` supported out-of-corridor `rail_intercity` / `air_commercial` destinations with hub access and transfer delays.
- `src/geofintrust/simulation/scheduler.py` — `DiscreteEventScheduler` (bounded, strict-UTC `heapq` priority queue with deterministic `(scheduled_at_utc, priority, sequence_no)` total ordering and zero wall-clock dependency).
- `src/geofintrust/simulation/truth.py` — Strictly isolated evaluation-only truth models (`_evaluation_only = True`, `.truth` module suffix enforced by `FeatureConsumerBoundary`): `EnrolledDeviceTruth`, `RoutineChangeTruth`, `SimulatedCustomerProfile`, `SimulatedJourneyTruth`, `SimulatedSessionTruth`, `PlannedBankingActivitySlot` (Phase 07 hook), `IncidentSlotPlan` (Phase 09 `incident_selection_seed` hook with `active_incidents_injected = 0`), `PrivateSimulationManifest`, and `SimulationTruthBundle`.
- `src/geofintrust/simulation/engine.py` — `SimulationEngine`, `ObservableSimulationOutput`, `EventFingerprintEntry`, `SimulationRunSummary`, bounded LRU road-route cache, `compute_ordered_events_sha256()`, and `run_phase06_simulation()`. Self-verifies every emitted `AuthenticationEvent` and `ObservationRecord` against `FeatureConsumerBoundary`.
- `src/geofintrust/simulation/__init__.py` — Observable-safe public exports (intentionally excluding `geofintrust.simulation.truth`).

### Tests, documentation and supply-chain manifest

- `tests/test_phase06_simulation.py` — `7` permanent automated tests covering the 100-customer / 7-day baseline, cohorts, cross-process reproducibility, four-domain seed isolation, `Europe/Berlin` DST transitions, truth isolation + ADR-13 + static AST import guards, bounded limits + `same_snapped_node`/broken-route safety, and live PostgreSQL/PostGIS end-to-end parity, replay deduplication, and `gft_eval_role` vs `gft_reader_role` isolation.
- `src/geofintrust/__init__.py` — Package docstring updated to include `simulation`.
- `supply_chain/policy.json` — Added the `7` new `src/geofintrust/simulation/*.py` files to `clean_build_manifest` (`82` total files). Zero changes to any dependency lockfile.
- [DECISIONS.md](../decisions/DECISIONS.md) — Added proposed `ADR-15` (pending owner review).
- [SIMULATION_GIS.md](../research/SIMULATION_GIS.md), [PROJECT_STATUS.md](../../PROJECT_STATUS.md), [README.md](../../README.md), `tools/check_kit.py` (`PHASE_06_REPORT` registered), and [GeoFinTrust-Full-Plan.md](../../GeoFinTrust-Full-Plan.md) mirror.

## 4. Measured Phase 06 baseline run summary (`PHASE06-SYNTH-100C-7D-V1`)

Default configuration: `100` pseudonymous customers (`SUBJ-0001`..`SUBJ-0100`), `7` local days (`2026-11-02`..`2026-11-08` in `Europe/Berlin` -> `2026-11-01T23:00:00Z`..`2026-11-08T23:00:00Z`), dataset `GEO-NRW-MS-DO@2026.12.30-r1`, seeds `(population=601001, mobility=602002, network_noise=603003, incident_selection=604004)`:

| Metric | Measured value |
|---|---|
| Regional coarse zones (SCC-anchored) | `32` (`>= 600 m` radius, zero residential addresses) |
| Pseudonymous customers / observed subjects | `100` / `100` |
| Distinct observed enrolled devices | `166` |
| Cohort distribution | `standard_commuter: 35`, `corridor_commuter: 18`, `frequent_traveler: 13`, `repeat_vpn_user: 13`, `remote_worker: 13`, `low_history_customer: 8` |
| Customers with mid-window routine changes | `34` |
| Total physical journeys (strictly non-overlapping) | `988` (`motor_vehicle_regional: 950` connected OSM routes, `rail_intercity: 28`, `air_commercial: 10`; `0` unreachable) |
| Journey purposes | `commute_to_work: 279`, `commute_home: 279`, `weekend_leisure: 208`, `local_errand: 146`, `long_distance_outbound: 38`, `long_distance_return: 38` |
| Customer sessions / scheduled discrete tasks | `661` / `661` (zero collisions with active transit) |
| Total observable v1 events | `1,684` (`auth.login: 661`, `auth.step_up: 90`, `network.endpoint: 661`, `physical.estimate: 272`) |
| Sessions without physical estimate (explicit unknown) | `389` / `661` |
| International network endpoint observations | `105` (GeoNames hubs; `physical_position_established = False`) |
| Proxy signal distribution | `none: 482`, `possible: 80`, `confirmed: 39`, `unknown: 60` |
| Evaluation-only `SimulationTruthRecord` count | `1,649` (`is_compromised_truth = False`, `is_fraud_truth = False`) |
| Ordered observable events SHA-256 | `5675e99f9d882cfd5c1f57ac68071b8aedffbd362a51e54fe9f1e097774e060c` |
| Private population SHA-256 | `860e33ed3455e98ee8520e63e80921d4e8b544d13091a59e2421ecccdfd9dde2` |
| Private physical trajectories SHA-256 | `4dfbde108cab1cdeaeb164b17a3d3f91a10219081347a04ad5999b24f0077621` |

## 5. Verification commands and measured outcomes

| Command | Expected | Measured outcome |
|---|---|---|
| `ruff check src migrations tests tools/check_supply_chain.py` | Zero lint/security warnings | Passed (`All checks passed!`) |
| `python -m pytest --collect-only -q tests` | All 8 phase test modules collected | `132 tests collected` (`100` test functions across 8 modules: `+7` new Phase 06 tests) |
| `GFT_REQUIRE_LIVE_DB=1 python -m pytest -v tests/test_phase06_simulation.py` | 7/7 Phase 06 offline + live PostGIS tests pass | `7 passed in 23.91s` (`0 failed, 0 skipped`) |
| `GFT_REQUIRE_LIVE_DB=1 python -m pytest -v tests` | Full repository regression suite passes with live PostGIS | `132 passed in 81.09s` (`0 failed, 0 skipped`) |
| `python3 -I -B tools/read_demo.py first` / `update` / `compare` | Offline exercise passes cleanly | Verified post-doc update (see Section 6) |
| `python3 -I -B tools/check_kit.py` | All Markdown links, roadmap phases, full-plan mirror pass | Verified post-doc update (see Section 6) |
| `python3 -I -B tools/check_privacy.py` | All Git ignore probes and static Docker policy pass | Verified post-doc update (see Section 6) |
| `python3 -I -B tools/check_supply_chain.py all` | Lock verification, deterministic rebuild, SBOM and tamper rejections pass | Verified post-doc update (see Section 6) |
| `git diff --check` | Zero whitespace errors or conflict markers | Verified post-doc update (see Section 6) |

### Per-module test distribution (`132` collected cases)

| Test module | Test functions | Collected cases | Execution outcome |
|---|---:|---:|---|
| `tests/test_phase01_supply_chain.py` | 6 | 6 | 6 passed, 0 failed, 0 skipped |
| `tests/test_phase02_contracts.py` | 20 | 49 | 49 passed, 0 failed, 0 skipped |
| `tests/test_phase03_storage.py` | 15 | 15 | 15 passed, 0 failed, 0 skipped |
| `tests/test_phase04_vertical_slice.py` | 11 | 11 | 11 passed, 0 failed, 0 skipped |
| `tests/test_phase04a_remediation.py` | 11 | 12 | 12 passed, 0 failed, 0 skipped |
| `tests/test_phase05_geography.py` | 12 | 12 | 12 passed, 0 failed, 0 skipped |
| `tests/test_phase05a_remediation.py` | 18 | 20 | 20 passed, 0 failed, 0 skipped |
| `tests/test_phase06_simulation.py` | 7 | 7 | 7 passed, 0 failed, 0 skipped |
| **Total** | **100** | **132** | **132 passed, 0 failed, 0 skipped** |

## 6. Post-documentation offline verification evidence

- `python3 -I -B tools/read_demo.py first` / `update` / `compare`: Passed cleanly (`READ_DEMO OK`).
- `python3 -I -B tools/check_kit.py`: Passed (`OK: 64 Markdown files, 522 local links, 40 phases, offline case checks`).
- `python3 -I -B tools/check_privacy.py`: Passed (`Git probes: 106 passed, 0 failed (88 exclusions, 18 eligible)`; `Docker static policy only: PASS`).
- `python3 -I -B tools/check_supply_chain.py all` (verified identically on Python `3.14.4` and Python `3.12.16`): Passed (`6` separated locks valid: `52` python, `0` browser, `1` images; deterministic archive `sha256=9ea15425e50fa99eed2f2469578d072080d8d461b89eced630137bd5427447d6`, `82` files; CycloneDX 1.5 SBOM verified; `5` isolated CPU-only checks passed; `27` negative/tamper rejections and `1` positive approved-lock check passed).
- `git diff --check`: Passed cleanly (zero whitespace errors, zero conflict markers, zero staged files).

## 7. Security, data rights, safety and privacy review

- **Synthetic-only data & zero real addresses:** All customers use pseudonymous opaque IDs (`CUST-0001`..`CUST-0100`, `SUBJ-0001`..`SUBJ-0100`, `DEV-xxxx-xx`). Home and work zones are household-independent coarse zones (`>= 600 m` radius) anchored inside licensed public Phase 05 NRW municipalities; no personal names, emails, residential addresses, credentials, real transactions, or private books are used or stored.
- **Truth isolation:** Every evaluation-only model in `geofintrust.simulation.truth` carries `_evaluation_only = True` and is excluded from `geofintrust.simulation.__all__`. Automated tests confirm `FeatureConsumerBoundary` raises `TruthLeakageError` on every truth record, AST guards confirm zero online/observable packages import `geofintrust.simulation.truth`, and PostgreSQL role tests confirm `gft_reader_role` is denied access to `simulation_truth`.
- **ADR-13 compliance:** Repeat VPN sessions emit `network.endpoint` records with `physical_position_established = False`; verified against Phase 05 `GeographyService.assess_observations_context()` returning `physical_travel_status = "unestablished"` and `establishes_physical_travel = False`.
- **Supply-chain & privacy hygiene:** Zero unapproved packages installed; lockfiles and pinned PostGIS digest unchanged; zero developer identities, local paths, Git credentials, or host inventory in repository files or this report.

## 8. Limitations, residual risks and rollback

- **Phase 07–09 scope intentionally deferred:** Phase 06 models customer schedules, devices, movement, VPN sessions, and `PlannedBankingActivitySlot` / `IncidentSlotPlan` hooks (`active_incidents_injected = 0`). Balanced multi-currency ledger postings (`T03`, Phase 07), extended clock-skew/stale-carrier observation models (`T04`, Phase 08), and controlled fraud/compromise incident injection (Phase 09) remain planned.
- **Pending ADRs:** Proposed `ADR-14` (Phase 05/05A) and proposed `ADR-15` (Phase 06) remain pending owner review and acceptance in [DECISIONS.md](../decisions/DECISIONS.md).
- **Road graph scope inherited from Phase 05:** Sub-block local hops snapping to the same arterial node resolve explicitly as `local_urban_access` without fabricating arterial polylines; turn restrictions and live traffic remain out of scope.
- **Rollback:** No database migrations were added. Phase 06 can be cleanly reverted by removing `src/geofintrust/simulation/`, `tests/test_phase06_simulation.py`, and this report, and restoring the edited manifest and documentation entries without affecting Phases `00`–`05A` or PostgreSQL/PostGIS state.

## 9. Next permitted milestone and owner decision

- **Next planned milestone:** **Phase 07 · Financial ledger and customer activity** (depends on Phases `03` and `06`, awaiting separate explicit owner authorization).
- **Owner decisions requested:** Review and accept proposed `ADR-14` (Phase 05/05A) and proposed `ADR-15` (Phase 06); confirm whether to authorize Phase 07 and whether any Git staging/commit action is desired (no Git operation has been performed).
