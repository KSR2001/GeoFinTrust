# Integration, governance and release roadmap

Continue after the [foundation and research phases](ROADMAP.md). Individual prerequisites allow the identity and governance teams to begin compatible work earlier. The release designation requires all its active earlier gates. Under [ADR-24](../decisions/DECISIONS.md#adr-24--revised-roadmap-scope-deferred-transformer-research-skipped-phases-and-local-only-phase-39-archive), Phases 18–32 remain in active scope without assuming deferred Phase 14 or 15 Transformer architectures exist; Phases 33–38 are `SKIPPED BY OWNER / OUT OF SCOPE` and are not prerequisites for final completion; Phase 39 is `LOCAL ONLY` and requires a fresh explicit owner instruction.

## D · Connect real IAM to a simulated bank

### 18 · Identity provider and human roles
**Owner** IAM • **Depends on** 01–04.

- Apply the [IAM lifecycle requirements](../architecture/IDENTITY.md) for recovery assurance, authenticator replacement, session expiry, renewal, termination, revocation and refresh-token rotation and replay detection.
- Configure a new Keycloak lab realm, scoped clients, OIDC authorization code with PKCE, genuine authentication and test step-up flows. Provision a small cohort of synthetic accounts. Generate bulk research data separately.
- Separate customer, investigator, security analyst, compliance reviewer, auditor, administrator and service identities. Define an adapter interface for existing company identity systems.
- **Exit evidence** Real local sign-ins work. Invalid issuer, audience, expiry and missing role are rejected. Anonymous, cross-customer and cross-organization requests fail. Logs contain no tokens.

### 19 · Protected reference banking API
**Owner** Payments and IAM • **Depends on** 07, 18.

- Implement account enquiry, beneficiary registration, transfer proposal, additional verification and simulation-only posting. Verify account ownership and permissions on every operation. Use unique intent IDs and bind confirmation to amount, currency and payee.
- Restrict protected intents during recovery and require new approval after restoration.
- Keep the caller, customer, agent, account, session and requested operation distinct. Document the independent expected access matrix with traceable design provenance.
- **Exit evidence** An allowed customer can act only on their own fixture. Changing payee or amount requires a new approval. Retries and two simultaneous confirmations produce at most one posting.

### 20 · Risk decision point and enforcement
**Owner** Security architecture • **Depends on** 17, 19.

- Monitor recovery events, enforce adaptive restrictions and escalate privilege restoration for required human review.
- Integrate a versioned deterministic policy at the banking boundary. Return allow, step-up, review, deny or unavailable. A missing entitlement is final regardless of model output. Add a link from each action to the applicable rules and supporting evidence.
- Require fresh verifiable proof for protected actions and re-evaluate the exact intent. Make timeouts, missing signals and model cold starts explicit. Keep the LLM entirely out of this path.
- **Exit evidence** The policy test matrix passes, including low-risk unauthorized requests, expired proofs, late evidence, service outages, timeouts and repeat transactions. An agent has no privileges to approve or execute money movement.

### 21 · Company connectors and shadow replay
**Owner** Integration • **Depends on** 04, 17–20.

- Create a versioned HTTP/JSON contract, batch importer and event adapter with authenticated source identity. Include a reference connector, error taxonomy, schema mapping, quarantine stream, backfill handling, idempotency and optional SIEM export.
- Demonstrate a separate financial application sending events without adopting the lab realm or ledger. Map subject IDs using an institution-controlled tokenization service.
- **Exit evidence** Two distinct synthetic source formats yield equivalent normalized events. Schema drift is visible. A shadow consumer cannot modify source decisions or delay the primary request.

### 22 · Operational map and investigation workspace
**Owner** Frontend and security operations • **Depends on** 10, 20–21.

- Connect the map, case queue, evidence timeline, model health, simulation controls and export review. Separate operational views from research ground truth. Display as-of times, stale feed indicators and role-specific location detail.
- Test authenticated navigation, accessible controls, redaction, session expiry, bounded map queries and aggregation for low-privilege users.
- **Exit evidence** A case can be investigated end to end using only the UI. Refreshing a revoked session cannot recover restricted fields. Uncertainty and unknowns survive exports. No external tile or analytics calls are required.

## E · Governance, risk, compliance and company-controlled agents

### 23 · Regulation and policy registry
**Owner** Compliance lead and data • **Depends on** 02–04.

- Implement a document register with issuer, jurisdiction, applicability, legal entity, product, language, revision, effective dates, clause locator, source verification, redistribution rights and supersession. Start with one fictional internal policy.
- Support local ingestion of approved text and structured controls. Treat PDFs as untrusted. Generate clause-level references, compare versions and route interpretations to reviewers. Separate draft, approved and withdrawn content.
- **Exit evidence** Two versions with different effective dates yield the correct historical policy. A missing or ambiguous version returns an explicit unresolved state. No uploaded text directly activates executable policy.

### 24 · Control assessments, risk register and remediation
**Owner** GRC engineering • **Depends on** 21–23.

- Connect each reviewed obligation to scoped controls, tests, evidence, assessment period, owner and approver. Track inherent and residual risk, exceptions, compensating controls, expiry, findings, corrective actions and retests.
- Add illustrative mappings for the applicable EU context. Require qualified review of actual mappings. Start with structured rule checks plus manual evidence requests. Preserve contradictions.
- **Exit evidence** A missing authentication receipt produces insufficient evidence. An explicit outside-policy posting produces a failed control. A later receipt can resolve one test without silently closing the entire risk. Export a period-specific evidence register.

### 25 · Agent-independent operator interface
**Owner** Platform and IAM • **Depends on** 21–24.

- Deliver a signed read-only CLI with stable JSON and a matching documented REST API. Support time-bounded status, case evidence, change since cursor, applicable controls, runbooks and draft recommendations. Supply a minimal offline export for a file-reading harness.
- Provide instructions for generic harnesses, Codex, Claude Code and Antigravity. Build authorizations into the service. Put a separate approved operator workspace in front of live evidence.
- **Exit evidence** One scenario produces the same authorized facts and source IDs from a CLI, API and snapshot with MCP and all LLMs disabled. A stale snapshot cannot answer a current-status question. No shell is required for file mode.

### 26 · Restricted local assistant and evidence retrieval
**Owner** AI security • **Depends on** 25.

- Connect a company-hosted model gateway or a compatible local runtime. Support a tool-capable agent and a simpler model that summarizes evidence prepared by a trusted orchestrator. Use access-filtered clause retrieval, initially full-text search.
- Enforce structured answers with evidence IDs, as-of time, known gaps, proposed next steps, owner, policy revision and action status. Recheck access for each follow-up. Keep external providers disabled by default.
- **Exit evidence** A multi-turn exercise changes its conclusion when fresh evidence arrives. Unsupported claims fail validation. A malicious merchant note has no authority. Local inference failure leaves risk scoring and manual investigation available.

### 27 · Agent identities and optional MCP
**Owner** IAM and AI security • **Depends on** 25–26.

- Test machine credential rotation, emergency disablement, expiration and denial of replaced credentials.
- Give each service a workload identity. Intersect delegated user scope, tenant, assignment, case, purpose, field and tool policy. Expose a narrow MCP adapter for clients that need it. Provide a capabilities matrix for individually tested versions.
- Record allowed and rejected tool attempts. Establish session expiry, quotas, revocation, per-agent disablement, network allowlists and approval-bound drafts. Use synthetic data for externally hosted development clients.
- **Exit evidence** Wrong tenant, excessive scope, revoked tokens, arbitrary SQL, direct payment actions and raw exports are refused. Denied data never enters the model prompt. The no-MCP workflow continues to operate.

### 28 · Full investigation and audit exercise
**Owner** Fraud operations and compliance • **Depends on** 22–27.

- Conduct a scripted tabletop with a suspicious transfer, ambiguous VPN location, duplicate event, missing verification evidence, later correction, policy change and follow-up question. Require an analyst to review each consequential recommendation.
- Produce a versioned case summary, control assessment, draft remediation, approval record and retest. Test an unsupported policy, an expired exception, a conflicting source and a user who loses access mid-session.
- **Exit evidence** An independent reviewer can reconstruct the decision using the cited material. No external output, policy publication, sanction, financial transfer or regulatory filing occurs through the assistant.

## F · Make the repository usable by another team

### 29 · Security review and privacy verification
**Owner** Security reviewer • **Depends on** 18–28.

- Independently verify recovery abuse resistance, session and token revocation, replay rejection and restricted privilege restoration.
- Review authorization, retention and deletion, consent or applicable legal basis, model artifacts, supply chain, secrets, tenant boundaries, outbound calls, log redaction and client permissions. Test internal-only operation with egress disabled.
- Record unresolved risks with owners and expiry. Validate the public repository and Git history are free of sensitive fixtures, proprietary books and private mappings. Document the vulnerability disclosure process.
- **Exit evidence** Record results for every critical boundary and refuse a release with unmitigated critical exposure. Include logs of actual tests and a justified disposition for scan findings.

### 30 · Reliability, performance and recovery
**Owner** Operations • **Depends on** 29.

- Test duplicate storms, delayed events, database recovery, failed model startup, stale policy sources, a disconnected provider, and an unavailable LLM. Load-test a declared mix. Measure resource use, tail latency, backlog, loss and recovery.
- Rehearse restore and version rollback, including database and model compatibility. Define SLOs, alert thresholds, RTO and RPO with the deploying organization.
- **Exit evidence** A repeatable drill shows recovery without double posting and preserves audit history. Publish anonymous workload measurements and shortfalls.

### 31 · Packaging, provenance and documentation
**Owner** Release engineering • **Depends on** 29–30.

- Publish only after owner authorization. Prepare a versioned source release, digest-pinned images, checksums, verified build attestations, SBOM, migration guide, support matrix, security contacts, upgrade and rollback instructions.
- Provide a one-command synthetic demo, documented configuration validation, sample company adapter and offline fixtures. Explicitly label the model trained on synthetic data. Keep new deployments unable to target real payment systems by default.
- **Exit evidence** A clean machine reproduces the demonstration from the intended release artifact with no books, external LLM, financial credentials or paid service. A tampered artifact fails verification.

### 32 · Independent adoption test and public candidate
**Owner** Maintainer and independent adopter • **Depends on** 31.

- Ask another developer to start the demo, connect their own fictional event source, open the repository in a harness, investigate a case without MCP, map a new internal policy and recover from a failed upgrade using only documentation.
- Resolve failures, record supported clients and tested versions, and label untested integrations. Include acceptance evidence, known limitations and data/model cards.
- **Exit evidence** The adopter completes the journey without unpublished knowledge. Release as a self-hosted evaluation candidate. Stop here for the public portfolio goal.
- **Post-Phase-32 deferred research gate ([ADR-24](../decisions/DECISIONS.md#adr-24--revised-roadmap-scope-deferred-transformer-research-skipped-phases-and-local-only-phase-39-archive)):** After Phase 32 closes, deferred Phase 14 and then Phase 15 may resume under separate explicit owner authorization. Any resumed comparison must use a fresh, untouched test population with the original five Phase 12–13 candidates rerun as comparators and must repeat Phase 16 selection. If the selected model changes, repeat Phase 17 and the affected integration, security, performance, packaging, and adoption checks. Keep the original Phase 32 evidence tied to the version actually tested.

## G · Deploy with an institution that explicitly sponsors a pilot

> **Scope notice ([ADR-24](../decisions/DECISIONS.md#adr-24--revised-roadmap-scope-deferred-transformer-research-skipped-phases-and-local-only-phase-39-archive)):** Phases 33–35 are **SKIPPED BY OWNER / OUT OF SCOPE**. They are removed from active project scope and are not prerequisites for final completion or Phase 39. Original numbering and historical descriptions remain below for traceability. Controls still required by retained Phases 18–32 (such as non-enforcement defaults, advisory separation, independent IAM checks, and rollback drills) remain in force under those active phases.

### 33 · Isolated shadow deployment
**Status** SKIPPED BY OWNER / OUT OF SCOPE • **Owner** Institutional engineering, privacy, security and model risk • **Depends on** 32 and formal approval to process the proposed data (not active; not a prerequisite for Phase 39).

- Map fields and scope to the actual legal entity, obtain required approvals, define retention and access, use internal secrets and certificates, and enable read-only copies of authorized events. Disable external LLMs. Keep real data outside all developer and public workspaces.
- Compare to existing decisions, reconcile lost events and collect independently adjudicated outcomes after the relevant fraud label delay. Estimate segment performance and review workload. Document label selection bias.
- **Exit evidence** The institution confirms data quality, privacy, reliability, coverage and model suitability against pre-agreed thresholds on mature outcomes. The shadow system cannot affect a customer action. Without a sponsor this phase remains skipped and out of scope.

### 34 · Analyst advisory service
**Status** SKIPPED BY OWNER / OUT OF SCOPE • **Owner** Institutional fraud team • **Depends on** 33 and approval to display live cases (not active; not a prerequisite for Phase 39).

- Limit use to a trained group. Add evidence links to existing case workflows, monitor unsupported explanations, alert fatigue, subgroup friction, appeal routes and analyst overrides. Require human disposition. Validate real response and incident procedures.
- **Exit evidence** A reviewed pilot shows acceptable workload and net operational value. Document residual risks, kill-switch ownership and approval to continue, narrow or withdraw.

### 35 · Optional controlled enforcement
**Status** SKIPPED BY OWNER / OUT OF SCOPE • **Owner** Institution's accountable service owner • **Depends on** 34 and a separate decision authorizing specific actions (not active; not a prerequisite for Phase 39).

- Begin with an approved narrow action such as requesting additional verification for an eligible flow. Existing authentication, transaction binding and permission checks still apply. The institution retains final enforcement and exception handling.
- Use explicit exposure limits, canary groups, delay and error budgets, independent customer safeguards, instant reversion to the pre-existing policy and periodic revalidation.
- **Exit evidence** Demonstrate safe rollback and monitored impact. A written sign-off names the market, workflow, approved model and policy versions. No agent can broaden this authorization. Remaining advisory-only is a legitimate outcome.

## R · Optional research tracks

> **Scope notice ([ADR-24](../decisions/DECISIONS.md#adr-24--revised-roadmap-scope-deferred-transformer-research-skipped-phases-and-local-only-phase-39-archive)):** Phases 36–38 are **SKIPPED BY OWNER / OUT OF SCOPE**. They are removed from active project scope and are not prerequisites for final completion or Phase 39. Original numbering and historical descriptions remain below for traceability.

### 36 · Temporal account graph
**Status** SKIPPED BY OWNER / OUT OF SCOPE • **Depends on** 16 (not active; not a prerequisite for Phase 39). Construct time-indexed account–beneficiary–device relationships with only past edges. Compare a simple linkage score with a compact graph neural network. **Exit evidence** Incremental value on held-out groups and resource cost, with no identity leakage or guilt by association.

### 37 · Machine identity anomaly detection
**Status** SKIPPED BY OWNER / OUT OF SCOPE • **Depends on** 27 (not active; not a prerequisite for Phase 39). Simulate authorized and out-of-scope tool sequences for service accounts. Model sequence, volume, permissions, environment and rate deviations separately from customer behaviour. **Exit evidence** Evaluate unseen agent roles, legitimate maintenance bursts, false alerts and the continuing effectiveness of deterministic IAM.

### 38 · Research publication and portability
**Status** SKIPPED BY OWNER / OUT OF SCOPE • **Depends on** 16, 28 (not active; not a prerequisite for Phase 39). Compare alternate temporal architectures, a new region or source connector and the effect of spatial observation error. Conduct a literature review before any novelty claim. **Exit evidence** Publishable protocol, code provenance, negative results, reproducible figures and limitations. Exclude private evidence and copyrighted references from distributions.

## Final synthesis

### 39 · Final research report and reproducibility archive
**Delivery policy** LOCAL ONLY • **Owner** Research and independent review • **Depends on** 32 (and any separately authorized post-Phase-32 deferred research in Phases 14–15 and associated re-selection; Phases 33–38 are SKIPPED BY OWNER / OUT OF SCOPE and are not prerequisites) • **Authorization** Requires a fresh, explicit owner instruction at execution time. Never start automatically.

- **Local-only confinement ([ADR-24](../decisions/DECISIONS.md#adr-24--revised-roadmap-scope-deferred-transformer-research-skipped-phases-and-local-only-phase-39-archive)):** The final report, drafts, figures, bibliography, generated files, and reproducibility archive must remain strictly outside Git and all publication or synchronization workflows. Never upload them to GitHub, attach them to a release, include them in `GeoFinTrust-Full-Plan.md`, or submit them to an external service. Keep only the planning instructions and privacy-safe status in tracked documentation.
- Reconcile the complete [model inventory](../../templates/MODEL_EVALUATION_REGISTER.md) against experiments and report tables. Require a disposition for every implemented model, baseline, experimental ablation, and deferred architecture, including failed and underperforming variants. Block unexplained gaps.
- Freeze a reviewed evidence inventory. Mark deferred Phases 14–15 (if not resumed) as `DEFERRED` and Phases 33–38 as `SKIPPED BY OWNER / OUT OF SCOPE`. Include verified scientific references, methods, results, uncertainty, limitations, negative findings, and reproducibility evidence.
- Follow the [report protocol](../research/REPORT_PROTOCOL.md) for all 33 sections, verified sources, anonymous Markdown and PDF, figures, tables and bibliography stored strictly in git-ignored local output paths.
- **Exit evidence** An independent reviewer rebuilds the local report and replays the declared synthetic results from the local versioned archive. Record discrepancies, rights, metadata and privacy checks. Keep all generated Phase 39 deliverables local-only and untracked.

## Sizing and scope control

Treat these ranges as initial planning estimates for one developer with coding assistance, excluding external reviews and institutional waiting time. Re-estimate after phases 04, 10 and 17 using measured throughput.

| Work | Estimated focused hours |
|---|---:|
| A · Contracts, foundations and first slice | 20–35 |
| B · Simulation and first map | 40–75 |
| C · Deep learning and evaluation | 55–110 |
| D · IAM, integration and operations UI | 40–80 |
| E · Governance and local agent support | 45–90 |
| F · Review, resilience and public candidate | 40–80 |
| Total through 32 | **240–470** |

At 15 focused hours per week this implies roughly 16–32 weeks to the public candidate. The first map demonstration is approximately 60–110 hours. These estimates do not include institutional approvals, production operation, independent assurance or the research extensions. If time is constrained, defer optional integrations and experiments before reducing safety or validation work.
