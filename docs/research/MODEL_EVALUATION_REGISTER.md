# Model evaluation register

This register tracks every GeoFinTrust baseline and model variant from implementation start through final reconciliation under the [report protocol](REPORT_PROTOCOL.md) and [evaluation protocol](EVALUATION.md). All measurements below are strictly **synthetic** (zero real customer data, zero empirical institutional detection claims), generated deterministically on `cpu-only` execution over the Phase 11 synthetic release `GFT-SYNTH-P11-DEV-100C-30D` (`100` customers × `30` days, `12,338` observable events; [Data Card](DATA_CARD_PHASE11.md)).

## Protocol and frozen statistical baseline

- **Protocol ID:** `GFT-BENCH-P12-V1` (`bench-1.0`, feature schema `feat-1.0`).
- **Frozen dataset release:** `GFT-SYNTH-P11-DEV-100C-30D` (`v1.0.0`, manifest SHA-256 `77e1ca5982f72526d904f0907c0c6fe09f9ed8b8f45fc92ddf558005277c6a31`, result SHA-256 `d4ad88cacce27f7e2db13fa9640cafd952663105ed08862cdfb24ebc2e698790`).
- **Frozen split & holdout counts:** `train = 5,841` (`35` positive, excluding customer-disjoint holdout, unseen-scenario holdout, and purged boundary events), `validation = 1,102` (`9` positive), `calibration = 869` (`10` positive), `test = 1,601` (`4` positive), `customer_disjoint_holdout = 2,061` (`16` positive), `unseen_scenario_holdout = 38` (`22` positive), combined `non_train_eval = 5,668` (`58` positive, `5,610` negative).
- **Matched review budget & tuning discipline:** Operating thresholds and predefined hyperparameter grids (`speed_threshold_mps in {35, 75, 150}`, `z_clip in {4, 6, 8}`, `l2 in {0.01, 0.1, 1.0, 10.0}` with fixed `max_epochs = 60`, `lr = 0.15`) are selected strictly on `validation` subject to `<= 50.0` alerts per 1,000 benign events.
- **Uncertainty method:** Non-parametric percentile cluster bootstrap (`200` replicates, `seed = 120120`, `95%` confidence level, independent sampling unit `composite_subject`).
- **Leakage & parity verification:** `T06` future-invariance verified (`True`); offline batch vs streaming online replay (`OnlineFeatureReplayState`) feature parity verified bit-for-bit across all `12,338` events (`True`).

**Frozen Statistical Anomaly Baseline (`BASE-STAT-ROBUST-MAD-V1`):** GeoFinTrust observable event streams combine heavy-tailed financial amounts and inter-event gaps with frequent structural missingness (such as network-only sessions without GPS, non-transfer events without amounts, and cold-start subjects) and discrete authentication/beneficiary indicators. Parametric Gaussian density estimators (such as standard Mahalanobis distance) fail under heavy tails and distort missing-versus-inapplicable semantics when zero-imputed. Prior to formal benchmarking, we therefore freeze a distribution-free robust Median + Scaled-MAD (`1.4826 * MAD`) upper-tail z-score over present continuous observable features combined with Laplace-smoothed empirical negative-log-likelihood surprise over discrete observable risk flags, fitted strictly on eligible benign `train` histories (`n = 5,806`). Missing and inapplicable features are excluded via explicit presence masks rather than coerced to zero. The bounded score `1 - exp(-(0.65 * mean_surprise + 0.35 * max_surprise) / 2.5)` is explicitly documented as an unsupervised anomaly score (never a fraud probability; Brier score inapplicable), with `z_clip` and operating threshold chosen strictly on `validation`.

## Registered model summary

| Model ID | Family | Status | Disposition | Comparison baseline |
|---|---|---|---|---|
| `BASE-RULE-TRAVEL-V1` | Rule — deterministic ADR-13/T04 travel & session heuristics v1 | Implemented (rev `12`) | **Evaluated with limitations** | Reference rule baseline (`<= 50` alerts/1k benign) |
| `BASE-STAT-ROBUST-MAD-V1` | Statistical — robust median/MAD + discrete NLL anomaly score v1 | Implemented (rev `12`) | **Evaluated with limitations** | `BASE-RULE-TRAVEL-V1` at matched review budget |
| `BASE-TAB-LOGREG-V1` | Classical — L2-regularized tabular logistic regression v1 | Implemented (rev `12`) | **Evaluated with limitations** | `BASE-RULE-TRAVEL-V1` & `BASE-STAT-ROBUST-MAD-V1` at matched budget |
| `NEURAL-LSTM-AE-V1` | Neural — masked Seq2Seq LSTM Autoencoder (PyTorch CPU v1) | Implemented (rev `13`, 3 seeds) | **Evaluated with limitations** | `BASE-RULE-TRAVEL-V1`, `BASE-STAT-ROBUST-MAD-V1`, `BASE-TAB-LOGREG-V1` at matched budget |
| `NEURAL-CAUSAL-TCN-V1` | Neural — residual causal dilated 1D TCN multi-label (PyTorch CPU v1) | Implemented (rev `13`, 3 seeds) | **Evaluated with limitations** | `BASE-RULE-TRAVEL-V1`, `BASE-STAT-ROBUST-MAD-V1`, `BASE-TAB-LOGREG-V1`, `NEURAL-LSTM-AE-V1` |

## Model record — BASE-RULE-TRAVEL-V1

| Field | Entry |
|---|---|
| Model identifier | `BASE-RULE-TRAVEL-V1` (variant `adr13-travel-session-rules`, rev `12`; predecessor: None — initial Phase 12 baseline) |
| Model family | Rule — deterministic ADR-13/T04 travel & session heuristics v1 |
| Research objective | Establish deterministic observable-only reference workload and missed-incident baseline at `decision_at = available_at` without fabricating physical travel from VPN or network IP observations. |
| Implementation status | Implemented (rev `12`); selected `speed_threshold_mps = 35.0`, operating threshold `0.4000` on validation. |
| Dataset and split references | `GFT-SYNTH-P11-DEV-100C-30D` v1.0.0 (manifest `77e1ca5982f7`); `train = 5,841`, `val = 1,102`, `cal = 869`, `test = 1,601`, `cust_holdout = 2,061`, `unseen_scen = 38`; `T06 = True`, offline/online parity `True`. |
| Experiment references | Protocol `GFT-BENCH-P12-V1` (`bench-1.0`), validation-only tuning (`3` predefined trials), 200x `composite_subject` bootstrap (`seed = 120120`), artifact SHA-256 `24c75fad35c264c71d613b05ad764b7a81bd6ddee78e3eb081df8343cae98bd8`. |
| Evaluation metrics | Non-train eval (`n = 5,668`, `pos = 58`): `PR-AUC = 0.1417` (`95% CI [0.0558, 0.2269]`), `P = 0.3333`, `R = 0.3793` (`CI [0.2927, 0.4741]`), `F1 = 0.3548`, `11.76` alerts/1k benign, `coverage = 1.00`, `Brier = N/A` (rule severity); Test (`n = 1,601`, `pos = 4`): `PR-AUC = 0.0436`, `R = 0.2500`; Customer-disjoint (`n = 2,061`, `pos = 16`): `PR-AUC = 0.1710`, `R = 0.3750`; Unseen-scenario (`n = 38`, `pos = 22`): `PR-AUC = 0.9202`, `R = 0.4091`; Subgroups: `established_vpn_users` FCR `0.0000` (`0/624`), `valid_travel_without_fraud` FCR `0.0000` (`0/7`), `new_beneficiary_transfers` FCR `0.0615` (`37/602`); median latency `0.788 us/event`. |
| Comparison baseline | Reference rule baseline; matched budget `<= 50` alerts/1k benign. |
| Evaluation outcome | **Evaluated with limitations** — Completed on synthetic Phase 11 `dev_baseline` under frozen Phase 12 protocol (Reviewer role: Research Reviewer, `2026-12-30`). |
| Failure reason | Not applicable — evaluation completed. |
| Known limitations | Strictly synthetic benchmark; fixed heuristic weights cannot learn multi-event sequence patterns or cross-account topologies; severity score is not a calibrated probability; `identity_compromise` had `0` non-train episodes at `100c × 30d` scale. |
| Negative results | Low event-level recall (`22/58 = 37.9%`) and `6.15%` false-challenge rate on legitimate `new_beneficiary_transfers` (`37/602`, `95% CI [0.0417, 0.0796]`); `familiar_device_compromise` event recall was only `26.7%` (`4/15`). |
| Reproducibility status | Deterministic pure-Python `cpu-only` replay verified (`result_sha256 = d4ad88cacce27f7e2db13fa9640cafd952663105ed08862cdfb24ebc2e698790`); bit-for-bit offline/online feature parity (`True`); `T06` verified (`True`). |
| Figures and tables | [PHASE_12_REPORT.md](../delivery/PHASE_12_REPORT.md) (Baseline comparison, Per-incident family, and Subgroup tables) |

## Model record — NEURAL-LSTM-AE-V1

| Field | Entry |
|---|---|
| Model identifier | `NEURAL-LSTM-AE-V1` (variant `masked-seq2seq-lstm-ae-l32`, rev `13`; predecessor: `BASE-STAT-ROBUST-MAD-V1`) |
| Model family | Neural — masked Seq2Seq LSTM Autoencoder (`torch==2.16.0+cpu`, `hidden=32`, `latent=12`, `19,613` params) |
| Research objective | Evaluate whether unsupervised recurrent reconstruction over 32-event causal histories with explicit missingness and time-gap encodings detects unknown deviations without incident labels during training. |
| Implementation status | Implemented (rev `13`); trained on `5,806` benign train 32-event windows across 3 seeds (`1301`, `1302`, `1303`), `8` epochs, `lr = 0.005`; representative seed `1302` validation threshold `0.4373`. |
| Dataset and split references | `GFT-SYNTH-P11-DEV-100C-30D` v1.0.0 (manifest `77e1ca5982f7`); benign train `5,806`, `val = 1,102`, `cal = 869`, `test = 1,601`, `cust_holdout = 2,061`, `unseen_scen = 38`; `T06 = True`, offline/online parity `True`. |
| Experiment references | Protocol `GFT-BENCH-P12-V1`, `cpu-only` (`cpu_threads = 2`, `num_workers = 0`), 3 seeds `(1301, 1302, 1303)`, mean fit `5.96 s`, max RSS `927.8 MiB`, rep `SafeModelArtifact` SHA-256 `5d7c7b8f80d3` (phase result SHA-256 `18695d3fdaaa`). |
| Evaluation metrics | Separable sanity check: loss `0.5516 -> 0.0537`, `PR-AUC = 1.0000`. Realistic 3-seed `non_train_eval` (`n = 5,668`, `pos = 58`): `PR-AUC = 0.0299 ± 0.0028` (seed `1301`: `0.0284`, `1302`: `0.0282`, `1303`: `0.0332`), mean `R = 0.1034`, mean `F1 = 0.0609`, mean `24.60` alerts/1k benign, `Brier = N/A` (unsupervised anomaly). Rep seed `1302`: `Test PR-AUC = 0.0156`, `Cust-disjoint PR-AUC = 0.1376`, `Unseen-scen PR-AUC = 0.5741` (`R = 0.0000`); Subgroups: `established_vpn_users` FCR `0.0337` (`21/624`), `missing_gps` FCR `0.0241` (`114/4,730`), `valid_travel_without_fraud` FCR `0.0000` (`0/7`); latency p50 `323.9 us/event`, p95 `430.3 us/event`. |
| Comparison baseline | `BASE-RULE-TRAVEL-V1`, `BASE-STAT-ROBUST-MAD-V1`, and `BASE-TAB-LOGREG-V1` at matched budget `<= 50` alerts/1k benign. |
| Evaluation outcome | **Evaluated with limitations** — Exceeded sanity checks (`PR-AUC = 1.0000`) and revealed realistic-data limitations across 3 seeds (Reviewer role: Research Reviewer, `2026-12-30`). |
| Failure reason | Not applicable — evaluation completed (negative realistic-data result preserved). |
| Known limitations | Strictly synthetic benchmark; unsupervised reconstruction error is not a fraud probability (Brier inapplicable); single-subject 32-event windows cannot see cross-account rings; high-variance benign features dominate unguided reconstruction error. |
| Negative results | Underperformed all three Phase 12 baselines on realistic `non_train_eval` (`PR-AUC = 0.0299` vs `0.1712` for `BASE-STAT-ROBUST-MAD-V1` and `0.1417` for `BASE-RULE-TRAVEL-V1`), triggered `3.37%` (`21/624`) false challenges on legitimate `established_vpn_users`, and missed all episodes of `inconsistent_device_observations` (`0/1`) and `coordinated_accounts` (`0/2`). |
| Reproducibility status | Deterministic `cpu-only` PyTorch `2.16.0+cpu` 3-seed run; non-pickle `SafeModelArtifact` verified with SHA-256 tamper rejection. |
| Figures and tables | [PHASE_13_REPORT.md](../delivery/PHASE_13_REPORT.md) and [MODEL_CARD_PHASE13.md](MODEL_CARD_PHASE13.md) |

## Model record — NEURAL-CAUSAL-TCN-V1

| Field | Entry |
|---|---|
| Model identifier | `NEURAL-CAUSAL-TCN-V1` (variant `residual-causal-dilated-tcn-multilabel-l32`, rev `13`; predecessor: `BASE-TAB-LOGREG-V1`) |
| Model family | Neural — residual causal dilated 1D TCN multi-label (`torch==2.16.0+cpu`, `channels=32`, `kernel=3`, `dilations=[1,2,4,8]`, `30,205` params) |
| Research objective | Evaluate whether causal dilated convolutions over 32-event point-in-time histories trained on 6 multi-label threat heads plus overall incident target improve detection over single-event tabular and unsupervised sequence models without future leakage. |
| Implementation status | Implemented (rev `13`); trained on `5,841` train 32-event windows across 3 seeds (`1301`, `1302`, `1303`), `10` epochs, `lr = 0.004`; representative seed `1301` validation threshold `0.9231`. |
| Dataset and split references | `GFT-SYNTH-P11-DEV-100C-30D` v1.0.0 (manifest `77e1ca5982f7`); `train = 5,841` (`35` pos), `val = 1,102`, `cal = 869`, `test = 1,601`, `cust_holdout = 2,061`, `unseen_scen = 38`; `T06 = True`, TCN causal future-perturbation max diff `1.91e-06`. |
| Experiment references | Protocol `GFT-BENCH-P12-V1`, `cpu-only` (`cpu_threads = 2`, `num_workers = 0`), 3 seeds `(1301, 1302, 1303)`, mean fit `15.66 s`, max RSS `927.8 MiB`, rep `SafeModelArtifact` SHA-256 `08365ded2c45` (phase result SHA-256 `18695d3fdaaa`). |
| Evaluation metrics | Separable sanity check: loss `1.5165 -> 0.0029`, `PR-AUC = 1.0000`, multi-label mean `PR-AUC = 1.0000`. Realistic 3-seed `non_train_eval` (`n = 5,668`, `pos = 58`): `PR-AUC = 0.7095 ± 0.0070` (seed `1301`: `0.7152`, `1302`: `0.7115`, `1303`: `0.7017`), mean `R = 0.3736`, mean `F1 = 0.5337`, mean `4.04` alerts/1k benign, rep `Brier = 0.0049` (uncalibrated). Rep seed `1301`: `Test PR-AUC = 1.0000`, `Cust-disjoint PR-AUC = 0.5593`, `Unseen-scen PR-AUC = 0.9713` (`R = 0.3182`, `2/2` episodes); Subgroups: `0.0000` FCR across `established_vpn_users` (`0/624`), `missing_gps` (`0/4,730`), `valid_travel_without_fraud` (`0/7`), and `new_beneficiary_transfers` (`0/602`); latency p50 `507.6 us/event`, p95 `572.1 us/event`. |
| Comparison baseline | `BASE-RULE-TRAVEL-V1`, `BASE-STAT-ROBUST-MAD-V1`, `BASE-TAB-LOGREG-V1`, and `NEURAL-LSTM-AE-V1` at matched budget `<= 50` alerts/1k benign. |
| Evaluation outcome | **Evaluated with limitations** — Exceeded sanity checks and showed consistent 3-seed synthetic ranking lift while exposing multi-label tail gaps (Reviewer role: Research Reviewer, `2026-12-30`). |
| Failure reason | Not applicable — evaluation completed. |
| Known limitations | Strictly synthetic benchmark; output probabilities are uncalibrated pending Phase 16 calibration; sparse validation positives (`n = 9`) cause recall variance across seeds (`0.293–0.448`); single-subject windows cannot see cross-account topologies; `identity_compromise` had `0` non-train episodes at `100c × 30d`. |
| Negative results | Missed all episodes of `inconsistent_device_observations` (`0/1`, `0/5` evs; threat head `PR-AUC = 0.0084`) and `unusual_transfer_activity` (`0/1`, `0/8` evs; threat head `PR-AUC = 0.2511`) at validation threshold `0.9231`; specific `coordinated_accounts` threat head achieved only `PR-AUC = 0.0674` (excluded from training as unseen holdout). |
| Reproducibility status | Deterministic `cpu-only` PyTorch `2.16.0+cpu` 3-seed run; non-pickle `SafeModelArtifact` verified with SHA-256 tamper rejection. |
| Figures and tables | [PHASE_13_REPORT.md](../delivery/PHASE_13_REPORT.md) and [MODEL_CARD_PHASE13.md](MODEL_CARD_PHASE13.md) |

## Model record — BASE-STAT-ROBUST-MAD-V1

| Field | Entry |
|---|---|
| Model identifier | `BASE-STAT-ROBUST-MAD-V1` (variant `robust-mad-discrete-nll`, rev `12`; predecessor: None — initial frozen statistical baseline) |
| Model family | Statistical — robust median/MAD + discrete NLL anomaly score v1 |
| Research objective | Provide a distribution-free unsupervised statistical anomaly baseline fitted strictly on benign `train` histories with explicit missingness masks, matched on validation alert budget. |
| Implementation status | Implemented (rev `12`); fitted on `5,806` benign train events; selected `z_clip = 6.0`, operating threshold `0.554747` on validation. |
| Dataset and split references | `GFT-SYNTH-P11-DEV-100C-30D` v1.0.0 (manifest `77e1ca5982f7`); `train = 5,841` (`5,806` benign fitted), `val = 1,102`, `cal = 869`, `test = 1,601`, `cust_holdout = 2,061`, `unseen_scen = 38`; `T06 = True`, offline/online parity `True`. |
| Experiment references | Protocol `GFT-BENCH-P12-V1` (`bench-1.0`), validation-only tuning (`3` predefined `z_clip` trials), 200x `composite_subject` bootstrap (`seed = 120120`), artifact SHA-256 `329b4cc137678a2661c48f9864c244801b98ac474d8427cb28df00b4fca813c5`. |
| Evaluation metrics | Non-train eval (`n = 5,668`, `pos = 58`): `PR-AUC = 0.1712` (`95% CI [0.0699, 0.3264]`), `P = 0.2752`, `R = 0.5172` (`CI [0.4052, 0.6111]`), `F1 = 0.3593`, `19.43` alerts/1k benign, `coverage = 1.00`, `Brier = N/A` (unsupervised anomaly score); Test (`n = 1,601`, `pos = 4`): `PR-AUC = 0.2000`, `R = 1.0000`; Customer-disjoint (`n = 2,061`, `pos = 16`): `PR-AUC = 0.4065`, `R = 0.6250`; Unseen-scenario (`n = 38`, `pos = 22`): `PR-AUC = 0.6831`, `R = 0.2727`; Subgroups: `established_vpn_users` FCR `0.0096` (`6/624`), `valid_travel_without_fraud` FCR `0.2857` (`2/7`), `new_beneficiary_transfers` FCR `0.0183` (`11/602`); median latency `3.967 us/event`. |
| Comparison baseline | `BASE-RULE-TRAVEL-V1` at matched budget `<= 50` alerts/1k benign. |
| Evaluation outcome | **Evaluated with limitations** — Completed on synthetic Phase 11 `dev_baseline` under frozen Phase 12 protocol (Reviewer role: Research Reviewer, `2026-12-30`). |
| Failure reason | Not applicable — evaluation completed. |
| Known limitations | Strictly synthetic benchmark; unsupervised anomaly score is not a fraud probability (Brier score inapplicable); marginal feature surprise ignores cross-feature covariance and temporal sequence dynamics; `identity_compromise` had `0` non-train episodes at `100c × 30d` scale. |
| Negative results | Higher alert volume (`19.43` vs `11.76` alerts/1k benign for rules) and elevated false challenges on benign rare behavior: `28.57%` (`2/7`) on `valid_travel_without_fraud` and `0.96%` (`6/624`) on `established_vpn_users`; lower event recall on `inconsistent_device_observations` (`1/5 = 20.0%`) and `coordinated_accounts` (`6/22 = 27.3%`). |
| Reproducibility status | Deterministic pure-Python `cpu-only` replay verified (`result_sha256 = d4ad88cacce27f7e2db13fa9640cafd952663105ed08862cdfb24ebc2e698790`); bit-for-bit offline/online feature parity (`True`); `T06` verified (`True`). |
| Figures and tables | [PHASE_12_REPORT.md](../delivery/PHASE_12_REPORT.md) (Baseline comparison, Per-incident family, and Subgroup tables) |

## Model record — NEURAL-LSTM-AE-V1

| Field | Entry |
|---|---|
| Model identifier | `NEURAL-LSTM-AE-V1` (variant `masked-seq2seq-lstm-ae-l32`, rev `13`; predecessor: `BASE-STAT-ROBUST-MAD-V1`) |
| Model family | Neural — masked Seq2Seq LSTM Autoencoder (`torch==2.16.0+cpu`, `hidden=32`, `latent=12`, `19,613` params) |
| Research objective | Evaluate whether unsupervised recurrent reconstruction over 32-event causal histories with explicit missingness and time-gap encodings detects unknown deviations without incident labels during training. |
| Implementation status | Implemented (rev `13`); trained on `5,806` benign train 32-event windows across 3 seeds (`1301`, `1302`, `1303`), `8` epochs, `lr = 0.005`; representative seed `1302` validation threshold `0.4373`. |
| Dataset and split references | `GFT-SYNTH-P11-DEV-100C-30D` v1.0.0 (manifest `77e1ca5982f7`); benign train `5,806`, `val = 1,102`, `cal = 869`, `test = 1,601`, `cust_holdout = 2,061`, `unseen_scen = 38`; `T06 = True`, offline/online parity `True`. |
| Experiment references | Protocol `GFT-BENCH-P12-V1`, `cpu-only` (`cpu_threads = 2`, `num_workers = 0`), 3 seeds `(1301, 1302, 1303)`, mean fit `5.96 s`, max RSS `927.8 MiB`, rep `SafeModelArtifact` SHA-256 `5d7c7b8f80d3` (phase result SHA-256 `18695d3fdaaa`). |
| Evaluation metrics | Separable sanity check: loss `0.5516 -> 0.0537`, `PR-AUC = 1.0000`. Realistic 3-seed `non_train_eval` (`n = 5,668`, `pos = 58`): `PR-AUC = 0.0299 ± 0.0028` (seed `1301`: `0.0284`, `1302`: `0.0282`, `1303`: `0.0332`), mean `R = 0.1034`, mean `F1 = 0.0609`, mean `24.60` alerts/1k benign, `Brier = N/A` (unsupervised anomaly). Rep seed `1302`: `Test PR-AUC = 0.0156`, `Cust-disjoint PR-AUC = 0.1376`, `Unseen-scen PR-AUC = 0.5741` (`R = 0.0000`); Subgroups: `established_vpn_users` FCR `0.0337` (`21/624`), `missing_gps` FCR `0.0241` (`114/4,730`), `valid_travel_without_fraud` FCR `0.0000` (`0/7`); latency p50 `323.9 us/event`, p95 `430.3 us/event`. |
| Comparison baseline | `BASE-RULE-TRAVEL-V1`, `BASE-STAT-ROBUST-MAD-V1`, and `BASE-TAB-LOGREG-V1` at matched budget `<= 50` alerts/1k benign. |
| Evaluation outcome | **Evaluated with limitations** — Exceeded sanity checks (`PR-AUC = 1.0000`) and revealed realistic-data limitations across 3 seeds (Reviewer role: Research Reviewer, `2026-12-30`). |
| Failure reason | Not applicable — evaluation completed (negative realistic-data result preserved). |
| Known limitations | Strictly synthetic benchmark; unsupervised reconstruction error is not a fraud probability (Brier inapplicable); single-subject 32-event windows cannot see cross-account rings; high-variance benign features dominate unguided reconstruction error. |
| Negative results | Underperformed all three Phase 12 baselines on realistic `non_train_eval` (`PR-AUC = 0.0299` vs `0.1712` for `BASE-STAT-ROBUST-MAD-V1` and `0.1417` for `BASE-RULE-TRAVEL-V1`), triggered `3.37%` (`21/624`) false challenges on legitimate `established_vpn_users`, and missed all episodes of `inconsistent_device_observations` (`0/1`) and `coordinated_accounts` (`0/2`). |
| Reproducibility status | Deterministic `cpu-only` PyTorch `2.16.0+cpu` 3-seed run; non-pickle `SafeModelArtifact` verified with SHA-256 tamper rejection. |
| Figures and tables | [PHASE_13_REPORT.md](../delivery/PHASE_13_REPORT.md) and [MODEL_CARD_PHASE13.md](MODEL_CARD_PHASE13.md) |

## Model record — NEURAL-CAUSAL-TCN-V1

| Field | Entry |
|---|---|
| Model identifier | `NEURAL-CAUSAL-TCN-V1` (variant `residual-causal-dilated-tcn-multilabel-l32`, rev `13`; predecessor: `BASE-TAB-LOGREG-V1`) |
| Model family | Neural — residual causal dilated 1D TCN multi-label (`torch==2.16.0+cpu`, `channels=32`, `kernel=3`, `dilations=[1,2,4,8]`, `30,205` params) |
| Research objective | Evaluate whether causal dilated convolutions over 32-event point-in-time histories trained on 6 multi-label threat heads plus overall incident target improve detection over single-event tabular and unsupervised sequence models without future leakage. |
| Implementation status | Implemented (rev `13`); trained on `5,841` train 32-event windows across 3 seeds (`1301`, `1302`, `1303`), `10` epochs, `lr = 0.004`; representative seed `1301` validation threshold `0.9231`. |
| Dataset and split references | `GFT-SYNTH-P11-DEV-100C-30D` v1.0.0 (manifest `77e1ca5982f7`); `train = 5,841` (`35` pos), `val = 1,102`, `cal = 869`, `test = 1,601`, `cust_holdout = 2,061`, `unseen_scen = 38`; `T06 = True`, TCN causal future-perturbation max diff `1.91e-06`. |
| Experiment references | Protocol `GFT-BENCH-P12-V1`, `cpu-only` (`cpu_threads = 2`, `num_workers = 0`), 3 seeds `(1301, 1302, 1303)`, mean fit `15.66 s`, max RSS `927.8 MiB`, rep `SafeModelArtifact` SHA-256 `08365ded2c45` (phase result SHA-256 `18695d3fdaaa`). |
| Evaluation metrics | Separable sanity check: loss `1.5165 -> 0.0029`, `PR-AUC = 1.0000`, multi-label mean `PR-AUC = 1.0000`. Realistic 3-seed `non_train_eval` (`n = 5,668`, `pos = 58`): `PR-AUC = 0.7095 ± 0.0070` (seed `1301`: `0.7152`, `1302`: `0.7115`, `1303`: `0.7017`), mean `R = 0.3736`, mean `F1 = 0.5337`, mean `4.04` alerts/1k benign, rep `Brier = 0.0049` (uncalibrated). Rep seed `1301`: `Test PR-AUC = 1.0000`, `Cust-disjoint PR-AUC = 0.5593`, `Unseen-scen PR-AUC = 0.9713` (`R = 0.3182`, `2/2` episodes); Subgroups: `0.0000` FCR across `established_vpn_users` (`0/624`), `missing_gps` (`0/4,730`), `valid_travel_without_fraud` (`0/7`), and `new_beneficiary_transfers` (`0/602`); latency p50 `507.6 us/event`, p95 `572.1 us/event`. |
| Comparison baseline | `BASE-RULE-TRAVEL-V1`, `BASE-STAT-ROBUST-MAD-V1`, `BASE-TAB-LOGREG-V1`, and `NEURAL-LSTM-AE-V1` at matched budget `<= 50` alerts/1k benign. |
| Evaluation outcome | **Evaluated with limitations** — Exceeded sanity checks and showed consistent 3-seed synthetic ranking lift while exposing multi-label tail gaps (Reviewer role: Research Reviewer, `2026-12-30`). |
| Failure reason | Not applicable — evaluation completed. |
| Known limitations | Strictly synthetic benchmark; output probabilities are uncalibrated pending Phase 16 calibration; sparse validation positives (`n = 9`) cause recall variance across seeds (`0.293–0.448`); single-subject windows cannot see cross-account topologies; `identity_compromise` had `0` non-train episodes at `100c × 30d`. |
| Negative results | Missed all episodes of `inconsistent_device_observations` (`0/1`, `0/5` evs; threat head `PR-AUC = 0.0084`) and `unusual_transfer_activity` (`0/1`, `0/8` evs; threat head `PR-AUC = 0.2511`) at validation threshold `0.9231`; specific `coordinated_accounts` threat head achieved only `PR-AUC = 0.0674` (excluded from training as unseen holdout). |
| Reproducibility status | Deterministic `cpu-only` PyTorch `2.16.0+cpu` 3-seed run; non-pickle `SafeModelArtifact` verified with SHA-256 tamper rejection. |
| Figures and tables | [PHASE_13_REPORT.md](../delivery/PHASE_13_REPORT.md) and [MODEL_CARD_PHASE13.md](MODEL_CARD_PHASE13.md) |

## Model record — BASE-TAB-LOGREG-V1

| Field | Entry |
|---|---|
| Model identifier | `BASE-TAB-LOGREG-V1` (variant `l2-logreg-missingness-masks`, rev `12`; predecessor: None — initial supervised tabular baseline) |
| Model family | Classical — L2-regularized tabular logistic regression v1 |
| Research objective | Provide a simple supervised tabular comparator over point-in-time features and explicit missingness indicators with L2 regularization tuned strictly on validation. |
| Implementation status | Implemented (rev `12`); fitted on `5,841` train events (`35` positive); selected `l2 = 0.01`, `max_epochs = 60`, `lr = 0.15`, operating threshold `0.981977` on validation. |
| Dataset and split references | `GFT-SYNTH-P11-DEV-100C-30D` v1.0.0 (manifest `77e1ca5982f7`); `train = 5,841`, `val = 1,102`, `cal = 869`, `test = 1,601`, `cust_holdout = 2,061`, `unseen_scen = 38`; `T06 = True`, offline/online parity `True`. |
| Experiment references | Protocol `GFT-BENCH-P12-V1` (`bench-1.0`), validation-only tuning (`4` predefined `l2` trials), 200x `composite_subject` bootstrap (`seed = 120120`), artifact SHA-256 `c842942be7d67c933b343d03618c2fa461168680e340492201aa7f27a997e217`. |
| Evaluation metrics | Non-train eval (`n = 5,668`, `pos = 58`): `PR-AUC = 0.4697` (`95% CI [0.2169, 0.7014]`), `P = 0.5000`, `R = 0.2586` (`CI [0.0000, 0.4079]`), `F1 = 0.3409`, `5.35` alerts/1k benign, `coverage = 1.00`, `Brier = 0.0204` (uncalibrated probability); Test (`n = 1,601`, `pos = 4`): `PR-AUC = 1.0000`, `R = 1.0000`; Customer-disjoint (`n = 2,061`, `pos = 16`): `PR-AUC = 0.3804`, `R = 0.1875`; Unseen-scenario (`n = 38`, `pos = 22`): `PR-AUC = 0.8715`, `R = 0.0000`; Subgroups: `established_vpn_users` FCR `0.0000` (`0/624`), `valid_travel_without_fraud` FCR `0.0000` (`0/7`), `new_beneficiary_transfers` FCR `0.0066` (`4/602`); median latency `6.628 us/event`. |
| Comparison baseline | `BASE-RULE-TRAVEL-V1` & `BASE-STAT-ROBUST-MAD-V1` at matched budget `<= 50` alerts/1k benign. |
| Evaluation outcome | **Evaluated with limitations** — Completed on synthetic Phase 11 `dev_baseline` under frozen Phase 12 protocol (Reviewer role: Research Reviewer, `2026-12-30`). |
| Failure reason | Not applicable — evaluation completed. |
| Known limitations | Strictly synthetic benchmark; linear decision boundary on single-event point-in-time aggregates lacks temporal sequence memory and multi-account graph structure; output scores are uncalibrated probabilities pending Phase 16 calibration on the dedicated `calibration` partition; small positive counts in validation (`n = 9`) widen bootstrap CIs. |
| Negative results | Severe validation-threshold overfitting under sparse validation positives: despite strong ranking (`PR-AUC = 0.4697` overall, `0.8715` on `unseen_scenario_holdout`), the strict validation-chosen threshold (`0.981977`) yielded `0/22` (`0.0%`) recall on `unseen_scenario_holdout` (`coordinated_accounts`), `0/10` on `calibration`, `0/1` episodes on `inconsistent_device_observations`, and `0/1` on `unusual_transfer_activity`. |
| Reproducibility status | Deterministic pure-Python `cpu-only` replay verified (`result_sha256 = d4ad88cacce27f7e2db13fa9640cafd952663105ed08862cdfb24ebc2e698790`); bit-for-bit offline/online feature parity (`True`); `T06` verified (`True`). |
| Figures and tables | [PHASE_12_REPORT.md](../delivery/PHASE_12_REPORT.md) (Baseline comparison, Per-incident family, and Subgroup tables) |

## Model record — NEURAL-LSTM-AE-V1

| Field | Entry |
|---|---|
| Model identifier | `NEURAL-LSTM-AE-V1` (variant `masked-seq2seq-lstm-ae-l32`, rev `13`; predecessor: `BASE-STAT-ROBUST-MAD-V1`) |
| Model family | Neural — masked Seq2Seq LSTM Autoencoder (`torch==2.16.0+cpu`, `hidden=32`, `latent=12`, `19,613` params) |
| Research objective | Evaluate whether unsupervised recurrent reconstruction over 32-event causal histories with explicit missingness and time-gap encodings detects unknown deviations without incident labels during training. |
| Implementation status | Implemented (rev `13`); trained on `5,806` benign train 32-event windows across 3 seeds (`1301`, `1302`, `1303`), `8` epochs, `lr = 0.005`; representative seed `1302` validation threshold `0.4373`. |
| Dataset and split references | `GFT-SYNTH-P11-DEV-100C-30D` v1.0.0 (manifest `77e1ca5982f7`); benign train `5,806`, `val = 1,102`, `cal = 869`, `test = 1,601`, `cust_holdout = 2,061`, `unseen_scen = 38`; `T06 = True`, offline/online parity `True`. |
| Experiment references | Protocol `GFT-BENCH-P12-V1`, `cpu-only` (`cpu_threads = 2`, `num_workers = 0`), 3 seeds `(1301, 1302, 1303)`, mean fit `5.96 s`, max RSS `927.8 MiB`, rep `SafeModelArtifact` SHA-256 `5d7c7b8f80d3` (phase result SHA-256 `18695d3fdaaa`). |
| Evaluation metrics | Separable sanity check: loss `0.5516 -> 0.0537`, `PR-AUC = 1.0000`. Realistic 3-seed `non_train_eval` (`n = 5,668`, `pos = 58`): `PR-AUC = 0.0299 ± 0.0028` (seed `1301`: `0.0284`, `1302`: `0.0282`, `1303`: `0.0332`), mean `R = 0.1034`, mean `F1 = 0.0609`, mean `24.60` alerts/1k benign, `Brier = N/A` (unsupervised anomaly). Rep seed `1302`: `Test PR-AUC = 0.0156`, `Cust-disjoint PR-AUC = 0.1376`, `Unseen-scen PR-AUC = 0.5741` (`R = 0.0000`); Subgroups: `established_vpn_users` FCR `0.0337` (`21/624`), `missing_gps` FCR `0.0241` (`114/4,730`), `valid_travel_without_fraud` FCR `0.0000` (`0/7`); latency p50 `323.9 us/event`, p95 `430.3 us/event`. |
| Comparison baseline | `BASE-RULE-TRAVEL-V1`, `BASE-STAT-ROBUST-MAD-V1`, and `BASE-TAB-LOGREG-V1` at matched budget `<= 50` alerts/1k benign. |
| Evaluation outcome | **Evaluated with limitations** — Exceeded sanity checks (`PR-AUC = 1.0000`) and revealed realistic-data limitations across 3 seeds (Reviewer role: Research Reviewer, `2026-12-30`). |
| Failure reason | Not applicable — evaluation completed (negative realistic-data result preserved). |
| Known limitations | Strictly synthetic benchmark; unsupervised reconstruction error is not a fraud probability (Brier inapplicable); single-subject 32-event windows cannot see cross-account rings; high-variance benign features dominate unguided reconstruction error. |
| Negative results | Underperformed all three Phase 12 baselines on realistic `non_train_eval` (`PR-AUC = 0.0299` vs `0.1712` for `BASE-STAT-ROBUST-MAD-V1` and `0.1417` for `BASE-RULE-TRAVEL-V1`), triggered `3.37%` (`21/624`) false challenges on legitimate `established_vpn_users`, and missed all episodes of `inconsistent_device_observations` (`0/1`) and `coordinated_accounts` (`0/2`). |
| Reproducibility status | Deterministic `cpu-only` PyTorch `2.16.0+cpu` 3-seed run; non-pickle `SafeModelArtifact` verified with SHA-256 tamper rejection. |
| Figures and tables | [PHASE_13_REPORT.md](../delivery/PHASE_13_REPORT.md) and [MODEL_CARD_PHASE13.md](MODEL_CARD_PHASE13.md) |

## Model record — NEURAL-CAUSAL-TCN-V1

| Field | Entry |
|---|---|
| Model identifier | `NEURAL-CAUSAL-TCN-V1` (variant `residual-causal-dilated-tcn-multilabel-l32`, rev `13`; predecessor: `BASE-TAB-LOGREG-V1`) |
| Model family | Neural — residual causal dilated 1D TCN multi-label (`torch==2.16.0+cpu`, `channels=32`, `kernel=3`, `dilations=[1,2,4,8]`, `30,205` params) |
| Research objective | Evaluate whether causal dilated convolutions over 32-event point-in-time histories trained on 6 multi-label threat heads plus overall incident target improve detection over single-event tabular and unsupervised sequence models without future leakage. |
| Implementation status | Implemented (rev `13`); trained on `5,841` train 32-event windows across 3 seeds (`1301`, `1302`, `1303`), `10` epochs, `lr = 0.004`; representative seed `1301` validation threshold `0.9231`. |
| Dataset and split references | `GFT-SYNTH-P11-DEV-100C-30D` v1.0.0 (manifest `77e1ca5982f7`); `train = 5,841` (`35` pos), `val = 1,102`, `cal = 869`, `test = 1,601`, `cust_holdout = 2,061`, `unseen_scen = 38`; `T06 = True`, TCN causal future-perturbation max diff `1.91e-06`. |
| Experiment references | Protocol `GFT-BENCH-P12-V1`, `cpu-only` (`cpu_threads = 2`, `num_workers = 0`), 3 seeds `(1301, 1302, 1303)`, mean fit `15.66 s`, max RSS `927.8 MiB`, rep `SafeModelArtifact` SHA-256 `08365ded2c45` (phase result SHA-256 `18695d3fdaaa`). |
| Evaluation metrics | Separable sanity check: loss `1.5165 -> 0.0029`, `PR-AUC = 1.0000`, multi-label mean `PR-AUC = 1.0000`. Realistic 3-seed `non_train_eval` (`n = 5,668`, `pos = 58`): `PR-AUC = 0.7095 ± 0.0070` (seed `1301`: `0.7152`, `1302`: `0.7115`, `1303`: `0.7017`), mean `R = 0.3736`, mean `F1 = 0.5337`, mean `4.04` alerts/1k benign, rep `Brier = 0.0049` (uncalibrated). Rep seed `1301`: `Test PR-AUC = 1.0000`, `Cust-disjoint PR-AUC = 0.5593`, `Unseen-scen PR-AUC = 0.9713` (`R = 0.3182`, `2/2` episodes); Subgroups: `0.0000` FCR across `established_vpn_users` (`0/624`), `missing_gps` (`0/4,730`), `valid_travel_without_fraud` (`0/7`), and `new_beneficiary_transfers` (`0/602`); latency p50 `507.6 us/event`, p95 `572.1 us/event`. |
| Comparison baseline | `BASE-RULE-TRAVEL-V1`, `BASE-STAT-ROBUST-MAD-V1`, `BASE-TAB-LOGREG-V1`, and `NEURAL-LSTM-AE-V1` at matched budget `<= 50` alerts/1k benign. |
| Evaluation outcome | **Evaluated with limitations** — Exceeded sanity checks and showed consistent 3-seed synthetic ranking lift while exposing multi-label tail gaps (Reviewer role: Research Reviewer, `2026-12-30`). |
| Failure reason | Not applicable — evaluation completed. |
| Known limitations | Strictly synthetic benchmark; output probabilities are uncalibrated pending Phase 16 calibration; sparse validation positives (`n = 9`) cause recall variance across seeds (`0.293–0.448`); single-subject windows cannot see cross-account topologies; `identity_compromise` had `0` non-train episodes at `100c × 30d`. |
| Negative results | Missed all episodes of `inconsistent_device_observations` (`0/1`, `0/5` evs; threat head `PR-AUC = 0.0084`) and `unusual_transfer_activity` (`0/1`, `0/8` evs; threat head `PR-AUC = 0.2511`) at validation threshold `0.9231`; specific `coordinated_accounts` threat head achieved only `PR-AUC = 0.0674` (excluded from training as unseen holdout). |
| Reproducibility status | Deterministic `cpu-only` PyTorch `2.16.0+cpu` 3-seed run; non-pickle `SafeModelArtifact` verified with SHA-256 tamper rejection. |
| Figures and tables | [PHASE_13_REPORT.md](../delivery/PHASE_13_REPORT.md) and [MODEL_CARD_PHASE13.md](MODEL_CARD_PHASE13.md) |
