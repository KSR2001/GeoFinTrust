# Phase 03 completion record

## Phase ID and objective

**Executive summary — Phase 03: COMPLETE, PASS WITH LIMITATIONS (including acceptance target `T01`).**

Phase 03 implements the PostgreSQL 17 + PostGIS 3.7 storage layer (`src/geofintrust/storage/`), reversible Alembic migrations (`migrations/`), four separated schemas (`evidence`, `operations`, `private_config`, `research_truth`) with four least-privilege non-superuser database roles and forced Row-Level Security (`FORCE ROW LEVEL SECURITY`), idempotent `(tenant_id, source, event_id)` deduplication with canonical SHA-256 payload fingerprinting, conflicting-duplicate quality findings (`T01`), atomic transactional outbox processing, loopback-only PostGIS deployment templates (`deployment/postgres/`), and operational backup/restore/expiry procedures ([docs/runbooks/STORAGE_OPERATIONS.md](../runbooks/STORAGE_OPERATIONS.md)). **Zero new external packages were added, zero stray containers or dump files remain, and zero Git staging, commits, config edits, or remote pushes were performed.**

## Owner role, reviewer role and review date

Backend owns Phase 03. Engineering completed implementation and live PostGIS verification on 2026-12-29 UTC. Independent backend and security reviewer sign-off remains pending (same-session engineering verification).

## Status, unmet prerequisites and dependencies

- **Prerequisites satisfied:** Phase 00 closed ([PHASE_00D_REPORT.md](PHASE_00D_REPORT.md)), Phase 01 closed ([PHASE_01B_REPORT.md](PHASE_01B_REPORT.md)) with approved hash-pinned `sqlalchemy==2.1.10`, `alembic==1.20.1`, `psycopg==3.3.11`/`psycopg-binary==3.3.11`, `pydantic==2.14.4`, `pytest==9.2.0`, `ruff==0.17.8`, and immutable `docker.io/postgis/postgis@sha256:c4c424f996dad4a871e94ec161c8cebe9721e7654d5cef36a3d2b0b94be5d30a`; Phase 02 closed ([PHASE_02_REPORT.md](PHASE_02_REPORT.md)).
- **No new external dependencies:** All storage code and live PostGIS integration tests ran inside an isolated ephemeral Python `3.12` venv installed strictly from Phase 01B lockfiles (`--require-hashes --only-binary=:all: --no-deps`). System Python was untouched.

## Changes and affected contracts

Created 16 files:

- `alembic.ini`, `migrations/env.py`, `migrations/script.py.mako`, `migrations/versions/0001_initial_storage.py` — reversible Alembic migrations enabling `postgis`, creating the 4 separated schemas (`evidence`, `operations`, `private_config`, `research_truth`), 8 tables with unique/check constraints, `FORCE ROW LEVEL SECURITY` fail-closed policies (`NULLIF(current_setting('app.current_tenant', true), '')`), and scoped role grants.
- `deployment/postgres/compose.yml`, `deployment/postgres/.env.example`, `deployment/postgres/init_roles.sh` — loopback-only (`127.0.0.1`) PostgreSQL 17 + PostGIS 3.7 service pinned strictly to the Phase 01B immutable `@sha256:` digest, synthetic placeholder env template, and least-privilege role bootstrap script.
- `src/geofintrust/storage/__init__.py` — public storage exports (explicitly excludes isolated `truth_store.py`).
- `src/geofintrust/storage/models.py` — SQLAlchemy 2.x Core metadata across all 4 schemas plus minimal `GeographyPoint` (`GEOGRAPHY(POINT, 4326)`) type.
- `src/geofintrust/storage/fingerprint.py` — deterministic `canonical_payload_sha256()` hashing logical event fields (excluding transient delivery times `received_at`, `available_at`).
- `src/geofintrust/storage/roles.py` — parameterized `provision_scoped_roles()` and `apply_role_grants()` for `gft_ingest_role`, `gft_reader_role`, `gft_config_role`, and `gft_eval_role`.
- `src/geofintrust/storage/repository.py` — `StorageRepository` (atomic ingest + deduplication + conflicting-duplicate findings + transactional outbox + watermarks + quarantine expiry purge), `ReaderRepository` (scoped read-only queries + live reconciliation report), and `ConfigRepository`.
- `src/geofintrust/storage/truth_store.py` — isolated evaluation-only `EvaluationTruthRepository` strictly for `gft_eval_role`.
- [docs/runbooks/STORAGE_OPERATIONS.md](../runbooks/STORAGE_OPERATIONS.md) — operational runbook covering schema/role boundaries, Alembic upgrade/rollback, `pg_dump`/`pg_restore` clean-environment count reconciliation, and retention/expiry procedures.
- `tests/test_phase03_storage.py` — 7 unit and live PostGIS integration tests covering fingerprinting, AST truth-store isolation, Alembic upgrade/downgrade/upgrade + PostGIS distance, `T01` 100x replay + conflicting duplicate + reconciliation, secret quarantine redaction + atomic rollback + TTL purge, RLS cross-tenant denial + 4-role privilege boundaries, and live `pg_dump` → clean DB `pg_restore` → 8-table count reconciliation.
- `docs/delivery/PHASE_03_REPORT.md` — this completion record.

Modified 5 existing files:

- [supply_chain/policy.json](../../supply_chain/policy.json) — added the 13 Phase 03 storage, migration, and deployment template files to `clean_build_manifest` (total 40 reviewed files).
- `tools/check_kit.py` — registered `STORAGE_OPERATIONS` under `docs/runbooks` and `PHASE_03_REPORT` under `docs/delivery`.
- [README.md](../../README.md) — linked `STORAGE_OPERATIONS.md` and updated kit capabilities summary.
- [GeoFinTrust-Full-Plan.md](../../GeoFinTrust-Full-Plan.md) — mirrored `docs/runbooks/STORAGE_OPERATIONS.md` as section 27 with root-relative links.
- [PROJECT_STATUS.md](../../PROJECT_STATUS.md) — marked Phase 03 `Complete, PASS WITH LIMITATIONS` and Phase 04 technically ready awaiting authorization.

`LICENSE`, `examples/*`, `.gitignore`, `.dockerignore`, all Phase 00–02 reports, and all Phase 01B lockfiles remain unchanged.

## Software versions, generic execution mode, command and fixture versions

- **Generic execution mode:** `cpu-only (default)`. No host, OS, hardware, network, or local path inventory collected.
- **Software versions verified:** Python `3.12.16` (hash-locked `sqlalchemy 2.1.10`, `alembic 1.20.1`, `psycopg 3.3.11` binary, `pydantic 2.14.4`, `pytest 9.2.0`, `ruff 0.17.8`), Python `3.14.4` (offline stdlib kit), PostgreSQL 17 + PostGIS 3.7 (`docker.io/postgis/postgis@sha256:c4c424f996dad4a871e94ec161c8cebe9721e7654d5cef36a3d2b0b94be5d30a`), Docker CLI `29.10.2`, Git `2.53.0`.
- **Fixtures:** `tests/fixtures/v1_login_transfer.json` (`schema_version = "1.0"`, synthetic `DEMO` and `TENANT-B` tenants) and `examples/{first,update}.json` (`GF-017`).
- **Commands verified:**

```sh
# Isolated hash-locked Python 3.12 venv (runtime.lock.txt + development.lock.txt):
pytest -v tests
ruff check src migrations tests tools/check_supply_chain.py

# Zero-dependency offline checks:
python3 -I -B tools/check_kit.py
python3 -I -B tools/check_privacy.py
python3 -I -B tools/read_demo.py first
python3 -I -B tools/read_demo.py update
python3 -I -B tools/read_demo.py compare
python3 -I -B tools/check_supply_chain.py all
python3.12 -I -B tools/check_supply_chain.py all
git diff --check
```

## Expected versus measured results, pass, fail and skipped counts

| Check | Expected | Measured | Status |
|---|---|---|---|
| Full pytest suite (`tests/test_phase02_contracts.py` + live PostGIS `tests/test_phase03_storage.py`) | 37 Phase 02 contract tests + 7 Phase 03 storage tests (`T01` 100x replay + conflict + reconciliation, Alembic upgrade/downgrade/upgrade + PostGIS distance, quarantine redaction + atomic rollback + expiry, cross-tenant RLS + 4-role boundaries, `pg_dump`/`pg_restore` clean-DB count reconciliation) pass | `44 passed, 0 failed` (`4.07s`) against live ephemeral PostGIS 17/3.7 container; ephemeral container removed cleanly after run | PASS |
| Static analysis (`ruff check src migrations tests tools/check_supply_chain.py`) | Zero lint or security-style errors across all Phase 01–03 Python code | `rc=0`, `All checks passed!` (`0` errors) | PASS |
| Kit structure & full-plan mirror (`check_kit.py`) | Registered Markdown inventory, local links, 40 ordered phases, exact full-plan mirror, offline `GF-017` checks | 52 Markdown files, 353 local links, 40 phases, offline case checks passed | PASS |
| Privacy & ignore probes (`check_privacy.py`) | 106 Git probes pass; `.dockerignore` deny-all (`**`) PASS | `106 passed, 0 failed`; Docker static policy PASS | PASS |
| Supply-chain rebuild, SBOM & offline path (`check_supply_chain.py all`) | Valid 6-track locks, identical 40-file rebuild `sha256` on Python `3.14.4` and `3.12.16`, verified 53-component CycloneDX 1.5 SBOM, 5 isolated CPU-only checks, 14 negative/tamper rejections + 1 positive check | Identical `sha256=0b9a3d719fa3000db112043bd276a06285cc588e4231d50b2d009518d16c3025` (40 files) on both `3.14.4` and `3.12.16`; all checks passed | PASS |
| New-file ignore eligibility, whitespace & privacy scan | Zero new files accidentally ignored, clean `git diff --check`, 0 privacy/newline hits, 0 staged files | All 16 new Phase 03 files eligible; `0` privacy hits; `0` newline issues; `0` staged files | PASS |

**Totals:** 6 check suites passed (44 pytest tests including live `T01` and backup/restore + 106 privacy probes + 14 supply-chain selftests + 5 isolated offline checks), 0 failed, 0 skipped.

**Defects caught and fixed during Phase 03:**
- During initial live PostGIS testing, `pg_isready` without `-h 127.0.0.1` matched the temporary Unix-socket `initdb` server before the final TCP server restarted. Switching readiness checks to TCP SQL (`SELECT 1` retry in tests and `pg_isready -h 127.0.0.1` in `compose.yml`) resolved the startup race cleanly.
- Missing `qualname` keys under `[logger_sqlalchemy]` and `[logger_alembic]` and missing `path_separator = os` in `alembic.ini` were caught on the first migration run and fixed cleanly with zero warnings.
- An initial test helper counted rows under the superuser `gft_migrator` inside a per-tenant loop, double-counting because superusers bypass RLS (`BYPASSRLS`); updated to count physical rows directly under admin while verifying strict RLS filtering under non-superuser `gft_reader_role`.

## Redacted evidence locations and test IDs

- Acceptance test `T01` ([ACCEPTANCE.md](ACCEPTANCE.md)): verified in `test_t01_replay_100_times_and_conflicting_duplicate_with_reconciliation` (`1` accepted logical event, `99` idempotent duplicates, `1` `CONFLICTING_DUPLICATE` quality finding, immutable original event preserved, atomic outbox notifications, reconciled counters matching live tables).
- Storage package & migrations: `src/geofintrust/storage/*`, `migrations/versions/0001_initial_storage.py`, `alembic.ini`, `deployment/postgres/*`.
- Operational runbook: [docs/runbooks/STORAGE_OPERATIONS.md](../runbooks/STORAGE_OPERATIONS.md).
- Deterministic 40-file clean-room archive SHA-256 (verified identically on Python `3.14.4` and `3.12.16`): `0b9a3d719fa3000db112043bd276a06285cc588e4231d50b2d009518d16c3025`.

## Security, data rights, safety and privacy review

- **Database-enforced truth & config isolation:** Verified against live PostgreSQL 17 that `gft_ingest_role` and `gft_reader_role` receive `InsufficientPrivilege` (`permission denied`) on `research_truth.*` and `private_config.*`, and `gft_ingest_role` cannot `UPDATE` or `DELETE` `evidence.observable_events`.
- **Fail-closed Row-Level Security:** Verified under `gft_reader_role` that querying another tenant (`TENANT-B`) while scoped to `DEMO`, or querying with `app.current_tenant` unset, returns `0` rows both before and after backup/restore.
- **No secrets or dumps persisted:** Ephemeral test passwords were generated transiently in memory; `.env.example` holds placeholder strings only; backup dump existed solely inside the ephemeral container and was removed with the container; `0` privacy hits across all created and modified files. Zero Git commits or pushes occurred.

## Limitations, residual risks and rollback

- **Limitations:** Engineering self-verified Phase 03 without separate external reviewer sign-off. Outbox notification delivery currently updates row status in PostgreSQL (no external queue or background worker daemon yet; bounded worker/HTTP slice belongs to Phase 04+). Live PostGIS tests require local Docker (`test_phase03_storage.py` skips DB integration tests explicitly if Docker is absent while retaining offline unit checks).
- **Residual risks:** Production deployments must replace the local loopback superuser bootstrap with institution-managed PostgreSQL certificates, TLS, secret-store rotation, and encrypted off-host backup retention.
- **Rollback:** Schema rollback is verified via `alembic downgrade base`; workspace rollback removes the 16 newly created Phase 03 files and restores the 5 modified files with zero Git commits or system Python modifications.

## Next permitted milestone and owner decision

- **Phase 03:** `Complete, PASS WITH LIMITATIONS` (`T01` verified).
- **Phase 04 · Build a first vertical slice:** Technically ready, awaiting separate owner authorization (feed one synthetic login + transfer through validation, PostgreSQL storage, deterministic rule evaluation, evidence pointer, source watermark, and matching read-only CLI + FastAPI HTTP JSON contract with zero LLM/MCP dependencies).
- **Git checkpoint:** Remains under owner control (zero Git staging, commits, or pushes performed).
