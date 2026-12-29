# Operating and releasing GeoFinTrust

## Preflight

Verify signed release identity, source revision, hashes, SBOM, database migrations, dependencies, storage capacity and approved client versions. Check organization isolation, clock, certificates, local model and map inventory, secret injection and retention. Keep test accounts isolated. The development identity realm, local HTTP and mock ledger cannot be promoted in place.

## Monitor

Track source and ingestion lag, duplicates and gaps, case backlog, expired approvals, stale rules, calibration drift, location-source mix, unsupported decisions, tool denials, evidence-access volume, inference errors and model availability. Publish measured p50/p95/p99, throughput, memory, queue delay and restore times with generic execution mode and workload mix. Keep request bodies, tokens, sensitive coordinates and raw prompts out of common logs.

| Failure | Immediate state | Recovery evidence |
|---|---|---|
| Identity provider or proof unavailable | Never grant missing rights. Hold protected requests under approved policy | Verify a new session and fresh intent-bound proof |
| Scoring service timeout | Return unavailable. Use institution's explicit fallback. Shadow processing remains decoupled | Compatibility test, canary comparison and reviewed recovery |
| Stale or incomplete source feed | Mark affected results partial. Stop definitive assertions about absence | Source reconciliation and corrected watermark |
| Case assistant or MCP down | Core services continue independently | Manual query and reauthorization test |
| Policy conflict or expired exception | Preserve last still-applicable reviewed rules where permitted, escalate gaps | Signed reviewed revision and re-executed controls |
| Data disclosure concern | Stop affected access, preserve minimal evidence, notify incident owner | Credential revocation, scope investigation and documented clearance |

## Release and rollback drill

1. Freeze versions of application, database migration, feature code, reference geography, weights, calibration, rules and control mappings. Retain the previous compatible bundle.
2. Test restore to a segregated target and compare journal balances, accepted counts and evidence links. Define acceptable recovery point and time with the adopter. Record measured values.
3. Deploy in a lab and shadow first. Compare error rates and outcomes. Set explicit thresholds and attach an accountable sign-off before affecting any customer action.
4. On regression disable the specific new integration or revert to the pre-existing institutional policy. Use a reviewed migration or restore path. Reconcile backlogs and duplicate keys before re-enabling.
5. Retain a protected change record and publish only a sanitized report. Review client compatibility and unresolved limitations in every release.

## Distribution targets

A public release should include a synthetic default, documented one-command demo, versioned OpenAPI description, fixture replay, configuration validation, migration and rollback guides, security contacts, clean-room build evidence and model cards. These are future acceptance targets. The present kit includes only the offline exercise.
