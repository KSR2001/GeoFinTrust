# Model evaluation register

**Synthetic review · 2026-12-31 UTC.** The corrections to split membership, alert selection, average precision and sequence training invalidate the original comparison. Historical trial settings, subgroup counts and negative results remain in the [baseline report](../delivery/PHASE_12_REPORT.md) and [sequence report](../delivery/PHASE_13_REPORT.md). Each implementation has one record below. Reviewer roles are assigned to research and independent model review. As of 2027-01-01 UTC the owner has accepted the synthetic research decisions. All five candidates retain their research-only disposition.

## Corrected protocol

Run `bench-1.1` on the Phase 11 compact fixture using the default Phase 12 protocol and the Phase 13 default three-seed CPU configuration. Keep validation and calibration out of aggregate evaluation. Reserve customer and scenario participants throughout model selection. Use the same target events and the validation operating budget across all five candidates. The [evaluation protocol](EVALUATION.md) defines eligibility and score handling.

The synthetic compact release contains 1,295 events. After purges and participant reservations, training had 365 events with 6 positives, validation had 102 with 4 positives, and chronological testing had 103 with 8 positives. Counts refer to events, including multiple events from one episode. Average precision is the sum of precision times the increase in recall over distinct score thresholds. The test prevalence is 8/103.

## R2c supported synthetic comparison

**Synthetic replay · 2026-12-31 UTC.** See the [experiment design](EVALUATION.md#prospective-synthetic-replay-r2) for the frozen selection procedure and all three rejected support designs. The [data card](DATA_CARD_PHASE11.md#r2c-synthetic-populations-and-measured-support) gives the support and leakage checks for the two populations. Changing the design in response to counts was disclosed before training. The measured distribution concentrates test positives in a single scheduled pair for the development-eligible chronological tests. All five candidates remain research comparisons. Independent technical review passed with limitations. See the [closure evidence](../delivery/PHASE_13_REPORT.md#synthetic-research-closure).

**Table R2c-1. Chronological event detection at validation cutoffs.** A customer, A region and B customer are separate fits on their own eligible histories. Chronological test support is 304/4,706, 104/1,817 and 288/4,652 respectively. Transfer uses the A customer fits and frozen thresholds on all eligible B final targets including 912/9,276 positives. B contributes causal history only for its own scores. The B refit and transfer comparisons share some target events and have different denominators.

Travel, MAD and Logistic refer to the three registered baselines. LSTM and TCN runs use all three initializations in configuration order. A dagger marks the median validation AP representative. Validation F1 and initialization order break ties. Validation and test workload columns count **all alerts per 1,000 benign events**. Bold values exceed the validation limit of 50 after freezing the threshold. On the B chronological test the representative TCN recovered 169/288 positives and issued 28 false alerts. The comparison with the frozen transfer result combines a change in training population with a change in event mix.

AP is stepwise average precision with score ties grouped. TP and FP count positive detections and false alerts. Subtract TP from the positive count for misses and FP from benign support for correct rejections. Descriptive 95% AP intervals use the protocol's 200 requested bootstrap draws by composite subject. Draws without metric support are omitted. The independent replay supplied the previously omitted B customer and frozen transfer neural intervals. All 200 draws supported AP, precision and recall on the reported chronological, reserved and transfer slices. Repeated neural fits use the same test observations. Some episodes involve several subjects. Formal statistical superiority remains untested.

| Fit and model | Validation workload | AP | TP | FP | Precision | Recall | Test workload | 95% AP interval |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| A customer · Travel | 21.0 | 0.5418 | 129 | 35 | 0.787 | 0.424 | 37.26 | 0.492–0.589 |
| A customer · MAD | 7.9 | 0.4043 | 41 | 4 | 0.911 | 0.135 | 10.22 | 0.345–0.441 |
| A customer · Logistic | 19.7 | 0.2899 | 37 | 60 | 0.381 | 0.122 | 22.04 | 0.240–0.338 |
| A customer · LSTM1 | 15.8 | 0.2917 | 39 | 38 | 0.506 | 0.128 | 17.49 | 0.213–0.366 |
| A customer · LSTM2 | 49.8 | 0.2576 | 128 | 445 | 0.223 | 0.421 | **130.17** | 0.180–0.345 |
| A customer · LSTM3† | 49.2 | 0.2816 | 96 | 200 | 0.324 | 0.316 | **67.24** | 0.213–0.375 |
| A customer · TCN1† | 33.6 | 0.6989 | 201 | 47 | 0.810 | 0.661 | **56.34** | 0.650–0.743 |
| A customer · TCN2 | 41.7 | 0.6150 | 191 | 38 | 0.834 | 0.628 | **52.02** | 0.583–0.642 |
| A customer · TCN3 | 25.9 | 0.6593 | 190 | 41 | 0.823 | 0.625 | **52.48** | 0.609–0.700 |
| A region · Travel | 22.3 | 0.5188 | 42 | 12 | 0.778 | 0.404 | 31.52 | 0.442–0.586 |
| A region · MAD | 7.4 | 0.3799 | 16 | 1 | 0.941 | 0.154 | 9.92 | 0.298–0.434 |
| A region · Logistic | 10.9 | 0.2571 | 8 | 2 | 0.800 | 0.077 | 5.84 | 0.185–0.323 |
| A region · LSTM1† | 27.4 | 0.1638 | 13 | 38 | 0.255 | 0.125 | 29.77 | 0.079–0.262 |
| A region · LSTM2 | 46.9 | 0.2274 | 21 | 47 | 0.309 | 0.202 | 39.70 | 0.107–0.363 |
| A region · LSTM3 | 48.6 | 0.2413 | 24 | 67 | 0.264 | 0.231 | **53.12** | 0.128–0.341 |
| A region · TCN1† | 13.2 | 0.7134 | 31 | 4 | 0.886 | 0.298 | 20.43 | 0.556–0.803 |
| A region · TCN2 | 45.7 | 0.7532 | 71 | 35 | 0.670 | 0.683 | **61.88** | 0.667–0.835 |
| A region · TCN3 | 42.3 | 0.7661 | 77 | 47 | 0.621 | 0.740 | **72.39** | 0.646–0.858 |
| B customer · Travel | 19.3 | 0.5243 | 113 | 30 | 0.790 | 0.392 | 32.77 | 0.472–0.573 |
| B customer · MAD | 7.9 | 0.4239 | 58 | 3 | 0.951 | 0.201 | 13.98 | 0.372–0.469 |
| B customer · Logistic | 19.1 | 0.2746 | 34 | 38 | 0.472 | 0.118 | 16.50 | 0.221–0.335 |
| B customer · LSTM1 | 33.2 | 0.1753 | 27 | 51 | 0.346 | 0.094 | 17.87 | 0.117–0.259 |
| B customer · LSTM2† | 41.3 | 0.1986 | 31 | 85 | 0.267 | 0.108 | 26.58 | 0.133–0.290 |
| B customer · LSTM3 | 21.8 | 0.2223 | 29 | 27 | 0.518 | 0.101 | 12.83 | 0.130–0.314 |
| B customer · TCN1 | 25.9 | 0.5936 | 167 | 63 | 0.726 | 0.580 | **52.70** | 0.532–0.639 |
| B customer · TCN2† | 19.8 | 0.6148 | 169 | 28 | 0.858 | 0.587 | 45.14 | 0.584–0.637 |
| B customer · TCN3 | 11.6 | 0.5506 | 157 | 15 | 0.913 | 0.545 | 39.41 | 0.504–0.588 |
| Transfer · Travel | A fixed | 0.5504 | 313 | 39 | 0.889 | 0.343 | 42.09 | 0.522–0.580 |
| Transfer · MAD | A fixed | 0.3913 | 91 | 3 | 0.968 | 0.100 | 11.24 | 0.362–0.421 |
| Transfer · Logistic | A fixed | 0.4746 | 190 | 229 | 0.453 | 0.208 | **50.10** | 0.453–0.498 |
| Transfer · LSTM1 | A fixed | 0.2092 | 52 | 102 | 0.338 | 0.057 | 18.41 | 0.167–0.256 |
| Transfer · LSTM2 | A fixed | 0.1931 | 288 | 1213 | 0.192 | 0.316 | **179.46** | 0.157–0.233 |
| Transfer · LSTM3† | A fixed | 0.2076 | 243 | 716 | 0.253 | 0.266 | **114.66** | 0.168–0.251 |
| Transfer · TCN1† | A fixed | 0.5290 | 446 | 212 | 0.678 | 0.489 | **78.67** | 0.484–0.569 |
| Transfer · TCN2 | A fixed | 0.4212 | 377 | 167 | 0.693 | 0.413 | **65.04** | 0.375–0.454 |
| Transfer · TCN3 | A fixed | 0.4305 | 370 | 227 | 0.620 | 0.406 | **71.38** | 0.382–0.479 |

**Table R2c-2. Reserved histories across eligible dates.** Each cell gives AP, detected positives and false alerts. Neural columns use validation representatives. The independent replay supplied the previously missing customer neural cells.

The A region reservation contains 1,444 positives among 30,351 targets. It excludes the entire histories of people with a home or workplace in the reserved municipality from fitting and threshold selection. The separate customer reservations contain 414 positives among 8,631 A events and 420 among 8,977 B events. These slices include earlier observations and share some events with other challenges. Each fit excludes its reserved subjects from training, threshold selection and calibration.

| Reserved slice | Travel | MAD | Logistic | LSTM | TCN |
|---|---|---|---|---|---|
| A region | 0.3414 · 535 · 503 | 0.2956 · 190 · 77 | 0.2367 · 374 · 416 | 0.0943 · 74 · 892 | 0.3639 · 387 · 356 |
| A customer | 0.3511 · 157 · 141 | 0.3588 · 58 · 14 | 0.2530 · 120 · 270 | 0.1392 · 93 · 460 | 0.3882 · 183 · 265 |
| B customer | 0.3786 · 160 · 153 | 0.2998 · 57 · 42 | 0.2748 · 160 · 310 | 0.1061 · 39 · 585 | 0.5413 · 244 · 217 |

**Independent replay · 2027-01-01 UTC.** A separate automated reviewer rebuilt populations A and B, refitted all five candidates under the frozen protocol and compared all 36 rows of Table R2c-1 with the published values. AP, confusion counts, precision, recall and alert workload matched to the displayed precision. Previously recorded intervals also agreed. The rerun supplies the missing intervals, family results, reserved customer cells and [loss measurements](MODEL_CARD_PHASE13.md#independent-r2c-fit-diagnostics). The comparison uses synthetic events only.

**Table R2c-3. Incident detection in the combined secondary slice.** Each entry gives detected episodes divided by eligible episodes. Independent technical review regenerated both denominator tables on 2027-01-01 UTC. Columns represent identity compromise, suspicious session, new payee, inconsistent device observations, unusual transfer activity and coordinated accounts. An episode counts as detected if any eligible event triggers. The account-group head had no positive training targets. Detection here uses the overall event score. The pooled slice includes chronological test cases, reserved subjects and unseen-scenario events once each. Reserved histories can predate the chronological test. Groups overlap.

| Refit and model | Identity | Session | Payee | Device | Amount | Group |
|---|---:|---:|---:|---:|---:|---:|
| A customer Travel | 20/20 | 15/15 | 128/128 | 11/11 | 96/96 | 48/48 |
| A customer MAD | 12/20 | 10/15 | 63/128 | 11/11 | 39/96 | 13/48 |
| A customer Logistic | 19/20 | 10/15 | 126/128 | 10/11 | 95/96 | 48/48 |
| A customer LSTM3 | 2/20 | 5/15 | 84/128 | 1/11 | 75/96 | 42/48 |
| A customer TCN1 | 16/20 | 10/15 | 124/128 | 7/11 | 96/96 | 48/48 |
| A region Travel | 67/67 | 58/60 | 197/199 | 35/35 | 96/96 | 48/48 |
| A region MAD | 44/67 | 32/60 | 120/199 | 34/35 | 41/96 | 13/48 |
| A region Logistic | 60/67 | 19/60 | 158/199 | 28/35 | 79/96 | 48/48 |
| A region LSTM1 | 8/67 | 2/60 | 28/199 | 2/35 | 17/96 | 10/48 |
| A region TCN1 | 58/67 | 17/60 | 149/199 | 26/35 | 87/96 | 41/48 |
| B customer Travel | 23/23 | 15/15 | 130/130 | 6/6 | 96/96 | 48/48 |
| B customer MAD | 11/23 | 9/15 | 72/130 | 6/6 | 50/96 | 12/48 |
| B customer Logistic | 23/23 | 9/15 | 128/130 | 6/6 | 94/96 | 48/48 |
| B customer LSTM2 | 11/23 | 0/15 | 35/130 | 0/6 | 23/96 | 8/48 |
| B customer TCN2 | 21/23 | 5/15 | 126/130 | 4/6 | 96/96 | 48/48 |

**Table R2c-3a. False alerts on the same pooled slice.** Each entry gives challenged benign events divided by eligible benign events. Only the validation representative is shown for each neural model. A dash means no eligible benign events. The familiar-device compromise slice contains only incident events. The valid travel slice is empty in this design. Neither slice can estimate a false-alert rate. Rows overlap across subgroups and the three separate fits reuse some of the same observations.

| Refit and model | Established VPN | Missing GPS | Cold start | Familiar compromise | Valid travel | New payee |
|---|---:|---:|---:|---:|---:|---:|
| A customer Travel | 1/1288 | 176/11010 | 0/770 | — | — | 112/1566 |
| A customer MAD | 5/1288 | 18/11010 | 0/770 | — | — | 0/1566 |
| A customer Logistic | 23/1288 | 323/11010 | 7/770 | — | — | 4/1566 |
| A customer LSTM3 | 76/1288 | 551/11010 | 1/770 | — | — | 73/1566 |
| A customer TCN1 | 10/1288 | 299/11010 | 0/770 | — | — | 35/1566 |
| A region Travel | 1/2667 | 515/25951 | 0/1973 | — | — | 316/3866 |
| A region MAD | 26/2667 | 76/25951 | 0/1973 | — | — | 0/3866 |
| A region Logistic | 109/2667 | 397/25951 | 4/1973 | — | — | 18/3866 |
| A region LSTM1 | 229/2667 | 818/25951 | 0/1973 | — | — | 103/3866 |
| A region TCN1 | 50/2667 | 336/25951 | 4/1973 | — | — | 10/3866 |
| B customer Travel | 0/1425 | 183/11304 | 0/802 | — | — | 113/1654 |
| B customer MAD | 11/1425 | 38/11304 | 0/802 | — | — | 0/1654 |
| B customer Logistic | 51/1425 | 325/11304 | 11/802 | — | — | 8/1654 |
| B customer LSTM2 | 320/1425 | 738/11304 | 96/802 | — | — | 86/1654 |
| B customer TCN2 | 31/1425 | 222/11304 | 5/802 | — | — | 40/1654 |

The LSTM produced 551 false alerts among 11,010 benign A customer observations without GPS and 818 among 25,951 in the regional fit. The travel rule produced 176 and 515 respectively. Missing GPS is a broad indicator of data availability. These counts describe the synthetic replay and cannot establish the effect of removing GPS on the same history.

### Compact controls and adverse findings

**Table R2c-4. Separate diagnostic on the compact fixture.** Each entry is false alerts over eligible benign events in the secondary union. Neural rows use the validation representative. Supports are small and overlapping. The familiar-device and legitimate-travel groups were empty. Cold-start had zero positives. Retain the finding that all six sequence models missed every compact test positive. The diagnostic uses the corrected defaults on the Phase 11 compact fixture in the same CPU research environment. Latency is the runner's median model-only single-event measurement, excluding feature construction and service overhead.

| Model | Established VPN | Missing GPS | Cold-start | New beneficiary | Fit seconds | Median µs/event |
|---|---:|---:|---:|---:|---:|---:|
| Travel | 0/54 | 4/330 | 0/20 | 4/52 | 0.0004 | 0.53 |
| MAD | 0/54 | 0/330 | 0/20 | 0/52 | 0.0039 | 4.03 |
| Logistic | 2/54 | 10/330 | 0/20 | 0/52 | 0.2070 | 7.19 |
| LSTM | 0/54 | 0/330 | 0/20 | 0/52 | 1.0367 | 333.15 |
| TCN | 0/54 | 0/330 | 0/20 | 0/52 | 2.6445 | 469.82 |

Run `run_phase12_benchmark` and `run_phase13_benchmark` using the compact fixture and take `subgroups` in the registered order. The [R2c replay](EVALUATION.md#replay-of-r2c) returns every supported fold, including both reserved customer slices, family counts, uncertainty records, operating thresholds and subgroup denominators. The distributions and roles are synthetic. Restricted memberships, repeated targets and scheduled episodes prevent an operational performance claim. The following tables describe the compact and earlier development trials.

## Historical compact model summary

| Model | Revision | Test average precision | Detected positives of 8 | False alerts among 95 benign events |
|---|---|---:|---:|---:|
| `BASE-RULE-TRAVEL-V1` | 12.1 | 0.586792 | 3 | 1 |
| `BASE-STAT-ROBUST-MAD-V1` | 12.1 | 0.473565 | 3 | 0 |
| `BASE-TAB-LOGREG-V1` | 12.1 | 0.072789 | 0 | 4 |
| `NEURAL-LSTM-AE-V1` | 13.1 | 0.365300 in each run | 0 in each run | 0 in each run |
| `NEURAL-CAUSAL-TCN-V1` | 13.1 | 0.183155, 0.102775, 0.874441 | 0 in each run | 5, 0, 0 |

## Uncertainty and unsupported comparisons

The combined evaluation pool contains 420 events with 24 positives. It includes the chronological test, customer holdout and unseen scenario, with each row counted once. It can include earlier dates than the training cutoff for reserved subjects. This secondary pool cannot establish future performance. The following intervals use the default 200 composite-subject bootstrap draws. Replicates without support for a metric are excluded from that interval. Participants in the same episode can be dependent. Repeated neural fits use the same test observations.

| Model | Pooled average precision | 95% interval by run |
|---|---|---|
| Travel rule | 0.381530 | 0.114–0.603 |
| Robust MAD | 0.369338 | 0.295–0.484 |
| Logistic | 0.268854 | 0.110–0.506 |
| LSTM | 0.166549, 0.194266, 0.192513 | 0.037–0.393, 0.032–0.360, 0.023–0.432 |
| TCN | 0.322720, 0.109887, 0.339535 | 0.088–0.781, 0.042–0.373, 0.163–0.734 |

The 100-customer, 30-day development run had 12,338 events. Its eligible train slice had 5,090 events and 25 positives. Validation had 932 events and zero positives. Chronological testing had 1,378 events and zero positives. All five models disabled alerts. Detection recall and ranking comparisons are unsupported on this chronological test. The negative result is retained. The corrected experiment is retrospective and requires an independent, prospectively frozen replay before any selection.

## Compact comparison conditions and disposition

The review budget is 50 alerts per 1,000 benign validation events. The travel and robust MAD baselines each compare three prespecified values. Logistic regression compares four regularization strengths on a fixed training schedule. The sequence models use the default windows, fixed epoch budgets and three fixed initializations. The selection procedure chooses a threshold before evaluation, including the option to disable alerts. The neural rows are in execution order. Development and compact results have separate denominators.

The comparison uses the travel rule and robust MAD at the same validation budget. The tables above document the measured outcomes. The implementation and synthetic replay passed with limitations. Record this as a negative or limited result. R2c provides a fresh release with supported chronological validation and testing. The independent synthetic implementation review passed with limitations on 2027-01-01 UTC. All model promotion gates remain closed. The previous revision remains documented in the phase reports.

## Model record — BASE-RULE-TRAVEL-V1

**Travel rule.** Apply a deterministic travel and session rule to independently supported physical locations. The single false alarm and five missed events prevent a clean operating claim.

## Model record — BASE-STAT-ROBUST-MAD-V1

**Robust MAD.** Fit medians, scaled median absolute deviations and discrete surprise on benign training histories. Structural missingness and heavy-tailed observations motivate this frozen statistical baseline. Three detected events came from a small number of synthetic episodes. Zero false alerts here cannot establish the expected review burden.

## Model record — BASE-TAB-LOGREG-V1

**Logistic regression.** Fit a regularized linear model to observable tabular signals and missingness indicators. All four test alerts were false. The predicted probabilities are uncalibrated.

## Model record — NEURAL-LSTM-AE-V1

**Masked LSTM autoencoder.** Reconstruct observed values on eligible benign histories. Use the reconstruction loss as an anomaly score. On the compact fixture no run found a useful validation operating point under budget. All three disabled alerts.

## Model record — NEURAL-CAUSAL-TCN-V1

**Causal TCN.** Predict incident presence and supported concurrent threat families using left-padded temporal convolutions. On the compact fixture all runs missed the eight test positives at their selected cutoffs. One emitted five false alerts. Ranking varied sharply across runs. Unsupported threat heads have no estimate.
