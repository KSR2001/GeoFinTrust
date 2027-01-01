# Phase 12 completion report — Point-in-time features and benchmark protocol

> **2027-01-01 UTC · Passed with limitations for synthetic research.** The owner accepted ADR-22 and the applicable amendments. The [synthetic research closure](PHASE_13_REPORT.md#synthetic-research-closure) records the independent technical review and supersedes earlier open gates.

> **Review correction · 2026-12-31 UTC.** The three corrected baselines ran. The earlier development run lacked positives. R2c records supported validation and test results. [Review evidence and limitations](PHASE_13_REPORT.md#corrective-review-of-phases-09-through-13) supersede earlier acceptance claims and affected measurements below. The original run description is retained for comparison.

## Independent feature and benchmark review

On 2027-01-01 UTC independent synthetic checks reproduced all seven fixture vectors across online and offline paths. Identical replay was idempotent. A conflicting revision visible one microsecond later left the earlier result unchanged. At the exact availability boundary the direct path rejected both orderings. Refusal preserved the accepted online state. Both benchmark entry points rejected mixed release components. The [review record](PHASE_13_REPORT.md#synthetic-research-closure) covers the registered comparison and its limits.

## Supported replay R2c

The historical development release failed the class-support gate. The [support amendments](../research/EVALUATION.md#prospective-synthetic-replay-r2) document the follow-up attempts, and the [data card](../research/DATA_CARD_PHASE11.md#r2c-synthetic-populations-and-measured-support) gives eligible subject and event counts. All three default comparator fits completed separately for A-customer, A-region and B-customer. The A-customer comparators also scored B's final window after freezing the validation selections. Offline/streaming agreement and future invariance passed on both synthetic releases. Fold isolation regression checks cover replay with and without transfer, rejection of reused populations and agreement with the release's regional indices.

The travel baseline recovered 129/304 positive events with 35 false alerts on A-customer, 42/104 with 12 false alerts on A-region and 113/288 with 30 false alerts on B-customer. These correspond to 37.3, 31.5 and 32.8 total alerts per thousand benign events. On the regional reservation it recovered 535/1,444 with 503 false alerts. The robust MAD comparator missed more incidents while generating substantially fewer false alerts there, with 190/1,444 and 77 false alerts. On transfer the logistic comparator generated 419 alerts among 8,364 benign and 912 positive targets. This exceeds the validation budget with 50.096 alerts per thousand benign events.

R2c protocol 1.1 uses step average precision. The [model register](../research/MODEL_EVALUATION_REGISTER.md#r2c-supported-synthetic-comparison) records all three baselines with denominators, intervals, threshold outcomes and family counts. The earlier metrics below are historical. The remaining limitations include synthetic prevalence, single-pair chronological coverage and unverified external applicability.

### Release-guarded replay

On 2027-01-01 UTC independent research QA reran the three fixed baselines in all three refits. All nine chronological baseline rows and all three frozen transfer rows reproduced to displayed precision. See the [reported comparison](PHASE_13_REPORT.md#review-of-the-reported-comparison). The [model register](../research/MODEL_EVALUATION_REGISTER.md#r2c-supported-synthetic-comparison) includes episode counts and benign alert denominators on the supported synthetic populations. The T06 result concerns temporal accuracy. The operating point can exceed the validation workload on another population.

## T06 conflicting replay correction

**2026-12-31 UTC · research engineering · synthetic observable fixture · feature schema 1.0.** The single-target extractor previously used the last copy of an event in the input list. Two visible authentication records had the same event key and disagreed on whether verification was fresh. Reversing their order changed the resulting features. The new regression reproduced the failure before correction.

The direct extractor now checks the admitted target and all visible records for conflicting copies of the same tenant, source and event key before choosing same-subject causal history. Exact replays are idempotent. Batch and online ingestion use the same conflict rule. Online replay also rejects moving one event key to a different subject before writing history. A delayed version remains excluded until it is visible. The tests cover both input orders, a target collision, cross-subject reassignment, state integrity after rejection, exact repeats, capacity and delayed visibility.

Reproduce with `python -B -m pytest -p no:cacheprovider -q tests/test_phase12_features_benchmarks.py`. The repaired feature paths ran with the regional refit and frozen external scoring fixtures. Existing R2c results remain historical evidence. This replay correction changes rejection of ambiguous input. The R2c training experiment was outside this verification run. Review ADR-22 with benchmark 1.1 and this replay condition.

The focused dashboard and feature rerun passed 14 tests. The strict rerun on 2026-12-31 passed all 208 tests with no skips, including delayed observations, baseline parity, transfer and causal window regressions. The [verification record](PHASE_10_REPORT.md#final-verification-after-the-dashboard-and-feature-corrections) includes failures before correction, the terminated attempt and the actual commands. The research reviewer still needs to challenge the replay policy independently. Keep the baseline results scoped to synthetic research and retain the transfer workload finding.

## Metadata

- **Phase:** Phase 12 · Point-in-time features and benchmark protocol (`T06`, `T25` foundation)
- **Date (UTC):** `2026-12-30`
- **Status:** `PASS WITH LIMITATIONS`
- **Schema & contract versions:** v1 observable contracts (`1.0`), feature schema `feat-1.0`, benchmark protocol `bench-1.0` (`GFT-BENCH-P12-V1`), dataset contract `ds-1.0` (`GFT-SYNTH-P11-DEV-100C-30D`)
- **Software versions & execution mode:** Python `3.12` (`pydantic`, `pytest`, `ruff`, stdlib), `cpu-only` default, zero new external packages, zero database migrations modified (`0001`–`0006` unchanged)
- **Owner & reviewer roles:** Project Owner (authorization), Research Reviewer (protocol & register audit)
- **Scope boundary:** Synthetic dataset and point-in-time baselines only; zero real customer data, zero production claims, zero Git staging/commits/pushes performed.

## Deliverables implemented

1. **Shared offline/online point-in-time feature library (`src/geofintrust/features/`):**
   - `models.py` (`feat-1.0`): Immutable `PointInTimeFeatureVector` covering history & cold-start context (`is_cold_start`), past device enrolment & authentication context (`device_seen_before`, `device_changed_from_prev_event`, `auth_verification_level`, `auth_mfa_fresh`, recent failures/recoveries), financial amount deviations & beneficiary familiarity (`amount_deviation_zscore`, `amount_ratio_to_prior_mean`, `new_beneficiary_flag`, `beneficiary_familiar`, 10-minute intent burst), temporal gaps (`seconds_since_prev_event`, `availability_lag_seconds`, `is_nocturnal_utc`), and location source confidence / ADR-13 physical travel (`location_source_kind`, `physical_confidence`, `physical_precision_meters`, `proxy_signal_code`, `observed_region_transition_count_24h`, `conservative_physical_separation_meters`, `implied_min_physical_speed_mps`, `physical_speed_suppression_reason`), plus canonical `feature_sha256`. Missing and inapplicable values stay explicitly `None` alongside presence masks.
   - `extractor.py`: Single pure kernel `_compute_feature_vector()` shared identically by `PointInTimeFeatureExtractor.extract_offline_batch()` and streaming `OnlineFeatureReplayState.ingest_and_extract()`. Enforces `FeatureConsumerBoundary` (`occurred_at <= decision_at AND available_at <= decision_at`, single-tenant isolation, zero truth fields) and strict causal ordering (`occurred_at <= target.occurred_at`), proving `T06` future-invariance and bit-for-bit offline/online replay parity even under delayed event receipts.
2. **Frozen benchmark protocol, comparators, runner, and model register (`src/geofintrust/benchmarks/`):**
   - `protocol.py`: `BenchmarkProtocolConfig` (`GFT-BENCH-P12-V1`, `max_alerts_per_1000_benign = 50.0`, `200`-replicate `composite_subject` cluster bootstrap at `95%` confidence, predefined hyperparameter grids), explicit-denominator metric schemas (`BinaryBenchmarkMetrics`, `PerIncidentFamilyMetric`, `SubgroupMetric`, `HyperparameterTrialRecord`), and `ModelEvaluationRegister` enforcing `T25` unique `model_id`s and rendering [MODEL_EVALUATION_REGISTER.md](../research/MODEL_EVALUATION_REGISTER.md).
   - `baselines.py`: Observable-only pure-Python comparators:
     - `BASE-RULE-TRAVEL-V1` (`DeterministicTravelRuleBaseline`) — ADR-13/T04 physical-travel, account-recovery, unseen-device, and structuring burst rules (`rule_severity`, Brier N/A).
     - `BASE-STAT-ROBUST-MAD-V1` (`RobustMadAnomalyBaseline`) — Frozen distribution-free statistical anomaly baseline (median + `1.4826 * MAD` robust upper-tail z-scores over present continuous features plus Laplace-smoothed discrete NLL surprise fitted strictly on benign `train` histories; `unsupervised_anomaly`, Brier N/A).
     - `BASE-TAB-LOGREG-V1` (`TabularLogisticBaseline`) — Deterministic L2-regularized tabular logistic regression with train-only standardization, explicit missingness indicators, and class-balanced batch gradient descent (`uncalibrated_probability`, Brier reported).
   - `runner.py` (`_evaluation_only = True`, excluded from `geofintrust.benchmarks.__init__`): Isolated evaluation harness verifying offline/online parity and `T06`, joining Phase 11 ground-truth labels strictly outside feature code, tuning hyperparameters and thresholds on validation only, and generating deterministic benchmark summaries (`result_sha256`).
3. **Permanent tests, documentation, supply-chain manifest, and proposed ADR-22:**
   - `tests/test_phase12_features_benchmarks.py` (4 comprehensive test functions covering `T06`, offline/online replay parity, ADR-13/T04 missingness invariants, deterministic benchmark execution with denominators/CIs/subgroups, `T25` duplicate-ID rejection, `FeatureConsumerBoundary` rejection, and static AST import guards).
   - Published [docs/research/MODEL_EVALUATION_REGISTER.md](../research/MODEL_EVALUATION_REGISTER.md), updated [docs/research/EVALUATION.md](../research/EVALUATION.md), proposed `ADR-22` in [docs/decisions/DECISIONS.md](../decisions/DECISIONS.md), updated `supply_chain/policy.json`, `tools/check_kit.py`, `GeoFinTrust-Full-Plan.md`, `PROJECT_STATUS.md`, and `README.md`.

## Historical evidence · Synthetic benchmark (`GFT-SYNTH-P11-DEV-100C-30D`)

Measured deterministically on `cpu-only` (`dataset build = 9.96 s`, `benchmark run = 12.58 s`; manifest SHA-256 `77e1ca5982f72526d904f0907c0c6fe09f9ed8b8f45fc92ddf558005277c6a31`, result SHA-256 `d4ad88cacce27f7e2db13fa9640cafd952663105ed08862cdfb24ebc2e698790`). All `12,338` observable events featurized with `offline_online_parity_verified = True` and `t06_future_invariance_verified = True`.

- **Partition denominators:** `train = 5,841` (`35` pos; `5,806` benign fitted for `BASE-STAT-ROBUST-MAD-V1`), `validation = 1,102` (`9` pos), `calibration = 869` (`10` pos), `test = 1,601` (`4` pos), `customer_disjoint_holdout = 2,061` (`16` pos), `unseen_scenario_holdout = 38` (`22` pos), combined `non_train_eval = 5,668` (`58` pos, `5,610` neg).

### Baseline comparison across frozen slices (non-train evaluation and holdouts)

| Model ID | Selected params (val only) | Thr | Non-train PR-AUC (95% CI) | Non-train P / R / F1 | Alerts / 1k benign | Brier | Test PR-AUC (`n=1,601`, `pos=4`) | Cust-disjoint PR-AUC (`n=2,061`, `pos=16`) | Unseen-scen PR-AUC / R (`n=38`, `pos=22`) | Median latency |
|---|---|---|---|---|---|---|---|---|---|---|
| `BASE-RULE-TRAVEL-V1` | `speed_threshold_mps=35.0` | `0.4000` | `0.1417` `[0.0558, 0.2269]` | `0.3333` / `0.3793` / `0.3548` | `11.76` | N/A | `0.0436` | `0.1710` | `0.9202` / `0.4091` | `0.788 us` |
| `BASE-STAT-ROBUST-MAD-V1` | `z_clip=6.0` | `0.5547` | `0.1712` `[0.0699, 0.3264]` | `0.2752` / `0.5172` / `0.3593` | `19.43` | N/A | `0.2000` | `0.4065` | `0.6831` / `0.2727` | `3.967 us` |
| `BASE-TAB-LOGREG-V1` | `l2=0.01`, `ep=60`, `lr=0.15` | `0.9820` | `0.4697` `[0.2169, 0.7014]` | `0.5000` / `0.2586` / `0.3409` | `5.35` | `0.0204` | `1.0000` | `0.3804` | `0.8715` / `0.0000` | `6.628 us` |

### Per-incident-family recall on `non_train_eval` (explicit episode and event denominators)

| Incident family | Populated eps / evs | `BASE-RULE-TRAVEL-V1` (ep / ev) | `BASE-STAT-ROBUST-MAD-V1` (ep / ev) | `BASE-TAB-LOGREG-V1` (ep / ev) |
|---|---|---|---|---|
| `identity_compromise` | `0` eps / `0` evs | N/A (all in train at `100c×30d`) | N/A | N/A |
| `suspicious_session` | `2` eps / `10` evs | `2/2` (`1.00`) / `2/10` (`0.20`) | `2/2` (`1.00`) / `7/10` (`0.70`) | `2/2` (`1.00`) / `7/10` (`0.70`) |
| `new_beneficiary_fraud` | `3` eps / `13` evs | `3/3` (`1.00`) / `5/13` (`0.38`) | `3/3` (`1.00`) / `10/13` (`0.77`) | `2/3` (`0.67`) / `8/13` (`0.62`) |
| `inconsistent_device_observations` | `1` ep / `5` evs | `1/1` (`1.00`) / `2/5` (`0.40`) | `1/1` (`1.00`) / `1/5` (`0.20`) | `0/1` (`0.00`) / `0/5` (`0.00`) |
| `unusual_transfer_activity` | `1` ep / `8` evs | `1/1` (`1.00`) / `4/8` (`0.50`) | `1/1` (`1.00`) / `6/8` (`0.75`) | `0/1` (`0.00`) / `0/8` (`0.00`) |
| `coordinated_accounts` | `2` eps / `22` evs | `2/2` (`1.00`) / `9/22` (`0.41`) | `2/2` (`1.00`) / `6/22` (`0.27`) | `0/2` (`0.00`) / `0/22` (`0.00`) |

### Per-subgroup false-challenge rates and recall on `non_train_eval`

| Subgroup | Eligible (`pos` / `legit`) | `BASE-RULE-TRAVEL-V1` FCR (95% CI) / Rec | `BASE-STAT-ROBUST-MAD-V1` FCR (95% CI) / Rec | `BASE-TAB-LOGREG-V1` FCR (95% CI) / Rec |
|---|---|---|---|---|
| `established_vpn_users` | `643` (`19` / `624`) | `0.0000` `[0.0000, 0.0000]` / `0.2632` | `0.0096` `[0.0034, 0.0175]` / `0.4737` | `0.0000` `[0.0000, 0.0000]` / `0.2105` |
| `missing_gps` | `4,784` (`54` / `4,730`) | `0.0085` `[0.0057, 0.0112]` / `0.3704` | `0.0133` `[0.0071, 0.0186]` / `0.5370` | `0.0030` `[0.0006, 0.0056]` / `0.2778` |
| `low_history_cold_start` | `88` (`0` / `88`) | `0.0000` `[0.0000, 0.0000]` / N/A | `0.0000` `[0.0000, 0.0000]` / N/A | `0.0000` `[0.0000, 0.0000]` / N/A |
| `familiar_device_compromise` | `15` (`15` / `0`) | N/A / `0.2667` | N/A / `0.5333` | N/A / `0.4667` |
| `valid_travel_without_fraud` | `7` (`0` / `7`) | `0.0000` (N/A) / N/A | `0.2857` (`2/7`, N/A) / N/A | `0.0000` (N/A) / N/A |
| `new_beneficiary_transfers` | `631` (`29` / `602`) | `0.0615` `[0.0417, 0.0796]` / `0.3793` | `0.0183` `[0.0068, 0.0315]` / `0.4138` | `0.0066` `[0.0000, 0.0194]` / `0.2069` |

## Historical evidence · Verification commands and actual outcomes

- `.venv/bin/ruff check --no-cache src migrations tests tools/check_supply_chain.py` -> **PASS** (`All checks passed!`)
- `GFT_REQUIRE_LIVE_DB=1 .venv/bin/python -B -m pytest -p no:cacheprovider -q tests` -> **PASS** (`196 passed in 173.97s`, `0 failed`, `0 skipped`; includes `4/4` Phase 12 tests covering `T06`, offline/online replay parity, ADR-13/T04 missingness invariants, deterministic benchmark execution with denominators & 95% bootstrap CIs, `T25` duplicate-ID rejection, `FeatureConsumerBoundary` rejection, and static AST import guards)
- `python3 -I -B tools/read_demo.py first` / `update` / `compare` -> **PASS**
- `python3 -I -B tools/check_kit.py` -> **PASS** (`74 Markdown files, 661 local links, 40 phases, offline case checks`)
- `python3 -I -B tools/check_privacy.py` -> **PASS** (`106` Git probes passed, `0` failed; Docker static policy `PASS`)
- `.venv/bin/python -I -B tools/check_supply_chain.py all` -> **PASS** (`6` separated locks valid, `52` python / `0` browser / `1` images; deterministic rebuild `sha256=0b7cdc5e802b73894a68fe69fcb374220f3a43340afccab883f6175520551637` across `104` files; CycloneDX 1.5 SBOM verified; `5` isolated offline checks passed; `27` negative/tamper rejections + `1` positive check passed)
- `git diff --check` -> **PASS** (clean)

## Known limitations and negative results

1. **Synthetic-only scope:** All measurements reflect synthetic Phase 11 releases and establish no empirical institutional detection performance or production readiness.
2. **Sparse validation positives & threshold overfitting (`BASE-TAB-LOGREG-V1`):** At `100c × 30d` scale, the chronological validation partition contained only `9` positive events, causing `BASE-TAB-LOGREG-V1` to select an overly strict uncalibrated threshold (`0.9820`) that achieved `0/22` recall on `unseen_scenario_holdout` despite high ranking `PR-AUC = 0.8715`, and `0` detected episodes on `inconsistent_device_observations`, `unusual_transfer_activity`, and `coordinated_accounts`. This motivates larger multi-shard runs (`full_1000c_90d`) and Phase 16 post-hoc probability calibration on the dedicated `calibration` partition.
3. **Marginal unsupervised false challenges (`BASE-STAT-ROBUST-MAD-V1`):** Fitting independent marginal tails on benign train histories yielded `28.57%` (`2/7`) false challenges on `valid_travel_without_fraud` and `0.96%` (`6/624`) on `established_vpn_users`.
4. **Heuristic false challenges on new payees (`BASE-RULE-TRAVEL-V1`):** Deterministic rules kept VPN and valid-travel false challenges at `0.0000`, but challenged `6.15%` (`37/602`) of legitimate `new_beneficiary_transfers`.
5. **Unpopulated non-train family slice at `100c × 30d`:** All `identity_compromise` replicates fell in `train` at `100c × 30d`; larger multi-shard releases are required for non-train `identity_compromise` denominators.
