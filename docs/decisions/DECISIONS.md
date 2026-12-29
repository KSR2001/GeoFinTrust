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

## ADR-12 · Phase 01 toolchain baseline and separated locks

**Accepted by owner, 2026-12-29 UTC, Phase 01B.** This decision governs environment reproducibility, interpreter baseline, separated lock tracks, and approved Foundation dependencies.

- **Primary interpreter target:** Standardize wheel-backed runtime and development tracks on Python `3.12` while preserving Python `>=3.12,<3.15` compatibility for offline standard-library tooling.
- **Separated lock tracks:** Maintain six independent lockfiles under `supply_chain/locks/` (`runtime`, `development`, `research-cpu`, `research-accel`, `browser`, `images`) governed by [supply_chain/policy.json](../../supply_chain/policy.json) so CPU-first testing never depends on accelerator wheels, browser toolchains, or container builds.
- **Zero-dependency verification and SBOM:** Keep clean-room archive reproducibility, hash/digest policy validation, tamper-rejection regressions, and CycloneDX 1.5 JSON SBOM generation in standard-library [tools/check_supply_chain.py](../../tools/check_supply_chain.py).
- **Approved Foundation lockset (Phase 01B):** Owner approved the 10-item Foundation toolchain in [the Phase 01 dependency record](../delivery/DEPENDENCY_PROPOSAL_01.md) — 20 runtime packages (75 wheel hashes), 32 development packages (99 wheel hashes), and 1 immutable `docker.io/postgis/postgis` digest — including explicit licence acceptance for `psycopg` (`LGPL-3.0-only`) and isolated `postgis/postgis` (`GPL-2.0-or-later` external DB service). Research and browser locks remain empty until separately approved. See [the Phase 01B closure record](../delivery/PHASE_01B_REPORT.md).

## ADR-13 · Phase 04A case attribution, travel, transfer and completeness contract discipline

**Accepted by the project owner, 2026-12-29 UTC, Phase 04A.** This decision records the response-contract and semantic refinements introduced during the Phase 04A corrective pass without modifying migrations `0001`–`0004` or installing new external packages.

- **Historical finding alias temporal visibility (H-01):** `CaseQualityFindingRef` adds `historical_aliases` (`CaseQualityFindingAliasRef`) explicitly separating `original_detected_at` (filtered strictly by `<= as_of` in `ReaderRepository.list_quality_finding_aliases()`, `CaseReadService`, and `validate_case_response_evidence()`) from `consolidated_at` and `consolidation_migration`, while keeping current canonical/historical identifier resolution intact via `resolve_quality_finding()`.
- **Server-owned case-to-trace attribution (H-02):** `CaseTraceRegistry` enforces a per-tenant 1-to-1 bijection between `case_id` and `trace_id` (`CaseTraceBinding`). Unbound cases default strictly to `trace_id == case_id` (blocking direct lookup of a bound `trace_id` as a `case_id`); caller-supplied `trace_id` parameters act solely as a verification predicate whose mismatch raises a non-disclosing `404` / exit `4`. CLI subprocesses receive server-owned bindings exclusively via trusted environment configuration (`GFT_CASE_TRACE_BINDINGS_JSON`), never untrusted CLI arguments, until Phase 18 IAM and dedicated case-assignment tables.
- **Conservative physical travel boundary (H-03):** `physical_travel_status = "observed_physical"` requires strictly ordered (`occurred_at_1 < occurred_at_2`), same-subject, same-device `physical.estimate` observations with explicit `precision_meters`, `confidence >= 0.80`, and conservative non-overlapping uncertainty separation (`haversine * 0.995 >= precision_1 + precision_2 + 100 m`, standard-library math only). Network endpoints, merchant POS, processor events, ATM terminals, missing precision/confidence, identical timestamps, and coordinate jitter remain `unestablished` pending Phase 05 geospatial capabilities.
- **Missing-evidence transfer consistency (M-01):** `CaseTransferSummary.intent_binding_consistent` returns `None` (unknown) whenever original comparison evidence is absent (posted-only, confirmation-only, refused-only, reversed-only, request-only, or reversal without posting), `True` only when a downstream comparison against `transfer.requested` succeeded without conflict, and `False` when a genuine binding or lifecycle conflict is established.
- **Source completeness versus freshness (M-02):** `CaseSourceWatermark` adds `covers_cutoff` and `coverage_gap_seconds`; `CompletenessSummary` adds `"fresh_partial_coverage"` alongside `"complete_for_cutoff"`, `"partial_or_stale"`, and `"incomplete_unknown"`; `FeedHealthResponse` adds `completeness_summary` and `covers_cutoff`. `"complete_for_cutoff"` is emitted only when every required source is confirmed, within its freshness budget, and confirmed through `complete_through_at >= as_of` (never substituting latest observed event time), preserving Phase 03A H-01 `confirmed_at <= as_of AND available_at <= as_of` knowledge-time separation. Frozen fixture `tests/fixtures/phase04_case_gf017_snap2_expected.json` was updated to reflect its 30-second within-budget coverage gap (`fresh_partial_coverage`, `CUTOFF_COVERAGE_GAP_WITHIN_BUDGET`, uncertainty `0.45`). See [the Phase 04A completion record](../delivery/PHASE_04A_REPORT.md).

## Open review decisions

| Gate | Decision and accountable role | Required evidence |
|---|---|---|
| 29–31 | Product and security review third-party rights and private disclosure readiness | Rights inventory and verified reporting route before publication |
| 01 | Platform selects the smallest supported toolchain and trust sources | Owner-approved proposals, integrity pins, rebuild and offline fallback |
| 02 | Security and data define trust boundaries, identifier scope, expiry and retention | Threat model, versioned contracts and cross-tenant denial tests |
| 12–16 | Research chooses workload budget, operating points and model promotion criteria | Frozen protocol, statistical support, subgroup errors and resource measurements |
| 33–35 | Institutional owners decide local applicability and enforcement limits | Independent authorization, monitored rollback and approval records |
