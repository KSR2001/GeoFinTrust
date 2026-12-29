# Storage operations and recovery procedures

**Phase 03A final corrected baseline (2026-12-29 UTC).** This runbook defines PostgreSQL/PostGIS schema boundaries, trusted tenant execution contexts with separated authorization clocks, least-privilege roles, schema migrations (`0001_initial_storage` → `0002_phase03a_remediation` → `0003_phase03a_final_remediation` → `0004_phase03a_availability`), populated-database migration safeguards with historical finding-ID alias traceability, backup and clean-environment restore reconciliation, append-only historical completeness watermarks separating source confirmation time from trusted platform availability time with DB-enforced monotonicity, repeated conflict deduplication, and retention-safe quarantine purge procedures. Keep real credentials outside Git and bind local development databases strictly to loopback (`127.0.0.1`).

## Schema, context and role separation

Repository operations enforce defense in depth across three layers:

1. **Trusted tenant execution context and separated authorization clock (`TenantContextAuthority` / `TenantExecutionContext`):** Every repository method requires a server-issued, HMAC-SHA256 sealed, role-scoped (`ingest`, `reader`, `config`, `eval`), expiring capability context rather than a raw caller-supplied tenant string. Authorization expiry is evaluated exclusively against the authority's trusted current UTC execution clock — never against historical `as_of` cutoffs, event `received_at`, replay `replayed_at`, completeness `confirmed_at`, or retention `cutoff_at` timestamps. Deterministic test clocks may be injected only at `TenantContextAuthority` construction, never by repository callers. Forged, wrong-role, cross-tenant, or expired contexts fail before any database query executes.
2. **Fail-closed PostgreSQL Row-Level Security:** All eleven tables enforce `FORCE ROW LEVEL SECURITY` requiring transaction-local `app.current_tenant`. Unset or mismatched tenant sessions return zero rows and reject writes.
3. **Least-privilege non-superuser roles:**

| Schema | Tables | Purpose | Authorized roles | Explicitly denied |
|---|---|---|---|---|
| `evidence` | `observable_events` | Immutable v1 observable events, payload SHA-256 fingerprint, PostGIS `GEOGRAPHY(POINT, 4326)` | `gft_ingest_role` (`SELECT, INSERT` only), `gft_reader_role` (`SELECT`), `gft_eval_role` (`SELECT`) | `UPDATE` and `DELETE` for application roles; `gft_config_role` |
| `operations` | `ingestion_quarantine`, `quarantine_purge_audit`, `quality_findings`, `quality_finding_aliases`, `outbox_events`, `source_watermarks`, `source_completeness_history` | Redacted quarantine, privacy-safe purge audit, deduplicated conflict findings, historical finding-ID consolidation aliases, transactional outbox, counters, monotonic completeness watermarks, and append-only historical completeness confirmations | `gft_ingest_role` (scoped writes; strictly `SELECT, INSERT` on `quarantine_purge_audit` and `source_completeness_history`; `SELECT` only on `quality_finding_aliases`), `gft_reader_role` (`SELECT`) | `UPDATE`/`DELETE` on append-only audit/history/alias tables; `gft_config_role`, `gft_eval_role` |
| `private_config` | `runtime_settings` | Tenant-scoped adapter and operational configuration | `gft_config_role` (`SELECT, INSERT, UPDATE`) | `gft_ingest_role`, `gft_reader_role`, `gft_eval_role` |
| `research_truth` | `simulation_truth`, `later_outcomes` | Isolated offline evaluation truth and delayed outcomes | `gft_eval_role` (`SELECT, INSERT`) | `gft_ingest_role`, `gft_reader_role`, `gft_config_role`, `PUBLIC` |

## Deduplication, repeated conflicts and historical completeness availability

- Every observable event carries a unique key on `(tenant_id, source, event_id)` and a canonical SHA-256 digest over logical event content (`canonical_payload_sha256`, excluding delivery timestamps `received_at` and `available_at`).
- **Identical replay:** `INSERT ... ON CONFLICT DO NOTHING` matches the existing `payload_sha256`, increments `duplicate_count` in `operations.source_watermarks`, and returns the existing receipt without adding a second logical event or a duplicate outbox message.
- **Conflicting duplicate and repeated conflict variants:** `operations.quality_findings` enforces `UNIQUE (tenant_id, source, event_id, conflicting_payload_sha256)`.
  - First arrival of a distinct conflicting payload creates one analyst-facing `CONFLICTING_DUPLICATE` finding (`occurrence_count = 1`), emits one `quality.conflict_detected` outbox event, and increments `conflict_count` (original `evidence.observable_events` row remains untouched).
  - Repeated deliveries of the **exact same conflicting variant** atomically increment `quality_findings.occurrence_count` and `source_watermarks.conflict_repeat_count` and update `last_seen_at` without creating duplicate analyst findings or duplicate outbox alerts.
  - A second **distinct** conflicting payload creates a separate finding row and notification.
  - Historical finding identifiers consolidated from pre-`0002` schemas remain resolvable via `operations.quality_finding_aliases` and `ReaderRepository.resolve_quality_finding()`.
- **Latest seen times vs authoritative completeness history:** Event ingestion updates only `latest_occurred_at` and `latest_received_at`. Authoritative source completeness (`complete_through_at`, `completeness_status`, `completeness_manifest_ref`, `completeness_confirmed_at`, `completeness_available_at`) remains explicitly `unknown` (`NULL`) until confirmed via `confirm_source_completeness()` or explicitly transitioned via `record_source_completeness_status()` (`unknown` / `stale`).
- **Separation of source confirmation time from trusted platform availability time (H-01):** Every confirmation and explicit status transition records both the source/monitor timestamp (`confirmed_at`, validated `complete_through_at <= confirmed_at <= available_at`) and the trusted platform knowledge/availability timestamp (`available_at`, stamped unconditionally from the server's trusted execution clock `auth_now`).
- **Atomic database-level monotonicity:** PostgreSQL trigger `trg_enforce_monotonic_completeness` (`BEFORE UPDATE` on `operations.source_watermarks`) atomically rejects any concurrent or direct-SQL regression of `complete_through_at` or `completeness_available_at` (including clearing to `NULL`) with `check_violation`, rolling back the transaction cleanly so no stale history or outbox row persists. Legitimate late-arriving producer confirmations (earlier `confirmed_at` advancing `complete_through_at` at a newer `available_at`) succeed without regressing platform availability or corrupting earlier cutoffs.
- **Point-in-time historical completeness (`as_of`) and reconciliation field scoping:**
  - Every confirmation and status transition appends an immutable row to `operations.source_completeness_history` (`SELECT, INSERT` only for `gft_ingest_role`).
  - Both `get_source_completeness_as_of(..., as_of=...)` and `get_reconciliation(..., as_of=...)` filter strictly on `confirmed_at <= as_of AND available_at <= as_of` (ordered by `available_at DESC, confirmed_at DESC, id DESC`), ensuring late-arriving confirmations or delayed status changes can never retrospectively alter earlier `as_of` investigations while preserving explicit `unknown` and `stale` states.
  - `ReconciliationReport` explicitly separates **current operational accounting fields** (`counts_scope == "current"` evaluated at `reconciled_at`: `watermark_*`, `live_*`, `cumulative_quarantined`, `active_quarantined`, `purged_quarantined`, `audited_purged_quarantined`, `expired_unpurged_quarantined`, `live_outbox_total`, `latest_occurred_at`, `latest_received_at`) from **completeness snapshot fields** (`completeness_scope` in `{"current", "historical_as_of"}` at `completeness_as_of`: `complete_through_at`, `completeness_status`, `completeness_manifest_ref`, `completeness_confirmed_at`, `completeness_available_at`). Historical point-in-time investigations must read events via `list_events(..., cutoff_at=as_of)` and completeness via `get_source_completeness_as_of(..., as_of=as_of)` rather than current operational totals.

## Schema upgrade, populated-database migration and rollback

1. Export `GFT_DATABASE_URL` pointing to the loopback PostgreSQL/PostGIS database under the migration owner role (never commit credentials to `alembic.ini`).
2. Inspect revisions with `alembic current` and `alembic history` (`0001_initial_storage` → `0002_phase03a_remediation` → `0003_phase03a_final_remediation` → `0004_phase03a_availability`).
3. Apply upgrades inside a controlled window: `alembic upgrade head`.
   - **Populated Phase 03 (`0001`) conflict consolidation and alias traceability (M-01):** Before deleting redundant duplicate `(tenant_id, source, event_id, conflicting_payload_sha256)` rows and applying `uq_quality_finding_variant`, migration `0002_phase03a_remediation` creates RLS-protected `operations.quality_finding_aliases` (with a foreign key to canonical `operations.quality_findings`) and records every consolidated `historical_finding_id`, `canonical_finding_id`, `original_detected_at`, `original_status`, `consolidated_at`, and `consolidation_migration`. Historical `operations.outbox_events` rows remain unaltered and every archived finding reference remains resolvable via `ReaderRepository.resolve_quality_finding()`. The canonical row (`MIN(id)`) preserves `occurrence_count = COUNT(*)`, `detected_at = MIN(detected_at)`, `last_seen_at = MAX(detected_at)`, open-status precedence, and rebalanced `source_watermarks.conflict_count` + `conflict_repeat_count` totals.
   - **Populated Phase 03 (`0001`) legacy quarantine purge treatment:** Whenever `source_watermarks.quarantined_count` exceeds active `operations.ingestion_quarantine` rows during `0001` → `0002`, the migration preserves cumulative accounting by setting `quarantined_purged_count` to the exact delta and inserting an explicit audit row in `operations.quarantine_purge_audit` (`authorized_by_role = 'legacy-migration-0002'`, upgraded in `0003` with `authorized_principal = 'alembic-migration-0002'`, `context_id = NULL`, `reason = 'PRE_0002_UNTRACKED_PURGE_RECONCILED'`).
   - **Completeness history & availability backfill (`0002` → `0003` → `0004`):** Pre-existing confirmed/stale `source_watermarks` rows backfill cleanly into `operations.source_completeness_history` (`0003`) and populate `available_at = confirmed_at` / `completeness_available_at = completeness_confirmed_at` (`0004`) with zero evidence loss.
4. Verify role grants (`apply_role_grants`), RLS policies, monotonic trigger, and PostGIS availability (`SELECT PostGIS_Version()`).
5. To rehearse rollback on a non-production database, test `alembic downgrade 0003_phase03a_final_remediation`, `alembic downgrade 0002_phase03a_remediation`, `alembic downgrade 0001_initial_storage`, `alembic downgrade base`, and `alembic upgrade head`. Never downgrade a database holding retained audit history without a verified backup first.

## Backup, clean restore and count reconciliation

1. Create a consistent custom-format archive outside the repository checkout (never store `.dump` files in Git):
   ```sh
   pg_dump --format=custom --no-owner --no-privileges --dbname="$GFT_SOURCE_DB_URL" --file="$BACKUP_PATH"
   ```
2. Provision a fresh clean target database with PostGIS (`CREATE EXTENSION IF NOT EXISTS postgis`) and scoped roles (`deployment/postgres/init_roles.sh` or `provision_scoped_roles`).
3. Restore the archive into the clean target database and re-apply least-privilege role grants (`apply_role_grants`):
   ```sh
   pg_restore --clean --if-exists --no-owner --no-privileges --dbname="$GFT_TARGET_DB_URL" "$BACKUP_PATH"
   ```
4. Reconcile exact row counts across all eleven tables in all four schemas (`evidence.observable_events`, `operations.ingestion_quarantine`, `operations.quarantine_purge_audit`, `operations.quality_finding_aliases`, `operations.quality_findings`, `operations.outbox_events`, `operations.source_watermarks`, `operations.source_completeness_history`, `private_config.runtime_settings`, `research_truth.simulation_truth`, `research_truth.later_outcomes`) and confirm `ReconciliationReport.is_reconciled` holds:
   - `watermark_accepted == live_events`
   - `watermark_conflict == live_conflicts` and `watermark_conflict + watermark_conflict_repeat == SUM(quality_findings.occurrence_count)`
   - `cumulative_quarantined == active_quarantined + purged_quarantined` and `purged_quarantined == SUM(quarantine_purge_audit.purged_count)`
5. Re-run cross-tenant RLS denial, sealed-context denial, historical completeness lookup, and truth-role denial checks against the restored database.

## Expiry, retention and acceptance testing

- **Quarantine records (`operations.ingestion_quarantine`):** Carry explicit `expires_at` UTC timestamps (default 30 days), allowlisted diagnostic summaries, and strictly gated `event_id_hint` values (suppressed for malformed, oversized, secret-bearing, unsupported-version, unsupported-type, cross-tenant, and spoofed-source payloads).
- **Retention-safe quarantine purge (`purge_expired_quarantine`):**
  - Derives audit identity strictly from the verified `TenantExecutionContext` (`authorized_by_role = role_scope`, `authorized_principal = principal_id`, `context_id = context_id`, `purged_at = auth_now`) — never from caller-supplied role strings or timestamps.
  - Enforces controlled purge reason codes both in Python and via DB CHECK constraint (`TTL_EXPIRED`, `RETENTION_POLICY_PURGE`, `LEGAL_ERASURE_APPROVED`, plus migration-only `PRE_0002_UNTRACKED_PURGE_RECONCILED`).
  - Rejects any future retention cutoff (`cutoff_at > auth_now` in repository and `cutoff_at <= purged_at` DB CHECK constraint), preventing premature deletion.
  - Atomically deletes expired rows, increments `source_watermarks.quarantined_purged_count` per source, writes a privacy-safe row to `operations.quarantine_purge_audit`, and emits `quarantine.purged` to `operations.outbox_events`.
- **Observable evidence (`evidence.observable_events`):** Append-only for application roles (`retention_until` records policy expiry). Corrections append linked revision records rather than mutating prior rows.
- **Strict acceptance mode:** Run live database acceptance suites with `GFT_REQUIRE_LIVE_DB=1` so missing Docker or unexpected container startup failures fail hard rather than silently skipping mandatory tests.
