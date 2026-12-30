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
