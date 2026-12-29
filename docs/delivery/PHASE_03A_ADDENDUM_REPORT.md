# Phase 03A final corrective verification addendum

## Phase ID and objective

**Executive summary — Phase 03A final corrective verification pass: PASS WITH LIMITATIONS.**

This addendum records the targeted final corrective verification pass within Phase 03A (an internal subdivision of Phase 03; no new numbered roadmap phase was introduced). It closes the six remaining issues raised by the independent read-only review following [PHASE_03A_REPORT.md](PHASE_03A_REPORT.md) while preserving the `00–39` roadmap, all historical completion reports untouched, all Phase 01B approved locks and container digests, and zero-dependency offline verification. **Phase 04 has not begun. Zero new external packages were added, zero stray containers remain, and zero Git staging, commits, config edits, or remote pushes were performed.**

## Owner role, reviewer role and review date

Backend, security, data, and platform own the affected Foundation gates. Engineering completed the Phase 03A final corrective pass and verification on 2026-12-29 UTC. Independent re-verification by a separate reviewer remains optional before Phase 04 authorization.

## Status, preserved historical records and approved dependencies

- **Preserved historical records (unmodified):** `PHASE_00_REPORT.md`, `PHASE_00C_REPORT.md`, `PHASE_00D_REPORT.md`, `PHASE_01_REPORT.md`, `PHASE_01B_REPORT.md`, `PHASE_02_REPORT.md`, `PHASE_03_REPORT.md`, and [PHASE_03A_REPORT.md](PHASE_03A_REPORT.md) remain completely untouched.
- **Approved dependencies unchanged:** Used strictly the Phase 01B owner-approved `runtime.lock.txt` (20 Python packages), `development.lock.txt` (32 Python packages), and `images.lock.json` (`docker.io/postgis/postgis@sha256:c4c424f996dad4a871e94ec161c8cebe9721e7654d5cef36a3d2b0b94be5d30a`) inside isolated ephemeral Python `3.12` virtual environments. System Python was untouched.

## Final corrective dispositions (Items 1–6)

| Item | Area | Finding summary | Disposition | Implemented remediation and regression evidence |
|---|---|---|---|---|
| 01 | Authorization time separation | Separate trusted current authorization clock from historical `as_of` cutoffs, event `received_at`, `replayed_at`, `confirmed_at`, and purge `cutoff_at`; support deterministic test clock injection without allowing callers to select auth time | RESOLVED | Updated `TenantContextAuthority` in `src/geofintrust/storage/context.py` with a trusted server-side UTC clock provider (`clock` callable injected only at construction) and completely removed `now=` from `TenantContextAuthority.verify()` and every method across `StorageRepository`, `ReaderRepository`, `ConfigRepository`, and `EvaluationTruthRepository`. Verified via signature & clock unit tests (`test_tenant_execution_context_uses_trusted_clock_and_rejects_forgery_role_expiry`) and live DB historical-investigation vs expired-context regressions (`test_authorization_clock_separated_from_historical_and_domain_timestamps`). |
| 02 | Historical source completeness | Preserve append-only completeness confirmation history, prevent future confirmations from leaking into earlier `as_of` investigations, preserve `unknown` and `stale` states, and add a persisted-DB `GF-017` two-snapshot regression test | RESOLVED | Migration `0003_phase03a_final_remediation.py` adds RLS-protected append-only `operations.source_completeness_history` (`SELECT, INSERT` only for `gft_ingest_role`; `SELECT` for `gft_reader_role`; PIT index `(tenant_id, source, confirmed_at DESC, id DESC)`). Added `record_source_completeness_status()`, `SourceCompletenessSnapshot`, `get_source_completeness_as_of()`, and historical `as_of` completeness resolution in `get_reconciliation()`. Verified with full persisted-DB two-snapshot `GF-017` regression (`test_gf017_two_snapshot_persisted_historical_completeness_and_states`, matching [examples/first.json](../../examples/first.json) and [examples/update.json](../../examples/update.json)) plus append-only role denial checks. |
| 03 | Concurrent watermark updates | Enforce monotonic source completeness atomically at the database level and add concurrent confirmation regression tests | RESOLVED | Migration `0003_phase03a_final_remediation.py` installs PostgreSQL `BEFORE UPDATE` trigger `trg_enforce_monotonic_completeness` (`operations.enforce_monotonic_completeness()`) and CHECK constraints on `operations.source_watermarks`, atomically rejecting backward regressions or `NULL` resets of `complete_through_at` / `completeness_confirmed_at` with `check_violation`. Removed non-atomic Python pre-check in `confirm_source_completeness()`. Verified via multi-threaded concurrent barrier races (two waves of racing out-of-order confirmations) and direct raw SQL regression rejections (`test_concurrent_monotonic_completeness_enforced_atomically_at_db_level`). |
| 04 | Populated database migration | Test migration from a populated Phase 03 (`0001_initial_storage`) schema containing repeated conflicting variants, preserve historical accounting, and document treatment of any previously purged records without silently discarding evidence | RESOLVED | Updated `migrations/versions/0002_phase03a_remediation.py` to consolidate pre-existing duplicate `(tenant_id, source, event_id, conflicting_payload_sha256)` rows into `MIN(id)` with exact `occurrence_count`, `MIN(detected_at)`, `MAX(detected_at)`, and rebalanced `conflict_count` / `conflict_repeat_count` BEFORE creating `uq_quality_finding_variant`, and to explicitly reconcile any pre-`0002` quarantine purge delta (`quarantined_count > active_count`) via `quarantined_purged_count` and an unmistakable `operations.quarantine_purge_audit` row (`authorized_by_role = 'legacy-migration-0002'`, `authorized_principal = 'alembic-migration-0002'`, `context_id = NULL`, `reason = 'PRE_0002_UNTRACKED_PURGE_RECONCILED'`). Migration `0003` backfills existing confirmed/stale watermarks into `source_completeness_history`. Documented in [STORAGE_OPERATIONS.md](../runbooks/STORAGE_OPERATIONS.md) and verified live via `test_populated_phase03_0001_migration_preserves_conflicts_and_legacy_purges`. |
| 05 | Quarantine and retention safety | Review identifier hints across all quarantine categories, derive purge audit authority from verified execution context, enforce controlled reason codes, and block premature retention cutoffs | RESOLVED | Tightened `src/geofintrust/contracts/ingestion.py` with explicit `_HINT_ALLOWED_REASONS = {"AMBIGUOUS_CURRENCY", "INVALID_TIMESTAMP", "SCHEMA_VALIDATION_ERROR"}` after verifying `event_type` ahead of currency checks, suppressing `event_id_hint` (`None`) on all 7 untrusted preflight failure categories. Updated `purge_expired_quarantine()` and migration `0003` to derive `authorized_by_role`, `authorized_principal`, `context_id`, and `purged_at` strictly from verified `TenantExecutionContext` and trusted clock, enforce controlled reason codes (`TTL_EXPIRED`, `RETENTION_POLICY_PURGE`, `LEGAL_ERASURE_APPROVED`, plus migration-only `PRE_0002_UNTRACKED_PURGE_RECONCILED`), and reject premature future cutoffs (`cutoff_at > auth_now` and DB CHECK `cutoff_at <= purged_at`). Verified in `test_quarantine_event_id_hint_strict_allowlist_across_all_categories` and `test_quarantine_expiry_purge_reconciliation_and_retention_safety`. |
| 06 | Dependency group completeness | Verify required active direct dependency groups cannot silently disappear from `pyproject.toml` while preserving intentionally deferred research tracks | RESOLVED | Added explicit `direct_dependencies` arrays per Python track in [supply_chain/policy.json](../../supply_chain/policy.json) (`runtime`: 7 direct packages, `development`: 3 direct packages, `research_cpu`: `[]`, `research_accel`: `[]`). Updated `validate_pyproject()` in [tools/check_supply_chain.py](../../tools/check_supply_chain.py) to require every active locked track's optional-dependency group and assert exact package-set equality against policy while allowing deferred empty tracks (`research-cpu`, `research-accel`) to remain empty or omitted. Expanded `selftest` to 27 negative/tamper rejections + 1 positive check and added `test_reject_missing_active_direct_dependency_groups_while_preserving_deferred_tracks`. |

## Changes and affected contracts

Created 2 files in this verification pass:

- `migrations/versions/0003_phase03a_final_remediation.py` — reversible migration adding append-only `operations.source_completeness_history` (FORCE RLS + PIT index + backfill), DB-level monotonic trigger `trg_enforce_monotonic_completeness`, watermark completeness CHECK constraints, and retention purge audit columns/CHECK constraints.
- `docs/delivery/PHASE_03A_ADDENDUM_REPORT.md` — this final verification addendum.

Updated files in this verification pass:

- [supply_chain/policy.json](../../supply_chain/policy.json) (`direct_dependencies` per Python track and 43-file `clean_build_manifest`), [tools/check_supply_chain.py](../../tools/check_supply_chain.py) (active group completeness checks + 27 negative selftests), `tools/check_kit.py` (registered `PHASE_03A_ADDENDUM_REPORT`).
- `src/geofintrust/contracts/ingestion.py` (strict `_HINT_ALLOWED_REASONS` allowlist and preflight ordering).
- `src/geofintrust/storage/{__init__,context,models,roles,repository,truth_store}.py` (trusted clock authority, historical completeness queries, atomic DB-backed monotonicity, derived purge context authority, controlled reason codes, cutoff guard).
- `migrations/versions/0002_phase03a_remediation.py` (lossless populated-database conflict consolidation and explicit pre-`0002` legacy quarantine purge audit reconciliation).
- `tests/test_phase01_supply_chain.py`, `tests/test_phase02_contracts.py`, and `tests/test_phase03_storage.py`.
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
# Standalone individual live DB test runs (all 10 mandatory live DB tests run one-by-one):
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
| Full `pytest` suite (`GFT_REQUIRE_LIVE_DB=1`) | 69 | 0 | 0 | `5.05s` across `test_phase01_supply_chain.py` (6), `test_phase02_contracts.py` (49), `test_phase03_storage.py` (14: 4 unit + 10 mandatory live PostGIS integration tests) |
| Standalone individual live PostGIS DB tests (`GFT_REQUIRE_LIVE_DB=1`) | 10 | 0 | 0 | Every one of the 10 mandatory live DB tests passed independently in isolation (`1 passed, 0 failed, 0 skipped` each): Alembic `0003`↔`0002`↔`0001`↔`base` + PostGIS distance, authorization clock separation, `T01` 100× replay + repeated conflicts, quarantine purge reconciliation + retention safety, persisted-DB `GF-017` two-snapshot historical completeness + `unknown`/`stale` states, multi-threaded concurrent monotonic watermark updates + DB trigger rejection, populated `0001` → `head` migration preserving conflicts & legacy purges, atomic rollback + historical replay, sealed context + RLS + 4 roles, and self-contained 10-table backup/restore |
| Supply-chain CLI (`check_supply_chain.py all`, Python `3.14.4` & `3.12.16`) | 2 | 0 | 0 | Both interpreters: 6 locks valid (52 Python, 0 browser, 1 image), identical 43-file deterministic archive `sha256=5417155eb4685c70908b5927289d810b025a962e15afb9ad9b3352baddb699d6`, verified 53-component CycloneDX 1.5 SBOM, 5/5 offline isolated checks, 27 negative/tamper rejections + 1 positive check |
| Static analysis (`ruff check src migrations tests tools/check_supply_chain.py`) | 1 | 0 | 0 | `rc=0`, `All checks passed!` (`0` errors) |
| Documentation & mirror validation (`tools/check_kit.py`) | 1 | 0 | 0 | 54 Markdown files, 391 local links, 40 ordered phases, exact full-plan mirror parity, offline `GF-017` regressions |
| Privacy & ignore probes (`tools/check_privacy.py`) | 106 | 0 | 0 | 88 exclusions + 18 eligible probes passed; static `.dockerignore` deny-all PASS |
| Synthetic tabletop (`tools/read_demo.py {first,update,compare}`) | 3 | 0 | 0 | All 3 modes exited 0 |
| Git hygiene, new-file eligibility, container cleanup & privacy scan | 1 | 0 | 0 | `git diff --check` clean, both new files eligible, 0 privacy hits, 0 newline issues, 0 stray PostGIS containers, 0 staged files, 0 historical reports altered |

## Redacted evidence locations and test IDs

- Supply-chain verifier, policy & regressions: [supply_chain/policy.json](../../supply_chain/policy.json), [pyproject.toml](../../pyproject.toml), [tools/check_supply_chain.py](../../tools/check_supply_chain.py), `tests/test_phase01_supply_chain.py`.
- Quarantine hint gating & regressions: `src/geofintrust/contracts/ingestion.py`, `tests/test_phase02_contracts.py`.
- Storage, separated authorization clock, historical completeness, monotonic DB trigger, populated migration `0002` + `0003`, retention safety & regressions: `src/geofintrust/storage/*`, `migrations/versions/0002_phase03a_remediation.py`, `migrations/versions/0003_phase03a_final_remediation.py`, `tests/test_phase03_storage.py`.
- Deterministic 43-file clean-room archive SHA-256 (identical on Python `3.14.4` and `3.12.16`): `5417155eb4685c70908b5927289d810b025a962e15afb9ad9b3352baddb699d6`.
- Updated specifications: [DATA.md](../architecture/DATA.md), [THREAT_MODEL.md](../architecture/THREAT_MODEL.md), [STORAGE_OPERATIONS.md](../runbooks/STORAGE_OPERATIONS.md).

## Security, data rights, safety and privacy review

- **All six remaining corrective items closed with automated regressions and zero skipped acceptance tests under `GFT_REQUIRE_LIVE_DB=1`.**
- **Strict authorization clock separation:** Caller-supplied historical cutoffs, event receipt times, replay timestamps, completeness confirmation timestamps, and retention purge cutoffs can no longer influence capability validity.
- **No future completeness leakage:** `operations.source_completeness_history` is append-only (`SELECT, INSERT` only for `gft_ingest_role`), RLS-enforced, and filtered strictly by `confirmed_at <= as_of`, preserving `unknown` and `stale` states across persisted `GF-017` two-snapshot queries.
- **Database-enforced monotonicity and retention safety:** `trg_enforce_monotonic_completeness` prevents concurrent or raw-SQL watermark regressions atomically inside PostgreSQL; `purge_expired_quarantine()` and DB CHECK constraints block premature future cutoffs and uncontrolled reason strings while deriving audit authority strictly from verified execution contexts.
- **Privacy & Git discipline ([SECURITY.md](../../SECURITY.md) & [DECISIONS.md](../decisions/DECISIONS.md) ADR-11):** Zero personal identities, Git metadata values, local paths, or system inventories recorded. Zero Git staging, commits, or pushes occurred.

## Limitations, residual risks and rollback

- **Limitations:** Engineering self-verified this Phase 03A final corrective pass without a subsequent external reviewer recheck. Service-level cross-record governance checks (evidence existence in store, authoritative policy registry resolution, RBAC separation of duties, model provenance) remain explicitly assigned to future phases (`04`, `17`, `18`, `20`, `23`, `24`, `26`).
- **Residual risks:** `TenantContextAuthority` currently uses an in-process runtime signing key for local/test isolation; production deployments (Phase 18+) must bind context issuance strictly to verified OIDC/Keycloak tokens and managed secret-store key rotation. Populated-database consolidation in migration `0002` intentionally preserves the earliest `finding_id` per duplicate conflict variant alongside exact cumulative occurrence counts and first/last timestamps, while recording any pre-`0002` untracked quarantine purge delta explicitly under `PRE_0002_UNTRACKED_PURGE_RECONCILED` (original pre-`0002` per-purge timestamps/operators did not exist in the `0001` schema). Periodic `pip-audit` and `postgis/postgis` digest refreshes remain scheduled by `2027-03-29 UTC`.
- **Rollback:** Migration `0003_phase03a_final_remediation` cleanly downgrades to `0002_phase03a_remediation`, `0001_initial_storage`, and `base` (verified in live tests). Because zero Git commits occurred and system Python was untouched, workspace rollback cleanly restores prior state.

## Next permitted milestone and owner decision

- **Phase 03A (final corrective pass):** `PASS WITH LIMITATIONS` (all original 17 findings and all 6 final verification issues resolved and regression-tested with `0` skipped live acceptance tests).
- **Phase 04 · Build a first vertical slice:** Ready to begin upon separate explicit owner authorization. Execution stopped strictly before Phase 04 as instructed.
- **Git checkpoint:** Remains exclusively under owner control (zero Git staging, commits, or pushes performed).
