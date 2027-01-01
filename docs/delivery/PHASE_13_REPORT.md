# Phase 13 completion report — LSTM Autoencoder and causal TCN

> **2027-01-01 UTC · Passed with limitations for synthetic research.** The owner accepted ADR-23 and the applicable amendments. The [closure record](#synthetic-research-closure) supersedes the earlier open gates.

> **Review correction · 2026-12-31 UTC.** Both sequence models passed the sanity fixture. Temporal causality and JSON artifact integrity were retested. Corrected thresholds failed to recover chronological positives in the compact trial. [Review evidence and limitations](PHASE_13_REPORT.md#corrective-review-of-phases-09-through-13) supersede earlier acceptance claims and affected measurements below. The original run description is retained for comparison.

## Synthetic research closure

**2027-01-01 UTC · Passed with limitations.** The project owner approved [ADR-19 through ADR-23](../decisions/DECISIONS.md#verification-of-the-accepted-synthetic-scope) with the corrections and clarifications. Independent technical review used separate read-only automated reviewers. The owner decision covers synthetic research. Operational authorization and model selection have separate gates.

| Phase | Independent challenge and disposition |
|---|---|
| 09 | Rebuilt eight synthetic pairs and checked all 99 observable events. Rejected malformed truth links, repeated participants and premature labels. [Incident record](PHASE_09_REPORT.md#independent-incident-review) |
| 10 | Fixed microsecond precision, evidence selection and the distinction between the selected transfer and the case. Independent reviewers checked the T05 browser inventory, updated late receipt and rewind. The HTTP browser also blocked one style on a bare control. [T05 evidence](PHASE_10_REPORT.md#independent-visual-recheck) |
| 11 | A substituted private manifest originally allowed a reserved subject into training. Both benchmark entry points now reject mixed inputs. Independent probes rejected 63 substitutions and admitted the matched control. The disk verifier also checks the directory inventory, manifest and data card. [Release evidence](PHASE_11_REPORT.md#independent-release-review) |
| 12 | Seven-event offline and online parity, replay conflicts in either order, cutoff visibility and stable rejection state passed independent checks. [T06 evidence](PHASE_12_REPORT.md#independent-feature-and-benchmark-review) |
| 13 | Model QA checked transfer isolation. An independent reviewer reproduced all 36 chronological and transfer results. The test suite checked temporal causality. The supported experiment uses the [registered model dispositions](../research/MODEL_EVALUATION_REGISTER.md#r2c-supported-synthetic-comparison). |

### Closure verification

**2027-01-01 UTC · synthetic CPU-only QA.** Research engineering ran the strict suite. Independent technical reviewers challenged the source, visual states and evaluation boundaries. T05 used dashboard 1.0, case contracts 1.0 and the cutoffs in the [visual inventory](PHASE_10_REPORT.md#independent-visual-recheck). T06 used feature revision 1.0 and the paired offline and online fixture. The opt-in comparison used dataset schema 1.0, generator 11.1, benchmark 1.1 and neural implementation 13.1. The checks used the locked Python 3.12 environment, PostgreSQL 17 and PostGIS 3.7 on synthetic fixtures.

The tests required a strict database connection, consistent evidence at each authorized instant, unchanged earlier features when later records arrive and rejection of altered dataset components. The first closure run passed 209 tests. Exact-cutoff queue coverage increased the collected count to 210. The final runs included release-directory checks, manifest-byte verification and early rejection of swapped components in both runners. The synthetic database was mandatory in every integration run.

| Test scope | Result |
|---|---|
| Strict suite with synthetic PostGIS | 210 passed in 224.89 seconds and again in 215.19 seconds. Zero skips. |
| Mixed release components | Three passed with 19 unrelated tests deselected. |
| UTC precision | Eight in-memory comparisons passed. The permanent asset test also exercised a one-microsecond advance and rewind. |
| Policy notifications | The focused check passed with five unrelated dashboard checks deselected. An inline style block and a connection block produced two notices and preserved the local-assets label. |
| Full suite including the notification check | 210 passed in 228.29 seconds. Zero skips or failures. |

Use the [verification commands](PHASE_10_REPORT.md#final-verification-after-the-dashboard-and-feature-corrections). The documentation, privacy and offline supply-chain gates passed, including 27 negative cases and the approved positive control. Ruff, JavaScript syntax and whitespace checks passed. The model reviewer used the opt-in [R2c helper](../research/EVALUATION.md#replay-of-r2c).

### Review of the reported comparison

An arithmetic check recomputed precision, recall and alerts per 1,000 benign events for each of the 36 chronological and transfer rows from the reported detections, false alerts and [slice denominators](../research/DATA_CARD_PHASE11.md#r2c-synthetic-populations-and-measured-support). All 36 matched to the published precision. This verifies the arithmetic. The independent replay below checks the fitted results.

The first independent attempt reproduced the three A customer baseline rows and their three frozen transfer rows before interruption. An initial reporting probe requested fields that were unavailable. The reviewer corrected the report extraction in memory and restarted from the guarded release builder. Both populations passed reconciliation, leakage, validation and chronological support checks.

**Independent replay passed with limitations.** The reviewer ran nine baseline fits and 18 neural fits across A customer, A region and B customer. The frozen A customer models also scored the B test window. The [comparison register](../research/MODEL_EVALUATION_REGISTER.md#r2c-supported-synthetic-comparison) matched all 36 reported rows to the displayed precision for AP, confusion counts, precision, recall and workload. All previously displayed intervals matched. Each supported comparison returned 200 valid bootstrap draws for AP, precision and recall. The register now includes the previously missing neural bounds and customer reservation results, detected episodes and false-alert denominators. The [model card](../research/MODEL_CARD_PHASE13.md#independent-r2c-fit-diagnostics) records all 18 loss histories as initial, final and validation aggregates. The replay kept only synthetic summaries. Original weights, per-event scores and original long-run memory logs are unavailable.

The model test also covered [held-out customers and regions](../research/MODEL_EVALUATION_REGISTER.md#r2c-supported-synthetic-comparison). A reserved region contained 1,444 positive events. Frozen transfer included 912 positives across 9,276 B test events and preserved all A-customer cutoffs. The review retained support counts even for empty subgroups. No benign events were eligible in the familiar-device compromise subgroup and no valid-travel events were eligible in the supported runs. Such rows cannot estimate a false-alert rate.

### Model disposition

All five candidates remain experimental. The A customer causal model recovered 201 of 304 positive test events. Its 47 false alerts brought the total to 248 alerts across 4,402 benign events, above the validation target of 50 alerts per thousand. The travel rule detected 129 positives with 35 false alerts. In the independent regional fit the rule recovered more positives than the representative causal network. On frozen transfer the rule recorded higher average precision and fewer false alerts. The synthetic population, uncertainty intervals and negative results limit these findings to this experiment.

## Corrective review of Phases 09 through 13

**Review date** 2026-12-31 UTC. **Scope** Local synthetic-only CPU evaluation. **Review roles** Research engineering, product QA and independent model review. **Disposition** Implementation checks passed with limitations. The synthetic replay below provides chronological class support. Budget, transfer and independent validation limit model selection. Historical runs below use the original generator, metrics and architecture. They cannot establish corrected performance.

### Review findings in delivery order

| Phase | Observed defect | Correction and regression evidence |
|---|---|---|
| 09 | Duplicate truth links could conceal an omitted observation. An event could be labelled before its episode ended. Repeated copies of one subject satisfied a multi-account check. | Consume each tenant-scoped link once, require adjudication after the episode and count distinct participants. All seven incident tests passed, including live synthetic database replay. |
| 10 | Comparison data and the final export could appear at an earlier cutoff. Session cleanup left case details behind. | Validate replay scope and receipt provenance. Expose only queue entries and evidence available at the selected cutoff. Clear stale previews and embedded data at logout. T05 including live database and HTTP tests passed. A synthetic Node DOM smoke checked the earlier export, later export and logout in order. [Graphical replay, receipt selection, export and logout](PHASE_10_REPORT.md#t05-graphical-walkthrough) passed. Independent acceptance is pending. Offline files embed both snapshots for replay. Clearing view state cannot revoke a local file. |
| 11 | The embargo checked outcome ordering without enforcing label maturity. Public output included private generator state. The manifest digest omitted configuration and release metadata. | Purge whole episodes, audit each label, keep offsets private, reserve participant histories and stream gzip writes. Verify both observable files and the written manifest. Fresh output directories protect previous runs. Generator revision 11.1 uses a public synthetic label for the legacy generation field. Regional, primary customer and new population development use separate fits. A fourth challenge uses frozen customer models on the fresh test window. |
| 12 | The benchmark could use calibration to tune thresholds. Tied scores were ranked by truth. Rounding changed alert decisions and the aggregate included tuning rows. Streaming history could evict data silently. | Freeze revision 12.1. Use distinct score groups and exact cutoffs, validation only, explicit abstention, class support and customer bootstrap intervals. Count concurrent families. Keep history replay idempotent and reject exhausted capacity. Verify T06 and the five unique entries in the [register](../research/MODEL_EVALUATION_REGISTER.md). |
| 13 | Time-wide normalization broke prefix causality. A constant shift across all channels was canceled by the input normalization. The old digest missed inference settings and benign windows could contain incident steps. | Revision 13.1 uses stepwise normalization and one-channel perturbations. Measured maximum earlier-logit change fell from 0.176016 to 0 on the same prefix probe. Fit scaling and reconstruction on eligible benign rows. Exclude unsupported threat heads from reported estimates. Version 2 JSON binds the threshold, scaler, architecture and exact weights. Tamper and dilation mismatch checks passed. |

### Experiment record and negative results

The research question was whether the corrected causal models recovered synthetic incident events at the shared validation review budget. Run the release builder with verified regional reference data and no output directory, then call `run_phase12_benchmark` and `run_phase13_benchmark` with defaults. The compact replay used 18 synthetic customers over 15 days. All five candidates saw the same eight positive and 95 negative chronological test events. The robust MAD baseline recovered three positives with zero false alerts. The travel rule recovered three with one false alert. Logistic regression missed all eight and raised four false alerts. The LSTM and TCN missed all eight in each of three training runs. One TCN run generated five false alerts. The remaining neural runs disabled alerts under the validation budget. The separable sanity fixture passed. The [corrected register](../research/MODEL_EVALUATION_REGISTER.md) retains the ranking scores and confidence intervals.

The 100-customer, 30-day development replay exposed a different failure. After enforcing label maturity and reserving participant histories, validation and chronological testing both lacked positives. Each model disabled alerts. The returned zero placeholders on unsupported slices have no discriminatory interpretation. The R2c experiment below addresses the label gap and freezes the validation operating point before scoring.

### Release scale and fold isolation

The in-memory full preset generated **341,818 synthetic events** across ten shards, 1,000 composite customers and 90 days. All event keys were unique. The release contained 2,970 controlled label rows and passed both ledger reconciliation and the release leakage audit.

| Chronological assignment | Events |
|---|---:|
| Train | 201,794 |
| Validation | 40,704 |
| Calibration | 30,430 |
| Test | 56,387 |
| Purged | 12,503 |

A first diagnostic compared subject references alone and flagged overlap across shards. Identical local references can belong to distinct tenants. The repeat audit compared actual assigned rows using `(tenant_id, subject_ref)`. The customer fold had 134,991 training rows and 63,785 held rows. The regional fold had 53,619 training rows and 226,500 held rows. Both had zero shared composite customers. The two-shard regression verifies training eligibility and both holdouts independently. The generator now rejects an unrecognized preset before allocating the large release.

### Historical checks before independent review

The corrected replay uses `bench-1.1`, generator `11.1`, observable features `feat-1.0`, sequence schema `seq-1.0`, neural implementation `13.1` and the existing CPU research dependencies. All eleven pinned packages in the CPU research lock matched the installed versions. This review used synthetic fixtures only. The release and both benchmark runners ran in memory. The compact fixture used the 32-event default with 32- and 64-event CPU profiles. No model selection or release was approved.

| Check | Evidence |
|---|---|
| `GFT_REQUIRE_LIVE_DB=1 .venv/bin/python -B -m pytest -p no:cacheprovider -q tests` | 204 passed, including live synthetic database replay and dashboard HTTP checks. |
| Phase 11 regressions | Five release tests passed. The strengthened multi-shard and unknown-preset checks passed in a subsequent focused run. |
| `node --check src/geofintrust/dashboard/assets/dashboard.js` | Syntax passed. A standalone synthetic DOM smoke verified chronological export and logout. The interactive walkthrough passed in the built-in browser. |
| `tools/check_kit.py`, `tools/check_privacy.py` and `tools/check_supply_chain.py all` | Documentation mirror, synthetic path probes, dependency checks and offline rebuild passed. |
| Ruff and whitespace review | Passed. |

The full preset covers generation and fold isolation. The supported R2c releases supply the regional refits, independent population refits and frozen transfer experiment. Subgroup and per-incident records remain synthetic, with small and sometimes empty denominators. Review roles identify responsibility. The [synthetic research closure](#synthetic-research-closure) supersedes this review.

Rollback requires selecting the previous reviewed code and matching historical data, protocol and weights together. Rebuild generated data and retrain for the corrected format. Keep historical artifacts out of corrected comparisons. The owner retains release and phase authority.

### R2c comparative replay

Run R2c asks whether the previously unsupported validation and test experiment can yield interpretable detection denominators while respecting the validation budget and full history exclusions. Two synthetic releases contributed 95,523 observable events. The experiment passed the prespecified minimum after three support-only design failures. The 100-customer replay, failed R2, R2a and R2b probes and compact negative results are retained. The [evaluation protocol](../research/EVALUATION.md#prospective-synthetic-replay-r2) records the changes and pre-fit checks. The [Phase 11 table](../research/DATA_CARD_PHASE11.md#r2c-synthetic-populations-and-measured-support) shows all denominators.

Each fit used two CPU threads for the sequence models and the approved research lock. The LSTM used 12 epochs, and the TCN used 14. Both used batches of 32 and 32-event histories. There were nine comparator runs and 18 neural runs across three fits. All nine A-customer runs also scored B with their original learned parameters, scaler and validation operating point. Both runners enforce T06 and streaming parity. Every sequence benchmark requires the separable and causal checks to succeed before fitting.

The comparator with the best chronological AP among the three baselines was the travel rule in all three refits. MAD used fewer alerts. Logistic regression had 229 false alerts on transfer and exceeded the validation limit. On A-customer the validation representative TCN detected 201/304 against travel's 129/304, but missed 103 positive events. Every TCN initialization exceeded the 50-alert budget on the A-customer chronological test. On transfer the representative detected 446/912 with 212 false alerts, raising 78.7 alerts per thousand benign events. The rule detected 313 with 39 false alerts, at 42.1 per thousand. AP also changed order on transfer. The travel rule reached 0.5504 and that TCN reached 0.5290.

The independent regional TCN attained 0.7134 chronological AP against travel's 0.5188 yet recovered 31/104 positives against 42/104. On the full reserved region its AP was 0.3639 with 387/1,444 detected and 356 false alerts. The rule detected 535/1,444 with 503 false alerts. The remaining two TCN initializations both overshot the budget on the regional chronological slice. The LSTM's customer-fold chronological false alerts ranged from 38 to 445 across the initializations. These measurements demonstrate both validation-to-test drift and training sensitivity.

See the [comparison tables](../research/MODEL_EVALUATION_REGISTER.md#r2c-supported-synthetic-comparison) for all runs, separate reserved populations, uncertainty intervals and episode results. The [model card](../research/MODEL_CARD_PHASE13.md#r2c-neural-duration-and-inference-variability) records matched CPU timings. All five candidates remain research comparisons. The narrow class schedule, sparse families, absent positive calibration events and operating-budget drift block a production inference. The implementation and workflow checks can pass even with missed detections.

### Reproduction and review boundary

Run the [R2c experiment](../research/EVALUATION.md#replay-of-r2c) in the approved synthetic research environment. The phase reports retain historical claims for traceability. The corrected tables use only the shared Phase 11 release, Phase 12 protocol 1.1 and corrected Phase 13 sequence implementations. The measured replay used the release builder and the two runners directly. An opt-in generator in the Phase 13 test module packages those calls and exposes aggregate metrics, model timing, losses, process peak memory, family and subgroup records for review. Its compact low-support rejection path was checked independently of the model fits. The long replay retained event confusion counts, ranking intervals, family counts and timings. It did not persist large-run weight files, individual scores, realized bootstrap draw counts, memory logs or training losses. The independent closure run above recovered aggregate losses and effective draw counts in a fresh fit. The corrected compact [model card](../research/MODEL_CARD_PHASE13.md#corrected-cpu-control-measurements) records loss and peak measurements on the control workload. Timing is descriptive and includes ordinary shared-workload variation.

Research QA owns the corrected replay. All candidates retain research status. The result supports synthetic implementation review through Phase 13. Retraining at the 1,000-subject release scale and calibration are separate from these acceptance comparisons. The full preset's verified evidence is generation and partition isolation.

### Final regression checks

Research engineering ran the strict synthetic integration suite twice after adding the holdout regressions. Both runs passed 206 tests with live PostGIS required, including Phase 09 truth separation and Phase 10 replay and export routes. The second run followed additional register and transfer metadata checks. Neither run skipped any tests. The earlier 204-test count in the corrective table predates the new transfer regressions. Focused release, baseline and sequence testing passed 19/19. A compact regional transfer exercise used reduced epochs to check the interface. An initial compact resource extraction used an incorrect diagnostic field name, then succeeded with the corrected field. A preliminary documentation gate rejected an anchor written before its target table. After the table was added the kit, privacy, supply-chain, Ruff, JavaScript and whitespace checks all passed.

```bash
GFT_REQUIRE_LIVE_DB=1 .venv/bin/python -B -m pytest -p no:cacheprovider -q tests
.venv/bin/python -I -B tools/check_kit.py
.venv/bin/python -I -B tools/check_privacy.py
.venv/bin/python -I -B tools/check_supply_chain.py all
.venv/bin/ruff check --no-cache src tests migrations tools/check_supply_chain.py
node --check src/geofintrust/dashboard/assets/dashboard.js
git diff --check
```

## Historical run metadata

- **Phase:** Phase 13 · LSTM Autoencoder and causal TCN
- **Date (UTC):** `2026-12-30`
- **Status:** `PASS WITH LIMITATIONS`
- **Schema & contract versions:** Event contracts `1.0`, feature schema `feat-1.0`, sequence schema `seq-1.0`, benchmark protocol `bench-1.0` (`GFT-BENCH-P12-V1`), dataset `ds-1.0` (`GFT-SYNTH-P11-DEV-100C-30D`)
- **Software versions & execution mode:** Python `3.12`, owner-approved CPU-only `research-cpu.lock.txt` (`torch==2.16.0+cpu`, `numpy==2.6.0` + 9 permissive transitive wheels, `0` OSV/PyPI advisories), `cpu-only` (`cpu_threads = 2`, `num_workers = 0`), zero accelerator packages, zero database migrations modified (`0001`–`0006` unchanged)
- **Owner & reviewer roles:** Project Owner (Option A approval & Phase 13 authorization), Research Reviewer (3-seed benchmark & negative-result audit)
- **Scope boundary:** Synthetic dataset and CPU-only research models only; zero real customer data, zero production claims, zero Git staging/commits/pushes performed.

## Deliverables implemented

1. **Owner-approved CPU-only research dependency track ([DEPENDENCY_PROPOSAL_02.md](DEPENDENCY_PROPOSAL_02.md)):**
   - Hash-pinned `supply_chain/locks/research-cpu.lock.txt` (`11` wheels: `torch==2.16.0+cpu` from `https://download.pytorch.org/whl/cpu` with zero CUDA binaries, `numpy==2.6.0`, and 9 permissive transitive packages), updated `supply_chain/policy.json`, `pyproject.toml`, `tools/check_supply_chain.py`, and `tests/test_phase01_supply_chain.py`.
   - Verified `0` known vulnerabilities via `pip-audit 2.10.1`, installed strictly via `--require-hashes --only-binary=:all: --no-deps`, and kept `research-accel.lock.txt` empty and isolated.
2. **Causal sequence windowing & independently written neural models (`src/geofintrust/models/`):**
   - `contracts.py` (`seq-1.0`): Bounded `SequenceModelConfig`, `SafeModelArtifact` (non-executable JSON float-array manifest with SHA-256 verification), `SequenceLengthProfile`, `SeedRunSummary`, `MultiSeedAggregateSummary`, `SanityCheckResult`, and `render_phase13_model_card_markdown()`.
   - `sequences.py`: Observable-only `SequenceWindowBuilder` constructing `L = 32` causal windows (`occurred_at <= t.occurred_at AND available_at <= t.available_at`, `T06` verified) with train-only standardization, explicit continuous/binary missingness masks, log time-gap and cyclic UTC encodings, and step padding masks.
   - `neural.py`: Independently written `MaskedLstmAutoencoder` (`NEURAL-LSTM-AE-V1`, `19,613` params, masked continuous Smooth-L1 + masked binary BCE reconstruction on benign histories, bounded `[0, 1]` unsupervised anomaly score) and `CausalTcnClassifier` (`NEURAL-CAUSAL-TCN-V1`, `30,205` params, strictly left-padded residual dilated 1D convolutions with `dilations = (1, 2, 4, 8)`, 6 multi-label threat heads + overall incident head), plus verified non-pickle `export_safe_model_artifact()` / `load_safe_model_artifact()` (zero `pickle` or `torch.load`).
   - `training.py` (`Phase13RunResult._evaluation_only = True`, excluded from `geofintrust.models.__init__`): Separable sanity check, causal future-perturbation check, `L = 32` vs `L = 64` CPU memory/duration profiler, 3-seed benchmark runner on frozen Phase 11/12 partitions, and `ModelEvaluationRegisterEntry` builder.
3. **Permanent tests, Model Card, 5-model Register, and proposed ADR-23:**
   - `tests/test_phase13_sequence_models.py` (`4` tests covering separable sanity check, TCN causal invariance, safe artifact roundtrip/tamper rejection, `T06` sequence window invariance, 3-seed CPU benchmark + `L = 32` vs `L = 64` profiling + 5-model `T25` register reconciliation, `FeatureConsumerBoundary` rejection, and static AST guards blocking truth imports and `pickle`/`torch.load`).
   - Published [docs/research/MODEL_CARD_PHASE13.md](../research/MODEL_CARD_PHASE13.md), updated [docs/research/MODEL_EVALUATION_REGISTER.md](../research/MODEL_EVALUATION_REGISTER.md) (`5` unique model IDs), [docs/research/DEEP_LEARNING.md](../research/DEEP_LEARNING.md), proposed `ADR-23` in [docs/decisions/DECISIONS.md](../decisions/DECISIONS.md), synchronized `GeoFinTrust-Full-Plan.md`, `PROJECT_STATUS.md`, `README.md`, `supply_chain/policy.json`, and `tools/check_kit.py`.

## Historical synthetic benchmark evidence (`GFT-SYNTH-P11-DEV-100C-30D`)

Deterministic CPU-only run (`result_sha256 = 18695d3fdaaa7dcc68764fe5687c90e6eb2a3b8d1156f9a70ce4bc068fb83631`, total wall time `89.32 s` across sanity check, length profiles, and 3 seeds for both architectures on `12,338` events).

### Separable sanity check and sequence-length CPU profile

- **Sanity check (`all_passed = True`):**
  - `NEURAL-LSTM-AE-V1`: train loss `0.5516 -> 0.0537`, eval `PR-AUC = 1.0000`.
  - `NEURAL-CAUSAL-TCN-V1`: train loss `1.5165 -> 0.0029`, eval `PR-AUC = 1.0000`, multi-label mean `PR-AUC = 1.0000`, strict causal future-perturbation max diff `1.91e-06`.
  - `SafeModelArtifact`: roundtrip verified (`True`), 1-weight tampering rejected (`True`).
- **Sequence-length CPU profile (`n = 512`, `cpu_threads = 2`):**
  - `L = 32`: window build `0.732 s`, LSTM 1-epoch `0.132 s` (warm; `1.018 s` cold), TCN 1-epoch `0.187 s`, tracemalloc peak `21.01 MiB`, process peak RSS `535.6 MiB`.
  - `L = 64`: window build `0.720 s`, LSTM 1-epoch `0.179 s`, TCN 1-epoch `0.306 s`, tracemalloc peak `28.36 MiB`, process peak RSS `596.9 MiB` (`+61.3 MiB`, `1.64x` TCN step cost -> retained `L = 32` for 3-seed baseline).

### 3-seed results on `non_train_eval` (`n = 5,668`, `pos = 58`) matched against Phase 12 baselines

| Model ID (Seed / Agg) | Params | Fit (s) | Loss (init -> fin / val) | Thr | Non-train PR-AUC (95% CI) | P / R / F1 | Alerts / 1k benign | Brier | Test / Cust-Disj / Unseen PR-AUC | Latency p50 / p95 |
|---|---|---|---|---|---|---|---|---|---|---|
| `BASE-RULE-TRAVEL-V1` (P12) | N/A | `0.00` | N/A | `0.4000` | `0.1417` `[0.0558, 0.2269]` | `0.3333` / `0.3793` / `0.3548` | `11.76` | N/A | `0.0436` / `0.1710` / `0.9202` | `0.8 us` / — |
| `BASE-STAT-ROBUST-MAD-V1` (P12) | N/A | `0.11` | N/A | `0.5547` | `0.1712` `[0.0699, 0.3264]` | `0.2752` / `0.5172` / `0.3593` | `19.43` | N/A | `0.2000` / `0.4065` / `0.6831` | `4.0 us` / — |
| `BASE-TAB-LOGREG-V1` (P12) | `32` | `3.18` | N/A | `0.9820` | `0.4697` `[0.2169, 0.7014]` | `0.5000` / `0.2586` / `0.3409` | `5.35` | `0.0204` | `1.0000` / `0.3804` / `0.8715` | `6.6 us` / — |
| `NEURAL-LSTM-AE-V1` (`s=1301`) | `19,613` | `5.97` | `0.8935->0.4506` / `0.4705` | `0.4532` | `0.0284` `[0.0103, 0.0489]` | `0.0301` / `0.0690` / `0.0419` | `23.71` | N/A | `0.0176` / `0.0711` / `0.5759` | `313.6` / `448.4 us` |
| `NEURAL-LSTM-AE-V1` (`s=1302`, rep) | `19,613` | `5.92` | `0.9035->0.4494` / `0.4688` | `0.4373` | `0.0282` `[0.0138, 0.0530]` | `0.0438` / `0.1034` / `0.0615` | `24.42` | N/A | `0.0156` / `0.1376` / `0.5741` | `323.9` / `430.3 us` |
| `NEURAL-LSTM-AE-V1` (`s=1303`) | `19,613` | `5.98` | `0.8909->0.4480` / `0.4701` | `0.4458` | `0.0332` `[0.0131, 0.0929]` | `0.0556` / `0.1379` / `0.0792` | `25.67` | N/A | `0.0186` / `0.2110` / `0.5724` | `316.2` / `409.5 us` |
| **`NEURAL-LSTM-AE-V1` (3-seed mean)** | `19,613` | `5.96` | — | — | **`0.0299 ± 0.0028`** | — / `0.1034` / `0.0609` | `24.60` | N/A | Peak RSS `927.8 MiB` | — |
| `NEURAL-CAUSAL-TCN-V1` (`s=1301`, rep) | `30,205` | `15.53` | `1.4466->0.0027` / `0.0509` | `0.9231` | `0.7152` `[0.6041, 0.8108]` | `1.0000` / `0.3793` / `0.5500` | `3.92` | `0.0049` | `1.0000` / `0.5593` / `0.9713` | `507.6` / `572.1 us` |
| `NEURAL-CAUSAL-TCN-V1` (`s=1302`) | `30,205` | `15.74` | `3.7386->0.0030` / `0.0626` | `0.9281` | `0.7115` `[0.5787, 0.7872]` | `1.0000` / `0.2931` / `0.4533` | `3.03` | `0.0051` | `1.0000` / `0.6046` / `0.9923` | `512.3` / `603.8 us` |
| `NEURAL-CAUSAL-TCN-V1` (`s=1303`) | `30,205` | `15.72` | `1.1284->0.0095` / `0.0608` | `0.8819` | `0.7017` `[0.6399, 0.7707]` | `0.8966` / `0.4483` / `0.5977` | `5.17` | `0.0052` | `1.0000` / `0.6442` / `1.0000` | `505.9` / `613.7 us` |
| **`NEURAL-CAUSAL-TCN-V1` (3-seed mean)** | `30,205` | `15.66` | — | — | **`0.7095 ± 0.0070`** | — / `0.3736` / `0.5337` | `4.04` | — | Peak RSS `927.8 MiB` | — |

### Representative per-incident-family and subgroup audit (`non_train_eval`)

- **`NEURAL-LSTM-AE-V1` (`seed = 1302`):**
  - Per-incident episodes/events: `suspicious_session` `1/2` (`1/10`), `new_beneficiary_fraud` `1/3` (`3/13`), `inconsistent_device_observations` `0/1` (`0/5`), `unusual_transfer_activity` `1/1` (`2/8`), `coordinated_accounts` `0/2` (`0/22`), `identity_compromise` `0/0` (all in train at `100c×30d`).
  - Subgroups (FCR / Recall): `established_vpn_users` `0.0337` (`21/624`) / `0.2105`, `missing_gps` `0.0241` (`114/4,730`) / `0.1111`, `low_history_cold_start` `0.0227` (`2/88`) / N/A, `familiar_device_compromise` N/A / `0.0667`, `valid_travel_without_fraud` `0.0000` (`0/7`) / N/A, `new_beneficiary_transfers` `0.0199` (`12/602`) / `0.1724`.
- **`NEURAL-CAUSAL-TCN-V1` (`seed = 1301`):**
  - Per-incident episodes/events: `suspicious_session` `2/2` (`6/10`), `new_beneficiary_fraud` `3/3` (`9/13`), `inconsistent_device_observations` `0/1` (`0/5`), `unusual_transfer_activity` `0/1` (`0/8`), `coordinated_accounts` `2/2` (`7/22`), `identity_compromise` `0/0`.
  - Multi-label per-threat head `PR-AUC`: `new_beneficiary_fraud = 0.7706`, `suspicious_session = 0.4180`, `unusual_transfer_activity = 0.2511`, `coordinated_accounts = 0.0674` (unseen holdout), `identity_compromise = 0.0084`, `inconsistent_device_observations = 0.0084`.
  - Subgroups (FCR / Recall): `established_vpn_users` `0.0000` (`0/624`) / `0.4211`, `missing_gps` `0.0000` (`0/4,730`) / `0.4074`, `low_history_cold_start` `0.0000` (`0/88`) / N/A, `familiar_device_compromise` N/A / `0.4000`, `valid_travel_without_fraud` `0.0000` (`0/7`) / N/A, `new_beneficiary_transfers` `0.0000` (`0/602`) / `0.4483`.

## Historical verification commands and actual outcomes

- `.venv/bin/pip-audit -r <11 research-cpu pins> --disable-pip --no-deps` -> **PASS** (`No known vulnerabilities found`)
- `.venv/bin/python -m pip install --index-url https://download.pytorch.org/whl/cpu --extra-index-url https://pypi.org/simple/ --require-hashes --only-binary=:all: --no-deps -r supply_chain/locks/research-cpu.lock.txt` -> **PASS** (`torch==2.16.0+cpu`, `numpy==2.6.0`, and 9 permissive transitives installed strictly by wheel hash; zero CUDA libraries)
- `.venv/bin/ruff check --no-cache src migrations tests tools/check_supply_chain.py` -> **PASS** (`All checks passed!`)
- `GFT_REQUIRE_LIVE_DB=1 .venv/bin/python -B -m pytest -p no:cacheprovider -q tests` -> **PASS** (`200 passed in 193.22s`, `0 failed`, `0 skipped`; includes `4/4` Phase 13 tests covering separable sanity checks, TCN causal invariance, safe non-pickle weight roundtrip/tamper rejection, `T06` sequence window invariance, 3-seed CPU benchmark + `L=32`/`L=64` profiling + 5-model `T25` register reconciliation, `FeatureConsumerBoundary` rejection, and static AST guards)
- `python3 -I -B tools/read_demo.py first` / `update` / `compare` -> **PASS**
- `python3 -I -B tools/check_kit.py` -> **PASS** (`77 Markdown files, 732 local links, 40 phases, offline case checks`)
- `python3 -I -B tools/check_privacy.py` -> **PASS** (`106` Git probes passed, `0` failed; Docker static policy `PASS`)
- `.venv/bin/python -I -B tools/check_supply_chain.py all` -> **PASS** (`6` separated locks valid, `63` python / `0` browser / `1` images; deterministic rebuild `sha256=42a42497a09627fa89ae4b2f84cf3a3f296afaf35cbd7b4000d7cef6b5b4fd9c` across `109` files; CycloneDX 1.5 SBOM verified; `5` isolated offline checks passed; `27` negative/tamper rejections + `1` positive check passed)
- `git diff --check` -> **PASS** (clean)

## Known limitations and negative results

1. **Synthetic-only scope:** All measurements reflect synthetic Phase 11 releases and establish no empirical institutional detection performance or production readiness.
2. **Unsupervised LSTM Autoencoder underperformance on realistic data (`NEURAL-LSTM-AE-V1`):** Despite `PR-AUC = 1.0000` on separable sanity sequences, full-window reconstruction error on realistic noisy multi-modal streams scored `PR-AUC = 0.0299 ± 0.0028` (below Phase 12 `BASE-STAT-ROBUST-MAD-V1` `0.1712` and `BASE-RULE-TRAVEL-V1` `0.1417`) and produced `3.37%` (`21/624`) false challenges on legitimate `established_vpn_users`.
3. **Causal TCN missed rare/unseen threat heads (`NEURAL-CAUSAL-TCN-V1`):** At validation threshold `0.9231`, `NEURAL-CAUSAL-TCN-V1` missed `inconsistent_device_observations` (`0/1` ep) and `unusual_transfer_activity` (`0/1` ep), its dedicated `coordinated_accounts` head scored `PR-AUC = 0.0674` (unseen in training), and probabilities remain uncalibrated pending Phase 16.
