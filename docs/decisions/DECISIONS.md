# Proposed architecture decisions

Each decision is proposed for review. Replace a decision by adding a dated successor with scope, reasoning, alternatives, consequences and a verification reference.

| ID | Choice | Benefit and cost | Revisit when |
|---|---|---|---|
| ADR-01 | GeoFinTrust remains in an independent repository | Independent release and threat model, some shared patterns must be maintained | A stable shared library has a real second consumer |
| ADR-02 | One tenant per installation first, tenant scope retained in data and APIs | Simpler isolation, more installations to operate | Dedicated multi-tenant review and negative tests exist |
| ADR-03 | Separate synthetic simulator and institutional adapters | Reproducible research, explicit mapping work | A new source or schema changes semantics |
| ADR-04 | PostgreSQL/PostGIS and a modular Python application | Fewer services to maintain, scaling must be measured | Load tests reveal an actual throughput limit |
| ADR-05 | Model inference and generative assistance have independent lifecycles | Core service survives assistant outage, two evaluation protocols | New safety dependencies are requested |
| ADR-06 | File, CLI and HTTP access first. Optional MCP | Works with a range of company harnesses, additional contract testing | A client requires another reviewed transport |
| ADR-07 | Effective-dated approved control packs | Reproducible historical assessment, requires human ownership | A policy changes or local interpretation conflicts |
| ADR-08 | Local map assets and no outbound model traffic for live operations by default | Limits disclosure, requires operations and licensing work | A separately approved architecture is proposed |
| ADR-09 | Advisory-first adoption, institution retains enforcement | Reduces exposure to unvalidated models, rollout takes time | Independently verified rollout criteria are met |
| ADR-10 | No proprietary PDFs in distribution | Reproducible access without books, fewer disclosure risks | Rights or repository content change |

## ADR-11 · Attribution boundaries

**Accepted by owner, 2026-12-29 UTC, Phase 00D.** This decision is effective within the following contexts only. The earlier proposals remain proposals.

| ID | Owner decision | Boundary |
|---|---|---|
| H-01 | ACCEPTED BY OWNER — EXISTING LICENCE ATTRIBUTION PRESERVED | The existing copyright notice stays exclusively in its unchanged licensing context. No third-party rights determination. |
| H-02 | ACCEPTED BY OWNER — EXISTING HISTORICAL ATTRIBUTION PRESERVED | Only the previously reviewed name-form, account-linked and no-reply metadata in existing history. No history changes. |
| H-03 | ACCEPTED BY OWNER — ACCOUNT-LINKED NO-REPLY COMMIT ATTRIBUTION AUTHORIZED | Only the approved account username and corresponding GitHub no-reply address in future author and committer metadata. No commit permission. |

The owner chose to preserve attribution and history while limiting further disclosure. The approved fields remain linkable. No-reply attribution alone does not establish private mailbox exposure. Do not treat accepted attribution as an outstanding violation. Reassess new findings, changed identities or scope changes under the [privacy policy](../../SECURITY.md). Preserve public scholarly citations and required legal notices. See the [verification record](../delivery/PHASE_00D_REPORT.md).

## Open review decisions

| Gate | Decision and accountable role | Required evidence |
|---|---|---|
| 29–31 | Product and security review third-party rights and private disclosure readiness | Rights inventory and verified reporting route before publication |
| 01 | Platform selects the smallest supported toolchain and trust sources | Owner-approved proposals, integrity pins, rebuild and offline fallback |
| 02 | Security and data define trust boundaries, identifier scope, expiry and retention | Threat model, versioned contracts and cross-tenant denial tests |
| 12–16 | Research chooses workload budget, operating points and model promotion criteria | Frozen protocol, statistical support, subgroup errors and resource measurements |
| 33–35 | Institutional owners decide local applicability and enforcement limits | Independent authorization, monitored rollback and approval records |
