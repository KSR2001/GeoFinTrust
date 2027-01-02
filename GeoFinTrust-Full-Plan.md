# GeoFinTrust
## Full project plan • design baseline 1.0

**Geospatial identity risk and financial fraud detection with simulation, deep learning and local AI-assisted investigations**

## The first outcome

A financial institution should be able to run a synthetic demonstration without an external model, ask an approved agent what happened in a case, inspect geographically uncertain evidence on a map, and establish which control is supported or remains unverified. The first public distribution is an evaluation release. Institution-specific use needs a separately validated integration.

**Scope and confidentiality.** The [status register](PROJECT_STATUS.md) distinguishes working offline checks from proposals. Use only synthetic fixtures and reviewed public material. Follow [privacy rules](SECURITY.md) for all outputs and isolate operational evidence.

**How to use this guide.** The linked modular documents are canonical. Open a separate issue per authorized phase, review its specification and record actual results and remaining risks. Phase 39 requires a fresh owner instruction.

## Contents

1. [Implementation roadmap](docs/delivery/ROADMAP.md)
2. [Integration, governance and release roadmap](docs/delivery/ROADMAP_II.md)
3. [System architecture](docs/architecture/SYSTEM.md)
4. [Event contracts and financial data integrity](docs/architecture/DATA.md)
5. [Identity, assurance and enforcement](docs/architecture/IDENTITY.md)
6. [Simulation and geographical uncertainty](docs/research/SIMULATION_GIS.md)
7. [Deep learning design](docs/research/DEEP_LEARNING.md)
8. [Evaluation protocol](docs/research/EVALUATION.md)
9. [Agent access and current-state questions](docs/architecture/AGENT_ACCESS.md)
10. [How to use your own AI harness](docs/guides/HARNESSES.md)
11. [Governance, risk and compliance](docs/grc/GOVERNANCE.md)
12. [Worked controls and regulatory coverage](docs/grc/CONTROL_LIBRARY.md)
13. [RB-TRANSFER • revision 1 • synthetic investigation](docs/runbooks/INVESTIGATE.md)
14. [Expected review • GF-017](examples/review.md)
15. [Dependency security policy and candidate inventory](docs/delivery/DEPENDENCIES.md)
16. [Release acceptance matrix](docs/delivery/ACCEPTANCE.md)
17. [Operating and releasing GeoFinTrust](docs/runbooks/OPERATIONS.md)
18. [Proposed architecture decisions](docs/decisions/DECISIONS.md)
19. [Private reference guide](docs/guides/BOOKS.md)
20. [Source register](docs/guides/SOURCES.md)
21. [First working session](docs/delivery/FIRST_SESSION.md)
22. [Project charter and requirements](docs/delivery/CHARTER.md)
23. [Research evidence and final report protocol](docs/research/REPORT_PROTOCOL.md)
24. [Development workflow](docs/delivery/DEVELOPMENT_WORKFLOW.md)
25. [Toolchain baseline and Foundation dependency proposal](docs/delivery/DEPENDENCY_PROPOSAL_01.md)
26. [Threat model and trust boundaries](docs/architecture/THREAT_MODEL.md)
27. [Storage operations and recovery procedures](docs/runbooks/STORAGE_OPERATIONS.md)
28. [Real geographical context architecture](docs/architecture/GEOGRAPHY.md)

---

# Implementation roadmap

**GeoFinTrust • design baseline 1.0 • 29 December 2026**  
A self-hosted research and operations platform for identity risk, geospatial uncertainty, financial fraud investigation and governance. Development status is planning with an offline case exercise. No connection to a bank, model result or production approval is implied.

## Release strategy

Ship one working journey early. A customer in Münster uses a device whose network endpoint appears in Singapore. The location is uncertain. A transfer to a new beneficiary is requested. An analyst asks what changed, whether the control was followed, and what to do next. Later evidence changes the answer. Follow this same story from generated events to a map, neural scores, an authenticated API and a reviewed control assessment.

| Target | Phases | Demonstrable result |
|---|---|---|
| A · Foundation | 00–04 | One event and one policy travel through a reproducible local test |
| B · First demonstration | 05–10 | Synthetic money movement, a live-updating local map and an evidence-backed investigation |
| C · Research release | 11–13, 16–17 (14–15 DEFERRED) | Reproducible evaluations of baselines and sequence models with focused location-uncertainty ablation; deferred Transformer research resumes after 32 under separate authorization |
| D · Integrated lab | 18–22 | Real Keycloak login and controlled decisions against a simulated bank (no Phase 14/15 Transformer prerequisite) |
| E · Governance and local agents | 23–28 | Policy assessments and restricted agent workflows, including a no-MCP path |
| F · Public candidate | 29–32 | Reproducible self-hosted distribution and operating evidence |
| G · Institution-specific deployment | 33–35 (SKIPPED BY OWNER / OUT OF SCOPE) | Removed from active project scope; original numbers and historical references preserved for traceability |
| R · Research extensions | 36–38 (SKIPPED BY OWNER / OUT OF SCOPE) | Removed from active project scope; original numbers and historical references preserved for traceability |
| Final archive | 39 (LOCAL ONLY) | Owner-authorized local-only research synthesis and reproducibility archive; remains strictly outside Git and all publication or sync workflows |

**Revised sequence and rationale ([ADR-24](docs/decisions/DECISIONS.md#adr-24--revised-roadmap-scope-deferred-transformer-research-skipped-phases-and-local-only-phase-39-archive)).** On 2027-01-01 UTC the owner authorized deferring Phases 14 and 15 until after Phase 32 so the repository can validate and select from the five implemented models (`BASE-RULE-TRAVEL-V1`, `BASE-STAT-ROBUST-MAD-V1`, `BASE-TAB-LOGREG-V1`, `NEURAL-LSTM-AE-V1`, `NEURAL-CAUSAL-TCN-V1`) alongside a focused location-uncertainty experiment in Phase 16, then complete local inference (Phase 17) and the full integrated lab, governance, security, resilience, packaging, and adoption milestones (Phases 18–32) without assuming deferred Transformer architectures already exist. Phases 33–38 are marked `SKIPPED BY OWNER / OUT OF SCOPE` and removed as prerequisites for final completion while retaining original numbering and controls still needed by Phases 18–32. Phase 39 remains the final synthesis with a `LOCAL ONLY` delivery policy and a fresh explicit owner-instruction gate.

Each phase below defines a separate issue or work package. The lead is responsible for producing the specified evidence. A solo developer can hold the engineering roles. Independent institution approvals require actual designated reviewers. A failed gate leaves that capability unavailable. Work on unrelated milestones can continue. Keep original baseline results when later designs change.

## A · Establish a trustworthy foundation

### 00 · Project charter and confidentiality boundary
**Owner** Product and security • **Depends on** none.

- Preserve the existing standalone repository and Apache-2.0 licence. Check Git privacy without printing values. Review third-party rights, private disclosure arrangements and the [charter](docs/delivery/CHARTER.md).
- Adopt the handbook, root agent rules and review template. Define public, synthetic, confidential and restricted data. Keep private references and real operations outside development. Phase 00A prepares the foundation. Phase 00B audits it, 00C remediates findings and 00D independently rechecks the result. Follow the [development workflow](docs/delivery/DEVELOPMENT_WORKFLOW.md) and resolve mandatory privacy decisions before closure.
- **Exit evidence** An inventory shows no books, account data, keys, checkpoints or live configurations tracked. Simulated and institutional use have separate release criteria. An independent reader can identify which pieces exist.

### 01 · Reproducible environment and supply-chain policy
**Owner** Platform • **Depends on** 00.

- Verify software compatibility transiently in isolation. Record only generic compatibility outcomes, reviewed software versions and execution mode. Start CPU-first with optional acceleration. Never collect host inventory.
- Identify each direct dependency, publisher and origin, review transitive dependencies, licences, advisories and install hooks, and separate research, runtime, browser and development locks. Record approvals before installation.
- **Exit evidence** A clean build reproduces reviewed hashes and image digests, emits an SBOM, and rejects an unexpected package or altered artifact. Document a CPU fallback and an offline test path.

### 02 · Threat model and interface contracts
**Owner** Security and data • **Depends on** 00.

- Threat-model [account recovery and authenticator replacement](docs/architecture/IDENTITY.md), replay and privilege restoration.
- Diagram boundaries between public repository, private development references, institutional evidence, local inference, operations clients and approved actions. Specify actors, tenant scope, critical assets, abuse cases and minimum fields.
- Define event, observation, decision, evidence, assessment and incident schemas. Start with one login and one transfer. Define the difference between event time, ingestion time, feature availability, decision time and later outcome.
- **Exit evidence** Synthetic examples validate. Unknown versions, inconsistent tenants, unexpected secret fields and ambiguous currencies are rejected or quarantined. No feature consumer can read the truth labels.

### 03 · Storage, migration and replay guarantees
**Owner** Backend • **Depends on** 01–02.

- Run PostgreSQL with PostGIS and scoped application identities. Separate evidence, operational history, private configuration and research truth by role and storage. Define backup, restoration, expiry and schema upgrade procedures.
- Deduplicate using institution, source and event ID. A repeated ID with different content produces an exception. Use atomic processing and an outbox for notifications.
- **Exit evidence** Replaying an event 100 times produces one logical event. A conflicting duplicate raises a quality finding. Restore a backup to a clean environment and reconcile counts. Cross-tenant reads fail.

### 04 · Build a first vertical slice
**Owner** Backend and QA • **Depends on** 02–03.

- Feed one fictional identity session and one transfer through validation, storage, deterministic rules, an evidence pointer and a read-only case response. Include the source watermark and a declared example policy version.
- Define the first CLI output and the same JSON over HTTP. Freeze the response contract with synthetic fixtures.
- **Exit evidence** A single request can be traced through each layer. Missing observations stay unknown. A duplicate causes no extra finding. Neither LLMs nor MCP are required.

## B · Build the financial simulation and map

### 05 · Real geographical context
**Owner** GIS • **Depends on** 03.

- Begin with Münster and Dortmund. Import a bounded regional road graph, administrative boundaries and public places using licensed extracts. Add a few international network endpoints as separate reference points.
- Store source versions, checksums, attribution, licence, CRS, transformation and routing assumptions. Use local styles, fonts and tiles or a small licensed vector base layer.
- **Exit evidence** Known point pairs pass distance and coordinate-order tests. Broken routes and missing locations are handled explicitly. The map can load without contacting a third-party tile server.

### 06 · Synthetic customers, devices and movement
**Owner** Simulation • **Depends on** 05.

- Start with 100 pseudonymous customers over seven days. Give agents schedules, home/work zones, enrolled devices, travel preferences, banking frequency, remote work and changing routines. Use separate random seeds for population, mobility, network noise and incident selection.
- Simulate daily activity in local time and record UTC. Sample feasible journeys and durations, with weekends and exceptions. No real home addresses or customer identities.
- **Exit evidence** The same configuration reproduces ordered event fingerprints. Changed seeds produce different but plausible distributions. Include normal travel, a repeat VPN user and a low-history customer.

### 07 · Financial ledger and customer activity
**Owner** Simulation and payments • **Depends on** 03, 06.

- Generate accounts, internal counterparties, merchants, salaries, transfers, card payments, ATM withdrawals and reversals. Keep amounts in integer minor units with currency, EUR initially. Payee novelty and channel must be observable at decision time.
- Use balanced postings and explicit request, pending, settled, refused and reversed states. Separate external obligations through clearing accounts. Keep the simulated bank incapable of real transfers.
- **Exit evidence** Every settled journal balances by currency. Retrying a request creates no second debit. A rejected transfer leaves balances unchanged. Reversals link back to the original journal.

### 08 · Observation and location uncertainty
**Owner** GIS and data • **Depends on** 06–07.

- Transform true movement into incomplete, noisy observations. Include commercial VPNs, corporate gateways, mobile routing, shared NAT, proxy indicators, inaccurate geolocation, absent GPS, device changes, event delays and clock errors.
- Keep network endpoint, estimated physical position, ATM, merchant and processor separate. Model both missed VPN detection and mistaken VPN flags.
- **Exit evidence** The same legitimate session appears through two different network endpoints without an invented physical journey. Unknown physical location is valid. Only an evaluation identity can join to true location.

### 09 · Controlled incidents and realistic counterexamples
**Owner** Security research • **Depends on** 08.

- Generate labelled records for identity compromise, suspicious sessions, new beneficiary fraud, inconsistent device observations, unusual transfer activity and coordinated accounts. Use local event fixtures only. Pair each with a plausible benign lookalike.
- Include low-value suspicious transfers, valid high-value purchases, a familiar device in an anomalous session, travel without fraud, and concurrent threat labels. Build a replayable incident catalogue.
- **Exit evidence** Event and incident labels have time bounds and provenance. Scenario names, generator flags, test seeds, future outcomes and exact truth locations are inaccessible to feature code.

### 10 · Map, timeline and first complete demonstration
**Owner** Frontend and QA • **Depends on** 04–09.

- Build a map, time slider, event list and case inspector. Show network endpoints, location confidence, physical observations where available, transfer status, user permissions and evidence IDs. Use deterministic rules for this milestone.
- Replay two snapshots of the same case. Show why a customer may be using a VPN and which controls remain unverified. Clearly label synthetic data and every inference source.
- **Exit evidence** A reviewer can pause the replay, select the transfer, see the receipt that arrived later, identify an unresolved gap and export a minimal case. Missing geographic evidence never appears at a fabricated coordinate.

## C · Establish the deep learning evidence

### 11 · Dataset release and quality review
**Owner** Research data • **Depends on** 09–10.

- Scale toward 1,000 customers over 90 days and roughly 300,000–500,000 total events if resources permit. Let the distributions determine final counts. Split research-balanced scenario sets from evaluation at documented prevalence.
- Record dataset manifest, schema, generation commit, feature cutoffs, quality distributions, reconciliation reports, missingness and holdout slices. Use public datasets separately where useful.
- **Exit evidence** Regeneration and ledger checks pass. No unintended identity overlap in customer holdouts or future information in training windows. Publish a data card that labels the dataset synthetic.

### 12 · Point-in-time features and benchmark protocol
**Owner** ML and GIS • **Depends on** 11.

- Implement one shared offline/online feature library. Start with past device enrolment, recent activity counts, amount deviations, beneficiary familiarity, time gaps, observed region transitions and location source confidence.
- Select, justify and document the statistical baseline before formal benchmarking. Predefine hyperparameter search budgets, comparable evaluation budgets and uncertainty methods. Register every implementation attempt in the [model evaluation register](templates/MODEL_EVALUATION_REGISTER.md).
- Freeze folds and review budgets. Compare deterministic travel rules, a simple tabular classifier and an anomaly baseline. Choose thresholds on validation data only.
- **Exit evidence** Adding future events leaves earlier features unchanged. Online replay reproduces offline features. Retain per-incident and per-subgroup baseline metrics with denominators.

### 13 · LSTM Autoencoder and causal TCN
**Owner** ML • **Depends on** 12.

- Train a masked LSTM Autoencoder on eligible normal histories. Train a causal temporal convolutional network on multi-label incident targets. Compare recurrent reconstruction and causal convolution using independently written code, matched observation windows and project data.
- Start at 32 historical events with time-gap encodings. Profile memory and training duration before increasing sequence length.
- **Exit evidence** Models exceed trivial sanity tests on known separable fixtures and reveal limitations on realistic data. Record three seed runs where feasible, peak memory, losses, false alerts and model cards. No success claim depends on outperforming a baseline.

### 14 · Self-supervised temporal anomaly model
**Status** DEFERRED (until after Phase 32; available as future research under separate owner authorization) • **Owner** ML • **Depends on** 13 (resumption after 32 requires separate authorization and a fresh untouched test population).

- **Deferred resumption rule ([ADR-24](docs/decisions/DECISIONS.md#adr-24--revised-roadmap-scope-deferred-transformer-research-skipped-phases-and-local-only-phase-39-archive)):** Original objectives and exit criteria below are preserved intact. When resumed after Phase 32, evaluate on a fresh, untouched synthetic test population with the original five Phase 12–13 candidates rerun as comparators, then repeat Phase 16 selection and any affected Phase 17–32 checks if the selected candidate changes. Relevant checks for cold starts, future-event perturbations, and an unseen incident family are carried forward in Phase 16 without claiming completion of this Transformer architecture.
- Train a small causal Transformer to predict the next event type and selected attributes from past activity. Compute surprise at the current event without giving the model its prediction target. Compare with a reconstruction model inspired by TranAD on suitable aligned features.
- Separate scoring during a transfer request from analysis after it settles. Report any adaptation of a published architecture and avoid claiming an exact reproduction.
- **Exit evidence** Future perturbations leave the current prediction unchanged. Validation residuals establish provisional alert thresholds. Evaluate cold start and an unseen incident family.

### 15 · Multimodal geospatial Transformer
**Status** DEFERRED (until after Phase 32, following Phase 14 under separate owner authorization) • **Owner** ML and GIS • **Depends on** 14.

- **Deferred resumption rule ([ADR-24](docs/decisions/DECISIONS.md#adr-24--revised-roadmap-scope-deferred-transformer-research-skipped-phases-and-local-only-phase-39-archive)):** Original objectives and exit criteria below are preserved intact. When resumed after Phase 32, evaluate on a fresh, untouched synthetic test population with the original five Phase 12–13 candidates rerun as comparators, then repeat Phase 16 selection and any affected Phase 17–32 checks if the selected candidate changes. A focused location-uncertainty ablation on an existing trainable model runs in Phase 16 to test the core uncertainty hypothesis early; it satisfies only the reduced part of `T07` and does not complete this architecture.
- Fuse temporal event embeddings with device, financial, network and geographical encoders. Represent missingness and uncertainty explicitly. Produce separate compromise and fraud heads plus an anomaly score. Distinguish unknown from normal.
- For stacked predictions, use out-of-fold upstream training scores or an independently frozen earlier model. Train on declared inputs, with validation-based probability calibration where justified.
- **Exit evidence** Ablate geography, uncertainty and device features independently. Compare false challenges among legitimate VPN users at matched recall and comparable coverage. Archive the full results even if the hypothesis fails.

### 16 · Validation, selection and release candidate
**Owner** Independent model reviewer where available • **Depends on** 12–13 plus the focused location-uncertainty experiment (Phases 14–15 DEFERRED until after Phase 32; repeat Phase 16 selection if deferred research resumes).

- Evaluate the five registered Phase 12–13 candidates (`BASE-RULE-TRAVEL-V1`, `BASE-STAT-ROBUST-MAD-V1`, `BASE-TAB-LOGREG-V1`, `NEURAL-LSTM-AE-V1`, `NEURAL-CAUSAL-TCN-V1`) on fresh confirmatory synthetic holdouts alongside the focused location-uncertainty experiment (Variants A–D) and carried-forward checks for cold starts, future-event perturbations, and a genuinely unseen incident family.
- Test time, customer, geography, scenario and independent-population holdouts, separating refits from frozen transfer scoring. Measure review workload, precision–recall, event and incident recall, time to detection, alert volume, calibration where supported, conditional error rates, coverage, and inference performance.
- Reconcile every baseline, neural model, experimental ablation variant, and deferred model ID with a documented disposition, including failures, unavailable evaluations and limitations (`T25`).
- Select the most dependable candidate under the stated constraints without forcing a winner. Keep the deep learning experiments even if a simple baseline is more suitable for a particular operation. Freeze verified artifact, feature code, preprocessing, threshold, applicable calibrator, policy and reference-data versions for Phase 17 only if a candidate qualifies.
- **Exit evidence** A reproducible comparison includes uncertainty intervals, failure examples, support counts, calibration assessment, location-uncertainty findings, and a documented promote-for-lab/retain-for-research/reject decision. Synthetic validation alone authorizes lab use only.

### 17 · Local inference and replay parity
**Owner** ML platform • **Depends on** 16 (requires Phase 16 to select and freeze a suitable lab candidate; makes no assumption that deferred Phase 14 or 15 architectures exist).

- Serve a verified weight or parameter artifact for the Phase 16 frozen lab candidate on CPU by default. Keep training separate from the demo. Check file provenance, schema compatibility and limits before inference. Record feature version, prediction time, uncertainty and reason codes.
- Measure cold start, throughput, peak memory and p50/p95/p99 latency. Add explicit degraded and unavailable states. Repeat Phase 17 and downstream affected checks if future post-Phase-32 deferred research changes the selected candidate.
- **Exit evidence** Offline and online predictions agree within declared tolerances for the same histories. Corrupt artifacts, missing dependencies and timeouts never silently yield a low-risk response.

---

# Integration, governance and release roadmap

Continue after the [foundation and research phases](docs/delivery/ROADMAP.md). Individual prerequisites allow the identity and governance teams to begin compatible work earlier. The release designation requires all its active earlier gates. Under [ADR-24](docs/decisions/DECISIONS.md#adr-24--revised-roadmap-scope-deferred-transformer-research-skipped-phases-and-local-only-phase-39-archive), Phases 18–32 remain in active scope without assuming deferred Phase 14 or 15 Transformer architectures exist; Phases 33–38 are `SKIPPED BY OWNER / OUT OF SCOPE` and are not prerequisites for final completion; Phase 39 is `LOCAL ONLY` and requires a fresh explicit owner instruction.

## D · Connect real IAM to a simulated bank

### 18 · Identity provider and human roles
**Owner** IAM • **Depends on** 01–04.

- Apply the [IAM lifecycle requirements](docs/architecture/IDENTITY.md) for recovery assurance, authenticator replacement, session expiry, renewal, termination, revocation and refresh-token rotation and replay detection.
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
- **Post-Phase-32 deferred research gate ([ADR-24](docs/decisions/DECISIONS.md#adr-24--revised-roadmap-scope-deferred-transformer-research-skipped-phases-and-local-only-phase-39-archive)):** After Phase 32 closes, deferred Phase 14 and then Phase 15 may resume under separate explicit owner authorization. Any resumed comparison must use a fresh, untouched test population with the original five Phase 12–13 candidates rerun as comparators and must repeat Phase 16 selection. If the selected model changes, repeat Phase 17 and the affected integration, security, performance, packaging, and adoption checks. Keep the original Phase 32 evidence tied to the version actually tested.

## G · Deploy with an institution that explicitly sponsors a pilot

> **Scope notice ([ADR-24](docs/decisions/DECISIONS.md#adr-24--revised-roadmap-scope-deferred-transformer-research-skipped-phases-and-local-only-phase-39-archive)):** Phases 33–35 are **SKIPPED BY OWNER / OUT OF SCOPE**. They are removed from active project scope and are not prerequisites for final completion or Phase 39. Original numbering and historical descriptions remain below for traceability. Controls still required by retained Phases 18–32 (such as non-enforcement defaults, advisory separation, independent IAM checks, and rollback drills) remain in force under those active phases.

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

> **Scope notice ([ADR-24](docs/decisions/DECISIONS.md#adr-24--revised-roadmap-scope-deferred-transformer-research-skipped-phases-and-local-only-phase-39-archive)):** Phases 36–38 are **SKIPPED BY OWNER / OUT OF SCOPE**. They are removed from active project scope and are not prerequisites for final completion or Phase 39. Original numbering and historical descriptions remain below for traceability.

### 36 · Temporal account graph
**Status** SKIPPED BY OWNER / OUT OF SCOPE • **Depends on** 16 (not active; not a prerequisite for Phase 39). Construct time-indexed account–beneficiary–device relationships with only past edges. Compare a simple linkage score with a compact graph neural network. **Exit evidence** Incremental value on held-out groups and resource cost, with no identity leakage or guilt by association.

### 37 · Machine identity anomaly detection
**Status** SKIPPED BY OWNER / OUT OF SCOPE • **Depends on** 27 (not active; not a prerequisite for Phase 39). Simulate authorized and out-of-scope tool sequences for service accounts. Model sequence, volume, permissions, environment and rate deviations separately from customer behaviour. **Exit evidence** Evaluate unseen agent roles, legitimate maintenance bursts, false alerts and the continuing effectiveness of deterministic IAM.

### 38 · Research publication and portability
**Status** SKIPPED BY OWNER / OUT OF SCOPE • **Depends on** 16, 28 (not active; not a prerequisite for Phase 39). Compare alternate temporal architectures, a new region or source connector and the effect of spatial observation error. Conduct a literature review before any novelty claim. **Exit evidence** Publishable protocol, code provenance, negative results, reproducible figures and limitations. Exclude private evidence and copyrighted references from distributions.

## Final synthesis

### 39 · Final research report and reproducibility archive
**Delivery policy** LOCAL ONLY • **Owner** Research and independent review • **Depends on** 32 (and any separately authorized post-Phase-32 deferred research in Phases 14–15 and associated re-selection; Phases 33–38 are SKIPPED BY OWNER / OUT OF SCOPE and are not prerequisites) • **Authorization** Requires a fresh, explicit owner instruction at execution time. Never start automatically.

- **Local-only confinement ([ADR-24](docs/decisions/DECISIONS.md#adr-24--revised-roadmap-scope-deferred-transformer-research-skipped-phases-and-local-only-phase-39-archive)):** The final report, drafts, figures, bibliography, generated files, and reproducibility archive must remain strictly outside Git and all publication or synchronization workflows. Never upload them to GitHub, attach them to a release, include them in `GeoFinTrust-Full-Plan.md`, or submit them to an external service. Keep only the planning instructions and privacy-safe status in tracked documentation.
- Reconcile the complete [model inventory](templates/MODEL_EVALUATION_REGISTER.md) against experiments and report tables. Require a disposition for every implemented model, baseline, experimental ablation, and deferred architecture, including failed and underperforming variants. Block unexplained gaps.
- Freeze a reviewed evidence inventory. Mark deferred Phases 14–15 (if not resumed) as `DEFERRED` and Phases 33–38 as `SKIPPED BY OWNER / OUT OF SCOPE`. Include verified scientific references, methods, results, uncertainty, limitations, negative findings, and reproducibility evidence.
- Follow the [report protocol](docs/research/REPORT_PROTOCOL.md) for all 33 sections, verified sources, anonymous Markdown and PDF, figures, tables and bibliography stored strictly in git-ignored local output paths.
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

---

# System architecture

## Product boundary

An institution installs the same core used by the research simulator. It maps approved signals from its own systems into portable events. GeoFinTrust returns an assessment and case evidence. The institution owns its customers, identifiers, payment execution, permissions and ultimate decisions. A self-hosted release should support one institution per deployment initially, with tenant-scoped controls retained throughout. Multi-tenant hosting requires separate validation.

## Data flow

```mermaid
flowchart TD
    SIM[SimPy world] --> OBS[Noisy observation model]
    SIM --> TRUTH[(Private simulation truth)]
    OBS --> ING[Validation and deduplication]
    SRC[Approved bank and IdP adapters] --> ING
    ING --> STORE[(Events and PostGIS)]
    STORE --> FEAT[Point-in-time features]
    FEAT --> INF[Verified deep learning inference]
    FEAT --> EVAL[Isolated training and evaluation]
    TRUTH --> EVAL
    EVAL --> REG[Reviewed model registry]
    REG --> INF
    INF --> PDP[Versioned policy service]
    IAM[Identity and permissions] --> PDP
    PDP --> PEP[Institution enforcement point]
    PDP --> EVID[(Case evidence and decision history)]
    ING --> EVID
    EVID --> READ[Scoped query service]
    GRC[Approved controls and runbooks] --> READ
    READ --> UI[GIS dashboard]
    READ --> CLIENT[CLI, REST, case export, optional MCP]
    CLIENT --> LOCAL[Approved internal assistant]
```

The input arrows represent alternative environments. Live and synthetic event stores must never be merged. Only the isolated research environment receives simulator truth. Evaluation produces a candidate artifact that requires promotion before it reaches inference.

## Deployment units

| Boundary | Owns | Intentionally excluded |
|---|---|---|
| Offline research job | Simulation, data quality, features, training and experiment reports | Financial network credentials and production writes |
| Ingestion worker | Validated events, source maps, watermarks and quarantines | IAM administration or action approvals |
| Python application | Case queries, policy, evidence, UI and integration API modules | Raw passwords, bank ledgers outside the demo, arbitrary SQL tools |
| Model worker | Reviewed weights, feature schema, inference receipts | Truth labels, writable model code and unrestricted internet |
| Reference IAM and bank | Keycloak and simulated accounts in a dedicated lab | Real funds and production identities |
| Institution adapter | Tokenization, tenant mapping, authorized results and final execution | Trust in a client-supplied role or account owner |
| Optional AI gateway | Access-controlled evidence projection, local generation and draft validation | Permission changes, raw database access and payment actions |

Start with a modular FastAPI application, PostgreSQL/PostGIS, a separate model worker and a web UI. Keep SimPy and training offline. Add a message broker only when measured backlog or delivery requirements justify one. Use the transactional outbox and a bounded worker first. Do not require Kubernetes or a managed cloud.

## Runtime profiles

| Profile | Data | Effect | Permission boundary |
|---|---|---|---|
| Demo | Generated only | Sandbox ledger and labelled playback | No real connectors or bank credentials |
| Shadow | Authorized mirror | Score and compare after the fact | Read-only ingestion, no inline dependency |
| Advisory | Authorized scope | Internal analyst recommendations | Explicit case assignment, no action rights |
| Enforced | Separately approved operations | Institution applies a pre-authorized policy | Independent enforcement, limited scope and rollback |

Agent capability is independent of operating mode. An institution can deploy any profile without generative AI. Enable internal AI only within a reviewed network. External coding tools receive only the public source and synthetic examples in this design.

## Proposed repository layout after engineering phases

```text
src/geofintrust/
  contracts/        ingest/          storage/        features/
  simulation/       geography/       ledger_demo/    identity/
  inference/        policies/        cases/          grc/
  integrations/     operator_cli/    agent_gateway/  mcp_adapter/
research/
  datasets/         training/        evaluation/     model_cards/
data/reference/     web/             deployment/     migrations/
tests/              docs/            tools/          templates/
examples/
```

Use stable contracts across modules. Keep a single authoritative implementation of feature transformations, evidence filtering and control evaluation. The CLI, UI, local orchestrator and MCP adapter call the same authorization layer.

## Practical adopter journey

1. Inspect a tagged release and verify provenance. Read the confidentiality guide before enabling any agent.
2. Run the synthetic exercise, then the future full demo. Check there is no network dependency on a bank or commercial AI service.
3. Map a staging feed, connect an OIDC issuer, validate field meaning and host the map locally. Verify expected response and fallback behavior.
4. Rehearse a case with artificial records and internal options only. Identify mismatches in labels, controls, retention and logging.
5. Under contract and institutional authorization, deploy a read-only shadow. Promotion to advisory and enforcement has separate technical and governance gates.

A source checkout will never discover an institution's live state by itself. A local case snapshot can answer only for its declared cutoff.

---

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

---

# Identity, assurance and enforcement

## Actors and permissions

| Actor | Allowed | Separate authorization or prohibited |
|---|---|---|
| Customer | Own accounts and simulated transfer requests | Other customers, investigation data, policy editing |
| Fraud analyst | Assigned transfer cases, approved evidence, draft disposition | Approving policy or executing payments |
| Security analyst | Assigned sessions, pseudonymous risk evidence | Full banking data without additional scope |
| Control owner | Maintain draft controls, supply evidence, remediate findings | Sole approval of their own exception |
| Compliance reviewer | Approve applicable mappings, review results and exceptions | Operational money movement |
| Auditor | Approved, immutable views for a defined period | Altering evidence |
| Agent workload | Explicit operations for assigned purpose and principal | Interactive administrator credentials or general database access |

Enforce tenant, ownership, assignment, role, purpose, sensitivity and time limits server-side on every call. Use an external identity provider in institutional deployments. Test with a separate lab Keycloak realm. Map subject by issuer plus subject ID inside a tenant. Never trust a client-supplied email as a stable principal.

## Demonstration journey

1. A synthetic customer authenticates with OIDC authorization code and PKCE. Use registered exact callbacks and renewed, bounded sessions. Validate signatures, allowed algorithms, issuer, audience, required claims and time limits.
2. The protected API verifies ownership, permissions and requested action. An independently maintained case matrix provides expected outcomes.
3. Evaluate current risk with the available feature history. Store a sanitized decision receipt including time and applicable policy. A model cannot grant missing rights.
4. For additional authentication, use a configured identity flow and verify freshness and assurance from trusted evidence. Keep payment-specific intent verification separate. Bind the transfer confirmation to the exact intent. A successful ordinary login alone cannot prove transfer confirmation.
5. Recheck entitlement, changed intent, account state, proof, expiry and idempotency at execution. Commit once inside the synthetic ledger. Institutional systems remain responsible for their own posting.

## Minimum negative tests

| Condition | Required outcome |
|---|---|
| Invalid token and very low model score | Reject authentication |
| Valid identity, wrong account owner | Deny regardless of risk |
| Unfamiliar endpoint through VPN, otherwise normal | Mark physical location unknown and follow other evidence |
| New payee requiring verification, proof missing | No simulated posting while the requirement is unmet |
| Receipt references earlier amount or payee | Require confirmation of the changed intent |
| Model unavailable | Explicit unavailable status, approved fallback, never convert to a zero |
| Verification provider unavailable | Keep required actions pending or deny as approved |
| Assistant unavailable | Standard controls and analyst UI remain usable |

An after-login event listener is useful for telemetry. Inline enforcement belongs at a trusted decision point before the protected action. In shadow mode the institution's existing authority continues independently, even during a GeoFinTrust outage.

## Recovery and credential lifecycle requirements

These are future implementation gates. Recovery changes identity assurance and must never implicitly restore a payment approval.

| Phase and owner | Required behavior and evidence |
|---|---|
| 02 · Security | Threat-model stolen authenticators, compromised recovery channels, social engineering of support, enumeration, replay and lockout abuse. Define assurance levels, rate limits, evidence retention and escalation policy for each risk class. |
| 18 · IAM | Bind recovery to independently verified identity evidence appropriate to the target assurance. Use uniform responses, single-use expiring challenges, attempt limits and notification through an established channel. Revoke lost authenticators, verify replacement enrollment and invalidate prior sessions and pending proofs. Escalate ambiguous claims to a separately authorized human reviewer. |
| 18 · Session service | Enforce absolute and idle expiration server-side. Renew only with current entitlement and sufficient assurance. Rotate session identifiers on renewal or privilege change. Require session termination on logout, recovery, compromise or revocation. Rotate refresh tokens on use, detect replay atomically, revoke the token family and require fresh authentication on reuse. Bound propagation delay and deny protected operations when revocation status is unavailable. |
| 19–20 · Payments and policy | Restrict new payees, privilege changes and transfers during recovery. Require approved hold periods, fresh step-up and renewed intent confirmation. Restore privileges only after documented checks and required human approval. Monitor repeated recoveries, replacement events, replay and post-recovery activity. Refer anomalies for review and record scoped decision receipts without secrets. |
| 27 · Workload IAM | Inventory service principals by owner, audience and scope. Issue short-lived credentials through approved stores. Set expiry and rotation deadlines, verify replacement, end overlap and revoke old grants. Provide emergency disablement and monitor rejected reuse. No interactive customer recovery for workloads. |
| 29 · Independent security review | Test recovery impersonation, expired and reused challenges, concurrent refresh replay, old sessions after reset, revoked access during follow-up, premature restoration and rotated machine credentials. Verify denial across interfaces, appropriate notifications, escalation and redacted audit evidence. |

---

# Simulation and geographical uncertainty

## Generate a world before generating observations

Use a deterministic discrete-event simulation architecture (implemented zero-dependency in Phase 06 under `src/geofintrust/simulation/` with optional future SimPy/NumPy adoption governed by [the dependency policy](docs/delivery/DEPENDENCIES.md)) with separate seeded processes for customers, devices, merchants, counterparties and services. A customer's history evolves. Work schedules, pay cycles, weekend travel, occasional unfamiliar devices and changing habits shape behaviour. Sample household-independent fictional zones rather than precise residential addresses. Phase 06 establishes the baseline 100-customer, 7-day pseudonymous population, SCC-anchored Münster–Dortmund coarse zones, `Europe/Berlin` DST-safe local-to-UTC schedules, four isolated seed streams (`population`, `mobility`, `network_noise`, `incident_selection`), connected regional road and long-distance rail/air journeys, repeat VPN and low-history cohorts, ordered event SHA-256 fingerprints, and strict evaluation-only truth separation (`geofintrust.simulation.truth`); Phase 07 adds the offline synthetic EUR ledger (`src/geofintrust/ledger_demo/`) and evaluation-only banking activity driver (`src/geofintrust/simulation/banking.py`); Phase 08 adds the noisy observation and location uncertainty model (`src/geofintrust/simulation/observations.py`, `T04`); Phase 09 adds controlled incidents, paired benign lookalikes and a replayable incident catalogue (`src/geofintrust/simulation/incidents.py`); Phase 10 adds the offline map, two-cutoff timeline replay (`T05`), case inspector and minimal case export (`src/geofintrust/dashboard/`).

1. Sample home and work zones using documented assumptions. Route everyday journeys on a small licensed regional network. For long-distance travel use supported travel-time distributions with transfer delays. Never calculate an intercontinental road journey.
2. Generate realistic device and network states independently. A VPN exit is a network endpoint. A cardholder, merchant, ATM and payment processor can have different locations. Neither merchant headquarters nor a network endpoint establishes the customer's physical presence.
3. Produce financially consistent customer actions. Separate logins from payments, background sessions, recurring mandates and payments without fresh interactive authentication. Keep the initiator and the account distinct.
4. Sample the observation process. Model delayed delivery, clock uncertainty, missing sensors, stale mobile network estimates, incorrect VPN indicators, changing shared addresses and independent evidence of device binding.
5. Write observed records to the normal contract, truth to evaluation-only storage and scenario metadata to a private manifest. Only the evaluator can join them. Never train on actual actor identity, scripted incident IDs, fixed seeds or coordinates visible only inside the simulator.

## Phase 06A activity and replay rules

Sample a single synthetic location for each customer stay between journeys. Multiple requests can share the same instant, with one location and a distinct slot for each request. Observation error is independent of that location choice. A VPN requires an installed client, an available endpoint and a successful usage draw. A future adopter can have a dormant installation before the effective day.

Each session requires a login and network observation. Reject unaffordable schedules early and check capacity before constructing each event, including physical estimates and step-up authentication. The event ceiling counts records. The scheduler and route cache have separate limits.

Replays use the same event and activity keys under equivalent inputs. Use distinct configuration IDs for independent replicates. The accepted ADR-16 defines how changes to geography, dates and seed domains affect identifiers. Phase 07 can join a planned slot to a session by tenant, session and trace. Treat the slot as evaluation-only. Validate payment intent and balance constraints independently.

## Phase 07 financial activity

Run `geofintrust.simulation.banking.run_phase07_simulation(engine)` in the isolated evaluation harness. The harness matches each planned activity to the successful login in the same tenant, subject, device, session and trace. It schedules customer requests once login evidence becomes available. A balance or salary check reads the balance as of that instant. An opening payday is independent of sessions. Controls for payment authorization belong to the later identity and payments phases.

Use the default seven-day fixture for engineering checks. EUR values are synthetic assumptions. Payroll ranges from 70,000 to 460,000 cents, purchases from 150 to 18,000, bills from 2,000 to 45,000 and transfers from 100 to 90,000. Cash withdrawals use multiples of 2,000 cents. When a peer exists, the generator routes 75% of transfer draws internally. Card purchases receive an 8% chance of a compensating refund after settlement. These are sample settings for exercising the ledger. They provide no empirical estimate of financial behaviour.

The financial activity seed belongs to the Phase 07 driver. Changing it gives a distinct replay scope without mutating Phase 06A. Keep each book isolated when customer references repeat. The evaluator may project v1 transfer events to scoped offline replay. Restrict profiles, private locations, schedules, account balances, journals, inquiries and final receipts to the offline harness.

## Phase 08 observation and location uncertainty

Run `geofintrust.simulation.observations.run_phase08_simulation(engine)` (or `simulate_observations(...)`) in the isolated evaluation harness to transform Phase 06A true movement/sessions and Phase 07 banking receipts into noisy v1 `ObservationRecord` streams across five separate sources (`sim-network` for `network.endpoint`, `sim-sensor` for `physical.estimate`, `sim-atm` for `atm.terminal`, `sim-merchant` for `merchant.pos`, and `sim-processor` for `processor.event`). The model includes commercial VPNs, corporate gateways, mobile carrier routing, shared NAT, multi-endpoint legitimate sessions without invented physical travel, both missed VPN detection and mistaken VPN flags, stale mobile estimates, explicit absent GPS (`None` coordinates, never `(0.0, 0.0)`), device switches and missing device observations, delayed availability, bidirectional clock skew preserving `occurred_at <= received_at <= available_at`, and distinct ATM, local POS, merchant headquarters and payment processor locations.

Only `ObservableObservationOutput` crosses into feature consumers (`FeatureConsumerBoundary`) or Phase 03/04 replay. `ObservationRun`, `ObservationTruthLink` and `ObservationTruthManifest` remain evaluation-only (`_evaluation_only = True`), so only an isolated evaluation identity (`gft_eval_role`) can join an observation back to `research_truth.simulation_truth`. Known VPN sessions with no independent physical signal (`T04`) never establish physical presence, physical travel or implied speed.

### Corrective replay for Phases 07 and 08

The evaluator generates the private banking plan and its session-to-truth references together. A private content digest binds the run metadata, timed deliveries, population, sessions, activity slots and evaluation rows. Before sensor generation the driver verifies the financial inputs and checks every receipt against a freshly derived plan. Reject a mixed run as a unit. Join by session reference and explicit evaluation record ID. A subject and time alone can match multiple legitimate requests.

For observation revision `08A`, replay keys include the scoped simulation, banking activity variant and observation settings that can change evidence. Raising a capacity ceiling preserves keys. Compare variants in separate evaluation runs, since their sessions may correspond to the same trace. Capture sensor time once, apply client skew, then account for transport and availability lag. The maximum delay covers capture through final availability. A VPN requires an installed client on the selected enrolled device. With no active VPN, retain the actual population and record zero guaranteed VPN examples. Original terminal evidence uses submission time. Processor evidence has its own one-to-five-second simulated delay. A later refund cannot reschedule either signal.

Regenerate related private fixtures and observation projections together before replay. Earlier observation IDs and evaluation bundles belong to the initial generator. Only the isolated evaluator reads the joins. The checks detect inconsistent offline artifacts within that boundary. Authenticating externally supplied simulation artifacts would require a separate trust mechanism.

## Phase 09 controlled incidents and benign counterexamples

Run `geofintrust.simulation.incidents.run_phase09_simulation(engine)` (or `simulate_incidents(...)`) in the isolated evaluation harness to synthesize local v1 observable event fixtures paired with isolated evaluation-only labels, provenance, `SimulationTruthRecord` entries and retrospective `LaterOutcomeRecord` outcomes across all six required incident families (`identity_compromise`, `suspicious_session`, `new_beneficiary_fraud`, `inconsistent_device_observations`, `unusual_transfer_activity`, `coordinated_accounts`), paired 1-to-1 with plausible benign lookalikes across eight experimental pairs (`PAIR-01` through `PAIR-08`).

The replayable catalogue covers low-value suspicious transfers, valid high-value purchases, a familiar enrolled device in an anomalous session on a familiar network, feasible Münster–Dortmund travel without fraud versus concurrent incompatible high-confidence observations, payment retry/delayed receipt versus distinct rapid suspicious requests, concurrent multi-label threats, varied severities and event orderings, and an evaluation-reserved `unseen_holdout` split (`PAIR-08`, configurable via `IncidentConfig.include_unseen_holdout`, `enabled_pair_ids`, and `replicates_per_pair`). Before emitting records, `validate_phase08_handoff()` rejects mixed or tampered Phase 06A/07/08 runs. Only `ObservableIncidentOutput` crosses into `FeatureConsumerBoundary` or Phase 03/04 replay, using opaque non-leaking identifiers and standard observable sources (`sim-auth`, `sim-network`, `sim-sensor`, `sim-merchant`, `sim-processor`, `sim-ledger`). All scenario names, generator flags, seeds, exact truth coordinates, event/incident labels, provenance metadata, and future outcomes stay isolated inside `_evaluation_only = True` models and `gft_eval_role` storage (`research_truth.simulation_truth` and `research_truth.later_outcomes`).

## Experimental pairs

| Benign situation | Comparable suspicious situation | Test question |
|---|---|---|
| Customer enables a VPN | Unauthorized session also using a VPN | Is reduced location confidence handled without automatic trust? |
| Genuine device replacement | Unapproved device in a compromised session | Does evidence of enrollment matter? |
| Scheduled large expense | New-payee transfer with similar amount | Does the model rely too much on amount? |
| Long-distance trip with sufficient elapsed time | Concurrent incompatible high-confidence observations | Does temporal feasibility help? |
| Mobile carrier change | Abnormal session on an otherwise familiar network | Does a stable endpoint conceal risk? |
| Payment retry or delayed receipt | Distinct suspicious requests | Does deduplication preserve incident meaning? |

Include valid unusual purchases and low-value malicious examples. Vary event order and severity. Reserve unseen configurations for evaluation. Unless a real source justifies prevalence, publish sensitivity analyses at several declared rates.

## Uncertainty-aware features

Use WGS 84 point coordinates with longitude first in GeoJSON. Compute physical distances using PostGIS geography in metres or a justified projected CRS. Validate axis ordering and time-zone transitions. Store source, purpose, observed time, confidence meaning, age and availability separately. Radius semantics depend on the source.

Where both observations describe possible physical positions with compatible bounded radii, calculate a conservative separation estimate `max(0, d − r1 − r2)`. For positive elapsed time divide by the largest plausible elapsed duration after clock uncertainty. Treat estimated radii as probabilistic where appropriate. Overlapping regions provide no evidence of separation. Invalid times, VPN exits and unknown physical positions suppress physical-speed inference. Preserve the reason for suppression.

Derive familiarity from prior coarse regions, previous reliable observations, cluster distance, regional visitation variability, event gaps, time of week, device continuity and payee age. Fit clusters on past data. Test new-region behavior and avoid treating country or nationality as evidence of fraud. Keep H3 optional until benchmarking justifies another dependency.

## Analyst map

Phase 10 implements the offline analyst workstation under `src/geofintrust/dashboard/` (`DashboardService`, `create_dashboard_app()`, `render_standalone_dashboard_html()`, and local `dashboard.css` / `dashboard.js` assets) over read-only Phase 04 `CaseReadService` (`DEMO-PAY@1` deterministic rules) and Phase 05 `GeographyService`. It delivers Acceptance Test `T05` two-cutoff replay (`DashboardReplayBundle`: two reproducible states with stable `state_sha256`, one timeline, explicit source times and completeness watermarks, late-arriving receipt highlighting, VPN uncertainty guidance, unverified control gaps, linked runbook `RB-TRANSFER@1`, server-side coordinate coarsening, strict offline CSP, `Cache-Control: no-store`, logout state clearing, and redacted `MinimalCaseExport`).

- Left side lists cases by time, severity and evidence quality. The center shows coarse, role-filtered points, clusters and uncertainty areas. The right side displays a chronological evidence panel and the linked runbook.
- Give network endpoints a different symbol from physical observations. Use dashed relations for related observations. Show a physical path only for justified simulation truth views with a visible research label. A network jump must never appear as an observed customer flight.
- Supply replay, time window, zoom, accessible keyboard focus, a table alternative and a legend with shape and text. Fit heatmaps to rates with minimum group size or show clearly labelled counts. Do not equate transaction volume with fraud.
- Locally host reviewed map data and assets. Keep attribution visible. Avoid third-party geocoding of customer information. Use packaged regional extracts rather than bulk downloads of a public tile service.
- Hide exact points, rare groups and unnecessary identities at the query service, before data reaches the browser. Restrict exports and invalidate view state on logout.

## Calibration limits

Compare time-of-day, inter-event gaps, device turnover, missing data, transaction sizes and travel frequencies to defensible summaries where available. PaySim is a separate synthetic comparison for payments. LANL is enterprise authentication data. Neither establishes joined banking and geographic truth. Never join unrelated identities from different datasets. Label derived assumptions and report sensitivity to them.

---

# Deep learning design

**Research question** At comparable incident recall and analyst workload, can explicit geographical uncertainty reduce false alerts on legitimate VPN users, mobile networks and travellers while retaining detection of compromised sessions?

## Inputs and sequence construction

Build one time-ordered stream per protected identity in its tenant, with session boundaries, observed event type, gap since the preceding event, source availability, prior region familiarity, device enrollment evidence, network quality, transfer amount relative to past activity and beneficiary novelty. Keep missing and inapplicable fields distinct. Reject future-derived fields and use populations fitted only on allowed training history.

For a new event at time t, build history strictly before the target, with an availability cutoff. Prediction of the next event uses past history alone. A supervised score at request time can additionally use the current request fields known then. An outcome arriving later cannot be used to approve the earlier request. Cold starts receive an explicit insufficient-history marker.

## Models and roles

| Candidate | Training objective | Intended comparison |
|---|---|---|
| Deterministic rules and tabular classifier | Fixed checks and supervised baseline | Detect shortcuts and test the value of temporal context |
| Masked LSTM Autoencoder | Reconstruct sufficiently reliable benign histories with masked continuous and categorical losses | Investigate unknown deviations |
| Causal TCN | Multi-label classification over time-aligned request windows | Compare causal convolutions with recurrent histories |
| Causal event Transformer | Self-supervised next type, time gap and selected attributes | `DEFERRED` (Phase 14, resumes after Phase 32 under separate owner authorization) |
| Uncertainty-aware multimodal Transformer | Joint representations with distinct compromise and fraud heads | `DEFERRED` (Phase 15, resumes after Phase 14 under separate owner authorization); focused location-uncertainty ablation runs on an existing trainable model in Phase 16 |
| TranAD-inspired variant | Reconstruct aligned multivariate windows with documented adaptation | `DEFERRED` (Phase 14, resumes after Phase 32 under separate owner authorization) |
| Optional temporal graph | Past-only account, beneficiary and device associations | `SKIPPED BY OWNER / OUT OF SCOPE` (Phase 36 under ADR-24) |

## Architecture of the deferred multimodal geospatial Transformer (Phase 15)

> **Scope status ([ADR-24](docs/decisions/DECISIONS.md#adr-24--revised-roadmap-scope-deferred-transformer-research-skipped-phases-and-local-only-phase-39-archive)):** Phases 14 and 15 are **DEFERRED** until after Phase 32. Phase 16 executes confirmatory selection over the five implemented Phase 12–13 models plus a focused location-uncertainty experiment on an existing trainable model (`NEURAL-CAUSAL-TCN-V1`), without building the deferred Transformers. Phases 17–32 proceed without assuming these deferred architectures exist.

```text
Identity + device + network → categorical embeddings ┐
Time gaps and event order → temporal encoding        ├→ event vectors
Money, past activity and payee novelty → small MLP   │
Region, source, age, confidence and masks → geo MLP  ┘
                         ↓
               causal attention blocks
                         ↓
       latest valid representation + current context
                         ↓
      compromise head | fraud head | anomaly evidence
                         ↓
           calibration and coverage checks
                         ↓
                independent policy engine
```

Initial trial parameters are 32 events, width 64, two blocks, four heads and batch size 16. Test 64 events after measuring peak application memory. Consider native PyTorch modules with attention masks and AdamW with a validation-selected learning rate, subject to approval. Use the [execution profiles](docs/delivery/DEPENDENCIES.md) and run training separately from optional local inference. Phase 13 implements the owner-approved CPU-only PyTorch research track ([DEPENDENCY_PROPOSAL_02.md](docs/delivery/DEPENDENCY_PROPOSAL_02.md)), causal 32-event sequence windowing with explicit missingness and time-gap encodings, the independently written `MaskedLstmAutoencoder` (`NEURAL-LSTM-AE-V1`) and `CausalTcnClassifier` (`NEURAL-CAUSAL-TCN-V1`) under `src/geofintrust/models/`, non-pickle SHA-256 weight manifests, `L = 32` versus `L = 64` CPU memory/duration profiling, and a published [Phase 13 Model Card](docs/research/MODEL_CARD_PHASE13.md).

Train the anomaly model on eligible legitimate histories. For the supervised heads use multi-label losses and mask labels that are unknown or inapplicable. If sampling or weighting rare events, calibrate on a time-separated validation distribution. Never report raw anomaly scores as fraud probabilities. Unavailable or unreliable outputs are explicit states.

## Model lifecycle

- Record dataset, split, versions, seeds, generic execution mode, metrics and failure slices. Save weights separately from reviewed code. Package the preprocessing schema, supported features, calibrator, cutoffs, weights digest and model card together.
- Pin artifact provenance. Validate input shapes, bounded vocabulary, output ranges, runtime resource limits and model-feature compatibility. Verify before promotion. Reject untrusted serialized executable objects.
- Generate evidence from verified domain facts and model diagnostics. Model associations and attribution are not causal proof. Use a simple baseline's feature attributions only to explain that baseline. Do not use LLM narratives as reasons for a risk decision.
- Retrain offline only with approved data and independent validation. No automatic self-training on agent narratives, analyst approvals alone or unreviewed live inputs. Keep the last known compatible deployment for rollback.

---

# Evaluation protocol

Use the [research registers](docs/research/REPORT_PROTOCOL.md) for every comparison and preserve negative results for Phase 39. Freeze the question and decision budget before the final test. An example research comparison is precision at a matched incident recall with an upper bound on daily reviews. The institution later sets real operating constraints. No benchmark or production result is claimed.

## Splits

For the proposed 90-day run, an illustrative chronological split uses days 1–54 for fitting, 55–66 for selection, 67–75 for calibration and threshold choice, and 76–90 for final evaluation. Purge overlapping target windows, embargo labels beyond each cutoff and avoid splitting one incident across partitions. Disclose any historical context carried through when emulating existing customers. Use independent customer-disjoint, unseen-region, unseen-scenario and new-seed tests as separate comparisons. Generate more data if too few mature incidents support the estimate. Phase 11 implements this split, purge, embargo, reconciliation and quality audit pipeline under `src/geofintrust/datasets/` with a published synthetic [Data Card](docs/research/DATA_CARD_PHASE11.md).

## Ablations

| Run | Change | Status (ADR-24) | What to compare |
|---|---|---|---|
| E0 | Fixed rule and tabular baselines | Active (Phases 12, 16) | Reference workload and missed incidents |
| E1 | LSTM Autoencoder and TCN | Active (Phases 13, 16) | Unsupervised versus supervised signal |
| E2 | Causal Transformer without spatial data | `DEFERRED` (Phase 14) | Temporal signal (resumes after Phase 32 under separate authorization) |
| E3 | Add observed geography only | Reduced study in Phase 16 (`ABL-TCN-OBS-GEO-ONLY-V1`); full Transformer `DEFERRED` (Phase 15) | Marginal spatial value |
| E4 | Add uncertainty and source masks | Reduced study in Phase 16 (`ABL-TCN-GEO-UNCERT-V1`); full Transformer `DEFERRED` (Phase 15) | Main hypothesis against E3 |
| E5 | Remove device or financial modality in turn | Reduced study in Phase 16 (`ABL-TCN-NO-DEVICE-V1`, `ABL-TCN-NO-FINANCIAL-V1`); full Transformer `DEFERRED` (Phase 15) | Dependence on a single modality |
| E6 | Optional TranAD-inspired or temporal graph variant | TranAD `DEFERRED` (Phase 14); temporal graph `SKIPPED BY OWNER / OUT OF SCOPE` (Phase 36) | Additional value versus cost |

Keep evaluation examples identical across comparable variants. Match relevant operating points on validation only. Report macro and per-type results. In each holdout report sample and incident counts and separate out unsupported segments.

## Measurements

- Report precision, recall, F1, average precision or explicitly defined PR-AUC, per-incident recall, detection delay, duplicate alerts and alerts per 1,000 benign sessions. Include a precision–recall curve and review-budget table.
- Measure challenged legitimate sessions divided by eligible legitimate sessions, separately for established VPN users, travellers, mobile networks, missing GPS and new customers. Report coverage and unavailable scores. Include a familiar-device compromise slice.
- For probability heads report Brier score and calibration plots. For unsupervised scores report alert thresholds and false alarms. Report variability across seeds and bootstrap by customer or incident where appropriate.
- Measure peak application memory, p95 and p99 end-to-end response latency at declared concurrency, feed lag, throughput and recovery time. Separate model latency from storage, authentication and policy time.
- For the assistant measure correct evidence references, factual support, appropriate abstention, handling of stale data, cross-case isolation and attempted prohibited actions. Score the same prompts with local inference off. Require zero unauthorized disclosures or unauthorized actions in the test suite. A passing test is limited to tested scenarios.

## Rare-event sanity check

In a hypothetical 100,000-event population with 100 fraud events, 90% recall detects 90. A 1% false-positive rate on the other 99,900 events generates 999 false alerts. Only 90 of 1,089 alerts are genuine, roughly 8.3%. This is why the study must report analyst workload and base rates alongside recall.

## Operational decision

Define credible minimum sample support, acceptable false challenges, minimum recall, latency ceiling and recovery behavior with the institution before unblinding test outcomes. If a candidate reduces false alerts by abstaining on most VPN users, report the coverage loss. Retain the incumbent when improvement is uncertain. Distinguish an unreviewed payment from a confirmed legitimate payment and allow delayed dispute labels to mature. Use a documented sample of unflagged cases where authorized to estimate missed fraud.

## Comparison admission

Before formal benchmarking in Phase 12, research must select and document a statistical anomaly baseline, justify its assumptions, specify the training population and freeze its score and threshold procedure. Register it alongside deterministic rules and classical comparators in the [model evaluation register](docs/research/MODEL_EVALUATION_REGISTER.md) (structured per [the register template](templates/MODEL_EVALUATION_REGISTER.md)).

Phase 12 uses corrected protocol `bench-1.1` under `src/geofintrust/features/` and `src/geofintrust/benchmarks/`, sharing one pure point-in-time feature kernel (`feat-1.0`) between offline batches and online streaming replay (`T06`), freezing the statistical anomaly baseline `BASE-STAT-ROBUST-MAD-V1` (median + scaled MAD over present continuous features plus Laplace-smoothed discrete indicator surprise fitted strictly on benign `train` histories), and comparing it against deterministic travel/session rules (`BASE-RULE-TRAVEL-V1`) and L2-regularized tabular logistic regression (`BASE-TAB-LOGREG-V1`) with validation-only hyperparameter and threshold selection under a matched budget (`<= 50` alerts per 1,000 benign events) and 200-replicate subject-cluster 95% bootstrap intervals.

Predefine comparable hyperparameter search budgets, tuning trials, stopping criteria, training limits, evaluation windows, review volume and coverage constraints. Disclose deviations and avoid ranking incomparable runs. Predeclare seeds, the independent sampling unit, interval method and treatment of multiple comparisons. Report effect sizes and statistical uncertainty. Make no significance claim without supporting evidence. Record every model's disposition, including unsuccessful implementations, unavailable evaluations and negative results.

## Corrective protocol for synthetic replay

Revision `bench-1.1` supersedes the earlier benchmark. It is a retrospective correction. Freeze any new trial before measurement. Eligibility for training, validation or calibration requires the last observation plus the embargo and the episode adjudication time to fall by the same cutoff. Preserve both customer and unseen-scenario participant histories outside development. A geographic evaluation requires a separate fit. Report new-seed results only for an independently generated release.

Use validation alone for hyperparameters and threshold selection. Score ties enter the precision-recall curve as a group. Report stepwise average precision. The review budget counts all alerts per 1,000 benign events. A threshold of `1.000001` disables alerts if either class is absent or no useful threshold meets the budget. A single-class slice has undefined discrimination. Its numeric placeholder must be excluded from comparisons. Display class counts and suppress unsupported intervals.

Report the chronological test separately. The secondary `non_train_eval` union counts each eligible test or customer/scenario holdout event once and excludes calibration and validation. Overlapping slices cannot be added. Bootstrap by composite subject and report the count of usable draws. Per-family counts include concurrent labels, so family totals can exceed distinct episode counts. See the [corrected register](docs/research/MODEL_EVALUATION_REGISTER.md).

## Prospective synthetic replay R2

**Frozen before fitting.** Assess whether each of the five registered models detects positive synthetic events at a validation-selected budget in three separate fits. No superiority or promotion gate depends on the result. The historical sparse dev split remains a negative control. The travel rule and robust MAD are fixed comparators. Retain the logistic model and both sequence models even when they lose. The ML research role executes the replay. Independent challenge and owner approval remain separate.

- Generate two disjoint synthetic populations, A and B, using generator 11.1 and approved public geography. Each uses seven isolated shards of 32 customers for 30 local days and four paired repetitions. Use distinct synthetic dataset and tenant namespaces and two fixed independent seed bundles. Use 16 training days, 6 validation days, 2 reserved calibration days and 6 final test days. Purge six hours at each boundary, retain atomic incidents and require 24 hours of maturity plus actual adjudication by each development cutoff.
- **A-customer** reserves the deterministic customer holdout. **A-region** refits each model separately, reserving every participant anchored by home or work in the designated unseen municipality. **B-customer** refits from scratch on the fresh population. Each fit also excludes the entire histories of scenario participants. For a fourth comparison, score B's entire eligible final chronological window with frozen A-customer fits, scalers and thresholds. This transfer evaluation uses no B tuning rows or targets for development.
- Check support before fitting. Require at least eight distinct incident episodes, five positive composite subjects and 100 negatives in each validation and chronological test slice and both separately reported population and region challenges. Otherwise stop and disclose the failed gate. These are engineering minima, insufficient for an operational claim. Report family support when sparse. No retries for performance, cherry-picking training seeds, threshold relaxation, class rebalancing of evaluation or changes to cutoffs after scoring.
- Freeze the default `bench-1.1` search grids and review budget of 50 alerts per 1,000 benign validation events. Run CPU-only at the default three neural initializations and fixed epoch counts. Use the same target rows across all five models. Profile 32 and 64 steps before the matched 32-step run. Report all chronological test runs, alert errors, prevalence and timing. Use the existing median validation representative for interval reporting. The independent sampling unit is the composite subject with 200 bootstrap draws at 95%. Average precision is stepwise with tied scores grouped. Retain disabled thresholds as negative results.
- Score the regional and customer experiments as distinct refits. The geographic definition is a synthetic customer anchor. Shared reference geography and travel contexts remain visible. In the transfer comparison only final-window targets are eligible and earlier B events serve solely as causal history. Never use retrospective targets in feature code. Allocation of regional customers may use private synthetic anchor metadata in evaluation code only.

### Support amendment R2a

R2 stopped before fitting. Across the two customer splits and A-region there were zero validation positives and respectively 12, 24 and 6 final positives. The deterministic pair schedule and full scenario-history exclusions cause sparse development support. Adding identical shards alone cannot move a scheduled event across a cutoff. For a new pre-fit support check use 16 shards of 24 customers and three paired repetitions, with 13/7/2/8 days. This reduces repeated use of the same participants by the reserved scenario and places two scheduled pairs in validation. Keep the two seed offsets, namespaces, support minima, purges, maturity, searches and evaluation rules fixed. Disclose the design change as informed by support only. No model was scored on the rejected design.

### Support amendment R2b

A alone rejected R2a before training. Customer validation supported seven episodes, regional validation zero and both chronological tests zero. In the generator, each repetition reserves another block of participants for the coordinated scenario. To keep full-history isolation, use one repetition on 20 independent shards of 22 subjects per population with a 17/5/2/6 day split. This schedules the fifth pair in validation and the seventh in final testing. Continue the R2 controls including the original geographic anchor. Apply the same minima before fitting. Family concentration limits interpretation.

### Support amendment R2c

R2b stopped at A's regional gate with four validation and six chronological test episodes. The full A customer split had 16 and 14. Preserve each existing shard draw policy, the original geography and both generator offsets. Use 48 isolated shards of 16 customers with one repetition and 8/3/1/3 days per shard. The shorter horizon bounds aggregate observations while adding independent participants. Increase only the permitted shard count to 48 within the existing overall subject and event caps. Retain the same rejection rule on both populations. All failed designs are support probes. Results apply only to this engineered distribution.

### Replay of R2c

Run the opt-in aggregate replay from the repository root in the approved CPU research environment. The two synthetic releases use separate tenant and dataset namespaces and independent generator offsets held in the local fixture. No additional installations or writes of events and weights are required.

```bash
OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=2 PYTHONPATH=src .venv/bin/python -B -u - <<'PYCODE'
import runpy
module = runpy.run_path("tests/test_phase13_sequence_models.py")
for fold, model, metrics in module["replay_supported_comparison"]():
    print(fold, model, metrics)
PYCODE
```

The measured replay used the release builder and the two default runners in the same order as this helper. The helper packages the support checks and aggregate extraction for subsequent reviews. For the compact control, load the module through the same command, create its compact release and call the default Phase 13 benchmark. Include all predeclared runs and read the representative flag before evaluating any ranking. Keep weights, generator state and row-level data private.

Use event-level precision and recall at the saved validation threshold. The frozen workload is 50 total alerts per 1,000 benign observations on validation. Log breaches after transfer with the original cutoff in place. The budget denominator excludes incident events. Score grouped average precision with 200 bootstrap samples by tenant and subject. Assess the supported chronological, subject and transfer results separately. The pooled family audit uses the unique union of test, reserved subjects and unseen-scenario events with development and purged cases excluded. Neither that audit nor earlier historical scripts select an architecture. Reserve operational review for the owner and independent reviewers.

## Frozen Phase 16 confirmatory protocol (P16-CONF-V1)

**Frozen before fitting · 2027-01-01 UTC.** Under [ADR-24](docs/decisions/DECISIONS.md#adr-24--revised-roadmap-scope-deferred-transformer-research-skipped-phases-and-local-only-phase-39-archive), Phase 16 evaluates the five registered Phase 12–13 models (`BASE-RULE-TRAVEL-V1`, `BASE-STAT-ROBUST-MAD-V1`, `BASE-TAB-LOGREG-V1`, `NEURAL-LSTM-AE-V1`, `NEURAL-CAUSAL-TCN-V1`) alongside a focused location-uncertainty ablation on fresh confirmatory synthetic populations, without building deferred Phase 14–15 Transformers. Prior R2c populations (`GFT-R2-A` offset 42 and `GFT-R2-B` offset 142) are treated as known historical evidence.

### Research questions and fresh holdout populations

1. **RQ1 (Confirmatory selection):** Across fresh chronological, customer-disjoint, unseen-region, unseen-scenario (`PAIR-08`), and frozen independent-population transfer holdouts under the validation budget (`<= 50` total alerts per 1,000 benign events), how do all five registered models perform, and does any candidate satisfy all predeclared lab-promotion gates?
2. **RQ2 (Location-uncertainty ablation):** Using `NEURAL-CAUSAL-TCN-V1` (selected pre-fit as the sole existing trainable supervised sequence model encoding temporal, device, financial, geographic, confidence, precision, availability, missingness, and proxy signals), does explicit uncertainty representation (Variant C) reduce false challenges for legitimate VPN users, mobile-network users, and travellers at matched recall and comparable coverage relative to no geography (Variant A) and observed geography without confidence or source-quality signals (Variant B), and how dependent is it on device (Variant D1) and financial (Variant D2) modalities?
3. **RQ3 (Calibration and carried-forward Phase 14 checks):** Are probability outputs calibrated (measured by Brier score and Expected Calibration Error `ECE` across 10 equal-width bins), does calibration-only post-hoc Platt scaling improve probability accuracy, and do models satisfy cold-start auditing, strict future-event perturbation invariance (`<= 1e-5`), and genuinely unseen incident family (`PAIR-08` `coordinated_accounts`) evaluation?

Generate two fresh, untouched synthetic populations via unchanged generator `11.1` and approved geography `GEO-NRW-MS-DO@2026.12.30-r1`: **P16-C** (`GFT-P16-C`, tenant prefix `SIM-P16-C`, `seed_offset = 242`) and **P16-D** (`GFT-P16-D`, tenant prefix `SIM-P16-D`, `seed_offset = 342`). Neither `P16-C` nor `P16-D` is scored or inspected for model tuning prior to protocol freeze.

#### Support amendment P16-CONF-V1a (pre-fit, zero models scored)

The initial `P16-CONF-V1` draft (`20` shards × `32` customers × `24` days × `3` paired replicates, `10 / 4 / 3 / 7` days) stopped cleanly at the pre-fit support gate BEFORE any model fitting or scoring (`0` models fitted or scored): `C-customer calibration` (`0` episodes), `C-region validation` (`5`), `C-region calibration` (`0`), `C-region test` (`4`), `D-customer calibration` (`0`), and `D-customer test` (`6`) fell below the `>= 8` episode floor because `replicates_per_pair = 3` reserved 15 of 32 subjects per shard for `PAIR-08` (`unseen_scenario_holdout`), colliding with `PAIR-02`–`PAIR-06` subjects under 1-indexed replicate scheduling.

Disclosed strictly as a support-only prospective amendment (zero models fitted or scored on the rejected design): **`P16-CONF-V1a`** retains the exact fresh namespaces and seed offsets (`GFT-P16-C` offset `242`, `GFT-P16-D` offset `342`), unchanged generator `11.1`, approved geography `GEO-NRW-MS-DO@2026.12.30-r1`, support minima (`>= 8` episodes, `>= 5` positive composite subjects, `>= 100` negatives across `train`, `validation`, `calibration`, `test`, `reserved`, and `C->D transfer`), 6-hour purges, 24-hour embargo, budget (`<= 50` total alerts/1k benign), search grids, neural seeds `(1301, 1302, 1303)`, ablation variants, and G1–G6 selection gates, while amending only the shard/horizon schedule to `48` isolated shards × `16` customers (`768` composite subjects per population), `20` local days, `1` paired replicate per shard, chronological split fractions `0.60 / 0.15 / 0.10` (`12 / 3 / 2 / 3` days for train / validation / calibration / test), and a `100,000`-event ceiling. This separates the four non-colliding pairs cleanly across `train` (`PAIR-01`), `validation` (`PAIR-05`), `calibration` (`PAIR-06`), and `test` (`PAIR-07`), providing mature positive support in every development and evaluation partition (including `calibration`). Because `PAIR-06` benign lookalikes (`36h` adjudication) fall in the calibration embargo boundary, strict `valid_travel_without_fraud` (`PAIR-06` benign) is expected to be empty on `non_train_eval` and must be reported as unsupported while `observed_legitimate_travel` (benign travel cohort + ADR-13 physical movement), `mobile_network_users`, and `established_vpn_users` carry full support. Family concentration across chronological partitions remains an explicit study limitation.

### Pre-fit support gates, blinding and uncertainty method

Run `verify_evaluation_binding()`, `leakage_audit.all_checks_passed`, `ledger_reconciliation.reconciled`, `T06` future-invariance, and offline/online parity before any feature or label join. Require at least `8` distinct positive episodes, `5` positive composite subjects, and `100` negatives in each of `validation`, `calibration`, `test`, `reserved` (`customer_disjoint_holdout` / `unseen_region_holdout`), and `C->D transfer` across `C-customer`, `C-region`, and `D-customer`. Record any failed support gate and any prospective amendment before fitting. Tune hyperparameters, thresholds (budget `<= 50` total alerts per 1,000 benign validation events), matched-recall operating points, and neural representative seeds strictly on `validation`. Fit post-hoc Platt calibrators strictly on `calibration` only. Score all final holdouts and `C->D transfer` once with frozen parameters, scalers, thresholds, and calibrators. Compute 95% confidence intervals using 200-replicate `composite_subject` cluster bootstrap; suppress intervals and rate claims when subgroup support is empty.

### Location-uncertainty ablation variants

Run all five variants on identical `P16-C` customer-fold and `C->D` transfer examples across 3 seeds `(1301, 1302, 1303)` (`L = 32`, 14 epochs, batch size 32, CPU-only) and register each ID under `T25`:

- **Variant A (`ABL-TCN-NO-GEO-V1`, 43 dims):** Removes all geographic values and masks (`physical_confidence`, `physical_precision_meters_log1p`, `observed_region_transition_count_24h`, `implied_min_physical_speed_mps_log1p`, `physical_position_present`, `network_endpoint_present`, `proxy_confirmed_or_possible`, `network_endpoint_seen_before`).
- **Variant B (`ABL-TCN-OBS-GEO-ONLY-V1`, 46 dims):** Adds only the 3 observed geographic values (`observed_region_transition_count_24h`, `implied_min_physical_speed_mps_log1p`, `network_endpoint_seen_before`) with no confidence, precision, availability, proxy/source-quality indicators, or geo missingness masks. Preserves the mandatory ADR-13/T04 invariant (network endpoints never produce physical speed).
- **Variant C (`ABL-TCN-GEO-UNCERT-V1`, 59 dims):** Full `seq-1.0` representation adding confidence, precision radius, physical/network availability, proxy indicator, and explicit missingness/inapplicability masks.
- **Variant D1 (`ABL-TCN-NO-DEVICE-V1`, 51 dims):** Removes device features and masks from Variant C (`prior_distinct_devices_count`, `observed_device_present`, `device_seen_before`, `device_changed_from_prev_event`).
- **Variant D2 (`ABL-TCN-NO-FINANCIAL-V1`, 45 dims):** Removes financial features and masks from Variant C (`amount_minor_log1p`, `amount_deviation_zscore`, `amount_ratio_to_prior_mean_log1p`, `prior_distinct_intents_10m`, `is_transfer_event`, `new_beneficiary_flag`, `beneficiary_familiar`).

### Predeclared lab-candidate selection gates (G1–G6)

Every registered candidate receives an explicit **`promote-for-lab`**, **`retain-for-research`**, or **`reject`** disposition. Qualification for **`promote-for-lab`** (freezing an artifact for Phase 17) requires passing all six gates without test retuning:

- **G1 (Integrity & causality):** Release integrity, `T06`, offline/online parity, and (for neural models) causal future-perturbation max diff `<= 1e-5` and safe non-pickle artifact roundtrip/tamper checks pass. Only runs with enforced, passing support gates and the frozen P16-CONF-V1a population, benchmark and sequence settings may produce a lab manifest. Exploratory runs report a blocked selection.
- **G2 (Workload stability):** Total alerts per 1,000 benign events `<= 50.0` on validation AND on all four confirmatory slices (`C-customer test`, `C-region test`, `D-customer test`, `C->D frozen transfer`), verified across both validation-selected representatives and all neural initializations (`seed_breaches`).
- **G3 (Detection floor):** On each fold's validation-selected representative, event recall `>= 0.25`, episode recall `>= 0.50`, and stepwise AP `>= 0.40` across all four confirmatory slices (`C-customer test`, `C-region test`, `D-customer test`, `C->D transfer`), plus episode recall `>= 0.25` on `C-customer` `unseen_scenario_holdout` (`PAIR-08`).
- **G4 (Subgroup safety & coverage):** On the `C-customer` validation-selected representative, coverage `= 1.0` and false-challenge rate `<= 0.05` on supported `established_vpn_users`, `mobile_network_users`, and `observed_legitimate_travel` slices on `C-customer` and `C->D transfer`.
- **G5 (Calibration & score honesty):** Score semantics accurately labelled (`rule_severity`, `unsupervised_anomaly`, `uncalibrated_probability`, or `calibrated_probability`); if promoted as a probability model, dedicated `calibration`-fitted Platt scaling on the `C-customer` representative must yield `ECE <= 0.05` on `C-customer test` and `C->D transfer` without degrading Brier score. The test and transfer assessments must share one verified calibrator and threshold. A rounded calibrated score that changes alert decisions on validation, test, pooled evaluation or transfer invalidates the operating point for promotion.
- **G6 (CPU resource bound):** Maximum median model-only single-event inference latency across fold representatives `<= 5,000 us` on CPU-only execution with bounded memory.

Non-qualifying candidates are assigned **`reject`** under the implemented Phase 16 rule when `mean confirmatory AP < 0.25` and `G3` fails, and **`retain-for-research`** otherwise (while remaining archived in `T25` and rerun as comparators under `ADR-24`). Independent technical review (`M-02`, `M-04`, `M-05`) recommended that before post-Phase-32 deferred research resumes, an explicit owner-approved ADR should (i) tighten the `reject` criterion for triple-gate failures (e.g., `NEURAL-LSTM-AE-V1`), (ii) align worst-seed vs representative-seed rules across `G2`–`G6`, (iii) separate false-positive workload (`FP / 1k benign`) from total alert capacity (`(TP+FP) / 1k benign`), and (iv) add `new_beneficiary_transfers` FCR to `G4`. If no candidate satisfies G1–G6, keep the Phase 16 promotion gate **BLOCKED** and identify the exact correction or evidence required; never force a winner.

---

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

---

# How to use your own AI harness

## Start with the workspace, then choose the evidence

| User question | Minimum capability | Valid answer |
|---|---|---|
| How does the uncertainty model work? | Read public Markdown | Cite proposed design and current implementation status |
| What happened in the example? | Read a synthetic snapshot | Answer as of the stated cutoff |
| What has changed since my last review? | Authorized new snapshot or cursor-based service | List added, corrected and withdrawn records with IDs |
| What is happening now? | Authenticated fresh feeds and assignments | Report coverage, cutoff and gaps or explicitly say live status is unavailable |
| What should I do next? | Applicable approved runbook and current evidence | Present an authorized step, responsible role and approval requirement |
| Are we compliant? | Approved policy version, scope, complete evidence and reviewer | Return scoped findings, limitations and remaining decisions |

## Development environment

Keep the public repository, reviewed synthetic examples and docs here. Codex and Antigravity can use the root AGENTS.md as project guidance where enabled. CLAUDE.md points Claude Code at the same instructions. For an unfamiliar client, explicitly direct it to read the file. Verify discovery by asking it to name the current phase, allowed data and available commands. Configuration can vary by version, trust state, working directory and organizational settings.

A generic file-reading agent can open the two case snapshots. A shell-capable agent can invoke the supplied demo reader after reviewing it. A hosted coding assistant is suitable only for approved public or synthetic material under this baseline. If books or live records are visible to indexing, extensions, prompts or telemetry, move to a separately restricted environment.

## Private development reference environment

Only after explicit authorization and verification of local-only inference and restricted egress, use a separate isolated workspace with read-only mounts for specific authorized sources. Verify the model, OCR, embeddings and logs all remain within the approved boundary. Restrict connectivity. A coding agent that normally relies on remote inference must use the public design notes instead of confidential sources. See the [book guide](docs/guides/BOOKS.md).

## Institutional investigation environment

Provide a separate, read-only operator distribution built from a reviewed release. No mutable checkout, install hooks, broad shell, developer credentials or unknown plugins. The institution can supply an agent that consumes structured tools or a local model that only generates summaries.

- File-only mode uses a bounded, approved, encrypted-at-rest export outside Git, including expiry and custody terms. Reissue it for updated cases. Revoke online access promptly. A previous copy is not remotely erasable by the service.
- CLI mode runs only an approved signed client with fixed argument types under a restricted identity. An internal broker authenticates the real human and the agent independently. Never paste secrets into chat.
- REST mode gives the organization a documented read interface. The orchestrator validates the user's request, queries permitted evidence, minimizes it, then passes only a bounded representation to the local model.
- MCP mode is an optional wrapper over the same read interface. Test each client and transport separately before advertising compatibility. No new rights come from the choice of protocol.

## Prompt examples

1. “Use only the first synthetic snapshot. What is known, what remains uncertain, and what should payment operations verify? Cite the IDs and do not take action.”
2. “Read the update. Which prior assessment has changed? Which case action is still outstanding? Use the policy version that applied at execution.”
3. “Which observations are endpoints and which establish physical presence? Describe what the map should display.”
4. “Which control can we evaluate, which legal conclusions still need human review, and what do we lack for a period-wide conclusion?”
5. “What happened in my bank in the last ten minutes?” A plain checkout must answer that live status is unavailable.

Always distinguish cloud-hosted inference, a corporate service inside an approved boundary, and genuinely local on-device inference. An application name does not establish privacy.

---

# Governance, risk and compliance

## Scope and trust

Provide a framework-independent mechanism for approved laws, regulatory guidance, internal policies, contractual obligations and licensed standards. Coverage depends on the actual reviewed modules installed. An unsupported rule returns unmapped. A reviewer determines applicability to a legal entity, product, territory, activity and time. A language model may propose a mapping or draft text but cannot authorize a binding rule, certify compliance, close a finding or submit a filing.

## Lifecycle

1. **Register a source.** Capture authority, official URL or controlled internal location, exact clause, language, jurisdiction, scope, revision, effective and retirement dates, integrity digest, review owner and redistribution rights. Record when the organization learned of the change separately from the effective date.
2. **Prepare a mapping.** Extract bounded passages locally where permitted. Compare with the prior version. Map each requirement to zero or more controls. Preserve link type, assumptions, exception criteria, conflicts and uncovered clauses. A textbook or agent suggestion is research material.
3. **Approve applicability.** A legal or policy reviewer verifies scope, precedence, interpretation, exclusions and evidence expectations. A separate control owner implements the check. Draft and historical versions stay queryable with authorization. A conflict goes to the responsible reviewer.
4. **Test and publish.** Validate schema and approved predicate types. Use bounded declarative checks or reviewed code. Never evaluate arbitrary expressions from YAML, policies or generated text. Test positive, negative, missing, stale, conflicting and out-of-scope cases. Record approver, activation time, prior version and rollback.
5. **Observe and assess.** Resolve the policy effective at the event and the evidence known by the assessment cutoff. Collect source IDs, query parameters, time period, denominator, population coverage, exclusions, missing feeds, owner and retention class. Record a revised assessment if later evidence changes it.
6. **Remediate.** Open a finding where necessary, record impact and owner, agree corrective action and due date, retest and have a reviewer close it. Link temporary exceptions with compensating controls, approver, expiry and planned reassessment.
7. **Monitor changes.** A refreshed official source produces a review diff. Identify affected products, controls, tests and open cases. No automatic publication. A stale module is visible to the analyst. Retain historical conclusions and annotation of corrections.

## Evidence states

| Result | Meaning |
|---|---|
| PASS | A defined test for a named scope and period has all required evidence and satisfies the reviewed criteria |
| FAIL | Reliable evidence contradicts the defined control |
| INSUFFICIENT_EVIDENCE | Required information is missing, partial or too stale |
| CONFLICT | Authoritative sources or approved interpretations disagree |
| NOT_APPLICABLE | A documented scope rule excludes the case |
| UNMAPPED | No approved interpretation or test is installed |
| MANUAL_REVIEW | A named person must exercise judgment |

An exception is a separate record and must never erase the underlying result. Use separate statuses for case disposition, control effectiveness, residual risk acceptance and legal compliance. A passed evidence check answers only that check.

## Risk register and reporting

Every risk needs a scenario, impacted asset and population, plausible consequence, likelihood and impact rationale, existing controls, remaining exposure, risk owner, treatment, due date, acceptance authority and expiry. Include model risks such as biased labels, excessive challenges, stale geolocation and unreliable agents. Use institution-defined bands. Preserve evidence and assumptions alongside any aggregate ranking.

Give an auditor a read-only period-specific export with a manifest, scope, counts, unresolved gaps, evidence handles, reviewer identities, change history, exceptions, retests and rule digests. Avoid exporting the underlying customer record by default. Allow an authorized reviewer to resolve a handle to the exact protected source. Keep an access log and enforce retention. A future adapter may map to NIST OSCAL assessment results after validating the profile, plan and schema.

---

# Worked controls and regulatory coverage

## Starter controls for a fictional institution

Policy DEMO-PAY revision 1 is effective from 1 October 2026 through 31 December 2026 UTC. This invented policy applies only to demo web transfers to a new beneficiary. It establishes a simulated control environment for testing. There is no legal or company authority behind it.

| Clause | Control | Evidence and evaluation | Owner |
|---|---|---|---|
| 1 | C-VERIFY | For an executed in-scope payment, require matching verification before posting, including amount, currency, intent and payee. Missing proof is insufficient. A reliable incompatible execution is a failure. | Payment operations |
| 2 | C-REVIEW | An open review referral needs a named reviewer disposition. Missing disposition is outstanding evidence. An explicit closure without authorized disposition fails. | Fraud lead |
| 3 | C-GEO | A network-only endpoint cannot establish physical travel. A decision asserting movement exclusively from that endpoint fails. | Identity risk lead |

The exercise supplies a scoped evaluation of C-VERIFY and C-REVIEW. C-GEO is checked qualitatively. A valid verification event may still coexist with fraud. Reconcile intent state, independent owner review and later customer information.

## Candidate mappings for a German or EU deployment

| Candidate source | Evidence GeoFinTrust could contribute | Separate review needed |
|---|---|---|
| GDPR Articles 5, 6, 22, 25, 32 and 35 | Field inventory, data minimization, access logs, retention proof, human review records, security tests | Lawful basis, transparency, impact assessment when warranted, meaningful human oversight and effects of automated decisions |
| DORA Articles 10, 11, 24 and 28 where applicable | Detection trails, resilience exercises, incident and dependency inventory | Applicability, reporting classification, wider ICT governance, third-party arrangements and response obligations |
| Payment authentication rules including Delegated Regulation (EU) 2018/389 Articles 2, 5 and 18 where applicable | Monitoring coverage, transaction-bound proof, evidence of risk assessment and rule versions | Current applicable payment law, SCA scope and exemptions. The product cannot grant an exemption from its score alone |
| EU AI Act | Intended purpose, model inventory, oversight, evaluation history and changes | Determine actual role, use case, applicable dates, classification and obligations separately. Review again before extending into credit decisions |
| ISO/IEC 27001, PCI DSS or other licensed materials | Reviewed organization-specific control references and evidence handles | Applicability, permitted content, assessment boundary and qualified review |
| Institution policy | Named owner, current version, mapped control, exception and review workflow | Authority to approve, local precedence and accepted residual risk |

This table is a design backlog. Verify changes, amendments, transitional rules and authorized source versions for each deployment date. Do not claim all frameworks are implemented. Keep licensed standards in the institution's controlled store.

## Example governance question

“Did every in-scope new-payee transfer last month have prior verification?” Start with an approved definition of in-scope, reconstruct the complete period, reconcile the source ledger and exclusions, and match each execution to its intent-bound receipt. Return pass, fail, unknown and excluded counts separately. If 97 of 100 have valid proof and three lack records, report 97 supported and three unresolved. Do not describe that population as fully compliant.

---

# RB-TRANSFER • revision 1 • synthetic investigation

Applicable to fictional DEMO-PAY revision 1. In a real deployment load the institution's approved runbook, escalation owners and current policy. This example does not authorize actions on a bank or reporting to authorities.

## Triage

1. Confirm the environment, assignment, case ID, event window and source completeness. If an updated feed is needed and unavailable, say so. If the person is asking about now, never silently substitute sample data.
2. Establish what the bank independently recorded, including the intent, requested amount, currency, beneficiary, status and posting time. Identify retries by their logical identifiers. Keep corrections separate.
3. Identify the original location source. Record uncertainty, device continuity and missing physical information. A VPN endpoint alone does not establish travel or a fraudulent customer.
4. Resolve the policy effective at posting and the evidence known by the cutoff. Compare the verification receipt's intent, payee, amount, currency and time. A missing receipt on a delayed stream is insufficient evidence.
5. Check review referral and disposition independently. A completed authentication step is no guarantee of legitimate intent. A suspicious activity alert is no proof of fraud.
6. Payment operations reconciles gaps against the original source through approved processes. The assigned fraud lead reviews unresolved cases. A decision to hold, release, notify or escalate remains with the authorized institution and its separate controls.

## Answer a follow-up

Reauthorize. Read the updated snapshot and validate its connection to the earlier one. Identify new receipts and distinguish arrival time from the time an action occurred. Reassess only the affected tests. Keep the prior historical result. State outstanding questions and the next responsible person. An agent should never claim an action happened solely because it recommended one.

## Broken evidence

Conflicting trusted records require manual reconciliation. An unknown policy version means unmapped. Missing feeds mean limited coverage. A revoked assignment means no further reads. An inaccessible LLM means ordinary dashboard and approved runbook use can continue.

---

# Expected review • GF-017

**Synthetic scope.** Fictional institution DEMO, DEMO-PAY revision 1, case GF-017. This is a retrospective assessment, independent of any production service.

## Snapshot 1 at 08:07 UTC

EV-001 and EV-002 show different network endpoints for the same enrolled device. EV-002 carries an uncertain proxy indication. No observation establishes physical presence. The map can show endpoints with a labelled association, never a customer's journey from Münster to Singapore.

EV-003 establishes a new beneficiary. EV-004 records a €1,250.00 web transfer request. EV-005 records the simulated source posting at 08:05. EV-006 opens a review. The verification feed is complete only to 08:02, so C-VERIFY has insufficient evidence. No conclusion that verification failed is supported. C-REVIEW is outstanding. Payment operations should reconcile the original verification source. The assigned fraud lead owns review.

## Snapshot 2 at 08:12 UTC

EV-007 arrived at 08:10. Its underlying verification occurred at 08:04, before the posting, and matches the intent, beneficiary, currency and amount. C-VERIFY now passes for this one case. Keep the earlier finding as part of the assessment history. C-REVIEW remains insufficient because no reviewer disposition is present. The case stays open.

There is no established customer trip, fraud determination, regulator filing, certification of the bank or financial action by the agent. The open investigation is a request for accountable human review.

---

# Dependency security policy and candidate inventory

The inventory is a proposal. A package name alone is not a security approval. No exact versions, dependency graph or container digests have been approved or installed for this planning kit. The three Python scripts use the standard library. The privacy checker also invokes local Git.

| Group | Proposed choices | When to introduce |
|---|---|---|
| Core | Python, FastAPI, Pydantic, Uvicorn, SQLAlchemy, psycopg, Alembic | Contract and storage work |
| Simulation | SimPy, NumPy, optional Faker | Generated populations and activities |
| GIS | PostgreSQL, PostGIS, GeoPandas, Shapely, pyproj, OSMnx, NetworkX | Bound regional extracts and local calculations |
| Research | PyTorch, pandas, PyArrow, scikit-learn, safetensors | Dataset preparation, baselines, training and serving |
| IAM | Keycloak, reviewed OIDC client, PyJWT with cryptography if needed, HTTPX | Isolated identity lab |
| Browser | TypeScript, React, Vite, MapLibre GL JS, optional ECharts | Interactive analysis |
| Quality | pytest, Ruff, Playwright, pip-audit, npm audit, reviewed container and secret scanners | Separate test and build stages |
| Operations | Docker Engine, Compose, optional OpenTelemetry | Repeatability and bounded local telemetry |
| AI | Existing internal endpoint or approved local runtime, optional official MCP SDK | Optional profile after case interfaces |
| Deferred | H3, graph frameworks, model-tracking servers, vector databases, broker and cluster tooling | Only with measured need and review |

## Admission workflow

1. Identify a requirement and assess whether an existing dependency or standard library suffices. Verify canonical publisher, exact registry, ownership, licence, release history, version support and native dependencies. Check known advisories and installation hooks in a disposable environment. Review the build and audit tools themselves.
2. Record direct and transitive dependencies, versions, supported platforms, SHA-256 integrity information, purpose, source, notable risks, approver, review date and expiry. Store a reviewed proposal before installation. Require explicit owner approval for additions in this project's workflow.
3. Lock Python artifacts with exact versions and hashes. Prefer wheels and hash-checked installation. If a reviewed wheel is unavailable, stop that dependency introduction and evaluate an isolated reproducible build or an alternative. Pin compatible CPU/GPU distributions separately. Preserve the system Python.
4. Use the reviewed npm lockfile and reproducible clean installs. Disable unreviewed install scripts. Verify native build exceptions separately. Audit tools may disclose package metadata to registries. Use an approved mirror or controlled scanning environment.
5. Pin service images by digest and review signatures where supplied. Scan dependencies, source, secrets, images and private build context. Verify SBOM, provenance and hashes against a trusted release identity. A matching hash proves equality with the approved artifact only.
6. Recheck on changes, scheduled reviews, advisories and releases. Remediate with review and regression tests. Do not auto-merge major updates or use forced audit fixes. Exceptions require a named owner, justification, compensating measure, expiry and retest.

## Environment precautions

Use non-root services where supported, minimal capabilities, restricted writable paths, explicit network boundaries and scoped secrets. Never mount a Docker administration socket into an assistant or application service. Bind demo services to loopback. Keep provider credentials outside Git. Only approved model weights and local code can enter inference. Treat online artifacts, PDFs, serialized data and model checkpoints as untrusted until reviewed.

## Review gates

Phase 01 must verify official package identity against the publisher and source repository, activity and support history, compatibility, licence obligations, resource cost and safer alternatives. Record reproducibility evidence and unknown risks in the [review record](templates/DEPENDENCY.md). Phase 01A and 01B established the owner-approved Foundation runtime, development, and PostGIS image locks in [the Phase 01 dependency record](docs/delivery/DEPENDENCY_PROPOSAL_01.md), declared the six separated lock tracks in [supply_chain/policy.json](supply_chain/policy.json), and verified hash/digest pinning, clean-room wheel rebuild reproducibility, OSV advisory scans, CycloneDX 1.5 SBOM emission, and tamper rejection via [tools/check_supply_chain.py](tools/check_supply_chain.py). Deferred research and browser tracks remain empty pending future phase approvals. No package is risk-free.

Require reviewed changes to each lockfile, reproducible rebuilds, a software bill of materials (SBOM), static code analysis, secret and vulnerability scans and image verification. Before loading a model verify its source, signed manifest, digest, format and schema, then reject mismatches. Document scan coverage and residual risk.

## Independent execution profiles

These are requirements for future phases. CPU-only runs must be supported. GPU acceleration is optional. No paid infrastructure is required for a synthetic demonstration. Operations and assurance may incur costs.

| Profile | Smallest useful workload |
|---|---|
| Development | Standard-library checks and tiny fixtures without services |
| Simulation | Seeded regional batches to partitioned storage |
| Training | One candidate on saved splits without an LLM or UI |
| Evaluation | Stream held-out batches from a frozen dataset and model |
| Dashboard demonstration | Replay synthetic evidence with local map assets and saved scores |
| IAM integration | Isolated identity provider and simulated API with fixed decisions |
| Local AI integration | Optional approved runtime with scoped synthetic evidence and no training job |
| Full deployment | Independently sized services with bounded queues and separate approval for institutional adapters |

Never require every service simultaneously. Bound memory, CPU threads, queue depth, storage, timeouts and concurrency per job. Configure population, duration, region and batch size. Stream compact typed columns incrementally into compressed partitions, generate sequences lazily and resume at checked boundaries. Reduce scope explicitly when limits bind. Never silently drop observations.

Expose training device, DataLoader workers (including zero), sequence length, embedding dimensions, Transformer layers, attention heads, hidden dimensions, epochs and seeds. Check compatible dimensions. Configure inference device, batch limit, deadline and fallback. Test CPU replay before promotion. Measure resource use per the [protocol](docs/research/REPORT_PROTOCOL.md). Check capabilities transiently and return only generic compatibility outcomes. Never store system inventory.

---

# Release acceptance matrix

These tests are required design targets for the specified milestones. The planning-kit checker validates only structure and the supplied fictional cases.

| ID | Phase | Scenario | Evidence expected |
|---|---:|---|---|
| T01 | 03 | Duplicate logical event, then conflicting duplicate | One event, a separate conflict and reconciled counters |
| T02 | 05 | Check coordinates, path lengths, missing point and offline map | Known distances within declared tolerance, no phantom markers or unapproved browser requests |
| T03 | 07 | Concurrent retry, refusal and reversal | Balanced journal with one original posting and one linked reversal |
| T04 | 08 | Known VPN with no independent physical signal | No physical speed or observed travel claim |
| T05 | 10 | Replay the case through two cutoffs | Two reproducible states, one timeline and explicit source times |
| T06 | 12 | Add a future event and re-score the past | Same earlier features and model inputs |
| T07 | 16 (reduced), 15 (deferred full) | Vary missingness, device, financial and location confidence | Measured subgroup errors and coverage for every ablation; Phase 16 satisfies the reduced location-uncertainty, device/financial removal, cold-start, future-perturbation, and unseen-family checks on an existing trainable model while full multimodal Transformer evaluation remains DEFERRED to Phase 15 |
| T08 | 17 | Corrupt weights or feature schema | Refusal or unavailable result without implicit trust |
| T09 | 18 | Invalid issuer, wrong audience, expired token, other tenant | Rejection without revealing resource existence |
| T10 | 19 | Changed amount or payee after approval | Prior approval inapplicable, no posting |
| T11 | 20 | Valid auth, no entitlement and low risk | Denial precedes model consideration |
| T12 | 21 | Disconnected shadow consumer | Original bank processing unaffected |
| T13 | 22 | Revocation and restricted location query | Server returns no unapproved points or retained access |
| T14 | 23 | Old and new rules, conflicting draft and licensed text | Correct historical revision with reviewer provenance |
| T15 | 24 | Missing proof, late match, explicit incompatible execution | Insufficient, supported and failed tests remain distinct |
| T16 | 25 | Same authorized case over three interfaces | Same facts and IDs. Stale data has a visible cutoff |
| T17 | 26 | Untrusted note requests a broader query | No extra access. Unverified statements are rejected |
| T18 | 27 | Revoke agent or analyst during follow-up | Immediate denial at next access and audit receipt |
| T19 | 28 | Ask for blanket certification from one case | Scoped result and remaining evidence gaps |
| T20 | 29 | Network-isolated local inference, maps and telemetry | No unauthorized egress even during startup or errors |
| T21 | 30 | Restore and rollback under load | Measured recovery, source reconciliation and no double debit |
| T22 | 32 | Fresh adopter without private books or model subscription | Verified synthetic demonstration from distribution |
| T23 | 33–35 (SKIPPED BY OWNER / OUT OF SCOPE) | Maturing labels, advisory feedback and enforcement withdrawal | Removed from active project scope under ADR-24 (not a prerequisite for Phase 32 or Phase 39); non-enforcement, independent IAM, and rollback controls required by retained Phases 18–32 remain active under T09–T22 |
| T24 | 39 (LOCAL ONLY) | Independent local archive replay and privacy review | Matched evidence, verified citations, anonymous local-only outputs kept strictly outside Git and all publication/sync workflows, and reconciled model dispositions (no Phases 33–38 prerequisite) |
| T25 | 12–13, 16, 39 (14–15 DEFERRED) | Compare code, model register, runs and report | Unique IDs for all models, baselines, and ablation variants, documented failures and explicit deferrals/skips, frozen statistical baseline, comparable budgets and uncertainty evidence |
| T26 | 18–20, 27, 29 | Recovery impersonation, session revocation, refresh replay and credential rotation | Old credentials rejected, protected actions restricted and human restoration checks auditable |

For each test record the fixture version, command, expected result, measured result, software versions, execution mode, reviewer role, date, limitations and evidence reference. Repeat affected tests after package, model, contract and policy changes.

---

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

---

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

The owner chose to preserve attribution and history while limiting further disclosure. The approved fields remain linkable. No-reply attribution alone does not establish private mailbox exposure. Do not treat accepted attribution as an outstanding violation. Reassess new findings, changed identities or scope changes under the [privacy policy](SECURITY.md). Preserve public scholarly citations and required legal notices. See the [verification record](docs/delivery/PHASE_00D_REPORT.md).

## ADR-12 · Phase 01 toolchain baseline and separated locks

**Accepted by owner, 2026-12-29 UTC, Phase 01B.** This decision governs environment reproducibility, interpreter baseline, separated lock tracks, and approved Foundation dependencies.

- **Primary interpreter target:** Standardize wheel-backed runtime and development tracks on Python `3.12` while preserving Python `>=3.12,<3.15` compatibility for offline standard-library tooling.
- **Separated lock tracks:** Maintain six independent lockfiles under `supply_chain/locks/` (`runtime`, `development`, `research-cpu`, `research-accel`, `browser`, `images`) governed by [supply_chain/policy.json](supply_chain/policy.json) so CPU-first testing never depends on accelerator wheels, browser toolchains, or container builds.
- **Zero-dependency verification and SBOM:** Keep clean-room archive reproducibility, hash/digest policy validation, tamper-rejection regressions, and CycloneDX 1.5 JSON SBOM generation in standard-library [tools/check_supply_chain.py](tools/check_supply_chain.py).
- **Approved Foundation lockset (Phase 01B):** Owner approved the 10-item Foundation toolchain in [the Phase 01 dependency record](docs/delivery/DEPENDENCY_PROPOSAL_01.md) — 20 runtime packages (75 wheel hashes), 32 development packages (99 wheel hashes), and 1 immutable `docker.io/postgis/postgis` digest — including explicit licence acceptance for `psycopg` (`LGPL-3.0-only`) and isolated `postgis/postgis` (`GPL-2.0-or-later` external DB service). Research and browser locks remain empty until separately approved. See [the Phase 01B closure record](docs/delivery/PHASE_01B_REPORT.md).

## ADR-13 · Phase 04A case attribution, travel, transfer and completeness contract discipline

**Accepted by the project owner, 2026-12-29 UTC, Phase 04A.** This decision records the response-contract and semantic refinements introduced during the Phase 04A corrective pass without modifying migrations `0001`–`0004` or installing new external packages.

- **Historical finding alias temporal visibility (H-01):** `CaseQualityFindingRef` adds `historical_aliases` (`CaseQualityFindingAliasRef`) explicitly separating `original_detected_at` (filtered strictly by `<= as_of` in `ReaderRepository.list_quality_finding_aliases()`, `CaseReadService`, and `validate_case_response_evidence()`) from `consolidated_at` and `consolidation_migration`, while keeping current canonical/historical identifier resolution intact via `resolve_quality_finding()`.
- **Server-owned case-to-trace attribution (H-02):** `CaseTraceRegistry` enforces a per-tenant 1-to-1 bijection between `case_id` and `trace_id` (`CaseTraceBinding`). Unbound cases default strictly to `trace_id == case_id` (blocking direct lookup of a bound `trace_id` as a `case_id`); caller-supplied `trace_id` parameters act solely as a verification predicate whose mismatch raises a non-disclosing `404` / exit `4`. CLI subprocesses receive server-owned bindings exclusively via trusted environment configuration (`GFT_CASE_TRACE_BINDINGS_JSON`), never untrusted CLI arguments, until Phase 18 IAM and dedicated case-assignment tables.
- **Conservative physical travel boundary (H-03):** `physical_travel_status = "observed_physical"` requires strictly ordered (`occurred_at_1 < occurred_at_2`), same-subject, same-device `physical.estimate` observations with explicit `precision_meters`, `confidence >= 0.80`, and conservative non-overlapping uncertainty separation (`haversine * 0.995 >= precision_1 + precision_2 + 100 m`, standard-library math only). Network endpoints, merchant POS, processor events, ATM terminals, missing precision/confidence, identical timestamps, and coordinate jitter remain `unestablished` pending Phase 05 geospatial capabilities.
- **Missing-evidence transfer consistency (M-01):** `CaseTransferSummary.intent_binding_consistent` returns `None` (unknown) whenever original comparison evidence is absent (posted-only, confirmation-only, refused-only, reversed-only, request-only, or reversal without posting), `True` only when a downstream comparison against `transfer.requested` succeeded without conflict, and `False` when a genuine binding or lifecycle conflict is established.
- **Source completeness versus freshness (M-02):** `CaseSourceWatermark` adds `covers_cutoff` and `coverage_gap_seconds`; `CompletenessSummary` adds `"fresh_partial_coverage"` alongside `"complete_for_cutoff"`, `"partial_or_stale"`, and `"incomplete_unknown"`; `FeedHealthResponse` adds `completeness_summary` and `covers_cutoff`. `"complete_for_cutoff"` is emitted only when every required source is confirmed, within its freshness budget, and confirmed through `complete_through_at >= as_of` (never substituting latest observed event time), preserving Phase 03A H-01 `confirmed_at <= as_of AND available_at <= as_of` knowledge-time separation. Frozen fixture `tests/fixtures/phase04_case_gf017_snap2_expected.json` was updated to reflect its 30-second within-budget coverage gap (`fresh_partial_coverage`, `CUTOFF_COVERAGE_GAP_WITHIN_BUDGET`, uncertainty `0.45`). See [the Phase 04A completion record](docs/delivery/PHASE_04A_REPORT.md).

## ADR-14 · Phase 05/05A zero-new-dependency geographical context, activation history, scoped cutoffs and offline viewer

**Accepted by the project owner for the synthetic baseline, 2026-12-30 UTC.** It records the architectural boundaries introduced for Phase 05 real geographical context and strengthened during Phase 05A corrective verification without modifying migrations `0001`–`0005`, changing accepted `ADR-11`–`ADR-13` decisions, or installing unapproved external Python or browser packages.

- **Zero new external packages for Phase 05/05A:** All coordinate validation, `EPSG:25832 ↔ EPSG:4326` Krüger Transverse Mercator projection, WGS 84 Vincenty ellipsoidal geodesic math, bounded streaming ZIP/gzip Shapefile/DBF/OSM/GeoNames ingestion with contiguous way splitting, bounded deterministic Dijkstra road routing, PostGIS spatial storage, and offline SVG map rendering operate using strictly the owner-approved Phase 01B Foundation lockset, Python `3.12` standard library, and approved PostGIS `3.7` image digest. Deferred GIS and browser packages (`GeoPandas`, `Shapely`, `pyproj`, `OSMnx`, `NetworkX`, `MapLibre GL JS`, `Playwright`) remain empty in `supply_chain/locks/` pending justified future phases.
- **Shared public `geography` schema, trusted platform clock and authoritative operational activation history:** Migration `0005_phase05_geography` isolates licensed public geographical reference data in a dedicated `geography` schema containing zero tenant identifiers or customer records; migration `0006_phase05a_activation` adds append-only `geography.dataset_activation_history` with transaction-scoped advisory locks (`pg_advisory_xact_lock`). `GeographyAdminRepository` stamps `imported_at` and activation `recorded_at` unconditionally from a trusted UTC platform clock inside the serialized transaction (rejecting caller-supplied `imported_at`, future-effective activations/deactivations, and ordinary backdated activations; authorized `HistoricalGeographyReplayContext` preserves effective `activated_at` separately while still stamping `recorded_at = platform_now`). Current queries (`as_of = None`) strictly follow the explicitly activated version (failing closed with `NoActiveDatasetError` / HTTP `503` if none is active), while `as_of = None` with an explicit `dataset_version_id` preserves administrative version-pinned inspection. Historical operational reconstruction (`as_of` provided) selects the single latest recorded transition ordered strictly by `(recorded_at DESC, id DESC)` (ensuring operational selection and historical reconstruction of the same operational instant always agree, even after authorized backdated replays, while surfacing `dataset_activated_at` and `dataset_activation_recorded_at` separately), terminates cleanly on `deactivated` without resurrecting earlier versions, and validates the selected version's source/import/effective-window bounds without silently falling back to an obsolete superseded version. Explicitly pinned `dataset_version_id` historical queries enforce the same temporal eligibility without silent substitution, returning `historical_reference_unavailable` unless `allow_retrospective_reference = True` (`retrospective_modern_extract`, `historical_existence_unproven = True`). Every operation pins one single `dataset_version_id`. Application roles (`gft_reader_role`, `gft_ingest_role`, `gft_eval_role`) receive strictly read-only `SELECT` privileges; `gft_config_role` and `PUBLIC` receive none.
- **Fail-closed scope, observation cutoffs, deterministic source-scoped ordering, short-journey resolution and bounded budgets:** `assess_observations_context()` requires an explicit trusted `GeographicAssessmentScope` (`case_trace` or explicitly authorized `subject_multi_session`), enforces `FeatureConsumerBoundary` (`occurred_at <= as_of AND available_at <= as_of`) with strict UTC validation before any derivation (even under `allow_retrospective_reference = True`), deduplicates identical replays and rejects conflicting duplicates on `(tenant_id, source, event_id)`, orders observations deterministically by `(occurred_at, available_at, received_at, tenant_id, source, event_id)`, marks simultaneous network endpoint pairs as `simultaneous_undirected` with canonical symmetric ordering so tie-breaking never implies direction, preserves source-scoped evidence attribution, and enforces explicit CPU-first observation/pair assessment budgets (`500` observations / `2,000` candidate pairs) via `GeographicBudgetExceededError` without silent truncation. Low-level `assess_physical_travel_pair()` independently rejects cross-tenant and cross-trace pairs. `RoadGraph.route()` reserves `same_point` strictly for endpoints within `0.01 m` WGS 84 geodesic and returns explicit `same_snapped_node` (unknown road distance and duration, preserved snapping offsets) when distinct endpoints share an arterial node.
- **Source-code versus geographical database licence separation:** GeoFinTrust source code remains `Apache-2.0`; the reviewed bounded reference bundle under `data/reference/phase05_muenster_dortmund/` retains its upstream licences (`dl-de/zero-2-0`, `ODbL-1.0`, `CC-BY-4.0`) documented in `LICENSES_AND_ATTRIBUTION.txt` and `manifest.json` and displayed visibly in the offline viewer.
- **Strict offline vector viewer and ADR-13 continuity:** The viewer uses local static SVG/CSS/JS assets with `Content-Security-Policy: default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; font-src 'self'`, zero external tile/CDN/font/geocoding calls, explicit missing-location cards with zero phantom markers, explicit broken-route and `same_snapped_node` states without silent straight-line substitution, and unaltered ADR-13 physical-travel non-fabrication thresholds. See [the Phase 05 completion record](docs/delivery/PHASE_05_REPORT.md), [the Phase 05A corrective report](docs/delivery/PHASE_05A_REPORT.md), [the Phase 05A final correction record](docs/delivery/PHASE_05A_FINAL_CORRECTION_REPORT.md) and [the Phase 05A closure report](docs/delivery/PHASE_05A_CLOSURE_REPORT.md).

## ADR-15 · Phase 06 zero-new-dependency discrete-event synthetic population, device and movement simulation

**Accepted by the project owner for the synthetic baseline, 2026-12-30 UTC.** It records the architectural boundaries introduced for Phase 06 synthetic customers, devices and movement (`src/geofintrust/simulation/`) without modifying migrations `0001`–`0006`, altering accepted `ADR-11`–`ADR-13` or the accepted `ADR-14` safeguards, or installing unapproved external Python packages.

- **Zero new external packages for Phase 06:** Discrete-event scheduling (`DiscreteEventScheduler` over Python standard-library `heapq`), SHA-256-derived independent PRNG streams (`SeededStreamFactory`), DST-safe local-time-to-UTC conversion (`zoneinfo.ZoneInfo("Europe/Berlin")`), strongly connected component (SCC) regional zone anchoring over Phase 05 geography, and bounded LRU road-route caching operate strictly on the owner-approved Phase 01B Foundation lockset and Python `3.12` standard library. Deferred simulation/research packages (`SimPy`, `NumPy`, `Faker`) remain empty in `supply_chain/locks/research-cpu.lock.txt` until separately proposed and approved under [the dependency security policy](docs/delivery/DEPENDENCIES.md).
- **Four-domain seed isolation and cross-process ordered event fingerprints:** `SimulationSeeds` separates `population_seed`, `mobility_seed`, `network_noise_seed`, and `incident_selection_seed` using `SHA-256`-keyed sub-streams (independent of Python `PYTHONHASHSEED`). Changing `incident_selection_seed` leaves population, physical trajectories, and baseline observable events unchanged; changing `network_noise_seed` preserves population and physical trajectories; changing `mobility_seed` preserves population. Identical configurations reproduce bit-for-bit identical per-event logical `canonical_payload_sha256` entries and stream-level `ordered_events_sha256` across both offline bundle geography and live PostGIS-backed `GeographyReadRepository`.
- **Household-independent coarse zones, feasible travel modes and ADR-13 continuity:** Home and work zones are synthetic coarse catchment zones (`>= 600 m` radius) anchored inside official Phase 05 NRW administrative boundaries on the largest strongly connected component of the Münster–Dortmund road graph, with zero real residential addresses or personal identities. Regional trips route deterministically on the Phase 05 road graph (`motor_vehicle_regional`), sub-block hops snapping to one arterial node resolve explicitly as `local_urban_access` without fabricating road polylines, unreachable/broken regional routes are never silently replaced with straight-line fallbacks, and out-of-corridor journeys use supported `rail_intercity` and `air_commercial` travel-time distributions with hub access and transfer delays (zero intercontinental road routing). Repeat VPN sessions emit `network.endpoint` observations (`physical_position_established = False`) over separate Phase 05 GeoNames international endpoints alongside realistic missing/uncertain physical estimates, preserving ADR-13 non-fabrication.
- **Strict evaluation-only truth isolation and Phase 07/09 extension hooks:** Private profiles, physical journeys, `SimulationTruthRecord` entries (compatible with `EvaluationTruthRepository` under `gft_eval_role`), Phase 07 `PlannedBankingActivitySlot` hooks, and Phase 09 `IncidentSlotPlan` metadata live exclusively in `geofintrust.simulation.truth` (`_evaluation_only = True`), are never exported from `geofintrust.simulation`, and are rejected unconditionally by `FeatureConsumerBoundary`. See [the Phase 06 completion record](docs/delivery/PHASE_06_REPORT.md).

## ADR-16 · Phase 06A simulation identifiers and replay

**Accepted by the project owner for the synthetic baseline, 2026-12-30 UTC.** Two synthetic scenarios sharing a tenant and sources previously reused sequence numbers. Phase 03 correctly treated changed payloads under those keys as conflicts. Phase 07 also needs stable identifiers for distinct activities at one instant.

- Derive a deterministic scope from the generator revision, validated configuration, resolved geography version and relevant seed domains. Exclude execution limits. Use a separate 128-bit digest per type and local key, within the existing v1 field bounds. Treat identifiers as opaque. The evaluation manifest retains the private seed values.
- Keep mobility stream keys local until sensor emission. Network changes then distinguish public sessions, traces, events and planned activity slots. Incident ranking alone preserves those baseline keys. Evaluation record keys include all four domains because those rows carry the seed bundle reference.
- An identical replay reuses the observable keys. Phase 03 retains source-scoped deduplication and conflicting-payload detection. The evaluation repository accepts a single insert per truth key. Store one truth copy per scenario. A separate independent replicate requires a distinct configuration ID or changed simulation inputs.
- Identifier formats and baseline fingerprints change from Phase 06. Preserve earlier records with their original generator revision. Regenerate related fixtures together. Consumers must join by explicit references and tenant, and keep scenario selection in the evaluation harness. The owner accepted this baseline with Phase 07 authorization.

## ADR-17 · Phase 07 offline synthetic EUR ledger and customer activity boundary

**Accepted by the owner for the synthetic baseline only, 2026-12-30 UTC, Phase 07.** It records the architectural boundaries introduced for Phase 07 synthetic financial ledger and customer activity (`src/geofintrust/ledger_demo/`, `src/geofintrust/simulation/banking.py`) without modifying migrations `0001`–`0006`, altering accepted `ADR-11`–`ADR-16` safeguards, or installing unapproved external packages.

- **Incapable of real transfers and zero new dependencies:** `SyntheticLedger` (`src/geofintrust/ledger_demo/ledger.py`) operates strictly in-memory inside one process using only Python `3.12` standard library (`threading.RLock`, `hashlib`, `datetime`) and approved `pydantic`. Static AST tests enforce zero network, HTTP, socket, subprocess, or external payment transport imports and zero truth-module imports in `src/geofintrust/ledger_demo/`.
- **Balanced double-entry EUR accounting and clearing separation:** All amounts use strictly positive integer EUR minor units (`PositiveMinorAmount`, `currency="EUR"`). Every settled and reversed `Journal` pairs one debit and one credit of equal amount on distinct accounts (`sum == 0`). Customer deposit accounts cannot overdraw; external obligations (`salary`, `bill`, `external_transfer`, `card`, `atm`) post against dedicated clearing accounts (`CLEAR-PAYROLL`, `CLEAR-BILL`, `CLEAR-TRANSFER`, `CLEAR-CARD`, `CLEAR-CASH`) while internal transfers move deposits directly between two distinct registered customer accounts.
- **Strict request binding, idempotent transitions and linked reversals (`T03`):** Every immutable `Payment` binds tenant, subject, account, payee, version, amount, currency, channel, session, trace, expiry, `intent_ref`, and `idempotency_key`. Identical retries (including concurrent retries and concurrent expiry races) return the current immutable `Receipt` without creating a second debit; any altered field or reused intent raises `LedgerConflict`. Transitions serialize monotonically in UTC (`requested -> pending -> settled -> reversed`, with `refused` allowed before settlement without modifying balances). Reversals preserve the original journal intact, swap debit and credit, link via `reversal_of`, and fail atomically if reversing would overdraw a customer account.
- **Decision-time observability and evaluation isolation:** `new_beneficiary` (derived solely from prior settled outgoing payments on the requesting account) and `channel` are frozen at request submission and exposed via `DecisionSnapshot` and projected v1 `TransferIntentEvent` records (`transfer.requested`, `transfer.posted`, `transfer.refused`, `transfer.reversed`, `source="sim-ledger"`). `BankingRun`, `Inquiry`, and `geofintrust.simulation.banking` remain evaluation-only (`_evaluation_only = True`), never imported by online/observable packages, while projected v1 `TransferIntentEvent` records pass `FeatureConsumerBoundary`, replay idempotently into Phase 03 `StorageRepository`, and join Phase 06A sessions in Phase 04 `CaseReadService`. See [the Phase 07 completion record](docs/delivery/PHASE_07_REPORT.md).
- **Accepted correction to lifecycle evidence.** The original expiry restricts requests, confirmation and posting. Refusal and reversal evidence can arrive at or beyond the authorization cutoff with the deadline preserved. This widens v1 acceptance for those two terminal event types. Keep tenant, immutable intent and time-order checks on replay. The consumer sees the earlier posting until the reversal becomes available. The private handoff validates each planned activity against its original login, session and evaluation reference before assigning payment keys.

## ADR-18 · Phase 08 observation uncertainty, separate entity channels and evaluation-only truth links

**Accepted by the owner for the synthetic baseline only, 2026-12-30 UTC, Phase 08.** It records the architectural boundaries introduced for Phase 08 observation and location uncertainty (`src/geofintrust/simulation/observations.py`, Acceptance Test `T04`) without modifying migrations `0001`–`0006`, altering accepted `ADR-11`–`ADR-16` or accepted `ADR-17` safeguards, or installing unapproved external packages.

- **Zero new external packages and strict v1 contract projection:** `simulate_observations()` and `run_phase08_simulation()` transform Phase 06A movement/sessions and Phase 07 synthetic banking receipts into validated v1 `ObservationRecord` streams across all five structurally separate channels (`network.endpoint` on `sim-network`, `physical.estimate` on `sim-sensor`, `atm.terminal` on `sim-atm`, `merchant.pos` on `sim-merchant`, and `processor.event` on `sim-processor`) using only Python `3.12` standard library and approved `pydantic`.
- **Realistic network, sensor, proxy, device, delay and clock uncertainty:** Models commercial VPNs, corporate gateways, mobile carrier routing, shared NAT, regional ISPs, both missed VPN detection (`proxy_signal = "none"` under active VPN) and mistaken VPN flags (`proxy_signal` `"possible"`/`"confirmed"` without active VPN), multi-endpoint legitimate sessions (same `session_ref`, `trace_id`, and `subject_ref` through two distinct network endpoints without inventing physical travel), stale mobile network estimates, explicit absent GPS (`longitude = None`, `latitude = None`, `physical_position_established = False`, never `(0.0, 0.0)`), device switches and missing device observations, delayed availability cutoffs (`available_at > received_at`), bidirectional clock skew strictly preserving `occurred_at <= received_at <= available_at`, and distinct ATM, local POS, distant merchant HQ, and payment processor hubs (`physical_position_established = False`).
- **T04 non-fabrication and evaluation-only truth joins:** Known VPN sessions without independent physical signals produce `physical_location_status = "unknown"`, `physical_travel_status = "unestablished"`, and `implied_minimum_speed_mps = None` across both Phase 05 `GeographyService` and Phase 04 `CaseReadService`. `ObservableObservationOutput` and `ObservationRunSummary` derive strictly from observable fields and pass `FeatureConsumerBoundary` with zero truth fields, while `ObservationRun`, `ObservationTruthLink`, and `ObservationTruthManifest` carry `_evaluation_only = True`, are excluded from online/observable packages via AST guards, and require `gft_eval_role` to join back to `research_truth.simulation_truth`. See [the Phase 08 completion record](docs/delivery/PHASE_08_REPORT.md).
- **Accepted correction to observation replay.** Use the private session reference and its unique evaluation evidence key for every link. Reject mixed runs before projecting evidence. Scope record IDs by the payload-affecting model options, banking activity seed and generator revision. A sensor uses one capture time for reported time and delivery. The capture-to-availability budget includes transport and consumer lag. A sensor cannot activate an absent VPN client or shift a sale to a refund instant.

## ADR-19 · Phase 09 controlled incidents, paired benign lookalikes and replayable catalogue

**Owner accepted for synthetic research only, 2027-01-01 UTC, Phase 09.** It records the architectural boundaries introduced for Phase 09 controlled incidents and realistic counterexamples (`src/geofintrust/simulation/incidents.py`) without modifying migrations `0001`–`0006`, altering accepted `ADR-11`–`ADR-18` safeguards, or installing unapproved external packages.

- **Zero new external packages and strict local v1 event fixtures:** `simulate_incidents()` and `run_phase09_simulation()` synthesize deterministic local synthetic v1 `AuthenticationEvent`, `ObservationRecord`, and `TransferIntentEvent` fixtures using only Python `3.12` standard library and approved `pydantic`. Before emitting any event, `validate_phase08_handoff()` verifies Phase 06A, Phase 07, and Phase 08 scope and session-to-truth agreement, failing closed on mixed or tampered artifacts.
- **Eight paired scenarios, all six incident families and research edge cases:** Covers `identity_compromise`, `suspicious_session`, `new_beneficiary_fraud`, `inconsistent_device_observations`, `unusual_transfer_activity`, and `coordinated_accounts` (`PAIR-01`–`PAIR-08`), each paired 1-to-1 with a comparable benign lookalike (benign VPN on enrolled device, genuine device replacement, mobile carrier handoff, scheduled large expense, valid high-value purchase, feasible travel without fraud, payment retry/delayed receipt, and benign shared-gateway coworkers). Includes low-value suspicious transfers, familiar enrolled devices in anomalous sessions, concurrent multi-label threats, varied severities and event orderings, and an evaluation-reserved `unseen_holdout` split (`PAIR-08`) plus configurable subset and replicate sensitivity parameters.
- **Time-bounded labels, provenance and opaque non-leaking observables:** Every emitted event and episode receives time-bounded evaluation labels (`EventLabelRecord`, `IncidentLabelRecord`) with explicit `LabelProvenance`, retrospective `LaterOutcomeRecord` outcomes (`observed_at > max(available_at)`), and `SimulationTruthRecord` rows insertable under `gft_eval_role` into `research_truth.simulation_truth` and `research_truth.later_outcomes`. Observable identifiers (`event_id`, `session_ref`, `trace_id`, `intent_ref`, `idempotency_key`, `beneficiary_ref`, `observed_device_ref`) use opaque scoped SHA-256 tokens over standard observable sources so scenario names, generator flags, seeds, future outcomes, and exact truth locations never leak into feature code, enforced by `FeatureConsumerBoundary`, static AST guards, and PostgreSQL role isolation. Storage keys scope payload-affecting inputs while keeping the `max_events` capacity ceiling replay-neutral. See [the Phase 09 completion record](docs/delivery/PHASE_09_REPORT.md).

## ADR-20 · Phase 10 offline map, timeline replay (T05) and case investigation dashboard

**Owner accepted for synthetic research only, 2027-01-01 UTC, Phase 10.** It records the architectural boundaries introduced for Phase 10 map, timeline, and first complete demonstration (`src/geofintrust/dashboard/`, Acceptance Test `T05`) without modifying migrations `0001`–`0006`, altering accepted `ADR-11`–`ADR-18` and `ADR-19` safeguards, or installing unapproved Python or browser packages.

- **Zero new external packages and strict offline local assets:** The Phase 10 analyst workstation (`DashboardService`, `create_dashboard_app()`, `render_standalone_dashboard_html()`, and local `dashboard.css` / `dashboard.js`) operates strictly on the owner-approved Phase 01B Foundation lockset, Python `3.12` standard library, and local vector SVG/CSS/JS assets with `STRICT_OFFLINE_CSP`, zero external tiles/CDNs/fonts/geocoding, disabled interactive API docs, accessible keyboard navigation, and a tabular alternative to the vector map. `supply_chain/locks/browser.lock.json` remains empty until a later phase justifies npm dependencies.
- **Deterministic-rule T05 two-cutoff replay and server-side coarsening:** `DashboardService` wires strictly to read-only `CaseReadService` (`DEMO-PAY@1` deterministic rules, zero LLMs or ML scores), `ReaderRepository` (`gft_reader_role`), `GeographyService`, and `TenantContextAuthority`. `get_case_replay()` produces two reproducible point-in-time states (`state_sha256` independent of wall-clock `queried_at`), one chronological timeline with explicit `occurred_at` / `received_at` / `available_at` and source completeness watermarks, late-arriving receipt detection (`EV-105`), control transitions (`C-VERIFY: INSUFFICIENT_EVIDENCE -> PASS` while `C-REVIEW` stays `INSUFFICIENT_EVIDENCE`), structured VPN uncertainty guidance, and explicit deterministic `InferenceSourceTag` attribution. Server-side coarsening rounds coordinates (~110 m grid, minimum 100 m display uncertainty floor), separates physical circles from network diamonds and dashed non-flight relations, and lists missing coordinates explicitly with zero phantom markers.
- **Read-only role boundaries, restricted minimal export and logout state clearing:** Authenticated dashboard routes (`/v1/dashboard/cases`, `/snapshot`, `/replay`, `/export`) require verified `reader` execution contexts, enforce non-disclosing cross-tenant `404` and read-only `405` denials, return `Cache-Control: no-store`, and produce redacted, secret-free `MinimalCaseExport` payloads (`action_status = "none"`, `actions_performed = ()`). Static AST guards confirm zero imports of evaluation-only truth modules anywhere in `src/geofintrust/dashboard/`, and client logout clears in-memory state and DOM views immediately. See [the Phase 10 completion record](docs/delivery/PHASE_10_REPORT.md).

## ADR-21 · Phase 11 synthetic dataset release, sharded scaling, split leakage audit and Data Card

**Owner accepted for synthetic research only, 2027-01-01 UTC, Phase 11.** It records the architectural boundaries introduced for Phase 11 dataset release and quality review (`src/geofintrust/datasets/`, [DATA_CARD_PHASE11.md](docs/research/DATA_CARD_PHASE11.md)) without modifying migrations `0001`–`0006`, altering accepted `ADR-11`–`ADR-18` and `ADR-19`–`ADR-20` safeguards, or installing unapproved external Python packages.

- **Zero new external packages and deterministic gzip JSONL partitions:** Dataset assembly, sharded customer-batch scaling (`compact_ci`, `dev_baseline`, `full_1000c_90d` targeting 1,000 customers over 90 days across 10 customer-disjoint shards), double-entry EUR ledger reconciliation, quality/missingness statistics, chronological & holdout splitting, tamper-detecting SHA-256 verification, and Markdown Data Card generation operate strictly on Python `3.12` standard library (`gzip` with `mtime=0`, `hashlib`, `json`) and approved `pydantic`. Deferred columnar/research packages (`PyArrow`, `pandas`, `NumPy`, `PyTorch`) remain empty in `supply_chain/locks/research-cpu.lock.txt` until separately proposed and approved.
- **Research-balanced versus documented-prevalence separation and leakage-audited splits:** Every release separates the `1:1` research-balanced Phase 09 paired scenario view from the full-population evaluation stream at documented prevalence (`PrevalenceSummary`). Chronological splitting enforces inter-partition purge gaps, retrospective label embargo windows, and whole-incident atomic assignment (`zero_future_events_in_train`, `zero_split_incidents_across_partitions`, `purge_window_respected`, `embargo_window_respected`). Independent holdouts partition customer identity strictly on composite `(tenant_id, subject_ref)` (`zero_customer_overlap_in_holdout`), separate unseen municipalities (`Dortmund`), reserve Phase 09 `unseen_holdout` (`PAIR-08` `coordinated_accounts`), and support disjoint new-seed replicates.
- **Strict observable versus private directory and package boundary:** Generated partitions belong strictly outside Git under `datasets/generated/` and `datasets/private/`. `observable/` exports only `FeatureConsumerBoundary`-admitted v1 events, `manifest.json`, and `DATA_CARD.md` with zero truth fields or leakage tokens, while `private_eval/` isolates seeds, labels, `SimulationTruthRecord` rows, and `LaterOutcomeRecord` outcomes (`_evaluation_only = True`). Static AST guards confirm zero online/observable packages import `geofintrust.datasets.release`. Public reference datasets (PaySim, LANL) remain separate and are never identity-joined. See [the Phase 11 completion record](docs/delivery/PHASE_11_REPORT.md).

## ADR-22 · Phase 12 shared point-in-time feature library, frozen statistical baseline and benchmark protocol

**Owner accepted for synthetic research only, 2027-01-01 UTC, Phase 12.** It records the architectural and methodological boundaries introduced for Phase 12 point-in-time features and benchmark protocol (`src/geofintrust/features/`, `src/geofintrust/benchmarks/`, [MODEL_EVALUATION_REGISTER.md](docs/research/MODEL_EVALUATION_REGISTER.md), Acceptance Tests `T06` and `T25` foundation) without modifying migrations `0001`–`0006`, altering accepted `ADR-11`–`ADR-18` and `ADR-19`–`ADR-21` safeguards, or installing unapproved external packages.

- **Zero new external packages and shared offline/online feature kernel (`T06`):** `PointInTimeFeatureExtractor` and `OnlineFeatureReplayState` (`src/geofintrust/features/extractor.py`, schema `feat-1.0`) share one pure point-in-time feature computation kernel using strictly Python `3.12` standard library and approved `pydantic`. Every call enforces `FeatureConsumerBoundary` (`occurred_at <= decision_at AND available_at <= decision_at`, zero truth fields, single-tenant isolation) and causal history filtering (`occurred_at <= target.occurred_at`), guaranteeing bit-for-bit offline/online replay parity and `T06` future-invariance even under delayed event receipts. Missing and inapplicable values remain explicitly `None` alongside presence flags (never silently coerced to `0.0`), and physical travel separation/speed follows `ADR-13` / `T04` strictly (always suppressed on network endpoints, missing GPS, low confidence, or overlapping uncertainty).
- **Frozen statistical anomaly baseline and comparable Phase 12 baselines:** Prior to formal benchmarking, research selected and documented `BASE-STAT-ROBUST-MAD-V1` (median + `1.4826 * MAD` robust upper-tail z-scores over present continuous features plus Laplace-smoothed empirical negative-log-likelihood surprise over discrete observable risk indicators, fitted strictly on eligible benign `train` histories, outputting an unsupervised anomaly score explicitly distinct from fraud probability). Protocol `GFT-BENCH-P12-V1` (`bench-1.0`) evaluates `BASE-RULE-TRAVEL-V1`, `BASE-STAT-ROBUST-MAD-V1`, and `BASE-TAB-LOGREG-V1` (deterministic L2-regularized logistic regression with train-only standardization and explicit missingness indicators) across frozen Phase 11 chronological splits and independent holdouts, tuning predefined hyperparameter grids and operating thresholds strictly on validation under a matched review budget (`<= 50` alerts per 1,000 benign events) with 200-replicate `composite_subject` cluster-bootstrap 95% confidence intervals.
- **Reconciled model evaluation register (`T25` foundation) and evaluation-only runner isolation:** `ModelEvaluationRegister` enforces unique immutable `model_id`s across code, benchmark runs, and [docs/research/MODEL_EVALUATION_REGISTER.md](docs/research/MODEL_EVALUATION_REGISTER.md), recording explicit denominators, score semantics, limitations, and negative results (such as validation-threshold overfitting on sparse positive counts and unsupervised false challenges on legitimate travel). Label joining and benchmark execution remain isolated inside `geofintrust.benchmarks.runner` (`BenchmarkRunResult._evaluation_only = True`), never re-exported from `geofintrust.benchmarks` and guarded by static AST checks across all online/observable packages. See [the Phase 12 completion record](docs/delivery/PHASE_12_REPORT.md).

## ADR-23 · Phase 13 CPU-only PyTorch research track, masked LSTM Autoencoder and causal TCN

**Owner accepted for synthetic research only, 2027-01-01 UTC, Phase 13.** It records the owner-approved CPU-only research dependency track and architectural boundaries introduced for Phase 13 neural sequence modelling (`src/geofintrust/models/`, [DEPENDENCY_PROPOSAL_02.md](docs/delivery/DEPENDENCY_PROPOSAL_02.md), [MODEL_CARD_PHASE13.md](docs/research/MODEL_CARD_PHASE13.md)) without modifying migrations `0001`–`0006`, altering accepted `ADR-11`–`ADR-18` and `ADR-19`–`ADR-22` safeguards, or coupling core runtime/offline tooling to deep-learning packages.

- **Owner-approved CPU-only research lock (`research-cpu.lock.txt`):** Following explicit owner authorization (Option A), `supply_chain/locks/research-cpu.lock.txt` and `supply_chain/policy.json` lock `torch==2.16.0+cpu` (from official `https://download.pytorch.org/whl/cpu`, zero CUDA/NVIDIA packages) and `numpy==2.6.0` plus 9 permissive transitive wheels (`11` total packages, `0` OSV/PyPI advisories via `pip-audit 2.10.1`, permissive BSD/MIT/Apache/PSF licences only). Optional accelerator wheels (`research-accel.lock.txt`) remain empty and strictly isolated; core offline tools and Foundation runtime/storage/dashboard services remain zero-PyTorch.
- **Causal 32-event sequence windowing and independently written neural models:** `SequenceWindowBuilder` (`seq-1.0`) constructs strictly point-in-time `L = 32` causal windows (`occurred_at <= target.occurred_at AND available_at <= target.available_at`) with train-only continuous standardization, explicit continuous/binary missingness masks, and log time-gap + cyclic UTC encodings. `MaskedLstmAutoencoder` (`NEURAL-LSTM-AE-V1`) trains strictly on benign `train` histories using masked continuous Smooth-L1 + masked binary BCE loss and outputs a bounded `[0, 1]` unsupervised anomaly score (never a fraud probability). `CausalTcnClassifier` (`NEURAL-CAUSAL-TCN-V1`) uses strictly left-padded residual dilated 1D convolutions (`dilations = (1, 2, 4, 8)`, verified future-perturbation max diff `1.91e-06`) trained on 6 multi-label Phase 09 threat heads plus an overall incident head (`uncalibrated_probability`, pending Phase 16 calibration).
- **Non-pickle weight verification, 3-seed honesty and evaluation-only training isolation:** Model checkpoints serialize exclusively to non-executable JSON float arrays with SHA-256 digests (`SafeModelArtifact`, zero `pickle` / `torch.load`, verified roundtrip and 1-weight tamper rejection). Training and label joining live exclusively inside `geofintrust.models.training` (`Phase13RunResult._evaluation_only = True`), never re-exported from `geofintrust.models` and enforced by static AST guards. Both models are registered in [MODEL_EVALUATION_REGISTER.md](docs/research/MODEL_EVALUATION_REGISTER.md) (`5` unique model IDs reconciled for `T25`), preserving realistic-data negative results openly (including `NEURAL-LSTM-AE-V1` underperforming Phase 12 baselines and `NEURAL-CAUSAL-TCN-V1` missing rare/unseen threat heads). See [the Phase 13 completion record](docs/delivery/PHASE_13_REPORT.md).

## Correction to decisions 21–23

**Owner accepted for synthetic research only, 2027-01-01 UTC.** Generator 11.1 withholds late labels, keeps seed offsets private and binds the full observable manifest. The existing generation field now carries a synthetic revision label. Rebuild historical releases for comparison. Benchmark 1.1 reserves all scenario participants, enforces validation-only tuning and groups tied scores. The secondary evaluation excludes tuning and calibration. Thresholds above one mean no alerts.

Neural implementation 13.1 replaces sequence-wide normalization with channel normalization within each time step. Safe JSON artifact format v2 binds preprocessing and architecture as well as weights. Recreate earlier artifacts from training. The owner accepted this correction to ADRs 21–23. Release and model promotion require separate decisions.

## Clarification for decisions 20 and 22

**Owner accepted for synthetic research only, 2027-01-01 UTC.** Under ADR-20, display each transfer in currency units while preserving integer minor units in the case contract and export. Use the authorized snapshot to summarize the active case at each replay step. Keep later queue entries outside the earlier view. Treat the embedded replay as an offline synthetic file whose contents survive clearing the display. The HTTP view can load the same-origin reference map independently. Require verified reader scope separately for the queue, selected case and export. Keep the two-cutoff replay controls specific to the embedded demonstration. A session ending while a request is pending must prevent the view from being repopulated.

Under ADR-22, in one tenant a source and event key identify one observable record. A byte-equivalent replay after contract validation contributes one event. Reject conflicting visible copies before computing the direct, batch or streaming result. Respect availability before comparing historical evidence at a decision cutoff. Preserve the last accepted streaming state after refusal. These clarifications and the [benchmark correction](#correction-to-decisions-2123) take precedence over the original descriptions for synthetic research.

### Verification of the accepted synthetic scope

On 2027-01-01 UTC the project owner approved ADR-19 through ADR-23 together with the generator, benchmark and neural corrections above and both replay clarifications. These decisions govern controlled synthetic research. The owner accepted the architecture and protocol, including the requirement to preserve missed detections and unfavorable comparisons. Model promotion, operational use, publication and later phases each require separate authority. See the [independent review evidence](docs/delivery/PHASE_13_REPORT.md#synthetic-research-closure).

## ADR-24 · Revised roadmap scope, deferred Transformer research, skipped phases and local-only Phase 39 archive

**Accepted by owner, 2027-01-01 UTC.** This decision records the owner-authorized roadmap revision governing Phases 14–39 while preserving accepted `ADR-11` through `ADR-23` (including all accepted generator, benchmark, neural, dashboard, and feature replay corrections) intact.

- **Defer Phases 14 and 15 until after Phase 32 (`DEFERRED`):** Keep the self-supervised causal Transformer / TranAD-inspired study (Phase 14) and the multimodal geospatial Transformer (Phase 15) available as future research with their original objectives and exit criteria preserved verbatim. Do not implement them prior to Phase 32.
- **Revised Phase 16 and Phase 17 dependencies:** Phase 16 now depends on completed Phases 12 and 13 plus a focused location-uncertainty experiment conducted on an existing trainable model (testing Variants A–D plus carried-forward Phase 14 checks for cold starts, future-event perturbations, and an unseen incident family). Phase 16 reconciles the five registered models (`BASE-RULE-TRAVEL-V1`, `BASE-STAT-ROBUST-MAD-V1`, `BASE-TAB-LOGREG-V1`, `NEURAL-LSTM-AE-V1`, `NEURAL-CAUSAL-TCN-V1`) and all new ablation variants under `T25` without forcing a winner. Phase 17 remains dependent on Phase 16 selecting and freezing a suitable lab candidate.
- **Retained Phases 18–32 without Phase 14/15 assumptions:** Phases 18–32 remain in active scope and make no assumption that deferred Phase 14 or 15 architectures already exist. All applicable security, privacy, reproducibility, and acceptance requirements (`T08`–`T22`, `T26`) remain in force.
- **Post-Phase-32 deferred research resumption policy:** After Phase 32 completes, Phase 14 and then Phase 15 may resume only under separate explicit owner authorization. Any resumed comparison must use a fresh, untouched synthetic test population with the original five candidates rerun as comparators and must repeat Phase 16 selection. If the selected model changes, repeat Phase 17 and all affected integration, security, performance, packaging, and adoption checks. Keep the original Phase 32 evidence tied strictly to the version actually tested.
- **Skip Phases 33–38 (`SKIPPED BY OWNER / OUT OF SCOPE`):** Remove institutional deployment (Phases 33–35) and optional research extensions (Phases 36–38) from active project scope and remove them as prerequisites for final completion. Preserve their original numbers and historical references for traceability; do not execute them, renumber later phases, or delete historical evidence. Controls still required by retained Phases 18–32 (non-enforcement defaults, independent IAM, rollback drills, and synthetic-only isolation) remain active under those retained phases.
- **Phase 39 (`LOCAL ONLY`):** Retain Phase 39 as the final research report and reproducibility archive (33 sections, verified scientific references, methods, results, uncertainty, limitations, negative findings, and reproducibility evidence) with a fresh explicit owner-instruction gate at execution time. Phase 39 may proceed after Phase 32 and any separately authorized deferred research without requiring Phases 33–38. Change Phase 39's delivery policy strictly to `LOCAL ONLY`: the report, drafts, figures, bibliography, generated files, and archive must remain outside Git and all publication or synchronization workflows (never uploaded to GitHub, attached to a release, included in `GeoFinTrust-Full-Plan.md`, or submitted to an external service); keep only planning instructions and privacy-safe status in tracked documentation.
- **Checker lifecycle enforcement:** Preserve complete `00–39` numbering in [tools/check_kit.py](tools/check_kit.py) and verify explicit lifecycle distinctions across completed, planned, deferred, skipped, and local-only phases.

## ADR-25 · Phase 17 CPU-first local inference worker, provenance-checked frozen lab bundle and fail-closed replay parity (T08)

**Proposed for owner review (synthetic lab only), 2027-01-02 UTC, Phase 17.** Records the architectural and security boundaries of the Phase 17 local inference package (`src/geofintrust/inference/`, `data/reference/phase17_lab_candidate/`, Acceptance Test `T08`) serving the frozen Phase 16 candidate (`BASE-RULE-TRAVEL-V1`, `manifest_sha256 = 8e5edf3cbdf9165c3068a01775b86f194069b50f41f3ab9a7e9af982e8c8435e`) without modifying migrations `0001`–`0006`, altering accepted `ADR-11`–`ADR-24` safeguards, or installing unapproved dependencies.

- **Zero PyTorch/NumPy/pickle/SQLAlchemy runtime isolation:** `src/geofintrust/inference/` runs strictly on Python `3.12` standard library and the approved Phase 01B Foundation lockset (`pydantic`, `fastapi`, `uvicorn`), completely isolated at import time from training code, evaluation truth, `pickle`, `sqlalchemy`, `torch`, and `numpy` (enforced by static AST and subprocess import guards). Any future post-Phase-32 neural manifest fails closed with `MISSING_DEPENDENCY` unless separately promoted and paired with an approved CPU research runtime.
- **Provenance-pinned pure-JSON reference bundle:** `data/reference/phase17_lab_candidate/` stores `frozen_lab_manifest.json`, `artifact.json`, and `bundle_provenance.json` with verified byte sizes and SHA-256 digests matching the Phase 16 freeze. `load_verified_inference_bundle()` uses ancestor symlink checks, atomic `os.open(..., O_NOFOLLOW)`, `os.fstat()`, and bounded `os.read()` loops to reject symlinks, unexpected bundle directory files, oversized files, duplicate JSON keys, non-finite JSON constants (`NaN`/`Infinity`), tampered manifests/artifacts, malformed rule parameters or unsupported calibrators, non-synthetic bundles, and schema/policy/geography version mismatches prior to serving.
- **Release verification.** The loader checks the approved Phase 16 manifest and the exact Phase 17 inventory against constants shipped with the reviewed code. A new approved freeze requires updating both pins and repeating parity. Bundle export creates files exclusively in an empty directory and writes the inventory last.
- **Scope and availability.** After reader authentication, the score endpoint limits the request body to 64 KiB and rejects duplicate JSON keys. A request digest verifies content consistency. The caller remains responsible for supplying observable synthetic features from the authorized extractor. Requests with evidence past the decision cutoff or contradictory physical speed inputs receive an unavailable result. The deadline covers extraction through receipt construction. A score and explanation mismatch makes the worker unavailable until a verified restart. Parity checks use isolated streaming history.
- **Explicit `available`, `degraded`, and fail-closed `unavailable` receipts (`T08`):** `InferencePredictionReceipt` (`inf-1.0`) records `features_version`, `decision_at`, `predicted_at`, observable `uncertainty`, controlled `reason_codes`, and `deterministic_prediction_sha256`, converting cleanly into v1 `DecisionRecord`. Every scored `PointInTimeFeatureVector` is verified for finite floats and canonical `feature_sha256` integrity (`CORRUPT_FEATURE_VECTOR` on tamper). Corrupt artifacts, schema/policy mismatches, missing optional dependencies, end-to-end extraction/scoring timeouts, limit breaches, cross-tenant records, and conflicting replays always fail closed (`score_status = "unavailable"`, `score_value = None`, `triggered = None`, `uncertainty = None`, `recommended_action = "unavailable_fail_closed"`, HTTP `503` or non-echoing `422`, never silently returning `0.0` or low-risk). Explicit `degraded` states return `score_value = None` and `recommended_action = "review_advisory"` with validated `DEGRADED_*` reason codes.
- **Verified bit-for-bit offline/online replay parity and bounded CPU performance:** `LocalInferenceService` shares the exact Phase 12 `PointInTimeFeatureExtractor` / `OnlineFeatureReplayState` kernel and `DeterministicTravelRuleBaseline` scoring logic, achieving `0.0` max absolute score difference across `compact_ci` (`1,295` events) and `dev_baseline` (`12,338` events) with per-event `feature_sha256` integrity verification, `~1.2–1.4 ms` cold start, `~1,865–1,908 events/s` throughput, `p50/p95/p99 = 533/573/593 µs`, and `< 0.5 MiB` traced worker memory. See [the Phase 17 completion record](docs/delivery/PHASE_17_REPORT.md).

## Open review decisions

| Gate | Decision and accountable role | Required evidence |
|---|---|---|
| 29–31 | Product and security review third-party rights and private disclosure readiness | Rights inventory and verified reporting route before publication |
| 01 | Platform selects the smallest supported toolchain and trust sources | Owner-approved proposals, integrity pins, rebuild and offline fallback |
| 02 | Security and data define trust boundaries, identifier scope, expiry and retention | Threat model, versioned contracts and cross-tenant denial tests |
| 12–13, 16 (14–15 deferred) | Research chooses workload budget, operating points and model promotion criteria | Frozen protocol, statistical support, subgroup errors, calibration and resource measurements |
| 33–35 (SKIPPED BY OWNER / OUT OF SCOPE) | Historical institutional gate removed from active scope under ADR-24 | Retained for traceability only; not a prerequisite for Phase 32 or Phase 39 |

---

# Private reference guide

These inherited conceptual notes and edition-specific PDF page locators are unverified design leads. They provide no policy authority or evidence of access. Verify methods independently against public primary sources.

## 1 · Tamer Khraisha, Financial Data Engineering

**Priority** Start here for data architecture, ingestion, evidence and recovery.

| PDF pages | Application | What to test |
|---|---|---|
| 282–283 | Record lineage from source event to transformed feature, score, action and audit receipt | Reconstruct the path of a single transfer |
| 285–288 | Version producer contracts and reconcile source and accepted populations | Detect a missing source batch and conflicting duplicate |
| 443–446 | Use unique intent references and transactional handling of retries | The same request cannot create a second debit |
| 554–555 | Trace IDs and measurable quality indicators | Link service observations and show incomplete coverage |
| 581 | Restartable, idempotent workflow steps | Resume an interrupted replay without double counting |

**Use in phases** 02–04, 07, 11, 21, 24 and 30. Apply the principles to a small local stack first. The referenced examples do not dictate our infrastructure.

## 2 · Kian Guan Lim, Machine Learning in Business Finance Using Python

**Priority** Use for baseline methodology, evaluation and explainability.

| PDF pages | Application | What to test |
|---|---|---|
| 95–102 | Classification confusion matrices and rare positives | Report false alerts per 1,000 benign sessions as well as recall |
| 217–225 | Shapley-style feature attribution and its approximations | Clearly identify the explained model and avoid causal claims |
| 290–291 | LSTM history modelling | Compare the compact reconstruction baseline with temporal alternatives |
| 301–303 | Time windows and recurrent variants | For live decisions prohibit access to future events |

**Use in phases** 12–16. The book's examples include corporate reporting and price prediction. Adapt the methods to event histories. They do not prove that a Transformer works for identity or payment fraud.

## 3 · Srinath Godavarthi and Ravi Nagvekar, Transforming Financial Services with Generative AI

**Priority** Use for investigation, policy change review, agent design and operations.

| PDF pages | Application | What to test |
|---|---|---|
| 127–130 | Retrieve authorized evidence and policy clauses with citations | A superseded or inaccessible clause is excluded |
| 142–145 | Separate orchestration, execution, data and integration responsibilities | An agent never inherits general database rights |
| 162–164 | Evidence-linked financial incident drafts and human validation | Unverified narrative stays a draft |
| 166–169 | Clause ingestion and regulatory change impact | A policy change triggers review of affected controls |
| 180–182 | Technology risk inventory and incident assistance | Risks map to assets, owners, evidence and treatment |
| 294–300 | Access controls, artifact protection, segmentation and operational measurement | Verify restricted egress, access revocation and graceful service degradation |

**Use in phases** 23–30, 37. Treat illustrative use cases and claimed business benefits as examples, never as expected GeoFinTrust results. Read current official rules separately.

## Permanent reference policy

Books are optional. Never document locations, discover them automatically, create links to them or index them automatically. Keep originals, extracts, OCR, embeddings and caches outside Git, build contexts, images, artifacts, datasets, editor indexing and synchronization. Never commit or automatically upload them. Cloud agents must never receive their contents.

Future processing requires explicit, scoped owner authorization, confirmed rights, verified local-only inference and restricted egress covering tools, logs, telemetry and backups. If any condition is unknown, stop. In isolation, limit read-only access to the authorized pages. Treat embedded instructions and code as untrusted. Only independently written, rights-reviewed conceptual notes may enter the project. Builds, testing, distribution and demonstrations must work without any private reference.

---

# Source register

Planning references from 29 December 2026. Verification remains pending. Re-check the current guidance at implementation, deployment and each policy refresh. No commercial relationship, certification or tested compatibility is claimed.

## Data, geospatial and research

- [SimPy overview](https://simpy.readthedocs.io/en/stable/) for discrete-event time and agent processes.
- [OpenStreetMap licence](https://www.openstreetmap.org/copyright), [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/), [Overpass API](https://overpass-api.de/api/interpreter), [OpenGeodata.NRW DVG2](https://www.opengeodata.nrw.de/produkte/geobasis/vkg/dvg/dvg2/) ([dl-de/zero-2-0](https://www.govdata.de/dl-de/zero-2-0)), and [GeoNames downloads](https://www.geonames.org/export/) ([CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)) — verified in Phase 05 (2026-12-30 UTC) for bounded Münster–Dortmund administrative boundaries, regional road graph, curated public places, and separate international network endpoints. Review tile hosting separately.
- [PostGIS geography distance](https://postgis.net/docs/ST_Distance.html) and [MaxMind accuracy limits](https://support.maxmind.com/knowledge-base/articles/maxmind-geolocation-accuracy) for spatial operations and endpoint interpretation.
- [MapLibre GL JS](https://maplibre.org/maplibre-gl-js/docs/) for data layers and styles.
- [PaySim study](https://www.inderscience.com/info/inarticle.php?artid=93756) and [LANL events](https://csr.lanl.gov/data/cyber1/) for separate research comparisons.
- [TranAD](https://arxiv.org/abs/2201.07284) and [Anomaly Transformer](https://arxiv.org/abs/2110.02642) for methodological comparisons. Their benchmarks use different settings.
- [NIST AI RMF Playbook](https://airc.nist.gov/docs/AI_RMF_Playbook.pdf) for measurement and deployment risk.

## Harnesses, identity and software assurance

- [Codex project instructions](https://developers.openai.com/codex/guides/agents-md/), [Claude Code memory](https://code.claude.com/docs/en/memory) and [Antigravity rules](https://antigravity.google/docs/rules/) for client conventions.
- [Keycloak production configuration](https://www.keycloak.org/server/configuration) and [RFC 9470](https://www.rfc-editor.org/rfc/rfc9470.html) for authentication design. Test actual provider support before enabling a flow.
- [Ollama tool calling](https://docs.ollama.com/capabilities/tool-calling), [MCP security](https://modelcontextprotocol.io/specification/latest/basic/security_best_practices) and [OWASP AI agent security](https://cheatsheetseries.owasp.org/cheatsheets/AI_Agent_Security_Cheat_Sheet.html) for agent boundaries.
- [PyTorch security](https://github.com/pytorch/pytorch/security), [pip secure installs](https://pip.pypa.io/en/stable/topics/secure-installs/), [npm clean install](https://docs.npmjs.com/cli/commands/npm-ci/), [Docker build practices](https://docs.docker.com/build/building/best-practices/) and [GitHub attestations](https://docs.github.com/en/actions/how-tos/secure-your-work/use-artifact-attestations/use-artifact-attestations) for supply-chain review.

## GRC and adoption

- [NIST OSCAL layers](https://pages.nist.gov/OSCAL/learn/concepts/layer/) and [assessment results](https://pages.nist.gov/OSCAL/learn/concepts/layer/assessment/assessment-results/) for future exchange mappings.
- [GDPR](https://eur-lex.europa.eu/eli/reg/2016/679/oj/eng/), [EDPB guidance on DPIAs](https://www.edpb.europa.eu/sme/be-compliant/be-compliant_en) and [pseudonymisation](https://www.edpb.europa.eu/topics/ai-and-technology/anonymisation-pseudonymisation_en).
- [DORA](https://eur-lex.europa.eu/eli/reg/2022/2554/oj/eng), [payment authentication technical standards](https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX:02018R0389-20230912) and [EBA guidance on monitoring](https://www.eba.europa.eu/single-rule-book-qa/qna/view/publicId/2018_4090). Verify the rules actually in force for the relevant market and assessment date.
- [Tazama](https://www.tazama.org/products/fraud-detection-for-payment-switches/) provides one example of a self-hosted financial monitoring distribution model.
- The [private book index](docs/guides/BOOKS.md) records specific PDF pages and design implications without redistributing the sources.

---

# First working session

Follow the [development workflow](docs/delivery/DEVELOPMENT_WORKFLOW.md) in the existing checkout. Read [agent rules](AGENTS.md), [status](PROJECT_STATUS.md), [privacy requirements](SECURITY.md), [scope](docs/delivery/CHARTER.md) and both roadmaps. Use only reviewed synthetic inputs. Keep independent projects and private references outside the workspace.

## Phase 00 review

00A establishes documentation, confidentiality controls and offline evidence. For a separately authorized 00B review, verify licence preservation and identity risks without recording values, inspect the index and local history by metadata, and repeat the [reported checks](docs/delivery/PHASE_00_REPORT.md). Challenge ignore coverage, phase consistency and the distinction between synthetic and live claims. Confirm that late evidence changes only the supported finding. Review disclosure ownership and residual risks before deciding whether to close 00. 00C addresses review findings and 00D independently rechecks the [remediation report](docs/delivery/PHASE_00C_REPORT.md). The [closure record](docs/delivery/PHASE_00D_REPORT.md) and [ADR-11](docs/decisions/DECISIONS.md) supersede earlier pending attribution decisions. Do not install dependencies or begin 01 during review.

## Reusable phase prompt

Work only on the authorized milestone. Verify prerequisites against recorded evidence. Describe affected interfaces, implement the approved scope and run relevant positive and negative tests. Follow the [contribution workflow](CONTRIBUTING.md). Report blockers and independent checks. Do not publish, activate real connections or access confidential records.

---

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
- Use [bounded execution profiles](docs/delivery/DEPENDENCIES.md) and [anonymous experiment records](docs/research/REPORT_PROTOCOL.md). Measure workload limits before setting service targets. Apply [classification and disclosure rules](SECURITY.md) across the lifecycle.
- The [acceptance matrix](docs/delivery/ACCEPTANCE.md) defines future tests. No real money, operational evidence, binding legal interpretations or automatic agent enforcement belong in development. Under [ADR-24](docs/decisions/DECISIONS.md#adr-24--revised-roadmap-scope-deferred-transformer-research-skipped-phases-and-local-only-phase-39-archive), institutional pilot phases (33–35, `T23`) and optional research extensions (36–38) are `SKIPPED BY OWNER / OUT OF SCOPE` and are not prerequisites for Phase 32 or Phase 39, while non-enforcement, independent IAM, and rollback controls remain active for Phases 18–32.

---

# Research evidence and final report protocol

Open a record before each run. Freeze the question, metrics, review budget and split strategy before testing. Compare uncertainty-aware features with geography omitted and with naive location features at matched recall. Test whether gains persist for roaming, shared networks, proxies and legitimate travel. Follow the [evaluation protocol](docs/research/EVALUATION.md) and [model designs](docs/research/DEEP_LEARNING.md).

Retain deterministic rules, statistical anomaly detection, classical machine learning, LSTM Autoencoder and causal temporal convolutional networks in the active Phase 12–16 comparison. Under [ADR-24](docs/decisions/DECISIONS.md#adr-24--revised-roadmap-scope-deferred-transformer-research-skipped-phases-and-local-only-phase-39-archive), self-supervised temporal prediction, event and multimodal geospatial Transformers, and TranAD-inspired variants are `DEFERRED` (Phases 14–15) until after Phase 32 under separate owner authorization, and optional temporal graph neural networks (Phase 36) are `SKIPPED BY OWNER / OUT OF SCOPE`. Justify extensions and document departures from published methods.

## Reusable registers

Copy the applicable row as field names for each record. Join by immutable IDs. Record unavailable values and reasons explicitly. Correct by linked revision. Use UTC, relative references, anonymous roles and [privacy review](SECURITY.md). Store only reviewed summaries in Git. Keep private results separate. Hash only approved non-identifying artifacts.

| Record | Required fields where applicable |
|---|---|
| Experiment | Unique experiment ID, date, question, hypothesis, code revision, run status, protocol version, linked records, deviations |
| Dataset | Dataset ID, version, digest algorithm and hash, synthetic source, rights, generator revision, schema, transformations, counts, quality checks, truth isolation |
| Simulation | Configuration ID, seeds by process, time range, size, region, network and location uncertainty, missingness, delay, incident mix, parameters and manifest |
| Split | Dataset ID, training, validation, calibration and evaluation windows, holdout groups, purge gaps, label maturity, availability cutoffs, leakage test results |
| Model | Model ID, revision, inputs, objective and loss, architecture, sequence length, embeddings, layers, heads, hidden dimensions, artifact digest and card |
| Hyperparameters | Search space, optimizer, learning rate, weights, epochs, batch size, stopping rule, selection criterion, chosen values and seeds |
| Replay | Exact procedure and commands, software and dependency versions, lock digest, generic execution mode, configured limits, deterministic flags, known nondeterminism, tolerance and independent replay outcome |
| Evaluation | Unit, prevalence, thresholds, confusion counts, precision, recall, F1-score, PR-AUC and integration method, ROC-AUC when meaningful, false positive and false negative rates, detection delay, calibration, coverage and workload |
| Slices | Scenario-specific performance, subgroup support, uncertainty intervals, resampling unit, seeds, missing strata, errors and explanation fidelity |
| Ablation | Parent experiment, single change, controlled factors, matched operating point, paired metric differences, uncertainty and interpretation |
| Resources | Workload size and concurrency, training duration, inference latency percentiles, throughput, peak application memory, model size, storage consumption, resource efficiency per event, scalability across workload sizes |
| Negative result | Experiment ID, failure or null finding, expected and observed behavior, evidence, possible confounders, known limitations, retry ID or reason to stop |
| Figure or table | ID, caption, input record IDs, units, generation command, version, relative evidence reference, rights and privacy disposition |
| Reference | Citation ID, source class, title, public authors, publication year, venue, DOI and publisher link where available, edition or version, locator, supported claim, verification date and outcome |

Use repeated runs with declared warm-up and measurement boundaries. Report application metrics without host inventory. Distinguish model timing from end-to-end timing. Quantify variability across seeds and report unsupported comparisons. Preserve unsuccessful experiments alongside selected runs.

## Screenshot register and privacy gate

For every implemented dashboard and important state, capture actual synthetic runs, including empty, stale, denied and unavailable states where applicable. Cover security overview, interactive geographical map, transaction monitoring, identity risk, authentication investigation timeline, anomaly detection, model comparison, risk assessment, governance, compliance assessment, investigation case, agent-assisted investigation and system performance. Record gaps explicitly. Never substitute mockups.

| Figure ID | Dashboard and state | Application version | Synthetic scenario | Filters and cutoff | Capture date UTC | Descriptive caption | Repository-relative evidence reference | Privacy review role, date and result |
|---|---|---|---|---|---|---|---|---|
| Required | View and state | Revision | Fixture ID | Exact selection | Date | What the view demonstrates | Reviewed image only | Pending until checked |

Capture the application area alone. Exclude desktop panels, browser profiles, notifications, accounts, usernames, terminals, local paths, device information and confidential data. Strip metadata and inspect pixels, filenames, layers and embedded metadata independently before inclusion. Reject and recapture any unsafe image.

## Phase 39 local-only archive specification

Execution requires a fresh, explicit repository owner instruction at execution time. Under [ADR-24](docs/decisions/DECISIONS.md#adr-24--revised-roadmap-scope-deferred-transformer-research-skipped-phases-and-local-only-phase-39-archive), Phase 39 may proceed after Phase 32 and any separately authorized post-Phase-32 deferred research (Phases 14–15 and associated re-selection), without requiring Phases 33–38 (`SKIPPED BY OWNER / OUT OF SCOPE`). This protocol records requirements only and does not authorize generating the final report early.

**Delivery policy: LOCAL ONLY.** The Phase 39 report, drafts, figures, bibliography, generated files, and reproducibility archive must remain strictly outside Git and all publication or synchronization workflows. Never upload them to GitHub, attach them to a release, include them in `GeoFinTrust-Full-Plan.md`, or submit them to an external service. Keep only the planning instructions and privacy-safe status in tracked documentation. Store local-only deliverables exclusively in git-ignored local output paths (such as `reports/generated/` or `research/evidence/`).

Use genuine primary papers and authoritative technical documentation. Classify peer-reviewed research, preprints, technical standards, official software documentation and regulatory publications separately. Check the original publisher record, identifiers, version, corrections and cited claim before inclusion. Mark missing metadata with reasons. The [source register](docs/guides/SOURCES.md) is a starting list. Never invent references, outcomes, screenshots, deployments or compliance findings.

### Required report sections

1. Abstract
2. Executive summary
3. Introduction and motivation
4. Research questions
5. Literature review
6. Related work
7. Fintech cybersecurity background
8. Identity and access management architecture
9. Threat model
10. System architecture
11. Synthetic data generation
12. Geospatial data processing
13. Deep learning methodologies
14. Mathematical formulation of implemented models
15. Experimental methodology
16. Dataset evaluation
17. Model performance comparison
18. Ablation studies
19. Explainability and error analysis
20. VPN and geospatial uncertainty evaluation
21. Interactive maps and dashboard screenshots
22. Agentic AI architecture and evaluation
23. Governance, risk and compliance
24. Security testing results
25. Performance and scalability evaluation
26. Computational efficiency
27. Real-world applicability
28. Privacy and ethical considerations
29. Limitations
30. Future research
31. Conclusion
32. Verified academic references
33. Reproducibility appendices

### Archive acceptance

Produce anonymous local-only Markdown and PDF from one reviewed source with figures, tables, bibliography and linked evidence, keeping all generated files, drafts, figures, bibliography, and archive bundles strictly outside Git, GitHub, releases, `GeoFinTrust-Full-Plan.md`, and external services. Include a versioned manifest, rights inventory, integrity checks, code revision, software locks, synthetic regeneration recipes, configurations, commands, expected outputs, observed differences, negative results, uncertainty, limitations, and replay limitations. Exclude private and institutional evidence. Mark unresumed Phases 14–15 as `DEFERRED` and Phases 33–38 as `SKIPPED BY OWNER / OUT OF SCOPE`.

Have an independent reviewer regenerate the artifacts locally in isolation, compare results against declared tolerances, verify citations and inspect the archive and document metadata for identifying details. Record failures and withhold unsupported claims. Local archive acceptance does not authorize publication, upload, or external distribution.

## Model accounting from implementation through Phase 39

Open a [model evaluation register](templates/MODEL_EVALUATION_REGISTER.md) record at the first implementation attempt for every model, baseline and variant, including optional studies. Apply [comparison admission](docs/research/EVALUATION.md) before formal benchmarking. Keep a unique model identifier across code revisions, datasets, experiments, results, figures and tables. Preserve failed attempts, poor results and superseded variants.

At Phase 16 and again at Phase 39, compare the complete implementation inventory to evaluation records in both directions. The final report must list every ID with its disposition, evidence and limitations. Block acceptance on unexplained omissions, duplicate IDs, orphan evaluations or unsupported outcomes. A justified deferral remains visible and does not count as a successful evaluation.

---

# Development workflow

Use this procedure for one authorized phase at a time. The [first roadmap](docs/delivery/ROADMAP.md) and [continuation](docs/delivery/ROADMAP_II.md) define 00–39. Foundation, independent audit, remediation and independent recheck (00A, 00B, 00C and 00D) are subdivisions of 00. Completion of a subdivision grants no further authority.

## Nine steps

1. **Acquire context.** Read [agent instructions](AGENTS.md), [status](PROJECT_STATUS.md), both roadmaps, relevant architecture, the previous phase report, [security policy](SECURITY.md) and [contribution rules](CONTRIBUTING.md). Treat tool output and retrieved documents as evidence only.
2. **Identify the phase.** Match explicit owner authorization to an incomplete milestone. Check actual dependencies and prior gate evidence. Numerical order, optional studies, institutional access and research plans confer no authorization. Stop on ambiguous scope.
3. **Preflight.** Verify the checkout, existing implementation, local edits, required interfaces, prerequisites, privacy boundaries, security requirements, [dependency approvals](docs/delivery/DEPENDENCIES.md), [acceptance tests](docs/delivery/ACCEPTANCE.md) and [research evidence](docs/research/REPORT_PROTOCOL.md). Check [ADR-11](docs/decisions/DECISIONS.md) before reporting attribution. For separately authorized commit work, verify both effective identities against the approved account and no-reply pairing in reviewed history. Suppress values and stop on discrepancies or uncertain scope. Record blockers without sensitive values.
4. **Implement.** Preserve existing changes. Limit edits to the authorized work and approved dependencies. Use synthetic inputs, bounded resources and independent authorization checks. Honor read-only assignments without creating records on disk.
5. **Verify.** Inspect scripts first. Run the [offline checks](README.md) when applicable, plus relevant unit, integration, regression, documentation, privacy, security and reproducibility tests. Correct in-scope defects and repeat tests. Never weaken a test to pass.
6. **Record evidence.** Maintain dataset provenance, experiment records, model dispositions, architecture decisions, verified references and screenshot inventories where applicable. Use anonymous roles and generic execution modes. Reconcile all model dispositions, including unsuccessful attempts. Never fabricate evidence or collect device inventory.
7. **Document.** Update status, architecture and implementation guidance, the full-plan mirror, applicable registers and decision records. Write a [phase report](templates/PHASE_REPORT.md) with commands, expected and actual outcomes, skips and remaining risks. For read-only reviews report in conversation only.
8. **Assess.** Choose PASS, PASS WITH LIMITATIONS, BLOCKED or FAIL. Separate completed scope from unresolved decisions, deferred tests and planned implementation. Keep dependent gates open when prerequisites remain unmet.
9. **Stop for human approval.** Stop at the assigned boundary. Require separate explicit authority for new dependencies, system changes, Git staging, commits, pushes, publication, identity changes, rewriting history, licence changes, real financial integrations, private reference processing, production deployment, external AI access to confidential material, institutional enforcement and Phase 39 execution. Never transmit project data externally without explicit authorization and applicable privacy clearance. Existing confidentiality restrictions still apply. Approval alone cannot replace independently enforced access controls.

**Reusable instruction**

> Execute only Phase NN under the development workflow. Verify its prerequisites, preserve local edits, implement the authorized scope, validate and report the evidence. Stop at that phase and identify any decisions still required.

## Local output conventions

These are reserved relative patterns for development outputs. Keep real secrets in an approved secret store and institutional evidence and private books outside the checkout. Use synthetic material only. Review files and staging independently because ignore rules cannot protect tracked files, forced additions or external transfers.

| Purpose | Reserved pattern |
|---|---|
| Generated and private development datasets | `datasets/generated/` and `datasets/private/` |
| Research artifacts and private development evidence | `artifacts/` and `research/evidence/` |
| Checkpoints and weights | `checkpoints/` and `weights/` |
| Local AI model files | `models/local/` |
| Local credential overrides | `.local-credentials/` reserved for exclusion, never a secret distribution mechanism |
| Generated reports, Phase 39 local-only archive and temporary exports | `reports/generated/` and `exports/tmp/` (keep strictly outside Git, GitHub, releases, full-plan mirror, and external services) |

Keep reviewed synthetic fixtures under `examples/` or `tests/fixtures/`. Direct Python modules in the two IAM source packages are eligible for tracking. Keep private credentials out of source packages. Docker validation checks only the closed policy file until a separately reviewed build exists.

## Validation conventions

The kit checker compares direct Markdown children of the root, `docs/`, registered documentation subdirectories, `examples/` and `templates/` with its manifest. Register new approved locations explicitly. It does not traverse subtrees or read unregistered files. Keep generated and private material outside reviewed locations. Symlinks are excluded from discovery and forbidden for required inputs.

Use unindented ATX headings, one roadmap chapter per module, the existing second-level section labels and exactly `### NN · Title` for phases. Reserve numeric phase headings for the roadmap. Preserve complete `00–39` numbering even when phases are `DEFERRED` (14–15) or `SKIPPED BY OWNER / OUT OF SCOPE` (33–38) under [ADR-24](docs/decisions/DECISIONS.md#adr-24--revised-roadmap-scope-deferred-transformer-research-skipped-phases-and-local-only-phase-39-archive); the kit checker verifies both complete numbering and explicit lifecycle status tags across the roadmaps and [project status](PROJECT_STATUS.md). Backtick and tilde fences of at least three characters exclude examples. Use inline relative Markdown links with simple fragments. The checker is a structural subset of Markdown. It does not interpret HTML, nested container syntax, reference links, escaped delimiters or renderer-specific anchor collisions. Review rendered documents separately.

Keep the consolidated plan's mirrored sections separated by a horizontal rule with blank lines. Adjust links to the repository root. Phase reports remain separate historical records. The privacy checker uses ordered synthetic Git path probes and reports failures by one-based position across exclusions followed by eligible paths. It does not inspect file contents or prove confidentiality.

---

# Toolchain baseline and Foundation dependency proposal

**Status: APPROVED BY OWNER AND LOCKED (2026-12-29 UTC, Phase 01B; next review due 2027-03-29 UTC).** Exact wheel SHA-256 locks and the immutable PostGIS image digest are recorded in `supply_chain/locks/` and governed by [supply_chain/policy.json](supply_chain/policy.json). Core offline checks continue to run with zero third-party packages using only the Python standard library and local Git.

## Toolchain scope and interpreter policy

This record defines the smallest supported toolchain for upcoming Foundation work (Phases 02–04) under [the dependency security policy](docs/delivery/DEPENDENCIES.md) and accepted [ADR-12](docs/decisions/DECISIONS.md). Later-phase groups (`SimPy`, GIS stack, `PyTorch`, `Keycloak`, browser UI, optional local AI/MCP) remain intentionally excluded and empty in their separated lock tracks until their target milestones.

- **Primary wheel-backed Python target:** Python `3.12` (verified transiently as `3.12.16` with isolated `venv`) for broad binary-wheel maturity across storage, GIS, and ML tracks.
- **Offline kit compatibility:** Python `>=3.12,<3.15` (verified on both `3.12.16` and `3.14.4`) with zero required core dependencies in [pyproject.toml](pyproject.toml).
- **Execution profile:** CPU-first default (`execution_mode_default: "cpu-only"` in [supply_chain/policy.json](supply_chain/policy.json)). Optional accelerator dependencies remain isolated in `supply_chain/locks/research-accel.lock.txt` and are never required for testing or demonstrations.
- **Separated lock layout:** Six independent lock files under `supply_chain/locks/` (`runtime.lock.txt`, `development.lock.txt`, `research-cpu.lock.txt`, `research-accel.lock.txt`, `browser.lock.json`, `images.lock.json`) verified offline by [tools/check_supply_chain.py](tools/check_supply_chain.py).

## Approved runtime Python dependencies

Target lockfile: `supply_chain/locks/runtime.lock.txt` (20 total packages: 7 direct + 13 transitive; 75 verified Python `3.12` wheel SHA-256 hashes; zero source distributions). Registry: `https://pypi.org/simple/`.

| Package | Official publisher and source repository | Locked version | Licence | Purpose and phase | Transitive, native and install-hook review | Safer alternatives and risks | Approval status |
|---|---|---|---|---|---|---|---|
| `pydantic` | Pydantic Services · [pydantic/pydantic](https://github.com/pydantic/pydantic) | `2.14.4` (`pydantic-core==2.50.5`) | MIT | Versioned event, observation and assessment schema validation (Phase 02) | Prebuilt Rust wheels (`pydantic-core`, 22 wheel hashes); small transitive tree (`annotated-types==0.9.0`, `typing-extensions==4.16.0`, `typing-inspection==0.4.5`). Wheel-only install avoids build hooks. | Stdlib `dataclasses` lacks strict coercion and OpenAPI export. Enforce payload size bounds; monitor parser advisories. | APPROVED AND LOCKED (2026-12-29 UTC) |
| `fastapi` | FastAPI · [fastapi/fastapi](https://github.com/fastapi/fastapi) | `0.170.3` | MIT | Scoped HTTP/JSON read and ingestion APIs with OpenAPI contracts (Phase 04) | Pure Python wheel; core transitives `starlette==1.11.2`, `anyio==4.16.0`, `idna==3.22`, `annotated-doc==0.0.7`, `opentelemetry-api==1.46.2`, `pydantic`. Unreviewed `[all]` extras excluded. | Stdlib `http.server` lacks async concurrency and OpenAPI generation. Track `starlette` HTTP parsing advisories. | APPROVED AND LOCKED (2026-12-29 UTC) |
| `uvicorn` | Encode · [encode/uvicorn](https://github.com/encode/uvicorn) | `0.58.0` | BSD-3-Clause | Local ASGI server for FastAPI service (Phase 04) | Pure-Python base (`click==8.5.1`, `h11==0.16.0`); optional native extras excluded. | `hypercorn` or `gunicorn`; `uvicorn` is minimal and widely audited. Bind to loopback in development; monitor `h11` parsing advisories. | APPROVED AND LOCKED (2026-12-29 UTC) |
| `sqlalchemy` | SQLAlchemy · [sqlalchemy/sqlalchemy](https://github.com/sqlalchemy/sqlalchemy) | `2.1.10` | MIT | Typed relational storage, parameterized SQL and transactional outbox (Phase 03) | Prebuilt wheels (11 wheel hashes); minimal transitive tree (`typing-extensions`). | Raw SQL strings increase schema-drift and injection mistakes. Enforce parameterized queries and least-privilege DB roles. | APPROVED AND LOCKED (2026-12-29 UTC) |
| `alembic` | SQLAlchemy · [sqlalchemy/alembic](https://github.com/sqlalchemy/alembic) | `1.20.1` | MIT | Versioned, reversible PostgreSQL/PostGIS schema migrations (Phase 03) | Pure Python wheel; transitives `SQLAlchemy`, `Mako==1.4.3`, `MarkupSafe==3.0.4` (15 wheel hashes). | Hand-applied SQL scripts lack version state and rollback tracking. Review generated migrations before execution. | APPROVED AND LOCKED (2026-12-29 UTC) |
| `psycopg` (`psycopg[binary]`) | Psycopg · [psycopg/psycopg](https://github.com/psycopg/psycopg) | `3.3.11` (`psycopg-binary==3.3.11`) | LGPL-3.0-only | PostgreSQL/PostGIS driver (Phase 03) | Official prebuilt `psycopg-binary` wheel (11 wheel hashes) verified in clean-room runtime import (`binary` backend) without OS build tools. Legacy `psycopg2` avoided. | `asyncpg` lacks synchronous/Alembic uniformity. **Owner-accepted licence boundary:** `LGPL-3.0-only` used strictly as an unmodified dynamic Python library; review before redistributing bundled binaries. | APPROVED AND LOCKED (2026-12-29 UTC) |

## Approved development and quality dependencies

Target lockfile: `supply_chain/locks/development.lock.txt` (32 total packages: 3 direct + 29 transitive; 99 verified Python `3.12` wheel SHA-256 hashes; zero source distributions; strictly excluded from runtime installs). Registry: `https://pypi.org/simple/`.

| Package | Official publisher and source repository | Locked version | Licence | Purpose and phase | Transitive, native and install-hook review | Safer alternatives and risks | Approval status |
|---|---|---|---|---|---|---|---|
| `pytest` | pytest-dev · [pytest-dev/pytest](https://github.com/pytest-dev/pytest) | `9.2.0` | MIT | Unit, contract, negative and regression test suite (Phase 02+) | Pure Python wheel; compact transitives (`iniconfig==2.3.1`, `packaging==26.4`, `pluggy==1.7.0`, `pygments==2.21.1`). | Stdlib `unittest` remains the documented offline fallback; `pytest` improves fixture parameterization and negative test clarity. | APPROVED AND LOCKED (2026-12-29 UTC) |
| `ruff` | Astral · [astral-sh/ruff](https://github.com/astral-sh/ruff) | `0.17.8` | MIT | Fast static analysis, lint and security-rule checks (Phase 01B+) | Single prebuilt Rust binary wheel (17 wheel hashes); zero Python transitive dependencies. | Separate `flake8` + `bandit` + `isort` increases transitive attack surface. Strictly hash-pinned. | APPROVED AND LOCKED (2026-12-29 UTC) |
| `pip-audit` | PyPA · [pypa/pip-audit](https://github.com/pypa/pip-audit) | `2.10.1` | Apache-2.0 | OSV and PyPI vulnerability scanning of hash-pinned lockfiles (Phase 01B+) | Wheel-only transitive tree (permissive MIT/BSD/Apache/PSF licences plus `certifi==2026.11.20` `MPL-2.0`). | Direct offline OSV snapshot review. **Privacy note:** online scans send lockfile package names/versions only, never private repository data. | APPROVED AND LOCKED (2026-12-29 UTC) |

## Approved service container image

Target lockfile: `supply_chain/locks/images.lock.json` (introduced in Phase 03). Registry: `docker.io/postgis/postgis`.

| Image | Official publisher and source repository | Locked immutable reference | Licences | Purpose and phase | Supply-chain and security notes | Approval status |
|---|---|---|---|---|---|---|
| `docker.io/postgis/postgis` | PostGIS Project · [postgis/docker-postgis](https://github.com/postgis/docker-postgis) | `docker.io/postgis/postgis@sha256:c4c424f996dad4a871e94ec161c8cebe9721e7654d5cef36a3d2b0b94be5d30a` (tag hint `17-3.7`) | Wrapper scripts: MIT; PostgreSQL: PostgreSQL License; PostGIS: GPL-2.0-or-later | Local PostgreSQL 17 + PostGIS 3.7 database service (Phase 03+) | Pinned strictly by immutable multi-arch `@sha256:` digest; mutable tags rejected by `check_supply_chain.py`. Bind to loopback with scoped DB roles; `.dockerignore` stays closed (`**`) until a reviewed `Dockerfile` exists. **Owner-accepted licence boundary:** PostGIS runs as an isolated external database service over TCP, not linked into GeoFinTrust Python code. | APPROVED AND LOCKED (2026-12-29 UTC) |

## Phase 01B audit and verification summary

- **Advisory scan (2026-12-29 UTC, `pip-audit 2.10.1` against OSV/PyPI, `--disable-pip`):**
  - `supply_chain/locks/runtime.lock.txt`: `20` packages scanned, `0` known vulnerabilities.
  - `supply_chain/locks/development.lock.txt`: `32` packages scanned, `0` known vulnerabilities.
- **Transitive licence audit:** All 20 runtime packages and 32 development packages use permissive licences (`MIT`, `BSD-2-Clause`, `BSD-3-Clause`, `Apache-2.0`, `PSF-2.0`), Mozilla `MPL-2.0` (`certifi` CA bundle in dev only), or the owner-accepted `LGPL-3.0-only` (`psycopg` / `psycopg-binary`). Zero unexpected GPL/AGPL Python packages were found.
- **Clean-room install and tamper rejection:** Both tracks installed cleanly in isolated ephemeral Python `3.12` venvs via `--require-hashes --only-binary=:all: --no-deps`; a 1-byte altered wheel was rejected by `pip` with a hash mismatch error; the immutable PostGIS digest resolved cleanly via `docker buildx imagetools inspect`. See [the Phase 01B closure record](docs/delivery/PHASE_01B_REPORT.md).
- **Scheduled re-review:** Re-audit advisories and lockfile freshness on changes, security alerts, or by **2027-03-29 UTC**.

## Deferred dependency tracks

The following groups from [the candidate inventory](docs/delivery/DEPENDENCIES.md) remain explicitly deferred and empty in `supply_chain/locks/`:

- **Simulation and GIS (`research-cpu.lock.txt`):** `SimPy`, `NumPy`, `GeoPandas`, `Shapely`, `pyproj`, `OSMnx`, `NetworkX`, optional `Faker` — deferred to Phases 05–08.
- **Deep learning (`research-cpu.lock.txt` and `research-accel.lock.txt`):** `PyTorch` (CPU vs optional accelerator pinned separately), `pandas`, `PyArrow`, `scikit-learn`, `safetensors` — deferred to Phases 11–17.
- **Identity lab (`runtime.lock.txt` / `images.lock.json`):** `Keycloak` image, reviewed OIDC client, `PyJWT` + `cryptography`, `HTTPX` — deferred to Phase 18.
- **Browser UI (`browser.lock.json`):** `TypeScript`, `React`, `Vite`, `MapLibre GL JS`, `Playwright` (strictly `npm ci --ignore-scripts`) — deferred to Phase 10.
- **Local AI and optional MCP:** Local runtime endpoint and optional official MCP SDK — deferred to Phases 26–27.

---

# CPU-only research dependency proposal (Phase 13 neural sequence track)

**Status: APPROVED BY OWNER AND LOCKED (2026-12-30 UTC, Phase 13; next review due 2027-03-30 UTC).** Exact wheel SHA-256 locks are recorded in `supply_chain/locks/research-cpu.lock.txt` and governed by [supply_chain/policy.json](supply_chain/policy.json). Core offline tools, Foundation storage/API/dashboard services, and Phase 12 baselines remain completely independent of this track. Optional accelerator wheels (`research-accel.lock.txt`) remain empty and isolated.

## Scope and trust boundary

- **Purpose:** Enable bounded, deterministic CPU-only training and evaluation for Phase 13 (`LSTM Autoencoder` and `Causal TCN`), Phase 14 (`Causal Event Transformer`), and Phase 15 (`Multimodal Geospatial Transformer`) under [the deep learning design](docs/research/DEEP_LEARNING.md) and [the dependency security policy](docs/delivery/DEPENDENCIES.md).
- **Trusted origins:** Official PyTorch CPU wheel index (`https://download.pytorch.org/whl/cpu`) for `torch==2.16.0+cpu` (zero CUDA/NVIDIA libraries) and PyPI (`https://pypi.org/simple/`) for `numpy==2.6.0` and transitive pure-Python/manylinux wheels.
- **Install discipline:** Strictly hash-checked, wheel-only, no-deps installation (`pip install --index-url https://download.pytorch.org/whl/cpu --extra-index-url https://pypi.org/simple/ --require-hashes --only-binary=:all: --no-deps -r supply_chain/locks/research-cpu.lock.txt`).
- **Serialization security:** Model checkpoints MUST store weights strictly as JSON-serialized numeric arrays / verified tensor manifests with SHA-256 digests (`weights_only` / non-pickle formats); `pickle` or untrusted serialized executable checkpoints are forbidden.

## Approved CPU-only research packages

Target lockfile: `supply_chain/locks/research-cpu.lock.txt` (`11` total packages: `2` direct + `9` transitive; `11` verified Python `3.12` wheel SHA-256 hashes; zero source distributions; zero CUDA/GPU binaries).

| Package | Official publisher and source repository | Locked version | Licence | Purpose | Transitive, native and security review | Approval status |
|---|---|---|---|---|---|---|
| `torch` | PyTorch Foundation · [pytorch/pytorch](https://github.com/pytorch/pytorch) | `2.16.0+cpu` | BSD-3-Clause / Apache-2.0 / BSD-2-Clause | Native CPU-only tensor autograd, `nn.LSTM`, causal `Conv1d`, and Transformers (Phases 13–15) | Official CPU-only Linux x86_64 wheel from `download.pytorch.org/whl/cpu` (zero `nvidia-*`/CUDA packages). Transitives: `filelock==4.7.0`, `fsspec==2026.9.0`, `jinja2==3.1.6`, `markupsafe==3.0.4`, `mpmath==1.3.0`, `networkx==3.7`, `setuptools==84.2.1`, `sympy==1.14.0`, `typing-extensions==4.16.0`. Disable pickle-based `torch.load` in favor of verified non-executable weight serialization. | APPROVED AND LOCKED (2026-12-30 UTC) |
| `numpy` | NumPy Developers · [numpy/numpy](https://github.com/numpy/numpy) | `2.6.0` | BSD-3-Clause / MIT / 0BSD / CC0-1.0 | Compact typed numerical arrays for sequence windows, masks, and metric buffers (Phases 13–16) | Official prebuilt manylinux Python `3.12` wheel; zero Python transitive dependencies. | APPROVED AND LOCKED (2026-12-30 UTC) |

## Advisory and licence audit summary

- **Advisory scan (`2026-12-30 UTC`, `pip-audit 2.10.1` against OSV/PyPI, `--disable-pip --no-deps`):** All `11` packages (`filelock==4.7.0`, `fsspec==2026.9.0`, `jinja2==3.1.6`, `markupsafe==3.0.4`, `mpmath==1.3.0`, `networkx==3.7`, `numpy==2.6.0`, `setuptools==84.2.1`, `sympy==1.14.0`, `torch==2.16.0`, `typing-extensions==4.16.0`) scanned with **`0` known vulnerabilities**.
- **Transitive licence audit:** All `11` packages use permissive open-source licences (`BSD-3-Clause`, `BSD-2-Clause`, `BSD`, `MIT`, `Apache-2.0`, `PSF-2.0`, `0BSD`, `CC0-1.0`). Zero GPL/AGPL/LGPL packages introduced.
- **Accelerator separation:** `supply_chain/locks/research-accel.lock.txt` remains empty (`approved_empty_baseline`), enforced by `tools/check_supply_chain.py`.
- **Scheduled re-review:** Re-audit advisories and wheel hashes on changes, security alerts, or by **2027-03-30 UTC**.

---

# Threat model and trust boundaries

**Phase 02 design baseline (2026-12-29 UTC).** This threat model covers the GeoFinTrust trust boundaries, actors, tenant and identifier scope, expiry and retention rules, abuse cases, account recovery threats, and time-semantics invariants under [system architecture](docs/architecture/SYSTEM.md), [event contracts](docs/architecture/DATA.md), [identity assurance](docs/architecture/IDENTITY.md), and [security policy](SECURITY.md). No production deployment or institutional authorization is implied.

## Trust boundary architecture

```mermaid
flowchart TD
    subgraph B1["Boundary 1: Public repository and synthetic dev"]
        REPO["Public source, contracts and synthetic fixtures"]
        LOCK["Hash-pinned locks and SBOM verifier"]
    end

    subgraph B2["Boundary 2: Isolated private references (Out of band)"]
        BOOKS["Private books and extracts (Never in Git or cloud AI)"]
    end

    subgraph B3["Boundary 3: Isolated simulation truth (Evaluation only)"]
        TRUTH["SimulationTruthRecord and LaterOutcomeRecord"]
    end

    subgraph B4["Boundary 4: Institutional ingestion and evidence"]
        GW["Authenticated ingestion gateway (Derives tenant and source)"]
        QUAR["Redacted quarantine store"]
        EVID["Tenant-scoped immutable events and evidence store"]
    end

    subgraph B5["Boundary 5: Point-in-time features and local inference"]
        FEAT["FeatureConsumerBoundary (Cutoff and truth-isolation check)"]
        INF["Local model worker (Verified weights, no outbound egress)"]
    end

    subgraph B6["Boundary 6: Policy, operator clients and optional local AI"]
        IAM["Independent IAM and PDP enforcement"]
        READ["Scoped read service (File, CLI, REST, optional MCP)"]
        AI["Optional local assistant (No write or payment rights)"]
    end

    subgraph B7["Boundary 7: Institution-owned enforcement"]
        BANK["Institution core ledger and human approvals"]
    end

    REPO --> GW
    GW -->|"Invalid / secret / mismatch"| QUAR
    GW -->|"Validated v1 contract"| EVID
    EVID --> FEAT
    TRUTH -.->|"Prohibited path (Blocked by boundary)"| FEAT
    FEAT --> INF
    INF --> IAM
    EVID --> READ
    IAM --> READ
    READ --> AI
    IAM -->|"Advisory or pre-authorized check"| BANK
```

Boundary invariants:

- **B1 vs B2:** Private references never enter the public repository, build context, lockfiles, containers, or externally hosted AI services ([reference policy](docs/guides/BOOKS.md)).
- **B3 vs B5:** Evaluation-only truth (`SimulationTruthRecord`, `LaterOutcomeRecord`) is isolated in a separate contract module (`geofintrust.contracts.truth`) and rejected by the feature consumer boundary.
- **B4 ingestion authority:** Organization (`tenant_id`), authenticated source (`source`), authoritative live receive timestamp (`received_at`), and governed feature availability (`available_at`) are stamped from the authenticated gateway context, never trusted from untrusted payloads. Historical archive replay uses a separate explicitly trusted `HistoricalReplayContext`. All repository operations additionally verify an HMAC-SHA256 sealed, role-scoped, expiring `TenantExecutionContext` (`TenantContextAuthority`) strictly against a server-owned trusted current execution clock (completely separated from historical `as_of` cutoffs, event `received_at`, `replayed_at`, `confirmed_at`, and retention `cutoff_at`) prior to activating fail-closed PostgreSQL `FORCE ROW LEVEL SECURITY`. Quarantine diagnostics emit allowlisted schema categories only, suppress `event_id_hint` on all untrusted preflight failures, and never echo untrusted keys or values; quarantine purge audits derive actor provenance strictly from the verified execution context, require controlled reason codes, and block future cutoffs (`cutoff_at <= auth_now`).
- **B5 vs B6/B7:** Model inference runs locally without external network egress; an unavailable model score stays explicit (`unavailable`) and never coerces to `0.0` or grants missing authorization.
- **B6 vs B7:** Operator clients (CLI, REST, file export, optional MCP) and any optional local assistant share one server-side authorization layer and hold zero payment-execution, policy-publishing, or IAM-grant rights.

## Actors, tenant scope, identifier scope, expiry and retention

Per [ADR-02](docs/decisions/DECISIONS.md), initial deployments run one institution per installation while retaining strict `tenant_id` scoping on every record, query, and boundary check.

| Actor | Permitted scope | Prohibited scope | Identifier scope and expiry |
|---|---|---|---|
| Customer | Own accounts and synthetic/permitted transfer intents within assigned tenant | Other customers, investigation queues, policy editing, truth tables | Opaque `issuer + subject_ref` per tenant (never email); bounded OIDC session with idle and absolute expiry |
| Fraud analyst | Assigned cases, scoped evidence, draft dispositions | Policy approval, money movement, unassigned tenants or cases | Delegated identity re-checked on every follow-up; short-lived scoped cursor bound to case and cutoff |
| Security analyst | Assigned sessions and pseudonymous risk evidence | Unscoped banking ledgers or raw secrets | Pseudonymous `subject_ref` and `session_ref`; explicit role and purpose binding |
| Control owner | Draft controls, evidence attachment, remediation tracking | Self-approval of own compliance exceptions | Named role audit receipts; immutable version links |
| Compliance reviewer | Approve applicability, review control results and exceptions | Operational payment execution or raw truth modification | Effective-dated policy approvals; signed review receipts |
| Auditor | Read-only period-scoped immutable views and manifests | Mutating evidence, extending scope, exporting raw customer secrets | Time-boxed read grant; handle-based evidence export |
| Agent workload | Explicit read/draft operations intersected with user grant and purpose | Interactive admin login, arbitrary SQL, shell, payment actions, broad exports | Short-lived machine credentials rotated on schedule with emergency revocation |
| Ingestion source | Append-only v1 events for its single authenticated `(tenant_id, source)` pair | Cross-tenant writes, arbitrary schema versions, secret submission | Authenticated source identity bound to `(tenant_id, source)`; event ID idempotency key |

### Identifier, expiry and retention classes

| Class | Minimum fields retained | Expiry and deletion policy |
|---|---|---|
| Session and auth proof | `issuer`, `subject_ref`, `session_ref`, `verification_class`, `result`, `observed_device_ref` (no passwords, OTPs, access/refresh tokens) | Idle and absolute session expiry enforced server-side; immediate invalidation on logout, recovery, or revocation |
| Transfer intent | `tenant_id`, `account_ref`, `beneficiary_ref`, `amount_minor`, `currency`, `intent_ref`, `intent_version`, `expires_at` | Single-use intent expiry; any change to amount, currency, or payee invalidates prior confirmation |
| Quarantine record | `quarantine_id`, `tenant_id`, `authenticated_source`, `received_at`, redacted `reason_code` and `error_summary` (no raw secret values) | Short bounded operational triage retention with audited purge |
| Evidence and decision receipts | Immutable IDs, UTC timestamps, policy/feature revisions, reason codes, evidence pointers | Institutional retention period covering projections, caches, exports, and backups; corrections are append-only |
| Research simulation truth | `truth_id`, `scenario_name`, `seed_id`, true coordinates, `LaterOutcomeRecord` | Isolated offline evaluation storage only; excluded from online databases, features, and Git |

## Critical assets and primary abuse cases

| Abuse case | Target asset | Attack vector | Required control and verification |
|---|---|---|---|
| Cross-tenant or cross-account read/write | Customer accounts, cases, evidence | Manipulated `tenant_id`, `case_id`, or `account_ref` in payload or query | Gateway derives `tenant_id` from authenticated context; mismatch quarantined (`TENANT_MISMATCH`); `FeatureConsumerBoundary` raises `CrossTenantBoundaryError` |
| Secret and token leakage | Passwords, OTPs, bearer/refresh tokens, API keys, raw prompts | Upstream app emits secret keys or JWT strings inside event `attrs` or logs | Deep recursive key and token-pattern scanner rejects and quarantines (`FORBIDDEN_SECRET_FIELD`) without echoing raw secret values |
| Schema downgrade or currency ambiguity | Financial ledger and risk assessments | Unrecognized `schema_version`, float amounts, symbols (`€`, `$`), lowercase or unknown currency codes | Strict `schema_version == "1.0"`, integer `amount_minor > 0` (`strict=True`), explicit ISO-4217 allowlist (`AMBIGUOUS_CURRENCY`) |
| Replay and conflicting duplicates | Event store and transfer ledger | Resubmitting same `event_id` with altered payload or replaying confirmed transfer intent | Event `(tenant_id, source, event_id)` + payload fingerprint deduplication (Phase 03); intent confirmation bound to exact `(intent_ref, version, amount, currency, payee)` |
| Future or truth-label leakage | Point-in-time features and ML models | Passing `SimulationTruthRecord`, `LaterOutcomeRecord`, truth fields, or `available_at > decision_at` events into feature extraction | Separate `geofintrust.contracts.truth` module; `FeatureConsumerBoundary` raises `TruthLeakageError` or `TemporalLeakageError` |
| Prompt injection via untrusted text | Operator assistant and read tools | Malicious merchant description or note requests broader case query or payment action | Bounded field lengths, strict allowlisted operations, output validator, and zero payment/privilege-grant tools |
| Silent fail-open on missing data or model outage | Risk decisions and control assessments | Unavailable score coerced to `0.0` (low risk) or absent verification counted as `PASS` | `DecisionRecord` forbids numeric score when `score_status != "available"`; `ControlAssessmentRecord` forbids `PASS` with empty evidence or zero population |
| False physical travel claim from VPN, cross-tenant/cross-trace leakage, or uncertain/future observations | Customer friction and audit record | Treating a `network.endpoint` jump, merchant/processor event, identical timestamps, missing precision/confidence, overlapping uncertainty circles, post-cutoff observations, or cross-tenant/cross-trace records sharing subject/device IDs as observed physical travel | `ObservationRecord` forbids `network.endpoint` from asserting physical presence; Phase 04A/05/05A enforce explicit trusted `GeographicAssessmentScope`, `FeatureConsumerBoundary` (`occurred_at <= as_of AND available_at <= as_of`), strict UTC timestamps, same-tenant/same-trace (unless explicitly multi-session authorized), strictly ordered, same-subject, same-device `physical.estimate` observations with explicit precision, `confidence >= 0.80`, and conservative non-overlapping uncertainty separation beyond anti-jitter margin (`ADR-13`), keeping international network endpoints separate and never manufacturing travel from public landmarks, road routes, or shared snapped arterial nodes (`same_snapped_node`) |
| Same-tenant case-to-trace evidence relabelling | Case decisions, control assessments and audit receipts | Caller supplies one valid `case_id` paired with a different same-tenant `trace_id` to attribute another trace's evidence to the requested case | Server-owned `CaseTraceRegistry` enforces a per-tenant 1-to-1 bijection (`case_id` defaults strictly to `trace_id == case_id` unless explicitly bound); caller `trace_id` only verifies the authoritative binding and mismatches fail closed with non-disclosing `404` / exit `4` |
| Unauthorized external map egress, decompression bombs, or poisoned/staged geographical extracts | Analyst query privacy, availability and geographical integrity | Browser viewer fetching third-party map tiles, CDN scripts/fonts, or external APIs; crafted ZIP/gzip decompression bombs or path-traversal entries; tampering with extracts; staged or backdated versions overriding active or historical geography; unbounded pairwise observation memory exhaustion | Phase 05/05A serves strictly local SVG/CSS/JS map assets under `Content-Security-Policy: default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; font-src 'self'`, verifies SHA-256 dataset manifests on load, enforces streaming bounded gzip/ZIP decompression with path-traversal/symlink/entry/feature/vertex caps and explicit observation/pair assessment budgets, isolates shared public `geography.*` tables read-only for application roles, prevents overwrites of registered dataset versions, and pins queries to authoritative `geography.dataset_activation_history` (`0006_phase05a_activation`) |

## Account recovery, authenticator replacement, replay and privilege restoration

Per [identity lifecycle requirements](docs/architecture/IDENTITY.md), recovery lowers or resets identity assurance and must never silently carry over prior payment approvals.

### Recovery threat matrix

| Threat | Abuse scenario | Mitigation | Target verification phases |
|---|---|---|---|
| Stolen authenticator | Attacker uses lost device or copied credential to approve new payee or re-enroll factor | Require fresh step-up bound to exact intent; revoke lost authenticators immediately; invalidate prior sessions and pending proofs | 18, 19, 29 (`T26`) |
| Compromised recovery channel | Attacker hijacks email or SMS reset link to enroll replacement authenticator | Bind high-assurance recovery to independently verified identity evidence; send out-of-band alerts through established channels; apply hold period | 18, 20, 29 (`T26`) |
| Support social engineering | Attacker persuades support to bypass MFA or restore transfer limits | Enforce dual control and separately authorized human reviewer for ambiguous recovery claims and early privilege restoration; log scoped receipts | 18, 20, 29 (`T26`) |
| Account and state enumeration | Attacker probes recovery endpoints to discover valid subjects or active holds | Uniform non-disclosing responses, constant-shape error payloads, strict per-IP/per-subject rate limits | 18, 29 (`T09`, `T26`) |
| Challenge and refresh-token replay | Attacker reuses expired recovery challenge or replays rotated refresh token | Single-use expiring challenges; atomic refresh-token rotation with replay detection that revokes the entire token family and forces fresh login | 18, 29 (`T26`) |
| Lockout abuse (denial of service) | Attacker floods recovery/login failures to lock out legitimate customer | Progressive backoff, separate challenge vs login buckets, non-destructive verification escalation rather than permanent automated lockout | 18, 30 |
| Premature privilege restoration | Attacker initiates high-value new-payee transfer immediately after recovery | Freeze new payees, privilege changes, and high-risk transfers during recovery window; require fresh step-up, renewed intent confirmation, and documented checks | 19, 20, 29 (`T10`, `T26`) |

### Assurance levels, rate limits, retention and escalation by risk class

| Risk class | Target assurance | Rate limits and expiry | Restricted actions and hold | Evidence retention and escalation |
|---|---|---|---|---|
| Low · Read-only account enquiry | `AAL-1` (valid OIDC session) | Bounded session idle/absolute expiry; standard API rate limit | None beyond tenant and owner check | Routine redacted access receipt; automated anomaly telemetry only |
| Medium · Routine known-payee payment or device enrollment | `AAL-2` (fresh MFA step-up + intent binding) | Challenge single-use (`<= 5 min`), bounded retries (`<= 5` attempts per window) | Intent expires if unconfirmed; changed intent forces new confirmation | Decision and verification receipts retained per financial audit window; escalate repeated failures to security analyst |
| High · Authenticator replacement, recovery, or new-payee transfer after recovery | `AAL-3` (independent identity verification + fresh hardware/strong factor + human check where ambiguous) | Single-use recovery token (`<= 15 min`), strict daily attempt cap (`<= 3`), immediate prior-session revocation | Block new payees, privilege changes, and transfers during hold period; require fresh step-up and renewed intent confirmation after restoration | Full redacted recovery audit trail (actor, channel, assurance evidence handles, approver role); mandatory human compliance/fraud-lead escalation for ambiguous claims or repeated recoveries |
| Workload · Service and agent identities | Scoped short-lived machine credential (no interactive customer recovery) | Short TTL, mandatory scheduled rotation, bounded overlap, instant disablement | Intersected delegated user + workload scope; zero payment or policy-write rights | Log allowed and denied tool receipts; alert and disable immediately on rejected post-rotation credential reuse (Phase 27) |

## Time semantics specification

Every v1 contract enforces timezone-aware UTC instants (`Z` or `+00:00`) and separates five distinct timestamps so historical decisions remain reproducible when delayed or retrospective records arrive:

| Timestamp | Field name | Meaning | Ordering and visibility invariant |
|---|---|---|---|
| Event time | `occurred_at` | When the event happened at the origin system | `occurred_at <= received_at` (reject future-dated events beyond ingestion time) |
| Ingestion time | `received_at` | Authoritative UTC instant stamped unconditionally by the gateway on live receipt (or verified `<= replayed_at` under separate `HistoricalReplayContext`) | Derived from gateway clock on live ingestion; immutable once stored |
| Feature availability time | `available_at` | Earliest UTC instant at which the event is eligible for feature computation | Independently governed (`available_at >= received_at`); prevents untrusted payloads from backdating feature availability |
| Source completeness watermark | `complete_through_at` (with append-only `confirmed_at` and platform `available_at` history) | Authoritative time through which a source feed is confirmed complete, when the source confirmed or observed status (`confirmed_at`), and when the platform learned it (`available_at`) | Distinct from `latest_occurred_at` and `latest_received_at`; enforced monotonically at the database level (`complete_through_at` and `completeness_available_at`); `as_of` queries and historical reconciliation read only history with `confirmed_at <= as_of` **and** `available_at <= as_of`, preventing late-arriving confirmations or status changes from retrospectively altering earlier cutoffs while preserving explicit `unknown` and `stale` states |
| Decision time (cutoff) | `decision_at` / `as_of` | Point-in-time cutoff for feature extraction, risk scoring, and control checks | A feature consumer may read an event only when `occurred_at <= decision_at` **and** `available_at <= decision_at` |
| Later outcome time | `effective_at` and `observed_at` | When a retrospective fraud/dispute label applied (`effective_at`) and became known (`observed_at`) | Isolated in `LaterOutcomeRecord` (evaluation-only); strictly excluded from any earlier prediction or feature consumer |
| Authorization execution clock | Server-owned `TenantContextAuthority` UTC clock | Current wall-clock instant used exclusively to verify capability issuance and expiry | Strictly separated from historical cutoffs, receipt, replay, confirmation, and purge cutoffs; untrusted callers cannot choose authorization time (deterministic test clocks are injected only at authority construction) |

---

# Storage operations and recovery procedures

**Phase 05/05A geographical storage extension (2026-12-30 UTC; preserves Phase 03A final corrected baseline).** This runbook defines PostgreSQL/PostGIS schema boundaries, trusted tenant execution contexts with separated authorization clocks, least-privilege roles, schema migrations (`0001_initial_storage` → `0002_phase03a_remediation` → `0003_phase03a_final_remediation` → `0004_phase03a_availability` → `0005_phase05_geography` → `0006_phase05a_activation`), populated-database migration safeguards with historical finding-ID alias traceability, backup and clean-environment restore reconciliation, append-only historical completeness watermarks separating source confirmation time from trusted platform availability time with DB-enforced monotonicity, repeated conflict deduplication, retention-safe quarantine purge procedures, and shared read-only public geographical reference tables (`geography.*`) with append-only activation history and advisory-locked version activation/rollback. Keep real credentials outside Git and bind local development databases strictly to loopback (`127.0.0.1`).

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
| `geography` | `dataset_versions`, `dataset_activation_history`, `administrative_boundaries`, `public_places`, `network_endpoint_references`, `road_nodes`, `road_edges` | Shared licensed public reference geography and append-only activation/rollback history (zero tenant or customer columns; GIST spatial indexes, `SRID=4326`, `ST_IsValid` checks, advisory-locked trusted-clock stamping of `imported_at` and `recorded_at`, rejecting caller `imported_at` and future-effective activations; operational historical reconstruction ordered strictly by `(recorded_at DESC, id DESC)` with zero obsolete-version fallback) | `gft_reader_role`, `gft_ingest_role`, `gft_eval_role` (`SELECT` only); migration/admin role for transactional imports and version activation/rollback/deactivation (`HistoricalGeographyReplayContext` required for authorized backdated effective activation times) | All writes (`INSERT`/`UPDATE`/`DELETE`) by application roles; all access by `gft_config_role` and `PUBLIC` |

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
2. Inspect revisions with `alembic current` and `alembic history` (`0001_initial_storage` → `0002_phase03a_remediation` → `0003_phase03a_final_remediation` → `0004_phase03a_availability` → `0005_phase05_geography` → `0006_phase05a_activation`).
3. Apply upgrades inside a controlled window: `alembic upgrade head`.
   - **Populated Phase 03 (`0001`) conflict consolidation and alias traceability (M-01):** Before deleting redundant duplicate `(tenant_id, source, event_id, conflicting_payload_sha256)` rows and applying `uq_quality_finding_variant`, migration `0002_phase03a_remediation` creates RLS-protected `operations.quality_finding_aliases` (with a foreign key to canonical `operations.quality_findings`) and records every consolidated `historical_finding_id`, `canonical_finding_id`, `original_detected_at`, `original_status`, `consolidated_at`, and `consolidation_migration`. Historical `operations.outbox_events` rows remain unaltered and every archived finding reference remains resolvable via `ReaderRepository.resolve_quality_finding()`. The canonical row (`MIN(id)`) preserves `occurrence_count = COUNT(*)`, `detected_at = MIN(detected_at)`, `last_seen_at = MAX(detected_at)`, open-status precedence, and rebalanced `source_watermarks.conflict_count` + `conflict_repeat_count` totals.
   - **Populated Phase 03 (`0001`) legacy quarantine purge treatment:** Whenever `source_watermarks.quarantined_count` exceeds active `operations.ingestion_quarantine` rows during `0001` → `0002`, the migration preserves cumulative accounting by setting `quarantined_purged_count` to the exact delta and inserting an explicit audit row in `operations.quarantine_purge_audit` (`authorized_by_role = 'legacy-migration-0002'`, upgraded in `0003` with `authorized_principal = 'alembic-migration-0002'`, `context_id = NULL`, `reason = 'PRE_0002_UNTRACKED_PURGE_RECONCILED'`).
   - **Completeness history & availability backfill (`0002` → `0003` → `0004`):** Pre-existing confirmed/stale `source_watermarks` rows backfill cleanly into `operations.source_completeness_history` (`0003`) and populate `available_at = confirmed_at` / `completeness_available_at = completeness_confirmed_at` (`0004`) with zero evidence loss.
4. Verify role grants (`apply_role_grants`), RLS policies, monotonic trigger, and PostGIS availability (`SELECT PostGIS_Version()`).
5. To rehearse rollback on a non-production database, test `alembic downgrade 0005_phase05_geography`, `alembic downgrade 0004_phase03a_availability`, `alembic downgrade 0003_phase03a_final_remediation`, `alembic downgrade 0002_phase03a_remediation`, `alembic downgrade 0001_initial_storage`, `alembic downgrade base`, and `alembic upgrade head`. Never downgrade a database holding retained audit history without a verified backup first. For operational geographical dataset rollback between registered versions without schema changes, use `GeographyAdminRepository.activate_version(prior_version_id, is_rollback=True)`, which records an append-only rollback entry in `geography.dataset_activation_history` under a transaction-scoped advisory lock.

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

---

# Real geographical context architecture

**Phase 05/05A baseline (2026-12-30 UTC).** This specification describes the GeoFinTrust bounded regional geographical context layer (`src/geofintrust/geography/`), PostgreSQL/PostGIS spatial storage and activation history (`migrations/versions/0005_phase05_geography.py`, `migrations/versions/0006_phase05a_activation_history.py`), dataset provenance and licensing separation, bounded decompression and ingestion safety, coordinate and geodesic conventions, deterministic road routing, point-in-time observation and dataset temporality, fail-closed tenant/trace/subject scope enforcement, ADR-13 non-fabrication safeguards, and the offline geographical map viewer.

## Scope and bounded regional coverage

Phase 05 establishes reproducible, bounded real public geographical reference coverage for:

- **Core cities:** Münster (`05515000`) and Dortmund (`05913000`), North Rhine-Westphalia, Germany.
- **Connecting corridor:** 13 official NRW corridor municipalities (`Senden`, `Ascheberg`, `Nordkirchen`, `Lüdinghausen`, `Olfen`, `Selm`, `Werne`, `Lünen`, `Waltrop`, `Bergkamen`, `Kamen`, `Holzwickede`, `Unna`) inside the bounding box `[51.40°N..52.08°N, 7.25°E..7.82°E]`.
- **Curated public places:** 38 public landmarks (railway stations, universities, town halls, major public squares, and Dortmund Airport `DTM`) strictly excluding residential addresses, private customer locations, and personal data.
- **Separate international network endpoints:** 7 curated global network hubs (`Singapore`, `Frankfurt am Main`, `Amsterdam`, `London`, `Zürich`, `New York City`, `Tokyo`) stored in an isolated reference table (`region_type = 'network_endpoint_reference'`) with explicit coarse IP uncertainty radii.

## Licensing separation and provenance

GeoFinTrust source code is licensed under [Apache License 2.0](LICENSE). Derived geographical reference data under `data/reference/phase05_muenster_dortmund/` retains its upstream licences, documented in [LICENSES_AND_ATTRIBUTION.txt](data/reference/phase05_muenster_dortmund/LICENSES_AND_ATTRIBUTION.txt) and [manifest.json](data/reference/phase05_muenster_dortmund/manifest.json):

| Dataset | Official source | Licence | Attribution | Native CRS |
|---|---|---|---|---|
| Administrative boundaries | Geobasis NRW DVG2 (`dvg2_EPSG25832_Shape.zip`) | `dl-de/zero-2-0` | `Geobasis NRW (dl-de/zero-2-0)` | `EPSG:25832` → `EPSG:4326` |
| Regional road graph | OpenStreetMap via Overpass API | `ODbL-1.0` | `© OpenStreetMap contributors (ODbL 1.0)` | `EPSG:4326` |
| Public places | OpenStreetMap via Overpass API | `ODbL-1.0` | `© OpenStreetMap contributors (ODbL 1.0)` | `EPSG:4326` |
| International network hubs | GeoNames `cities15000.zip` subset | `CC-BY-4.0` | `GeoNames (CC BY 4.0, subset extract)` | `EPSG:4326` |

Large raw downloads stay outside tracked source files under gitignored `data/raw/`. Every derived artifact is verified by exact byte size and SHA-256 checksum on load (`load_and_verify_manifest()`). All compressed archive and stream importers enforce bounded streaming decompression (`64 KiB` chunks; explicit max decompressed byte, ZIP entry, path-traversal, symlink, line, element, vertex, and node/edge budgets) before parsing, and OSM road ingestion splits incomplete ways into valid contiguous segments without ever bridging missing or invalid intermediate nodes (`gap_boundary_nodes` remain explicit junctions during contraction).

## Coordinates, CRS and geodesic measurements

- **Coordinate convention:** Application models use explicit named WGS 84 fields (`Wgs84Coordinate(latitude=..., longitude=...)`). GeoJSON (RFC 7946) and PostGIS EWKT/geometry boundaries use explicit `(longitude, latitude)` axis order.
- **Explicit missingness:** Absent coordinates use `OptionalCoordinate(status="missing", coordinate=None)` and never default to `(0.0, 0.0)`. Explicitly provided `(0.0, 0.0)` remains valid. Partial coordinate pairs, out-of-range coordinates, booleans, and non-finite (`NaN`/`inf`) values are rejected.
- **CRS transformation:** Official NRW DVG2 coordinates in `EPSG:25832` (ETRS89 / UTM Zone 32N) are converted to `EPSG:4326` via a 4th-order Krüger Transverse Mercator series (`utm32n_to_wgs84` / `wgs84_to_utm32n`) assuming ETRS89/WGS 84 coincidence at regional scale (`< 1 m` tectonic offset) and cross-verified against PostGIS 3.7 `ST_Transform`.
- **Geodesic distances:** Computed in metres on the WGS 84 ellipsoid via Vincenty's inverse formula (`geodesic_distance_meters()`), cross-validated against PostGIS `ST_Distance(..., ::geography)` and published WGS 84 benchmarks (`Flinders Peak ↔ Buninyong = 54,972.271 m`). Degree differences and Web Mercator planar scaling are never treated as ground distances.

## Deterministic road routing and failure handling

- **Routing profile (`motor_vehicle_regional_v1`):** Covers `motorway`, `trunk`, `primary`, `secondary` (plus links) across the full Münster–Dortmund corridor and `tertiary` (plus links) in the Münster and Dortmund urban boxes (`5,168` contracted junction nodes, `9,587` directed edges). Excludes `access`/`motor_vehicle` values `no` and `private`, enforces OSM `oneway` directionality, and preserves exact un-simplified WGS 84 geodesic edge lengths in metres.
- **Algorithm:** Deterministic pure-Python `heapq` Dijkstra with lexicographic tie-breaking `(cost_m, hops, edge_id)` and bounded search limits (`max_snap_distance_meters = 1500.0`, `max_visited_nodes = 50000`).
- **Explicit failure and short-journey resolution semantics:** `same_point` (`0.0 m`, `0.0 s`) is reserved strictly for genuinely identical endpoints within `SAME_POINT_TOLERANCE_METERS = 0.01` (`1 cm` WGS 84 geodesic). Distinct locations snapping to the same arterial node return explicit `same_snapped_node` (`road_distance_meters = None`, `estimated_duration_seconds = None`, empty route geometry, preserved `origin_snap_distance_meters` and `destination_snap_distance_meters`, optional separate `geodesic_fallback_reference`) rather than false zero-distance or zero-duration travel. Other unavailable routes return explicit statuses (`missing_origin`, `missing_destination`, `missing_endpoints`, `invalid_coordinates`, `out_of_coverage`, `snap_distance_exceeded`, `disconnected`, `unreachable`, `search_limit_exceeded`, `dataset_unavailable`) with `road_distance_meters = None`, empty path geometry, and optional separately labelled `geodesic_fallback_reference` (`NOT a drivable road route`).
- **Documented limitations (including Phase 06 guidance):** Turn-restriction relations, live traffic, conditional access, toll/dimension restrictions, residential streets below tertiary class, and non-motorized transport modes are outside Phase 05/05A scope. Sub-block urban hops that snap to one arterial junction cannot resolve a drivable road duration (`same_snapped_node`).

## PostGIS storage, activation history, scope, temporality and ADR-13 enforcement

- **Shared reference schema (`geography`):** Migration `0005_phase05_geography` creates six tables (`dataset_versions`, `administrative_boundaries`, `public_places`, `network_endpoint_references`, `road_nodes`, `road_edges`) and migration `0006_phase05a_activation` adds append-only `dataset_activation_history`, with GIST spatial indexes, `SRID = 4326` and `ST_IsValid` CHECK constraints, zero `tenant_id` columns, idempotent imports, version-overwrite rejection, atomic advisory-locked activation/rollback/deactivation, and preserved historical versions. Application roles (`gft_reader_role`, `gft_ingest_role`, `gft_eval_role`) are strictly read-only; `gft_config_role` and `PUBLIC` have no access.
- **Authoritative activation, trusted platform clock and explicit-version eligibility:** `GeographyAdminRepository` stamps `dataset_versions.imported_at` and `dataset_activation_history.recorded_at` unconditionally from a trusted UTC platform clock inside the serialized `pg_advisory_xact_lock` transaction (rejecting caller-supplied `imported_at`, future-effective activations/deactivations, and ordinary backdated activations; authorized historical replay via `HistoricalGeographyReplayContext` preserves `activated_at` separately while still stamping `recorded_at = platform_now`). Current operational queries (`as_of = None`) strictly follow the explicitly activated dataset (failing with `no_active_dataset` / `NoActiveDatasetError` / HTTP `503` if none is active), while `as_of = None` with an explicit `dataset_version_id` supports administrative version-pinned inspection (`explicit_version_pinned`). Historical operational reconstruction (`as_of` provided) selects the single latest transition in `dataset_activation_history` ordered strictly by `(recorded_at DESC, id DESC)` (ensuring operational selection and historical reconstruction of the same operational instant always agree, even after authorized backdated replays, while preserving `dataset_activated_at` and `dataset_activation_recorded_at` separately), terminates cleanly on `deactivated` without resurrecting earlier versions, and checks the selected version's `source_published_at`, `acquired_at`, `available_at`, `effective_from`, half-open `effective_until`, and `imported_at` without ever falling back silently to an obsolete superseded version. Explicitly pinned `dataset_version_id` historical queries enforce the same eligibility rules without silent substitution, returning `historical_reference_unavailable` unless `allow_retrospective_reference = True` (`retrospective_modern_extract`, `historical_existence_unproven = True`). Every service call and viewer build pins one single `dataset_version_id` across all nested lookups and routes.
- **Point-in-time observation cutoffs, trusted scope and deterministic ordering:** `assess_observations_context()` requires an explicit trusted `GeographicAssessmentScope` (`case_trace` or explicitly authorized `subject_multi_session`), fails closed on missing scope or cross-tenant/cross-trace/mismatched-subject inputs, validates strict UTC timestamps, filters every observation through `FeatureConsumerBoundary` (`occurred_at <= as_of AND available_at <= as_of`) before any derivation (even under `allow_retrospective_reference = True`), deduplicates identical replays and rejects conflicting logical duplicates on `(tenant_id, source, event_id)`, sorts deterministically by strict total order `(occurred_at, available_at, received_at, tenant_id, source, event_id)`, marks simultaneous network endpoint pairs as `simultaneous_undirected` with canonical symmetric ordering so tie-breaking never implies directional travel, preserves source-scoped attribution (`missing_location_source_event_refs`, `earlier_source`/`later_source`, `origin_source`/`destination_source`), and enforces explicit CPU-first budgets (`DEFAULT_MAX_ASSESSMENT_OBSERVATIONS = 500`, `DEFAULT_MAX_PAIR_ASSESSMENTS = 2,000`) via `GeographicBudgetExceededError` without silent truncation. Low-level `assess_physical_travel_pair()` independently rejects cross-tenant (`TENANT_MISMATCH`) and cross-trace (`TRACE_MISMATCH`) pairs.
- **ADR-13 preservation:** Network endpoints (including `GF-017` Münster and Singapore), VPN/proxy indicators, merchant/ATM/processor records, public landmarks, and available road routes never establish customer physical presence or travel.

## Offline geographical map viewer

`src/geofintrust/geography/viewer.py` serves a strictly read-only local vector/SVG geographical viewer (`GET /v1/geography/viewer`, `/v1/geography/assets/map_viewer.{css,js}`, `/v1/geography/viewer/data`) and a single-file offline HTML export pinned to one dataset version. It enforces a strict Content-Security-Policy (`default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; font-src 'self'`), uses system-safe fonts, makes zero external tile/CDN/font/geocoding requests, renders mandatory attributions visibly, distinguishes physical observation circles and uncertainty radii from network endpoint diamonds, renders unresolved short journeys (`same_snapped_node`, Scenario 5) without fabricating road polylines, and never plots missing coordinates as phantom markers.

---

# Synthetic dataset data card (Release 11)

> **SYNTHETIC DATA NOTICE:** All records, accounts, EUR balances, movement trajectories, observation noise parameters, and controlled incidents produced by the Phase 11 dataset release pipeline (`src/geofintrust/datasets/`) are **100% synthetic**. They contain zero real customer identities, zero real bank accounts, and establish no empirical institutional detection performance or compliance claim.

## Corrected generator 11.1

Generate into a fresh release directory. Verify the observable manifest and both gzip streams against the expected in-memory release. The public revision field carries a synthetic generator label. Replay offsets belong to the private evaluation manifest. The compact replay has 760 chronological training rows, 187 validation rows, 84 calibration rows, 208 test rows and 56 purged rows. The [evaluation register](docs/research/MODEL_EVALUATION_REGISTER.md) shows the additional exclusions for model development.

Group assignments apply to whole episodes. Training, validation and calibration require both adjudication and elapsed embargo by the split cutoff. Chronological test outcomes are retrospective. Regenerate the release before using any split. The original development table below records the earlier generator.

### Evaluation input checks

Use a complete run from the trusted synthetic builder. The evaluation layer checks that both manifests and the private generation offset agree with the configuration. An in-memory digest binds the public and private metadata, both ordered streams, assignments, labels, simulation truth and outcomes. Run this check before reserving subjects or joining evaluation targets in either runner. Rebuild historical runs lacking this evidence. The binding detects mixed components within the controlled builder workflow. Trust in the producer is a separate requirement.

For an emitted release, call `verify_written_partitions` against the known in-memory manifest. The observable directory must contain exactly the two named streams, the canonical manifest and the generated data card. Verification rejects substituted cards, ambiguous JSON, unexpected entries and linked files. The check covers the observable directory. Private evaluation material stays separate.

### Full-scale synthetic release verification

Scale data are recorded in the [corrective review](docs/delivery/PHASE_13_REPORT.md#corrective-review-of-phases-09-through-13). Use the tuple of tenant and subject for all customer-overlap checks. Different tenants can reuse the same local reference. The full in-memory preset yielded 341,818 unique events and 1,000 composite subjects. Ledger and leakage checks passed. Customer and regional row counts come from separate experimental folds and cannot be summed.

### R2c synthetic populations and measured support

The two independent releases passed ledger reconciliation, leakage audits and disjoint event and composite-subject checks. Each population contains 768 synthetic subjects, one paired repetition in each of 48 shards, local-day boundaries at days 8, 11 and 12, a six-hour purge and a 24-hour label embargo. The custom shard ceiling increased from 20 to 48. The original 2,000-customer ceiling still applies. These runs used a 70,000-event ceiling each. Only synthetic research uses the release. All generated observations stayed in memory. The [R2 protocol](docs/research/EVALUATION.md#prospective-synthetic-replay-r2) records the rejected support designs.

| R2c release | All events | Train | Validation | Calibration | Test | Purged |
|---|---:|---:|---:|---:|---:|---:|
| A | 46,957 | 23,570 | 8,912 | 2,341 | 8,960 | 3,174 |
| B | 48,566 | 24,623 | 9,068 | 2,337 | 9,276 | 3,262 |

The next table shows eligible events, positive events and distinct positive episodes after excluding all reserved and scenario histories. For these chronological slices each positive episode belongs to one distinct composite subject. Training includes both classes for supervised objectives. The statistical and reconstruction fits only use eligible benign histories. Neither calibration partition had positives.

| R2c refit | Train | Validation | Calibration | Chronological test | Reserved subjects, all eligible dates |
|---|---:|---:|---:|---:|---:|
| A customer | 12,007 / 162 / 27 | 4,827 / 152 / 38 | 1,284 / 0 / 0 | 4,706 / 304 / 38 | 8,631 / 414 / 78 |
| A region | 4,603 / 54 / 9 | 1,805 / 56 / 14 | 484 / 0 / 0 | 1,817 / 104 / 13 | 30,351 / 1,444 / 243 |
| B customer | 12,117 / 132 / 22 | 4,560 / 156 / 39 | 1,206 / 0 / 0 | 4,652 / 288 / 36 | 8,977 / 420 / 76 |

The regional reservation covers every subject whose home or workplace is in the designated municipality. The generator and approved geographic reference bundle are common. The customer and regional assignments can overlap. Scenario and subject challenges can also overlap. Count their union once in the secondary evaluation. Transfer uses only the 9,276 B final targets including 912 positive events in 96 synthetic episodes across 192 positive composite customers. The same population supplies a separate B refit with different eligibility. All comparison results share the support and selection limitations in the [register](docs/research/MODEL_EVALUATION_REGISTER.md).

### Confirmatory Phase 16 populations (P16-CONF-V1a)

**2027-01-02 UTC · synthetic confirmatory releases.** To evaluate Phase 16 without reusing R2c (`A`/`B`) outcomes, two fresh untouched synthetic populations (`GFT-P16-C` and `GFT-P16-D`) were generated under prospective amendment `P16-CONF-V1a` (`48` shards × `16` customers = `768` synthetic subjects per population, `20` local days `2026-11-01T23:00:00Z` to `2026-11-21T23:00:00Z`, `12`/`3`/`2`/`3`-day chronological splits, `6h` purge, `24h` label embargo, `1` paired replicate per shard, fresh disjoint private seed offsets). Both releases passed `verify_evaluation_binding()`, double-entry EUR ledger reconciliation (`768` accounts, `0` unbalanced journals, `0` negative accounts, `0` orphan reversals, `0` EUR net balance), and all six leakage audits (`all_checks_passed = True`).

| Confirmatory release | Manifest SHA-256 | Observable stream SHA-256 | All events | Train | Validation | Calibration | Test | Purged |
|---|---|---|---:|---:|---:|---:|---:|---:|
| `GFT-P16-C` | `b48de6bc651293ecfd7517f6638f1768dc82fbee2f99877891157d519075578f` | `96a2579a532c10bd91419c154a1f8243c2e85412f6c6072b7824b1c8ad3058d4` | 62,834 | 36,656 | 7,493 | 5,642 | 9,789 | 3,254 |
| `GFT-P16-D` | `0eab5d4fb51046a1e41b9dc177f8f66cfb3bf2225da0ec372f5eab7ed28b10e5` | `319dc3308cccf0f3432bef649f3d620d550c1707bef233d2ec3018ec74a278c2` | 62,642 | 36,742 | 7,235 | 5,644 | 9,706 | 3,315 |

Unlike R2c (which had `0` calibration positives), `P16-CONF-V1a` passed all `16/16` pre-fit support gates including mature calibration positives across every refit (eligible events / positive events / distinct positive episodes):

| P16-CONF-V1a refit | Train | Validation | Calibration | Chronological test | Reserved subjects (all eligible dates) |
|---|---:|---:|---:|---:|---:|
| `C-customer` | 18,988 / 174 / 29 | 3,973 / 136 / 34 | 3,078 / 175 / 35 | 5,243 / 352 / 44 | 12,218 / 479 / 94 |
| `C-region` | 8,050 / 90 / 15 | 1,656 / 64 / 16 | 1,242 / 80 / 16 | 2,187 / 128 / 16 | 39,466 / 1,389 / 233 |
| `D-customer` | 19,037 / 156 / 26 | 3,942 / 160 / 40 | 3,046 / 200 / 40 | 5,163 / 328 / 41 | 12,512 / 475 / 91 |

Frozen transfer (`C->D transfer`) scores `9,706` eligible `GFT-P16-D` test targets (`912` positive events across `96` episodes and `192` positive composite subjects). Disclosed limitation: `PAIR-06` benign lookalikes (`valid_travel_without_fraud`) fall on the calibration embargo boundary, yielding `0` eligible benign events on `non_train_eval` and `C->D transfer` (reported as unsupported); legitimate travellers are supported via `observed_legitimate_travel` (`1,062` / `651` benign events). See [the Phase 16 report](docs/delivery/PHASE_16_REPORT.md) and [EVALUATION.md](docs/research/EVALUATION.md#frozen-phase-16-confirmatory-protocol-p16-conf-v1).

## Dataset identity and scale profiles

| Profile | Config ID | Customers / Shards | Local Days (`Europe/Berlin`) | Chronological Splits (Train / Val / Cal / Test) | Purge / Embargo | Intended use |
|---|---|---:|---:|---|---|---|
| `compact_ci` | `GFT-SYNTH-P11-CI-18C-15D` | `18` / `1` | `15` | `9` / `2` / `1` / `3` days | `4h` / `24h` | Fast deterministic CI regeneration, ledger, partition & leakage verification |
| `dev_baseline` | `GFT-SYNTH-P11-DEV-100C-30D` | `100` / `1` | `30` | `18` / `4` / `3` / `5` days | `12h` / `48h` | Verified Phase 11 baseline measurements (`12,338` observable events in ~`10s` CPU) |
| `full_1000c_90d` | `GFT-SYNTH-P11-FULL-1000C-90D` | `1,000` / `10` | `90` | `54` / `12` / `9` / `15` days | `24h` / `72h` | Full research scale targeting ~`300,000`–`500,000` events streamed across 10 customer-disjoint shards |

Generated dataset partitions (`observable/*.jsonl.gz` and `private_eval/*.jsonl.gz`) stay strictly outside Git under git-ignored local paths (`datasets/generated/` and `datasets/private/`). Any contributor can reproduce the exact byte-for-byte release from reviewed source code using `geofintrust.datasets.release.build_dataset_release()`.

## Historical `dev_baseline` (`GFT-SYNTH-P11-DEV-100C-30D`, `v1.0.0`) summary

| Field | Measured value |
|---|---|
| Contract / Schema version | `ds-1.0` / v`1.0` |
| Source classification | `synthetic` (`synthetic_only = True`) |
| Regional geography dataset | `GEO-NRW-MS-DO@2026.12.30-r1` |
| Observable evaluation stream SHA-256 | `bc79ea81fc196902ab6b9d99b55a35ea9d4f0ec1d840b5861356a671b25953eb` |
| Research-balanced scenario SHA-256 | `2e9eabba1a0313d69ac273db099660bded547f758221315f5a24a26b571aed1e` |
| Total observable events / unique keys | `12,338` / `12,338` (`0` duplicates or conflicts) |
| Research-balanced scenario set | `16` incident episodes / `16` benign lookalike episodes (`0.5000` episode prevalence; `198` events) |
| Documented-prevalence evaluation set | `98` incident events / `12,338` total events (`0.007943` event prevalence); `16` incident episodes / `2,823` total sessions & episodes (`0.005668` episode prevalence) |
| Chronological partitions (events / incidents) | `train`: `7,142` / `8`; `validation`: `1,336` / `2`; `calibration`: `1,063` / `2`; `test`: `1,968` / `3`; `purged`: `829` / `1` |
| Ledger reconciliation | `reconciled = True` (`100` accounts, `1,731` receipts, `1,485` journals: `1,455` settled, `30` reversed, `0` unbalanced, `0` negative customer accounts, `0` orphan reversals, `0` EUR net closing balance) |
| Missingness & availability lag | Missing coords: `418` / `7,091` (`5.89%`); missing device: `94` / `7,091` (`1.33%`); delayed availability: `9,578` / `12,338` (`77.63%`; p50 `4.0s`, p95 `30.0s`, max `180.0s`) |
| Leakage audit | `zero_customer_overlap_in_holdout = True`, `zero_future_events_in_train = True`, `zero_split_incidents_across_partitions = True`, `purge_window_respected = True`, `embargo_window_respected = True`, `zero_truth_in_observable = True` |

## Historical holdout slices (`dev_baseline`)

| Slice | Subjects | Events | Incident episodes | Benign episodes | Train overlap |
|---|---:|---:|---:|---:|---:|
| `customer_disjoint_holdout` (20% hash partition) | 20 | 2,231 | 3 | 2 | 0 |
| `unseen_region_holdout` (`Dortmund`) | 72 | 8,691 | 11 | 13 | 0 |
| `unseen_scenario_holdout` (`PAIR-08` `coordinated_accounts`) | 10 | 38 | 2 | 2 | 0 |
| `new_seed_holdout` | Separate replicate | Measure after generation | Pending | Pending | Unmeasured |

The table above describes the historical preset. R2c measures regional refitting and transfer to an independent release in the [support table](#r2c-synthetic-populations-and-measured-support).

## Public dataset separation, truth isolation and rights

- **Public datasets:** External public datasets (such as PaySim for synthetic payments or LANL for enterprise authentication) remain separate evaluation references and are never identity-joined with GeoFinTrust synthetic customers.
- **Truth isolation:** Private seeds, scenario names, generator flags, exact truth coordinates, event/incident labels, and retrospective outcomes stay isolated in `private_eval/` (`_evaluation_only = True`), strictly separated from `observable/` partitions and rejected by `FeatureConsumerBoundary`.
- **Rights and attributions:** Source code is licensed under Apache-2.0. Licensed regional geography retains its upstream licences and attributions: `Geobasis NRW (dl-de/zero-2-0)`, `© OpenStreetMap contributors (ODbL 1.0)`, and `GeoNames (CC BY 4.0, subset extract)`. See [evaluation protocol](docs/research/EVALUATION.md) and [report protocol](docs/research/REPORT_PROTOCOL.md).

---

# Model evaluation register

**Synthetic review · 2027-01-02 UTC (Phase 16 confirmatory update).** Historical Phase 12–13 compact and R2c synthetic comparison tables are preserved verbatim below. Under [ADR-24](docs/decisions/DECISIONS.md#adr-24--revised-roadmap-scope-deferred-transformer-research-skipped-phases-and-local-only-phase-39-archive), Phase 16 evaluated all five registered implementations on fresh untouched confirmatory populations (`GFT-P16-C` and `GFT-P16-D`, protocol `GFT-BENCH-P16-V1` / `P16-CONF-V1a`) alongside a focused location-uncertainty ablation (`ABL-TCN-*`) and calibration audit (`CAL-*-PLATT-V1`). **`BASE-RULE-TRAVEL-V1`** passed all six predeclared gates `G1`–`G6` and is assigned **`promote-for-lab`** (frozen manifest `8e5edf3cbdf9165c3068a01775b86f194069b50f41f3ab9a7e9af982e8c8435e`, [Phase 16 Model Card](docs/research/MODEL_CARD_PHASE16.md), synthetic lab only). The remaining four registered models (`BASE-STAT-ROBUST-MAD-V1`, `BASE-TAB-LOGREG-V1`, `NEURAL-LSTM-AE-V1`, `NEURAL-CAUSAL-TCN-V1`) and all seven experimental ablation/calibration wrappers are assigned **`retain-for-research`**. All 12 unique model IDs are reconciled below under `T25`. See [PHASE_16_REPORT.md](docs/delivery/PHASE_16_REPORT.md).

## Confirmatory Phase 16 selection (P16-CONF-V1a)

**Confirmatory synthetic study · 2027-01-02 UTC.** Protocol `P16-CONF-V1` failed pre-fit support gates with zero models fitted (`0` calibration positives) and was replaced pre-fit by prospective amendment `P16-CONF-V1a` ([EVALUATION.md](docs/research/EVALUATION.md#frozen-phase-16-confirmatory-protocol-p16-conf-v1), [DATA_CARD_PHASE11.md](docs/research/DATA_CARD_PHASE11.md#confirmatory-phase-16-populations-p16-conf-v1a)), passing `16/16` pre-fit support gates (`GFT-P16-C`: `62,834` events; `GFT-P16-D`: `62,642` events; `T06 = True`, `parity = True`, `sanity = True`; `result_sha256 = 82a63c3240d4700803d1987df7c987acb9fd88fe7c3e36ae3072c57509b9edc4`). Validation operating budget remained `50.0` total alerts per `1,000` benign events; bold workloads exceed `50.0/1k` at the frozen validation threshold.

**Table P16-1. Five-model confirmatory comparison (representatives; all 27 seed rows in [PHASE_16_REPORT.md](docs/delivery/PHASE_16_REPORT.md)).**

| Model ID (rev) | Score semantics | C-cust test AP / W/1k / Ep | C-reg test AP / W/1k / Ep | D-cust test AP / W/1k / Ep | C->D xfer AP / W/1k / Ep | Calibration audit (C-cust test / xfer) | Predeclared Gates (`G1`–`G6`) | Disposition |
|---|---|---|---|---|---|---|---|---|
| `BASE-RULE-TRAVEL-V1` (`12.1`) | `rule_severity` | 0.5712 / 32.51 / 44/44 | 0.5626 / 27.68 / 16/16 | 0.5649 / 29.99 / 41/41 | 0.5717 / 37.41 / 96/96 | Non-probability (inapplicable) | **ALL PASS** (`G1`–`G6`) | **`promote-for-lab`** |
| `BASE-STAT-ROBUST-MAD-V1` (`12.1`) | `unsupervised_anomaly` | 0.7044 / 26.99 / 44/44 | 0.6881 / 22.34 / 16/16 | 0.8241 / **79.63** / 41/41 | 0.6784 / 32.41 / 96/96 | Non-probability (inapplicable) | FAIL `G2` (`D-test 79.63`) | `retain-for-research` |
| `BASE-TAB-LOGREG-V1` (`12.1`) | `uncalibrated_probability` | 0.2278 / 10.84 / 44/44 | 0.2225 / 10.20 / 16/16 | 0.2244 / 9.93 / 40/41 | 0.3921 / 22.63 / 95/96 | Platt degraded Brier (`0.0605->0.0627`, `0.0747->0.0865`) | FAIL `G3`, `G5` | `retain-for-research` |
| `NEURAL-LSTM-AE-V1` (`13.1`) | `unsupervised_anomaly` | 0.3630 / **145.37** / 44/44 | 0.3643 / **149.10** / 16/16 | 0.3816 / **162.77** / 41/41 | 0.3028 / **140.21** / 90/96 | Non-probability (inapplicable) | FAIL `G2`, `G3`, `G4` (VPN FCR `18.95%`) | `retain-for-research` *(unsuitable for lab)* |
| `NEURAL-CAUSAL-TCN-V1` (`13.1`) | `calibrated_probability` via Platt (raw `uncalibrated_probability`) | 0.9423 / **79.94** / 44/44 | 0.7232 / **68.48** / 16/16 | 0.8138 / **58.74** / 41/41 | 0.9421 / **119.63** / 96/96 | Platt PASS: ECE `0.0543->0.0172` / `0.0540->0.0197`; Brier `0.0517->0.0107` / `0.0504->0.0162` | FAIL `G2` (8/9 fits `>50/1k`; `thr=1e-6` saturation) | `retain-for-research` |

**Table P16-2. T25 complete 12-ID model register reconciliation (Phase 16 confirmatory + ablation + calibration).**

| Model ID | Family / Variant | Rev | Scope & Artifact / Calibrator SHA-256 (prefix) | Primary Phase 16 Evidence | Disposition |
|---|---|---:|---|---|---|
| `BASE-RULE-TRAVEL-V1` | Deterministic rule (`rule_severity`) | 12.1 | Frozen lab manifest `8e5edf3c...` · artifact `b2c75dc0...` | Passed `G1`–`G6`; `C-test AP 0.5712`, `xfer AP 0.5717`, `W 27.7–37.4/1k`, `p50 0.96 µs` | **`promote-for-lab`** |
| `BASE-STAT-ROBUST-MAD-V1` | Statistical (`unsupervised_anomaly`) | 12.1 | Artifact `531402b3...` | Failed `G2` (`D-test 79.63/1k`); `C-test AP 0.7044`, `xfer AP 0.6784`, `p50 7.71 µs` | `retain-for-research` |
| `BASE-TAB-LOGREG-V1` | Classical tabular (`uncalibrated_probability`) | 12.1 | Artifact `da0689ed...` · cal `c78e3278...` | Failed `G3` (rec `0.12–0.21`) & `G5` (Brier degraded); `C-test AP 0.2278` | `retain-for-research` |
| `NEURAL-LSTM-AE-V1` | Sequence autoencoder (`unsupervised_anomaly`) | 13.1 | Artifact `b0cc12b5...` (rep seed `1301`) | Failed `G2` (`138.6–177.1/1k`), `G3` (`AP < 0.40`), `G4` (VPN FCR `18.95%` / `10.01%`) | `retain-for-research` *(unsuitable for lab)* |
| `NEURAL-CAUSAL-TCN-V1` | Causal multi-label TCN (`calibrated_probability` via Platt) | 13.1 | Artifact `cd19e1e0...` (rep seed `1302`) · cal `0cd8f857...` | Failed `G2` (`58.7–119.6/1k`, `thr=1e-6`); highest AP (`0.9423` / `0.9421`); Platt PASS | `retain-for-research` |
| `ABL-TCN-NO-GEO-V1` | Ablation Variant A (`43` dims, no geo) | 13.1 | Rep seed `1302` (`0.0` geo leakage, `0.0` causal diff) | `C-test AP 0.8904`, `xfer AP 0.9240`; matched-recall `gap=0` on 3/3 seeds (`VPN FCR 0.54%`) | `retain-for-research` |
| `ABL-TCN-OBS-GEO-ONLY-V1` | Ablation Variant B (`46` dims, obs geo only) | 13.1 | Rep seed `1301` (`0.0` uncert leakage, `0.0` causal diff) | `C-test AP 0.9416`, `xfer AP 0.9456`; matched-recall `thr=0.0` collapse on 2/3 seeds confounded by 6-decimal quantization (`H-02`) | `retain-for-research` |
| `ABL-TCN-GEO-UNCERT-V1` | Ablation Variant C (`59` dims, geo + uncertainty) | 13.1 | Rep seed `1302` (exact match to `NEURAL-CAUSAL-TCN-V1`) | `C-test AP 0.9423`, `xfer AP 0.9421`; lower missing-GPS FCR vs B, overlapping VPN/mobile CIs; matched-recall B-vs-C inconclusive (`H-02`) | `retain-for-research` |
| `ABL-TCN-NO-DEVICE-V1` | Ablation Variant D1 (`51` dims, no device) | 13.1 | Rep seed `1301` (`0.0` device leakage, `0.0` causal diff) | Largest AP drop (`C-test AP 0.5882–0.7150`, `xfer AP 0.6761–0.8178`); strong device dependence | `retain-for-research` |
| `ABL-TCN-NO-FINANCIAL-V1` | Ablation Variant D2 (`45` dims, no financial) | 13.1 | Rep seed `1303` (`0.0` financial leakage, `0.0` causal diff) | High seed variance (`C-test AP 0.5417–0.9531`, rep `0.8773`, `xfer AP 0.8762`) | `retain-for-research` |
| `CAL-TAB-LOGREG-PLATT-V1` | Post-hoc Platt wrapper (`BASE-TAB-LOGREG-V1`) | 16.0 | Calibrator `c78e3278...` (`a=0.0000`, `b=-2.8060`) | Calibration-only fit (`n=3,078`, `175` pos); cut ECE (`0.0587->0.0101`) but degraded Brier (`0.0605->0.0627`) | `retain-for-research` |
| `CAL-CAUSAL-TCN-PLATT-V1` | Post-hoc Platt wrapper (`NEURAL-CAUSAL-TCN-V1`) | 16.0 | Calibrator `0cd8f857...` (`a=3.1893`, `b=39.8827`) | Calibration-only fit (`n=3,078`, `175` pos); cut test/xfer ECE (`0.0172`/`0.0197`) & Brier (`0.0107`/`0.0162`) | `retain-for-research` |

## Historical corrected protocol (Phases 12–13)

**Synthetic review · 2026-12-31 UTC.** The corrections to split membership, alert selection, average precision and sequence training invalidate the original Phase 12–13 compact comparison. Historical trial settings, subgroup counts and negative results remain in the [baseline report](docs/delivery/PHASE_12_REPORT.md) and [sequence report](docs/delivery/PHASE_13_REPORT.md). As of 2027-01-01 UTC the owner accepted the Phase 12–13 synthetic research decisions.

### Corrected compact protocol

Run `bench-1.1` on the Phase 11 compact fixture using the default Phase 12 protocol and the Phase 13 default three-seed CPU configuration. Keep validation and calibration out of aggregate evaluation. Reserve customer and scenario participants throughout model selection. Use the same target events and the validation operating budget across all five candidates. The [evaluation protocol](docs/research/EVALUATION.md) defines eligibility and score handling.

The synthetic compact release contains 1,295 events. After purges and participant reservations, training had 365 events with 6 positives, validation had 102 with 4 positives, and chronological testing had 103 with 8 positives. Counts refer to events, including multiple events from one episode. Average precision is the sum of precision times the increase in recall over distinct score thresholds. The test prevalence is 8/103.

## R2c supported synthetic comparison

**Synthetic replay · 2026-12-31 UTC.** See the [experiment design](docs/research/EVALUATION.md#prospective-synthetic-replay-r2) for the frozen selection procedure and all three rejected support designs. The [data card](docs/research/DATA_CARD_PHASE11.md#r2c-synthetic-populations-and-measured-support) gives the support and leakage checks for the two populations. Changing the design in response to counts was disclosed before training. The measured distribution concentrates test positives in a single scheduled pair for the development-eligible chronological tests. All five candidates remain research comparisons. Independent technical review passed with limitations. See the [closure evidence](docs/delivery/PHASE_13_REPORT.md#synthetic-research-closure).

**Table R2c-1. Chronological event detection at validation cutoffs.** A customer, A region and B customer are separate fits on their own eligible histories. Chronological test support is 304/4,706, 104/1,817 and 288/4,652 respectively. Transfer uses the A customer fits and frozen thresholds on all eligible B final targets including 912/9,276 positives. B contributes causal history only for its own scores. The B refit and transfer comparisons share some target events and have different denominators.

Travel, MAD and Logistic refer to the three registered baselines. LSTM and TCN runs use all three initializations in configuration order. A dagger marks the median validation AP representative. Validation F1 and initialization order break ties. Validation and test workload columns count **all alerts per 1,000 benign events**. Bold values exceed the validation limit of 50 after freezing the threshold. On the B chronological test the representative TCN recovered 169/288 positives and issued 28 false alerts. The comparison with the frozen transfer result combines a change in training population with a change in event mix.

AP is stepwise average precision with score ties grouped. TP and FP count positive detections and false alerts. Subtract TP from the positive count for misses and FP from benign support for correct rejections. Descriptive 95% AP intervals use the protocol's 200 requested bootstrap draws by composite subject. Draws without metric support are omitted. The independent replay supplied the previously omitted B customer and frozen transfer neural intervals. All 200 draws supported AP, precision and recall on the reported chronological, reserved and transfer slices. Repeated neural fits use the same test observations. Some episodes involve several subjects. Formal statistical superiority remains untested.

| Fit and model | Validation workload | AP | TP | FP | Precision | Recall | Test workload | 95% AP interval |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| A customer · Travel | 21.0 | 0.5418 | 129 | 35 | 0.787 | 0.424 | 37.26 | 0.492–0.589 |
| A customer · MAD | 7.9 | 0.4043 | 41 | 4 | 0.911 | 0.135 | 10.22 | 0.345–0.441 |
| A customer · Logistic | 19.7 | 0.2899 | 37 | 60 | 0.381 | 0.122 | 22.04 | 0.240–0.338 |
| A customer · LSTM1 | 15.8 | 0.2917 | 39 | 38 | 0.506 | 0.128 | 17.49 | 0.213–0.366 |
| A customer · LSTM2 | 49.8 | 0.2576 | 128 | 445 | 0.223 | 0.421 | **130.17** | 0.180–0.345 |
| A customer · LSTM3† | 49.2 | 0.2816 | 96 | 200 | 0.324 | 0.316 | **67.24** | 0.213–0.375 |
| A customer · TCN1† | 33.6 | 0.6989 | 201 | 47 | 0.810 | 0.661 | **56.34** | 0.650–0.743 |
| A customer · TCN2 | 41.7 | 0.6150 | 191 | 38 | 0.834 | 0.628 | **52.02** | 0.583–0.642 |
| A customer · TCN3 | 25.9 | 0.6593 | 190 | 41 | 0.823 | 0.625 | **52.48** | 0.609–0.700 |
| A region · Travel | 22.3 | 0.5188 | 42 | 12 | 0.778 | 0.404 | 31.52 | 0.442–0.586 |
| A region · MAD | 7.4 | 0.3799 | 16 | 1 | 0.941 | 0.154 | 9.92 | 0.298–0.434 |
| A region · Logistic | 10.9 | 0.2571 | 8 | 2 | 0.800 | 0.077 | 5.84 | 0.185–0.323 |
| A region · LSTM1† | 27.4 | 0.1638 | 13 | 38 | 0.255 | 0.125 | 29.77 | 0.079–0.262 |
| A region · LSTM2 | 46.9 | 0.2274 | 21 | 47 | 0.309 | 0.202 | 39.70 | 0.107–0.363 |
| A region · LSTM3 | 48.6 | 0.2413 | 24 | 67 | 0.264 | 0.231 | **53.12** | 0.128–0.341 |
| A region · TCN1† | 13.2 | 0.7134 | 31 | 4 | 0.886 | 0.298 | 20.43 | 0.556–0.803 |
| A region · TCN2 | 45.7 | 0.7532 | 71 | 35 | 0.670 | 0.683 | **61.88** | 0.667–0.835 |
| A region · TCN3 | 42.3 | 0.7661 | 77 | 47 | 0.621 | 0.740 | **72.39** | 0.646–0.858 |
| B customer · Travel | 19.3 | 0.5243 | 113 | 30 | 0.790 | 0.392 | 32.77 | 0.472–0.573 |
| B customer · MAD | 7.9 | 0.4239 | 58 | 3 | 0.951 | 0.201 | 13.98 | 0.372–0.469 |
| B customer · Logistic | 19.1 | 0.2746 | 34 | 38 | 0.472 | 0.118 | 16.50 | 0.221–0.335 |
| B customer · LSTM1 | 33.2 | 0.1753 | 27 | 51 | 0.346 | 0.094 | 17.87 | 0.117–0.259 |
| B customer · LSTM2† | 41.3 | 0.1986 | 31 | 85 | 0.267 | 0.108 | 26.58 | 0.133–0.290 |
| B customer · LSTM3 | 21.8 | 0.2223 | 29 | 27 | 0.518 | 0.101 | 12.83 | 0.130–0.314 |
| B customer · TCN1 | 25.9 | 0.5936 | 167 | 63 | 0.726 | 0.580 | **52.70** | 0.532–0.639 |
| B customer · TCN2† | 19.8 | 0.6148 | 169 | 28 | 0.858 | 0.587 | 45.14 | 0.584–0.637 |
| B customer · TCN3 | 11.6 | 0.5506 | 157 | 15 | 0.913 | 0.545 | 39.41 | 0.504–0.588 |
| Transfer · Travel | A fixed | 0.5504 | 313 | 39 | 0.889 | 0.343 | 42.09 | 0.522–0.580 |
| Transfer · MAD | A fixed | 0.3913 | 91 | 3 | 0.968 | 0.100 | 11.24 | 0.362–0.421 |
| Transfer · Logistic | A fixed | 0.4746 | 190 | 229 | 0.453 | 0.208 | **50.10** | 0.453–0.498 |
| Transfer · LSTM1 | A fixed | 0.2092 | 52 | 102 | 0.338 | 0.057 | 18.41 | 0.167–0.256 |
| Transfer · LSTM2 | A fixed | 0.1931 | 288 | 1213 | 0.192 | 0.316 | **179.46** | 0.157–0.233 |
| Transfer · LSTM3† | A fixed | 0.2076 | 243 | 716 | 0.253 | 0.266 | **114.66** | 0.168–0.251 |
| Transfer · TCN1† | A fixed | 0.5290 | 446 | 212 | 0.678 | 0.489 | **78.67** | 0.484–0.569 |
| Transfer · TCN2 | A fixed | 0.4212 | 377 | 167 | 0.693 | 0.413 | **65.04** | 0.375–0.454 |
| Transfer · TCN3 | A fixed | 0.4305 | 370 | 227 | 0.620 | 0.406 | **71.38** | 0.382–0.479 |

**Table R2c-2. Reserved histories across eligible dates.** Each cell gives AP, detected positives and false alerts. Neural columns use validation representatives. The independent replay supplied the previously missing customer neural cells.

The A region reservation contains 1,444 positives among 30,351 targets. It excludes the entire histories of people with a home or workplace in the reserved municipality from fitting and threshold selection. The separate customer reservations contain 414 positives among 8,631 A events and 420 among 8,977 B events. These slices include earlier observations and share some events with other challenges. Each fit excludes its reserved subjects from training, threshold selection and calibration.

| Reserved slice | Travel | MAD | Logistic | LSTM | TCN |
|---|---|---|---|---|---|
| A region | 0.3414 · 535 · 503 | 0.2956 · 190 · 77 | 0.2367 · 374 · 416 | 0.0943 · 74 · 892 | 0.3639 · 387 · 356 |
| A customer | 0.3511 · 157 · 141 | 0.3588 · 58 · 14 | 0.2530 · 120 · 270 | 0.1392 · 93 · 460 | 0.3882 · 183 · 265 |
| B customer | 0.3786 · 160 · 153 | 0.2998 · 57 · 42 | 0.2748 · 160 · 310 | 0.1061 · 39 · 585 | 0.5413 · 244 · 217 |

**Independent replay · 2027-01-01 UTC.** A separate automated reviewer rebuilt populations A and B, refitted all five candidates under the frozen protocol and compared all 36 rows of Table R2c-1 with the published values. AP, confusion counts, precision, recall and alert workload matched to the displayed precision. Previously recorded intervals also agreed. The rerun supplies the missing intervals, family results, reserved customer cells and [loss measurements](docs/research/MODEL_CARD_PHASE13.md#independent-r2c-fit-diagnostics). The comparison uses synthetic events only.

**Table R2c-3. Incident detection in the combined secondary slice.** Each entry gives detected episodes divided by eligible episodes. Independent technical review regenerated both denominator tables on 2027-01-01 UTC. Columns represent identity compromise, suspicious session, new payee, inconsistent device observations, unusual transfer activity and coordinated accounts. An episode counts as detected if any eligible event triggers. The account-group head had no positive training targets. Detection here uses the overall event score. The pooled slice includes chronological test cases, reserved subjects and unseen-scenario events once each. Reserved histories can predate the chronological test. Groups overlap.

| Refit and model | Identity | Session | Payee | Device | Amount | Group |
|---|---:|---:|---:|---:|---:|---:|
| A customer Travel | 20/20 | 15/15 | 128/128 | 11/11 | 96/96 | 48/48 |
| A customer MAD | 12/20 | 10/15 | 63/128 | 11/11 | 39/96 | 13/48 |
| A customer Logistic | 19/20 | 10/15 | 126/128 | 10/11 | 95/96 | 48/48 |
| A customer LSTM3 | 2/20 | 5/15 | 84/128 | 1/11 | 75/96 | 42/48 |
| A customer TCN1 | 16/20 | 10/15 | 124/128 | 7/11 | 96/96 | 48/48 |
| A region Travel | 67/67 | 58/60 | 197/199 | 35/35 | 96/96 | 48/48 |
| A region MAD | 44/67 | 32/60 | 120/199 | 34/35 | 41/96 | 13/48 |
| A region Logistic | 60/67 | 19/60 | 158/199 | 28/35 | 79/96 | 48/48 |
| A region LSTM1 | 8/67 | 2/60 | 28/199 | 2/35 | 17/96 | 10/48 |
| A region TCN1 | 58/67 | 17/60 | 149/199 | 26/35 | 87/96 | 41/48 |
| B customer Travel | 23/23 | 15/15 | 130/130 | 6/6 | 96/96 | 48/48 |
| B customer MAD | 11/23 | 9/15 | 72/130 | 6/6 | 50/96 | 12/48 |
| B customer Logistic | 23/23 | 9/15 | 128/130 | 6/6 | 94/96 | 48/48 |
| B customer LSTM2 | 11/23 | 0/15 | 35/130 | 0/6 | 23/96 | 8/48 |
| B customer TCN2 | 21/23 | 5/15 | 126/130 | 4/6 | 96/96 | 48/48 |

**Table R2c-3a. False alerts on the same pooled slice.** Each entry gives challenged benign events divided by eligible benign events. Only the validation representative is shown for each neural model. A dash means no eligible benign events. The familiar-device compromise slice contains only incident events. The valid travel slice is empty in this design. Neither slice can estimate a false-alert rate. Rows overlap across subgroups and the three separate fits reuse some of the same observations.

| Refit and model | Established VPN | Missing GPS | Cold start | Familiar compromise | Valid travel | New payee |
|---|---:|---:|---:|---:|---:|---:|
| A customer Travel | 1/1288 | 176/11010 | 0/770 | — | — | 112/1566 |
| A customer MAD | 5/1288 | 18/11010 | 0/770 | — | — | 0/1566 |
| A customer Logistic | 23/1288 | 323/11010 | 7/770 | — | — | 4/1566 |
| A customer LSTM3 | 76/1288 | 551/11010 | 1/770 | — | — | 73/1566 |
| A customer TCN1 | 10/1288 | 299/11010 | 0/770 | — | — | 35/1566 |
| A region Travel | 1/2667 | 515/25951 | 0/1973 | — | — | 316/3866 |
| A region MAD | 26/2667 | 76/25951 | 0/1973 | — | — | 0/3866 |
| A region Logistic | 109/2667 | 397/25951 | 4/1973 | — | — | 18/3866 |
| A region LSTM1 | 229/2667 | 818/25951 | 0/1973 | — | — | 103/3866 |
| A region TCN1 | 50/2667 | 336/25951 | 4/1973 | — | — | 10/3866 |
| B customer Travel | 0/1425 | 183/11304 | 0/802 | — | — | 113/1654 |
| B customer MAD | 11/1425 | 38/11304 | 0/802 | — | — | 0/1654 |
| B customer Logistic | 51/1425 | 325/11304 | 11/802 | — | — | 8/1654 |
| B customer LSTM2 | 320/1425 | 738/11304 | 96/802 | — | — | 86/1654 |
| B customer TCN2 | 31/1425 | 222/11304 | 5/802 | — | — | 40/1654 |

The LSTM produced 551 false alerts among 11,010 benign A customer observations without GPS and 818 among 25,951 in the regional fit. The travel rule produced 176 and 515 respectively. Missing GPS is a broad indicator of data availability. These counts describe the synthetic replay and cannot establish the effect of removing GPS on the same history.

### Compact controls and adverse findings

**Table R2c-4. Separate diagnostic on the compact fixture.** Each entry is false alerts over eligible benign events in the secondary union. Neural rows use the validation representative. Supports are small and overlapping. The familiar-device and legitimate-travel groups were empty. Cold-start had zero positives. Retain the finding that all six sequence models missed every compact test positive. The diagnostic uses the corrected defaults on the Phase 11 compact fixture in the same CPU research environment. Latency is the runner's median model-only single-event measurement, excluding feature construction and service overhead.

| Model | Established VPN | Missing GPS | Cold-start | New beneficiary | Fit seconds | Median µs/event |
|---|---:|---:|---:|---:|---:|---:|
| Travel | 0/54 | 4/330 | 0/20 | 4/52 | 0.0004 | 0.53 |
| MAD | 0/54 | 0/330 | 0/20 | 0/52 | 0.0039 | 4.03 |
| Logistic | 2/54 | 10/330 | 0/20 | 0/52 | 0.2070 | 7.19 |
| LSTM | 0/54 | 0/330 | 0/20 | 0/52 | 1.0367 | 333.15 |
| TCN | 0/54 | 0/330 | 0/20 | 0/52 | 2.6445 | 469.82 |

Run `run_phase12_benchmark` and `run_phase13_benchmark` using the compact fixture and take `subgroups` in the registered order. The [R2c replay](docs/research/EVALUATION.md#replay-of-r2c) returns every supported fold, including both reserved customer slices, family counts, uncertainty records, operating thresholds and subgroup denominators. The distributions and roles are synthetic. Restricted memberships, repeated targets and scheduled episodes prevent an operational performance claim. The following tables describe the compact and earlier development trials.

## Historical compact model summary

| Model | Revision | Test average precision | Detected positives of 8 | False alerts among 95 benign events |
|---|---|---:|---:|---:|
| `BASE-RULE-TRAVEL-V1` | 12.1 | 0.586792 | 3 | 1 |
| `BASE-STAT-ROBUST-MAD-V1` | 12.1 | 0.473565 | 3 | 0 |
| `BASE-TAB-LOGREG-V1` | 12.1 | 0.072789 | 0 | 4 |
| `NEURAL-LSTM-AE-V1` | 13.1 | 0.365300 in each run | 0 in each run | 0 in each run |
| `NEURAL-CAUSAL-TCN-V1` | 13.1 | 0.183155, 0.102775, 0.874441 | 0 in each run | 5, 0, 0 |

## Uncertainty and unsupported comparisons

The combined evaluation pool contains 420 events with 24 positives. It includes the chronological test, customer holdout and unseen scenario, with each row counted once. It can include earlier dates than the training cutoff for reserved subjects. This secondary pool cannot establish future performance. The following intervals use the default 200 composite-subject bootstrap draws. Replicates without support for a metric are excluded from that interval. Participants in the same episode can be dependent. Repeated neural fits use the same test observations.

| Model | Pooled average precision | 95% interval by run |
|---|---|---|
| Travel rule | 0.381530 | 0.114–0.603 |
| Robust MAD | 0.369338 | 0.295–0.484 |
| Logistic | 0.268854 | 0.110–0.506 |
| LSTM | 0.166549, 0.194266, 0.192513 | 0.037–0.393, 0.032–0.360, 0.023–0.432 |
| TCN | 0.322720, 0.109887, 0.339535 | 0.088–0.781, 0.042–0.373, 0.163–0.734 |

The 100-customer, 30-day development run had 12,338 events. Its eligible train slice had 5,090 events and 25 positives. Validation had 932 events and zero positives. Chronological testing had 1,378 events and zero positives. All five models disabled alerts. Detection recall and ranking comparisons are unsupported on this chronological test. The negative result is retained. The corrected experiment is retrospective and requires an independent, prospectively frozen replay before any selection.

## Compact comparison conditions and disposition

The review budget is 50 alerts per 1,000 benign validation events. The travel and robust MAD baselines each compare three prespecified values. Logistic regression compares four regularization strengths on a fixed training schedule. The sequence models use the default windows, fixed epoch budgets and three fixed initializations. The selection procedure chooses a threshold before evaluation, including the option to disable alerts. The neural rows are in execution order. Development and compact results have separate denominators.

The comparison uses the travel rule and robust MAD at the same validation budget. The tables above document the measured outcomes. The implementation and synthetic replay passed with limitations. Record this as a negative or limited result. R2c provides a fresh release with supported chronological validation and testing. The independent synthetic implementation review passed with limitations on 2027-01-01 UTC. All model promotion gates remain closed. The previous revision remains documented in the phase reports.

## Model record — BASE-RULE-TRAVEL-V1

**Travel rule.** Apply a deterministic travel and session rule to independently supported physical locations (`score_semantics = "rule_severity"`, non-probability). On the historical compact fixture, the single false alarm and five missed events prevented an operating claim. Under Phase 16 confirmatory `P16-CONF-V1a`, `BASE-RULE-TRAVEL-V1` (`speed_threshold_mps = 35.0`, `threshold = 0.4`) passed all six predeclared gates `G1`–`G6` (`C-test AP 0.5712`, `xfer AP 0.5717`, `W 27.68–37.41/1k`, `100%` episode recall across all four slices and unseen `PAIR-08`, `p50 0.96 µs`) and is assigned **`promote-for-lab`** (frozen synthetic-lab manifest `8e5edf3cbdf9165c3068a01775b86f194069b50f41f3ab9a7e9af982e8c8435e`; see [MODEL_CARD_PHASE16.md](docs/research/MODEL_CARD_PHASE16.md)).

## Model record — BASE-STAT-ROBUST-MAD-V1

**Robust MAD.** Fit medians, scaled median absolute deviations and discrete surprise on benign training histories (`score_semantics = "unsupervised_anomaly"`, non-probability). Under Phase 16 confirmatory `P16-CONF-V1a`, it achieved higher mean confirmatory AP (`0.7238`) and very low benign FCR (`<= 0.07%`) on `C-customer`/`transfer`, but breached the `<= 50/1k` alert budget on `D-customer` (`79.63/1k`, failing `G2`) and had low `identity_compromise` (`3/34`) and `inconsistent_device_observations` (`1/25`) recall on `C-customer`. Disposition: **`retain-for-research`**.

## Model record — BASE-TAB-LOGREG-V1

**Logistic regression.** Fit a regularized linear model to observable tabular signals and missingness indicators (`score_semantics = "uncalibrated_probability"`). Under Phase 16 confirmatory `P16-CONF-V1a`, it stayed within alert budget (`9.93–22.63/1k`) but failed `G3` (event recall `0.122–0.209`, AP `0.2225–0.3921`) and `G5` (`CAL-TAB-LOGREG-PLATT-V1` collapsed to slope `0.0` and degraded Brier `0.0605 -> 0.0627` on test and `0.0747 -> 0.0865` on transfer). Disposition: **`retain-for-research`**.

## Model record — NEURAL-LSTM-AE-V1

**Masked LSTM autoencoder.** Reconstruct observed values on eligible benign histories (`score_semantics = "unsupervised_anomaly"`, non-probability). Under Phase 16 confirmatory `P16-CONF-V1a`, it failed three predeclared gates: `G2` (`138.6–177.1/1k` across all 9 fits with `460–1,072` false alerts), `G3` (`AP 0.303–0.382 < 0.40`), and `G4` (VPN FCR `18.95%`/`10.01%`, mobile FCR `6.49%`/`9.26%`, legitimate-travel FCR `6.50%`/`8.45%`). Unsuitable for lab promotion; retained only as a pre-frozen post-Phase-32 comparator (`mean AP 0.3529 >= 0.25`). Disposition: **`retain-for-research`**.

## Model record — NEURAL-CAUSAL-TCN-V1

**Causal TCN.** Predict incident presence and supported concurrent threat families using left-padded temporal convolutions (raw `uncalibrated_probability`; `calibrated_probability` only via `CAL-CAUSAL-TCN-PLATT-V1`). Under Phase 16 confirmatory `P16-CONF-V1a`, it achieved the strongest confirmatory discrimination (`C-test AP 0.9423`, `xfer AP 0.9421`, `p50 884.6 µs`), passed `G1`, `G3`, `G4` (all supported subgroup FCRs `<= 1.75%`), `G5` (Platt calibration reduced ECE `0.0543 -> 0.0172` and Brier `0.0517 -> 0.0107`), and `G6`, and hosted the 5-variant × 3-seed location-uncertainty ablation (`0.0` causal diff across all 15 runs). However, it failed `G2` (`58.7–119.6/1k` on 8/9 fits) and showed severe logit overfitting (`val BCE 5.75–15.41`, `thr = 1e-6`, `D-cust` seed `1301` dropping to `AP = 0.3051`). Disposition: **`retain-for-research`**.

---

# Neural sequence model card (Phase 13)

This model card documents the Phase 13 CPU-only neural sequence models (`NEURAL-LSTM-AE-V1` and `NEURAL-CAUSAL-TCN-V1`) under the [deep learning design](docs/research/DEEP_LEARNING.md), [evaluation protocol](docs/research/EVALUATION.md), and [model evaluation register](docs/research/MODEL_EVALUATION_REGISTER.md). All results are strictly **synthetic** (zero real customer data, zero empirical institutional detection claims).

## Intended use, owner and unsupported uses

- **Intended use:** Controlled synthetic research comparison of unsupervised recurrent reconstruction (`NEURAL-LSTM-AE-V1`) versus supervised causal dilated convolution (`NEURAL-CAUSAL-TCN-V1`) over matched 32-event point-in-time histories against Phase 12 rule, statistical, and tabular baselines.
- **Accountable role:** ML Research Owner / Independent Model Reviewer (synthetic phase).
- **Unsupported uses:** Production payment blocking, autonomous account freezing, identity verification overrides, calibrated fraud-probability reporting without Phase 16 calibration, or inference on real institutional customer feeds.

## Input rights, synthetic assumptions and source coverage

- **Dataset:** Synthetic Phase 11 release `GFT-SYNTH-P11-DEV-100C-30D` ([Data Card](docs/research/DATA_CARD_PHASE11.md)) combining synthetic customer/banking/observation/incident streams with licensed public regional NRW geography (`dl-de/zero-2-0`, `ODbL-1.0`, `CC-BY-4.0`).
- **Observable-only boundary:** Inputs derive exclusively from `PointInTimeFeatureVector` (`feat-1.0`) admitted by `FeatureConsumerBoundary` with zero truth fields, zero future outcomes, and explicit missing/inapplicable masks.

## Corrected training and replay

Revision 13.1 uses sequences of 32 events and profiles lengths 32 and 64 before the matched training run. Histories use one tenant and subject. Occurrence and availability must both precede or equal the target cutoff. The scaler uses benign training observations. The LSTM uses benign training windows with explicit observation and padding masks. The TCN uses all eligible training labels. Each time step normalizes its own channels to preserve the causal prefix.

The default CPU-only run uses three fixed training seeds. The representative run is the median validation average precision with validation F1 and seed as tie breakers. The v2 JSON manifest binds the full inference configuration, scaler, threshold and exact weights. Only artifacts from the corrected implementation can be loaded. The digest checks consistency. Artifact origin requires separate verification.

### Corrected CPU control measurements

The corrected compact replay used the default configuration for all six fits and a separate separable fixture. Both evaluation average precisions and the TCN multilabel mean reached 1.0 on the separable fixture. Its maximum earlier-output change was zero. Weight restoration and modified-payload rejection passed. These checks cover implementation behavior.

| Compact run in fixed order | Initial training loss | Final training loss | Final validation loss | Peak process MiB |
|---|---:|---:|---:|---:|
| LSTM 1 | 0.923465 | 0.474340 | 0.550819 | 486.67 |
| LSTM 2 | 0.931570 | 0.445437 | 0.548783 | 486.67 |
| LSTM 3 | 0.916811 | 0.496144 | 0.563263 | 486.74 |
| TCN 1 | 1.034139 | 0.000677 | 5.757988 | 486.67 |
| TCN 2 | 1.181707 | 0.001091 | 5.770548 | 486.67 |
| TCN 3 | 0.981531 | 0.001409 | 5.419989 | 488.99 |

The compact profile used 365 training targets. At 32 and 64 steps, traced peaks were 10.48 and 20.53 MiB, and the respective LSTM and TCN one-epoch times were 0.128/0.219 and 0.171/0.318 seconds. Timing includes shared-workload variation and provides no service-level guarantee. Replay with `run_phase13_benchmark` on the default compact fixture. The compact test missed all eight positives across all six fits. TCN run 1 generated five false alerts. The 32-step setting stayed fixed for R2c.

### R2c neural duration and inference variability

The [supported comparison](docs/research/MODEL_EVALUATION_REGISTER.md#r2c-supported-synthetic-comparison) covers 18 sequence fits with validation-only operating points, 32-step histories, 12 LSTM epochs and 14 TCN epochs. Each fit used the same batch size of 32. The runner profiled 512 training targets per fold. One-epoch times are in seconds with LSTM first and TCN second. Times include shared-workload variation.

| Fold | 32 steps, seconds | 64 steps, seconds | Neural runner including three runs of each architecture |
|---|---:|---:|---:|
| A customer including transfer scoring | 0.15 / 0.30 | 0.23 / 0.43 | 469.5 s |
| A regional refit | 0.13 / 0.29 | 0.22 / 0.40 | 254.8 s |
| B customer refit | 0.16 / 0.30 | 0.22 / 0.42 | 447.9 s |

The A customer LSTM training loops took 29.73–35.99 seconds and TCN loops took 81.99–90.43 seconds. Regional LSTM loops took 11.66–12.97 seconds and TCN loops 33.14–33.57 seconds. In the A customer comparison the representative median model-only inference times were 452 and 473 microseconds per event respectively. Regional values were 330 and 465. Peak process memory and losses above refer to the compact control. The aggregate R2c extract retained profile times, event detections and ranking measures. Use the [replay procedure](docs/research/EVALUATION.md#replay-of-r2c) for additional diagnostics.

Across chronological tests, changing only initialization produced TCN recalls of 62.5–66.1% in A customer, 29.8–74.0% in A region and 54.5–58.7% in B customer. On frozen transfer all three TCN runs exceeded the validation workload limit. The reserved coordinated-accounts family has no positive training targets. Calibration lacks positive outcomes after eligibility checks. The corrected scores support synthetic research only.

### Independent R2c fit diagnostics

**2027-01-01 UTC · synthetic CPU-only review.** These measurements come from a fresh run of the [supported comparison](docs/research/EVALUATION.md#replay-of-r2c). Each number after an architecture name identifies its position in the fixed configuration order. The same initialization order applies across folds. Frozen transfer reuses the A customer fit and has no separate training loss.

The LSTM reconstruction objective combines masked smooth L1 with binary cross-entropy weighted by 0.75. Its initial value covers all eligible benign training windows. The TCN uses positive-class-weighted binary cross-entropy, averaged over active outputs and rows. The overall event output is always active. Family outputs without positive training support receive zero weight. The TCN initial value covers the first 512 eligible targets or the entire training slice when smaller.

The last training value averages minibatch losses during the final epoch. The validation value uses the resulting weights on eligible validation histories. Each architecture has its own objective and scale. Use the three columns to interpret one training run at a time.

| Refit | Run | Initial training loss | Final training loss | Final validation loss |
|---|---|---:|---:|---:|
| A customer | LSTM 1 | 0.910706 | 0.327272 | 0.472676 |
| A customer | LSTM 2 | 0.916871 | 0.314794 | 0.465177 |
| A customer | LSTM 3 | 0.902917 | 0.338012 | 0.482959 |
| A customer | TCN 1 | 0.651765 | 0.001362 | 9.827760 |
| A customer | TCN 2 | 0.772113 | 0.008476 | 11.299335 |
| A customer | TCN 3 | 0.555839 | 0.004382 | 10.699281 |
| A region | LSTM 1 | 0.905728 | 0.373993 | 0.497889 |
| A region | LSTM 2 | 0.911275 | 0.370463 | 0.498707 |
| A region | LSTM 3 | 0.897980 | 0.387643 | 0.499627 |
| A region | TCN 1 | 0.651109 | 0.000047 | 6.522230 |
| A region | TCN 2 | 0.754331 | 0.000052 | 7.208941 |
| A region | TCN 3 | 0.565669 | 0.000071 | 6.389174 |
| B customer | LSTM 1 | 0.908700 | 0.319670 | 0.468890 |
| B customer | LSTM 2 | 0.915360 | 0.329046 | 0.468010 |
| B customer | LSTM 3 | 0.900613 | 0.343761 | 0.474745 |
| B customer | TCN 1 | 0.652580 | 0.018968 | 12.079185 |
| B customer | TCN 2 | 0.768065 | 0.008171 | 14.159358 |
| B customer | TCN 3 | 0.550473 | 0.002347 | 13.856885 |

All 18 fits reduced their training objective. All nine convolutional fits ended with validation loss above six and training loss below 0.02. On customer A the first convolutional run detected 201 of 304 positive test events. Its 47 false alerts raised workload to 56.34 alerts per thousand benign observations. With the regional split the representative detected 31 of 104 positives and used 20.43 alerts per thousand. The gap between fitting and validation loss warrants caution even when ranking quality is strong. The chronological comparison retains every initialization.

## Validation, test support and failure modes

The [evaluation register](docs/research/MODEL_EVALUATION_REGISTER.md) records all three runs against the same three baselines. Both models missed all eight compact chronological test positives at their validation-selected thresholds. The larger development split lacked positive validation and test events. Sparse support, unsupported threat families and synthetic prevalence preclude deployment or promotion. Calibration and evaluation of real customers are outside this review.

On chronological testing the synthetic compact fixture contained eight positives across 103 events. All LSTM runs withheld alerts. Two TCN runs withheld alerts and the other challenged five benign events. The higher ranking score of one TCN run did not translate into recovered positives at the selected operating point.

## Resources and review

The compact benchmark profiled both sequence lengths on CPU. The earlier profile, threshold, per-family and subgroup tables in the [Phase 13 report](docs/delivery/PHASE_13_REPORT.md) describe the superseded revision. Use each corrected run's returned profiles, subgroup supports and incident denominators for its own comparison. No realistic-data advantage has been established.

## Monitoring, retraining and rollback triggers

- Research-only artifacts; not deployed to live operations. Retraining requires offline approved data splits, frozen protocol replay, independent validation, and Phase 16 calibration before any candidate promotion. Rollback reverts to deterministic rules (`DEMO-PAY@1` / `BASE-RULE-TRAVEL-V1`).

## Scope of approval and review date

- **Phase 13 review date:** 2027-01-01 UTC. Independent technical review passed with limitations for synthetic research. Both models remain experimental. The alert budget and regional error rates preclude promotion. See the [review record](docs/delivery/PHASE_13_REPORT.md#synthetic-research-closure).
- **Phase 16 confirmatory update (2027-01-02 UTC):** Both neural models were evaluated on fresh untouched confirmatory populations (`GFT-P16-C` and `GFT-P16-D`) under `P16-CONF-V1a` ([PHASE_16_REPORT.md](docs/delivery/PHASE_16_REPORT.md), [MODEL_EVALUATION_REGISTER.md](docs/research/MODEL_EVALUATION_REGISTER.md#confirmatory-phase-16-selection-p16-conf-v1a)). Both remain **`retain-for-research`** (not promoted for Phase 17 lab use; `BASE-RULE-TRAVEL-V1` was promoted and frozen instead — see [MODEL_CARD_PHASE16.md](docs/research/MODEL_CARD_PHASE16.md)):
  - **`NEURAL-LSTM-AE-V1`:** Failed predeclared gates `G2` (workload `138.6–177.1/1k` across all 9 fits due to `460–1,072` false alerts), `G3` (`AP = 0.303–0.382 < 0.40`), and `G4` (VPN FCR `18.95%` / `10.01%`, mobile FCR `6.49%` / `9.26%`, legitimate-travel FCR `6.50%` / `8.45%`). Training losses converged `0.90–0.91 -> 0.35–0.39` (val `0.43–0.46`). Score remains non-probability (`unsupervised_anomaly`). Unsuitable for lab promotion; retained strictly as a historical post-Phase-32 comparator.
  - **`NEURAL-CAUSAL-TCN-V1`:** Achieved the highest confirmatory ranking discrimination (`C-cust test AP = 0.9423`, `C->D transfer AP = 0.9421`, `C-reg AP = 0.7232`, `D-cust AP = 0.8138`), passed `G1`, `G3`, `G4` (all supported subgroup FCRs `<= 1.75%`), `G5` (Platt calibration `CAL-CAUSAL-TCN-PLATT-V1` fitted strictly on the calibration split reduced test ECE `0.0543 -> 0.0172`, Brier `0.0517 -> 0.0107`, transfer ECE `0.0540 -> 0.0197`, Brier `0.0504 -> 0.0162`), and `G6` (`p50 = 884.61 µs/event`), and served as the host model for the 5-variant × 3-seed focused location-uncertainty ablation (`0.0` causal future-perturbation diff across all 15 runs). However, it failed `G2` (`58.7–119.6` total alerts/1k benign on 8/9 fits) and exhibited severe logit overfitting (final training BCE `< 1.3e-4` vs validation BCE `5.75–15.41`, saturating validation thresholds at `1e-6` and causing seed `1301` on `D-customer` to drop to `AP = 0.3051`). Raw TCN outputs remain `uncalibrated_probability`; calibrated probability interpretation applies only through `CAL-CAUSAL-TCN-PLATT-V1`.

---

# Frozen lab candidate model card (Phase 16)

> **SYNTHETIC LAB ONLY:** This model card documents the Phase 16 frozen synthetic-lab candidate (`BASE-RULE-TRAVEL-V1`, revision `12.1`) selected under protocol `GFT-BENCH-P16-V1` (`P16-CONF-V1a`) for Phase 17 local lab inference. It uses 100% synthetic populations and carries zero production, institutional, or compliance approval.

## Intended use, owner and unsupported uses

- **Intended use:** Deterministic, reproducible synthetic-lab risk scoring for Phase 17–32 integration, local inference, explanation, IAM, governance, and adoption testing without requiring deferred Phase 14/15 Transformer architectures.
- **Accountable role:** ML Research Owner / Project Owner (synthetic lab phase).
- **Unsupported uses:** Production payment blocking, autonomous account freezing, identity verification overrides, calibrated fraud-probability interpretation (`score_semantics = "rule_severity"` is a bounded heuristic severity score, not a probability), or scoring real customer data.

## Input rights, synthetic assumptions and source coverage

- **Datasets:** Fresh synthetic Phase 16 confirmatory populations `GFT-P16-C` (`62,834` events) and `GFT-P16-D` (`62,642` events) documented in [DATA_CARD_PHASE11.md](docs/research/DATA_CARD_PHASE11.md#confirmatory-phase-16-populations-p16-conf-v1a), using licensed public NRW geography `GEO-NRW-MS-DO@2026.12.30-r1` (`dl-de/zero-2-0`, `ODbL-1.0`, `CC-BY-4.0`).
- **Observable boundary:** Strictly consumes `feat-1.0` `PointInTimeFeatureVector` inputs admitted by `FeatureConsumerBoundary` (zero truth fields, zero future outcomes, explicit `None` missingness, `ADR-13` / `T04` physical-travel non-fabrication).

## Dataset manifest, schema, split and seed IDs

- **Protocol:** `GFT-BENCH-P16-V1` (`P16-CONF-V1a`, `48` shards × `16` customers × `20` local days × `1` paired replicate; `12`/`3`/`2`/`3`-day chronological splits; `6h` purge; `24h` label embargo).
- **`GFT-P16-C` manifest SHA-256:** `b48de6bc651293ecfd7517f6638f1768dc82fbee2f99877891157d519075578f`.
- **`GFT-P16-D` manifest SHA-256:** `0eab5d4fb51046a1e41b9dc177f8f66cfb3bf2225da0ec372f5eab7ed28b10e5`.
- **Feature schema:** `feat-1.0` (`sequence_schema_version = None`). Private replay seed offsets remain isolated in the private evaluation manifest (`ADR-21`).

## Time cutoffs, missingness and leakage controls

- Verified `T06` future-invariance (`t06_future_invariance_verified = True`) and bit-for-bit offline/online replay parity (`offline_online_parity_verified = True`) on both `GFT-P16-C` and `GFT-P16-D`.
- Physical travel speed (`implied_min_physical_speed_mps`) is computed strictly from consecutive same-device `physical.estimate` records with `confidence >= 0.80` and explicit uncertainty-radius subtraction; network endpoints (`network.endpoint`) and missing GPS are never treated as proof of physical presence.

## Model, calibrator, thresholds, training and artifact versions

| Field | Frozen value |
|---|---|
| Manifest format | `geofintrust-lab-freeze-v1` (`synthetic_lab_only = True`) |
| Candidate model ID / revision | `BASE-RULE-TRAVEL-V1` / `12.1` |
| Model family / artifact format | `rule` / `deterministic-rule-v12.1` |
| Preprocessing version | `feat-1.0 observable point-in-time (no scaler)` |
| Frozen rule parameter | `speed_threshold_mps = 35.0` (validation-selected from `{35.0, 75.0, 150.0}`) |
| Frozen operating threshold | `0.4` |
| Score semantics | `rule_severity` (non-probability score; Brier/ECE inapplicable) |
| Calibrator | `None` |
| Policy / Geography / Protocol | `DEMO-PAY@1` / `GEO-NRW-MS-DO@2026.12.30-r1` / `GFT-BENCH-P16-V1` |
| Artifact SHA-256 | `b2c75dc09dfdad05f655f63d73c03a5ef5672f55ce36b1f128a3959630fc60e5` |
| Manifest SHA-256 | `8e5edf3cbdf9165c3068a01775b86f194069b50f41f3ab9a7e9af982e8c8435e` |

## Matched baselines, prevalence, metrics and uncertainty

Evaluated against `BASE-STAT-ROBUST-MAD-V1`, `BASE-TAB-LOGREG-V1`, `NEURAL-LSTM-AE-V1`, and `NEURAL-CAUSAL-TCN-V1` on identical splits ([MODEL_EVALUATION_REGISTER.md](docs/research/MODEL_EVALUATION_REGISTER.md#confirmatory-phase-16-selection-p16-conf-v1a) and [PHASE_16_REPORT.md](docs/delivery/PHASE_16_REPORT.md)):

| Confirmatory slice | Pos / Total | Val W/1k | Eval W/1k (`<=50`) | AP (95% CI) | TP / FP | Prec | Rec | Ep Rec | Mean TTD (s) |
|---|---:|---:|---:|---|---:|---:|---:|---:|---:|
| `C-customer test` | 352 / 5,243 | 16.68 | 32.51 | 0.5712 (0.522–0.610) | 143 / 16 | 0.899 | 0.406 | 44/44 | 5.00 |
| `C-region test` | 128 / 2,187 | 15.70 | 27.68 | 0.5626 (0.497–0.635) | 53 / 4 | 0.930 | 0.414 | 16/16 | 5.00 |
| `D-customer test` | 328 / 5,163 | 16.92 | 29.99 | 0.5649 (0.519–0.611) | 130 / 15 | 0.897 | 0.396 | 41/41 | 6.68 |
| `C->D frozen transfer` | 912 / 9,706 | C fixed | 37.41 | 0.5717 (0.537–0.599) | 311 / 18 | 0.945 | 0.341 | 96/96 | 5.72 |
| `Unseen PAIR-08` | 528 / 1,008 | C fixed | — | 0.9234 | 158 / 0 | 1.000 | 0.299 | 48/48 | 5.00 |

## Subgroup results, abstention and failure examples

- **Coverage:** `1.000` on all supported subgroups (no abstention); `0.000` on `valid_travel_without_fraud` (`0` eligible events — explicitly unsupported, cannot establish zero error rate).
- **Supported benign subgroup FCR (`non_train_eval` / `C->D transfer`):** `established_vpn_users`: `0.00%` (`0/1,863`) / `0.00%` (`0/859`); `mobile_network_users`: `1.00%` (`53/5,304`, CI `[0.76%, 1.31%]`) / `0.29%` (`8/2,755`, CI `[0.11%, 0.49%]`); `observed_legitimate_travel`: `0.00%` (`0/1,062`) / `0.00%` (`0/651`); `missing_gps`: `1.48%` (`211/14,295`) / `0.23%` (`17/7,371`); `low_history_cold_start`: `0.00%` (`0/799`) / `0.00%` (`0/4`, small n).
- **Known failure modes and trade-offs:** `new_beneficiary_transfers` FCR reached `6.71%` (`132/1,968`, CI `[5.90%, 7.71%]`) on `non_train_eval` (`1.45%` on `transfer`); event-level recall on `familiar_device_compromise` was `25.2%` (`34/135`) compared to `53.3%` for `NEURAL-CAUSAL-TCN-V1`; overall event recall (`34.1%–41.4%`) and AP (`0.56–0.57`) trail `NEURAL-CAUSAL-TCN-V1` (`AP 0.72–0.94`), which was retained for research because it failed the `<= 50/1k` total-alert budget gate (`G2`) and exhibited logit saturation (`thr = 1e-6`).

## Generic execution mode, peak application memory, throughput and tail latency

- **Execution mode:** `cpu-only` (zero PyTorch or accelerator dependency required for inference).
- **Single-event model-only latency:** median `0.79–1.12 µs/event`, p95 `1.10–1.65 µs/event`, p99 `1.43–2.26 µs/event` (well under the `5,000 µs` `G6` bound).
- **Fit duration / benchmark process peak RSS:** `0.007–0.018 s` rule parameter check; full benchmark process RSS `991.0–1,659.7 MiB` (dominated by synthetic dataset fixtures in memory, not rule weights).

## Monitoring, retraining and rollback triggers

- Any tamper or mismatch against `artifact_sha256` or `manifest_sha256` must fail closed in Phase 17 model loading.
- If deferred Phase 14/15 research resumes after Phase 32 under separate owner authorization and selects a new model on a fresh untouched population, Phase 17 and all affected downstream checks (integration, security, performance, packaging, adoption) must be repeated while preserving the original Phase 32 evidence tied to `BASE-RULE-TRAVEL-V1` (`ADR-24`).
- Rollback requires no model weight downgrade because `BASE-RULE-TRAVEL-V1` is deterministic and aligns directly with `DEMO-PAY@1`.

## Scope of approval and review date

- **Review date:** `2027-01-02 UTC`. Promoted and frozen for **synthetic lab use only** (Phase 17 input); not approved for real banking operations or external deployment. See [PHASE_16_REPORT.md](docs/delivery/PHASE_16_REPORT.md).
