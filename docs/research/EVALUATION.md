# Evaluation protocol

Use the [research registers](REPORT_PROTOCOL.md) for every comparison and preserve negative results for Phase 39. Freeze the question and decision budget before the final test. An example research comparison is precision at a matched incident recall with an upper bound on daily reviews. The institution later sets real operating constraints. No benchmark or production result is claimed.

## Splits

For the proposed 90-day run, an illustrative chronological split uses days 1–54 for fitting, 55–66 for selection, 67–75 for calibration and threshold choice, and 76–90 for final evaluation. Purge overlapping target windows, embargo labels beyond each cutoff and avoid splitting one incident across partitions. Disclose any historical context carried through when emulating existing customers. Use independent customer-disjoint, unseen-region, unseen-scenario and new-seed tests as separate comparisons. Generate more data if too few mature incidents support the estimate. Phase 11 implements this split, purge, embargo, reconciliation and quality audit pipeline under `src/geofintrust/datasets/` with a published synthetic [Data Card](DATA_CARD_PHASE11.md).

## Ablations

| Run | Change | What to compare |
|---|---|---|
| E0 | Fixed rule and tabular baselines | Reference workload and missed incidents |
| E1 | LSTM Autoencoder and TCN | Unsupervised versus supervised signal |
| E2 | Causal Transformer without spatial data | Temporal signal |
| E3 | Add observed geography only | Marginal spatial value |
| E4 | Add uncertainty and source masks | Main hypothesis against E3 |
| E5 | Remove device or financial modality in turn | Dependence on a single modality |
| E6 | Optional TranAD-inspired or temporal graph variant | Additional value versus cost |

Keep evaluation examples identical across comparable variants. Match relevant operating points on validation only. Report macro and per-type results. In each holdout report sample and incident counts and separate out unsupported segments.

## Measurements

- Report precision, recall, F1, average precision or explicitly defined PR-AUC, per-incident recall, detection delay, duplicate alerts and alerts per 1,000 benign sessions. Include a precision–recall curve and review-budget table.
- Measure challenged legitimate sessions divided by eligible legitimate sessions, separately for established VPN users, travellers, mobile networks, missing GPS and new customers. Report coverage and unavailable scores. Include a familiar-device compromise slice.
- For probability heads report Brier score and calibration plots. For unsupervised scores report alert thresholds and false alarms. Report variability across seeds and bootstrap by customer or incident where appropriate.
- Measure peak application memory, p95 and p99 end-to-end response latency at declared concurrency, feed lag, throughput and recovery time. Separate model latency from storage, authentication and policy time.
- For the assistant measure correct evidence references, factual support, appropriate abstention, handling of stale data, cross-case isolation and attempted prohibited actions. Score the same prompts with local inference off. Require zero unauthorized disclosures or unauthorized actions in the test suite. A passing test is limited to tested scenarios.

## Rare-event sanity check

In a hypothetical 100,000-event population with 100 fraud events, 90% recall detects 90. A 1% false-positive rate on the other 99,900 events generates 999 false alerts. Only 90 of 1,089 alerts are genuine, roughly 8.3%. This is why the study must report analyst workload and base rates alongside recall.

## Operational decision

Define credible minimum sample support, acceptable false challenges, minimum recall, latency ceiling and recovery behavior with the institution before unblinding test outcomes. If a candidate reduces false alerts by abstaining on most VPN users, report the coverage loss. Retain the incumbent when improvement is uncertain. Distinguish an unreviewed payment from a confirmed legitimate payment and allow delayed dispute labels to mature. Use a documented sample of unflagged cases where authorized to estimate missed fraud.

## Comparison admission

Before formal benchmarking in Phase 12, research must select and document a statistical anomaly baseline, justify its assumptions, specify the training population and freeze its score and threshold procedure. Register it alongside deterministic rules and classical comparators in the [model evaluation register](MODEL_EVALUATION_REGISTER.md) (structured per [the register template](../../templates/MODEL_EVALUATION_REGISTER.md)).

Phase 12 freezes protocol `GFT-BENCH-P12-V1` (`bench-1.0`) under `src/geofintrust/features/` and `src/geofintrust/benchmarks/`, sharing one pure point-in-time feature kernel (`feat-1.0`) between offline batches and online streaming replay (`T06`), freezing the statistical anomaly baseline `BASE-STAT-ROBUST-MAD-V1` (median + scaled MAD over present continuous features plus Laplace-smoothed discrete indicator surprise fitted strictly on benign `train` histories), and comparing it against deterministic travel/session rules (`BASE-RULE-TRAVEL-V1`) and L2-regularized tabular logistic regression (`BASE-TAB-LOGREG-V1`) with validation-only hyperparameter and threshold selection under a matched budget (`<= 50` alerts per 1,000 benign events) and 200-replicate subject-cluster 95% bootstrap intervals.

Predefine comparable hyperparameter search budgets, tuning trials, stopping criteria, training limits, evaluation windows, review volume and coverage constraints. Disclose deviations and avoid ranking incomparable runs. Predeclare seeds, the independent sampling unit, interval method and treatment of multiple comparisons. Report effect sizes and statistical uncertainty. Make no significance claim without supporting evidence. Record every model's disposition, including unsuccessful implementations, unavailable evaluations and negative results.
