# Project charter and requirements

Product and security own the scope. The first intended user is an analyst investigating a synthetic transfer. The goal is to reconstruct what was knowable at a cutoff, including uncertainty, and test whether a model improves decisions at a fixed review budget. A second user, a control reviewer, needs to reproduce each conclusion from the applicable rule and evidence.

## Functional requirements and acceptance

| ID | Planned capability | How to demonstrate it |
|---|---|---|
| F1 | Generate seeded customers, sessions, devices, networks, payments and configurable incidents at several scales | Replay the same manifest and reconcile event counts, duplicate handling and balanced reversals (T01, T03) |
| F2 | Map uncertain observations and cluster familiar places over time | Show source and precision, suppress unsupported travel and restrict detail by role (T02, T04, T13) |
| F3 | Compare rules, statistics, classical learning and temporal models | Replay at two cutoffs, test leakage, calibration, uncertainty and model withdrawal (T05–T08) |
| F4 | Monitor identity, machine access and transaction risk, recommend step-up and explain decisions | Check RBAC and ABAC independently of risk, bind approval to intent and reject cross-tenant access (T09–T12) |
| F5 | Give analysts case timelines, audit trails and policy assessments | Reproduce an effective-dated control decision, identify evidence gaps and assign human review (T14–T16, T19) |
| F6 | Expose the same restricted evidence through documented APIs and optional company-controlled local AI with or without MCP | Revoke grants during follow-up, test stale evidence and complete the journey with AI off (T17–T20) |

## Non-functional requirements

- Preserve UTC occurrence and availability, integer minor amounts, currency, idempotency, lineage and point-in-time replay. Keep ground truth out of features and production. Fail closed on missing authorization. Missing observations or scores must remain explicit.
- Self-host with provider-independent adapters. Require a reproducible offline synthetic path without private data, books, paid services or an LLM. Test restore and independent adoption (T21–T22).
- Use [bounded execution profiles](DEPENDENCIES.md) and [anonymous experiment records](../research/REPORT_PROTOCOL.md). Measure workload limits before setting service targets. Apply [classification and disclosure rules](../../SECURITY.md) across the lifecycle.
- The [acceptance matrix](ACCEPTANCE.md) defines future tests. No real money, operational evidence, binding legal interpretations or automatic agent enforcement belong in development. Under [ADR-24](../decisions/DECISIONS.md#adr-24--revised-roadmap-scope-deferred-transformer-research-skipped-phases-and-local-only-phase-39-archive), institutional pilot phases (33–35, `T23`) and optional research extensions (36–38) are `SKIPPED BY OWNER / OUT OF SCOPE` and are not prerequisites for Phase 32 or Phase 39, while non-enforcement, independent IAM, and rollback controls remain active for Phases 18–32.
