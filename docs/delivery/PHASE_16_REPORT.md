# Phase 16 completion record — Validation, calibration, location-uncertainty ablation and model selection

> **SYNTHETIC RESEARCH NOTICE:** All populations (`GFT-P16-C`, `GFT-P16-D`), accounts, EUR balances, movement trajectories, observation noise parameters, incidents, model fits, calibration curves, and frozen lab artifacts documented in this record are **100% synthetic**. They contain zero real customer identities, zero real bank accounts, and establish no empirical institutional detection performance, regulatory compliance, or production deployment approval.

## Phase ID and objective

- **Phase ID:** Phase 16 (`16 · Validation, calibration, focused location-uncertainty ablation and model selection`) under revised [ADR-24](../decisions/DECISIONS.md#adr-24--revised-roadmap-scope-deferred-transformer-research-skipped-phases-and-local-only-phase-39-archive) and [ROADMAP.md](ROADMAP.md).
- **Objectives:**
  1. Revise the repository roadmap, status, acceptance matrix, research plan, decisions (`ADR-24`), and lifecycle checker (`tools/check_kit.py`) so Phases 14–15 are `DEFERRED` until after Phase 32, Phases 33–38 are `SKIPPED BY OWNER / OUT OF SCOPE`, and Phase 39 is `LOCAL ONLY` requiring a fresh explicit owner instruction.
  2. Verify Phase 09–13 closure evidence and corrected release-integrity checks before fitting.
  3. Freeze a prospective confirmatory protocol (`P16-CONF-V1`, amended pre-fit to `P16-CONF-V1a` before fitting any model) over fresh untouched synthetic populations (`GFT-P16-C`, `GFT-P16-D`) using the five existing registered implementations (`BASE-RULE-TRAVEL-V1`, `BASE-STAT-ROBUST-MAD-V1`, `BASE-TAB-LOGREG-V1`, `NEURAL-LSTM-AE-V1`, `NEURAL-CAUSAL-TCN-V1`) without implementing deferred Phase 14/15 Transformers.
  4. Execute the focused location-uncertainty experiment on `NEURAL-CAUSAL-TCN-V1` comparing Variants A (no geography), B (observed geography only), C (geography with explicit confidence, precision, availability, missingness, and proxy signals), D1 (no device), and D2 (no financial) alongside carried-forward Phase 14 checks (cold starts, future-event perturbation invariance, unseen `PAIR-08` `coordinated_accounts`), recording satisfied versus deferred `T07` coverage honestly.
  5. Audit probability calibration and score semantics, assign a documented `promote-for-lab`, `retain-for-research`, or `reject` disposition to every candidate, reconcile all 12 model IDs under `T25`, and freeze a verified lab candidate manifest for Phase 17 if a candidate qualifies under predeclared gates `G1`–`G6`.

## Owner role, reviewer role and review date

- **Owner role:** Project Owner / ML Research Owner (authorized roadmap revision and Phase 16 only; stop at Phase 16 boundary).
- **Engineering role:** ML Research Engineer (synthetic CPU-only research implementation).
- **Independent reviewer role:** Independent Automated Read-Only Technical Reviewer (strictly read-only automated review completed `2027-01-02 UTC`; full verdict, reproduction table, findings, remediations, and unverifiable scope recorded below).
- **Review date:** `2027-01-02 UTC`.

## Status, unmet prerequisites and dependencies

- **Status:** **COMPLETE · PASS WITH LIMITATIONS for synthetic lab** (pending owner sign-off to begin Phase 17 under separate authorization).
- **Selection gate status:** `PROMOTED_FOR_LAB` — `BASE-RULE-TRAVEL-V1` (revision `12.1`) passed all six predeclared confirmatory gates `G1`–`G6` and is frozen in verified manifest `8e5edf3cbdf9165c3068a01775b86f194069b50f41f3ab9a7e9af982e8c8435e` (`synthetic_lab_only = True`). All four remaining registered implementations (`BASE-STAT-ROBUST-MAD-V1`, `BASE-TAB-LOGREG-V1`, `NEURAL-LSTM-AE-V1`, `NEURAL-CAUSAL-TCN-V1`) are assigned `retain-for-research` (not promoted for lab).
- **Prerequisites verified before fitting (zero earlier gates reopened):**
  - Phase 09–13 closure records (`ADR-19` through `ADR-23` plus accepted generator 11.1, benchmark 1.1, neural 13.1, and replay clarifications) inspected and verified intact.
  - Corrected release-integrity binding (`verify_evaluation_binding()`), ledger reconciliation (`reconciled = True`), split leakage audit (`all_checks_passed = True`), `T06` future-invariance (`t06_future_invariance_verified = True`), bit-for-bit offline/online feature replay parity (`offline_online_parity_verified = True`), and separable neural sanity checks (`sanity_check_all_passed = True`, `causal_perturbation_max_diff = 0.0`) all passed prior to confirmatory fitting.
- **Unmet/deferred dependencies:** Phases 14 and 15 remain `DEFERRED` until after Phase 32 under `ADR-24`. Phase 16's focused location-uncertainty experiment on `NEURAL-CAUSAL-TCN-V1` satisfies the reduced ablation, subgroup-uncertainty, and carried-forward safety portions of `T07`, while dedicated Phase 14/15 Transformer architectures remain explicitly deferred.

## Changes and affected contracts

- **Roadmap and governance documentation (under [ADR-24](../decisions/DECISIONS.md#adr-24--revised-roadmap-scope-deferred-transformer-research-skipped-phases-and-local-only-phase-39-archive)):**
  - Updated [ROADMAP.md](ROADMAP.md), [ROADMAP_II.md](ROADMAP_II.md), [ACCEPTANCE.md](ACCEPTANCE.md), [CHARTER.md](CHARTER.md), [DEVELOPMENT_WORKFLOW.md](DEVELOPMENT_WORKFLOW.md), [DECISIONS.md](../decisions/DECISIONS.md), [DEEP_LEARNING.md](../research/DEEP_LEARNING.md), [EVALUATION.md](../research/EVALUATION.md), [REPORT_PROTOCOL.md](../research/REPORT_PROTOCOL.md), [PROJECT_STATUS.md](../../PROJECT_STATUS.md), [README.md](../../README.md), and [GeoFinTrust-Full-Plan.md](../../GeoFinTrust-Full-Plan.md).
  - Updated [tools/check_kit.py](../../tools/check_kit.py) to preserve complete `00–39` numbering while enforcing explicit `DEFERRED` (14–15), `SKIPPED BY OWNER / OUT OF SCOPE` (33–38), and `LOCAL ONLY` (39) lifecycle semantics with negative mutation regressions.
- **Phase 16 evaluation and contract implementation (zero new external dependencies, zero schema migrations):**
  - Added observable-safe Phase 16 contracts in `src/geofintrust/models/phase16_contracts.py` (exported from `src/geofintrust/models/__init__.py`): exact 5-variant ablation channel specifications (`ABLATION_VARIANT_SPECS`: 43/46/59/51/45 dims), deterministic channel projector (`select_ablation_inputs`), automated leakage auditor (`audit_ablation_feature_leakage`), non-pickle `PlattCalibrator`, `CalibrationAssessment`, `ExtendedSubgroupMetric`, `IncidentDetectionSummary`, `MatchedRecallComparison`, `FrozenLabCandidateManifest`, `GateCheckResult`, and `CandidateSelectionDecision`.
  - Added evaluation-only confirmatory runner in `src/geofintrust/models/phase16_selection.py` (`_evaluation_only = True`, NOT exported from `geofintrust.models.__init__`, guarded by static AST isolation tests).
  - Added regression and contract tests in `tests/test_phase16_validation_selection.py` covering ablation zero-leakage, Platt calibrator determinism and tamper rejection, support-gate enforcement, `FrozenLabCandidateManifest` digest verification, evaluation-only AST boundary isolation, and compact end-to-end Phase 16 smoke verification.
  - Updated [supply_chain/policy.json](../../supply_chain/policy.json) `clean_build_manifest` to include `src/geofintrust/models/phase16_contracts.py` and `src/geofintrust/models/phase16_selection.py`.
  - Added [MODEL_CARD_PHASE16.md](../research/MODEL_CARD_PHASE16.md) and updated [MODEL_EVALUATION_REGISTER.md](../research/MODEL_EVALUATION_REGISTER.md), [DATA_CARD_PHASE11.md](../research/DATA_CARD_PHASE11.md), and [MODEL_CARD_PHASE13.md](../research/MODEL_CARD_PHASE13.md).

## Software versions, generic execution mode, command and fixture versions

- **Software locksets (zero unapproved packages added):**
  - Phase 01B Foundation lockset (`supply_chain/locks/runtime.lock.txt`, `development.lock.txt`) + Phase 13 owner-approved CPU-only PyTorch research lockset (`supply_chain/locks/research-cpu.lock.txt`: `torch==2.16.0+cpu`, `numpy==2.6.0`).
  - Python `3.12` (generic `cpu-only` execution mode, bounded threads `OMP_NUM_THREADS=2`, `OPENBLAS_NUM_THREADS=1`, `MKL_NUM_THREADS=2`).
- **Contract and protocol versions:**
  - Feature schema: `feat-1.0` · Sequence schema: `seq-1.0` · Benchmark protocol: `GFT-BENCH-P16-V1` (`bench-1.1` / `P16-CONF-V1a`) · Policy: `DEMO-PAY@1` · Geography reference bundle: `GEO-NRW-MS-DO@2026.12.30-r1` · Lab freeze manifest format: `geofintrust-lab-freeze-v1`.
- **Fresh untouched confirmatory synthetic fixtures (disjoint from Phase 13 R2c offsets):**
  - `GFT-P16-C`: `62,834` observable events, `manifest_sha256 = b48de6bc651293ecfd7517f6638f1768dc82fbee2f99877891157d519075578f`, `observable_stream_sha256 = 96a2579a532c10bd91419c154a1f8243c2e85412f6c6072b7824b1c8ad3058d4`.
  - `GFT-P16-D`: `62,642` observable events, `manifest_sha256 = 0eab5d4fb51046a1e41b9dc177f8f66cfb3bf2225da0ec372f5eab7ed28b10e5`, `observable_stream_sha256 = 319dc3308cccf0f3432bef649f3d620d550c1707bef233d2ec3018ec74a278c2`.
  - Confirmatory result digest: `result_sha256 = 82a63c3240d4700803d1987df7c987acb9fd88fe7c3e36ae3072c57509b9edc4`.
- **Replay interface:** `geofintrust.models.phase16_selection.run_phase16_confirmatory_evaluation(pop_c, pop_d, enforce_support_gates=True)` (built via `build_phase16_populations(geo)`).

## Pre-fit protocol freeze and prospective support amendment (`P16-CONF-V1` → `P16-CONF-V1a`)

Before fitting any model, pre-fit support verification ran on the initial `P16-CONF-V1` design (`20` shards × `32` customers × `24` days × `3` paired replicates). That initial design **failed pre-fit support gates** with zero models fitted or scored: `PAIR-08` multi-replicate reservation (`5` subjects per replicate = `15/32` subjects per shard) collided with `PAIR-02`–`PAIR-06` and left `0` positive calibration episodes across `C-customer`, `C-region`, and `D-customer`.

In accordance with the prospective amendment rule in [EVALUATION.md](../research/EVALUATION.md#frozen-phase-16-confirmatory-protocol-p16-conf-v1), this failure was disclosed prior to fitting and replaced by prospective amendment **`P16-CONF-V1a`** (`48` shards × `16` customers × `20` local days × `1` paired replicate, `12`/`3`/`2`/`3`-day chronological splits, `6h` purge, `24h` label embargo, fresh disjoint replay offsets). All **16/16** pre-fit support gates passed before any model was fitted:

| Fold | Slice | Total eligible events | Positive events | Benign events | Distinct positive episodes | Distinct positive subjects | Support gate |
|---|---|---:|---:|---:|---:|---:|---|
| `C-customer` | `train` | 18,988 | 174 | 18,814 | 29 | 29 | PASS |
| `C-customer` | `validation` | 3,973 | 136 | 3,837 | 34 | 34 | PASS |
| `C-customer` | `calibration` | 3,078 | 175 | 2,903 | 35 | 35 | PASS |
| `C-customer` | `test` | 5,243 | 352 | 4,891 | 44 | 44 | PASS |
| `C-customer` | `reserved` | 12,218 | 479 | 11,739 | 94 | 73 | PASS |
| `C-region` | `train` | 8,050 | 90 | 7,960 | 15 | 15 | PASS |
| `C-region` | `validation` | 1,656 | 64 | 1,592 | 16 | 16 | PASS |
| `C-region` | `calibration` | 1,242 | 80 | 1,162 | 16 | 16 | PASS |
| `C-region` | `test` | 2,187 | 128 | 2,059 | 16 | 16 | PASS |
| `C-region` | `reserved` | 39,466 | 1,389 | 38,077 | 233 | 208 | PASS |
| `D-customer` | `train` | 19,037 | 156 | 18,881 | 26 | 26 | PASS |
| `D-customer` | `validation` | 3,942 | 160 | 3,782 | 40 | 40 | PASS |
| `D-customer` | `calibration` | 3,046 | 200 | 2,846 | 40 | 40 | PASS |
| `D-customer` | `test` | 5,163 | 328 | 4,835 | 41 | 41 | PASS |
| `D-customer` | `reserved` | 12,512 | 475 | 12,037 | 91 | 67 | PASS |
| `C->D transfer` | `new_seed_holdout` | 9,706 | 912 | 8,794 | 96 | 192 | PASS |

**Disclosed subgroup limitation:** The scheduled `PAIR-06` benign lookalike (`valid_travel_without_fraud`, 36h adjudication) falls on the calibration embargo boundary in `P16-CONF-V1a`, leaving `0` eligible benign events in `valid_travel_without_fraud` on `non_train_eval` and `C->D transfer`. That subgroup is explicitly reported as **unsupported** (`coverage = 0.0`, `FCR = N/A`) — an empty subgroup never establishes a zero error rate. Legitimate travellers are evaluated with full denominator support via `observed_legitimate_travel` (`1,062` benign events in `non_train_eval`; `651` in `C->D transfer`).

## Confirmatory 5-model comparison (`P16-CONF-V1a`)

### Chronological refits and frozen `C->D` transfer (all 27 fits, all 3 neural initializations)

All five registered models were evaluated on identical eligible targets and splits under the frozen `50.0` total alerts per `1,000` benign validation budget. Separate refits (`C-customer`, `C-region`, `D-customer`) are kept strictly distinct from frozen transfer (`C->D transfer`, scoring `GFT-P16-D` test targets with unchanged `C-customer` model artifacts and thresholds). A dagger (`†`) marks the validation-selected neural representative (median validation AP, tie-broken by validation F1 and seed). Bold workload values exceed `50.0` alerts per `1,000` benign events after freezing the validation threshold.

| Fold · Model | Seed | Thr | Val W/1k | AP | 95% AP CI | TP | FP | Prec | Rec | F1 | Eval W/1k | Ep Rec | Mean TTD (s) | Lat p50/p95/p99 (µs) | Fit (s) | Peak RSS (MiB) |
|---|---:|---:|---:|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|
| `C-cust` · `BASE-RULE-TRAVEL-V1`† | — | 0.400000 | 16.68 | 0.5712 | 0.522–0.610 | 143 | 16 | 0.899 | 0.406 | 0.560 | 32.51 | 44/44 | 5.00 | 0.96 / 1.48 / 1.88 | 0.02 | 1,659.7 |
| `C->D xfer` · `BASE-RULE-TRAVEL-V1`† | — | 0.400000 | C fixed | 0.5717 | 0.537–0.599 | 311 | 18 | 0.945 | 0.341 | 0.501 | 37.41 | 96/96 | 5.72 | — | — | — |
| `C-cust` · `BASE-STAT-ROBUST-MAD-V1`† | — | 0.568719 | 8.34 | 0.7044 | 0.655–0.738 | 132 | 0 | 1.000 | 0.375 | 0.545 | 26.99 | 44/44 | 5.00 | 7.71 / 9.14 / 18.09 | 0.20 | 1,659.7 |
| `C->D xfer` · `BASE-STAT-ROBUST-MAD-V1`† | — | 0.568719 | C fixed | 0.6784 | 0.654–0.706 | 283 | 2 | 0.993 | 0.310 | 0.473 | 32.41 | 96/96 | 6.31 | — | — | — |
| `C-cust` · `BASE-TAB-LOGREG-V1`† | — | 0.691554 | 11.47 | 0.2278 | 0.184–0.272 | 44 | 9 | 0.830 | 0.125 | 0.217 | 10.84 | 44/44 | 5.00 | 14.39 / 49.03 / 135.03 | 19.48 | 1,659.7 |
| `C->D xfer` · `BASE-TAB-LOGREG-V1`† | — | 0.691554 | C fixed | 0.3921 | 0.370–0.411 | 191 | 8 | 0.960 | 0.209 | 0.344 | 22.63 | 95/96 | 5.00 | — | — | — |
| `C-cust` · `NEURAL-LSTM-AE-V1`† | 1301 | 0.509732 | 32.06 | 0.3630 | 0.308–0.442 | 251 | 460 | 0.353 | 0.713 | 0.472 | **145.37** | 44/44 | 37.00 | 555.44 / 625.77 / 694.23 | 78.55 | 2,997.8 |
| `C->D xfer` · `NEURAL-LSTM-AE-V1`† | 1301 | 0.509732 | C fixed | 0.3028 | 0.261–0.349 | 381 | 852 | 0.309 | 0.418 | 0.355 | **140.21** | 90/96 | 38.68 | — | — | — |
| `C-cust` · `NEURAL-LSTM-AE-V1` | 1302 | 0.475511 | 49.78 | 0.4302 | 0.340–0.524 | 266 | 600 | 0.307 | 0.756 | 0.437 | **177.06** | 44/44 | 29.41 | 591.08 / 675.48 / 720.90 | 77.23 | 2,997.8 |
| `C->D xfer` · `NEURAL-LSTM-AE-V1` | 1302 | 0.475511 | C fixed | 0.3116 | 0.268–0.358 | 432 | 1,072 | 0.287 | 0.474 | 0.358 | **171.03** | 89/96 | 30.85 | — | — | — |
| `C-cust` · `NEURAL-LSTM-AE-V1` | 1303 | 0.491742 | 32.06 | 0.3013 | 0.253–0.365 | 224 | 499 | 0.310 | 0.636 | 0.417 | **147.82** | 44/44 | 51.96 | 608.25 / 779.80 / 1,176.47 | 77.86 | 3,012.9 |
| `C->D xfer` · `NEURAL-LSTM-AE-V1` | 1303 | 0.491742 | C fixed | 0.2822 | 0.245–0.332 | 355 | 864 | 0.291 | 0.389 | 0.333 | **138.62** | 87/96 | 44.51 | — | — | — |
| `C-cust` · `NEURAL-CAUSAL-TCN-V1` | 1301 | 0.000003 | 35.44 | 0.9229 | 0.892–0.949 | 320 | 19 | 0.944 | 0.909 | 0.926 | **69.31** | 44/44 | 5.00 | 832.66 / 927.95 / 958.76 | 229.38 | 2,997.8 |
| `C->D xfer` · `NEURAL-CAUSAL-TCN-V1` | 1301 | 0.000003 | C fixed | 0.9398 | 0.919–0.957 | 844 | 72 | 0.921 | 0.925 | 0.923 | **104.16** | 95/96 | 5.00 | — | — | — |
| `C-cust` · `NEURAL-CAUSAL-TCN-V1`† | 1302 | 0.000001 | 46.13 | 0.9423 | 0.906–0.966 | 339 | 52 | 0.867 | 0.963 | 0.913 | **79.94** | 44/44 | 5.00 | 884.61 / 1,074.44 / 1,145.07 | 237.33 | 3,012.9 |
| `C->D xfer` · `NEURAL-CAUSAL-TCN-V1`† | 1302 | 0.000001 | C fixed | 0.9421 | 0.919–0.959 | 883 | 169 | 0.839 | 0.968 | 0.899 | **119.63** | 96/96 | 5.00 | — | — | — |
| `C-cust` · `NEURAL-CAUSAL-TCN-V1` | 1303 | 0.000001 | 28.67 | 0.8458 | 0.801–0.882 | 305 | 34 | 0.900 | 0.866 | 0.883 | **69.31** | 44/44 | 6.57 | 832.08 / 907.27 / 956.16 | 227.83 | 3,021.1 |
| `C->D xfer` · `NEURAL-CAUSAL-TCN-V1` | 1303 | 0.000001 | C fixed | 0.8999 | 0.870–0.925 | 831 | 83 | 0.909 | 0.911 | 0.910 | **103.93** | 95/96 | 8.07 | — | — | — |
| `C-reg` · `BASE-RULE-TRAVEL-V1`† | — | 0.400000 | 15.70 | 0.5626 | 0.497–0.635 | 53 | 4 | 0.930 | 0.414 | 0.573 | 27.68 | 16/16 | 5.00 | 1.12 / 1.65 / 2.26 | 0.01 | 991.0 |
| `C-reg` · `BASE-STAT-ROBUST-MAD-V1`† | — | 0.569851 | 10.05 | 0.6881 | 0.629–0.745 | 46 | 0 | 1.000 | 0.359 | 0.529 | 22.34 | 16/16 | 5.00 | 8.23 / 9.69 / 15.71 | 0.08 | 991.0 |
| `C-reg` · `BASE-TAB-LOGREG-V1`† | — | 0.617325 | 13.19 | 0.2225 | 0.167–0.275 | 16 | 5 | 0.762 | 0.125 | 0.215 | 10.20 | 16/16 | 5.00 | 14.97 / 18.62 / 41.13 | 7.93 | 991.0 |
| `C-reg` · `NEURAL-LSTM-AE-V1`† | 1301 | 0.455803 | 39.57 | 0.3643 | 0.289–0.489 | 99 | 208 | 0.322 | 0.773 | 0.455 | **149.10** | 16/16 | 29.75 | 536.06 / 695.91 / 811.27 | 32.55 | 2,439.5 |
| `C-reg` · `NEURAL-LSTM-AE-V1` | 1302 | 0.449563 | 49.62 | 0.3555 | 0.294–0.508 | 105 | 247 | 0.298 | 0.820 | 0.438 | **170.96** | 16/16 | 23.69 | 563.47 / 692.75 / 786.10 | 32.06 | 2,503.1 |
| `C-reg` · `NEURAL-LSTM-AE-V1` | 1303 | 0.465547 | 47.74 | 0.4278 | 0.321–0.598 | 104 | 215 | 0.326 | 0.812 | 0.465 | **154.93** | 16/16 | 25.06 | 315.49 / 397.00 / 533.31 | 19.40 | 2,510.3 |
| `C-reg` · `NEURAL-CAUSAL-TCN-V1`† | 1301 | 0.000015 | 48.99 | 0.7232 | 0.604–0.805 | 89 | 52 | 0.631 | 0.695 | 0.662 | **68.48** | 16/16 | 5.00 | 850.89 / 1,065.67 / 1,158.59 | 95.07 | 2,503.1 |
| `C-reg` · `NEURAL-CAUSAL-TCN-V1` | 1302 | 0.000257 | 11.93 | 0.7867 | 0.727–0.851 | 40 | 1 | 0.976 | 0.312 | 0.473 | 19.91 | 12/16 | 10.75 | 857.64 / 1,007.34 / 1,123.84 | 100.77 | 2,510.3 |
| `C-reg` · `NEURAL-CAUSAL-TCN-V1` | 1303 | 0.000010 | 49.62 | 0.9025 | 0.824–0.952 | 110 | 36 | 0.753 | 0.859 | 0.803 | **70.91** | 16/16 | 5.00 | 432.68 / 464.22 / 502.03 | 52.94 | 2,511.2 |
| `D-cust` · `BASE-RULE-TRAVEL-V1`† | — | 0.400000 | 16.92 | 0.5649 | 0.519–0.611 | 130 | 15 | 0.897 | 0.396 | 0.550 | 29.99 | 41/41 | 6.68 | 0.79 / 1.10 / 1.43 | 0.01 | 1,010.6 |
| `D-cust` · `BASE-STAT-ROBUST-MAD-V1`† | — | 0.524250 | 48.92 | 0.8241 | 0.766–0.870 | 268 | 117 | 0.696 | 0.817 | 0.752 | **79.63** | 41/41 | 6.68 | 4.05 / 4.75 / 7.51 | 0.10 | 1,010.6 |
| `D-cust` · `BASE-TAB-LOGREG-V1`† | — | 0.629320 | 10.84 | 0.2244 | 0.183–0.277 | 40 | 8 | 0.833 | 0.122 | 0.213 | 9.93 | 40/41 | 5.00 | 6.95 / 7.91 / 13.75 | 9.73 | 1,010.6 |
| `D-cust` · `NEURAL-LSTM-AE-V1` | 1301 | 0.470008 | 46.80 | 0.3640 | 0.269–0.462 | 226 | 521 | 0.303 | 0.689 | 0.420 | **154.50** | 41/41 | 40.56 | 297.70 / 359.78 / 410.82 | 43.42 | 2,134.0 |
| `D-cust` · `NEURAL-LSTM-AE-V1`† | 1302 | 0.473350 | 49.97 | 0.3816 | 0.301–0.481 | 244 | 543 | 0.310 | 0.744 | 0.438 | **162.77** | 41/41 | 31.17 | 291.60 / 345.85 / 398.18 | 43.25 | 2,266.4 |
| `D-cust` · `NEURAL-LSTM-AE-V1` | 1303 | 0.471749 | 49.97 | 0.3958 | 0.327–0.505 | 241 | 513 | 0.320 | 0.735 | 0.445 | **155.95** | 41/41 | 31.71 | 286.90 / 323.75 / 362.96 | 42.75 | 2,274.1 |
| `D-cust` · `NEURAL-CAUSAL-TCN-V1` | 1301 | 0.000001 | 6.87 | 0.3051 | 0.257–0.352 | 85 | 1 | 0.988 | 0.259 | 0.411 | 17.79 | 35/41 | 29.60 | 399.66 / 442.17 / 458.45 | 125.21 | 2,266.4 |
| `D-cust` · `NEURAL-CAUSAL-TCN-V1`† | 1302 | 0.000001 | 23.53 | 0.8138 | 0.751–0.872 | 267 | 17 | 0.940 | 0.814 | 0.873 | **58.74** | 41/41 | 10.05 | 422.48 / 475.90 / 494.55 | 126.23 | 2,274.1 |
| `D-cust` · `NEURAL-CAUSAL-TCN-V1` | 1303 | 0.000001 | 29.88 | 0.8644 | 0.808–0.913 | 284 | 20 | 0.934 | 0.866 | 0.899 | **62.87** | 41/41 | 12.22 | 437.23 / 483.07 / 540.44 | 125.59 | 2,277.2 |

**Alert-budget drift diagnosis (preserved openly):** Under `bench-1.1`, `alerts_per_1000_benign = 1000 * (TP + FP) / benign_events` counts **total alerts** (true positives plus false positives) per 1,000 benign events. In `P16-CONF-V1a`, test positive density is `352 / 4,891 = 71.97` per 1,000 benign (`C-customer`), `128 / 2,059 = 62.17` (`C-region`), `328 / 4,835 = 67.84` (`D-customer`), and `912 / 8,794 = 103.71` (`C->D transfer`), compared to `35.44`–`42.31` on validation. Consequently, any high-recall detector (`NEURAL-CAUSAL-TCN-V1` at `91%–97%` event recall, or `BASE-STAT-ROBUST-MAD-V1` on `D-customer` at `81.7%` recall) mathematically emits `> 50` total alerts per 1,000 benign events on higher-prevalence test/transfer windows even when false-positive rates are low (`FP = 17`–`52` on `C-test`/`D-test`). In addition, `NEURAL-CAUSAL-TCN-V1` exhibited severe logit overfitting (training BCE `< 1.3e-4` vs validation BCE `5.75–15.41`), forcing validation thresholds down to `1e-6` and causing seed instability (`D-customer` seed `1301` dropped to `AP = 0.3051`, `35/41` episodes). By contrast, `NEURAL-LSTM-AE-V1` breached the budget through genuine false-positive flooding (`FP = 460–1,072`, workload `138.6–177.1/1k`, precision `0.287–0.353`).

### Reserved subject holdouts and unseen `PAIR-08` scenario holdout (representatives)

| Fold · Model | Reserved AP | Reserved TP / FP | Reserved Ep | Unseen `PAIR-08` AP | Unseen TP / FP | Unseen Ep | Unseen Mean TTD (s) |
|---|---:|---:|---:|---:|---:|---:|---:|
| `C-cust` · `BASE-RULE-TRAVEL-V1` | 0.2754 | 147 / 195 | 94/94 | 0.9234 | 158 / 0 | 48/48 | 5.00 |
| `C-cust` · `BASE-STAT-ROBUST-MAD-V1` | 0.3926 | 70 / 5 | 49/94 | 1.0000 | 144 / 0 | 48/48 | 5.00 |
| `C-cust` · `BASE-TAB-LOGREG-V1` | 0.2059 | 124 / 163 | 68/94 | 0.9737 | 144 / 0 | 48/48 | 5.00 |
| `C-cust` · `NEURAL-LSTM-AE-V1` | 0.0981 | 115 / 790 | 43/94 | 0.5725 | 136 / 192 | 41/48 | 42.37 |
| `C-cust` · `NEURAL-CAUSAL-TCN-V1` | 0.7932 | 399 / 132 | 93/94 | 1.0000 | 528 / 0 | 48/48 | 5.00 |
| `C-reg` · `BASE-RULE-TRAVEL-V1` | 0.2983 | 455 / 594 | 231/233 | 0.9234 | 158 / 0 | 48/48 | 5.00 |
| `C-reg` · `BASE-STAT-ROBUST-MAD-V1` | 0.4262 | 224 / 9 | 110/233 | 1.0000 | 144 / 0 | 48/48 | 5.00 |
| `C-reg` · `BASE-TAB-LOGREG-V1` | 0.2205 | 376 / 492 | 170/233 | 0.9974 | 144 / 0 | 48/48 | 5.00 |
| `C-reg` · `NEURAL-LSTM-AE-V1` | 0.1168 | 472 / 2,912 | 138/233 | 0.4362 | 144 / 288 | 41/48 | 55.15 |
| `C-reg` · `NEURAL-CAUSAL-TCN-V1` | 0.7041 | 1,043 / 950 | 215/233 | 0.9977 | 507 / 0 | 48/48 | 5.00 |
| `D-cust` · `BASE-RULE-TRAVEL-V1` | 0.3043 | 156 / 179 | 91/91 | 0.9234 | 159 / 0 | 48/48 | 5.00 |
| `D-cust` · `BASE-STAT-ROBUST-MAD-V1` | 0.4402 | 377 / 467 | 91/91 | 1.0000 | 520 / 0 | 48/48 | 5.00 |
| `D-cust` · `BASE-TAB-LOGREG-V1` | 0.2247 | 139 / 173 | 70/91 | 0.9895 | 144 / 0 | 48/48 | 5.00 |
| `D-cust` · `NEURAL-LSTM-AE-V1` | 0.1065 | 141 / 1,010 | 49/91 | 0.4935 | 148 / 192 | 38/48 | 34.58 |
| `D-cust` · `NEURAL-CAUSAL-TCN-V1` | 0.7610 | 368 / 70 | 89/91 | 0.9745 | 496 / 0 | 48/48 | 5.00 |

### Per-incident-family episode detection (pooled secondary evaluation, representatives)

Columns represent `identity_compromise`, `suspicious_session`, `new_beneficiary_fraud`, `inconsistent_device_observations`, `unusual_transfer_activity`, and unseen `coordinated_accounts` (`PAIR-08`).

| Fold · Model | Identity | Session | Payee | Device | Amount | Unseen Group |
|---|---:|---:|---:|---:|---:|---:|
| `C-cust` · `BASE-RULE-TRAVEL-V1` | 34/34 | 28/28 | 119/119 | 25/25 | 96/96 | 48/48 |
| `C-cust` · `BASE-STAT-ROBUST-MAD-V1` | 3/34 | 14/28 | 112/119 | 1/25 | 96/96 | 48/48 |
| `C-cust` · `BASE-TAB-LOGREG-V1` | 22/34 | 14/28 | 119/119 | 13/25 | 96/96 | 48/48 |
| `C-cust` · `NEURAL-LSTM-AE-V1` | 17/34 | 6/28 | 102/119 | 9/25 | 89/96 | 41/48 |
| `C-cust` · `NEURAL-CAUSAL-TCN-V1` | 34/34 | 27/28 | 119/119 | 25/25 | 96/96 | 48/48 |
| `C-reg` · `BASE-RULE-TRAVEL-V1` | 94/94 | 59/61 | 157/159 | 63/63 | 96/96 | 48/48 |
| `C-reg` · `BASE-STAT-ROBUST-MAD-V1` | 2/94 | 30/61 | 126/159 | 2/63 | 96/96 | 48/48 |
| `C-reg` · `BASE-TAB-LOGREG-V1` | 62/94 | 30/61 | 157/159 | 31/63 | 96/96 | 48/48 |
| `C-reg` · `NEURAL-LSTM-AE-V1` | 52/94 | 22/61 | 133/159 | 23/63 | 89/96 | 41/48 |
| `C-reg` · `NEURAL-CAUSAL-TCN-V1` | 94/94 | 43/61 | 159/159 | 63/63 | 96/96 | 48/48 |
| `D-cust` · `BASE-RULE-TRAVEL-V1` | 35/35 | 21/21 | 116/116 | 23/23 | 96/96 | 48/48 |
| `D-cust` · `BASE-STAT-ROBUST-MAD-V1` | 35/35 | 21/21 | 116/116 | 23/23 | 96/96 | 48/48 |
| `D-cust` · `BASE-TAB-LOGREG-V1` | 27/35 | 8/21 | 115/116 | 15/23 | 95/96 | 48/48 |
| `D-cust` · `NEURAL-LSTM-AE-V1` | 21/35 | 10/21 | 104/116 | 9/23 | 86/96 | 38/48 |
| `D-cust` · `NEURAL-CAUSAL-TCN-V1` | 35/35 | 19/21 | 114/116 | 23/23 | 96/96 | 48/48 |

### Subgroup false-challenge rates, denominators, 95% CIs and coverage (`C-customer` & `C->D transfer`, representatives)

Coverage is `1.000` across every supported subgroup and `0.000` on `valid_travel_without_fraud` (`0` eligible benign events — unsupported, cannot establish a zero error rate). `familiar_device_compromise` contains only positive incident events (`135` in `non_train_eval`, `0` in `transfer`) and therefore reports positive recall rather than FCR (`BASE-RULE-TRAVEL-V1`: `25.2%`; `BASE-STAT-ROBUST-MAD-V1`: `0.7%`; `BASE-TAB-LOGREG-V1`: `0.7%`; `NEURAL-LSTM-AE-V1`: `14.1%`; `NEURAL-CAUSAL-TCN-V1`: `53.3%`).

| Model | Slice | Established VPN (`leg=1,863 / 859`) | Mobile network (`leg=5,304 / 2,755`) | Observed legit travel (`leg=1,062 / 651`) | Missing GPS (`leg=14,295 / 7,371`) | Cold start (`leg=799 / 4`) | New beneficiary (`leg=1,968 / 894`) | Valid travel lookalike (`leg=0 / 0`) |
|---|---|---|---|---|---|---|---|---|
| `BASE-RULE-TRAVEL-V1` | `non_train_eval` | 0/1,863 · 0.00% [0.00, 0.00] | 53/5,304 · 1.00% [0.76, 1.31] | 0/1,062 · 0.00% [0.00, 0.00] | 211/14,295 · 1.48% [1.30, 1.64] | 0/799 · 0.00% [0.00, 0.00] | 132/1,968 · 6.71% [5.90, 7.71] | Unsupported (0) |
| `BASE-RULE-TRAVEL-V1` | `C->D transfer` | 0/859 · 0.00% [0.00, 0.00] | 8/2,755 · 0.29% [0.11, 0.49] | 0/651 · 0.00% [0.00, 0.00] | 17/7,371 · 0.23% [0.12, 0.37] | 0/4 · 0.00% (small n) | 13/894 · 1.45% [0.67, 2.45] | Unsupported (0) |
| `BASE-STAT-ROBUST-MAD-V1` | `non_train_eval` | 0/1,863 · 0.00% [0.00, 0.00] | 2/5,304 · 0.04% [0.00, 0.10] | 0/1,062 · 0.00% [0.00, 0.00] | 3/14,295 · 0.02% [0.00, 0.05] | 0/799 · 0.00% [0.00, 0.00] | 0/1,968 · 0.00% [0.00, 0.00] | Unsupported (0) |
| `BASE-STAT-ROBUST-MAD-V1` | `C->D transfer` | 0/859 · 0.00% [0.00, 0.00] | 2/2,755 · 0.07% [0.00, 0.23] | 0/651 · 0.00% [0.00, 0.00] | 2/7,371 · 0.03% [0.00, 0.11] | 0/4 · 0.00% (small n) | 0/894 · 0.00% [0.00, 0.00] | Unsupported (0) |
| `BASE-TAB-LOGREG-V1` | `non_train_eval` | 33/1,863 · 1.77% [0.53, 3.17] | 27/5,304 · 0.51% [0.29, 0.78] | 1/1,062 · 0.09% [0.00, 0.32] | 161/14,295 · 1.13% [0.87, 1.47] | 0/799 · 0.00% [0.00, 0.00] | 4/1,968 · 0.20% [0.00, 0.49] | Unsupported (0) |
| `BASE-TAB-LOGREG-V1` | `C->D transfer` | 0/859 · 0.00% [0.00, 0.00] | 4/2,755 · 0.15% [0.00, 0.37] | 0/651 · 0.00% [0.00, 0.00] | 8/7,371 · 0.11% [0.03, 0.21] | 0/4 · 0.00% (small n) | 0/894 · 0.00% [0.00, 0.00] | Unsupported (0) |
| `NEURAL-LSTM-AE-V1` | `non_train_eval` | **353/1,863 · 18.95%** [15.33, 22.48] | **344/5,304 · 6.49%** [4.94, 8.08] | **69/1,062 · 6.50%** [4.30, 8.74] | 1,199/14,295 · 8.39% [6.69, 10.08] | 96/799 · 12.02% [9.89, 13.95] | 125/1,968 · 6.35% [4.53, 8.40] | Unsupported (0) |
| `NEURAL-LSTM-AE-V1` | `C->D transfer` | **86/859 · 10.01%** [6.60, 13.69] | **255/2,755 · 9.26%** [6.96, 11.71] | **55/651 · 8.45%** [5.83, 11.41] | 672/7,371 · 9.12% [7.16, 10.79] | 0/4 · 0.00% (small n) | 85/894 · 9.51% [6.83, 12.51] | Unsupported (0) |
| `NEURAL-CAUSAL-TCN-V1` | `non_train_eval` | 22/1,863 · 1.18% [0.62, 1.86] | 71/5,304 · 1.34% [0.92, 1.88] | 6/1,062 · 0.56% [0.10, 1.35] | 144/14,295 · 1.01% [0.80, 1.20] | 0/799 · 0.00% [0.00, 0.00] | 2/1,968 · 0.10% [0.00, 0.25] | Unsupported (0) |
| `NEURAL-CAUSAL-TCN-V1` | `C->D transfer` | 15/859 · 1.75% [0.92, 2.85] | 46/2,755 · 1.67% [1.08, 2.47] | 4/651 · 0.61% [0.00, 1.41] | 148/7,371 · 2.01% [1.42, 2.54] | 0/4 · 0.00% (small n) | 6/894 · 0.67% [0.22, 1.37] | Unsupported (0) |

### Probability calibration and score-semantics audit (`C-customer` calibration split `n=3,078`, `pos=175`, `neg=2,903`)

| Model | Score semantics | Probability-interpretable? | Calibrator ID | Test Brier (raw → cal) | Test 10-bin ECE (raw → cal) | Transfer Brier (raw → cal) | Transfer 10-bin ECE (raw → cal) | G5 Calibration Outcome |
|---|---|---|---|---:|---:|---:|---:|---|
| `BASE-RULE-TRAVEL-V1` | `rule_severity` | No (bounded rule severity) | None | N/A | N/A | N/A | N/A | PASS (accurately labelled non-probability) |
| `BASE-STAT-ROBUST-MAD-V1` | `unsupervised_anomaly` | No (bounded anomaly score) | None | N/A | N/A | N/A | N/A | PASS (accurately labelled non-probability) |
| `BASE-TAB-LOGREG-V1` | `uncalibrated_probability` | Uncalibrated (Platt degraded Brier) | `CAL-TAB-LOGREG-PLATT-V1` (`a=0.0000`, `b=-2.8060`) | 0.060539 → **0.062733** | 0.058724 → 0.010138 | 0.074660 → **0.086500** | 0.078252 → 0.036963 | **FAIL** (degenerate flat Platt fit degraded Brier on test and transfer; remains `uncalibrated_probability`) |
| `NEURAL-LSTM-AE-V1` | `unsupervised_anomaly` | No (reconstruction anomaly) | None | N/A | N/A | N/A | N/A | PASS (accurately labelled non-probability) |
| `NEURAL-CAUSAL-TCN-V1` | `calibrated_probability` (with Platt) / raw `uncalibrated_probability` | Only via `CAL-CAUSAL-TCN-PLATT-V1` | `CAL-CAUSAL-TCN-PLATT-V1` (`a=3.1893`, `b=39.8827`) | 0.051718 → **0.010744** | 0.054323 → **0.017190** | 0.050432 → **0.016187** | 0.054023 → **0.019669** | PASS (Platt scaling cut test/transfer ECE by 68%/64% and Brier by 79%/68%; `cal_thr=0.01508`) |

## Focused location-uncertainty experiment (`NEURAL-CAUSAL-TCN-V1`)

### Pre-fit model justification and indirect leakage audit

- **Host model selected before fitting:** `NEURAL-CAUSAL-TCN-V1` (`CausalTcnClassifier`). It is the only existing trainable supervised sequence model consuming all four modalities (temporal cadence, device enrollment/change, financial behavior, and observed geography + explicit confidence, precision, availability, missingness, and proxy masks) while supporting strict causal future-perturbation invariance tests. (`BASE-TAB-LOGREG-V1` omits physical confidence/precision and temporal windows; `NEURAL-LSTM-AE-V1` is unsupervised reconstruction with weak discrimination.)
- **Automated channel leakage audit (`all_passed = True`):**
  - `variant_a_geo_max_diff = 0.0` (perturbing all geographic/uncertainty channels produces identically `0.0` change in Variant A's 43-dim input).
  - `variant_b_uncertainty_max_diff = 0.0` (perturbing confidence, precision, availability, proxy, and geo missingness masks produces identically `0.0` change in Variant B's 46-dim input).
  - `variant_d1_device_max_diff = 0.0`, `variant_d2_financial_max_diff = 0.0`, `variant_c_responds_to_uncertainty = True`.
  - **Explicitly documented structural couplings (preserved openly):** (1) `feat-1.0` computes `implied_min_physical_speed_mps` strictly from consecutive same-device `physical.estimate` records with `confidence >= 0.80` and explicit precision subtraction (`ADR-13` / `T04` non-fabrication guard; network endpoints are never treated as proof of physical presence), so Variant B inherits that upstream safety rule while dropping all explicit confidence/precision/availability/proxy/missingness channels; (2) Variant D1 drops device channels without recomputing upstream same-device physical-speed pairing; (3) event-rate/inter-event gap features summarize the full observable timeline across modalities; (4) `seq-1.0` collapses `proxy_signal_code='unknown'` with `'none'` (`value=0.0`, `mask=1.0`), merges `'possible'`/`'confirmed'`, and omits categorical `location_source_kind` and `physical_speed_suppression_reason` (richer source-kind encoders remain deferred to Phase 15).

### Ablation performance across all 5 variants × 3 seeds (`C-customer` & `C->D transfer`, identical splits)

Target validation episode recall for matched-recall comparisons was frozen on validation at `32/34 = 0.941176` (Variant C representative seed `1302`'s validation episode recall at the frozen budget). Every one of the 15 runs verified exact causal future-event perturbation invariance (`causal_perturbation_max_diff = 0.00e+00 <= 1e-5`) and detected `48/48` unseen `PAIR-08` episodes.

| Variant (`model_id`) | Dims / Params | Seed | Budget Val W | Budget Test AP / Rec / W | Budget Xfer AP / Rec / W | Unseen `PAIR-08` AP / Ep / Head PR-AUC | Matched-Recall Val Gap (`thr`) | Matched-Recall `non_train` EpR / EvR / W | Matched-Recall `xfer` EpR / EvR / W |
|---|---|---:|---:|---|---|---|---:|---|---|
| `A_NO_GEO` (`ABL-TCN-NO-GEO-V1`) | 43 / 28,125 | 1301 | 22.93 | 0.8982 / 0.895 / **66.0** | 0.9316 / 0.929 / **99.6** | 0.9932 / 48/48 / 0.3715 | 0.0000 (`5.80e-05`) | 0.949 / 0.708 / **52.00** | 1.000 / 0.791 / **83.01** |
| `A_NO_GEO`† | 43 / 28,125 | 1302 | 32.84 | 0.8904 / 0.869 / **71.4** | 0.9240 / 0.901 / **107.8** | 1.0000 / 48/48 / 0.9424 | 0.0000 (`6.80e-05`) | 0.905 / 0.817 / **65.99** | 0.990 / 0.872 / **101.89** |
| `A_NO_GEO` | 43 / 28,125 | 1303 | 24.76 | 0.8817 / 0.903 / **69.1** | 0.8608 / 0.878 / **98.0** | 0.9141 / 48/48 / 0.9924 | 0.0000 (`3.43e-03`) | 0.835 / 0.340 / 25.91 | 1.000 / 0.340 / 36.27 |
| `B_OBS_GEO_ONLY`† (`ABL-TCN-OBS-GEO-ONLY-V1`) | 46 / 28,515 | 1301 | 39.87 | 0.9416 / 0.906 / **77.1** | 0.9456 / 0.933 / **120.7** | 1.0000 / 48/48 / 1.0000 | **+0.0588 (`0.00e+00`)** | 1.000 / 1.000 / **1,071.83** | 1.000 / 1.000 / **1,103.71** |
| `B_OBS_GEO_ONLY` | 46 / 28,515 | 1302 | 47.43 | 0.9574 / 0.983 / **84.2** | 0.9564 / 0.970 / **119.7** | 1.0000 / 48/48 / 0.9998 | 0.0000 (`4.96e-03`) | 0.949 / 0.892 / **70.89** | 0.990 / 0.940 / **111.44** |
| `B_OBS_GEO_ONLY` | 46 / 28,515 | 1303 | 26.58 | 0.8255 / 0.830 / **65.0** | 0.8893 / 0.902 / **109.4** | 0.9976 / 48/48 / 0.9990 | **+0.0588 (`0.00e+00`)** | 1.000 / 1.000 / **1,071.83** | 1.000 / 1.000 / **1,103.71** |
| `C_GEO_UNCERT` (`ABL-TCN-GEO-UNCERT-V1`) | 59 / 30,205 | 1301 | 35.44 | 0.9229 / 0.909 / **69.3** | 0.9398 / 0.925 / **104.2** | 0.9984 / 48/48 / 0.6344 | 0.0000 (`1.00e-06`) | 1.000 / 0.910 / **74.02** | 1.000 / 0.947 / **112.01** |
| `C_GEO_UNCERT`† | 59 / 30,205 | 1302 | 46.13 | 0.9423 / 0.963 / **79.9** | 0.9421 / 0.968 / **119.6** | 1.0000 / 48/48 / 0.3715 | 0.0000 (`1.00e-06`) | 0.994 / 0.924 / **77.20** | 1.000 / 0.968 / **119.63** |
| `C_GEO_UNCERT` | 59 / 30,205 | 1303 | 28.67 | 0.8458 / 0.866 / **69.3** | 0.8999 / 0.911 / **103.9** | 0.9984 / 48/48 / 0.3715 | **+0.0588 (`0.00e+00`)** | 1.000 / 1.000 / **1,071.83** | 1.000 / 1.000 / **1,103.71** |
| `D1_NO_DEVICE`† (`ABL-TCN-NO-DEVICE-V1`) | 51 / 29,165 | 1301 | 18.24 | 0.5882 / 0.577 / 45.0 | 0.6761 / 0.663 / **73.8** | 0.8788 / 48/48 / 0.9306 | **+0.0588 (`0.00e+00`)** | 1.000 / 1.000 / **1,071.83** | 1.000 / 1.000 / **1,103.71** |
| `D1_NO_DEVICE` | 51 / 29,165 | 1302 | 45.09 | 0.7150 / 0.625 / **60.3** | 0.8178 / 0.720 / **89.8** | 0.9801 / 48/48 / 0.5172 | +0.0294 (`5.00e-06`) | 0.987 / 0.832 / **88.12** | 1.000 / 0.843 / **118.03** |
| `D1_NO_DEVICE` | 51 / 29,165 | 1303 | 43.26 | 0.6768 / 0.690 / **61.3** | 0.7438 / 0.751 / **91.8** | 0.9354 / 48/48 / 0.3887 | **+0.0588 (`0.00e+00`)** | 1.000 / 1.000 / **1,071.83** | 1.000 / 1.000 / **1,103.71** |
| `D2_NO_FINANCIAL` (`ABL-TCN-NO-FINANCIAL-V1`) | 45 / 28,385 | 1301 | 20.07 | 0.5417 / 0.523 / 39.5 | 0.6524 / 0.654 / **74.1** | 0.8446 / 48/48 / 0.8215 | 0.0000 (`1.14e-03`) | 0.842 / 0.247 / 18.77 | 0.990 / 0.234 / 25.70 |
| `D2_NO_FINANCIAL` | 45 / 28,385 | 1302 | 31.27 | 0.9531 / 0.835 / **62.8** | 0.9323 / 0.880 / **101.4** | 1.0000 / 48/48 / 0.9014 | 0.0000 (`2.00e-06`) | 0.968 / 0.930 / **79.45** | 1.000 / 0.966 / **124.06** |
| `D2_NO_FINANCIAL`† | 45 / 28,385 | 1303 | 41.70 | 0.8773 / 0.884 / **72.8** | 0.8762 / 0.906 / **112.8** | 0.9992 / 48/48 / 0.8240 | 0.0000 (`1.21e-04`) | 0.905 / 0.795 / **63.04** | 0.990 / 0.824 / **97.11** |

### Subgroup false-challenge comparison across Variants A–D2 (representatives, frozen budget & validation-matched recall)

Coverage = `1.0` on every supported subgroup below; `valid_travel_without_fraud` (`leg = 0`) is unsupported (`coverage = 0.0`) across all variants.

| Variant (rep seed) | Operating point · Slice | Established VPN (`leg=1,863 / 859`) | Mobile network (`leg=5,304 / 2,755`) | Observed legit travel (`leg=1,062 / 651`) | Missing GPS (`leg=14,295 / 7,371`) | Cold start (`leg=799 / 4`) |
|---|---|---|---|---|---|---|
| `A_NO_GEO` (1302) | Budget · `non_train` | 13/1,863 · 0.70% [0.30, 1.15] | 44/5,304 · 0.83% [0.53, 1.15] | 1/1,062 · 0.09% [0.00, 0.31] | 147/14,295 · 1.03% [0.82, 1.27] | 0/799 · 0.00% [0.00, 0.00] |
| `A_NO_GEO` (1302) | Budget · `transfer` | 17/859 · 1.98% [0.94, 3.49] | 23/2,755 · 0.83% [0.41, 1.32] | 5/651 · 0.77% [0.15, 1.67] | 119/7,371 · 1.61% [1.23, 2.08] | 0/4 · 0.00% (small n) |
| `A_NO_GEO` (1302) | Matched (`gap=0`) · `non_train` | 10/1,863 · 0.54% [0.25, 0.90] | 32/5,304 · 0.60% [0.39, 0.87] | 0/1,062 · 0.00% [0.00, 0.00] | 115/14,295 · 0.80% [0.62, 1.02] | 0/799 · 0.00% [0.00, 0.00] |
| `A_NO_GEO` (1302) | Matched · `transfer` | 12/859 · 1.40% [0.50, 2.32] | 20/2,755 · 0.73% [0.29, 1.21] | 4/651 · 0.61% [0.00, 1.55] | 96/7,371 · 1.30% [0.94, 1.66] | 0/4 · 0.00% (small n) |
| `B_OBS_GEO_ONLY` (1301) | Budget · `non_train` | 11/1,863 · 0.59% [0.22, 1.06] | 54/5,304 · 1.02% [0.66, 1.51] | 6/1,062 · 0.56% [0.22, 0.96] | 196/14,295 · 1.37% [1.08, 1.63] | 0/799 · 0.00% [0.00, 0.00] |
| `B_OBS_GEO_ONLY` (1301) | Budget · `transfer` | 8/859 · 0.93% [0.34, 1.78] | 42/2,755 · 1.52% [0.90, 2.17] | 7/651 · 1.08% [0.31, 2.02] | 190/7,371 · 2.58% [2.03, 3.21] | 0/4 · 0.00% (small n) |
| `B_OBS_GEO_ONLY` (1301) | Matched (**`gap=+0.059`, `thr=0.0` — quantization confound `H-02`**) · `non_train` | **1,863/1,863 · 100.0%** (collapsed) | **5,304/5,304 · 100.0%** | **1,062/1,062 · 100.0%** | **14,295/14,295 · 100.0%** | **799/799 · 100.0%** |
| `C_GEO_UNCERT` (1302) | Budget · `non_train` | 22/1,863 · 1.18% [0.54, 1.91] | 71/5,304 · 1.34% [0.87, 1.81] | 6/1,062 · 0.56% [0.10, 1.21] | 144/14,295 · 1.01% [0.79, 1.18] | 0/799 · 0.00% [0.00, 0.00] |
| `C_GEO_UNCERT` (1302) | Budget · `transfer` | 15/859 · 1.75% [0.77, 2.75] | 46/2,755 · 1.67% [1.06, 2.44] | 4/651 · 0.61% [0.00, 1.40] | 148/7,371 · 2.01% [1.53, 2.55] | 0/4 · 0.00% (small n) |
| `C_GEO_UNCERT` (1302) | Matched (`gap=0`, `thr=1e-6`) · `non_train` | 22/1,863 · 1.18% [0.59, 1.86] | 71/5,304 · 1.34% [0.90, 1.79] | 6/1,062 · 0.56% [0.09, 1.40] | 144/14,295 · 1.01% [0.82, 1.24] | 0/799 · 0.00% [0.00, 0.00] |
| `C_GEO_UNCERT` (1302) | Matched · `transfer` | 15/859 · 1.75% [0.72, 2.71] | 46/2,755 · 1.67% [1.05, 2.48] | 4/651 · 0.61% [0.00, 1.61] | 148/7,371 · 2.01% [1.47, 2.49] | 0/4 · 0.00% (small n) |
| `D1_NO_DEVICE` (1301) | Budget · `non_train` | 11/1,863 · 0.59% [0.20, 1.14] | 12/5,304 · 0.23% [0.08, 0.39] | 3/1,062 · 0.28% [0.00, 0.56] | 84/14,295 · 0.59% [0.45, 0.75] | 0/799 · 0.00% [0.00, 0.00] |
| `D1_NO_DEVICE` (1301) | Budget · `transfer` | 1/859 · 0.12% [0.00, 0.37] | 6/2,755 · 0.22% [0.04, 0.50] | 0/651 · 0.00% [0.00, 0.00] | 42/7,371 · 0.57% [0.32, 0.83] | 0/4 · 0.00% (small n) |
| `D2_NO_FINANCIAL` (1303) | Budget · `non_train` | 15/1,863 · 0.81% [0.36, 1.37] | 39/5,304 · 0.74% [0.42, 1.05] | 1/1,062 · 0.09% [0.00, 0.31] | 160/14,295 · 1.12% [0.89, 1.35] | 0/799 · 0.00% [0.00, 0.00] |
| `D2_NO_FINANCIAL` (1303) | Budget · `transfer` | 18/859 · 2.10% [1.07, 3.39] | 35/2,755 · 1.27% [0.76, 1.80] | 4/651 · 0.61% [0.00, 1.36] | 158/7,371 · 2.14% [1.66, 2.56] | 0/4 · 0.00% (small n) |

### Key empirical findings of the location-uncertainty experiment (honest negative & nuanced results)

1. **No uniform false-challenge reduction from Variant C over Variant B at the frozen budget on `NEURAL-CAUSAL-TCN-V1`:** At the frozen validation budget, `C_GEO_UNCERT` lowered `missing_gps` FCR compared to `B_OBS_GEO_ONLY` (`1.01%` vs `1.37%` on `non_train_eval`; `2.01%` vs `2.58%` on `transfer`) and lowered `observed_legitimate_travel` FCR on `transfer` (`0.61%` vs `1.08%`), while achieving higher positive recall (`96.3%` vs `90.6%` on `C-test`; `96.8%` vs `93.3%` on `transfer`). However, on `established_vpn_users` (`1.18%` vs `0.59%` on `non_train_eval`; `1.75%` vs `0.93%` on `transfer`) and `mobile_network_users` (`1.34%` vs `1.02%`; `1.67%` vs `1.52%`), Variant C had **slightly higher point-estimate FCR with overlapping 95% CIs**. Because `seq-1.0` already protects Variant B via upstream `ADR-13` physical-speed suppression and collapses `proxy_signal_code='unknown'` with `'none'`, adding the current 13 `seq-1.0` uncertainty channels to `CausalTcnClassifier` did **not** uniformly beat Variant B on VPN or mobile-network FCR at the frozen budget.
2. **Matched-recall Variant B vs Variant C comparison is inconclusive due to 6-decimal probability quantization (`H-02`):** Independent technical review discovered that `_score_tcn_batch` and `_score_variant_tcn` apply `round(float(v), 6)` to overfit TCN sigmoid outputs (`val BCE = 6.16`). On `NEURAL-CAUSAL-TCN-V1` seed `1302`, zero raw validation positives actually equalled `0.0` (`pos_exact0 = 0`, `min_pos_raw = 2.91e-11`), yet 6-decimal rounding truncated `31/136` (`22.8%`) validation positives and `3,765/3,837` (`98.1%`) validation negatives to exact `0.000000` (lowering validation AP `0.6758 -> 0.5846` and test AP `0.9679 -> 0.9423`, and collapsing `98.1%` of benign calibration inputs onto one clipped logit `-13.8155`). Because `select_validation_matched_recall_threshold` searched rounded scores and allowed `thr = 0.0`, any seed with `>= 3/34` validation episodes rounded to `0.0` collapsed to `thr = 0.0` (`100%` FCR): `B_OBS_GEO_ONLY` (2/3 seeds, `1301` & `1303`), `C_GEO_UNCERT` (1/3 seeds, `1303`, with rep `1302` sitting one quantum `1e-6` above the cliff), and `D1_NO_DEVICE` (2/3 seeds, `1301` & `1303`). Consequently, the matched-recall collapse on Variant B **cannot** be attributed to uncertainty-modeling instability; matched-recall Variant B vs C comparison is preserved as **inconclusive/confounded**, whereas `A_NO_GEO` matched cleanly on 3/3 seeds (`epR = 0.905`/`0.990`, `evR = 0.817`/`0.872` on rep `1302`, `VPN FCR 0.54%`, `mobile 0.60%`, `travel 0.00%`) at lower event recall. Future post-Phase-32 neural ablations should score/threshold on unrounded logits (or `float64` scores) and forbid degenerate `thr = 0.0`.
3. **Strongest modality dependence is on device signals (`D1`):** Removing device signals (`D1_NO_DEVICE`) caused the largest drop in discrimination (`C-test AP` fell from `0.9423` to `0.5882–0.7150`; `transfer AP` fell from `0.9421` to `0.6761–0.8178`). Removing financial signals (`D2_NO_FINANCIAL`) induced high seed instability (`C-test AP` ranged `0.5417–0.9531`). Adding geographic inputs (`B`/`C` vs `A_NO_GEO`) improved `C-test AP` by `+0.05` (`0.8904` → `0.9423`) and `non_train_eval` event recall on `observed_legitimate_travel` positives (`62.2%` → `91.9%`).
4. **Explicit `T07` accounting:**
   - *Satisfied by this reduced Phase 16 study:* Controlled Variants A/B/C/D1/D2 ablation on identical eligible splits with automated zero-leakage verification; subgroup FCRs, denominators, 95% subject-cluster CIs, and coverage at both frozen budget and validation-matched recall; carried-forward Phase 14 checks (cold-start subgroup audit, `0.0` causal future-perturbation invariance across all 15 runs, unseen `PAIR-08` evaluation).
   - *Explicitly deferred (NOT completed here):* Phase 14 self-supervised causal event Transformer / TranAD comparison and Phase 15 multimodal geospatial Transformer with dedicated categorical `location_source_kind` and fine-grained proxy certainty (`unknown` / `possible` / `confirmed`) encoders, distinct compromise vs fraud vs anomaly heads, and out-of-fold stacking (`DEFERRED` until after Phase 32 under `ADR-24`).

## Candidate dispositions, frozen Phase 17 artifact and `T25` reconciliation

### Predeclared gate outcomes (`G1`–`G6`) and candidate dispositions

| Model ID | Rev | G1 Integrity | G2 Budget `<=50/1k` | G3 Detection Floor | G4 Subgroup Safety | G5 Calibration / Honesty | G6 CPU Latency | Mean Conf AP | Disposition |
|---|---|---|---|---|---|---|---|---:|---|
| `BASE-RULE-TRAVEL-V1` | 12.1 | PASS | **PASS** (max `37.41`) | PASS (`0.56–0.57`) | PASS (max `1.00%`) | PASS (`rule_severity`) | PASS (`1.12 µs`) | 0.5676 | **`promote-for-lab`** |
| `BASE-STAT-ROBUST-MAD-V1` | 12.1 | PASS | **FAIL** (`D-test 79.63`) | PASS (`0.68–0.82`) | PASS (max `0.07%`) | PASS (`unsupervised_anomaly`) | PASS (`8.23 µs`) | 0.7238 | **`retain-for-research`** |
| `BASE-TAB-LOGREG-V1` | 12.1 | PASS | PASS (max `22.63`) | **FAIL** (rec `0.12–0.21`, AP `<0.40`) | PASS (max `1.77%`) | **FAIL** (Platt degraded Brier) | PASS (`14.97 µs`) | 0.2667 | **`retain-for-research`** |
| `NEURAL-LSTM-AE-V1` | 13.1 | PASS | **FAIL** (all 9 fits `138.6–177.1`) | **FAIL** (all AP `<0.40`) | **FAIL** (VPN `18.95%`/`10.01%`, mobile `6.49%`/`9.26%`, travel `6.50%`/`8.45%`) | PASS (`unsupervised_anomaly`) | PASS (`555.44 µs`) | 0.3529 | **`retain-for-research`** *(triple-gate fail; unsuitable for lab; retained only as pre-frozen post-Phase-32 comparator because mean AP `0.3529 >= 0.25`)* |
| `NEURAL-CAUSAL-TCN-V1` | 13.1 | PASS | **FAIL** (`58.7–119.6`, 8/9 fits) | PASS (`0.72–0.94`, highest AP) | PASS (max `1.75%`) | PASS (Platt ECE `0.017`/`0.020`) | PASS (`884.61 µs`) | 0.8553 | **`retain-for-research`** |

### Frozen lab candidate manifest for Phase 17 (synthetic lab only)

Because `BASE-RULE-TRAVEL-V1` is the sole candidate passing all six predeclared gates `G1`–`G6` without post-hoc threshold retuning, Phase 16 freezes its verified configuration for Phase 17 local lab inference (see [MODEL_CARD_PHASE16.md](../research/MODEL_CARD_PHASE16.md)):

- **Manifest format:** `geofintrust-lab-freeze-v1` (`synthetic_lab_only = True`)
- **Candidate model ID / revision:** `BASE-RULE-TRAVEL-V1` / `12.1` (`model_family = "rule"`)
- **Feature & preprocessing version:** `feat-1.0` observable point-in-time (`no scaler`; `sequence_schema_version = None`)
- **Frozen parameters & threshold:** `speed_threshold_mps = 35.0`, `selected_threshold = 0.4`, `score_semantics = "rule_severity"`, `calibrator = None`
- **Policy / protocol / reference data:** `DEMO-PAY@1` / `GFT-BENCH-P16-V1` / `GEO-NRW-MS-DO@2026.12.30-r1`
- **Artifact SHA-256:** `b2c75dc09dfdad05f655f63d73c03a5ef5672f55ce36b1f128a3959630fc60e5`
- **Manifest SHA-256:** `8e5edf3cbdf9165c3068a01775b86f194069b50f41f3ab9a7e9af982e8c8435e`
- **Phase 17 readiness:** **READY** for local synthetic lab inference packaging under separate owner authorization (no Phase 17 work started here).

### `T25` complete 12-ID reconciliation

All 12 unique model IDs produced across Phase 16 code, confirmatory runs, ablation runs, calibration audit, this report, and [MODEL_EVALUATION_REGISTER.md](../research/MODEL_EVALUATION_REGISTER.md) reconcile 1-to-1:
`BASE-RULE-TRAVEL-V1`, `BASE-STAT-ROBUST-MAD-V1`, `BASE-TAB-LOGREG-V1`, `NEURAL-LSTM-AE-V1`, `NEURAL-CAUSAL-TCN-V1`, `ABL-TCN-NO-GEO-V1`, `ABL-TCN-OBS-GEO-ONLY-V1`, `ABL-TCN-GEO-UNCERT-V1`, `ABL-TCN-NO-DEVICE-V1`, `ABL-TCN-NO-FINANCIAL-V1`, `CAL-TAB-LOGREG-PLATT-V1`, `CAL-CAUSAL-TCN-PLATT-V1`.

## Expected versus measured results, pass, fail and skipped counts

All repository regression, strict live-PostGIS, documentation, privacy, supply-chain, lint, syntax, and whitespace checks passed after remediating the independent review findings (`0` failures, `0` skipped tests):

| Verification check | Command (generic `cpu-only` mode) | Result | Pass / Fail / Skip |
|---|---|---|---|
| Full strict pytest suite (live synthetic PostGIS) | `GFT_REQUIRE_LIVE_DB=1 OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=2 .venv/bin/python -B -m pytest -p no:cacheprovider -q tests` | PASS (`239.84s`; post-review targeted Phase 13/16 rerun: `11 passed in 65.21s`) | **214 passed / 0 failed / 0 skipped** |
| Kit, links, lifecycle & full-plan mirror | `.venv/bin/python -I -B tools/check_kit.py` | PASS (`79` Markdown files, `872` local links, `40` phases, offline case & lifecycle mutation regressions) | **PASS / 0 failed** |
| Privacy & Docker static policy | `.venv/bin/python -I -B tools/check_privacy.py` | PASS (`106` Git probes passed, `88` exclusions, `18` eligible; Docker static policy PASS) | **106 passed / 0 failed** |
| Supply chain, SBOM & clean rebuild | `.venv/bin/python -I -B tools/check_supply_chain.py all` | PASS (`6` separated locks: `63` python, `0` browser, `1` pinned PostGIS image; deterministic clean rebuild across `111` files; CycloneDX 1.5 SBOM verified; `5` isolated offline checks; `27` negative/tamper rejections) | **PASS / 0 failed** |
| Offline case exercise | `.venv/bin/python -I -B tools/read_demo.py first / update / compare` | PASS (all three subcommands exited `0`) | **3 passed / 0 failed** |
| Python static lint | `.venv/bin/ruff check --no-cache src migrations tests tools/check_supply_chain.py` | PASS (`All checks passed!`) | **0 warnings / 0 errors** |
| Browser JS syntax | `node --check src/geofintrust/dashboard/assets/dashboard.js` | PASS | **PASS / 0 errors** |
| Whitespace & conflict hygiene | `git diff --check` | PASS (clean output) | **PASS / 0 errors** |

## Redacted evidence locations and test IDs

- Code & contracts: `src/geofintrust/models/phase16_contracts.py`, `src/geofintrust/models/phase16_selection.py`, `tests/test_phase16_validation_selection.py`.
- Model cards & register: [MODEL_EVALUATION_REGISTER.md](../research/MODEL_EVALUATION_REGISTER.md), [MODEL_CARD_PHASE16.md](../research/MODEL_CARD_PHASE16.md), [MODEL_CARD_PHASE13.md](../research/MODEL_CARD_PHASE13.md), [DATA_CARD_PHASE11.md](../research/DATA_CARD_PHASE11.md).
- Acceptance IDs exercised: `T06` (feature parity & future invariance), reduced `T07` (location-uncertainty ablation + carried-forward Phase 14 checks; full Transformer scope deferred under `ADR-24`), `T25` (12-ID register reconciliation).
- Generated datasets, checkpoints, and raw confirmatory JSON caches remain outside Git in private local scratch.

## Security, data rights, safety and privacy review

- **Data rights:** Zero new external packages; approved Foundation + Phase 13 CPU-only research locksets only; licensed regional geography attributions (`dl-de/zero-2-0`, `ODbL-1.0`, `CC-BY-4.0`) preserved intact.
- **Privacy & truth isolation:** Zero developer identities, Git values, host/OS inventories, local absolute paths, real customer data, or private books included. `src/geofintrust/models/phase16_selection.py` (`_evaluation_only = True`) is excluded from `geofintrust.models.__init__` and verified by static AST boundary tests.
- **Phase 39 confinement:** No Phase 39 final report, draft, figure, bibliography, or archive was generated or tracked; Phase 39 remains strictly `LOCAL ONLY` and blocked on a fresh explicit owner instruction.

## Limitations, residual risks and rollback

1. **Synthetic-only scope:** All measurements come from synthetic populations (`GFT-P16-C`, `GFT-P16-D`) and do not prove real-world banking accuracy or regulatory compliance.
2. **Empty `valid_travel_without_fraud` subgroup:** `PAIR-06` benign lookalikes fell on the calibration embargo boundary (`0` eligible events), so legitimate-travel false-alert rates rely on `observed_legitimate_travel` (`1,062` / `651` benign events) rather than `PAIR-06`.
3. **Total-alert budget metric vs high-recall models:** Because `bench-1.1` measures total alerts (`TP + FP`) per 1,000 benign events and confirmatory test/transfer positive density reaches `72.0`–`103.7` per 1,000 benign, high-recall models (`NEURAL-CAUSAL-TCN-V1`, `BASE-STAT-ROBUST-MAD-V1` on `D-customer`) fail `G2` even with low false-positive counts. Future post-Phase-32 research should consider an explicit owner-approved ADR separating false-positive workload from total alert capacity, alongside TCN regularization/temperature scaling to cure logit saturation (`thr = 1e-6`).
4. **Modest event recall of the promoted lab rule:** `BASE-RULE-TRAVEL-V1` achieves `100%` episode recall (`44/44`, `16/16`, `41/41`, `96/96`, `48/48` unseen) and stays strictly inside budget (`27.7–37.4/1k`) with `~1 µs` CPU latency, but its event-level recall is `34.1%–41.4%` (`AP = 0.56–0.57`) and its `new_beneficiary_transfers` FCR is `6.71%` on `non_train_eval` (`1.45%` on `transfer`). It is suitable strictly as a deterministic synthetic-lab candidate for Phase 17–32 integration, never for autonomous payment enforcement.
5. **Rollback:** Reverting Phase 16 requires no database migration rollback (zero migrations touched); `DEMO-PAY@1` deterministic rules remain the default fallback.

## Independent read-only technical review

- **Review type & date:** **Automated** strictly read-only technical review completed `2027-01-02 UTC` (zero files created, modified, staged, or written by the reviewer; does **not** constitute human or institutional sign-off).
- **Verdict:** **`PASS WITH LIMITATIONS`** (`Scope A` `ADR-24` roadmap revision & lifecycle checks: `PASS`; `Scope B & C` Phase 16 implementation & independent reproduction: `PASS WITH LIMITATIONS`).
- **Independent from-scratch reproductions (100% bit-for-bit match):**
  - Regenerated `GFT-P16-C` (`62,834` events, `manifest_sha256 = b48de6bc...`, `observable_stream_sha256 = 96a2579a...`) and `GFT-P16-D` (`62,642` events, `manifest_sha256 = 0eab5d4f...`, `observable_stream_sha256 = 319dc330...`) from scratch; verified `verify_evaluation_binding()`, ledger reconciliation, leakage audits, `T06`, offline/online parity, `16/16` pre-fit support gates, and `audit_ablation_feature_leakage` (`0.0` leakage across A, B, D1, D2).
  - Independently reproduced all three non-neural baselines (`BASE-RULE-TRAVEL-V1`, `BASE-STAT-ROBUST-MAD-V1`, `BASE-TAB-LOGREG-V1`) across `C-customer`, `C-region`, `D-customer`, and `C->D transfer`, plus `CAL-TAB-LOGREG-PLATT-V1`, all baseline subgroups, reserved/unseen slices, and exact frozen `BASE-RULE-TRAVEL-V1` `artifact_sha256` (`b2c75dc0...`) and `manifest_sha256` (`8e5edf3c...`).
  - Independently retrained `NEURAL-CAUSAL-TCN-V1` representative seed `1302` (`C-customer` + `C->D transfer` + `CAL-CAUSAL-TCN-PLATT-V1`) from scratch on CPU and confirmed exact bit-for-bit match on `artifact_sha256` (`cd19e1e0...`), `thr = 0.000001`, `causal_diff = 0.0`, test AP `0.9423` (`339/52`, `W = 79.94`), transfer AP `0.9421` (`883/169`, `W = 119.63`), Platt ECE (`0.017190` / `0.019669`), Brier (`0.010744` / `0.016187`), `cal_thr = 0.01508`, and subgroup counts.
- **Findings and dispositions (all in-scope findings remediated and re-verified):**
  - **`H-01` (Remediated):** Populated verification suite table and this independent review section prior to handoff.
  - **`H-02` (Disclosed honestly without post-hoc re-tuning):** Confirmed 6-decimal probability rounding (`round(float(v), 6)`) truncated `31/136` validation positives and `3,765/3,837` validation negatives to `0.000000` despite `pos_exact0 = 0`, confounding the Variant B/C/D1 `thr = 0.0` matched-recall collapse. Revised the location-uncertainty findings in this report and `MODEL_EVALUATION_REGISTER.md` to report matched-recall Variant B vs C as **inconclusive/confounded**, and logged unrounded-logit thresholding for future post-Phase-32 research. (`BASE-RULE-TRAVEL-V1` promotion is unaffected.)
  - **`M-01` (Remediated in code):** Fixed `src/geofintrust/models/phase16_selection.py` so any future calibrated promotion binds `calibrated_threshold` (failing closed if missing) and failed calibrators (`BASE-TAB-LOGREG-V1`) do not populate `calibrator_sha256` on `CandidateSelectionDecision`. (`BASE-RULE-TRAVEL-V1` manifest unchanged.)
  - **`M-02` & `M-04` (Documented in `EVALUATION.md`; owner decision surfaced):** Documented the implemented `mean_ap < 0.25 and not G3` rejection criterion and gate seed-aggregation scope transparently in `EVALUATION.md`, and surfaced the reviewer's challenge to reclassify triple-gate-failing `NEURAL-LSTM-AE-V1` from `retain-for-research` to `reject` for owner decision without moving frozen goalposts post-hoc.
  - **`M-03` & `L-02` (Remediated in docs):** Corrected `MODEL_CARD_PHASE16.md` rule grid (`{35.0, 75.0, 150.0}`), corrected matched-recall target description (`Variant C representative seed 1302`), and corrected `6/1,062 = 0.56%` double-rounding display.
  - **`M-05` (Disclosed & surfaced to owner):** Preserved `bench-1.1` total-alert budget vs confirmatory prevalence (`62.2`–`103.7/1k`) and ungated `new_beneficiary_transfers` FCR (`6.71%`) transparently; deferred any budget-metric change to a future owner-approved ADR prior to post-Phase-32 research.
  - **`L-03` (Remediated in code):** Added positive observed-geography responsiveness check (`variant_b_responds_to_obs_geo`) to `audit_ablation_feature_leakage()` in `src/geofintrust/models/phase16_contracts.py`.
  - **`L-01` & `L-04` (Recorded as low-severity residual notes):** Legacy planning phrasing in `docs/architecture/SYSTEM.md` and partial digest scope of `result_sha256` (which hashes protocol/dataset IDs, gate status, promoted ID, and `final_decisions`) remain non-blocking.
- **Explicitly NOT verified by the automated reviewer:**
  1. The remaining `17` confirmatory neural fold fits (`C-customer` TCN seeds `1301`/`1303`, all `6` `C-region`/`D-customer` TCN seeds, and all `9` `NEURAL-LSTM-AE-V1` fits) were not retrained from scratch.
  2. The `15` location-uncertainty ablation fits were not retrained end-to-end from scratch (channel specs, leakage audit, and `C_GEO_UNCERT` seed `1302` equivalence were verified).
  3. Full single-process `run_phase16_confirmatory_evaluation()` execution and `result_sha256` (`82a63c32...`) were not re-run end-to-end.
  4. Full Phases 01–13 pytest suite, `ruff`, and live PostGIS container tests were verified by the engineering suite (`214 passed`), not re-executed inside the read-only reviewer session (which ran `test_phase16_validation_selection.py`, `check_kit.py`, `check_privacy.py`, and `check_supply_chain.py all`).
  5. Host-dependent wall-clock fit durations, peak RSS, and microsecond latency timings (`G6`) were not benchmarked for exact parity.
  6. Human owner, institutional, or regulatory governance sign-off remains outside automated review.

## Follow-up engineering review of the uncommitted implementation

Scope was synthetic Phase 16 on the approved CPU-only stack. The original measurements above describe the original run. The review found that support bypass and custom runs were eligible for selection, non-representative validation workloads were omitted from G2, missing transfer evidence could escape individual gates, and ablation summaries asserted causal invariance without enforcing the measured bound. The runner now blocks exploratory promotion at G1, checks validation, test and applicable transfer workloads for every seed, requires transfer evidence and stops on a failed ablation causality audit. The lifecycle checker also rejects duplicate status rows and reversed phase ranges.

For probability candidates G5 now requires the same assessed calibrator and operating point on test and transfer. Rounding can collapse distinct raw scores onto one calibrated value. When that changes a validation, test, pooled evaluation or transfer decision, the runner retains calibration metrics and withholds the mapped threshold. Manifest construction verifies the nested calibrator and source model. The travel rule uses severity scores and requires no calibrator.

- **Regression evidence.** Ran the CPU pytest command with two threads per numerical library, first excluding the Phase 16 module and then selecting it explicitly. The earlier suite passed 210 tests and the Phase 16 module passed 4, with zero skips or failures. Regression coverage includes blocked smoke selection, non-representative validation overload, missing transfer evidence, inconsistent calibration thresholds and invalid nested calibrators. The standard offline checks, expanded Ruff check including the kit checker, dashboard syntax and whitespace checks passed after resolving four kit-checker lint findings.
- **Independent rule replay.** Using the replay helper's geography fixture and default population builder, verified both release manifests against the model card and passed pre-fit support. Ran feature parity and future invariance, selected the travel rule on validation separately per fold and recomputed test AP and workload. The operating threshold was 0.4 throughout. C-customer, C-region and D-customer reproduced AP 0.5712, 0.5626 and 0.5649 with 32.51, 27.68 and 29.99 alerts per 1,000 benign events respectively. Rebuilding the C-customer manifest from the fitted rule reproduced the recorded manifest exactly.
- **Limits and rollback.** The compact run exercised the full pipeline. Full-size neural and ablation retraining, a separate full-size transfer replay and strict live-database enforcement were outside this follow-up run. The historical selection digest includes gate text and must be treated as evidence for the original implementation. If replay diverges, block handoff and review the affected gate against the frozen protocol before issuing a replacement manifest.

## Next permitted milestone and owner decision

- **STOP boundary reached:** Authorization covered the roadmap revision and Phase 16 only. Phase 17 has **not** been started, and no Git staging, committing, pushing, tagging, or publishing has been performed.
- **Decisions for Project Owner:**
  1. Confirm acceptance of [ADR-24](../decisions/DECISIONS.md#adr-24--revised-roadmap-scope-deferred-transformer-research-skipped-phases-and-local-only-phase-39-archive) and Phase 16 completion (`BASE-RULE-TRAVEL-V1` frozen as synthetic-lab integration candidate `8e5edf3cbdf9165c3068a01775b86f194069b50f41f3ab9a7e9af982e8c8435e`, acknowledging its `34.1%–41.4%` event recall and `6.71%` `non_train_eval` new-beneficiary FCR).
  2. Decide whether to accept the independent reviewer's challenge (`M-02`) to reclassify triple-gate-failing `NEURAL-LSTM-AE-V1` from `retain-for-research` to `reject` (while still archiving it in `T25` and rerunning it as a comparator after Phase 32).
  3. Note for future post-Phase-32 research (no action required now): consider an explicit ADR separating false-positive workload (`FP / 1k benign`) from total alert capacity (`(TP+FP) / 1k benign`), adding `new_beneficiary_transfers` FCR to `G4`, regularizing `NEURAL-CAUSAL-TCN-V1`, and replacing 6-decimal probability rounding with unrounded-logit thresholding (`H-02`, `M-05`).
  4. Authorize Phase 17 (local synthetic lab inference service, frozen manifest verification, and explanation wrapper) in a separate explicit instruction when ready.
