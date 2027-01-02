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

**Revised sequence and rationale ([ADR-24](../decisions/DECISIONS.md#adr-24--revised-roadmap-scope-deferred-transformer-research-skipped-phases-and-local-only-phase-39-archive)).** On 2027-01-01 UTC the owner authorized deferring Phases 14 and 15 until after Phase 32 so the repository can validate and select from the five implemented models (`BASE-RULE-TRAVEL-V1`, `BASE-STAT-ROBUST-MAD-V1`, `BASE-TAB-LOGREG-V1`, `NEURAL-LSTM-AE-V1`, `NEURAL-CAUSAL-TCN-V1`) alongside a focused location-uncertainty experiment in Phase 16, then complete local inference (Phase 17) and the full integrated lab, governance, security, resilience, packaging, and adoption milestones (Phases 18–32) without assuming deferred Transformer architectures already exist. Phases 33–38 are marked `SKIPPED BY OWNER / OUT OF SCOPE` and removed as prerequisites for final completion while retaining original numbering and controls still needed by Phases 18–32. Phase 39 remains the final synthesis with a `LOCAL ONLY` delivery policy and a fresh explicit owner-instruction gate.

Each phase below defines a separate issue or work package. The lead is responsible for producing the specified evidence. A solo developer can hold the engineering roles. Independent institution approvals require actual designated reviewers. A failed gate leaves that capability unavailable. Work on unrelated milestones can continue. Keep original baseline results when later designs change.

## A · Establish a trustworthy foundation

### 00 · Project charter and confidentiality boundary
**Owner** Product and security • **Depends on** none.

- Preserve the existing standalone repository and Apache-2.0 licence. Check Git privacy without printing values. Review third-party rights, private disclosure arrangements and the [charter](CHARTER.md).
- Adopt the handbook, root agent rules and review template. Define public, synthetic, confidential and restricted data. Keep private references and real operations outside development. Phase 00A prepares the foundation. Phase 00B audits it, 00C remediates findings and 00D independently rechecks the result. Follow the [development workflow](DEVELOPMENT_WORKFLOW.md) and resolve mandatory privacy decisions before closure.
- **Exit evidence** An inventory shows no books, account data, keys, checkpoints or live configurations tracked. Simulated and institutional use have separate release criteria. An independent reader can identify which pieces exist.

### 01 · Reproducible environment and supply-chain policy
**Owner** Platform • **Depends on** 00.

- Verify software compatibility transiently in isolation. Record only generic compatibility outcomes, reviewed software versions and execution mode. Start CPU-first with optional acceleration. Never collect host inventory.
- Identify each direct dependency, publisher and origin, review transitive dependencies, licences, advisories and install hooks, and separate research, runtime, browser and development locks. Record approvals before installation.
- **Exit evidence** A clean build reproduces reviewed hashes and image digests, emits an SBOM, and rejects an unexpected package or altered artifact. Document a CPU fallback and an offline test path.

### 02 · Threat model and interface contracts
**Owner** Security and data • **Depends on** 00.

- Threat-model [account recovery and authenticator replacement](../architecture/IDENTITY.md), replay and privilege restoration.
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
- Select, justify and document the statistical baseline before formal benchmarking. Predefine hyperparameter search budgets, comparable evaluation budgets and uncertainty methods. Register every implementation attempt in the [model evaluation register](../../templates/MODEL_EVALUATION_REGISTER.md).
- Freeze folds and review budgets. Compare deterministic travel rules, a simple tabular classifier and an anomaly baseline. Choose thresholds on validation data only.
- **Exit evidence** Adding future events leaves earlier features unchanged. Online replay reproduces offline features. Retain per-incident and per-subgroup baseline metrics with denominators.

### 13 · LSTM Autoencoder and causal TCN
**Owner** ML • **Depends on** 12.

- Train a masked LSTM Autoencoder on eligible normal histories. Train a causal temporal convolutional network on multi-label incident targets. Compare recurrent reconstruction and causal convolution using independently written code, matched observation windows and project data.
- Start at 32 historical events with time-gap encodings. Profile memory and training duration before increasing sequence length.
- **Exit evidence** Models exceed trivial sanity tests on known separable fixtures and reveal limitations on realistic data. Record three seed runs where feasible, peak memory, losses, false alerts and model cards. No success claim depends on outperforming a baseline.

### 14 · Self-supervised temporal anomaly model
**Status** DEFERRED (until after Phase 32; available as future research under separate owner authorization) • **Owner** ML • **Depends on** 13 (resumption after 32 requires separate authorization and a fresh untouched test population).

- **Deferred resumption rule ([ADR-24](../decisions/DECISIONS.md#adr-24--revised-roadmap-scope-deferred-transformer-research-skipped-phases-and-local-only-phase-39-archive)):** Original objectives and exit criteria below are preserved intact. When resumed after Phase 32, evaluate on a fresh, untouched synthetic test population with the original five Phase 12–13 candidates rerun as comparators, then repeat Phase 16 selection and any affected Phase 17–32 checks if the selected candidate changes. Relevant checks for cold starts, future-event perturbations, and an unseen incident family are carried forward in Phase 16 without claiming completion of this Transformer architecture.
- Train a small causal Transformer to predict the next event type and selected attributes from past activity. Compute surprise at the current event without giving the model its prediction target. Compare with a reconstruction model inspired by TranAD on suitable aligned features.
- Separate scoring during a transfer request from analysis after it settles. Report any adaptation of a published architecture and avoid claiming an exact reproduction.
- **Exit evidence** Future perturbations leave the current prediction unchanged. Validation residuals establish provisional alert thresholds. Evaluate cold start and an unseen incident family.

### 15 · Multimodal geospatial Transformer
**Status** DEFERRED (until after Phase 32, following Phase 14 under separate owner authorization) • **Owner** ML and GIS • **Depends on** 14.

- **Deferred resumption rule ([ADR-24](../decisions/DECISIONS.md#adr-24--revised-roadmap-scope-deferred-transformer-research-skipped-phases-and-local-only-phase-39-archive)):** Original objectives and exit criteria below are preserved intact. When resumed after Phase 32, evaluate on a fresh, untouched synthetic test population with the original five Phase 12–13 candidates rerun as comparators, then repeat Phase 16 selection and any affected Phase 17–32 checks if the selected candidate changes. A focused location-uncertainty ablation on an existing trainable model runs in Phase 16 to test the core uncertainty hypothesis early; it satisfies only the reduced part of `T07` and does not complete this architecture.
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
