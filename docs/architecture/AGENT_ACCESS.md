# Agent access and current-state questions

## Four supported design paths

1. **Time-stamped case files** for a harness that can only read files. Fixed, explicitly scoped, minimized exports. The supplied synthetic exercise uses this path. In institutional deployments allow it only where offline custody is acceptable. Expiry cannot recall a copy already issued.
2. **Read-only command-line client** for a company wrapper with approved process execution. A signed executable accepts bounded operations and emits stable JSON. Production credentials stay in a broker, outside prompts and shell history.
3. **Internal REST service** with generated OpenAPI bindings for a custom agent or application. An internal orchestrator may prepare evidence for a model without tool calling. Use trusted configuration, validated arguments, per-operation limits and explicit time horizons.
4. **Optional MCP adapter** using the same read service, identity enforcement, field filters and audit trail. Validate client authentication and per-resource audience. Never pass an upstream bearer token through to unrelated services.

A repository can also be used purely for design questions. This path has no live status at all.

## Example future operations

```text
gft status --window 30m --format json
gft case show GF-017 --format json
gft case changes GF-017 --since CURSOR --format json
gft control assess C-VERIFY --case GF-017 --format json
gft runbook show RB-TRANSFER --revision 1
```

These commands describe a target packaged `gft` CLI, not an installed package. Phase 04/04A provides the first read-only synthetic operator CLI (`python -m geofintrust.operator_cli case show|feeds status|finding resolve --format json`) calling the exact same `CaseReadService`, server-owned `CaseTraceRegistry`, and sealed `TenantContextAuthority` authorization layer as the read-only HTTP service and emitting the identical frozen JSON contract. Both surfaces accept only fixed names and bounded filters — never arbitrary shell arguments, SQL, external URLs, user-selected filesystem paths, or caller-controlled `case_id`-to-`trace_id` relabelling (explicit distinct bindings are server-owned via `CaseTraceRegistry` / trusted `GFT_CASE_TRACE_BINDINGS_JSON`) — and authorize every request server-side even when the caller knows the identifier.

## Current-state guarantee

For every request, resolve the organization, workload, analyst or service grant, assignment, processing purpose and allowed fields from validated credentials. Intersect the agent's grants with the delegated user's grants. An unattended workload needs its own approved service role. Re-check permission and expiry for every follow-up. Invalidate caches on revocation.

Return environment, source type, evidence cutoff, generation time, gaps, cursor, case revision, applicable policy revision and source receipts. A cursor must be bound to the same scope and time horizon. Future live status depends on a documented freshness budget for each required source. Missing or stale feeds require a limited answer. Never silently substitute the last demo.

Use a protected evidence store for the authoritative history. A conversation may keep opaque references and the last authorized cursor with short retention. The next question triggers a new read. No unrestricted long-term memory, shared vector store, or automatic training from private conversations.

## Required response format

| Part | Requirement |
|---|---|
| Scope | Case ID, environment, source, as-of time and reliability |
| What happened | Facts in chronological order with evidence IDs |
| What changed | Added, corrected or withdrawn evidence since last authorized read |
| What it may mean | Model outputs and uncertainty separated from established facts |
| Applicable control | Approved revision, locator, effective window, scope, result and exceptions |
| Missing evidence | Name the gap and responsible team |
| Next step | Approved runbook step and owner, with necessary authorization |
| Action status | None, draft only, or an independently confirmed action receipt |

An output validator should reject unknown evidence IDs, invalid citations, invented action receipts, mismatched revisions, unacceptable field classes and fabricated certainty. A response containing plausible prose can still be wrong. Reconcile cited values and require human review of consequential interpretations.

## AI boundary

Keep numerical inference, deterministic control checks and financial enforcement operational without generative AI. Run local retrieval after permission filtering. Treat embedded instructions and free-form text as untrusted. Do not let the model choose credentials, destinations or privileges. Limit retrieval volume, steps, cost, duration and output. Record operational metadata without copying sensitive inputs into broad logs.

In an institutional environment, restrict network egress at the host, harness, gateway and model runtime. Verify inference location, extensions, telemetry, embeddings, crash reports, tool destinations, retention and backups. Test with synthetic canaries before permitting confidential data. A local editor with a hosted inference backend still crosses a boundary.
