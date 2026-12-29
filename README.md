# GeoFinTrust

**A simulation-driven framework for geospatial identity risk, financial fraud investigation and governance**

Planning kit • 29 December 2026 • Synthetic examples only

GeoFinTrust is designed for institutions that want to investigate a payment in the context of a customer's identity, device, timing and uncertain location. It will combine a research simulator, deep learning, an interactive map, a policy register and a company-controlled investigation interface.

**What works in this kit** An offline two-snapshot investigation, a fictional control check, a standard-library example reader, structural and privacy-policy checks, a Phase 01 supply-chain/SBOM/rebuild verifier with owner-approved hash-pinned Python 3.12 Foundation lockfiles and an immutable PostGIS image digest, the Phase 02 threat model and validated v1 Pydantic contracts (`src/geofintrust/contracts/`), the Phase 03/03A PostgreSQL/PostGIS storage layer (`src/geofintrust/storage/`, `migrations/`) with scoped roles, Row-Level Security, 100x replay deduplication, conflicting-duplicate findings (`T01`), historical finding aliases, historical source completeness availability, atomic outbox, and backup/restore reconciliation, and the Phase 04/04A synthetic vertical slice (`src/geofintrust/policies/`, `src/geofintrust/cases/`, `src/geofintrust/integrations/`, `src/geofintrust/operator_cli/`) with declared example policy `DEMO-PAY@1`, deterministic rules, verified evidence pointers, point-in-time historical alias visibility, server-owned case-to-trace attribution, conservative uncertainty-aware physical travel evaluation, missing-evidence transfer consistency, strict completeness-versus-freshness source watermarks, read-only case responses, and matching HTTP and CLI JSON contracts frozen with synthetic fixtures. The regional GIS context, SimPy world, ledger, dashboard, trained models, IAM/Keycloak integration, MCP server, deferred research/browser packages and regulatory mappings remain planned.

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
| Understand system boundaries | [Architecture](docs/architecture/SYSTEM.md), [threat model](docs/architecture/THREAT_MODEL.md), [event contracts](docs/architecture/DATA.md), [IAM](docs/architecture/IDENTITY.md) |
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

Read the [development workflow](docs/delivery/DEVELOPMENT_WORKFLOW.md), [charter](docs/delivery/CHARTER.md), [contribution workflow](CONTRIBUTING.md) and [privacy rules](SECURITY.md). Follow the modular roadmap through 39. Institutional work needs separate approval, studies 36–38 are optional and the final archive needs a new owner instruction. Synthetic findings cannot establish real detection performance, compliance or production readiness.

The repository uses [Apache License 2.0](LICENSE). Review third-party rights separately. Keep private reference materials outside the project.
