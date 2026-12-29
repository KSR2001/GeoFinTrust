# Phase 01 completion record (Phase 01A)

## Phase ID and objective

**Executive summary — Phase 01A: PASS WITH LIMITATIONS; Phase 01 overall: IN PROGRESS (BLOCKED pending explicit owner dependency approval for Phase 01B).**

Phase 01 establishes a reproducible CPU-first environment, separated supply-chain lock architecture, offline clean-room rebuild and CycloneDX 1.5 SBOM verification, tamper-rejection checks, and a vetted Foundation dependency proposal. In strict compliance with [AGENTS.md](../../AGENTS.md), [the dependency policy](DEPENDENCIES.md), and [the development workflow](DEVELOPMENT_WORKFLOW.md), **zero unapproved third-party packages or container images were installed, and zero Git staging, commit, or push actions were performed.**

## Owner role, reviewer role and review date

Platform owns Phase 01. Engineering prepared this Phase 01A record on 2026-12-29 UTC. Independent review and explicit owner approval of [the Phase 01 dependency proposal](DEPENDENCY_PROPOSAL_01.md) and [ADR-12](../decisions/DECISIONS.md) remain pending.

## Status, unmet prerequisites and dependencies

- **Prerequisite satisfied:** Phase 00 closed with `PASS WITH LIMITATIONS` in [the Phase 00D verification record](PHASE_00D_REPORT.md).
- **Working tree at preflight:** Clean checkout (`0` modified/untracked files, `0` staged changes before Phase 01 edits).
- **Unmet gate for full Phase 01 closure (Phase 01B):** Explicit owner approval of the candidate packages and container image in [DEPENDENCY_PROPOSAL_01.md](DEPENDENCY_PROPOSAL_01.md) (including licence review for `psycopg` `LGPL-3.0-only` and `postgis/postgis` `GPL-2.0-or-later` container service boundary), followed by isolated resolution of exact wheel SHA-256 hashes, OSV advisory scanning, immutable image digest pinning, and clean-room external wheel installation verification.

## Changes and affected contracts

Created 11 files:

- [pyproject.toml](../../pyproject.toml) — PEP 621 project baseline (`geofintrust 0.1.0.dev0`, `requires-python = ">=3.12,<3.15"`, zero unapproved third-party dependencies).
- [supply_chain/policy.json](../../supply_chain/policy.json) — machine-readable supply-chain policy, trusted origins, six separated lock track definitions, CPU-first default, and explicit 19-file clean-build manifest.
- `supply_chain/locks/` — six separated approved-empty baseline locks: `runtime.lock.txt`, `development.lock.txt`, `research-cpu.lock.txt`, `research-accel.lock.txt`, `browser.lock.json`, and `images.lock.json`.
- [tools/check_supply_chain.py](../../tools/check_supply_chain.py) — zero-dependency standard-library verifier (`compat`, `verify`, `rebuild`, `offline-test`, `selftest`, `all`) with CycloneDX 1.5 JSON SBOM emission.
- [docs/delivery/DEPENDENCY_PROPOSAL_01.md](DEPENDENCY_PROPOSAL_01.md) — vetted Foundation dependency proposal (6 runtime Python packages, 3 development/quality packages, 1 PostGIS container image) plus deferred tracks and Phase 01B admission gates.
- `docs/delivery/PHASE_01_REPORT.md` — this record.

Modified 8 existing files:

- [docs/decisions/DECISIONS.md](../decisions/DECISIONS.md) — proposed `ADR-12` (Python 3.12 primary wheel target, six separated lock tracks, zero-dependency verification/SBOM, two-stage Phase 01A/01B gate).
- [docs/delivery/DEPENDENCIES.md](DEPENDENCIES.md) — linked Phase 01A proposal, policy manifest, and offline verifier.
- [GeoFinTrust-Full-Plan.md](../../GeoFinTrust-Full-Plan.md) — synchronized mirrored sections (`DEPENDENCIES.md`, `DECISIONS.md`, and new section 25 `DEPENDENCY_PROPOSAL_01.md`).
- [README.md](../../README.md), [AGENTS.md](../../AGENTS.md), and [CONTRIBUTING.md](../../CONTRIBUTING.md) — documented the fourth standard-library offline script (`tools/check_supply_chain.py all`).
- `tools/check_kit.py` — registered `DEPENDENCY_PROPOSAL_01` and `PHASE_01_REPORT` in the documentation manifest and registered `pyproject.toml`, `supply_chain/policy.json`, and `tools/check_supply_chain.py` as local assets.
- [PROJECT_STATUS.md](../../PROJECT_STATUS.md) — recorded Phase 01A `PASS WITH LIMITATIONS` and Phase 01 `In progress, blocked pending owner dependency approval for 01B`.

No runtime event schema, control semantics, synthetic fixture (`examples/first.json`, `examples/update.json`), or protected notice (`LICENSE`) changed.

## Software versions, generic execution mode, command and fixture versions

- **Generic execution mode:** `cpu-only (default)`; optional accelerator not required for baseline. No host, OS, hardware, network, or path inventory collected.
- **Transient software compatibility observed:** Python `3.14.4` (active `python3`, isolated `venv` compatible), Python `3.12.16` (`python3.12`, isolated `venv` compatible), Git `2.53.0`, Node `24.21.0`, npm `11.19.0`, Docker CLI `29.10.2` (daemon reachable).
- **Fixtures:** Fixed synthetic `GF-017` first and update snapshots, `DEMO-PAY@1` (no separate fixture schema version).
- **Commands verified:**

```sh
python3 -I -B tools/check_kit.py
python3 -I -B tools/check_privacy.py
python3 -I -B tools/read_demo.py first
python3 -I -B tools/read_demo.py update
python3 -I -B tools/read_demo.py compare
python3 -I -B tools/check_supply_chain.py all
python3.12 -I -B tools/check_supply_chain.py all
git diff --check
```

## Expected versus measured results, pass, fail and skipped counts

| Check | Expected | Measured | Status |
|---|---|---|---|
| Kit structure & mirror (`check_kit.py`) | Registered Markdown inventory, local links, 40 ordered phases, exact full-plan mirror, case regressions | 47 Markdown files, 278 local links, 40 phases, all regressions passed | PASS |
| Privacy & ignore probes (`check_privacy.py`) | 88 exclusions + 18 eligible probes pass; `.dockerignore` deny-all (`**`) | 106 passed, 0 failed; Docker static policy PASS | PASS |
| Synthetic case modes (`read_demo.py`) | `first`, `update`, `compare` valid with zero actions performed | All 3 modes exited 0 with unchanged `GF-017` outcomes | PASS |
| Compatibility check (`compat`, Python 3.14 & 3.12) | Generic CPU-only compatibility on both interpreters without host inventory | Both `3.14.4` and `3.12.16` reported `isolated_stdlib_venv: compatible` | PASS |
| Lock policy validation (`verify`) | 6 separated empty baseline locks valid, zero unapproved packages, closed Docker context | Valid across all 6 tracks (0 external python, 0 browser, 0 images) | PASS |
| Clean-room rebuild & SBOM (`rebuild`) | Two independent ephemeral builds produce identical SHA-256 across Python 3.14 and 3.12; valid CycloneDX 1.5 SBOM | Identical `sha256=77297e55dc01259a73c056c9b582b43473331782136e0fddbba854e0347890f4` (19 files) on both `3.14.4` and `3.12.16`; CycloneDX 1.5 SBOM verified | PASS |
| Isolated offline test path (`offline-test`) | Ephemeral `--without-pip` venv runs 5 CPU-only checks with proxies cleared | 5 of 5 isolated checks passed on both `3.14.4` and `3.12.16` | PASS |
| Negative & tamper regressions (`selftest`) | Reject unexpected package, unpinned spec, missing/malformed hash, extra-index/URL, unapproved `pyproject.toml`, unpinned/untrusted image, enabled browser scripts, tampered SBOM/artifact, overlapping CPU/accel locks, open `.dockerignore`; accept approved synthetic lock | 14 negative/tamper rejections and 1 positive approved-lock check passed | PASS |
| New file ignore eligibility (`git check-ignore`) | None of the 11 new Phase 01 files match `.gitignore` exclusions | 0 of 11 accidentally ignored | PASS |
| Tracked diff whitespace (`git diff --check`) | No whitespace errors in modified tracked files | Clean (exit 0) | PASS |
| External wheel lock resolution, OSV `pip-audit`, and container digest pull (Phase 01B) | Requires explicit owner dependency approval before installation | Deferred / skipped pending owner approval (0 external packages installed) | SKIPPED (GATED) |

**Totals:** 10 passed, 0 failed, 1 intentionally gated/skipped (Phase 01B external dependency installation and online advisory scan).

**Defects caught and fixed during Phase 01A:**
- During cross-interpreter testing, `venv.create(td, with_pip=False)` failed on `python3.12` because the API defaults to `symlinks=False` rather than matching the `python -m venv` CLI convention (`symlinks=(os.name != "nt")`). Passing `symlinks=(os.name != "nt")` resolved the defect and was re-verified on both `3.12.16` and `3.14.4`.
- During kit verification, `tools/check_kit.py` rejected a non-roadmap `# Phase 01 ...` H1 heading in the mirrored proposal under its numeric-heading rule. Renaming the heading to `# Toolchain baseline and Foundation dependency proposal` satisfied the check without weakening validation rules.

## Redacted evidence locations and test IDs

- Clean-room build manifest and separated lock policy: [supply_chain/policy.json](../../supply_chain/policy.json) and `supply_chain/locks/*`.
- Deterministic offline build archive SHA-256 (19 reviewed files): `77297e55dc01259a73c056c9b582b43473331782136e0fddbba854e0347890f4` (reproduced identically in ephemeral builds across Python `3.14.4` and `3.12.16`; no build artifact left in workspace).
- Vetted Foundation package & image proposal: [docs/delivery/DEPENDENCY_PROPOSAL_01.md](DEPENDENCY_PROPOSAL_01.md).
- Architecture decision proposal: `ADR-12` in [docs/decisions/DECISIONS.md](../decisions/DECISIONS.md).
- Acceptance matrix mapping: Foundation prerequisite for `T01`–`T26` ([ACCEPTANCE.md](ACCEPTANCE.md)); no Phase 02+ acceptance tests are claimed complete.

## Security, data rights, safety and privacy review

- **Zero unapproved external code executed or installed:** Public package metadata (official publishers, source repositories, licences, Python 3.12–3.14 support lines) was reviewed read-only before any installation; no remote scripts, `pip install`, `npm ci`, or `docker pull` ran.
- **Privacy compliance ([SECURITY.md](../../SECURITY.md) & [ADR-11](../decisions/DECISIONS.md)):** All new files, tool outputs, and this report exclude developer identities, Git author/committer values, local filesystem paths, hostnames, OS/hardware specifications, and system inventories. `LICENSE` and Git history were untouched.
- **Licence review flagged for owner:** Proposed `psycopg` (`LGPL-3.0-only`) and `postgis/postgis` (underlying PostGIS `GPL-2.0-or-later`, consumed as an isolated external database service) differ from GeoFinTrust's `Apache-2.0` licence and are explicitly flagged in [DEPENDENCY_PROPOSAL_01.md](DEPENDENCY_PROPOSAL_01.md) for owner sign-off.
- **Git hygiene:** Zero files were staged, committed, or pushed; repository Git configuration and history remain unchanged.

## Limitations, residual risks and rollback

- **Limitations:** Clean-room reproducibility and CycloneDX 1.5 SBOM emission are currently verified over the 19-file stdlib-only baseline (0 approved external components). Exact patch versions, full transitive wheel trees, SHA-256 wheel hashes, live OSV `pip-audit` results, and immutable `postgis/postgis@sha256:...` container digests remain unverified until Phase 01B is authorized.
- **Residual risks:** Package advisories change continuously; online metadata checks reflect the review date only and must be repeated with exact pinned versions during Phase 01B. Static `.dockerignore` verification does not test a real container build until a reviewed Dockerfile exists.
- **Rollback:** Because no packages were installed and no Git commit occurred, reverting Phase 01A requires only removing the 11 newly created files and restoring the 8 modified tracked files after owner review.

## Next permitted milestone and owner decision

- **Phase 01A:** `PASS WITH LIMITATIONS`.
- **Phase 01 overall:** `IN PROGRESS` (blocked at the Phase 01B dependency-approval boundary).
- **Phase 02:** Remains `BLOCKED` pending Phase 01 closure and separate authorization.
- **Owner decisions required before Phase 01B:**
  1. Approve, narrow, or amend the candidate Foundation packages and image in [docs/delivery/DEPENDENCY_PROPOSAL_01.md](DEPENDENCY_PROPOSAL_01.md) (including licence acceptance for `psycopg` `LGPL-3.0-only` and isolated `postgis/postgis` container service) and review proposed `ADR-12` in [docs/decisions/DECISIONS.md](../decisions/DECISIONS.md).
  2. Authorize **Phase 01B** to resolve exact wheel SHA-256 hashes inside an isolated Python `3.12` virtual environment, run `pip-audit`, pin the container digest (if approved), verify clean-room external wheel rebuild + SBOM, and close Phase 01.
  3. Independently review and handle any Git staging/commit actions under owner control.
