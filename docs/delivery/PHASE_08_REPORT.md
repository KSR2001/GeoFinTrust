# Phase 08 Completion Record — Observation and Location Uncertainty

- **Date (UTC):** 2026-12-30
- **Phase:** `08` — Observation and location uncertainty (`T04`)
- **Owner role:** GIS and Data Engineering
- **Reviewer role:** Pending independent read-only review and owner review of proposed `ADR-18` (and `ADR-17`)
- **Execution mode:** `cpu-only` (default; zero accelerators, zero new external packages or database migrations)
- **Software versions:** Python `3.12.16` (locked isolated runtime/dev tracks per `ADR-12`), Python `3.14.4` (offline stdlib kit verification), PostgreSQL `17` / PostGIS `3.7` (pinned digest `sha256:c4c424f996dad4a871e94ec161c8cebe9721e7654d5cef36a3d2b0b94be5d30a`), Alembic `1.20.1`, FastAPI `0.170.3`, Pydantic `2.14.4`, SQLAlchemy `2.1.10`, `psycopg` `3.3.11`, `pytest` `9.2.0`, `ruff` `0.17.8`
- **Status / verdict:** `PASS WITH LIMITATIONS`

## Correction notice

The measurements below preserve the original implementation record. The [joint correction report](PHASE_07_08_CORRECTION_REPORT.md) supersedes this baseline for current replay, limitations and gate evidence. The corrected generator uses a fresh replay scope and explicit session joins. Its seven-day baseline has 1,634 observations. Regenerate the related fixtures together.

## 1. Phase ID, prerequisites and objective

Phase 08 implements the noisy observation and location uncertainty model over Phases `06`/`06A` and `07` under the [Foundation roadmap](ROADMAP.md) and acceptance test [T04](ACCEPTANCE.md):

- Transform true customer movement, sessions and financial receipts into incomplete, noisy v1 `ObservationRecord` streams covering **commercial VPNs, corporate gateways, mobile carrier routing, shared NAT, proxy indicators, inaccurate geolocation, stale mobile estimates, absent GPS, device changes, event delays and bidirectional clock errors**.
- Keep **network endpoint, estimated physical position, ATM, merchant and payment processor strictly separate** across five distinct sources (`sim-network`, `sim-sensor`, `sim-atm`, `sim-merchant`, `sim-processor`).
- Model **both missed VPN detection** (`proxy_signal = "none"` under active VPN) **and mistaken VPN flags** (`proxy_signal` `"possible"`/`"confirmed"` without active VPN).
- Verify all exit criteria: the same legitimate session appears through two different network endpoints without an invented physical journey; known VPN sessions with no independent physical signal (`T04`) produce zero physical speed or observed travel claims; unknown physical location is valid (`None`, never `(0.0, 0.0)`); and only an isolated evaluation identity (`gft_eval_role`) can join observations back to true location.
- **Dependencies & migrations:** **Zero** new external packages and **zero** new database migrations (migrations `0001`–`0006` and all `supply_chain/locks/*` files remain untouched).

## 2. Running the offline fixture

```python
from pathlib import Path
from geofintrust.geography import GeographyService
from geofintrust.simulation import SimulationConfig, SimulationEngine
from geofintrust.simulation.observations import run_phase08_simulation

region = Path("data/reference/phase05_muenster_dortmund")
geo = GeographyService.from_bundle_dir(region)
run = run_phase08_simulation(SimulationEngine(geo, SimulationConfig()))
print(run.observable.summary.model_dump(mode="json"))
```

## 3. Changes and affected contracts

- `src/geofintrust/simulation/observations.py` (contract version `obs-1.0`) — Evaluation-only Phase 08 observation synthesis (`ObservationConfig`, `ObservationRunSummary`, `ObservableObservationOutput`, `ObservationTruthLink`, `ObservationTruthManifest`, `ObservationRun`, `simulate_observations()`, `run_phase08_simulation()`):
  - Emits validated v1 `ObservationRecord`s across all five structurally separate channels (`network.endpoint`, `physical.estimate`, `atm.terminal`, `merchant.pos`, `processor.event`), self-verified against `FeatureConsumerBoundary` with zero truth fields.
  - Derives `ObservableObservationOutput` and `ObservationRunSummary` strictly from observable records (zero hidden ground-truth leakage).
  - Keeps `ObservationRun`, `ObservationTruthLink`, and `ObservationTruthManifest` evaluation-only (`_evaluation_only = True`), isolated from `geofintrust.simulation.__init__` and all online/observable packages.
- `src/geofintrust/simulation/engine.py` — Added read-only `SimulationEngine.geo_service` property accessor (zero behavioral change to Phase 06A outputs).
- `tests/test_phase08_observations.py` — `6` permanent automated tests covering `T04`, multi-endpoint legitimate sessions, all 5 channels and uncertainty/delay/clock mechanisms, cross-process `PYTHONHASHSEED` determinism and `observation_seed` isolation, truth isolation + budget/scope checks + static AST guards, and mandatory live PostgreSQL/PostGIS replay, Phase 04 `CaseReadService` `T04` & two-endpoint checks, and `gft_eval_role`-only truth join with `gft_reader_role` denial.
- `supply_chain/policy.json` (`clean_build_manifest`: `86` files), [DECISIONS.md](../decisions/DECISIONS.md) (proposed `ADR-18`), [SIMULATION_GIS.md](../research/SIMULATION_GIS.md), [PROJECT_STATUS.md](../../PROJECT_STATUS.md), [README.md](../../README.md), `tools/check_kit.py` (`PHASE_08_REPORT` registered), and [GeoFinTrust-Full-Plan.md](../../GeoFinTrust-Full-Plan.md) mirror.

## 4. Measured Phase 08 baseline run summary (`PHASE06-SYNTH-100C-7D-V1` + `BankingConfig(707007)` + `ObservationConfig(808008)`)

| Metric | Measured value |
|---|---|
| Total v1 observations | `1,632` |
| Separate channels (`counts_by_type` / `counts_by_source`) | `network.endpoint` (`sim-network`): `775`, `physical.estimate` (`sim-sensor`): `338`, `processor.event` (`sim-processor`): `369`, `merchant.pos` (`sim-merchant`): `119`, `atm.terminal` (`sim-atm`): `31` |
| Network classes (private manifest) | `regional_isp: 329`, `commercial_vpn: 159`, `mobile_carrier_routing: 139`, `shared_nat: 84`, `corporate_gateway: 52`, `long_distance_isp: 12` |
| Proxy indicator outcomes (private manifest) | `true_negative: 433`, `true_positive: 130`, `mistaken_vpn_flag: 119`, `unknown_indicator: 72`, `missed_vpn: 21` |
| Observable proxy signals (`network.endpoint`) | `none: 454`, `possible: 155`, `confirmed: 94`, `unknown: 72` |
| Physical signal kinds | `gps_high_precision: 137`, `absent_gps_explicit: 108` (`None` coords), `wifi_cell_coarse: 70`, `stale_mobile_estimate: 23` |
| Device change kinds | `enrolled_primary: 803`, `terminal_or_processor: 519`, `enrolled_secondary_switch: 280`, `newly_enrolled_device: 16`, `missing_device_signal: 14` (`observed_device_ref = None`) |
| Merchant separation | `merchant_local_pos: 69`, `merchant_hq (distant): 50` (all `physical_position_established = False`) |
| Clock skew & delayed availability | `nonzero_clock_skew: 569` (`+` skew: `265`, `-` skew: `304`), `delayed_availability_observations: 1,587` (all strictly `occurred_at <= received_at <= available_at`) |
| Multi-endpoint legitimate sessions | `114` sessions (2 distinct `endpoint_label`s per session, zero invented physical travel) |
| T04 known VPN + no physical signal sessions | `43` verified true-VPN sessions (`145` observable proxy-flagged sessions without physical estimate) |
| Ordered observable stream SHA-256 | `19176f8cd787aac45bb1d3e97ffff6c4ac261f239e0a0c5cd3cb0721311ce1d7` |
| Private truth-links SHA-256 | `af874ce89e52dd724b28d7a85dc068c2b838475f2e7559e7d4f2db41ddb44470` |

## 5. Verification commands and measured outcomes

| Command | Expected | Measured outcome |
|---|---|---|
| `ruff check src migrations tests tools/check_supply_chain.py` | Zero lint/security warnings | Passed (`All checks passed!`) |
| `python -m pytest --collect-only -q tests` | All 10 phase test modules collected | `161 tests collected` (`124` test functions across 10 modules) |
| `GFT_REQUIRE_LIVE_DB=1 python -m pytest -v tests/test_phase08_observations.py` | All 6 Phase 08 + `T04` + live PostGIS tests pass | `6 passed in 11.92s` (`0 failed, 0 skipped`) |
| `GFT_REQUIRE_LIVE_DB=1 python -m pytest -v tests` | Full repository regression suite passes with live PostGIS | `161 passed in 117.06s` (`0 failed, 0 skipped`) |
| `python3 -I -B tools/read_demo.py first` / `update` / `compare` | Offline exercise passes cleanly | Verified post-doc update (see Section 6) |
| `python3 -I -B tools/check_kit.py` | All Markdown links, roadmap phases, full-plan mirror pass | Verified post-doc update (see Section 6) |
| `python3 -I -B tools/check_privacy.py` | All Git ignore probes and static Docker policy pass | Verified post-doc update (see Section 6) |
| `python3 -I -B tools/check_supply_chain.py all` | Lock verification, deterministic rebuild, SBOM and tamper rejections pass | Verified post-doc update (see Section 6) |
| `git diff --check` | Zero whitespace errors or conflict markers | Verified post-doc update (see Section 6) |

### Per-module test distribution (`161` collected cases)

| Test module | Test functions | Collected cases | Execution outcome |
|---|---:|---:|---|
| `tests/test_phase01_supply_chain.py` | 6 | 6 | 6 passed, 0 failed, 0 skipped |
| `tests/test_phase02_contracts.py` | 20 | 49 | 49 passed, 0 failed, 0 skipped |
| `tests/test_phase03_storage.py` | 15 | 15 | 15 passed, 0 failed, 0 skipped |
| `tests/test_phase04_vertical_slice.py` | 11 | 11 | 11 passed, 0 failed, 0 skipped |
| `tests/test_phase04a_remediation.py` | 11 | 12 | 12 passed, 0 failed, 0 skipped |
| `tests/test_phase05_geography.py` | 12 | 12 | 12 passed, 0 failed, 0 skipped |
| `tests/test_phase05a_remediation.py` | 18 | 20 | 20 passed, 0 failed, 0 skipped |
| `tests/test_phase06_simulation.py` | 12 | 12 | 12 passed, 0 failed, 0 skipped |
| `tests/test_phase07_ledger.py` | 13 | 18 | 18 passed, 0 failed, 0 skipped |
| `tests/test_phase08_observations.py` | 6 | 6 | 6 passed, 0 failed, 0 skipped |
| **Total** | **124** | **161** | **161 passed, 0 failed, 0 skipped** |

## 6. Post-documentation offline verification evidence

- `python3 -I -B tools/read_demo.py first` / `update` / `compare`: Passed cleanly (`READ_DEMO OK`).
- `python3 -I -B tools/check_kit.py`: Passed (`OK: 67 Markdown files, 561 local links, 40 phases, offline case checks`).
- `python3 -I -B tools/check_privacy.py`: Passed (`Git probes: 106 passed, 0 failed (88 exclusions, 18 eligible)`; `Docker static policy only: PASS`).
- `python3 -I -B tools/check_supply_chain.py all` (verified identically on Python `3.14.4` and Python `3.12.16`): Passed (`6` separated locks valid: `52` python, `0` browser, `1` images; deterministic archive `sha256=8a77d4b1841d1b1424f7985e1b4ca0945882d3a06fe4c41c04a6fd66ad0208d2`, `86` files; CycloneDX 1.5 SBOM verified; `5` isolated CPU-only checks passed; `27` negative/tamper rejections and `1` positive approved-lock check passed).
- `git diff --check`: Passed cleanly (zero whitespace errors, zero conflict markers, zero staged files).

## 7. Security, data rights, safety and privacy review

- **T04 & ADR-13 enforcement:** Known VPN sessions without an independent physical signal produce `physical_location_status = "unknown"`, `physical_travel_status = "unestablished"`, and `implied_minimum_speed_mps = None` across both Phase 05 `GeographyService` and Phase 04 `CaseReadService`. Legitimate sessions switching across two distinct network endpoints never manufacture physical travel.
- **Evaluation-only truth isolation:** `FeatureConsumerBoundary` admits all `1,632` observable records (zero `TRUTH_ONLY_FIELDS`, zero secrets) and raises `TruthLeakageError` on `ObservationRun`, `ObservationTruthLink`, and `ObservationTruthManifest`. Static AST guards confirm zero online/observable packages import `geofintrust.simulation.observations` or `geofintrust.simulation.truth`. Live PostgreSQL role tests confirm `gft_eval_role` joins observation truth links to `research_truth.simulation_truth` while `gft_reader_role` is denied (`ProgrammingError`).
- **Supply-chain & privacy hygiene:** Zero unapproved packages installed; all 6 lockfiles and pinned PostGIS digest unchanged; zero developer identities, local paths, real customer/device data, or host inventory in repository files or this report.

## 8. Limitations, residual risks and rollback

- **Synthetic noise calibration:** VPN error rates, stale mobile estimate probabilities, clock skew bounds, and merchant HQ splits are synthetic engineering parameters rather than empirical institutional measurements.
- **Future-dated client clocks:** Clock skew is bounded by delivery lag so emitted observations preserve the v1 gateway contract `occurred_at <= received_at <= available_at`; gateway rejection/quarantine of future-dated payloads (`occurred_at > received_at`) remains covered by Phase 02/03 ingestion tests.
- **Pending ADRs:** Proposed `ADR-17` (Phase 07) and proposed `ADR-18` (Phase 08) in [DECISIONS.md](../decisions/DECISIONS.md) remain pending owner review and acceptance.
- **Rollback:** No database migrations were added. Phase 08 can be cleanly reverted by removing `src/geofintrust/simulation/observations.py`, `tests/test_phase08_observations.py`, and this report, and restoring `engine.py`, `supply_chain/policy.json`, `tools/check_kit.py`, and documentation entries without affecting Phases `00`–`07` or database state.

## 9. Original next milestone and owner decision (historical)

- **Next planned milestone:** **Phase 09 · Controlled incidents and realistic counterexamples** (depends on Phase `08`, awaiting separate explicit owner authorization).
- **Owner decisions requested:** Review and accept proposed `ADR-17` (Phase 07) and proposed `ADR-18` (Phase 08); confirm whether to authorize Phase 09 and whether any Git staging/commit action is desired (no Git operation has been performed).
