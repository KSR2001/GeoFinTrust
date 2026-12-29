# Phase 03A remediation record

## Phase ID and objective

**Executive summary — Phase 03A (Foundation correctness, security and regression remediation): PASS WITH LIMITATIONS.**

Phase 03A is an internal subdivision of Phase 03 resolving all 17 findings raised by an independent read-only review across Phases 01, 02, and 03 while preserving the `00–39` roadmap, all historical completion reports, all Phase 01B approved locks and container digests, and zero-dependency offline verification. **Phase 04 has not begun. Zero new external packages were added, zero stray containers remain, and zero Git staging, commits, config edits, or remote pushes were performed.**

## Owner role, reviewer role and review date

Backend, security, data, and platform own the affected Foundation gates. Engineering completed Phase 03A remediation and verification on 2026-12-29 UTC. Independent re-verification by a separate reviewer remains pending.

## Status, unmet prerequisites and dependencies

- **Preserved historical records:** `PHASE_00_REPORT.md`, `PHASE_00C_REPORT.md`, `PHASE_00D_REPORT.md`, `PHASE_01_REPORT.md`, `PHASE_01B_REPORT.md`, `PHASE_02_REPORT.md`, and `PHASE_03_REPORT.md` remain completely unmodified.
- **Approved dependencies unchanged:** Used strictly the Phase 01B owner-approved `runtime.lock.txt` (20 Python packages), `development.lock.txt` (32 Python packages), and `images.lock.json` (`docker.io/postgis/postgis@sha256:c4c424f996dad4a871e94ec161c8cebe9721e7654d5cef36a3d2b0b94be5d30a`) inside isolated ephemeral Python `3.12` virtual environments. System Python was untouched.

## Finding dispositions (Findings 1–17)

| ID | Scope | Finding summary | Disposition | Implemented remediation and regression evidence |
|---|---|---|---|---|
| 01 | Phase 01 | Reject missing required runtime lock entries and missing approved container images | RESOLVED | `tools/check_supply_chain.py` now checks reverse set completeness (`set(approved) - seen`) across all Python, browser, and OCI image tracks and rejects empty locked tracks. Verified in `selftest` (#19–20) and `tests/test_phase01_supply_chain.py`. |
| 02 | Phase 01 | Enforce agreement between `pyproject.toml`, `policy.json`, and actual lockfiles | RESOLVED | `validate_pyproject()` enforces exact `==version` pins, strict optional-group-to-track mapping, and 3-way version equality across `pyproject.toml`, `policy.json`, and parsed lockfiles. Verified in `selftest` (#21–23) and `tests/test_phase01_supply_chain.py`. |
| 03 | Phase 01 | Strengthen SBOM verification for missing, extra, inconsistent, or altered entries/hashes | RESOLVED | `verify_sbom()` compares root metadata, `metadata.properties`, component count/uniqueness, and every component's `(type, track, name, version, purl, sorted SHA-256 hashes)` against the locked resolution. Verified in `selftest` (#11–17) and `tests/test_phase01_supply_chain.py`. |
| 04 | Phase 01 | Add permanent negative regression tests | RESOLVED | Expanded `tools/check_supply_chain.py selftest` to 25 negative/tamper rejections + 1 positive check and added permanent `tests/test_phase01_supply_chain.py` (5 passing tests). |
| 05 | Phase 02 | Enforce gateway-authoritative `received_at` timestamps | RESOLVED | `ingest_record()` unconditionally stamps `received_at = context.received_at` and `available_at = context.effective_available_at` (removed `setdefault`). Spoofed/backdated caller timestamps cannot override gateway clock; future `occurred_at` is quarantined. Verified in `test_gateway_authoritative_received_at_and_governed_available_at`. |
| 06 | Phase 02 | Separate explicitly trusted historical replay mechanism and independently governed feature availability | RESOLVED | Added `HistoricalReplayContext` and `ingest_historical_replay()` (plus `StorageRepository.replay_and_store()`), enforcing `received_at <= replayed_at` and independently governed `feature_available_at` / `feature_availability_lag_seconds`; cross-context misuse raises `TypeError`. Verified in Phase 02 and Phase 03 tests. |
| 07 | Phase 02 | Malformed `event_type` inputs always produce controlled redacted quarantine | RESOLVED | `_preflight_common()` validates `isinstance(event_type, str)` (and string types for `schema_version`, `tenant_id`, `source`) prior to set lookup; unhashable lists/dicts/ints/bools/None quarantine cleanly as `UNSUPPORTED_EVENT_TYPE`. Verified across 6 parametrized cases. |
| 08 | Phase 02 | Strengthen nested immutability for event contracts | RESOLVED | `EventEnvelope.attrs` defensively copies input mappings and freezes them inside `types.MappingProxyType` (`ImmutableScalarAttrs` with JSON serializer). In-place item mutation raises `TypeError` and external dict mutations do not affect the model. Verified in `test_event_envelope_nested_attrs_deeply_immutable`. |
| 09 | Phase 02 | Prevent untrusted diagnostic field names and values from entering quarantine summaries or audit records | RESOLVED | `assert_no_secret_fields()` emits static category strings only (never echoing keys/values); `_sanitized_validation_summary()` filters error locations strictly against `model_cls.model_fields` (emitting `"unexpected_field"` for extras); `event_id_hint` is suppressed on secret-field quarantine. Verified in `test_quarantine_summaries_exclude_untrusted_field_names_and_values`. |
| 10 | Phase 02 | Governance timestamp, applicability, evidence, and score consistency + service-level boundary assignment | RESOLVED | Enforced contract-level checks in `governance.py` (see boundary table below) and explicitly assigned stateful/cross-record checks in [DATA.md](../architecture/DATA.md). Verified in `test_governance_timestamp_applicability_evidence_and_score_consistency`. |
| 11 | Phase 03 | Correct quarantine reconciliation after authorized expiry and purge with cumulative auditability | RESOLVED | Migration `0002_phase03a_remediation.py` adds `source_watermarks.quarantined_purged_count` and RLS-protected `operations.quarantine_purge_audit`. `purge_expired_quarantine()` updates counts and audit atomically; `ReconciliationReport.is_reconciled` enforces `cumulative == active + purged` and `purged == audited_purged`, while exposing `expired_unpurged_quarantined`. Verified in `test_quarantine_expiry_purge_reconciliation_and_audit_trail`. |
| 12 | Phase 03 | Distinguish latest observation/receipt times from authoritative completeness watermarks | RESOLVED | Migration `0002` renames `last_occurred_at`/`last_received_at` to `latest_occurred_at`/`latest_received_at` and adds `complete_through_at` (`NULL`), `completeness_status` (default `'unknown'`), `completeness_manifest_ref`, and `completeness_confirmed_at`. Event ingestion never sets completeness; monotonic `confirm_source_completeness()` confirms it explicitly. Verified in `test_authoritative_completeness_watermark_distinct_from_latest_event`. |
| 13 | Phase 03 | Establish a trusted tenant execution-context boundary alongside DB RLS and role separation | RESOLVED | Added `src/geofintrust/storage/context.py` (`TenantContextAuthority` issuing HMAC-SHA256 sealed, role-scoped, expiring `TenantExecutionContext`). All repositories verify context seal, role scope, expiry, and tenant match prior to setting transaction-local `app.current_tenant` RLS. Verified in unit and live DB tests. |
| 14 | Phase 03 | Make database integration tests independently reproducible without execution-order dependence | RESOLVED | Added per-test `isolated_db` fixture truncating all 9 tables with `RESTART IDENTITY CASCADE` and self-contained data seeding in every live DB test. Verified by running all 7 live DB tests individually standalone (`7/7 passed`). |
| 15 | Phase 03 | Strict acceptance-test behavior preventing silent skips on unexpected container startup failure | RESOLVED | Added `GFT_REQUIRE_LIVE_DB=1` strict mode (missing Docker fails instead of skipping) and ensured unexpected container launch failures ALWAYS call `pytest.fail`. Verified via unit regression test and full `GFT_REQUIRE_LIVE_DB=1` run (`0 skipped`). |
| 16 | Phase 03 | Define and test repeated conflicting duplicate behavior without alert flooding | RESOLVED | Migration `0002` adds `UNIQUE (tenant_id, source, event_id, conflicting_payload_sha256)`, `occurrence_count`, and `last_seen_at` on `operations.quality_findings`, plus `conflict_repeat_count` on `operations.source_watermarks`. Identical repeated conflict variants increment counts without duplicate findings or outbox alerts; distinct conflict variants create separate findings. Verified in `test_t01_replay_100_times_and_repeated_conflicting_duplicates`. |
| 17 | Phases 01–03 | Add regression tests for all corrected defects | RESOLVED | All 16 functional/security remediations are covered by permanent automated regression tests across `tests/test_phase01_supply_chain.py`, `tests/test_phase02_contracts.py`, and `tests/test_phase03_storage.py`. |

### Governance contract-level versus service-level check assignment (Finding 10)

| Check category | Enforced at contract level (`src/geofintrust/contracts/governance.py`) | Assigned to service layers (future phases) |
|---|---|---|
| Timestamps & windows | `occurred_at <= received_at`, `effective_from < effective_until`, `period_start <= period_end <= assessed_at`, applicable period inside `[effective_from, effective_until]`, `window_end <= updated_at`, `as_of <= queried_at` | Verifying every cited `evidence_id` exists in `evidence.observable_events` with `available_at <= decision_at`/`assessed_at` (Phases 04, 24) |
| Policy & applicability | Applicable outcomes cannot fall outside declared `[effective_from, effective_until]`; `NOT_APPLICABLE` / `UNMAPPED` permitted outside window | Resolving authoritative policy revisions, supersession, and legal applicability from the policy registry (Phase 23) |
| Evidence & outcomes | `PASS` and `FAIL` require non-empty unique `evidence_ids` and `population_count > 0`; `CONFLICT` requires non-empty evidence; `denied` query receipts forbid non-empty `returned_field_classes` | Verifying reviewer/approver separation of duties and RBAC grants (Phases 18, 24); verifying external institutional action receipts for `confirmed_receipt` (Phases 20, 26) |
| Scores & uncertainty | `score_kind='none'` forbids available score or uncertainty; `score_status='available'` requires numeric `score_value`; `unavailable`/`not_applicable` forbid numeric `score_value` and `uncertainty` | Verifying model artifact digests, calibration provenance, and feature-version replay parity (Phase 17) |

## Changes and affected contracts

Created 4 files in Phase 03A:

- `src/geofintrust/storage/context.py` — HMAC-SHA256 sealed `TenantExecutionContext` and `TenantContextAuthority`.
- `migrations/versions/0002_phase03a_remediation.py` — reversible migration for quarantine purge audit, authoritative completeness watermarks, and repeated conflicting-duplicate deduplication.
- `tests/test_phase01_supply_chain.py` — permanent Phase 01 supply-chain and SBOM regression suite.
- `docs/delivery/PHASE_03A_REPORT.md` — this remediation record.

Updated files in Phase 03A:

- `tools/check_supply_chain.py` (Findings 1–4), `tools/check_kit.py` (registered `PHASE_03A_REPORT`).
- `src/geofintrust/contracts/{__init__,common,events,governance,ingestion}.py` (Findings 5–10).
- `src/geofintrust/storage/{__init__,models,roles,repository,truth_store}.py` (Findings 11–13, 16).
- `tests/test_phase02_contracts.py` and `tests/test_phase03_storage.py` (Findings 5–17).
- [docs/architecture/DATA.md](../architecture/DATA.md), [docs/architecture/THREAT_MODEL.md](../architecture/THREAT_MODEL.md), [docs/runbooks/STORAGE_OPERATIONS.md](../runbooks/STORAGE_OPERATIONS.md), [GeoFinTrust-Full-Plan.md](../../GeoFinTrust-Full-Plan.md), [supply_chain/policy.json](../../supply_chain/policy.json), and [PROJECT_STATUS.md](../../PROJECT_STATUS.md).

## Software versions, generic execution mode, command and fixture versions

- **Generic execution mode:** `cpu-only (default)`. No host, OS, hardware, network, or local path inventory collected.
- **Software versions verified:** Python `3.12.16` (hash-locked Phase 01B runtime + dev venv), Python `3.14.4` (offline stdlib kit), PostgreSQL 17 + PostGIS 3.7 (`docker.io/postgis/postgis@sha256:c4c424f996dad4a871e94ec161c8cebe9721e7654d5cef36a3d2b0b94be5d30a`), `pytest 9.2.0`, `ruff 0.17.8`, `pydantic 2.14.4`, `sqlalchemy 2.1.10`, `alembic 1.20.1`, `psycopg 3.3.11` (binary), Docker CLI `29.10.2`, Git `2.53.0`.
- **Commands verified:**

```sh
# Inside isolated hash-locked Python 3.12 venv with GFT_REQUIRE_LIVE_DB=1:
GFT_REQUIRE_LIVE_DB=1 pytest -q tests
GFT_REQUIRE_LIVE_DB=1 pytest -q tests/test_phase01_supply_chain.py
GFT_REQUIRE_LIVE_DB=1 pytest -q tests/test_phase02_contracts.py
GFT_REQUIRE_LIVE_DB=1 pytest -q tests/test_phase03_storage.py
# Standalone individual live DB test runs (all 7 tests run one-by-one):
GFT_REQUIRE_LIVE_DB=1 pytest -q tests/test_phase03_storage.py::<test_name>
ruff check src migrations tests tools/check_supply_chain.py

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
| Full `pytest` suite (`GFT_REQUIRE_LIVE_DB=1`) | 64 | 0 | 0 | `4.11s` across `test_phase01_supply_chain.py` (5), `test_phase02_contracts.py` (48), `test_phase03_storage.py` (11) |
| Standalone individual live PostGIS DB tests (`GFT_REQUIRE_LIVE_DB=1`) | 7 | 0 | 0 | Every one of the 7 live DB tests passed independently in isolation (`1 passed` each: Alembic `0001`↔`0002`/base + PostGIS distance, `T01` 100× replay + repeated conflicts, quarantine purge reconciliation + audit, completeness watermark vs latest event, atomic rollback + historical replay, sealed context + RLS + 4 roles, self-contained 9-table backup/restore) |
| Supply-chain CLI (`check_supply_chain.py all`, Python `3.14.4` & `3.12.16`) | 2 | 0 | 0 | Both interpreters: 6 locks valid (52 Python, 0 browser, 1 image), identical 42-file archive `sha256=60f7a7bf80a8ad5cc44630362971bd308b9fd19e86a1ec67f28dc8bda22ab5a6`, verified 53-component CycloneDX 1.5 SBOM, 5/5 offline isolated checks, 25 negative/tamper rejections + 1 positive check |
| Static analysis (`ruff check src migrations tests tools/check_supply_chain.py`) | 1 | 0 | 0 | `rc=0`, `All checks passed!` (`0` errors) |
| Documentation & mirror validation (`tools/check_kit.py`) | 1 | 0 | 0 | 53 Markdown files, 368 local links, 40 ordered phases, exact full-plan mirror parity, offline `GF-017` regressions |
| Privacy & ignore probes (`tools/check_privacy.py`) | 106 | 0 | 0 | 88 exclusions + 18 eligible probes passed; static `.dockerignore` deny-all PASS |
| Synthetic tabletop (`tools/read_demo.py {first,update,compare}`) | 3 | 0 | 0 | All 3 modes exited 0 |
| Git hygiene, new-file eligibility, container cleanup & privacy scan | 1 | 0 | 0 | `git diff --check` clean, all 4 new Phase 03A files eligible, 0 privacy hits, 0 newline issues, 0 stray PostGIS containers, 0 staged files, 0 historical reports altered |

## Redacted evidence locations and test IDs

- Supply-chain verifier & regressions: [tools/check_supply_chain.py](../../tools/check_supply_chain.py), `tests/test_phase01_supply_chain.py`.
- Remediated contracts & regressions: `src/geofintrust/contracts/*`, `tests/test_phase02_contracts.py`.
- Remediated storage, context authority, migration `0002`, and regressions: `src/geofintrust/storage/*`, `migrations/versions/0002_phase03a_remediation.py`, `tests/test_phase03_storage.py`.
- Deterministic 42-file clean-room archive SHA-256 (identical on Python `3.14.4` and `3.12.16`): `60f7a7bf80a8ad5cc44630362971bd308b9fd19e86a1ec67f28dc8bda22ab5a6`.
- Updated specifications: [DATA.md](../architecture/DATA.md), [THREAT_MODEL.md](../architecture/THREAT_MODEL.md), [STORAGE_OPERATIONS.md](../runbooks/STORAGE_OPERATIONS.md).

## Security, data rights, safety and privacy review

- **All 17 security and correctness findings closed with automated regressions.**
- **Zero raw secrets or untrusted diagnostic keys persisted:** Verified across `QuarantineRecord`, `operations.ingestion_quarantine`, and `operations.quarantine_purge_audit`.
- **Trusted context + DB RLS defense in depth:** Forged, wrong-role, cross-tenant, and expired `TenantExecutionContext` capabilities fail before database execution, while PostgreSQL `FORCE ROW LEVEL SECURITY` and 4 least-privilege non-superuser roles continue to fail closed at the engine layer.
- **Privacy & Git discipline ([SECURITY.md](../../SECURITY.md) & [ADR-11](../decisions/DECISIONS.md)):** Zero personal identities, Git metadata values, local paths, or system inventories recorded. Zero Git staging, commits, or pushes occurred.

## Limitations, residual risks and rollback

- **Limitations:** Engineering self-verified Phase 03A without an independent external reviewer recheck. Service-level cross-record governance checks (evidence existence in store, authoritative policy registry resolution, RBAC separation of duties, model provenance) remain assigned to their target phases (`04`, `17`, `18`, `20`, `23`, `24`, `26`).
- **Residual risks:** `TenantContextAuthority` currently uses an in-process runtime signing key for local/test isolation; production deployments (Phase 18+) must bind context issuance strictly to verified OIDC/Keycloak tokens and managed secret-store key rotation. Periodic `pip-audit` and `postgis/postgis` digest refreshes remain scheduled by `2027-03-29 UTC`.
- **Rollback:** Migration `0002_phase03a_remediation` cleanly downgrades to `0001_initial_storage` and `base` (verified in live tests). Because zero Git commits occurred and system Python was untouched, workspace rollback cleanly restores prior state.

## Next permitted milestone and owner decision

- **Phase 03A:** `PASS WITH LIMITATIONS` (all 17 review findings resolved and regression-tested).
- **Phase 04 · Build a first vertical slice:** Technically ready following Phase 03A remediation; awaits optional independent recheck and explicit separate owner authorization. Do not begin Phase 04 automatically.
- **Git checkpoint:** Remains under owner control (zero Git staging, commits, or pushes performed).
