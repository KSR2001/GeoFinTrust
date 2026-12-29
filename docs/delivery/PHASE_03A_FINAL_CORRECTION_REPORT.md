# Phase 03A final targeted corrective verification record (H-01 and M-01)

## Phase ID and objective

**Executive summary — Phase 03A final targeted correction (H-01 and M-01): PASS WITH LIMITATIONS.**

This record documents the final targeted correction within Phase 03A (an internal subdivision of Phase 03; no new numbered roadmap phase was added), resolving the two remaining independent read-only review findings (**H-01** and **M-01**) while preserving all existing working tree changes, all historical reports completely untouched, all Phase 01B approved dependencies and container digest, all privacy guarantees, and the existing `00–39` roadmap. **Phase 04 has not begun. Zero new external packages were added, zero stray containers remain, and zero Git staging, commits, config edits, or remote pushes were performed.**

## Owner role, reviewer role and review date

Backend, data, security, and platform own the affected storage and auditability gates. Engineering completed this targeted corrective pass and verification on 2026-12-29 UTC. Independent confirmation by a separate reviewer remains optional prior to Phase 04 authorization.

## Status, preserved historical records and approved dependencies

- **Preserved historical records (unmodified):** `PHASE_00_REPORT.md`, `PHASE_00C_REPORT.md`, `PHASE_00D_REPORT.md`, `PHASE_01_REPORT.md`, `PHASE_01B_REPORT.md`, `PHASE_02_REPORT.md`, `PHASE_03_REPORT.md`, [PHASE_03A_REPORT.md](PHASE_03A_REPORT.md), and [PHASE_03A_ADDENDUM_REPORT.md](PHASE_03A_ADDENDUM_REPORT.md) remain completely untouched.
- **Approved dependencies unchanged:** Used strictly the Phase 01B owner-approved `runtime.lock.txt` (20 Python packages), `development.lock.txt` (32 Python packages), and `images.lock.json` (`docker.io/postgis/postgis@sha256:c4c424f996dad4a871e94ec161c8cebe9721e7654d5cef36a3d2b0b94be5d30a`) inside isolated ephemeral Python `3.12` virtual environments. System Python was untouched.

## Finding dispositions (H-01 and M-01)

| Finding ID | Area | Finding summary | Disposition | Implemented remediation and regression evidence |
|---|---|---|---|---|
| H-01 | Historical completeness availability | Separate source confirmation time from trusted platform knowledge/availability time; prevent late-arriving confirmations and status changes from retrospectively altering earlier investigations; apply consistently across historical completeness queries and reconciliation; clarify historical vs current reconciliation fields; add permanent late-arrival tests | RESOLVED | Added reversible migration `0004_phase03a_completeness_availability.py` (`revision = 0004_phase03a_availability`) adding `operations.source_completeness_history.available_at` (`NOT NULL`, CHECK `confirmed_at <= available_at`, PIT index `(tenant_id, source, available_at DESC, confirmed_at DESC, id DESC)`) and `operations.source_watermarks.completeness_available_at` (with DB CHECK constraints and updated atomic `trg_enforce_monotonic_completeness` enforcing non-regression of both `complete_through_at` and `completeness_available_at`). Live `confirm_source_completeness()` and `record_source_completeness_status()` stamp `available_at` unconditionally from `TenantContextAuthority.current_time()`. Both `ReaderRepository.get_source_completeness_as_of()` and `ReaderRepository.get_reconciliation(..., as_of=...)` (plus `list_source_completeness_history(..., as_of=...)`) filter strictly on `confirmed_at <= as_of AND available_at <= as_of`. Added explicit `reconciled_at`, `counts_scope` (`"current"`), `completeness_scope` (`"current"` or `"historical_as_of"`), `completeness_as_of`, and `completeness_available_at` fields on `ReconciliationReport` (and `available_at` on `SourceCompletenessSnapshot`). Verified via permanent regression test `test_late_arriving_completeness_confirmations_and_status_changes_do_not_alter_earlier_as_of` plus updated `GF-017` and concurrency tests. |
| M-01 | Historical conflict evidence preservation | Preserve traceability of historical finding identifiers when consolidating duplicate conflict findings during populated database migration; add migration tests with existing outbox references verifying historical references remain resolvable | RESOLVED | Updated `migrations/versions/0002_phase03a_remediation.py` to create RLS-protected `operations.quality_finding_aliases` (foreign-keyed to canonical `operations.quality_findings (tenant_id, finding_id)`, `UNIQUE (tenant_id, historical_finding_id)`, `CHECK (historical_finding_id <> canonical_finding_id)`, `SELECT` only for `gft_reader_role` and `gft_ingest_role`) and populate every consolidated `historical_finding_id`, `canonical_finding_id`, `original_detected_at`, `original_status`, `consolidated_at`, and `consolidation_migration` BEFORE deleting redundant duplicate rows. Existing `operations.outbox_events` rows remain unaltered. Added `ReaderRepository.resolve_quality_finding()` and `list_quality_finding_aliases()` to resolve both canonical and consolidated historical finding IDs under fail-closed tenant RLS. Verified in `test_populated_phase03_0001_migration_preserves_conflicts_and_legacy_purges` with populated `0001` outbox references across two tenants, cross-tenant RLS denial, and read-only role enforcement. |

## Changes and affected contracts

Created 2 files in this corrective pass:

- `migrations/versions/0004_phase03a_completeness_availability.py` — reversible H-01 migration (`0004_phase03a_availability`) separating source confirmation time (`confirmed_at`) from trusted platform knowledge/availability time (`available_at` / `completeness_available_at`), updating PIT indexing and DB monotonic trigger.
- `docs/delivery/PHASE_03A_FINAL_CORRECTION_REPORT.md` — this corrective verification record.

Updated files in this corrective pass:

- `migrations/versions/0002_phase03a_remediation.py` (added RLS-protected `operations.quality_finding_aliases` populated before duplicate deletion).
- `src/geofintrust/storage/{models,roles,repository}.py` (added `quality_finding_aliases` table & grants, `available_at` / `completeness_available_at`, strict dual-timestamp `confirmed_at <= as_of AND available_at <= as_of` filtering, explicit `ReconciliationReport` field scoping, and `resolve_quality_finding()` / `list_quality_finding_aliases()`).
- `tests/test_phase03_storage.py` (11 tables in `ALL_TABLES`, 4-revision Alembic hop testing `0004`↔`0003`↔`0002`↔`0001`↔`base`, permanent H-01 late-arrival regression test, M-01 populated migration outbox-reference resolution & alias RLS checks).
- [supply_chain/policy.json](../../supply_chain/policy.json) (44-file `clean_build_manifest` including migration `0004`), `tools/check_kit.py` (registered `PHASE_03A_FINAL_CORRECTION_REPORT`).
- [DATA.md](../architecture/DATA.md), [THREAT_MODEL.md](../architecture/THREAT_MODEL.md), [STORAGE_OPERATIONS.md](../runbooks/STORAGE_OPERATIONS.md), [GeoFinTrust-Full-Plan.md](../../GeoFinTrust-Full-Plan.md), and [PROJECT_STATUS.md](../../PROJECT_STATUS.md).

## Software versions, generic execution mode and verified commands

- **Generic execution mode:** `cpu-only (default)`. No host, OS, hardware, network, or local path inventory collected.
- **Software versions verified:** Python `3.12.16` (hash-locked Phase 01B runtime + dev venv), Python `3.14.4` (offline stdlib kit), PostgreSQL 17 + PostGIS 3.7 (`docker.io/postgis/postgis@sha256:c4c424f996dad4a871e94ec161c8cebe9721e7654d5cef36a3d2b0b94be5d30a`), `pytest 9.2.0`, `ruff 0.17.8`, `pydantic 2.14.4`, `sqlalchemy 2.1.10`, `alembic 1.20.1`, `psycopg 3.3.11` (binary), Docker CLI `29.10.2`, Git `2.53.0`.
- **Commands verified:**

```sh
# Inside isolated hash-locked Python 3.12 venv with GFT_REQUIRE_LIVE_DB=1:
ruff check src migrations tests tools/check_supply_chain.py
GFT_REQUIRE_LIVE_DB=1 pytest -q tests
GFT_REQUIRE_LIVE_DB=1 pytest -q tests/test_phase01_supply_chain.py
GFT_REQUIRE_LIVE_DB=1 pytest -q tests/test_phase02_contracts.py
GFT_REQUIRE_LIVE_DB=1 pytest -q tests/test_phase03_storage.py
# Standalone individual live DB test runs (all 11 mandatory live DB tests run one-by-one):
GFT_REQUIRE_LIVE_DB=1 pytest -q tests/test_phase03_storage.py::<test_name>

# Zero-dependency offline verification:
python3 -I -B tools/check_kit.py
python3 -I -B tools/check_privacy.py
python3 -I -B tools/read_demo.py {first,update,compare}
python3 -I -B tools/check_supply_chain.py all
python3.12 -I -B tools/check_supply_chain.py all
git diff --check
```

## Expected versus measured results, pass, fail and skipped counts

| Suite / Check | Passed | Failed | Skipped | Measured detail |
|---|---:|---:|---:|---|
| Full `pytest` suite (`GFT_REQUIRE_LIVE_DB=1`) | 70 | 0 | 0 | `5.05s` across `test_phase01_supply_chain.py` (6), `test_phase02_contracts.py` (49), `test_phase03_storage.py` (15: 4 unit + 11 mandatory live PostGIS integration tests) |
| Standalone individual live PostGIS DB tests (`GFT_REQUIRE_LIVE_DB=1`) | 11 | 0 | 0 | Every one of the 11 mandatory live DB tests passed independently in isolation (`1 passed, 0 failed, 0 skipped` each): Alembic `0004`↔`0003`↔`0002`↔`0001`↔`base` + PostGIS distance, authorization clock separation, `T01` 100× replay + repeated conflicts, quarantine purge reconciliation + retention safety, persisted-DB `GF-017` two-snapshot historical completeness, H-01 late-arriving completeness confirmations & status changes + reconciliation scoping, multi-threaded concurrent monotonic watermark updates + DB trigger rejection, M-01 populated `0001` → `head` migration with existing outbox references & alias resolution + legacy purge audit, atomic rollback + historical replay, sealed context + RLS + 4 roles, and self-contained 11-table backup/restore |
| Supply-chain CLI (`check_supply_chain.py all`, Python `3.14.4` & `3.12.16`) | 2 | 0 | 0 | Both interpreters: 6 locks valid (52 Python, 0 browser, 1 image), identical 44-file deterministic archive `sha256=1630b87004d568ead9324ac25330772a34d5fe7a9d50e374fad71da817595750`, verified 53-component CycloneDX 1.5 SBOM, 5/5 offline isolated checks, 27 negative/tamper rejections + 1 positive check |
| Static analysis (`ruff check src migrations tests tools/check_supply_chain.py`) | 1 | 0 | 0 | `rc=0`, `All checks passed!` (`0` errors) |
| Documentation & mirror validation (`tools/check_kit.py`) | 1 | 0 | 0 | 55 Markdown files, 407 local links, 40 ordered phases, exact full-plan mirror parity, offline `GF-017` regressions |
| Privacy & ignore probes (`tools/check_privacy.py`) | 106 | 0 | 0 | 88 exclusions + 18 eligible probes passed; static `.dockerignore` deny-all PASS |
| Synthetic tabletop (`tools/read_demo.py {first,update,compare}`) | 3 | 0 | 0 | All 3 modes exited 0 |
| Git hygiene, new-file eligibility, container cleanup & privacy scan | 1 | 0 | 0 | `git diff --check` clean, both new files eligible, 0 privacy hits, 0 newline issues, 0 stray PostGIS containers, 0 staged files, 0 historical reports altered |

## Redacted evidence locations and test IDs

- H-01 & M-01 migrations, models, roles, repository & regressions: `migrations/versions/0002_phase03a_remediation.py`, `migrations/versions/0004_phase03a_completeness_availability.py`, `src/geofintrust/storage/{models,roles,repository}.py`, `tests/test_phase03_storage.py`.
- Supply-chain policy & verifier: [supply_chain/policy.json](../../supply_chain/policy.json), [tools/check_supply_chain.py](../../tools/check_supply_chain.py).
- Deterministic 44-file clean-room archive SHA-256 (identical on Python `3.14.4` and `3.12.16`): `1630b87004d568ead9324ac25330772a34d5fe7a9d50e374fad71da817595750`.
- Updated specifications: [DATA.md](../architecture/DATA.md), [THREAT_MODEL.md](../architecture/THREAT_MODEL.md), [STORAGE_OPERATIONS.md](../runbooks/STORAGE_OPERATIONS.md).

## Security, data rights, safety and privacy review

- **H-01 closed with strict temporal non-leakage:** Platform availability timestamps (`available_at` / `completeness_available_at`) are stamped exclusively from `TenantContextAuthority.current_time()`, enforced by DB CHECK `confirmed_at <= available_at` and monotonic trigger, and required alongside `confirmed_at <= as_of` across `get_source_completeness_as_of()`, `list_source_completeness_history()`, and `get_reconciliation(..., as_of=...)`.
- **M-01 closed with referential & tenant isolation:** `operations.quality_finding_aliases` enforces `FORCE ROW LEVEL SECURITY`, composite foreign key to canonical `operations.quality_findings`, and read-only privileges for application roles, keeping historical `operations.outbox_events` references resolvable without mutating append-only outbox records.
- **Privacy & Git discipline ([SECURITY.md](../../SECURITY.md) & [DECISIONS.md](../decisions/DECISIONS.md) ADR-11):** Zero personal identities, Git metadata values, local paths, or system inventories recorded. Zero Git staging, commits, or pushes occurred.

## Limitations, residual risks and rollback

- **Limitations:** Engineering self-verified this H-01 and M-01 corrective pass; an optional independent re-verification may be performed prior to Phase 04. Service-level cross-record governance checks remain explicitly assigned to future phases (`04`, `17`, `18`, `20`, `23`, `24`, `26`).
- **Residual risks:** `TenantContextAuthority` uses an in-process runtime signing key for local/test isolation until Phase 18 OIDC/Keycloak + managed key rotation. Historical pre-`0004` backfilled rows default `available_at = confirmed_at` because platform knowledge timestamps were not stored separately prior to `0004`. Periodic `pip-audit` and `postgis/postgis` digest refreshes remain scheduled by `2027-03-29 UTC`.
- **Rollback:** Migration `0004_phase03a_availability` cleanly downgrades to `0003_phase03a_final_remediation`, `0002_phase03a_remediation`, `0001_initial_storage`, and `base` (verified live). Because zero Git commits occurred and system Python was untouched, workspace rollback cleanly restores prior state.

## Next permitted milestone and owner decision

- **Phase 03A (final H-01 & M-01 correction):** `PASS WITH LIMITATIONS` (all 17 initial findings, 6 addendum items, and both H-01 & M-01 findings resolved and regression-tested with `0` skipped mandatory live acceptance tests).
- **Phase 04 · Build a first vertical slice:** Technically ready; execution stopped strictly before Phase 04 awaiting separate explicit owner authorization.
- **Git checkpoint:** Remains exclusively under owner control (zero Git staging, commits, or pushes performed).
