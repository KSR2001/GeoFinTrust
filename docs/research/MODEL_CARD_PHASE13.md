# Neural sequence model card (Phase 13)

This model card documents the Phase 13 CPU-only neural sequence models (`NEURAL-LSTM-AE-V1` and `NEURAL-CAUSAL-TCN-V1`) under the [deep learning design](DEEP_LEARNING.md), [evaluation protocol](EVALUATION.md), and [model evaluation register](MODEL_EVALUATION_REGISTER.md). All results are strictly **synthetic** (zero real customer data, zero empirical institutional detection claims).

## Intended use, owner and unsupported uses

- **Intended use:** Controlled synthetic research comparison of unsupervised recurrent reconstruction (`NEURAL-LSTM-AE-V1`) versus supervised causal dilated convolution (`NEURAL-CAUSAL-TCN-V1`) over matched 32-event point-in-time histories against Phase 12 rule, statistical, and tabular baselines.
- **Accountable role:** ML Research Owner / Independent Model Reviewer (synthetic phase).
- **Unsupported uses:** Production payment blocking, autonomous account freezing, identity verification overrides, calibrated fraud-probability reporting without Phase 16 calibration, or inference on real institutional customer feeds.

## Input rights, synthetic assumptions and source coverage

- **Dataset:** Synthetic Phase 11 release `GFT-SYNTH-P11-DEV-100C-30D` ([Data Card](DATA_CARD_PHASE11.md)) combining synthetic customer/banking/observation/incident streams with licensed public regional NRW geography (`dl-de/zero-2-0`, `ODbL-1.0`, `CC-BY-4.0`).
- **Observable-only boundary:** Inputs derive exclusively from `PointInTimeFeatureVector` (`feat-1.0`) admitted by `FeatureConsumerBoundary` with zero truth fields, zero future outcomes, and explicit missing/inapplicable masks.

## Corrected training and replay

Revision 13.1 uses sequences of 32 events and profiles lengths 32 and 64 before the matched training run. Histories use one tenant and subject. Occurrence and availability must both precede or equal the target cutoff. The scaler uses benign training observations. The LSTM uses benign training windows with explicit observation and padding masks. The TCN uses all eligible training labels. Each time step normalizes its own channels to preserve the causal prefix.

The default CPU-only run uses three fixed training seeds. The representative run is the median validation average precision with validation F1 and seed as tie breakers. The v2 JSON manifest binds the full inference configuration, scaler, threshold and exact weights. Only artifacts from the corrected implementation can be loaded. The digest checks consistency. Artifact origin requires separate verification.

### Corrected CPU control measurements

The corrected compact replay used the default configuration for all six fits and a separate separable fixture. Both evaluation average precisions and the TCN multilabel mean reached 1.0 on the separable fixture. Its maximum earlier-output change was zero. Weight restoration and modified-payload rejection passed. These checks cover implementation behavior.

| Compact run in fixed order | Initial training loss | Final training loss | Final validation loss | Peak process MiB |
|---|---:|---:|---:|---:|
| LSTM 1 | 0.923465 | 0.474340 | 0.550819 | 486.67 |
| LSTM 2 | 0.931570 | 0.445437 | 0.548783 | 486.67 |
| LSTM 3 | 0.916811 | 0.496144 | 0.563263 | 486.74 |
| TCN 1 | 1.034139 | 0.000677 | 5.757988 | 486.67 |
| TCN 2 | 1.181707 | 0.001091 | 5.770548 | 486.67 |
| TCN 3 | 0.981531 | 0.001409 | 5.419989 | 488.99 |

The compact profile used 365 training targets. At 32 and 64 steps, traced peaks were 10.48 and 20.53 MiB, and the respective LSTM and TCN one-epoch times were 0.128/0.219 and 0.171/0.318 seconds. Timing includes shared-workload variation and provides no service-level guarantee. Replay with `run_phase13_benchmark` on the default compact fixture. The compact test missed all eight positives across all six fits. TCN run 1 generated five false alerts. The 32-step setting stayed fixed for R2c.

### R2c neural duration and inference variability

The [supported comparison](MODEL_EVALUATION_REGISTER.md#r2c-supported-synthetic-comparison) covers 18 sequence fits with validation-only operating points, 32-step histories, 12 LSTM epochs and 14 TCN epochs. Each fit used the same batch size of 32. The runner profiled 512 training targets per fold. One-epoch times are in seconds with LSTM first and TCN second. Times include shared-workload variation.

| Fold | 32 steps, seconds | 64 steps, seconds | Neural runner including three runs of each architecture |
|---|---:|---:|---:|
| A customer including transfer scoring | 0.15 / 0.30 | 0.23 / 0.43 | 469.5 s |
| A regional refit | 0.13 / 0.29 | 0.22 / 0.40 | 254.8 s |
| B customer refit | 0.16 / 0.30 | 0.22 / 0.42 | 447.9 s |

The A customer LSTM training loops took 29.73–35.99 seconds and TCN loops took 81.99–90.43 seconds. Regional LSTM loops took 11.66–12.97 seconds and TCN loops 33.14–33.57 seconds. In the A customer comparison the representative median model-only inference times were 452 and 473 microseconds per event respectively. Regional values were 330 and 465. Peak process memory and losses above refer to the compact control. The aggregate R2c extract retained profile times, event detections and ranking measures. Use the [replay procedure](EVALUATION.md#replay-of-r2c) for additional diagnostics.

Across chronological tests, changing only initialization produced TCN recalls of 62.5–66.1% in A customer, 29.8–74.0% in A region and 54.5–58.7% in B customer. On frozen transfer all three TCN runs exceeded the validation workload limit. The reserved coordinated-accounts family has no positive training targets. Calibration lacks positive outcomes after eligibility checks. The corrected scores support synthetic research only.

### Independent R2c fit diagnostics

**2027-01-01 UTC · synthetic CPU-only review.** These measurements come from a fresh run of the [supported comparison](EVALUATION.md#replay-of-r2c). Each number after an architecture name identifies its position in the fixed configuration order. The same initialization order applies across folds. Frozen transfer reuses the A customer fit and has no separate training loss.

The LSTM reconstruction objective combines masked smooth L1 with binary cross-entropy weighted by 0.75. Its initial value covers all eligible benign training windows. The TCN uses positive-class-weighted binary cross-entropy, averaged over active outputs and rows. The overall event output is always active. Family outputs without positive training support receive zero weight. The TCN initial value covers the first 512 eligible targets or the entire training slice when smaller.

The last training value averages minibatch losses during the final epoch. The validation value uses the resulting weights on eligible validation histories. Each architecture has its own objective and scale. Use the three columns to interpret one training run at a time.

| Refit | Run | Initial training loss | Final training loss | Final validation loss |
|---|---|---:|---:|---:|
| A customer | LSTM 1 | 0.910706 | 0.327272 | 0.472676 |
| A customer | LSTM 2 | 0.916871 | 0.314794 | 0.465177 |
| A customer | LSTM 3 | 0.902917 | 0.338012 | 0.482959 |
| A customer | TCN 1 | 0.651765 | 0.001362 | 9.827760 |
| A customer | TCN 2 | 0.772113 | 0.008476 | 11.299335 |
| A customer | TCN 3 | 0.555839 | 0.004382 | 10.699281 |
| A region | LSTM 1 | 0.905728 | 0.373993 | 0.497889 |
| A region | LSTM 2 | 0.911275 | 0.370463 | 0.498707 |
| A region | LSTM 3 | 0.897980 | 0.387643 | 0.499627 |
| A region | TCN 1 | 0.651109 | 0.000047 | 6.522230 |
| A region | TCN 2 | 0.754331 | 0.000052 | 7.208941 |
| A region | TCN 3 | 0.565669 | 0.000071 | 6.389174 |
| B customer | LSTM 1 | 0.908700 | 0.319670 | 0.468890 |
| B customer | LSTM 2 | 0.915360 | 0.329046 | 0.468010 |
| B customer | LSTM 3 | 0.900613 | 0.343761 | 0.474745 |
| B customer | TCN 1 | 0.652580 | 0.018968 | 12.079185 |
| B customer | TCN 2 | 0.768065 | 0.008171 | 14.159358 |
| B customer | TCN 3 | 0.550473 | 0.002347 | 13.856885 |

All 18 fits reduced their training objective. All nine convolutional fits ended with validation loss above six and training loss below 0.02. On customer A the first convolutional run detected 201 of 304 positive test events. Its 47 false alerts raised workload to 56.34 alerts per thousand benign observations. With the regional split the representative detected 31 of 104 positives and used 20.43 alerts per thousand. The gap between fitting and validation loss warrants caution even when ranking quality is strong. The chronological comparison retains every initialization.

## Validation, test support and failure modes

The [evaluation register](MODEL_EVALUATION_REGISTER.md) records all three runs against the same three baselines. Both models missed all eight compact chronological test positives at their validation-selected thresholds. The larger development split lacked positive validation and test events. Sparse support, unsupported threat families and synthetic prevalence preclude deployment or promotion. Calibration and evaluation of real customers are outside this review.

On chronological testing the synthetic compact fixture contained eight positives across 103 events. All LSTM runs withheld alerts. Two TCN runs withheld alerts and the other challenged five benign events. The higher ranking score of one TCN run did not translate into recovered positives at the selected operating point.

## Resources and review

The compact benchmark profiled both sequence lengths on CPU. The earlier profile, threshold, per-family and subgroup tables in the [Phase 13 report](../delivery/PHASE_13_REPORT.md) describe the superseded revision. Use each corrected run's returned profiles, subgroup supports and incident denominators for its own comparison. No realistic-data advantage has been established.

## Monitoring, retraining and rollback triggers

- Research-only artifacts; not deployed to live operations. Retraining requires offline approved data splits, frozen protocol replay, independent validation, and Phase 16 calibration before any candidate promotion. Rollback reverts to deterministic rules (`DEMO-PAY@1` / `BASE-RULE-TRAVEL-V1`).

## Scope of approval and review date

- **Phase 13 review date:** 2027-01-01 UTC. Independent technical review passed with limitations for synthetic research. Both models remain experimental. The alert budget and regional error rates preclude promotion. See the [review record](../delivery/PHASE_13_REPORT.md#synthetic-research-closure).
- **Phase 16 confirmatory update (2027-01-02 UTC):** Both neural models were evaluated on fresh untouched confirmatory populations (`GFT-P16-C` and `GFT-P16-D`) under `P16-CONF-V1a` ([PHASE_16_REPORT.md](../delivery/PHASE_16_REPORT.md), [MODEL_EVALUATION_REGISTER.md](MODEL_EVALUATION_REGISTER.md#confirmatory-phase-16-selection-p16-conf-v1a)). Both remain **`retain-for-research`** (not promoted for Phase 17 lab use; `BASE-RULE-TRAVEL-V1` was promoted and frozen instead — see [MODEL_CARD_PHASE16.md](MODEL_CARD_PHASE16.md)):
  - **`NEURAL-LSTM-AE-V1`:** Failed predeclared gates `G2` (workload `138.6–177.1/1k` across all 9 fits due to `460–1,072` false alerts), `G3` (`AP = 0.303–0.382 < 0.40`), and `G4` (VPN FCR `18.95%` / `10.01%`, mobile FCR `6.49%` / `9.26%`, legitimate-travel FCR `6.50%` / `8.45%`). Training losses converged `0.90–0.91 -> 0.35–0.39` (val `0.43–0.46`). Score remains non-probability (`unsupervised_anomaly`). Unsuitable for lab promotion; retained strictly as a historical post-Phase-32 comparator.
  - **`NEURAL-CAUSAL-TCN-V1`:** Achieved the highest confirmatory ranking discrimination (`C-cust test AP = 0.9423`, `C->D transfer AP = 0.9421`, `C-reg AP = 0.7232`, `D-cust AP = 0.8138`), passed `G1`, `G3`, `G4` (all supported subgroup FCRs `<= 1.75%`), `G5` (Platt calibration `CAL-CAUSAL-TCN-PLATT-V1` fitted strictly on the calibration split reduced test ECE `0.0543 -> 0.0172`, Brier `0.0517 -> 0.0107`, transfer ECE `0.0540 -> 0.0197`, Brier `0.0504 -> 0.0162`), and `G6` (`p50 = 884.61 µs/event`), and served as the host model for the 5-variant × 3-seed focused location-uncertainty ablation (`0.0` causal future-perturbation diff across all 15 runs). However, it failed `G2` (`58.7–119.6` total alerts/1k benign on 8/9 fits) and exhibited severe logit overfitting (final training BCE `< 1.3e-4` vs validation BCE `5.75–15.41`, saturating validation thresholds at `1e-6` and causing seed `1301` on `D-customer` to drop to `AP = 0.3051`). Raw TCN outputs remain `uncalibrated_probability`; calibrated probability interpretation applies only through `CAL-CAUSAL-TCN-PLATT-V1`.
