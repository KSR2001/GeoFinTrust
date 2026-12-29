# Phase 04 completion record — Build a first vertical slice

## Phase ID and objective

**Executive summary — Phase 04 · Build a first vertical slice: COMPLETE, PASS WITH LIMITATIONS.**

Phase 04 implements the authorized first end-to-end vertical slice across v1 validation, PostgreSQL/PostGIS storage (over a fresh, isolated synthetic database running the complete corrected `0001` → `0002` → `0003` → `0004` migration chain), declared example policy evaluation (`DEMO-PAY@1`), deterministic rule scoring and control assessment (`C-VERIFY`, `C-REVIEW`, `C-GEO`), verified evidence pointers, historical point-in-time source completeness, read-only case responses, and matching HTTP and CLI JSON contracts frozen with synthetic fixtures.

All Phase 01–03A corrections remain intact (trusted authorization clocks, historical knowledge-time separation `confirmed_at <= as_of AND available_at <= as_of`, fail-closed PostgreSQL `FORCE ROW LEVEL SECURITY` and least-privilege roles, M-01 historical finding alias resolution, quarantine privacy and `event_id_hint` allowlisting, transactional outbox integrity, and hash-pinned supply-chain controls). Documented legacy migration limitations are preserved unmodified for future remediation. **Zero unapproved external packages were installed, zero persistent databases were altered, zero stray containers remain, zero Git staging/commits/pushes were performed, and Phase 05 has not begun.**

## Owner role, reviewer role and review date

Backend and QA own Phase 04. Engineering completed implementation and verification on 2026-12-29 UTC under explicit owner authorization for Phase 04 only. Independent confirmation by a separate human reviewer remains pending.

## Status, unmet prerequisites and dependencies

- **Prerequisites satisfied:** Phase 00 (`PASS WITH LIMITATIONS`, [PHASE_00D_REPORT.md](PHASE_00D_REPORT.md)), Phase 01 (`PASS WITH LIMITATIONS`, [PHASE_01B_REPORT.md](PHASE_01B_REPORT.md) and [ADR-12](../decisions/DECISIONS.md)), Phase 02 (`PASS WITH LIMITATIONS`, [PHASE_02_REPORT.md](PHASE_02_REPORT.md)), and Phase 03 / 03A (`PASS WITH LIMITATIONS`, [PHASE_03A_FINAL_CORRECTION_REPORT.md](PHASE_03A_FINAL_CORRECTION_REPORT.md)).
- **Preserved historical records (unmodified):** `PHASE_00_REPORT.md`, `PHASE_00C_REPORT.md`, `PHASE_00D_REPORT.md`, `PHASE_01_REPORT.md`, `PHASE_01B_REPORT.md`, `PHASE_02_REPORT.md`, `PHASE_03_REPORT.md`, `PHASE_03A_REPORT.md`, `PHASE_03A_ADDENDUM_REPORT.md`, and [PHASE_03A_FINAL_CORRECTION_REPORT.md](PHASE_03A_FINAL_CORRECTION_REPORT.md) remain untouched.
- **Approved dependencies unchanged:** Executed strictly inside an isolated ephemeral Python `3.12` virtual environment installed with `--require-hashes --only-binary=:all: --no-deps` from the Phase 01B owner-approved `supply_chain/locks/runtime.lock.txt` (20 packages), `supply_chain/locks/development.lock.txt` (32 packages), and `supply_chain/locks/images.lock.json` (`docker.io/postgis/postgis@sha256:c4c424f996dad4a871e94ec161c8cebe9721e7654d5cef36a3d2b0b94be5d30a`). Neither LLMs nor MCP are required or installed. System Python was untouched.
- **Schema baseline preserved:** Uses the complete corrected 4-revision Alembic chain (`0001_initial_storage` → `0002_phase03a_remediation` → `0003_phase03a_final_remediation` → `0004_phase03a_availability`) on a fresh ephemeral isolated database with zero changes to migrations `0001`–`0004`.

## Changes and affected contracts

Created 16 files in Phase 04:

- `src/geofintrust/policies/__init__.py` and `src/geofintrust/policies/demo_pay.py` — declared fictional example policy `DEMO-PAY@1` (`2026-10-01T00:00:00Z` to `2027-01-01T00:00:00Z`, `RB-TRANSFER@1`, `det-rules-v1.0`, required sources and freshness budgets for `demo-idp`, `demo-edge`, `demo-bank`, `demo-verify`, controls `C-VERIFY`, `C-REVIEW`, `C-GEO`) with explicit unmapped policy detection.
- `src/geofintrust/cases/__init__.py`, `src/geofintrust/cases/models.py`, `src/geofintrust/cases/rules.py`, and `src/geofintrust/cases/service.py` — frozen v1 `CaseResponse`, `FeedHealthResponse`, `ResolvedQualityFindingResponse`, and `VerticalSliceTraceReceipt` contracts; pure deterministic rule evaluator routed through `FeatureConsumerBoundary`; Phase 04 service-level cross-record governance validator `validate_case_response_evidence()` confirming every cited `evidence_id` exists in the tenant's verified pre-cutoff store; read-only `CaseReadService` (`gft_reader_role` + `TenantContextAuthority`); and `VerticalSlicePipeline` tracing a single request across all five architectural layers.
- `src/geofintrust/integrations/__init__.py` and `src/geofintrust/integrations/http_app.py` — strictly read-only FastAPI HTTP service (`GET /v1/cases/{case_id}`, `GET /v1/health/feeds`, `GET /v1/quality-findings/{finding_id}`) with sealed `X-GFT-Execution-Context` verification, non-disclosing 404 denials, sanitized storage error handling, external CDN docs disabled (`docs_url=None`, `redoc_url=None`), and exact JSON parity with the CLI.
- `src/geofintrust/operator_cli/__init__.py`, `src/geofintrust/operator_cli/cli.py`, and `src/geofintrust/operator_cli/__main__.py` — bounded read-only operator CLI (`python -m geofintrust.operator_cli case show|feeds status|finding resolve --format json`) calling the identical authorization and service layer, reading credentials/contexts strictly from environment or test injection (never CLI flags), and emitting the exact same JSON contract.
- `tests/fixtures/phase04_vertical_slice.json`, `tests/fixtures/phase04_case_gf017_snap1_expected.json`, and `tests/fixtures/phase04_case_gf017_snap2_expected.json` — synthetic two-snapshot `GF-017` and missing-observation `GF-018` inputs plus frozen expected response contracts.
- `tests/test_phase04_vertical_slice.py` — 11 permanent Phase 04 unit, contract-freeze, security, and live isolated PostGIS + loopback HTTP + CLI subprocess regression tests.
- `docs/delivery/PHASE_04_REPORT.md` — this Phase 04 completion record.

Updated files in Phase 04:

- `src/geofintrust/storage/context.py` and `src/geofintrust/storage/__init__.py` — added bounded `encode_execution_context()`, `decode_execution_context()`, and `TenantContextAuthority.verify_token()` preserving HMAC seal and trusted authorization clock verification.
- `src/geofintrust/storage/repository.py` — added optional backward-compatible keyword filters on `ReaderRepository.list_events()` (`trace_id`, `intent_ref`, `source`) and `ReaderRepository.list_quality_findings()` (`event_ids`, `cutoff_at`) without weakening trusted-clock or RLS invariants.
- `src/geofintrust/__init__.py` — updated package summary docstring (version kept at `0.1.0.dev0`).
- [supply_chain/policy.json](../../supply_chain/policy.json) — added all 11 new Phase 04 source files to `clean_build_manifest` (`55` total reviewed manifest files).
- `tools/check_kit.py` — registered `PHASE_04_REPORT`.
- [DATA.md](../architecture/DATA.md), [AGENT_ACCESS.md](../architecture/AGENT_ACCESS.md), [GeoFinTrust-Full-Plan.md](../../GeoFinTrust-Full-Plan.md), [README.md](../../README.md), and [PROJECT_STATUS.md](../../PROJECT_STATUS.md) — documented the Phase 04 vertical slice, mirrored updated sections into the full plan, and recorded Phase 04 status.

## Software versions, generic execution mode, command and fixture versions

- **Generic execution mode:** `cpu-only (default)`. No host, OS, hardware, network, or local path inventory collected.
- **Software versions verified:** Python `3.12.16` (isolated hash-locked Phase 01B runtime + dev venv), Python `3.14.4` (offline stdlib kit), PostgreSQL 17 + PostGIS 3.7 (`docker.io/postgis/postgis@sha256:c4c424f996dad4a871e94ec161c8cebe9721e7654d5cef36a3d2b0b94be5d30a`), `fastapi 0.170.3`, `starlette 1.11.2`, `uvicorn 0.58.0`, `pydantic 2.14.4`, `sqlalchemy 2.1.10`, `alembic 1.20.1`, `psycopg 3.3.11` (binary), `pytest 9.2.0`, `ruff 0.17.8`, `requests 2.34.2`, Docker CLI `29.10.2`, Git `2.53.0`.
- **Fixtures:** Fixed offline tabletop fixtures ([examples/first.json](../../examples/first.json), [examples/update.json](../../examples/update.json)), Phase 02 contract fixtures (`tests/fixtures/v1_login_transfer.json`), and Phase 04 vertical-slice & frozen response fixtures (`tests/fixtures/phase04_vertical_slice.json`, `tests/fixtures/phase04_case_gf017_snap1_expected.json`, `tests/fixtures/phase04_case_gf017_snap2_expected.json`).
- **Verification commands:**

```sh
# Inside isolated hash-locked Python 3.12 venv with GFT_REQUIRE_LIVE_DB=1:
ruff check src migrations tests tools/check_supply_chain.py
GFT_REQUIRE_LIVE_DB=1 pytest -q tests
GFT_REQUIRE_LIVE_DB=1 pytest -q tests/test_phase01_supply_chain.py
GFT_REQUIRE_LIVE_DB=1 pytest -q tests/test_phase02_contracts.py
GFT_REQUIRE_LIVE_DB=1 pytest -q tests/test_phase03_storage.py
GFT_REQUIRE_LIVE_DB=1 pytest -q tests/test_phase04_vertical_slice.py
# Standalone individual live DB test runs for all 5 Phase 04 live PostGIS + HTTP/CLI tests:
GFT_REQUIRE_LIVE_DB=1 pytest -q tests/test_phase04_vertical_slice.py::<test_name>

# Zero-dependency offline verification:
python3 -I -B tools/check_kit.py
python3 -I -B tools/check_privacy.py
python3 -I -B tools/read_demo.py {first,update,compare}
python3 -I -B tools/check_supply_chain.py all
python3.12 -I -B tools/check_supply_chain.py all
git diff --check
```

## Expected versus measured results, pass, fail and skipped counts

| Suite / Check | Passed | Failed | Skipped | Measured detail |
|---|---:|---:|---:|---|
| Full `pytest` suite (`GFT_REQUIRE_LIVE_DB=1`) | 81 | 0 | 0 | All 4 phases green with `0` skipped: `test_phase01_supply_chain.py` (6), `test_phase02_contracts.py` (49), `test_phase03_storage.py` (15: 4 unit + 11 live PostGIS), `test_phase04_vertical_slice.py` (11: 6 unit/security + 5 live PostGIS + loopback HTTP + CLI subprocess) |
| Standalone individual Phase 04 live DB + HTTP/CLI tests (`GFT_REQUIRE_LIVE_DB=1`) | 5 | 0 | 0 | Every one of the 5 live DB tests passed independently in isolation (`1 passed, 0 failed, 0 skipped` each): two-snapshot `GF-017` frozen contract + H-01 backdated late-arrival non-leakage + CLI subprocess & HTTP parity + `TR-017` Phase 02 compatibility; `GF-018` missing observations stay unknown; 25x duplicate replay (0 extra findings) + repeated conflicts + quarantine privacy; trusted auth clock + tenant isolation + role & read-only enforcement + unmapped policy; M-01 populated `0001` → `0004` historical finding alias resolution via CLI & HTTP |
| Supply-chain CLI (`check_supply_chain.py all`, Python `3.14.4` & `3.12.16`) | 2 | 0 | 0 | Both interpreters: 6 locks valid (52 Python, 0 browser, 1 image), identical 55-file deterministic archive `sha256=d53f350638505d2023ed1c87033ce183e7a0fed7a950c095e5a6d214e21033a5`, verified 53-component CycloneDX 1.5 SBOM, 5/5 offline isolated checks, 27 negative/tamper rejections + 1 positive check |
| Static analysis (`ruff check src migrations tests tools/check_supply_chain.py`) | 1 | 0 | 0 | `rc=0`, `All checks passed!` (`0` errors) |
| Documentation & mirror validation (`tools/check_kit.py`) | 1 | 0 | 0 | 56 Markdown files, 426 local links, 40 ordered phases, exact full-plan mirror parity, offline `GF-017` regressions |
| Privacy & ignore probes (`tools/check_privacy.py`) | 106 | 0 | 0 | 88 exclusions + 18 eligible probes passed; static `.dockerignore` deny-all PASS |
| Synthetic tabletop (`tools/read_demo.py {first,update,compare}`) | 3 | 0 | 0 | All 3 modes exited 0 |
| Git hygiene, new-file eligibility, container cleanup & privacy scan | 1 | 0 | 0 | `git diff --check` clean, all 16 new files eligible, 0 privacy hits, 0 stray PostGIS containers, 0 staged files, 0 historical reports altered |

## Redacted evidence locations and test IDs

- Phase 04 implementation: `src/geofintrust/policies/demo_pay.py`, `src/geofintrust/cases/{models,rules,service}.py`, `src/geofintrust/integrations/http_app.py`, `src/geofintrust/operator_cli/{cli,__main__}.py`, `src/geofintrust/storage/{context,repository}.py`.
- Frozen synthetic fixtures & end-to-end regressions: `tests/fixtures/phase04_vertical_slice.json`, `tests/fixtures/phase04_case_gf017_snap1_expected.json`, `tests/fixtures/phase04_case_gf017_snap2_expected.json`, `tests/test_phase04_vertical_slice.py`.
- Supply-chain manifest & verifier: [supply_chain/policy.json](../../supply_chain/policy.json), [tools/check_supply_chain.py](../../tools/check_supply_chain.py).
- Deterministic 55-file clean-room archive SHA-256 (identical on Python `3.14.4` and `3.12.16`): `d53f350638505d2023ed1c87033ce183e7a0fed7a950c095e5a6d214e21033a5`.
- Roadmap Phase 04 exit-evidence mapping ([ROADMAP.md](ROADMAP.md)):
  - Single request traced across all five layers (`VerticalSliceTraceReceipt`: `validation` → `storage` → `point_in_time_read` → `deterministic_rules` → `read_only_case_response`).
  - Missing observations stay unknown (`GF-018`: `physical_location_status="unknown"`, `physical_travel_status="unestablished"`, unconfirmed sources `"unknown"`, `C-GEO="INSUFFICIENT_EVIDENCE"`).
  - Duplicate replay causes no extra finding (25x replay -> `0` findings, identical HTTP/CLI response; repeated conflicts deduplicate to `1` finding; preserves `T01`).
  - Neither LLMs nor MCP are required (verified by static AST import guard across all Phase 04 packages).
  - Matching CLI and HTTP JSON contracts frozen with synthetic fixtures (`GF-017` Snapshots 1 & 2 verified identically over loopback Uvicorn HTTP and CLI).

## Security, data rights, safety and privacy review

- **Defense-in-depth authorization & trusted clock separation:** HTTP (`X-GFT-Execution-Context`) and CLI (`GFT_EXECUTION_CONTEXT` / injected context) both verify HMAC-SHA256 sealed `TenantExecutionContext` capabilities exclusively against `TenantContextAuthority.current_time()` before executing fail-closed PostgreSQL `FORCE ROW LEVEL SECURITY` queries under `gft_reader_role`. Expired, forged, or wrong-role contexts fail closed even when querying earlier historical `as_of` cutoffs; future `as_of > current_time` cutoffs are rejected with `400` / exit `2`.
- **Non-disclosing denials & zero outbound egress:** Nonexistent cases, cross-tenant cases (`TENANT-B` reading `DEMO`), and pre-existence `as_of` cutoffs return identical `404` / exit `4` payloads. FastAPI disables external CDN Swagger/ReDoc docs (`docs_url=None`, `redoc_url=None`) and exposes only read-only `GET` routes (`POST` returns `405`).
- **Temporal non-leakage & evidence integrity:** Both events (`occurred_at <= as_of AND available_at <= as_of` via SQL + `FeatureConsumerBoundary`) and source completeness watermarks (`confirmed_at <= as_of AND available_at <= as_of`, H-01) prevent backdated late arrivals from mutating earlier snapshots. `validate_case_response_evidence()` rejects fabricated or post-cutoff `evidence_ids` in decisions and control assessments.
- **Quarantine privacy & secret redaction:** Secret-bearing and untrusted extra-field payloads quarantine with allowlisted categories and suppressed `event_id_hint`, and zero secrets, tokens, or connection credentials appear in quarantine records, HTTP responses, or CLI output.
- **Privacy & Git discipline ([SECURITY.md](../../SECURITY.md) & [ADR-11](../decisions/DECISIONS.md)):** Zero personal identities, Git metadata values, local paths, or system inventories recorded. Zero Git staging, commits, or pushes occurred.

## Limitations, residual risks and rollback

- **Limitations:** Engineering self-verified Phase 04 without separate external human review. Only synthetic fixtures and the fictional `DEMO-PAY@1` policy are implemented; no real geographical context (Phase 05), SimPy world (Phase 06), financial ledger (Phase 07), map UI (Phase 10), ML models (Phases 12–17), OIDC/Keycloak IAM (Phase 18), or institutional policy registry (Phase 23) exist yet.
- **Preserved legacy migration limitations (unchanged from Phase 03A for future remediation):**
  - Historical pre-`0004` backfilled rows default `available_at = confirmed_at` because platform knowledge timestamps were not stored separately prior to migration `0004`.
  - Populated pre-`0002` migration consolidation retains the earliest canonical `finding_id` per duplicate conflict variant alongside `operations.quality_finding_aliases` traceability and reconciles any pre-`0002` untracked quarantine purge delta under `PRE_0002_UNTRACKED_PURGE_RECONCILED` (per-purge timestamps/principals did not exist in schema `0001`).
- **Residual risks:** `TenantContextAuthority` uses an ephemeral runtime HMAC signing key for local/test isolation until Phase 18 OIDC/Keycloak + managed key rotation. The Phase 04 read-only case lookup binds cases directly by `trace_id` (defaulting to `case_id`) over `evidence.observable_events`; dedicated case-assignment tables, cursors (`GET /v1/cases/{id}/changes`), and reviewer disposition workflows belong to later phases. Periodic `pip-audit` and `postgis/postgis` digest refreshes remain scheduled by `2027-03-29 UTC`.
- **Rollback:** Phase 04 adds zero database migrations (`0001`–`0004` untouched), touches zero persistent databases, leaves system Python untouched, and performs zero Git commits; removing the new Phase 04 modules/fixtures/tests and reverting the Phase 04 doc/manifest edits restores the exact Phase 03A final-corrected baseline.

## Next permitted milestone and owner decision

- **Phase 04 · Build a first vertical slice:** `PASS WITH LIMITATIONS` (completes Foundation Target A `00–04` with `81` passed, `0` failed, `0` skipped tests under `GFT_REQUIRE_LIVE_DB=1`).
- **Phase 05 · Real geographical context:** Planned; execution stopped strictly after Phase 04 awaiting separate explicit owner authorization.
- **Git checkpoint:** Remains exclusively under owner control (zero Git staging, commits, or pushes performed).
