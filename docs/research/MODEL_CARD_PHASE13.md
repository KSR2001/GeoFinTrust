# Neural sequence model card (Phase 13)

This model card documents the Phase 13 CPU-only neural sequence models (`NEURAL-LSTM-AE-V1` and `NEURAL-CAUSAL-TCN-V1`) under the [deep learning design](DEEP_LEARNING.md), [evaluation protocol](EVALUATION.md), and [model evaluation register](MODEL_EVALUATION_REGISTER.md). All results are strictly **synthetic** (zero real customer data, zero empirical institutional detection claims).

## Intended use, owner and unsupported uses

- **Intended use:** Controlled synthetic research comparison of unsupervised recurrent reconstruction (`NEURAL-LSTM-AE-V1`) versus supervised causal dilated convolution (`NEURAL-CAUSAL-TCN-V1`) over matched 32-event point-in-time histories against Phase 12 rule, statistical, and tabular baselines.
- **Accountable role:** ML Research Owner / Independent Model Reviewer (synthetic phase).
- **Unsupported uses:** Production payment blocking, autonomous account freezing, identity verification overrides, calibrated fraud-probability reporting without Phase 16 calibration, or inference on real institutional customer feeds.

## Input rights, synthetic assumptions and source coverage

- **Dataset:** Synthetic Phase 11 release `GFT-SYNTH-P11-DEV-100C-30D` ([Data Card](DATA_CARD_PHASE11.md)) combining synthetic customer/banking/observation/incident streams with licensed public regional NRW geography (`dl-de/zero-2-0`, `ODbL-1.0`, `CC-BY-4.0`).
- **Observable-only boundary:** Inputs derive exclusively from `PointInTimeFeatureVector` (`feat-1.0`) admitted by `FeatureConsumerBoundary` with zero truth fields, zero future outcomes, and explicit missing/inapplicable masks.

## Dataset manifest, schema, split and seed IDs

- **Dataset manifest SHA-256:** `a9f7141433cff2fc9ad843503db18801ca587ec2682c06953fdfe2492dcba89b`
- **Schemas:** Event contracts `1.0`, features `feat-1.0`, sequence tensors `seq-1.0`, protocol `GFT-BENCH-P12-V1`.
- **Independent seeds evaluated:** `1301, 1302, 1303` (representative seeds: LSTM `1302`, TCN `1301`).

## Time cutoffs, missingness and leakage controls

- **Causal windowing:** Each sequence window ending at event `t` contains strictly `occurred_at <= t.occurred_at AND available_at <= t.available_at` same-tenant, same-subject events, left-padded to `sequence_length = 32` with explicit `valid_mask`.
- **Missingness preservation:** Continuous and binary fields carry explicit binary presence masks (`1.0` observed, `0.0` missing/inapplicable); LSTM reconstruction loss evaluates strictly over observed non-padded entries.
- **Leakage safeguards:** Scaler mean/std fit strictly on `train` (excluding purged boundaries, `customer_disjoint_holdout`, and `unseen_scenario_holdout`); LSTM trains strictly on benign `train` windows; thresholds chosen on `validation` only; TCN causal future-perturbation max diff `1.91e-06`.

## Model, calibrator, thresholds, training and artifact versions

- **`NEURAL-LSTM-AE-V1`:** Masked Seq2Seq LSTM Autoencoder (`hidden=32`, `latent=12`, params `19613`, epochs `8`, lr `0.005`, score semantics `unsupervised_anomaly` — NOT a fraud probability). Representative artifact SHA-256 `5d7c7b8f80d322c9`, validation threshold `0.4373`.
- **`NEURAL-CAUSAL-TCN-V1`:** Residual Causal Dilated TCN (`channels=32`, `kernel=3`, `dilations=[1, 2, 4, 8]`, params `30205`, epochs `10`, lr `0.004`, 6 threat-family heads + overall incident head, score semantics `uncalibrated_probability`, pending Phase 16 calibration). Representative artifact SHA-256 `08365ded2c45b402`, validation threshold `0.9231`.
- **Safe serialization:** Non-executable JSON float-array manifest (`geofintrust-safe-json-weights-v1`) with SHA-256 verification; roundtrip verified (`True`) and tamper rejected (`True`).

## Matched baselines, prevalence, metrics and uncertainty

- **Separable sanity check:** LSTM AE `PR-AUC = 1.0000` (loss `0.5516 -> 0.0537`), Causal TCN `PR-AUC = 1.0000` (multi-label mean `PR-AUC = 1.0000`, loss `1.5165 -> 0.0029`).
- **`NEURAL-LSTM-AE-V1` (3-seed mean ± std on `non_train_eval`):** `PR-AUC = 0.0299 ± 0.0028`, `R = 0.1034`, `F1 = 0.0609`, `alerts/1k_benign = 24.60`.
- **`NEURAL-CAUSAL-TCN-V1` (3-seed mean ± std on `non_train_eval`):** `PR-AUC = 0.7095 ± 0.0070`, `R = 0.3736`, `F1 = 0.5337`, `alerts/1k_benign = 4.04`, representative `Brier = 0.004857`.
- Matched against `BASE-RULE-TRAVEL-V1`, `BASE-STAT-ROBUST-MAD-V1`, and `BASE-TAB-LOGREG-V1` on identical frozen partitions in [MODEL_EVALUATION_REGISTER.md](MODEL_EVALUATION_REGISTER.md) and [PHASE_13_REPORT.md](../delivery/PHASE_13_REPORT.md).

## Subgroup results, abstention and failure examples

- Representative subgroup false-challenge rates (`established_vpn_users`, `missing_gps`, `low_history_cold_start`, `valid_travel_without_fraud`, `new_beneficiary_transfers`) and `familiar_device_compromise` recall are documented with explicit denominators in [PHASE_13_REPORT.md](../delivery/PHASE_13_REPORT.md).
- Known realistic-data limitations: sparse validation positives (`n = 9` at `100c × 30d`) cause high threshold sensitivity on unseen incident families (`coordinated_accounts`), and single-subject sequence windows cannot observe cross-account mule rings.

## Generic execution mode, peak application memory, throughput and tail latency

- **Execution mode:** `cpu-only` (`cpu_threads = 2`, `num_workers = 0`, `torch==2.16.0+cpu`, `numpy==2.6.0`).
- **Training duration & memory (`seq_len = 32`):** LSTM mean fit `5.96 s` (peak RSS `927.8 MiB`, median inference `323.9 us/event`, p95 `430.3 us/event`); TCN mean fit `15.66 s` (peak RSS `927.8 MiB`, median inference `507.6 us/event`, p95 `572.1 us/event`).
- **Sequence-length profile (`L = 32`, `n = 512`):** build `0.732 s`, LSTM 1-epoch `0.132 s` (warm; `1.018 s` cold init), TCN 1-epoch `0.187 s`, tracemalloc peak `21.01 MiB`, process peak RSS `535.6 MiB`.
- **Sequence-length profile (`L = 64`, `n = 512`):** build `0.720 s`, LSTM 1-epoch `0.179 s`, TCN 1-epoch `0.306 s`, tracemalloc peak `28.36 MiB`, process peak RSS `596.9 MiB`.

## Monitoring, retraining and rollback triggers

- Research-only artifacts; not deployed to live operations. Retraining requires offline approved data splits, frozen protocol replay, independent validation, and Phase 16 calibration before any candidate promotion. Rollback reverts to deterministic rules (`DEMO-PAY@1` / `BASE-RULE-TRAVEL-V1`).

## Scope of approval and review date

- **Approval status:** Synthetic research evaluation only (Phase 13, `2026-12-30 UTC`); no live institutional deployment or regulatory mapping authorized. Next review due at Phase 16 selection gate.
