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

The gateway derives organization and permitted source from the authenticated connection and verifies any source field against that identity. Authoritative receive time is stamped on ingestion. A transaction ID is never itself proof of permission to read the transaction.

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

- Require versioned schemas with payload bounds, per-type allowlists, UTC validation, numeric limits and input provenance. Reject unknown versions safely. Store the reason and a minimal protected reference in quarantine.
- Use a unique key on organization, source and event ID, plus a normalized payload fingerprint. Identical retries return the existing receipt. Changed payloads with the same key are reviewed. Keep transfer-intent idempotency independent of event-delivery idempotency.
- Compare sent, accepted, duplicate, quarantined and unresolved counts by source interval. Compare distinct accepted records with producer manifests. Alert on unexplained gaps and clock skew. A missing feed is an operational problem.
- Track each source's last complete event time and last ingestion time. For a conclusion needing several sources, use the earliest reliable completeness watermark. Never infer absence beyond that point. On delayed evidence, append a new assessment and point to the earlier one.
- Compute features at decision time from events that had already occurred **and** were available by the cutoff. Route revisable labels only into evaluation. Keep simulation and real evidence separate. Version the data contract, transformation, reference geography, policy, model and calibrator.
- Use restricted relational tables for online state, PostGIS geography for distances and Parquet for approved research runs. Retention and deletion cover projections, backups, prompts, caches and exports. Preserve audit integrity through append-only correction records with a reviewed erasure process.

## Planned integration surfaces

| Interface | Use | Failure handling |
|---|---|---|
| `POST /v1/events` | Bounded ingestion with per-event acknowledgement | Report accepted, duplicate, quarantine or rejection per ID |
| `POST /v1/assessments` | Assess an authenticated intent | Return unavailable when required evidence or service is missing |
| `GET /v1/cases/{id}` | Scoped, time-stamped case summary | Return a non-disclosing denial for inaccessible objects |
| `GET /v1/cases/{id}/changes` | Changes since a scoped cursor | Expired cursor requires refresh and reauthorization |
| `GET /v1/controls/{id}/results` | Reviewed scope, period, evidence and gaps | Explicit unknown for missing scope or evidence |
| `GET /v1/health/feeds` | Authorized operational feed health | Report status per feed, never secrets |

Publish OpenAPI contracts, pagination, rate limits, retries, stable error codes, deprecation notices and fixture-based adapter tests. Names here describe future product interfaces.
