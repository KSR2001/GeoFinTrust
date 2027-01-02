# Synthetic dataset data card (Release 11)

> **SYNTHETIC DATA NOTICE:** All records, accounts, EUR balances, movement trajectories, observation noise parameters, and controlled incidents produced by the Phase 11 dataset release pipeline (`src/geofintrust/datasets/`) are **100% synthetic**. They contain zero real customer identities, zero real bank accounts, and establish no empirical institutional detection performance or compliance claim.

## Corrected generator 11.1

Generate into a fresh release directory. Verify the observable manifest and both gzip streams against the expected in-memory release. The public revision field carries a synthetic generator label. Replay offsets belong to the private evaluation manifest. The compact replay has 760 chronological training rows, 187 validation rows, 84 calibration rows, 208 test rows and 56 purged rows. The [evaluation register](MODEL_EVALUATION_REGISTER.md) shows the additional exclusions for model development.

Group assignments apply to whole episodes. Training, validation and calibration require both adjudication and elapsed embargo by the split cutoff. Chronological test outcomes are retrospective. Regenerate the release before using any split. The original development table below records the earlier generator.

### Evaluation input checks

Use a complete run from the trusted synthetic builder. The evaluation layer checks that both manifests and the private generation offset agree with the configuration. An in-memory digest binds the public and private metadata, both ordered streams, assignments, labels, simulation truth and outcomes. Run this check before reserving subjects or joining evaluation targets in either runner. Rebuild historical runs lacking this evidence. The binding detects mixed components within the controlled builder workflow. Trust in the producer is a separate requirement.

For an emitted release, call `verify_written_partitions` against the known in-memory manifest. The observable directory must contain exactly the two named streams, the canonical manifest and the generated data card. Verification rejects substituted cards, ambiguous JSON, unexpected entries and linked files. The check covers the observable directory. Private evaluation material stays separate.

### Full-scale synthetic release verification

Scale data are recorded in the [corrective review](../delivery/PHASE_13_REPORT.md#corrective-review-of-phases-09-through-13). Use the tuple of tenant and subject for all customer-overlap checks. Different tenants can reuse the same local reference. The full in-memory preset yielded 341,818 unique events and 1,000 composite subjects. Ledger and leakage checks passed. Customer and regional row counts come from separate experimental folds and cannot be summed.

### R2c synthetic populations and measured support

The two independent releases passed ledger reconciliation, leakage audits and disjoint event and composite-subject checks. Each population contains 768 synthetic subjects, one paired repetition in each of 48 shards, local-day boundaries at days 8, 11 and 12, a six-hour purge and a 24-hour label embargo. The custom shard ceiling increased from 20 to 48. The original 2,000-customer ceiling still applies. These runs used a 70,000-event ceiling each. Only synthetic research uses the release. All generated observations stayed in memory. The [R2 protocol](EVALUATION.md#prospective-synthetic-replay-r2) records the rejected support designs.

| R2c release | All events | Train | Validation | Calibration | Test | Purged |
|---|---:|---:|---:|---:|---:|---:|
| A | 46,957 | 23,570 | 8,912 | 2,341 | 8,960 | 3,174 |
| B | 48,566 | 24,623 | 9,068 | 2,337 | 9,276 | 3,262 |

The next table shows eligible events, positive events and distinct positive episodes after excluding all reserved and scenario histories. For these chronological slices each positive episode belongs to one distinct composite subject. Training includes both classes for supervised objectives. The statistical and reconstruction fits only use eligible benign histories. Neither calibration partition had positives.

| R2c refit | Train | Validation | Calibration | Chronological test | Reserved subjects, all eligible dates |
|---|---:|---:|---:|---:|---:|
| A customer | 12,007 / 162 / 27 | 4,827 / 152 / 38 | 1,284 / 0 / 0 | 4,706 / 304 / 38 | 8,631 / 414 / 78 |
| A region | 4,603 / 54 / 9 | 1,805 / 56 / 14 | 484 / 0 / 0 | 1,817 / 104 / 13 | 30,351 / 1,444 / 243 |
| B customer | 12,117 / 132 / 22 | 4,560 / 156 / 39 | 1,206 / 0 / 0 | 4,652 / 288 / 36 | 8,977 / 420 / 76 |

The regional reservation covers every subject whose home or workplace is in the designated municipality. The generator and approved geographic reference bundle are common. The customer and regional assignments can overlap. Scenario and subject challenges can also overlap. Count their union once in the secondary evaluation. Transfer uses only the 9,276 B final targets including 912 positive events in 96 synthetic episodes across 192 positive composite customers. The same population supplies a separate B refit with different eligibility. All comparison results share the support and selection limitations in the [register](MODEL_EVALUATION_REGISTER.md).

### Confirmatory Phase 16 populations (P16-CONF-V1a)

**2027-01-02 UTC · synthetic confirmatory releases.** To evaluate Phase 16 without reusing R2c (`A`/`B`) outcomes, two fresh untouched synthetic populations (`GFT-P16-C` and `GFT-P16-D`) were generated under prospective amendment `P16-CONF-V1a` (`48` shards × `16` customers = `768` synthetic subjects per population, `20` local days `2026-11-01T23:00:00Z` to `2026-11-21T23:00:00Z`, `12`/`3`/`2`/`3`-day chronological splits, `6h` purge, `24h` label embargo, `1` paired replicate per shard, fresh disjoint private seed offsets). Both releases passed `verify_evaluation_binding()`, double-entry EUR ledger reconciliation (`768` accounts, `0` unbalanced journals, `0` negative accounts, `0` orphan reversals, `0` EUR net balance), and all six leakage audits (`all_checks_passed = True`).

| Confirmatory release | Manifest SHA-256 | Observable stream SHA-256 | All events | Train | Validation | Calibration | Test | Purged |
|---|---|---|---:|---:|---:|---:|---:|---:|
| `GFT-P16-C` | `b48de6bc651293ecfd7517f6638f1768dc82fbee2f99877891157d519075578f` | `96a2579a532c10bd91419c154a1f8243c2e85412f6c6072b7824b1c8ad3058d4` | 62,834 | 36,656 | 7,493 | 5,642 | 9,789 | 3,254 |
| `GFT-P16-D` | `0eab5d4fb51046a1e41b9dc177f8f66cfb3bf2225da0ec372f5eab7ed28b10e5` | `319dc3308cccf0f3432bef649f3d620d550c1707bef233d2ec3018ec74a278c2` | 62,642 | 36,742 | 7,235 | 5,644 | 9,706 | 3,315 |

Unlike R2c (which had `0` calibration positives), `P16-CONF-V1a` passed all `16/16` pre-fit support gates including mature calibration positives across every refit (eligible events / positive events / distinct positive episodes):

| P16-CONF-V1a refit | Train | Validation | Calibration | Chronological test | Reserved subjects (all eligible dates) |
|---|---:|---:|---:|---:|---:|
| `C-customer` | 18,988 / 174 / 29 | 3,973 / 136 / 34 | 3,078 / 175 / 35 | 5,243 / 352 / 44 | 12,218 / 479 / 94 |
| `C-region` | 8,050 / 90 / 15 | 1,656 / 64 / 16 | 1,242 / 80 / 16 | 2,187 / 128 / 16 | 39,466 / 1,389 / 233 |
| `D-customer` | 19,037 / 156 / 26 | 3,942 / 160 / 40 | 3,046 / 200 / 40 | 5,163 / 328 / 41 | 12,512 / 475 / 91 |

Frozen transfer (`C->D transfer`) scores `9,706` eligible `GFT-P16-D` test targets (`912` positive events across `96` episodes and `192` positive composite subjects). Disclosed limitation: `PAIR-06` benign lookalikes (`valid_travel_without_fraud`) fall on the calibration embargo boundary, yielding `0` eligible benign events on `non_train_eval` and `C->D transfer` (reported as unsupported); legitimate travellers are supported via `observed_legitimate_travel` (`1,062` / `651` benign events). See [the Phase 16 report](../delivery/PHASE_16_REPORT.md) and [EVALUATION.md](EVALUATION.md#frozen-phase-16-confirmatory-protocol-p16-conf-v1).

## Dataset identity and scale profiles

| Profile | Config ID | Customers / Shards | Local Days (`Europe/Berlin`) | Chronological Splits (Train / Val / Cal / Test) | Purge / Embargo | Intended use |
|---|---|---:|---:|---|---|---|
| `compact_ci` | `GFT-SYNTH-P11-CI-18C-15D` | `18` / `1` | `15` | `9` / `2` / `1` / `3` days | `4h` / `24h` | Fast deterministic CI regeneration, ledger, partition & leakage verification |
| `dev_baseline` | `GFT-SYNTH-P11-DEV-100C-30D` | `100` / `1` | `30` | `18` / `4` / `3` / `5` days | `12h` / `48h` | Verified Phase 11 baseline measurements (`12,338` observable events in ~`10s` CPU) |
| `full_1000c_90d` | `GFT-SYNTH-P11-FULL-1000C-90D` | `1,000` / `10` | `90` | `54` / `12` / `9` / `15` days | `24h` / `72h` | Full research scale targeting ~`300,000`–`500,000` events streamed across 10 customer-disjoint shards |

Generated dataset partitions (`observable/*.jsonl.gz` and `private_eval/*.jsonl.gz`) stay strictly outside Git under git-ignored local paths (`datasets/generated/` and `datasets/private/`). Any contributor can reproduce the exact byte-for-byte release from reviewed source code using `geofintrust.datasets.release.build_dataset_release()`.

## Historical `dev_baseline` (`GFT-SYNTH-P11-DEV-100C-30D`, `v1.0.0`) summary

| Field | Measured value |
|---|---|
| Contract / Schema version | `ds-1.0` / v`1.0` |
| Source classification | `synthetic` (`synthetic_only = True`) |
| Regional geography dataset | `GEO-NRW-MS-DO@2026.12.30-r1` |
| Observable evaluation stream SHA-256 | `bc79ea81fc196902ab6b9d99b55a35ea9d4f0ec1d840b5861356a671b25953eb` |
| Research-balanced scenario SHA-256 | `2e9eabba1a0313d69ac273db099660bded547f758221315f5a24a26b571aed1e` |
| Total observable events / unique keys | `12,338` / `12,338` (`0` duplicates or conflicts) |
| Research-balanced scenario set | `16` incident episodes / `16` benign lookalike episodes (`0.5000` episode prevalence; `198` events) |
| Documented-prevalence evaluation set | `98` incident events / `12,338` total events (`0.007943` event prevalence); `16` incident episodes / `2,823` total sessions & episodes (`0.005668` episode prevalence) |
| Chronological partitions (events / incidents) | `train`: `7,142` / `8`; `validation`: `1,336` / `2`; `calibration`: `1,063` / `2`; `test`: `1,968` / `3`; `purged`: `829` / `1` |
| Ledger reconciliation | `reconciled = True` (`100` accounts, `1,731` receipts, `1,485` journals: `1,455` settled, `30` reversed, `0` unbalanced, `0` negative customer accounts, `0` orphan reversals, `0` EUR net closing balance) |
| Missingness & availability lag | Missing coords: `418` / `7,091` (`5.89%`); missing device: `94` / `7,091` (`1.33%`); delayed availability: `9,578` / `12,338` (`77.63%`; p50 `4.0s`, p95 `30.0s`, max `180.0s`) |
| Leakage audit | `zero_customer_overlap_in_holdout = True`, `zero_future_events_in_train = True`, `zero_split_incidents_across_partitions = True`, `purge_window_respected = True`, `embargo_window_respected = True`, `zero_truth_in_observable = True` |

## Historical holdout slices (`dev_baseline`)

| Slice | Subjects | Events | Incident episodes | Benign episodes | Train overlap |
|---|---:|---:|---:|---:|---:|
| `customer_disjoint_holdout` (20% hash partition) | 20 | 2,231 | 3 | 2 | 0 |
| `unseen_region_holdout` (`Dortmund`) | 72 | 8,691 | 11 | 13 | 0 |
| `unseen_scenario_holdout` (`PAIR-08` `coordinated_accounts`) | 10 | 38 | 2 | 2 | 0 |
| `new_seed_holdout` | Separate replicate | Measure after generation | Pending | Pending | Unmeasured |

The table above describes the historical preset. R2c measures regional refitting and transfer to an independent release in the [support table](#r2c-synthetic-populations-and-measured-support).

## Public dataset separation, truth isolation and rights

- **Public datasets:** External public datasets (such as PaySim for synthetic payments or LANL for enterprise authentication) remain separate evaluation references and are never identity-joined with GeoFinTrust synthetic customers.
- **Truth isolation:** Private seeds, scenario names, generator flags, exact truth coordinates, event/incident labels, and retrospective outcomes stay isolated in `private_eval/` (`_evaluation_only = True`), strictly separated from `observable/` partitions and rejected by `FeatureConsumerBoundary`.
- **Rights and attributions:** Source code is licensed under Apache-2.0. Licensed regional geography retains its upstream licences and attributions: `Geobasis NRW (dl-de/zero-2-0)`, `© OpenStreetMap contributors (ODbL 1.0)`, and `GeoNames (CC BY 4.0, subset extract)`. See [evaluation protocol](EVALUATION.md) and [report protocol](REPORT_PROTOCOL.md).
