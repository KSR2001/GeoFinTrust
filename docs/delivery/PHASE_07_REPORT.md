# Phase 07 Completion Record — Synthetic Financial Ledger and Customer Activity

- **Date (UTC):** 2026-12-30
- **Phase:** `07` — Financial ledger and customer activity (`T03`)
- **Owner role:** Simulation and Payments Engineering
- **Reviewer role:** Pending independent read-only review and owner review of proposed `ADR-17`
- **Execution mode:** `cpu-only` (default; zero accelerators, zero new external packages or database migrations)
- **Software versions:** Python `3.12.16` (locked isolated runtime/dev tracks per `ADR-12`), Python `3.14.4` (offline stdlib kit verification), PostgreSQL `17` / PostGIS `3.7` (pinned digest `sha256:c4c424f996dad4a871e94ec161c8cebe9721e7654d5cef36a3d2b0b94be5d30a`), Alembic `1.20.1`, FastAPI `0.170.3`, Pydantic `2.14.4`, SQLAlchemy `2.1.10`, `psycopg` `3.3.11`, `pytest` `9.2.0`, `ruff` `0.17.8`
- **Status / verdict:** `PASS WITH LIMITATIONS`

## Correction notice

The measurements below preserve the original implementation record. The [joint correction report](PHASE_07_08_CORRECTION_REPORT.md) supersedes this baseline for current replay, limitations and gate evidence. Terminal refusal and reversal evidence now carries its actual timestamp after expiry. The offline handoff rejects a changed activity under the original slot reference.

## 1. Authority, prerequisites and scope

The owner accepted [ADR-14, ADR-15 and ADR-16](../decisions/DECISIONS.md) for the synthetic baseline and authorized Phase 07. Verified technical prerequisites are [Phase 03A final corrections](PHASE_03A_FINAL_CORRECTION_REPORT.md) and [Phase 06A replay corrections](PHASE_06A_REPORT.md). This record documents engineering verification of Phase 07 and acceptance test [T03](ACCEPTANCE.md) with independent owner review pending.

- **Dependencies introduced:** **Zero.** All Phase 07 modules use only Python `3.12` standard library (`threading.RLock`, `hashlib`, `random`, `datetime`) and approved `pydantic`. Lockfiles under `supply_chain/locks/` and `pyproject.toml` remain unchanged.
- **Database migrations:** **Zero** new migrations required; migrations `0001`–`0006` remain untouched.

## 2. Running the offline fixture

Use the approved Foundation Python environment at the repository root with the verified Phase 05 regional fixture. The example builds an ephemeral synthetic EUR book and prints aggregate counts without external network or bank connectivity:

```python
from pathlib import Path
from geofintrust.geography import GeographyService
from geofintrust.simulation import SimulationConfig, SimulationEngine
from geofintrust.simulation.banking import run_phase07_simulation

region = Path("data/reference/phase05_muenster_dortmund")
geo = GeographyService.from_bundle_dir(region)
run = run_phase07_simulation(SimulationEngine(geo, SimulationConfig()))
print(len(run.accounts), len(run.journals), len(run.transfer_events))
```

## 3. Changes and affected contracts

- `src/geofintrust/ledger_demo/ledger.py` & `src/geofintrust/ledger_demo/__init__.py` — Single-process, offline synthetic EUR ledger (`SyntheticLedger`, `Account`, `Payment`, `Entry`, `Journal`, `Transition`, `DecisionSnapshot`, `Receipt`, `LedgerConflict`):
  - Strictly positive integer EUR minor units (`PositiveMinorAmount`, `currency="EUR"`), strict UTC timestamps, tenant and owner verification, internal counterparty validation, and explicit clearing accounts (`CLEAR-PAYROLL`, `CLEAR-BILL`, `CLEAR-TRANSFER`, `CLEAR-CARD`, `CLEAR-CASH`).
  - Full request binding across `(tenant_id, subject_ref, account_ref, beneficiary_ref, intent_ref, intent_version, idempotency_key, session_ref, trace_id, kind, channel, amount_minor, currency, requested_at, expires_at)`. Identical retries (including concurrent retries and concurrent expiry races) return the current immutable receipt; any altered field or reused intent raises `LedgerConflict`.
  - Monotonic UTC state machine (`requested -> pending -> settled -> reversed`, with `refused` allowed before settlement for `declined`, `expired`, or `insufficient_funds` leaving balances unchanged). Reversals preserve the original journal intact, swap debit and credit, link via `reversal_of`, and fail atomically if reversing would overdraw a customer account.
  - Decision-time observability (`DecisionSnapshot` and `Receipt.transfer_events()`): `new_beneficiary` (from prior settled outgoing payments on the requesting account) and `channel` are captured at request submission; v1 `TransferIntentEvent` projections (`source="sim-ledger"`) cover internal transfers, external transfers, and bills within the original expiry window.
- `src/geofintrust/simulation/banking.py` — Evaluation-only offline activity driver (`BankingConfig`, `Inquiry`, `BankingRun`, `simulate_banking()`, `run_phase07_simulation()`), marked `_evaluation_only = True`, joining every Phase 06A `PlannedBankingActivitySlot` to its validated `auth.login` event by `(tenant_id, subject_ref, device_ref, session_ref, trace_id, occurred_at)` and scheduling opening payroll, internal/external transfers, bills, card purchases (with 8% post-settlement refunds), ATM withdrawals, and read-only balance inquiries in deterministic UTC order.
- `tests/test_phase07_ledger.py` & `tests/test_phase06_simulation.py` — `18` collected cases in `tests/test_phase07_ledger.py` (plus `test_phase07_live_transfer_event_replay` in `tests/test_phase06_simulation.py`) covering `T03` concurrent retries/debits/refusals/expiry races/linked reversals, strict minor-unit/currency/expiry/binding checks, request-time payee novelty and `FeatureConsumerBoundary` enforcement, static non-transfer/import isolation AST guards, cross-process `PYTHONHASHSEED` determinism, and live PostgreSQL/PostGIS Phase 03 `StorageRepository` replay deduplication, `T01` conflicting-duplicate detection, cross-tenant RLS isolation, and Phase 04 `CaseReadService` (`DEMO-PAY@1`) two-cutoff evaluation.
- `src/geofintrust/__init__.py`, `supply_chain/policy.json` (`clean_build_manifest`: `85` files), [DATA.md](../architecture/DATA.md), [SIMULATION_GIS.md](../research/SIMULATION_GIS.md), [DECISIONS.md](../decisions/DECISIONS.md) (proposed `ADR-17`), [PROJECT_STATUS.md](../../PROJECT_STATUS.md), [README.md](../../README.md), `tools/check_kit.py`, and [GeoFinTrust-Full-Plan.md](../../GeoFinTrust-Full-Plan.md) mirror.

## 4. Measured Phase 07 baseline run summary (`PHASE06-SYNTH-100C-7D-V1` + `BankingConfig(activity_seed=707007)`)

| Metric | Measured value |
|---|---|
| Customer EUR deposit accounts | `100` (`AC-SUBJ-0001`..`AC-SUBJ-0100`; zero overdrawn accounts, closing range `1,736`..`510,177` cents) |
| Total payment receipts | `469` (`salary: 100`, `bill: 120`, `card: 119`, `transfer: 77`, `atm: 31`, `external_transfer: 22`) |
| Receipt terminal states | `settled: 450`, `reversed: 11`, `refused: 8` (`insufficient_funds: 8`) |
| Balanced double-entry journals | `472` (`461` original settlements + `11` linked compensating reversals via `reversal_of`) |
| Read-only balance/salary inquiries | `292` (zero postings; `292 + 469 - 100 = 661` exact Phase 06A slots consumed) |
| Clearing closing balances (cents) | `CLEAR-PAYROLL: -27,303,727`, `CLEAR-BILL: +2,822,318`, `CLEAR-TRANSFER: +945,027`, `CLEAR-CARD: +876,779`, `CLEAR-CASH: +334,000` |
| System-wide net balance sum (EUR) | `0` cents (exact double-entry conservation across all 100 customer + 5 clearing accounts) |
| Projected v1 `TransferIntentEvent`s | `438` (`transfer.requested: 219`, `transfer.posted: 212`, `transfer.refused: 7`) |
| Ordered transfer events SHA-256 | `90ea0aa5fee097b928e00cb8bdf939cf60d38049689f5a7606036a870c4a1b84` |

## 5. Verification commands and measured outcomes

| Command | Expected | Measured outcome |
|---|---|---|
| `ruff check src migrations tests tools/check_supply_chain.py` | Zero lint/security warnings | Passed (`All checks passed!`) |
| `python -m pytest --collect-only -q tests` | All 9 phase test modules collected | `155 tests collected` (`118` test functions across 9 modules) |
| `GFT_REQUIRE_LIVE_DB=1 python -m pytest -v tests/test_phase07_ledger.py` | All Phase 07 + `T03` + live PostGIS tests pass | `18 passed in 10.10s` (`0 failed, 0 skipped`) |
| `GFT_REQUIRE_LIVE_DB=1 python -m pytest -v tests` | Full repository regression suite passes with live PostGIS | `155 passed in 104.82s` (`0 failed, 0 skipped`) |
| `python3 -I -B tools/read_demo.py first` / `update` / `compare` | Offline exercise passes cleanly | Verified post-doc update (see Section 6) |
| `python3 -I -B tools/check_kit.py` | All Markdown links, roadmap phases, full-plan mirror pass | Verified post-doc update (see Section 6) |
| `python3 -I -B tools/check_privacy.py` | All Git ignore probes and static Docker policy pass | Verified post-doc update (see Section 6) |
| `python3 -I -B tools/check_supply_chain.py all` | Lock verification, deterministic rebuild, SBOM and tamper rejections pass | Verified post-doc update (see Section 6) |
| `git diff --check` | Zero whitespace errors or conflict markers | Verified post-doc update (see Section 6) |

### Per-module test distribution (`155` collected cases)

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
| **Total** | **118** | **155** | **155 passed, 0 failed, 0 skipped** |

## 6. Post-documentation offline verification evidence

- `python3 -I -B tools/read_demo.py first` / `update` / `compare`: Passed cleanly (`READ_DEMO OK`).
- `python3 -I -B tools/check_kit.py`: Passed (`OK: 66 Markdown files, 546 local links, 40 phases, offline case checks`).
- `python3 -I -B tools/check_privacy.py`: Passed (`Git probes: 106 passed, 0 failed (88 exclusions, 18 eligible)`; `Docker static policy only: PASS`).
- `python3 -I -B tools/check_supply_chain.py all` (verified identically on Python `3.14.4` and Python `3.12.16`): Passed (`6` separated locks valid: `52` python, `0` browser, `1` images; deterministic archive `sha256=868842a37ae02ba83234ad4ee5a37b8227703cb852d985ad48fb52f4bf5e3a8f`, `85` files; CycloneDX 1.5 SBOM verified; `5` isolated CPU-only checks passed; `27` negative/tamper rejections and `1` positive approved-lock check passed).
- `git diff --check`: Passed cleanly (zero whitespace errors, zero conflict markers, zero staged files).

## 7. Security, data rights, safety and privacy review

- **Incapable of real transfers:** Static AST checks in `test_phase07_no_external_transport_and_strict_import_isolation` confirm `src/geofintrust/ledger_demo/` imports zero network, socket, HTTP, subprocess, or external payment transport libraries. All accounts (`AC-SUBJ-xxxx`, `CLEAR-*`) and counterparties (`EMPLOYER-*`, `MERCHANT-*`, `BILLER-*`, `ATM-*`, `PAYEE-*`) are strictly synthetic opaque identifiers.
- **Evaluation-only boundary & point-in-time safety:** `BankingRun` and `Inquiry` carry `_evaluation_only = True` and are rejected by `FeatureConsumerBoundary` (`TruthLeakageError`). Online/observable packages never import `geofintrust.simulation.banking` or `geofintrust.simulation.truth`. Projected v1 `TransferIntentEvent`s pass `FeatureConsumerBoundary` without leaking future settlements or private balances.
- **Supply-chain & privacy hygiene:** Zero unapproved packages installed; all 6 lockfiles and pinned PostGIS digest unchanged; zero developer identities, local paths, real account numbers, IBANs, credentials, or host inventory in repository files or this report.

## 8. Limitations, residual risks and rollback

- **EUR-only initial currency & single-process scope:** Phase 07 models EUR integer minor units in a single-process serialized in-memory synthetic book (`SyntheticLedger`); multi-currency FX conversion and persistent bank-ledger tables belong to later institutional/demo integration phases.
- **Synthetic financial assumptions:** Amount ranges, 75% internal transfer routing, and 8% card refund rate are synthetic engineering distributions that do not represent empirical banking behavior.
- **Pending ADR:** Proposed `ADR-17` in [DECISIONS.md](../decisions/DECISIONS.md) remains pending owner review and acceptance.
- **Rollback:** No database migrations were added. Phase 07 can be cleanly reverted by removing `src/geofintrust/ledger_demo/`, `src/geofintrust/simulation/banking.py`, `tests/test_phase07_ledger.py`, and this report, and restoring the edited manifest, status, and documentation entries without affecting Phases `00`–`06A` or PostgreSQL/PostGIS state.

## 9. Original next milestone and owner decision (historical)

- **Next planned milestone:** **Phase 08 · Observation and location uncertainty** (depends on Phases `06`–`07`, awaiting separate explicit owner authorization).
- **Owner decisions requested:** Review and accept proposed `ADR-17`; confirm whether to authorize Phase 08 and whether any Git staging/commit action is desired (no Git operation has been performed).
