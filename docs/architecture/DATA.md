# Event contracts and financial data integrity

Use immutable normalized events, versioned derived facts and corrections referencing a prior record. A source may deliver late, duplicated or contradictory messages. Preserve that distinction. Dates use timezone-aware UTC instants. The simulator also records its own simulated clock and seed outside serving inputs.

## Proposed v1 example

```json
{
  "schema_version": "1.0",
  "source": "demo-bank",
  "event_id": "EV-004",
  "event_type": "transfer.requested",
  "occurred_at": "2026-11-03T08:03:00Z",
  "received_at": "2026-11-03T08:03:02Z",
  "trace_id": "TR-017",
  "subject_ref": "S-017",
  "session_ref": "SE-2",
  "intent_ref": "I-017",
  "attrs": {
    "amount_minor": 125000,
    "currency": "EUR",
    "beneficiary_ref": "BEN-5",
    "channel": "web"
  }
}
```

The gateway derives organization and permitted source from the authenticated connection and verifies any source field against that identity. Authoritative receive time (`received_at`) is stamped unconditionally on live ingestion, and feature availability (`available_at >= received_at`) is independently governed by the platform rather than untrusted payloads. Replaying archived historical timestamps requires a separate explicitly trusted historical replay context (`HistoricalReplayContext`) bounded by `received_at <= replayed_at`. A transaction ID is never itself proof of permission to read the transaction.

| Record | Essential fields beyond common envelope | Important invariant |
|---|---|---|
| Authentication | issuer, opaque subject, session, verification class, result, observed device | No access or refresh tokens, passwords or OTPs |
| Observation | kind, source, timestamp, precision, confidence, optional location, endpoint quality | Unknown physical location is valid |
| Transfer intent | account reference, payee reference, amount, unit, currency, expiry, version | A changed intent invalidates previous confirmation |
| Decision | evidence IDs, features version, time cutoff, score kind, uncertainty, policy revision, decision, reason codes | A missing score is distinct from a normal score |
| Later outcome | source, effective time, observed time, label confidence, dispute window | Unavailable to an earlier prediction |
| Control result | scope, population, period, exception, evidence, test, outcome, reviewer | An absent record cannot be counted as success |
| Query receipt | purpose, subject and workload IDs, role scope, case, operation, returned field classes, time, result | No raw prompt, response body or customer secret in routine logs |

## Data quality and timing

- Require versioned schemas with payload bounds, per-type allowlists, UTC validation, numeric limits and input provenance. Reject unknown versions safely. Store the reason and a minimal protected reference in quarantine, allowing `event_id_hint` only for authenticated, in-tenant, in-source, v1, secret-free payloads that fail narrow content checks (and suppressing it for malformed, oversized, secret-bearing, cross-tenant, spoofed-source, unknown-version or unknown-type inputs).
- Before a traced case batch writes any event, verify every live or replay payload against the tenant’s resolved trace. Reject the entire batch if a trace is missing or differs. Each historical finding ID in a case requires matching alias metadata in the same order, with original detection at or before the investigation cutoff. Consolidation time records migration provenance separately.
- Use a unique key on organization, source and event ID, plus a normalized payload fingerprint. Identical retries return the existing receipt. Changed payloads with the same key are reviewed. When consolidating pre-existing duplicate conflict findings during schema migration, preserve every historical finding identifier in an append-only alias mapping (`quality_finding_aliases`) so prior outbox and audit references remain resolvable; point-in-time case queries filter historical aliases strictly by `original_detected_at <= as_of` while explicitly distinguishing `original_detected_at` from `consolidated_at` (with optional `consolidated_as_of` filtering). Keep transfer-intent idempotency independent of event-delivery idempotency.
- Compare sent, accepted, duplicate, quarantined and unresolved counts by source interval. Compare distinct accepted records with producer manifests. Alert on unexplained gaps and clock skew. A missing feed is an operational problem.
- Track each source's latest observed event time (`latest_occurred_at`) and latest receipt time (`latest_received_at`) separately from its authoritative completeness watermark (`complete_through_at`, explicitly `unknown` until confirmed by a producer manifest or heartbeat). Enforce monotonic completeness (`complete_through_at`) and platform availability (`completeness_available_at`) atomically at the database layer and preserve an append-only confirmation history (`source_completeness_history`) recording both source confirmation/observation time (`confirmed_at`) and trusted platform knowledge/availability time (`available_at >= confirmed_at`). Point-in-time `as_of` completeness queries and historical reconciliation views filter strictly on both `confirmed_at <= as_of` and `available_at <= as_of` so late-arriving confirmations or status changes never retrospectively alter earlier investigations while preserving explicit `unknown` and `stale` states. Operational reconciliation reports explicitly distinguish current storage counts (`counts_scope = "current"` at `reconciled_at`) from historical completeness snapshots (`completeness_scope = "historical_as_of"` at `completeness_as_of`). For a conclusion needing several sources, use the earliest confirmed completeness watermark visible at the cutoff, and distinguish freshness-budget compliance (`fresh_partial_coverage`, exposing per-source `covers_cutoff` and `coverage_gap_seconds`) from confirmed coverage through the requested cutoff (`complete_for_cutoff` only when every required source is confirmed, non-stale, and has `complete_through_at >= as_of`). Never infer absence beyond that point or substitute the latest observed event timestamp for the requested cutoff. On delayed evidence, append a new assessment and point to the earlier one.
- Enforce contract-level invariants inside v1 schemas (`occurred_at <= received_at <= available_at`, `effective_from < effective_until`, `period_start <= period_end <= assessed_at`, policy effective-window applicability, `window_end <= updated_at`, `as_of <= queried_at`, score/status/kind/uncertainty consistency, non-empty evidence for `PASS`/`FAIL`, empty returned fields for `denied` query receipts, deep attribute immutability, and allowlisted redacted quarantine diagnostics). Cross-record and stateful checks belong in service layers: Phase 04/04A enforces verified tenant-store evidence existence, server-owned case-to-trace attribution parity, point-in-time cutoff bounds on events, findings and historical aliases, conservative `physical.estimate` evidence backing for `observed_physical` travel, and `complete_for_cutoff` cutoff-coverage consistency in `validate_case_response_evidence()` (`src/geofintrust/cases/rules.py`), while resolving authoritative effective policy revisions from a policy registry (Phase 23), enforcing reviewer/approver RBAC separation of duties (Phases 18, 24), verifying model artifact provenance (Phase 17), and verifying external institutional action receipts (Phases 20, 26) remain assigned to later phases.
- Compute features at decision time from events that had already occurred **and** were available by the cutoff. Route revisable labels only into evaluation. Keep simulation and real evidence separate. Version the data contract, transformation, reference geography, policy, model and calibrator. Phase 05/05A introduces versioned Geo-v1 contracts (`src/geofintrust/geography/`) and shared PostGIS `geography.*` reference tables (`0005_phase05_geography`, `0006_phase05a_activation`) that enforce `FeatureConsumerBoundary` (`occurred_at <= as_of AND available_at <= as_of`), explicit trusted `GeographicAssessmentScope`, source-scoped deduplication/conflict detection and deterministic `(occurred_at, available_at, received_at, tenant_id, source, event_id)` ordering (with undirected canonical handling of simultaneous network endpoints), trusted platform clock stamping for `imported_at` and activation `recorded_at`, recording-time-ordered `(recorded_at DESC, id DESC)` operational activation reconstruction (keeping current operational selection and historical reconstruction consistent while preserving `dataset_activated_at` and `dataset_activation_recorded_at` separately and never falling back silently to obsolete versions on expiry), independent `as_of` temporal eligibility even for explicitly pinned dataset versions, and single-version pinning per assessment and viewer render.
- Use restricted relational tables for online state, PostGIS geography for distances and Parquet for approved research runs. Retention and deletion cover projections, backups, prompts, caches and exports. Preserve audit integrity through append-only correction records with a reviewed erasure process.

## Phase 07 synthetic EUR book

A trusted offline driver owns one in-memory book per tenant and scenario. It creates customer deposit accounts and synthetic counterparties without payment connectors. Values are strictly positive integer euro cents on each entry. Signed balances represent credits less debits. Customer accounts cannot overdraw. Payroll, merchant, ATM, bill and external transfer clearing accounts represent the external side. Internal transfers move deposits directly between two different registered accounts.

Bind the entire immutable request to both its intent and its retry key. An identical retry reads the current receipt. A changed request under either key raises a conflict. The book serializes transitions in UTC order and rechecks the exact request, expiry and funds under the same lock as posting. Pending requests reserve zero funds. Only settlement and a linked compensating reversal move balances. The original journal stays intact. A reversal that would overdraw a customer fails atomically.

Payee novelty uses prior successful outgoing settlements on the requesting account. A reversal retains evidence of that earlier relationship. The channel and novelty snapshot is captured on submission. A scoped decision read excludes subsequent outcomes. The offline book retains pending state and expiry findings. Requests, confirmations and postings must precede the original expiry. Terminal refusals and compensating reversals can occur at or after expiry. Retain the original deadline, intent binding and actual occurrence, receipt and availability times. A late outcome confers no authority to settle. This narrows the expiry invariant to active lifecycle events and preserves the v1 fields. The private book keeps pending state and products outside the transfer projection. Every event carries the session and trace join keys. Replay into Phase 03 requires its own historical context, source validation and tenant authority.

## Planned integration surfaces

| Interface | Use | Failure handling |
|---|---|---|
| `POST /v1/events` | Bounded ingestion with per-event acknowledgement | Report accepted, duplicate, quarantine or rejection per ID |
| `POST /v1/assessments` | Assess an authenticated intent | Return unavailable when required evidence or service is missing |
| `GET /v1/cases/{id}` | Scoped, time-stamped case summary | Return a non-disclosing denial for inaccessible objects |
| `GET /v1/cases/{id}/changes` | Changes since a scoped cursor | Expired cursor requires refresh and reauthorization |
| `GET /v1/controls/{id}/results` | Reviewed scope, period, evidence and gaps | Explicit unknown for missing scope or evidence |
| `GET /v1/health/feeds` | Authorized operational feed health | Report status per feed, never secrets |

Publish OpenAPI contracts, pagination, rate limits, retries, stable error codes, deprecation notices and fixture-based adapter tests. Phase 04 implements the read-only synthetic vertical slice (`GET /v1/cases/{id}`, `GET /v1/health/feeds`, and alias-aware `GET /v1/quality-findings/{id}` in `src/geofintrust/integrations/http_app.py`) over `CaseReadService` and `gft_reader_role`, matching the CLI JSON contract verbatim with external CDN docs disabled; Phase 05 adds read-only offline geographical context and viewer endpoints (`GET /v1/geography/viewer`, `/viewer/data`, `/datasets/active`, `/places`, `/network-endpoints`, `/distance`, `/route` in `src/geofintrust/geography/viewer.py`) with strict offline CSP and zero third-party tile or CDN calls; Phase 10 adds read-only offline investigation dashboard, `T05` two-cutoff replay, and minimal case export endpoints (`GET /v1/dashboard`, `/map-base`, `/cases`, `/cases/{id}/snapshot`, `/cases/{id}/replay`, `/cases/{id}/export` in `src/geofintrust/dashboard/web.py`) with `reader`-role context enforcement, `Cache-Control: no-store`, and server-side coordinate coarsening. Write endpoints (`POST /v1/events`, `POST /v1/assessments`), cursor diffs (`GET /v1/cases/{id}/changes`), and standalone control endpoints (`GET /v1/controls/{id}/results`) remain planned for later phases.
