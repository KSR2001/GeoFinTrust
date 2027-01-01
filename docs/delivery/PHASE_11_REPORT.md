# Phase 11 Completion Record — Dataset Release and Quality Review

> **2027-01-01 UTC · Passed with limitations for synthetic research.** The owner accepted ADR-21 and the applicable amendments. The [synthetic research closure](PHASE_13_REPORT.md#synthetic-research-closure) records the independent technical review and supersedes earlier open gates.

> **Review correction · 2026-12-31 UTC.** Label embargo, whole-episode purges, subject reservations and disk verification passed. Two independent releases passed the support gate for customer, region and transfer comparisons. [Review evidence and limitations](PHASE_13_REPORT.md#corrective-review-of-phases-09-through-13) supersede earlier acceptance claims and affected measurements below. The original run description is retained for comparison.

- **Original run date (UTC):** 2026-12-30
- **Phase:** `11` — Dataset release and quality review
- **Owner role:** Research Data Engineering
- **Reviewer role:** Independent technical reviewer for synthetic research
- **Execution mode:** `cpu-only` (default; zero accelerators, zero new external packages or database migrations)
- **Software versions:** Python `3.12.16` (locked isolated runtime/dev tracks per `ADR-12`), PostgreSQL `17` / PostGIS `3.7` (pinned digest `sha256:c4c424f996dad4a871e94ec161c8cebe9721e7654d5cef36a3d2b0b94be5d30a`), Alembic `1.20.1`, FastAPI `0.170.3`, Pydantic `2.14.4`, SQLAlchemy `2.1.10`, `psycopg` `3.3.11`, `pytest` `9.2.0`, `ruff` `0.17.8`
- **Status / verdict:** `PASS WITH LIMITATIONS`

## Independent release review

On 2027-01-01 UTC an independent reviewer exchanged two private manifests in an isolated synthetic assignment probe. A reserved subject moved into training. The probe used a synthetic feature stub. It established a path to contamination without showing that any historical fit used swapped inputs. The synthetic builder now binds both manifests, ordered observations, balanced rows, assignments, labels, simulation truth and outcomes before evaluation. Both runners check primary and transfer inputs before extracting features or fitting models. An independent reviewer rejected 63 component substitutions using two releases with the same public name and different private offsets. The matched transfer passed. The [data card](../research/DATA_CARD_PHASE11.md#evaluation-input-checks) describes the trusted builder boundary.

Disk verification now rejects extra directory entries, missing or replaced cards, symbolic links, shared files and noncanonical manifests. Parsing alone previously accepted an extra duplicate field. The disk regression checks the canonical bytes and both compressed streams. The observable verifier covers only the public portion of a synthetic release. Rebuild any release with questionable provenance before rerunning either comparison.

## Independent population and subject isolation

R2c generated two independent synthetic populations with 95,523 observable events in total. Generation, ledger reconciliation and leakage checks passed. Both runs passed the [minimum support checks](../research/EVALUATION.md#support-amendment-r2c). See the [data card](../research/DATA_CARD_PHASE11.md#r2c-synthetic-populations-and-measured-support) for development and challenge counts. The historical full preset remains the scale check. Smaller sharded releases concentrate sufficient controlled episodes in the target slices for the model comparison. Neither release uses the balanced research view for scoring.

Both benchmark runners now consume a shared evaluation-only fold assignment. Each regional fit excludes regional and unseen-scenario subjects throughout training, validation and calibration. The customer reservation is a separate fit. Every scored event must match its chronological assignment key. The transfer path checks independent release, generator and tenant namespaces, matched test windows, reference version and ledger and leakage results. It builds a separate feature replay, restricts targets to final-window rows and excludes these targets from every development and pooled score. Training artifacts and operating points match a replay with transfer disabled on the regression fixture. Verify both regional counts against `subject_holdout_indices(by_region=True)`.

## Phase ID, prerequisites and objective

Phase 11 establishes the reproducible synthetic dataset release, split, reconciliation, quality audit, and Data Card publication pipeline over Phases `05`–`10` under the [Foundation roadmap](ROADMAP.md), [evaluation protocol](../research/EVALUATION.md), and [research report protocol](../research/REPORT_PROTOCOL.md):

- Support bounded CPU-first scaling toward `1,000` synthetic customers over `90` local days (~`300,000`–`500,000` total events across `10` customer-disjoint shards via `DatasetReleaseConfig.from_preset("full_1000c_90d")`), alongside a verified `dev_baseline` (`100` customers × `30` days = `12,338` observable events in `9.91s` CPU) and `compact_ci` (`18` customers × `15` days) preset.
- Separate the **research-balanced scenario set** (`1:1` paired Phase 09 controlled incidents and benign lookalikes) from the **documented-prevalence evaluation set** (`PrevalenceSummary`).
- Record dataset manifest (`DatasetReleaseManifest`), schema (`ds-1.0` / v`1.0`), anonymous generation commit, chronological feature cutoffs (`54` / `12` / `9` / `15` day ratios with purge buffers, label embargo, and whole-incident atomic assignment), quality and missingness distributions, double-entry EUR ledger reconciliation reports, and independent holdout slices (`customer_disjoint_holdout`, `unseen_region_holdout`, `unseen_scenario_holdout`, and `new_seed_holdout`).
- Verify zero unintended identity overlap in customer holdouts, zero future information in training windows, deterministic regeneration, ledger balance, tamper-detecting gzip JSONL partition checksums, public-dataset separation (PaySim / LANL), and a published synthetic [Data Card](../research/DATA_CARD_PHASE11.md).
- **Dependencies & migrations:** **Zero** new external packages (`supply_chain/locks/research-cpu.lock.txt` remains empty) and **zero** new database migrations.

## Running the offline dataset release

```python
from pathlib import Path
from geofintrust.geography import GeographyService
from geofintrust.datasets import DatasetReleaseConfig, render_dataset_card_markdown
from geofintrust.datasets.release import build_dataset_release

geo = GeographyService.from_bundle_dir(Path("data/reference/phase05_muenster_dortmund"))
cfg = DatasetReleaseConfig.from_preset("dev_baseline")  # or "full_1000c_90d"
run = build_dataset_release(geo, cfg, output_dir=Path("datasets/generated/p11_dev"))
print(run.manifest.manifest_sha256)
print(render_dataset_card_markdown(run.manifest))
```

## Changes and affected contracts

- `src/geofintrust/datasets/models.py` (contract version `ds-1.0`, generator revision `11`) — Observable-safe dataset release models: `DatasetReleaseConfig`, `ChronologicalSplitSpec`, `HoldoutSliceSummary`, `PrevalenceSummary`, `LedgerReconciliationReport`, `MissingnessSummary`, `DataQualityReport`, `LeakageAuditReport`, `PartitionArtifactRef`, and `DatasetReleaseManifest`.
- `src/geofintrust/datasets/card.py` and `src/geofintrust/datasets/__init__.py` — Observable-safe Markdown Data Card renderer (`render_dataset_card_markdown()`) and package exports (intentionally excluding evaluation-only release/truth objects).
- `src/geofintrust/datasets/release.py` — Evaluation-only dataset builder, sharded multi-stage orchestrator, double-entry EUR ledger reconciler, chronological/holdout splitter with purge/embargo and atomic episode assignment, leakage auditor, deterministic `mtime=0` gzip JSONL writer/verifier (`build_dataset_release()`, `verify_dataset_regeneration()`, `verify_written_partitions()`), and `_evaluation_only = True` `PrivateEvaluationManifest` / `DatasetReleaseRun`.
- `tests/test_phase11_dataset_release.py` — `5` permanent automated tests covering bit-for-bit regeneration, ledger reconciliation, quality/missingness & prevalence separation, zero customer overlap & zero future info in train & atomic episodes, multi-shard customer-disjoint scaling & new-seed holdout & 1,000c/90d preset geometry, deterministic compressed partition write & tamper rejection & Data Card checks, and truth isolation + budget enforcement + static AST import guards.
- [DATA_CARD_PHASE11.md](../research/DATA_CARD_PHASE11.md), `supply_chain/policy.json` (`clean_build_manifest`: `97` files), `tools/check_kit.py` (`DATA_CARD_PHASE11` and `PHASE_11_REPORT` registered), [EVALUATION.md](../research/EVALUATION.md), [DECISIONS.md](../decisions/DECISIONS.md) (proposed `ADR-21`), [PROJECT_STATUS.md](../../PROJECT_STATUS.md), [README.md](../../README.md), and [GeoFinTrust-Full-Plan.md](../../GeoFinTrust-Full-Plan.md) mirror.

## Historical evidence · Measured `dev_baseline` (`GFT-SYNTH-P11-DEV-100C-30D`) quality & reconciliation summary

| Metric | Measured value |
|---|---|
| Execution time (CPU-only, `100` customers × `30` days) | `9.91s` |
| Total observable events / unique keys | `12,338` / `12,338` (`0` duplicates/conflicts) |
| Research-balanced view | `16` incident / `16` benign episodes (`0.5000` prevalence; `198` events; SHA-256 `2e9eabba1a0313d69ac273db099660bded547f758221315f5a24a26b571aed1e`) |
| Documented-prevalence evaluation view | `98` incident events / `12,338` (`0.007943` event prevalence); `16` incident episodes / `2,823` (`0.005668` episode prevalence; SHA-256 `bc79ea81fc196902ab6b9d99b55a35ea9d4f0ec1d840b5861356a671b25953eb`) |
| Chronological partitions (`18`/`4`/`3`/`5` days, `12h` purge, `48h` embargo) | `train: 7,142` (`8` inc), `validation: 1,336` (`2` inc), `calibration: 1,063` (`2` inc), `test: 1,968` (`3` inc), `purged: 829` (`1` inc) |
| Ledger reconciliation | `reconciled = True` (`100` accounts, `1,731` receipts, `1,485` journals: `1,455` settled, `30` reversed, `0` unbalanced, `0` negative customer accounts, `0` orphan reversals, `0` EUR net closing balance) |
| Missingness & availability lag | Missing coords `418/7,091` (`5.89%`); missing device `94/7,091` (`1.33%`); delayed availability `9,578/12,338` (`77.63%`; p50 `4.0s`, p95 `30.0s`, max `180.0s`) |
| Leakage audit | All `6/6` checks passed (`zero_customer_overlap_in_holdout`, `zero_future_events_in_train`, `zero_split_incidents_across_partitions`, `purge_window_respected`, `embargo_window_respected`, `zero_truth_in_observable`) |

## Historical evidence · Verification commands and measured outcomes

| Command | Expected | Measured outcome |
|---|---|---|
| `ruff check --no-cache src migrations tests tools/check_supply_chain.py` | Zero lint/security warnings | Passed (`All checks passed!`) |
| `python -B -m pytest -p no:cacheprovider -v tests/test_phase11_dataset_release.py` | All 5 Phase 11 dataset release tests pass | `5 passed in 17.72s` (`0 failed, 0 skipped`) |
| `GFT_REQUIRE_LIVE_DB=1 python -B -m pytest -p no:cacheprovider -q tests` | Full repository regression suite (all 13 phase modules) passes with live PostGIS | `192 passed in 165.89s` (`0 failed, 0 skipped`) |
| `python3 -I -B tools/read_demo.py first` / `update` / `compare` | Offline exercise passes cleanly | Passed (`READ_DEMO OK`) |
| `python3 -I -B tools/check_kit.py` | All Markdown links, roadmap phases, full-plan mirror pass | Passed (`OK: 72 Markdown files, 630 local links, 40 phases, offline case checks`) |
| `python3 -I -B tools/check_privacy.py` | All Git ignore probes and static Docker policy pass | `Git probes: 106 passed, 0 failed (88 exclusions, 18 eligible)`; `Docker static policy only: PASS` |
| `python -I -B tools/check_supply_chain.py all` | Lock verification, 97-file deterministic rebuild, SBOM, isolated checks and tamper rejections pass | Passed (`6` separated locks valid; deterministic `sha256=35c92679dce729e1134c3bd7e62942cb8d14da04376ee635e1e76939575b53f5`, `97` files; CycloneDX 1.5 SBOM; `5` isolated CPU-only checks; `27` negative/tamper rejections + `1` approved-lock check) |
| `git diff --check` | Zero whitespace errors or conflict markers | Passed cleanly (zero staged files) |

## Security, data rights, safety and privacy review

- **Strict observable vs private separation:** `observable/` partitions admit 100% of events through `FeatureConsumerBoundary` with zero `TRUTH_ONLY_FIELDS`, zero secret fields, and zero label/scenario leakage tokens, while `private_eval/` isolates seeds, labels, `SimulationTruthRecord`s, and `LaterOutcomeRecord`s (`_evaluation_only = True`). Static AST tests confirm zero online/observable packages import `geofintrust.datasets.release`.
- **No generated data in Git:** Generated datasets stay strictly in git-ignored `datasets/generated/` and `datasets/private/` (and pytest temporary directories); only reviewed code, tests, Data Card documentation, and this report are tracked.
- **Public datasets & rights:** Public benchmarks (PaySim, LANL) remain separate and are never identity-joined. Licensed regional geography attributions (`Geobasis NRW`, `OpenStreetMap`, `GeoNames`) are preserved in every manifest and Data Card.
- **Supply-chain & privacy hygiene:** Zero unapproved packages installed; all 6 lockfiles and pinned PostGIS digest unchanged; zero developer identities, local paths, real customer data, or host inventory in repository files or this report.

## Limitations, residual risks and rollback

- **Full-scale evidence.** The ten-shard 1,000-subject release ran for 90 synthetic days in memory and produced 341,818 observable events. The [release audit](PHASE_13_REPORT.md#release-scale-and-fold-isolation) covers reconciliation, event uniqueness and assignment isolation. The scale test used an in-memory release. The disk verification regressions used the compact profile. Detection comparisons used separate supported populations.
- **Partition format:** Uses standard-library deterministic gzip JSONL (`mtime=0`) pending future owner approval of `PyArrow` / Parquet in `supply_chain/locks/research-cpu.lock.txt`.
- **Rollback:** No database migrations or lockfile changes were added. Phase 11 can be cleanly reverted by removing `src/geofintrust/datasets/`, `tests/test_phase11_dataset_release.py`, `docs/research/DATA_CARD_PHASE11.md`, and this report, and restoring `supply_chain/policy.json`, `tools/check_kit.py`, and documentation entries without affecting Phases `00`–`10` or database state.
