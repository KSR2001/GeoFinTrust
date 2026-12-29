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

Phase 01 must verify official package identity against the publisher and source repository, activity and support history, compatibility, licence obligations, resource cost and safer alternatives. Record reproducibility evidence and unknown risks in the [review record](../../templates/DEPENDENCY.md). Phase 01A and 01B established the owner-approved Foundation runtime, development, and PostGIS image locks in [the Phase 01 dependency record](DEPENDENCY_PROPOSAL_01.md), declared the six separated lock tracks in [supply_chain/policy.json](../../supply_chain/policy.json), and verified hash/digest pinning, clean-room wheel rebuild reproducibility, OSV advisory scans, CycloneDX 1.5 SBOM emission, and tamper rejection via [tools/check_supply_chain.py](../../tools/check_supply_chain.py). Deferred research and browser tracks remain empty pending future phase approvals. No package is risk-free.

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

Expose training device, DataLoader workers (including zero), sequence length, embedding dimensions, Transformer layers, attention heads, hidden dimensions, epochs and seeds. Check compatible dimensions. Configure inference device, batch limit, deadline and fallback. Test CPU replay before promotion. Measure resource use per the [protocol](../research/REPORT_PROTOCOL.md). Check capabilities transiently and return only generic compatibility outcomes. Never store system inventory.
