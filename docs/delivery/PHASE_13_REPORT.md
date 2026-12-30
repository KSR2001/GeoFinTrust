# Phase 13 completion report — LSTM Autoencoder and causal TCN

## Metadata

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

## Measured synthetic benchmark evidence (`GFT-SYNTH-P11-DEV-100C-30D`)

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

## Verification commands and actual outcomes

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
4. **Pending owner decisions:** Proposed `ADR-19` through `ADR-23` await owner acceptance; Phase 14+ self-supervised and multimodal Transformers remain planned.
