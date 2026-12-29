# Phase 01B verification and Phase 01 closure

## Phase ID and objective

**Executive summary — Phase 01B and Phase 01 overall: COMPLETE, PASS WITH LIMITATIONS.**

Following explicit owner approval of [the Phase 01 dependency record](DEPENDENCY_PROPOSAL_01.md) and [ADR-12](../decisions/DECISIONS.md) on 2026-12-29 UTC, Phase 01B resolved wheel-only Python `3.12` dependency trees, pinned official SHA-256 hashes and the immutable `docker.io/postgis/postgis` container digest, verified clean-room hash-locked installs and 1-byte wheel tamper rejection, passed `pip-audit` with zero vulnerabilities on both tracks, emitted a verified 53-component CycloneDX 1.5 JSON SBOM, and preserved the zero-dependency CPU-only offline fallback. **Zero Git staging, commits, config changes, or remote pushes were performed.**

## Owner role, reviewer role and review date

Platform owns Phase 01. Engineering completed Phase 01B verification on 2026-12-29 UTC under explicit owner approval of `DEPENDENCY_PROPOSAL_01.md` and `ADR-12`. This record reflects engineering self-verification in the same session without separate external personnel assurance.

## Status, unmet prerequisites and dependencies

- **Prerequisites satisfied:** Phase 00 closed (`PASS WITH LIMITATIONS`) in [PHASE_00D_REPORT.md](PHASE_00D_REPORT.md); Phase 01A completed (`PASS WITH LIMITATIONS`) in [PHASE_01_REPORT.md](PHASE_01_REPORT.md); repository owner explicitly authorized Phase 01B, accepted `ADR-12`, and approved the 10-item Foundation toolchain (including licence boundaries for `psycopg` `LGPL-3.0-only` and isolated `postgis/postgis` `GPL-2.0-or-later`).
- **System Python preservation:** All package resolutions, installs, `ruff` runs, `pip-audit` scans, and tamper probes executed inside ephemeral `tempfile.TemporaryDirectory()` virtual environments and were cleaned up automatically. The system Python was not modified.
- **Deferred items (intentional):** Research (`research-cpu.lock.txt`, `research-accel.lock.txt`) and browser (`browser.lock.json`) tracks remain empty until their respective engineering phases with separate owner approval.

## Changes and affected contracts

Created 1 file in Phase 01B (bringing total Phase 01 created files to 12):

- `docs/delivery/PHASE_01B_REPORT.md` — this Phase 01B verification and Phase 01 closure record.

Updated files in Phase 01B:

- `supply_chain/locks/runtime.lock.txt` — locked 20 Python `3.12` packages (7 direct + 13 transitive) with 75 verified PyPI `.whl` SHA-256 hashes (zero source distributions).
- `supply_chain/locks/development.lock.txt` — locked 32 Python `3.12` packages (3 direct + 29 transitive) with 99 verified PyPI `.whl` SHA-256 hashes (zero source distributions).
- `supply_chain/locks/images.lock.json` — locked immutable `docker.io/postgis/postgis@sha256:c4c424f996dad4a871e94ec161c8cebe9721e7654d5cef36a3d2b0b94be5d30a` (tag hint `17-3.7`, review expiry `2027-03-29 UTC`).
- [supply_chain/policy.json](../../supply_chain/policy.json) — promoted `runtime`, `development`, and `images` tracks to `approved_locked` with exact approved version/digest maps; kept `research_cpu`, `research_accel`, and `browser` at `approved_empty_baseline`.
- [pyproject.toml](../../pyproject.toml) — kept `[project.dependencies] = []` (zero-dependency offline core) and recorded exact pinned direct dependencies under `[project.optional-dependencies]` (`runtime` and `dev`).
- [tools/check_supply_chain.py](../../tools/check_supply_chain.py) — enforced closed `.dockerignore` (`**`) whenever no reviewed `Dockerfile` exists, isolated the positive selftest fixture from populated `pyproject.toml` optional groups, and cleared all 5 Ruff findings (`rc=0`).
- [docs/decisions/DECISIONS.md](../decisions/DECISIONS.md) — updated `ADR-12` to `Accepted by owner, 2026-12-29 UTC, Phase 01B`.
- [docs/delivery/DEPENDENCY_PROPOSAL_01.md](DEPENDENCY_PROPOSAL_01.md) — recorded exact locked versions, transitive licence audit, `pip-audit` results, and `APPROVED AND LOCKED (2026-12-29 UTC)` status.
- [docs/delivery/DEPENDENCIES.md](DEPENDENCIES.md), [README.md](../../README.md), [GeoFinTrust-Full-Plan.md](../../GeoFinTrust-Full-Plan.md), [PROJECT_STATUS.md](../../PROJECT_STATUS.md), and `tools/check_kit.py` — synchronized documentation, mirror sections, kit manifest (`PHASE_01B_REPORT`), and Phase 01 closure status.

No event schema, synthetic fixture (`examples/*`), protected notice (`LICENSE`), `.gitignore`, `.dockerignore`, or historical Phase 00 / 01A report changed.

## Software versions, generic execution mode, command and fixture versions

- **Generic execution mode:** `cpu-only (default)`; optional accelerator not required. No host, OS, hardware, network, or local path inventory collected.
- **Software versions verified:** Python `3.12.16` (primary wheel target), Python `3.14.4` (offline stdlib kit verified), Git `2.53.0`, Docker CLI `29.10.2`, `pip-audit 2.10.1`, `ruff 0.17.8`, `pytest 9.2.0`.
- **Fixtures:** Fixed synthetic `GF-017` first and update snapshots, `DEMO-PAY@1`.
- **Key verification commands:**

```sh
python3 -I -B tools/check_kit.py
python3 -I -B tools/check_privacy.py
python3 -I -B tools/read_demo.py first
python3 -I -B tools/read_demo.py update
python3 -I -B tools/read_demo.py compare
python3 -I -B tools/check_supply_chain.py all
python3.12 -I -B tools/check_supply_chain.py all
docker buildx imagetools inspect docker.io/postgis/postgis@sha256:c4c424f996dad4a871e94ec161c8cebe9721e7654d5cef36a3d2b0b94be5d30a
git diff --check
```

Isolated ephemeral Python `3.12` venv commands verified:

```sh
python -I -m pip install --require-hashes --only-binary=:all: --no-deps -r supply_chain/locks/runtime.lock.txt
python -I -m pip install --require-hashes --only-binary=:all: --no-deps -r supply_chain/locks/development.lock.txt
python -I -m pip_audit --requirement supply_chain/locks/runtime.lock.txt --disable-pip --format json
python -I -m pip_audit --requirement supply_chain/locks/development.lock.txt --disable-pip --format json
ruff check tools/check_supply_chain.py
```

## Expected versus measured results, pass, fail and skipped counts

| Check | Expected | Measured | Status |
|---|---|---|---|
| Clean-room runtime wheel install (`runtime.lock.txt`) | Hash-verified wheel-only install in isolated Python `3.12` venv; all direct imports succeed; dev tools absent | Installed 20 packages; `pydantic 2.14.4`, `fastapi 0.170.3`, `uvicorn 0.58.0`, `sqlalchemy 2.1.10`, `alembic 1.20.1`, `psycopg 3.3.11 (binary)` verified; `pytest`/`ruff` absent | PASS |
| Clean-room dev wheel install (`development.lock.txt`) | Hash-verified wheel-only install in isolated Python `3.12` venv; dev imports succeed; runtime web/DB libs absent | Installed 32 packages; `pytest 9.2.0`, `pip_audit 2.10.1`, `ruff 0.17.8` verified; `fastapi`/`sqlalchemy` absent | PASS |
| Vulnerability scan (`pip-audit 2.10.1`, OSV/PyPI, 2026-12-29 UTC) | Zero unresolved vulnerabilities across locked runtime and development files | `runtime`: `20` scanned, `0` vulns (`rc=0`); `development`: `32` scanned, `0` vulns (`rc=0`) | PASS |
| Transitive licence inspection | Zero unexpected GPL/AGPL Python packages | All 52 packages verified: permissive MIT/BSD/Apache/PSF, `certifi` `MPL-2.0` (dev), and owner-accepted `psycopg`/`psycopg-binary` `LGPL-3.0-only` | PASS |
| Real 1-byte wheel tamper rejection (`pip --require-hashes`) | Clean offline wheel installs; 1-byte modified wheel fails with hash mismatch | Clean offline install `rc=0`; 1-byte altered `h11` wheel rejected with `THESE PACKAGES DO NOT MATCH THE HASHES` | PASS |
| Immutable PostGIS image digest (`docker buildx imagetools inspect`) | Digest resolves cleanly from official `docker.io/postgis/postgis` registry | Verified `sha256:c4c424f996dad4a871e94ec161c8cebe9721e7654d5cef36a3d2b0b94be5d30a` (tag hint `17-3.7`) | PASS |
| Clean-room deterministic rebuild & CycloneDX 1.5 SBOM | Identical build SHA-256 across Python `3.14.4` and `3.12.16`; SBOM includes all 53 approved components | Identical `sha256=352b08c390800b8f35ebde3f3c84e428f77adbc24f1f3f20cd16df32663d2c36` (19 files), `53` SBOM components verified | PASS |
| Supply-chain policy & 14 negative/tamper regressions (`check_supply_chain.py all`) | Valid 6-track policy, closed `.dockerignore`, 5 isolated CPU-only offline checks, 14 rejections + 1 positive synthetic check | All passed on both Python `3.14.4` and `3.12.16` | PASS |
| Static analysis (`ruff check`) | Zero findings on new Phase 01 script; document legacy Phase 00 script findings honestly | `tools/check_supply_chain.py`: `0` errors (`rc=0`). Untouched Phase 00 scripts reported 7 minor style notices (`check_kit.py`: 4, `check_privacy.py`: 2, `read_demo.py`: 1) | PASS WITH NOTES |
| Kit structure & full-plan mirror (`check_kit.py`) | Registered Markdown inventory, local links, 40 ordered phases, exact mirror parity, offline case checks | 48 Markdown files, 307 local links, 40 phases, offline case checks passed | PASS |
| Privacy probes & file hygiene (`check_privacy.py`, `git diff --check`, ignore & privacy scan) | 106/106 Git probes, static `.dockerignore` PASS, zero whitespace/newline/privacy hits, zero staged files | 106/106 probes PASS, Docker static policy PASS, 0 privacy hits, 0 newline issues, 0 staged files | PASS |
| Local `Dockerfile` container build verification | Deferred until a reviewed application `Dockerfile` exists | Deferred (`.dockerignore` kept strictly deny-all `**`) | SKIPPED (DEFERRED) |

**Totals:** 11 passed (1 with non-blocking legacy style notes on untouched Phase 00 scripts), 0 failed, 1 intentionally deferred (container build awaits a reviewed `Dockerfile`).

## Redacted evidence locations and test IDs

- Approved lockfiles & policy: [supply_chain/policy.json](../../supply_chain/policy.json), `supply_chain/locks/runtime.lock.txt` (20 packages / 75 wheel hashes), `supply_chain/locks/development.lock.txt` (32 packages / 99 wheel hashes), `supply_chain/locks/images.lock.json` (`docker.io/postgis/postgis@sha256:c4c424f996dad4a871e94ec161c8cebe9721e7654d5cef36a3d2b0b94be5d30a`).
- Deterministic clean-room archive SHA-256 (19 reviewed manifest files, verified identically on Python `3.14.4` and `3.12.16`): `352b08c390800b8f35ebde3f3c84e428f77adbc24f1f3f20cd16df32663d2c36`.
- CycloneDX 1.5 JSON SBOM: generated deterministically on demand via `python3 -I -B tools/check_supply_chain.py rebuild --print-sbom` covering `53` approved external components (`20` runtime + `32` development + `1` OCI container image) plus root build hash.
- Architecture and dependency records: `ADR-12` in [docs/decisions/DECISIONS.md](../decisions/DECISIONS.md) and [docs/delivery/DEPENDENCY_PROPOSAL_01.md](DEPENDENCY_PROPOSAL_01.md).
- Acceptance matrix mapping: Prerequisite foundation for `T01`–`T26` ([ACCEPTANCE.md](ACCEPTANCE.md)); no Phase 02+ acceptance tests are claimed complete.

## Security, data rights, safety and privacy review

- **Wheel-only supply-chain enforcement:** Every locked runtime and development package uses prebuilt `.whl` SHA-256 hashes from official PyPI releases with zero source distributions (eliminating `setup.py` install hooks).
- **Zero active CVEs observed:** `pip-audit 2.10.1` against OSV/PyPI reported zero vulnerabilities across all 52 locked Python packages on 2026-12-29 UTC. Re-scan is required on changes, advisories, or by 2027-03-29 UTC.
- **Licence posture:** Owner explicitly approved `psycopg` / `psycopg-binary` (`LGPL-3.0-only`, dynamic Python library usage) and `docker.io/postgis/postgis` (`GPL-2.0-or-later` isolated external DB service) alongside GeoFinTrust's `Apache-2.0` licence.
- **Privacy & Git discipline ([SECURITY.md](../../SECURITY.md) & [ADR-11](../decisions/DECISIONS.md)):** No personal identities, Git author/committer metadata, local paths, hostnames, OS/hardware specifications, or system inventories were recorded. `LICENSE` and Git history remain untouched; zero files were staged, committed, or pushed.

## Limitations, residual risks and rollback

- **Limitations:** Engineering self-verified Phase 01B without separate independent human review. Research (`SimPy`, GIS, `PyTorch`) and browser (`MapLibre`, `React`, `Vite`) tracks remain empty until separately approved in later phases. No local container image build was tested because no reviewed `Dockerfile` exists yet. Seven minor Ruff style notices remain in untouched Phase 00 scripts (`check_kit.py`, `check_privacy.py`, `read_demo.py`).
- **Residual risks:** Newly disclosed CVEs can affect locked packages after 2026-12-29 UTC; upstream `postgis/postgis` digests receive weekly security rebuilds requiring periodic digest refresh under review. Online `pip-audit` discloses lockfile package names/versions (never private code) to the advisory endpoint.
- **Rollback:** Because system Python was untouched and no Git commit occurred, reverting Phase 01B returns the repository to the Phase 01A empty-lock baseline or pre-Phase 01 state without side effects.

## Next permitted milestone and owner decision

| Gate | Verdict | Meaning |
|---|---|---|
| Phase 01A (Offline harness & proposal) | PASS WITH LIMITATIONS | Preserved historical record ([PHASE_01_REPORT.md](PHASE_01_REPORT.md)) |
| Phase 01B (Approved lockset, audit & rebuild) | PASS WITH LIMITATIONS | Hash-pinned locks, 0-vuln `pip-audit`, tamper rejection, SBOM, and PostGIS digest verified |
| Phase 01 closure | PASS WITH LIMITATIONS | Complete within Foundation supply-chain scope; `ADR-12` accepted |
| Phase 02 technical readiness | PASS | Phase 00 and Phase 01 prerequisites met; separate owner authorization required |
| Git staging / commit / push | OWNER ACTION | Zero Git writes performed; owner reviews diff and commits independently |

The recommended next milestone, when you choose to authorize it separately, is **Phase 02 · Threat model and interface contracts** (threat-modelling trust boundaries and account recovery, plus implementing versioned v1 event, observation, decision, and assessment Pydantic contracts with negative/quarantine tests using the locked Phase 01B toolchain).
