# Phase 09 Completion Record — Controlled Incidents and Realistic Counterexamples

> **2027-01-01 UTC · Passed with limitations for synthetic research.** The owner accepted ADR-19 and the applicable amendments. The [synthetic research closure](PHASE_13_REPORT.md#synthetic-research-closure) records the independent technical review and supersedes earlier open gates.

> **Review correction · 2026-12-31 UTC.** Paired synthetic incidents passed replay, handoff and label checks. [Review evidence and limitations](PHASE_13_REPORT.md#corrective-review-of-phases-09-through-13) supersede earlier acceptance claims and affected measurements below. The original run description is retained for comparison.

- **Original run date (UTC):** 2026-12-30
- **Phase:** `09` — Controlled incidents and realistic counterexamples
- **Owner role:** Security Research Engineering
- **Reviewer role:** Independent technical reviewer for synthetic research
- **Execution mode:** `cpu-only` (default; zero accelerators, zero new external packages or database migrations)
- **Software versions:** Python `3.12.16` (locked isolated runtime/dev tracks per `ADR-12`), PostgreSQL `17` / PostGIS `3.7` (pinned digest `sha256:c4c424f996dad4a871e94ec161c8cebe9721e7654d5cef36a3d2b0b94be5d30a`), Alembic `1.20.1`, FastAPI `0.170.3`, Pydantic `2.14.4`, SQLAlchemy `2.1.10`, `psycopg` `3.3.11`, `pytest` `9.2.0`, `ruff` `0.17.8`
- **Status / verdict:** `PASS WITH LIMITATIONS`

## Independent incident review

On 2027-01-01 UTC an independent technical reviewer regenerated eight pairs and 99 distinct synthetic events on a three-day, eight-subject fixture. Reversing truth-link order preserved the output. Duplicate, missing and cross-tenant links and repeated participants in the coordinated scenario failed closed. All 99 observations passed the feature boundary. Labels followed availability and episode completion. The first probe omitted the in-tree source search path. The corrected probe used the local source tree. Scope is limited to the paired simulator.

## Phase ID, prerequisites and objective

Phase 09 implements controlled synthetic incidents, 1-to-1 paired benign lookalikes, and a deterministic replayable incident catalogue over Phases `06A`, `07`, and `08` (and the joint Phase `07`/`08` corrective baseline with accepted `ADR-14` through `ADR-18`) under the [Foundation roadmap](ROADMAP.md) and [simulation design](../research/SIMULATION_GIS.md):

- Generate local synthetic v1 observable event fixtures paired with isolated evaluation-only labels for all six required incident families: **`identity_compromise`**, **`suspicious_session`**, **`new_beneficiary_fraud`**, **`inconsistent_device_observations`**, **`unusual_transfer_activity`**, and **`coordinated_accounts`**.
- Pair every controlled incident with a comparable **plausible benign lookalike** across eight experimental pairs (`PAIR-01` through `PAIR-08`), covering all six experimental pairs in [SIMULATION_GIS.md](../research/SIMULATION_GIS.md).
- Include **low-value suspicious transfers** (EUR 8.00 and EUR 12.50–20.00 probes), **valid high-value purchases** (EUR 2,850–3,400 with local merchant POS, local GPS, fresh step-up, and processor evidence), a **familiar enrolled device in an anomalous session** on a familiar regional network, **feasible travel without fraud** (Münster to Dortmund over 75 minutes vs concurrent incompatible high-confidence observations 180 seconds apart), **concurrent multi-label threats**, varied severities (`low`, `medium`, `high`, `critical`), varied event orderings (`16` distinct patterns), and an evaluation-reserved **`unseen_holdout` split** (`PAIR-08`).
- Build a **replayable incident catalogue** (`IncidentCatalogue`, `replay_catalogue_entry()`, `replay_catalogue_pair()`, `export_observable_fixture_json()`) with explicit time bounds and provenance on every event label, incident label, `SimulationTruthRecord`, and retrospective `LaterOutcomeRecord`.
- Keep all scenario names, generator flags, test seeds, future outcomes, and exact truth locations strictly inaccessible to feature code via `_evaluation_only = True` models, opaque non-leaking observable identifiers, `FeatureConsumerBoundary`, static AST guards, and `gft_eval_role`-only PostgreSQL tables.
- **Dependencies & migrations:** **Zero** new external packages and **zero** new database migrations (migrations `0001`–`0006` and all `supply_chain/locks/*` files remain untouched).

## Running the offline fixture

```python
from pathlib import Path
from geofintrust.geography import GeographyService
from geofintrust.simulation import SimulationConfig, SimulationEngine
from geofintrust.simulation.incidents import run_phase09_simulation

region = Path("data/reference/phase05_muenster_dortmund")
geo = GeographyService.from_bundle_dir(region)
run = run_phase09_simulation(SimulationEngine(geo, SimulationConfig()))
print(run.observable.summary.model_dump(mode="json"))
```

## Changes and affected contracts

- `src/geofintrust/simulation/incidents.py` (contract version `inc-1.0`, generator revision `09`) — Evaluation-only Phase 09 controlled-incident and benign-counterexample generator:
  - Observable-safe models: `IncidentConfig`, `IncidentObservableSummary`, `ObservableIncidentOutput`, plus `export_observable_fixture_json()`.
  - Evaluation-only models (`_evaluation_only = True`): `LabelProvenance`, `EventLabelRecord`, `IncidentLabelRecord`, `CataloguePairSpec`, `IncidentCatalogue`, `IncidentTruthManifest`, and `IncidentRun`.
  - Orchestration & replay helpers: `validate_phase08_handoff()`, `simulate_incidents()`, `replay_catalogue_entry()`, `replay_catalogue_pair()`, and `run_phase09_simulation()`.
  - Strictly excluded from `geofintrust.simulation.__init__` and all online/observable packages.
- `tests/test_phase09_incidents.py` — `7` permanent automated tests covering all six incident families, paired benign lookalikes, special edge cases, Phase 05 `GeographyService` verification (impossible vs feasible travel and VPN non-fabrication), label time bounds and provenance, replayable catalogue/splits/seed isolation/cross-process `PYTHONHASHSEED` determinism, `FeatureConsumerBoundary` & opaque-identifier non-leakage & mixed-handoff rejection & static AST guards, negative contract/config validation, and mandatory live PostgreSQL/PostGIS replay, deduplication, `CaseReadService`, and `gft_eval_role`-only `simulation_truth` + `later_outcomes` persistence with `gft_reader_role` denial.
- `supply_chain/policy.json` (`clean_build_manifest`: `87` files), `tools/check_kit.py` (`PHASE_09_REPORT` registered), [DECISIONS.md](../decisions/DECISIONS.md) (proposed `ADR-19`), [SIMULATION_GIS.md](../research/SIMULATION_GIS.md), [PROJECT_STATUS.md](../../PROJECT_STATUS.md), [README.md](../../README.md), and [GeoFinTrust-Full-Plan.md](../../GeoFinTrust-Full-Plan.md) mirror.

## Historical evidence · Measured Phase 09 baseline run summary (`PHASE06-SYNTH-100C-7D-V1` + `BankingConfig(707007)` + `ObservationConfig(808008)` + `IncidentConfig(909009)`)

| Metric | Measured value |
|---|---|
| Total observable v1 events | `99` (`27` auth, `31` observation, `41` transfer across `13` subjects and `19` traces) |
| Observable counts by source | `sim-ledger: 41`, `sim-auth: 27`, `sim-network: 19`, `sim-sensor: 9`, `sim-processor: 2`, `sim-merchant: 1` |
| Observable counts by event type | `auth.login: 21`, `auth.step_up: 5`, `auth.recovery_completed: 1`, `network.endpoint: 19`, `physical.estimate: 9`, `processor.event: 2`, `merchant.pos: 1`, `transfer.requested: 21`, `transfer.posted: 17`, `transfer.refused: 2`, `transfer.reversed: 1` |
| Experimental pairs / episodes | `8` pairs (`PAIR-01`–`PAIR-08`), `16` episodes (`8` controlled incidents + `8` paired benign lookalikes) |
| Primary incident family counts | `identity_compromise: 2`, `new_beneficiary_fraud: 2`, `suspicious_session: 1`, `inconsistent_device_observations: 1`, `unusual_transfer_activity: 1`, `coordinated_accounts: 1`, `benign_lookalike: 8` |
| Multi-label threat counts | `new_beneficiary_fraud: 5`, `identity_compromise: 3`, `inconsistent_device_observations: 2`, `suspicious_session: 2`, `unusual_transfer_activity: 2`, `coordinated_accounts: 1` |
| Special research scenarios | Concurrent threat episodes: `6`; familiar device in anomalous sessions: `2`; low-value suspicious transfers: `2`; valid high-value purchases: `1`; travel without fraud: `1`; coordinated accounts (`3` subjects): `1` |
| Severity distribution | `critical: 3`, `high: 4`, `medium: 1`, `low: 8` |
| Evaluation split distribution | `development: 8` (`PAIR-01`–`PAIR-04`), `validation: 6` (`PAIR-05`–`PAIR-07`), `unseen_holdout: 2` (`PAIR-08`) |
| Distinct event-order variants | `16` |
| Private labels, truth & outcomes | `99` `EventLabelRecord`, `16` `IncidentLabelRecord`, `19` `SimulationTruthRecord`, `21` `LaterOutcomeRecord` |
| Observable ordered events SHA-256 | `0647ecffa5f08ad89437b1c619e8cbe1a57f765907b575a2f21c4b21e7b544be` |
| Private catalogue SHA-256 | `a81fc8bbd59614ac84d88373579f9fe0ce0eac8d556d918a0646119f54bcf816` |
| Private event labels SHA-256 | `5068abd3bedc5b27b5ba4fe375f44b17fbbbe1eb961218af259811c7459de64e` |

## Historical evidence · Verification commands and measured outcomes

| Command | Expected | Measured outcome |
|---|---|---|
| `ruff check --no-cache src migrations tests tools/check_supply_chain.py` | Zero lint/security warnings | Passed (`All checks passed!`) |
| `python -B -m pytest --collect-only -q tests` | All 11 phase test modules collected | `182 tests collected` |
| `GFT_REQUIRE_LIVE_DB=1 python -B -m pytest -p no:cacheprovider -v tests/test_phase09_incidents.py` | All 7 Phase 09 + live PostGIS tests pass | `7 passed in 13.79s` (`0 failed, 0 skipped`) |
| `GFT_REQUIRE_LIVE_DB=1 python -B -m pytest -p no:cacheprovider -q tests` | Full repository regression suite passes with live PostGIS | `182 passed in 140.41s` (`0 failed, 0 skipped`) |
| `python3 -I -B tools/read_demo.py first` / `update` / `compare` | Offline exercise passes cleanly | Passed (`READ_DEMO OK`) |
| `python3 -I -B tools/check_kit.py` | All Markdown links, roadmap phases, full-plan mirror pass | Passed (`OK: 69 Markdown files, 584 local links, 40 phases, offline case checks`) |
| `python3 -I -B tools/check_privacy.py` | All Git ignore probes and static Docker policy pass | `Git probes: 106 passed, 0 failed (88 exclusions, 18 eligible)`; `Docker static policy only: PASS` |
| `python -I -B tools/check_supply_chain.py all` | Lock verification, deterministic rebuild, SBOM, isolated checks and tamper rejections pass | Passed (`6` separated locks valid; deterministic `sha256=51d1b1aae785e5cd89fb773acb399b4c20ab49372ae7dd96f5773a2f375a16a2`, `87` files; CycloneDX 1.5 SBOM; `5` isolated CPU-only checks; `27` negative/tamper rejections + `1` approved-lock check) |
| `git diff --check` | Zero whitespace errors or conflict markers | Passed cleanly (zero staged files) |

## Security, data rights, safety and privacy review

- **Strict feature/truth separation:** Every emitted observable v1 event passes `FeatureConsumerBoundary` with zero `TRUTH_ONLY_FIELDS` keys, zero secret fields, zero seed values, and zero label/scenario leakage substrings (`fraud`, `compromise`, `mule`, `attacker`, `benign`, `lookalike`, `incident`, `scenario`, `seed`, `holdout`, `counterexample`, `truth`, `suspicious`, `malicious`, `unseen`, `probe`, `structuring`, `coordinated`). All evaluation-only models (`IncidentRun`, `IncidentCatalogue`, `IncidentTruthManifest`, `CataloguePairSpec`, `IncidentLabelRecord`, `EventLabelRecord`, `LabelProvenance`, `SimulationTruthRecord`, `LaterOutcomeRecord`) carry `_evaluation_only = True` and are rejected by `FeatureConsumerBoundary` with `TruthLeakageError`.
- **Static AST & PostgreSQL role enforcement:** Static AST tests confirm none of `contracts`, `cases`, `policies`, `integrations`, `operator_cli`, `geography`, `ledger_demo`, or `storage` import `geofintrust.simulation.incidents` or `geofintrust.simulation.truth`, and `geofintrust.simulation.__init__` does not export `incidents`. Live PostgreSQL tests confirm `gft_eval_role` inserts and queries `research_truth.simulation_truth` and `research_truth.later_outcomes` while `gft_reader_role` is denied (`ProgrammingError`) on both tables.
- **ADR-13 / T04 continuity:** Neither the `PAIR-01` VPN compromise nor the paired benign VPN lookalike fabricates physical location or physical travel in Phase 05 `GeographyService` or Phase 04 `CaseReadService`. `PAIR-06` distinguishes impossible high-confidence observations (>200 m/s) from feasible regional travel (5–25 m/s). `PAIR-07` confirms exact retry deduplication versus three distinct structuring intents in live PostgreSQL storage.
- **Supply-chain & privacy hygiene:** Zero unapproved packages installed; all 6 lockfiles and pinned PostGIS digest unchanged; zero developer identities, local paths, real customer/device records, or host inventory in repository files or this report.

## Limitations, residual risks and rollback

- **Synthetic scenario calibration:** Incident patterns, amounts, adjudication delays, and paired counterexamples are deterministic synthetic engineering fixtures and do not establish empirical fraud prevalence or institutional detection performance.
- **Offline handoff trust boundary:** `validate_phase08_handoff()` detects mixed or tampered Phase 06A/07/08 fixtures inside the trusted offline evaluator; authenticating externally supplied artifacts would require a separate cryptographic trust boundary.
- **Rollback:** No database migrations or lockfile changes were added. Phase 09 can be cleanly reverted by removing `src/geofintrust/simulation/incidents.py`, `tests/test_phase09_incidents.py`, and this report, and restoring `supply_chain/policy.json`, `tools/check_kit.py`, and documentation entries without affecting Phases `00`–`08` or database state.
