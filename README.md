# GeoFinTrust

**A simulation-driven framework for geospatial identity risk, financial fraud investigation and governance**

Planning kit • 30 December 2026 • Synthetic examples with licensed public regional geography

GeoFinTrust is designed for institutions that want to investigate a payment in the context of a customer's identity, device, timing and uncertain location. It will combine a research simulator, deep learning, an interactive map, a policy register and a company-controlled investigation interface.

**What works in this kit** An offline two-snapshot investigation, a fictional control check, a standard-library example reader, structural and privacy-policy checks, a Phase 01 supply-chain/SBOM/rebuild verifier with owner-approved hash-pinned Python 3.12 Foundation lockfiles and an immutable PostGIS image digest, the Phase 02 threat model and validated v1 Pydantic contracts (`src/geofintrust/contracts/`), the Phase 03/03A PostgreSQL/PostGIS storage layer (`src/geofintrust/storage/`, `migrations/`) with scoped roles, Row-Level Security, 100x replay deduplication, conflicting-duplicate findings (`T01`), historical finding aliases, historical source completeness availability, atomic outbox, and backup/restore reconciliation, the Phase 04/04A synthetic vertical slice (`src/geofintrust/policies/`, `src/geofintrust/cases/`, `src/geofintrust/integrations/`, `src/geofintrust/operator_cli/`) with declared example policy `DEMO-PAY@1`, deterministic rules, verified evidence pointers, point-in-time historical alias visibility, server-owned case-to-trace attribution, conservative uncertainty-aware physical travel evaluation, missing-evidence transfer consistency, strict completeness-versus-freshness source watermarks, read-only case responses, and matching HTTP and CLI JSON contracts frozen with synthetic fixtures, and the Phase 05/05A real geographical context (`src/geofintrust/geography/`, `migrations/versions/0005_phase05_geography.py`, `migrations/versions/0006_phase05a_activation_history.py`, `data/reference/phase05_muenster_dortmund/`) covering official Geobasis NRW DVG2 administrative boundaries (`dl-de/zero-2-0`), a bounded OpenStreetMap Münster–Dortmund road graph and curated public places (`ODbL-1.0`) with contiguous way splitting and bounded decompression, separate GeoNames international network endpoints including Singapore (`CC-BY-4.0`), WGS 84 ellipsoidal geodesic distances, `EPSG:25832 ↔ EPSG:4326` transforms, deterministic road routing with explicit `same_snapped_node`, broken-route and missing-location handling, fail-closed trusted scope and `as_of` observation cutoff enforcement with bounded assessment budgets, shared read-only PostGIS spatial storage with authoritative dataset activation history and rollback consistency, and an offline local-asset SVG geographical viewer (`T02`) with zero third-party tile or CDN requests, and the Phase 06 synthetic customer, device and movement simulator (`src/geofintrust/simulation/`) with a zero-new-dependency deterministic discrete-event scheduler, 100 pseudonymous customers over 7 days in `Europe/Berlin` local time recorded in UTC (DST-safe), household-independent coarse NRW zones anchored on the strongly connected road-graph component, four isolated random-seed streams (`population`, `mobility`, `network_noise`, `incident_selection`), connected regional road and long-distance rail/air journeys with transfer delays, changing routines, weekends/exceptions, repeat VPN and low-history cohorts, reproducible ordered event SHA-256 fingerprints with offline/PostGIS parity, and evaluation-only truth isolation (`geofintrust.simulation.truth`). Phase 07 adds an [offline synthetic EUR ledger](docs/delivery/PHASE_07_REPORT.md) with concurrent retry handling, balanced journal entries and linked reversals (`T03`), and Phase 08 adds [observation and location uncertainty synthesis](docs/delivery/PHASE_08_REPORT.md) (`src/geofintrust/simulation/observations.py`, `T04`) separating network endpoints, physical estimates, ATM terminals, merchant POS/headquarters and payment processors with commercial VPNs, corporate gateways, mobile routing, shared NAT, missed/mistaken proxy flags, multi-endpoint legitimate sessions, stale mobile estimates, explicit absent GPS, device changes, delays, clock skew and evaluation-only truth joins, and Phase 09 adds [controlled incidents and realistic counterexamples](docs/delivery/PHASE_09_REPORT.md) (`src/geofintrust/simulation/incidents.py`) providing a replayable local v1 catalogue across all six incident families paired 1-to-1 with plausible benign lookalikes (including low-value suspicious transfers, valid high-value purchases, a familiar enrolled device in an anomalous session, feasible travel without fraud, concurrent threat labels, varied severities and event orderings, an evaluation-reserved `unseen_holdout` split, time-bounded labels with provenance, retrospective outcomes, opaque non-leaking observable identifiers, and `gft_eval_role`-only truth isolation), and Phase 10 adds the [offline map, timeline replay and case investigation dashboard](docs/delivery/PHASE_10_REPORT.md) (`src/geofintrust/dashboard/`, `T05`) providing a three-column analyst workstation with sortable case queue, coarse role-filtered offline SVG map, accessible table alternative, two-cutoff time slider replay (`GF-017` Snapshot 1 and Snapshot 2 with late-arriving receipt `EV-105`), VPN uncertainty guidance, explicit control/gap and runbook (`RB-TRANSFER@1`) inspection, deterministic inference-source labelling, logout view-state clearing, strict offline CSP, and redacted minimal case JSON export, and Phase 11 adds the [synthetic dataset release and quality review pipeline](docs/delivery/PHASE_11_REPORT.md) (`src/geofintrust/datasets/`, [Data Card](docs/research/DATA_CARD_PHASE11.md)) with sharded 1,000-customer / 90-day scaling (`54`/`12`/`9`/`15` day chronological splits with purge and embargo), verified `100`-customer / `30`-day baseline (`12,338` observable events), separated research-balanced versus documented-prevalence evaluation views, customer-disjoint / unseen-region / unseen-scenario / new-seed holdouts, double-entry EUR ledger reconciliation, missingness and leakage audits, and deterministic gzip JSONL partitions, and Phase 12 adds the [shared point-in-time feature library and benchmark protocol](docs/delivery/PHASE_12_REPORT.md) (`src/geofintrust/features/`, `src/geofintrust/benchmarks/`, [Model evaluation register](docs/research/MODEL_EVALUATION_REGISTER.md)) with `T06` future-invariance and bit-for-bit offline/online feature replay parity, ADR-13/T04 physical-travel non-fabrication and explicit missingness masks, the frozen statistical anomaly baseline (`BASE-STAT-ROBUST-MAD-V1`) compared against deterministic rules (`BASE-RULE-TRAVEL-V1`) and L2-regularized tabular logistic regression (`BASE-TAB-LOGREG-V1`) with validation-only tuning, denominators, 200-replicate subject-cluster 95% bootstrap CIs, per-incident and per-subgroup audits, and unique-ID register reconciliation (`T25` foundation), and Phase 13 adds the owner-approved CPU-only PyTorch research track ([DEPENDENCY_PROPOSAL_02.md](docs/delivery/DEPENDENCY_PROPOSAL_02.md), `torch==2.16.0+cpu`, `numpy==2.6.0`) and [neural sequence models](docs/delivery/PHASE_13_REPORT.md) (`src/geofintrust/models/`, [Phase 13 Model Card](docs/research/MODEL_CARD_PHASE13.md)) providing causal 32-event sequence windowing with time-gap and missingness encodings, an independently written masked Seq2Seq LSTM Autoencoder (`NEURAL-LSTM-AE-V1`) trained on benign histories, a residual causal dilated multi-label TCN (`NEURAL-CAUSAL-TCN-V1`), non-pickle SHA-256 weight verification, `L = 32` versus `L = 64` CPU memory/duration profiling, separable sanity checks, and 3-seed synthetic benchmark results reconciled in the 5-model evaluation register. Phase 14–15 self-supervised and multimodal Transformers are **DEFERRED** until after Phase 32 under [ADR-24](docs/decisions/DECISIONS.md#adr-24--revised-roadmap-scope-deferred-transformer-research-skipped-phases-and-local-only-phase-39-archive); Phase 16 adds [confirmatory validation, calibration, focused location-uncertainty ablation, and model selection](docs/delivery/PHASE_16_REPORT.md) (`src/geofintrust/models/phase16_contracts.py`, `src/geofintrust/models/phase16_selection.py`, [Phase 16 Model Card](docs/research/MODEL_CARD_PHASE16.md)) across fresh untouched synthetic populations (`GFT-P16-C` and `GFT-P16-D`, protocol `P16-CONF-V1a`), evaluating all five registered models plus a 5-variant × 3-seed location-uncertainty ablation on `NEURAL-CAUSAL-TCN-V1` (with zero-leakage and causal future-perturbation checks), reconciling all 12 model IDs under `T25`, and freezing `BASE-RULE-TRAVEL-V1` (the sole model passing all six predeclared gates `G1`–`G6`) for Phase 17 synthetic lab inference while retaining the remaining four models for research; Phases 17–32 (local inference, IAM/Keycloak integration, protected banking API, governance, local agents, security, resilience, packaging, and independent adoption) remain in active scope without assuming deferred Phase 14/15 architectures exist; Phases 33–38 are **SKIPPED BY OWNER / OUT OF SCOPE**; Phase 39 is **LOCAL ONLY** and requires a fresh explicit owner instruction.

> Keep confidential transactions, real cases, internal policies, credentials and private books out of development workspaces and external models. For operational use, prefer an institution-controlled harness with verified local inference and outbound restrictions. A locally installed editor may still send content to remote providers.

## Try a case without an installation

Open [the exercise](examples/README.md) with a file-reading harness or use a reviewed local Python 3 interpreter from the repository root.

```sh
python3 -I -B tools/read_demo.py first
python3 -I -B tools/read_demo.py update
python3 -I -B tools/read_demo.py compare
python3 -I -B tools/check_kit.py
python3 -I -B tools/check_privacy.py
python3 -I -B tools/check_supply_chain.py all
```

The privacy check needs Git in an existing checkout. It tests synthetic paths and the static Docker policy. The case reader, kit checker and supply-chain verifier need only Python (`>=3.12,<3.15`, standard library only).

Ask “What changed in case GF-017, what does the map actually establish, and which control still needs evidence?” An agent needs no MCP server, bank credentials or database connection for this exercise. All outputs refer to a fixed historical simulation.

## Choose a path

| Goal | Start here |
|---|---|
| Start building | [Phase 00 brief](docs/delivery/FIRST_SESSION.md) and [project status](PROJECT_STATUS.md) |
| Follow the milestones | [00–17](docs/delivery/ROADMAP.md) and [18–39](docs/delivery/ROADMAP_II.md) |
| Understand system boundaries | [Architecture](docs/architecture/SYSTEM.md), [geography context](docs/architecture/GEOGRAPHY.md), [threat model](docs/architecture/THREAT_MODEL.md), [event contracts](docs/architecture/DATA.md), [IAM](docs/architecture/IDENTITY.md) |
| Build the experiment | [Simulator and map](docs/research/SIMULATION_GIS.md), [deep learning](docs/research/DEEP_LEARNING.md), [evaluation](docs/research/EVALUATION.md) |
| Use an agent | [Repository instructions](AGENTS.md), [harness guide](docs/guides/HARNESSES.md), [answer contract](docs/architecture/AGENT_ACCESS.md) |
| Handle policy questions | [GRC workflow](docs/grc/GOVERNANCE.md), [control examples](docs/grc/CONTROL_LIBRARY.md), [incident runbook](docs/runbooks/INVESTIGATE.md) |
| Prepare a rollout | [Security](SECURITY.md), [dependencies](docs/delivery/DEPENDENCIES.md), [storage operations](docs/runbooks/STORAGE_OPERATIONS.md), [release criteria](docs/runbooks/OPERATIONS.md) |
| Work with private references | [Reference policy](docs/guides/BOOKS.md) and [official sources](docs/guides/SOURCES.md) |
| Record a change | [Decisions](docs/decisions/DECISIONS.md), [test matrix](docs/delivery/ACCEPTANCE.md), [templates](templates/README.md) |


## Why investigate at a cutoff?

A distant network endpoint can reflect a proxy. A missing verification can reflect a delayed feed. Treating either as proof of fraud can trigger unnecessary challenges. The research asks whether modelling uncertainty reduces false alerts at matched recall and whether an analyst can reproduce each decision using only evidence available at the time.

## Proposed architecture

```mermaid
flowchart LR
    S[Seeded simulation] --> O[Observable events]
    S --> T[Isolated truth]
    T --> E[Offline evaluation]
    O --> F[Point-in-time features]
    F --> E
    F --> R[Risk and explanations]
    R --> P[Policy and evidence]
    I[Independent IAM checks] --> P
    P --> Q[Scoped read service]
    Q --> D[Map and case review]
    Q --> A[Optional local assistant]
```

The proposed stack combines Python simulation and APIs, spatial SQL, offline statistical and neural modelling, federated identity and a browser map. Compare rules and learned models on identical seeded splits with versioned data, software and calibration. A score cannot grant access. Human owners retain consequential decisions. The synthetic path must work on CPU without an LLM or a paid service.

## Contributing and licensing

Read the [development workflow](docs/delivery/DEVELOPMENT_WORKFLOW.md), [charter](docs/delivery/CHARTER.md), [contribution workflow](CONTRIBUTING.md) and [privacy rules](SECURITY.md). Follow the modular roadmap under [ADR-24](docs/decisions/DECISIONS.md#adr-24--revised-roadmap-scope-deferred-transformer-research-skipped-phases-and-local-only-phase-39-archive): Phases 14–15 are `DEFERRED` until after Phase 32, Phases 33–38 are `SKIPPED BY OWNER / OUT OF SCOPE`, and the Phase 39 final archive is `LOCAL ONLY` and requires a fresh explicit owner instruction. Synthetic findings cannot establish real detection performance, compliance or production readiness.

The repository uses [Apache License 2.0](LICENSE). Review third-party rights separately. Keep private reference materials outside the project.
