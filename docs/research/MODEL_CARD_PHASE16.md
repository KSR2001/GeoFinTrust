# Frozen lab candidate model card (Phase 16)

> **SYNTHETIC LAB ONLY:** This model card documents the Phase 16 frozen synthetic-lab candidate (`BASE-RULE-TRAVEL-V1`, revision `12.1`) selected under protocol `GFT-BENCH-P16-V1` (`P16-CONF-V1a`) for Phase 17 local lab inference. It uses 100% synthetic populations and carries zero production, institutional, or compliance approval.

## Intended use, owner and unsupported uses

- **Intended use:** Deterministic, reproducible synthetic-lab risk scoring for Phase 17–32 integration, local inference, explanation, IAM, governance, and adoption testing without requiring deferred Phase 14/15 Transformer architectures.
- **Accountable role:** ML Research Owner / Project Owner (synthetic lab phase).
- **Unsupported uses:** Production payment blocking, autonomous account freezing, identity verification overrides, calibrated fraud-probability interpretation (`score_semantics = "rule_severity"` is a bounded heuristic severity score, not a probability), or scoring real customer data.

## Input rights, synthetic assumptions and source coverage

- **Datasets:** Fresh synthetic Phase 16 confirmatory populations `GFT-P16-C` (`62,834` events) and `GFT-P16-D` (`62,642` events) documented in [DATA_CARD_PHASE11.md](DATA_CARD_PHASE11.md#confirmatory-phase-16-populations-p16-conf-v1a), using licensed public NRW geography `GEO-NRW-MS-DO@2026.12.30-r1` (`dl-de/zero-2-0`, `ODbL-1.0`, `CC-BY-4.0`).
- **Observable boundary:** Strictly consumes `feat-1.0` `PointInTimeFeatureVector` inputs admitted by `FeatureConsumerBoundary` (zero truth fields, zero future outcomes, explicit `None` missingness, `ADR-13` / `T04` physical-travel non-fabrication).

## Dataset manifest, schema, split and seed IDs

- **Protocol:** `GFT-BENCH-P16-V1` (`P16-CONF-V1a`, `48` shards × `16` customers × `20` local days × `1` paired replicate; `12`/`3`/`2`/`3`-day chronological splits; `6h` purge; `24h` label embargo).
- **`GFT-P16-C` manifest SHA-256:** `b48de6bc651293ecfd7517f6638f1768dc82fbee2f99877891157d519075578f`.
- **`GFT-P16-D` manifest SHA-256:** `0eab5d4fb51046a1e41b9dc177f8f66cfb3bf2225da0ec372f5eab7ed28b10e5`.
- **Feature schema:** `feat-1.0` (`sequence_schema_version = None`). Private replay seed offsets remain isolated in the private evaluation manifest (`ADR-21`).

## Time cutoffs, missingness and leakage controls

- Verified `T06` future-invariance (`t06_future_invariance_verified = True`) and bit-for-bit offline/online replay parity (`offline_online_parity_verified = True`) on both `GFT-P16-C` and `GFT-P16-D`.
- Physical travel speed (`implied_min_physical_speed_mps`) is computed strictly from consecutive same-device `physical.estimate` records with `confidence >= 0.80` and explicit uncertainty-radius subtraction; network endpoints (`network.endpoint`) and missing GPS are never treated as proof of physical presence.

## Model, calibrator, thresholds, training and artifact versions

| Field | Frozen value |
|---|---|
| Manifest format | `geofintrust-lab-freeze-v1` (`synthetic_lab_only = True`) |
| Candidate model ID / revision | `BASE-RULE-TRAVEL-V1` / `12.1` |
| Model family / artifact format | `rule` / `deterministic-rule-v12.1` |
| Preprocessing version | `feat-1.0 observable point-in-time (no scaler)` |
| Frozen rule parameter | `speed_threshold_mps = 35.0` (validation-selected from `{35.0, 75.0, 150.0}`) |
| Frozen operating threshold | `0.4` |
| Score semantics | `rule_severity` (non-probability score; Brier/ECE inapplicable) |
| Calibrator | `None` |
| Policy / Geography / Protocol | `DEMO-PAY@1` / `GEO-NRW-MS-DO@2026.12.30-r1` / `GFT-BENCH-P16-V1` |
| Artifact SHA-256 | `b2c75dc09dfdad05f655f63d73c03a5ef5672f55ce36b1f128a3959630fc60e5` |
| Manifest SHA-256 | `8e5edf3cbdf9165c3068a01775b86f194069b50f41f3ab9a7e9af982e8c8435e` |

## Matched baselines, prevalence, metrics and uncertainty

Evaluated against `BASE-STAT-ROBUST-MAD-V1`, `BASE-TAB-LOGREG-V1`, `NEURAL-LSTM-AE-V1`, and `NEURAL-CAUSAL-TCN-V1` on identical splits ([MODEL_EVALUATION_REGISTER.md](MODEL_EVALUATION_REGISTER.md#confirmatory-phase-16-selection-p16-conf-v1a) and [PHASE_16_REPORT.md](../delivery/PHASE_16_REPORT.md)):

| Confirmatory slice | Pos / Total | Val W/1k | Eval W/1k (`<=50`) | AP (95% CI) | TP / FP | Prec | Rec | Ep Rec | Mean TTD (s) |
|---|---:|---:|---:|---|---:|---:|---:|---:|---:|
| `C-customer test` | 352 / 5,243 | 16.68 | 32.51 | 0.5712 (0.522–0.610) | 143 / 16 | 0.899 | 0.406 | 44/44 | 5.00 |
| `C-region test` | 128 / 2,187 | 15.70 | 27.68 | 0.5626 (0.497–0.635) | 53 / 4 | 0.930 | 0.414 | 16/16 | 5.00 |
| `D-customer test` | 328 / 5,163 | 16.92 | 29.99 | 0.5649 (0.519–0.611) | 130 / 15 | 0.897 | 0.396 | 41/41 | 6.68 |
| `C->D frozen transfer` | 912 / 9,706 | C fixed | 37.41 | 0.5717 (0.537–0.599) | 311 / 18 | 0.945 | 0.341 | 96/96 | 5.72 |
| `Unseen PAIR-08` | 528 / 1,008 | C fixed | — | 0.9234 | 158 / 0 | 1.000 | 0.299 | 48/48 | 5.00 |

## Subgroup results, abstention and failure examples

- **Coverage:** `1.000` on all supported subgroups (no abstention); `0.000` on `valid_travel_without_fraud` (`0` eligible events — explicitly unsupported, cannot establish zero error rate).
- **Supported benign subgroup FCR (`non_train_eval` / `C->D transfer`):** `established_vpn_users`: `0.00%` (`0/1,863`) / `0.00%` (`0/859`); `mobile_network_users`: `1.00%` (`53/5,304`, CI `[0.76%, 1.31%]`) / `0.29%` (`8/2,755`, CI `[0.11%, 0.49%]`); `observed_legitimate_travel`: `0.00%` (`0/1,062`) / `0.00%` (`0/651`); `missing_gps`: `1.48%` (`211/14,295`) / `0.23%` (`17/7,371`); `low_history_cold_start`: `0.00%` (`0/799`) / `0.00%` (`0/4`, small n).
- **Known failure modes and trade-offs:** `new_beneficiary_transfers` FCR reached `6.71%` (`132/1,968`, CI `[5.90%, 7.71%]`) on `non_train_eval` (`1.45%` on `transfer`); event-level recall on `familiar_device_compromise` was `25.2%` (`34/135`) compared to `53.3%` for `NEURAL-CAUSAL-TCN-V1`; overall event recall (`34.1%–41.4%`) and AP (`0.56–0.57`) trail `NEURAL-CAUSAL-TCN-V1` (`AP 0.72–0.94`), which was retained for research because it failed the `<= 50/1k` total-alert budget gate (`G2`) and exhibited logit saturation (`thr = 1e-6`).

## Generic execution mode, peak application memory, throughput and tail latency

- **Execution mode:** `cpu-only` (zero PyTorch or accelerator dependency required for inference).
- **Single-event model-only latency:** median `0.79–1.12 µs/event`, p95 `1.10–1.65 µs/event`, p99 `1.43–2.26 µs/event` (well under the `5,000 µs` `G6` bound).
- **Fit duration / benchmark process peak RSS:** `0.007–0.018 s` rule parameter check; full benchmark process RSS `991.0–1,659.7 MiB` (dominated by synthetic dataset fixtures in memory, not rule weights).

## Monitoring, retraining and rollback triggers

- Any tamper or mismatch against `artifact_sha256` or `manifest_sha256` must fail closed in Phase 17 model loading.
- If deferred Phase 14/15 research resumes after Phase 32 under separate owner authorization and selects a new model on a fresh untouched population, Phase 17 and all affected downstream checks (integration, security, performance, packaging, adoption) must be repeated while preserving the original Phase 32 evidence tied to `BASE-RULE-TRAVEL-V1` (`ADR-24`).
- Rollback requires no model weight downgrade because `BASE-RULE-TRAVEL-V1` is deterministic and aligns directly with `DEMO-PAY@1`.

## Scope of approval and review date

- **Review date:** `2027-01-02 UTC`. Promoted and frozen for **synthetic lab use only** (Phase 17 input); not approved for real banking operations or external deployment. See [PHASE_16_REPORT.md](../delivery/PHASE_16_REPORT.md).
