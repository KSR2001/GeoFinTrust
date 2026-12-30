# Synthetic dataset data card (Release 11)

> **SYNTHETIC DATA NOTICE:** All records, accounts, EUR balances, movement trajectories, observation noise parameters, and controlled incidents produced by the Phase 11 dataset release pipeline (`src/geofintrust/datasets/`) are **100% synthetic**. They contain zero real customer identities, zero real bank accounts, and establish no empirical institutional detection performance or compliance claim.

## Dataset identity and scale profiles

| Profile | Config ID | Customers / Shards | Local Days (`Europe/Berlin`) | Chronological Splits (Train / Val / Cal / Test) | Purge / Embargo | Intended use |
|---|---|---:|---:|---|---|---|
| `compact_ci` | `GFT-SYNTH-P11-CI-18C-15D` | `18` / `1` | `15` | `9` / `2` / `1` / `3` days | `4h` / `24h` | Fast deterministic CI regeneration, ledger, partition & leakage verification |
| `dev_baseline` | `GFT-SYNTH-P11-DEV-100C-30D` | `100` / `1` | `30` | `18` / `4` / `3` / `5` days | `12h` / `48h` | Verified Phase 11 baseline measurements (`12,338` observable events in ~`10s` CPU) |
| `full_1000c_90d` | `GFT-SYNTH-P11-FULL-1000C-90D` | `1,000` / `10` | `90` | `54` / `12` / `9` / `15` days | `24h` / `72h` | Full research scale targeting ~`300,000`–`500,000` events streamed across 10 customer-disjoint shards |

Generated dataset partitions (`observable/*.jsonl.gz` and `private_eval/*.jsonl.gz`) stay strictly outside Git under git-ignored local paths (`datasets/generated/` and `datasets/private/`). Any contributor can reproduce the exact byte-for-byte release from reviewed source code using `geofintrust.datasets.release.build_dataset_release()`.

## Verified `dev_baseline` (`GFT-SYNTH-P11-DEV-100C-30D`, `v1.0.0`) summary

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

## Holdout slices (`dev_baseline`)

| Slice | Subjects | Events | Incident episodes | Benign episodes | Train overlap |
|---|---:|---:|---:|---:|---:|
| `customer_disjoint_holdout` (20% hash partition) | 20 | 2,231 | 3 | 2 | 0 |
| `unseen_region_holdout` (`Dortmund`) | 72 | 8,691 | 11 | 13 | 0 |
| `unseen_scenario_holdout` (`PAIR-08` `coordinated_accounts`) | 10 | 38 | 2 | 2 | 0 |
| `new_seed_holdout` (`seed_offset + 100` protocol) | Separate replicate | Disjoint keys | Independent draws | Independent draws | 0 |

## Public dataset separation, truth isolation and rights

- **Public datasets:** External public datasets (such as PaySim for synthetic payments or LANL for enterprise authentication) remain separate evaluation references and are never identity-joined with GeoFinTrust synthetic customers.
- **Truth isolation:** Private seeds, scenario names, generator flags, exact truth coordinates, event/incident labels, and retrospective outcomes stay isolated in `private_eval/` (`_evaluation_only = True`), strictly separated from `observable/` partitions and rejected by `FeatureConsumerBoundary`.
- **Rights and attributions:** Source code is licensed under Apache-2.0. Licensed regional geography retains its upstream licences and attributions: `Geobasis NRW (dl-de/zero-2-0)`, `© OpenStreetMap contributors (ODbL 1.0)`, and `GeoNames (CC BY 4.0, subset extract)`. See [evaluation protocol](EVALUATION.md) and [report protocol](REPORT_PROTOCOL.md).
