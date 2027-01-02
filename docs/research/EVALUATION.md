# Evaluation protocol

Use the [research registers](REPORT_PROTOCOL.md) for every comparison and preserve negative results for Phase 39. Freeze the question and decision budget before the final test. An example research comparison is precision at a matched incident recall with an upper bound on daily reviews. The institution later sets real operating constraints. No benchmark or production result is claimed.

## Splits

For the proposed 90-day run, an illustrative chronological split uses days 1–54 for fitting, 55–66 for selection, 67–75 for calibration and threshold choice, and 76–90 for final evaluation. Purge overlapping target windows, embargo labels beyond each cutoff and avoid splitting one incident across partitions. Disclose any historical context carried through when emulating existing customers. Use independent customer-disjoint, unseen-region, unseen-scenario and new-seed tests as separate comparisons. Generate more data if too few mature incidents support the estimate. Phase 11 implements this split, purge, embargo, reconciliation and quality audit pipeline under `src/geofintrust/datasets/` with a published synthetic [Data Card](DATA_CARD_PHASE11.md).

## Ablations

| Run | Change | Status (ADR-24) | What to compare |
|---|---|---|---|
| E0 | Fixed rule and tabular baselines | Active (Phases 12, 16) | Reference workload and missed incidents |
| E1 | LSTM Autoencoder and TCN | Active (Phases 13, 16) | Unsupervised versus supervised signal |
| E2 | Causal Transformer without spatial data | `DEFERRED` (Phase 14) | Temporal signal (resumes after Phase 32 under separate authorization) |
| E3 | Add observed geography only | Reduced study in Phase 16 (`ABL-TCN-OBS-GEO-ONLY-V1`); full Transformer `DEFERRED` (Phase 15) | Marginal spatial value |
| E4 | Add uncertainty and source masks | Reduced study in Phase 16 (`ABL-TCN-GEO-UNCERT-V1`); full Transformer `DEFERRED` (Phase 15) | Main hypothesis against E3 |
| E5 | Remove device or financial modality in turn | Reduced study in Phase 16 (`ABL-TCN-NO-DEVICE-V1`, `ABL-TCN-NO-FINANCIAL-V1`); full Transformer `DEFERRED` (Phase 15) | Dependence on a single modality |
| E6 | Optional TranAD-inspired or temporal graph variant | TranAD `DEFERRED` (Phase 14); temporal graph `SKIPPED BY OWNER / OUT OF SCOPE` (Phase 36) | Additional value versus cost |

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

Phase 12 uses corrected protocol `bench-1.1` under `src/geofintrust/features/` and `src/geofintrust/benchmarks/`, sharing one pure point-in-time feature kernel (`feat-1.0`) between offline batches and online streaming replay (`T06`), freezing the statistical anomaly baseline `BASE-STAT-ROBUST-MAD-V1` (median + scaled MAD over present continuous features plus Laplace-smoothed discrete indicator surprise fitted strictly on benign `train` histories), and comparing it against deterministic travel/session rules (`BASE-RULE-TRAVEL-V1`) and L2-regularized tabular logistic regression (`BASE-TAB-LOGREG-V1`) with validation-only hyperparameter and threshold selection under a matched budget (`<= 50` alerts per 1,000 benign events) and 200-replicate subject-cluster 95% bootstrap intervals.

Predefine comparable hyperparameter search budgets, tuning trials, stopping criteria, training limits, evaluation windows, review volume and coverage constraints. Disclose deviations and avoid ranking incomparable runs. Predeclare seeds, the independent sampling unit, interval method and treatment of multiple comparisons. Report effect sizes and statistical uncertainty. Make no significance claim without supporting evidence. Record every model's disposition, including unsuccessful implementations, unavailable evaluations and negative results.

## Corrective protocol for synthetic replay

Revision `bench-1.1` supersedes the earlier benchmark. It is a retrospective correction. Freeze any new trial before measurement. Eligibility for training, validation or calibration requires the last observation plus the embargo and the episode adjudication time to fall by the same cutoff. Preserve both customer and unseen-scenario participant histories outside development. A geographic evaluation requires a separate fit. Report new-seed results only for an independently generated release.

Use validation alone for hyperparameters and threshold selection. Score ties enter the precision-recall curve as a group. Report stepwise average precision. The review budget counts all alerts per 1,000 benign events. A threshold of `1.000001` disables alerts if either class is absent or no useful threshold meets the budget. A single-class slice has undefined discrimination. Its numeric placeholder must be excluded from comparisons. Display class counts and suppress unsupported intervals.

Report the chronological test separately. The secondary `non_train_eval` union counts each eligible test or customer/scenario holdout event once and excludes calibration and validation. Overlapping slices cannot be added. Bootstrap by composite subject and report the count of usable draws. Per-family counts include concurrent labels, so family totals can exceed distinct episode counts. See the [corrected register](MODEL_EVALUATION_REGISTER.md).

## Prospective synthetic replay R2

**Frozen before fitting.** Assess whether each of the five registered models detects positive synthetic events at a validation-selected budget in three separate fits. No superiority or promotion gate depends on the result. The historical sparse dev split remains a negative control. The travel rule and robust MAD are fixed comparators. Retain the logistic model and both sequence models even when they lose. The ML research role executes the replay. Independent challenge and owner approval remain separate.

- Generate two disjoint synthetic populations, A and B, using generator 11.1 and approved public geography. Each uses seven isolated shards of 32 customers for 30 local days and four paired repetitions. Use distinct synthetic dataset and tenant namespaces and two fixed independent seed bundles. Use 16 training days, 6 validation days, 2 reserved calibration days and 6 final test days. Purge six hours at each boundary, retain atomic incidents and require 24 hours of maturity plus actual adjudication by each development cutoff.
- **A-customer** reserves the deterministic customer holdout. **A-region** refits each model separately, reserving every participant anchored by home or work in the designated unseen municipality. **B-customer** refits from scratch on the fresh population. Each fit also excludes the entire histories of scenario participants. For a fourth comparison, score B's entire eligible final chronological window with frozen A-customer fits, scalers and thresholds. This transfer evaluation uses no B tuning rows or targets for development.
- Check support before fitting. Require at least eight distinct incident episodes, five positive composite subjects and 100 negatives in each validation and chronological test slice and both separately reported population and region challenges. Otherwise stop and disclose the failed gate. These are engineering minima, insufficient for an operational claim. Report family support when sparse. No retries for performance, cherry-picking training seeds, threshold relaxation, class rebalancing of evaluation or changes to cutoffs after scoring.
- Freeze the default `bench-1.1` search grids and review budget of 50 alerts per 1,000 benign validation events. Run CPU-only at the default three neural initializations and fixed epoch counts. Use the same target rows across all five models. Profile 32 and 64 steps before the matched 32-step run. Report all chronological test runs, alert errors, prevalence and timing. Use the existing median validation representative for interval reporting. The independent sampling unit is the composite subject with 200 bootstrap draws at 95%. Average precision is stepwise with tied scores grouped. Retain disabled thresholds as negative results.
- Score the regional and customer experiments as distinct refits. The geographic definition is a synthetic customer anchor. Shared reference geography and travel contexts remain visible. In the transfer comparison only final-window targets are eligible and earlier B events serve solely as causal history. Never use retrospective targets in feature code. Allocation of regional customers may use private synthetic anchor metadata in evaluation code only.

### Support amendment R2a

R2 stopped before fitting. Across the two customer splits and A-region there were zero validation positives and respectively 12, 24 and 6 final positives. The deterministic pair schedule and full scenario-history exclusions cause sparse development support. Adding identical shards alone cannot move a scheduled event across a cutoff. For a new pre-fit support check use 16 shards of 24 customers and three paired repetitions, with 13/7/2/8 days. This reduces repeated use of the same participants by the reserved scenario and places two scheduled pairs in validation. Keep the two seed offsets, namespaces, support minima, purges, maturity, searches and evaluation rules fixed. Disclose the design change as informed by support only. No model was scored on the rejected design.

### Support amendment R2b

A alone rejected R2a before training. Customer validation supported seven episodes, regional validation zero and both chronological tests zero. In the generator, each repetition reserves another block of participants for the coordinated scenario. To keep full-history isolation, use one repetition on 20 independent shards of 22 subjects per population with a 17/5/2/6 day split. This schedules the fifth pair in validation and the seventh in final testing. Continue the R2 controls including the original geographic anchor. Apply the same minima before fitting. Family concentration limits interpretation.

### Support amendment R2c

R2b stopped at A's regional gate with four validation and six chronological test episodes. The full A customer split had 16 and 14. Preserve each existing shard draw policy, the original geography and both generator offsets. Use 48 isolated shards of 16 customers with one repetition and 8/3/1/3 days per shard. The shorter horizon bounds aggregate observations while adding independent participants. Increase only the permitted shard count to 48 within the existing overall subject and event caps. Retain the same rejection rule on both populations. All failed designs are support probes. Results apply only to this engineered distribution.

### Replay of R2c

Run the opt-in aggregate replay from the repository root in the approved CPU research environment. The two synthetic releases use separate tenant and dataset namespaces and independent generator offsets held in the local fixture. No additional installations or writes of events and weights are required.

```bash
OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=2 PYTHONPATH=src .venv/bin/python -B -u - <<'PYCODE'
import runpy
module = runpy.run_path("tests/test_phase13_sequence_models.py")
for fold, model, metrics in module["replay_supported_comparison"]():
    print(fold, model, metrics)
PYCODE
```

The measured replay used the release builder and the two default runners in the same order as this helper. The helper packages the support checks and aggregate extraction for subsequent reviews. For the compact control, load the module through the same command, create its compact release and call the default Phase 13 benchmark. Include all predeclared runs and read the representative flag before evaluating any ranking. Keep weights, generator state and row-level data private.

Use event-level precision and recall at the saved validation threshold. The frozen workload is 50 total alerts per 1,000 benign observations on validation. Log breaches after transfer with the original cutoff in place. The budget denominator excludes incident events. Score grouped average precision with 200 bootstrap samples by tenant and subject. Assess the supported chronological, subject and transfer results separately. The pooled family audit uses the unique union of test, reserved subjects and unseen-scenario events with development and purged cases excluded. Neither that audit nor earlier historical scripts select an architecture. Reserve operational review for the owner and independent reviewers.

## Frozen Phase 16 confirmatory protocol (P16-CONF-V1)

**Frozen before fitting · 2027-01-01 UTC.** Under [ADR-24](../decisions/DECISIONS.md#adr-24--revised-roadmap-scope-deferred-transformer-research-skipped-phases-and-local-only-phase-39-archive), Phase 16 evaluates the five registered Phase 12–13 models (`BASE-RULE-TRAVEL-V1`, `BASE-STAT-ROBUST-MAD-V1`, `BASE-TAB-LOGREG-V1`, `NEURAL-LSTM-AE-V1`, `NEURAL-CAUSAL-TCN-V1`) alongside a focused location-uncertainty ablation on fresh confirmatory synthetic populations, without building deferred Phase 14–15 Transformers. Prior R2c populations (`GFT-R2-A` offset 42 and `GFT-R2-B` offset 142) are treated as known historical evidence.

### Research questions and fresh holdout populations

1. **RQ1 (Confirmatory selection):** Across fresh chronological, customer-disjoint, unseen-region, unseen-scenario (`PAIR-08`), and frozen independent-population transfer holdouts under the validation budget (`<= 50` total alerts per 1,000 benign events), how do all five registered models perform, and does any candidate satisfy all predeclared lab-promotion gates?
2. **RQ2 (Location-uncertainty ablation):** Using `NEURAL-CAUSAL-TCN-V1` (selected pre-fit as the sole existing trainable supervised sequence model encoding temporal, device, financial, geographic, confidence, precision, availability, missingness, and proxy signals), does explicit uncertainty representation (Variant C) reduce false challenges for legitimate VPN users, mobile-network users, and travellers at matched recall and comparable coverage relative to no geography (Variant A) and observed geography without confidence or source-quality signals (Variant B), and how dependent is it on device (Variant D1) and financial (Variant D2) modalities?
3. **RQ3 (Calibration and carried-forward Phase 14 checks):** Are probability outputs calibrated (measured by Brier score and Expected Calibration Error `ECE` across 10 equal-width bins), does calibration-only post-hoc Platt scaling improve probability accuracy, and do models satisfy cold-start auditing, strict future-event perturbation invariance (`<= 1e-5`), and genuinely unseen incident family (`PAIR-08` `coordinated_accounts`) evaluation?

Generate two fresh, untouched synthetic populations via unchanged generator `11.1` and approved geography `GEO-NRW-MS-DO@2026.12.30-r1`: **P16-C** (`GFT-P16-C`, tenant prefix `SIM-P16-C`, `seed_offset = 242`) and **P16-D** (`GFT-P16-D`, tenant prefix `SIM-P16-D`, `seed_offset = 342`). Neither `P16-C` nor `P16-D` is scored or inspected for model tuning prior to protocol freeze.

#### Support amendment P16-CONF-V1a (pre-fit, zero models scored)

The initial `P16-CONF-V1` draft (`20` shards × `32` customers × `24` days × `3` paired replicates, `10 / 4 / 3 / 7` days) stopped cleanly at the pre-fit support gate BEFORE any model fitting or scoring (`0` models fitted or scored): `C-customer calibration` (`0` episodes), `C-region validation` (`5`), `C-region calibration` (`0`), `C-region test` (`4`), `D-customer calibration` (`0`), and `D-customer test` (`6`) fell below the `>= 8` episode floor because `replicates_per_pair = 3` reserved 15 of 32 subjects per shard for `PAIR-08` (`unseen_scenario_holdout`), colliding with `PAIR-02`–`PAIR-06` subjects under 1-indexed replicate scheduling.

Disclosed strictly as a support-only prospective amendment (zero models fitted or scored on the rejected design): **`P16-CONF-V1a`** retains the exact fresh namespaces and seed offsets (`GFT-P16-C` offset `242`, `GFT-P16-D` offset `342`), unchanged generator `11.1`, approved geography `GEO-NRW-MS-DO@2026.12.30-r1`, support minima (`>= 8` episodes, `>= 5` positive composite subjects, `>= 100` negatives across `train`, `validation`, `calibration`, `test`, `reserved`, and `C->D transfer`), 6-hour purges, 24-hour embargo, budget (`<= 50` total alerts/1k benign), search grids, neural seeds `(1301, 1302, 1303)`, ablation variants, and G1–G6 selection gates, while amending only the shard/horizon schedule to `48` isolated shards × `16` customers (`768` composite subjects per population), `20` local days, `1` paired replicate per shard, chronological split fractions `0.60 / 0.15 / 0.10` (`12 / 3 / 2 / 3` days for train / validation / calibration / test), and a `100,000`-event ceiling. This separates the four non-colliding pairs cleanly across `train` (`PAIR-01`), `validation` (`PAIR-05`), `calibration` (`PAIR-06`), and `test` (`PAIR-07`), providing mature positive support in every development and evaluation partition (including `calibration`). Because `PAIR-06` benign lookalikes (`36h` adjudication) fall in the calibration embargo boundary, strict `valid_travel_without_fraud` (`PAIR-06` benign) is expected to be empty on `non_train_eval` and must be reported as unsupported while `observed_legitimate_travel` (benign travel cohort + ADR-13 physical movement), `mobile_network_users`, and `established_vpn_users` carry full support. Family concentration across chronological partitions remains an explicit study limitation.

### Pre-fit support gates, blinding and uncertainty method

Run `verify_evaluation_binding()`, `leakage_audit.all_checks_passed`, `ledger_reconciliation.reconciled`, `T06` future-invariance, and offline/online parity before any feature or label join. Require at least `8` distinct positive episodes, `5` positive composite subjects, and `100` negatives in each of `validation`, `calibration`, `test`, `reserved` (`customer_disjoint_holdout` / `unseen_region_holdout`), and `C->D transfer` across `C-customer`, `C-region`, and `D-customer`. Record any failed support gate and any prospective amendment before fitting. Tune hyperparameters, thresholds (budget `<= 50` total alerts per 1,000 benign validation events), matched-recall operating points, and neural representative seeds strictly on `validation`. Fit post-hoc Platt calibrators strictly on `calibration` only. Score all final holdouts and `C->D transfer` once with frozen parameters, scalers, thresholds, and calibrators. Compute 95% confidence intervals using 200-replicate `composite_subject` cluster bootstrap; suppress intervals and rate claims when subgroup support is empty.

### Location-uncertainty ablation variants

Run all five variants on identical `P16-C` customer-fold and `C->D` transfer examples across 3 seeds `(1301, 1302, 1303)` (`L = 32`, 14 epochs, batch size 32, CPU-only) and register each ID under `T25`:

- **Variant A (`ABL-TCN-NO-GEO-V1`, 43 dims):** Removes all geographic values and masks (`physical_confidence`, `physical_precision_meters_log1p`, `observed_region_transition_count_24h`, `implied_min_physical_speed_mps_log1p`, `physical_position_present`, `network_endpoint_present`, `proxy_confirmed_or_possible`, `network_endpoint_seen_before`).
- **Variant B (`ABL-TCN-OBS-GEO-ONLY-V1`, 46 dims):** Adds only the 3 observed geographic values (`observed_region_transition_count_24h`, `implied_min_physical_speed_mps_log1p`, `network_endpoint_seen_before`) with no confidence, precision, availability, proxy/source-quality indicators, or geo missingness masks. Preserves the mandatory ADR-13/T04 invariant (network endpoints never produce physical speed).
- **Variant C (`ABL-TCN-GEO-UNCERT-V1`, 59 dims):** Full `seq-1.0` representation adding confidence, precision radius, physical/network availability, proxy indicator, and explicit missingness/inapplicability masks.
- **Variant D1 (`ABL-TCN-NO-DEVICE-V1`, 51 dims):** Removes device features and masks from Variant C (`prior_distinct_devices_count`, `observed_device_present`, `device_seen_before`, `device_changed_from_prev_event`).
- **Variant D2 (`ABL-TCN-NO-FINANCIAL-V1`, 45 dims):** Removes financial features and masks from Variant C (`amount_minor_log1p`, `amount_deviation_zscore`, `amount_ratio_to_prior_mean_log1p`, `prior_distinct_intents_10m`, `is_transfer_event`, `new_beneficiary_flag`, `beneficiary_familiar`).

### Predeclared lab-candidate selection gates (G1–G6)

Every registered candidate receives an explicit **`promote-for-lab`**, **`retain-for-research`**, or **`reject`** disposition. Qualification for **`promote-for-lab`** (freezing an artifact for Phase 17) requires passing all six gates without test retuning:

- **G1 (Integrity & causality):** Release integrity, `T06`, offline/online parity, and (for neural models) causal future-perturbation max diff `<= 1e-5` and safe non-pickle artifact roundtrip/tamper checks pass. Only runs with enforced, passing support gates and the frozen P16-CONF-V1a population, benchmark and sequence settings may produce a lab manifest. Exploratory runs report a blocked selection.
- **G2 (Workload stability):** Total alerts per 1,000 benign events `<= 50.0` on validation AND on all four confirmatory slices (`C-customer test`, `C-region test`, `D-customer test`, `C->D frozen transfer`), verified across both validation-selected representatives and all neural initializations (`seed_breaches`).
- **G3 (Detection floor):** On each fold's validation-selected representative, event recall `>= 0.25`, episode recall `>= 0.50`, and stepwise AP `>= 0.40` across all four confirmatory slices (`C-customer test`, `C-region test`, `D-customer test`, `C->D transfer`), plus episode recall `>= 0.25` on `C-customer` `unseen_scenario_holdout` (`PAIR-08`).
- **G4 (Subgroup safety & coverage):** On the `C-customer` validation-selected representative, coverage `= 1.0` and false-challenge rate `<= 0.05` on supported `established_vpn_users`, `mobile_network_users`, and `observed_legitimate_travel` slices on `C-customer` and `C->D transfer`.
- **G5 (Calibration & score honesty):** Score semantics accurately labelled (`rule_severity`, `unsupervised_anomaly`, `uncalibrated_probability`, or `calibrated_probability`); if promoted as a probability model, dedicated `calibration`-fitted Platt scaling on the `C-customer` representative must yield `ECE <= 0.05` on `C-customer test` and `C->D transfer` without degrading Brier score. The test and transfer assessments must share one verified calibrator and threshold. A rounded calibrated score that changes alert decisions on validation, test, pooled evaluation or transfer invalidates the operating point for promotion.
- **G6 (CPU resource bound):** Maximum median model-only single-event inference latency across fold representatives `<= 5,000 us` on CPU-only execution with bounded memory.

Non-qualifying candidates are assigned **`reject`** under the implemented Phase 16 rule when `mean confirmatory AP < 0.25` and `G3` fails, and **`retain-for-research`** otherwise (while remaining archived in `T25` and rerun as comparators under `ADR-24`). Independent technical review (`M-02`, `M-04`, `M-05`) recommended that before post-Phase-32 deferred research resumes, an explicit owner-approved ADR should (i) tighten the `reject` criterion for triple-gate failures (e.g., `NEURAL-LSTM-AE-V1`), (ii) align worst-seed vs representative-seed rules across `G2`–`G6`, (iii) separate false-positive workload (`FP / 1k benign`) from total alert capacity (`(TP+FP) / 1k benign`), and (iv) add `new_beneficiary_transfers` FCR to `G4`. If no candidate satisfies G1–G6, keep the Phase 16 promotion gate **BLOCKED** and identify the exact correction or evidence required; never force a winner.
