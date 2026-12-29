# Toolchain baseline and Foundation dependency proposal

**Status: APPROVED BY OWNER AND LOCKED (2026-12-29 UTC, Phase 01B; next review due 2027-03-29 UTC).** Exact wheel SHA-256 locks and the immutable PostGIS image digest are recorded in `supply_chain/locks/` and governed by [supply_chain/policy.json](../../supply_chain/policy.json). Core offline checks continue to run with zero third-party packages using only the Python standard library and local Git.

## Toolchain scope and interpreter policy

This record defines the smallest supported toolchain for upcoming Foundation work (Phases 02–04) under [the dependency security policy](DEPENDENCIES.md) and accepted [ADR-12](../decisions/DECISIONS.md). Later-phase groups (`SimPy`, GIS stack, `PyTorch`, `Keycloak`, browser UI, optional local AI/MCP) remain intentionally excluded and empty in their separated lock tracks until their target milestones.

- **Primary wheel-backed Python target:** Python `3.12` (verified transiently as `3.12.16` with isolated `venv`) for broad binary-wheel maturity across storage, GIS, and ML tracks.
- **Offline kit compatibility:** Python `>=3.12,<3.15` (verified on both `3.12.16` and `3.14.4`) with zero required core dependencies in [pyproject.toml](../../pyproject.toml).
- **Execution profile:** CPU-first default (`execution_mode_default: "cpu-only"` in [supply_chain/policy.json](../../supply_chain/policy.json)). Optional accelerator dependencies remain isolated in `supply_chain/locks/research-accel.lock.txt` and are never required for testing or demonstrations.
- **Separated lock layout:** Six independent lock files under `supply_chain/locks/` (`runtime.lock.txt`, `development.lock.txt`, `research-cpu.lock.txt`, `research-accel.lock.txt`, `browser.lock.json`, `images.lock.json`) verified offline by [tools/check_supply_chain.py](../../tools/check_supply_chain.py).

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
- **Clean-room install and tamper rejection:** Both tracks installed cleanly in isolated ephemeral Python `3.12` venvs via `--require-hashes --only-binary=:all: --no-deps`; a 1-byte altered wheel was rejected by `pip` with a hash mismatch error; the immutable PostGIS digest resolved cleanly via `docker buildx imagetools inspect`. See [the Phase 01B closure record](PHASE_01B_REPORT.md).
- **Scheduled re-review:** Re-audit advisories and lockfile freshness on changes, security alerts, or by **2027-03-29 UTC**.

## Deferred dependency tracks

The following groups from [the candidate inventory](DEPENDENCIES.md) remain explicitly deferred and empty in `supply_chain/locks/`:

- **Simulation and GIS (`research-cpu.lock.txt`):** `SimPy`, `NumPy`, `GeoPandas`, `Shapely`, `pyproj`, `OSMnx`, `NetworkX`, optional `Faker` — deferred to Phases 05–08.
- **Deep learning (`research-cpu.lock.txt` and `research-accel.lock.txt`):** `PyTorch` (CPU vs optional accelerator pinned separately), `pandas`, `PyArrow`, `scikit-learn`, `safetensors` — deferred to Phases 11–17.
- **Identity lab (`runtime.lock.txt` / `images.lock.json`):** `Keycloak` image, reviewed OIDC client, `PyJWT` + `cryptography`, `HTTPX` — deferred to Phase 18.
- **Browser UI (`browser.lock.json`):** `TypeScript`, `React`, `Vite`, `MapLibre GL JS`, `Playwright` (strictly `npm ci --ignore-scripts`) — deferred to Phase 10.
- **Local AI and optional MCP:** Local runtime endpoint and optional official MCP SDK — deferred to Phases 26–27.
