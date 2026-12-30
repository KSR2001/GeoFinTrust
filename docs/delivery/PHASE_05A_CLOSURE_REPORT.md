# Phase 05A Final Closure Report — F-01 Activation Consistency & Test-Count Erratum

- **Date (UTC):** 2026-12-30
- **Phase:** `05A` (Final targeted closure — `F-01` operational vs historical activation consistency and `PHASE_05A_FINAL_CORRECTION_REPORT.md` test-count erratum)
- **Owner role:** GIS / Platform Engineering
- **Execution mode:** `cpu-only` (default; zero accelerators, zero new external packages or migrations)
- **Software versions:** Python `3.12.16` (locked isolated runtime/dev tracks per `ADR-12`), PostgreSQL `17` / PostGIS `3.7` (pinned digest `sha256:c4c424f996dad4a871e94ec161c8cebe9721e7654d5cef36a3d2b0b94be5d30a`), Alembic `1.20.1`, FastAPI `0.170.3`, Pydantic `2.14.4`, SQLAlchemy `2.1.10`, `psycopg` `3.3.11`, `pytest` `9.2.0`, `ruff` `0.17.8`
- **Final verdict:** `PASS WITH LIMITATIONS`

## 1. Executive summary and final verdict

An independent read-only review confirmed that all four previous follow-up findings (`R-01`, `R-02`, `R-03`, `R-04`) were corrected and identified two final closure items:

1. **`F-01` — Operational and historical activation consistency:** Following an authorized historical replay activating `V3` (`effective activated_at = 10:02`, `trusted recorded_at = 10:36`) after `V1` (`10:01`) and `V2` (`10:26`), current operational selection returned `V3` while historical reconstruction at `10:36` and `10:37` returned `V2`.
2. **Test-count breakdown erratum:** Section 6 of the historical report `PHASE_05A_FINAL_CORRECTION_REPORT.md` misattributed 3 collected test cases between `test_phase02_contracts.py` (reported `46`, actual `49`) and `test_phase04_vertical_slice.py` (reported `14`, actual `11`), while summing to the correct total of `122`.

This closure pass independently reproduced `F-01` against a disposable live PostgreSQL/PostGIS database (`1 failed in 5.31s`), corrected operational activation-history reconstruction in `src/geofintrust/geography/repository.py`, `provenance.py`, and `service.py` without adding migrations or dependencies, added 3 permanent live PostGIS regression tests covering all 21 required scenarios (`125 passed, 0 failed, 0 skipped`), preserved all historical reports (`PHASE_05_REPORT.md`, `PHASE_05A_REPORT.md`, `PHASE_05A_FINAL_CORRECTION_REPORT.md`) and migrations `0001`–`0006` unchanged, and reconciled exact pre- and post-correction per-module test-function and collected-case counts.

Final verdict: **`PASS WITH LIMITATIONS`**. All Phase 05A findings (`H-01`–`H-03`, `M-01`–`M-02`, resource hardening A & B, `R-01`–`R-04`, and `F-01`) are verified closed. Proposed `ADR-14` remains pending project-owner review and acceptance. Phase 06 has not begun.

## 2. F-01 independent review finding

Under the synthetic UTC timeline:
- `V1`: effective activation `10:01`, trusted platform recording `10:01`
- `V2`: effective activation `10:26`, trusted platform recording `10:26`
- `V3` (authorized historical replay): effective activation `10:02`, trusted platform recording `10:36`

The prior implementation returned `V3` for current operational lookups after `10:36`, yet returned `V2` for historical operational reconstruction at `10:36` and `10:37`.

## 3. Root-cause analysis

1. **Ordering mismatch:** `GeographyReadRepository.resolve_dataset_version_for_cutoff()` ordered `geography.dataset_activation_history` by `ORDER BY h.activated_at DESC, h.recorded_at DESC, h.id DESC` (prioritizing source-effective activation time over actual platform recording time). Because `V2`'s `activated_at` (`10:26`) was later than `V3`'s replayed `activated_at` (`10:02`), `V2` outranked `V3` even at `as_of >= 10:36`, disagreeing with `dataset_versions.is_active = true` (`V3`).
2. **Same-pattern issue on explicit-version cutoff lookup:** `GeographyReadRepository.get_version_activation_at_cutoff()` also ordered by `activated_at DESC` before `recorded_at DESC, id DESC`, which could misclassify a version reactivated via authorized backdated replay after an earlier deactivation.
3. **Silent obsolete-version fallback risk on expiry:** Filtering `effective_until` inside the same `WHERE` clause before `LIMIT 1` could silently skip an expired operational version and fall back to an obsolete superseded version instead of returning `historical_reference_unavailable`.

## 4. Pre-fix live PostGIS reproduction

An ephemeral live PostGIS reproduction harness ran against the unmodified code using controlled UTC clocks and distinguishable `V1`, `V2` (`PLC-V2`), and `V3` (`PLC-V3`) bundles (`1 failed in 5.31s`):

```text
CURRENT_OPERATIONAL=GEO-NRW-MS-DO@2026.12.30-v3 top_place=PLC-V3
HIST_1035=GEO-NRW-MS-DO@2026.12.30-v2 top_place=PLC-V2
HIST_1036=GEO-NRW-MS-DO@2026.12.30-v2 top_place=PLC-V2
HIST_1037=GEO-NRW-MS-DO@2026.12.30-v2 top_place=PLC-V2
AssertionError: F-01 REPRODUCED: current=GEO-NRW-MS-DO@2026.12.30-v3 vs hist@10:36=GEO-NRW-MS-DO@2026.12.30-v2 vs hist@10:37=GEO-NRW-MS-DO@2026.12.30-v2
```

## 5. Corrected operational activation semantics

`GeographyReadRepository.resolve_dataset_version_for_cutoff(as_of)` now operates as a deterministic two-step operational state-machine reconstruction:

1. **Step 1 — Latest recorded operational transition at or before `as_of`:**
   Query `geography.dataset_activation_history` across all actions (`activated`, `rolled_back`, `deactivated`) where `recorded_at <= :as_of AND activated_at <= :as_of`, ordered strictly by **`ORDER BY recorded_at DESC, id DESC LIMIT 1`**.
   - If no row exists -> no dataset was operationally activated by `as_of` (`None`).
   - If `action == 'deactivated'` -> operational geography was explicitly deactivated as of `as_of` (`None`; never resurrects earlier versions).
2. **Step 2 — Point-in-time dataset eligibility of the single operationally selected version:**
   Verify the selected `dataset_version_id` satisfies `imported_at <= :as_of`, `source_published_at <= :as_of`, `acquired_at <= :as_of`, `available_at <= :as_of`, `effective_from <= :as_of`, and `(effective_until IS NULL OR :as_of < effective_until)`.
   - If eligible -> return `(manifest, summary, act_rec)`.
   - If ineligible (for example, `effective_until` expired without an explicit rollback) -> return `None` (`historical_reference_unavailable`) rather than silently falling back to an obsolete superseded version.

`GeographyReadRepository.get_version_activation_at_cutoff(dataset_version_id, as_of)` applies the exact same `(recorded_at DESC, id DESC LIMIT 1)` rule per dataset version so staged, post-cutoff, or currently deactivated versions return `None` while reactivations (including authorized replays) take effect cleanly at `recorded_at`.

## 6. Effective-time versus platform-recording-time semantics

- `source_published_at`, `acquired_at`, `available_at`, `effective_from`, `effective_until`: source/dataset provenance and applicability window.
- `dataset_imported_at`: trusted UTC platform timestamp stamped inside the advisory lock when the dataset first entered `geography.dataset_versions`.
- `dataset_activated_at`: effective activation time (equal to `platform_now` for ordinary activations; may be earlier only under an explicit `HistoricalGeographyReplayContext` and always `<= recorded_at`).
- `dataset_activation_recorded_at` (newly exposed on `DatasetTemporalityResolution` in `provenance.py`): trusted UTC platform timestamp stamped inside the advisory lock when the platform actually transitioned operational state.

These two timestamps are never conflated: operational reconstruction follows `recorded_at` (and monotonic `id`), while `dataset_activated_at` preserves the historical source-effective activation time for audit and provenance.

## 7. Activation, rollback and deactivation ordering rules

- Every transition (`activated`, `rolled_back`, `deactivated`) acquires transaction-scoped `pg_advisory_xact_lock`, stamps `recorded_at = self.current_time()`, and appends one row with a strictly monotonic `id` (`BIGINT GENERATED BY DEFAULT AS IDENTITY`).
- Transitions sharing an identical `recorded_at` resolve deterministically via `id DESC` in both `resolve_dataset_version_for_cutoff` and `get_version_activation_at_cutoff`, matching the final committed `is_active` state in `dataset_versions`.
- Deactivation appends `action = 'deactivated'`, immediately making `as_of >= recorded_at` return `None` until an explicit subsequent activation or rollback occurs.

## 8. Exact cutoff-boundary evidence

Verified in `test_f01_live_postgis_replay_timeline_boundaries_rollback_deactivation_and_all_interfaces` and `test_f01_live_postgis_same_timestamp_tiebreak_effective_expiry_and_no_obsolete_fallback`:

| Cutoff (UTC) | Pre-fix result | Post-fix verified result | Verified geographical content |
|---|---|---|---|
| `10:00:59.999999` | `None` | `None` (`historical_reference_unavailable`) | No dataset / `dataset_unavailable` |
| `10:01:00.000000` | `V1` | `V1` | Base Münster place, `v1_dist` |
| `10:03:00.000000` | `V1` | `V1` | Base Münster place, `v1_dist` |
| `10:26:00.000000` | `V2` | `V2` | `PLC-F01-V2`, `v2_dist` (`> v1_dist`) |
| `10:35:00.000000` | `V2` | `V2` | `PLC-F01-V2`, `v2_dist` |
| `10:35:59.999999` | `V2` | `V2` | `PLC-F01-V2`, `v2_dist` |
| `10:36:00.000000` | `V2` (defect) | **`V3`** (`dataset_activated_at=10:02`, `dataset_activation_recorded_at=10:36`) | `PLC-F01-V3`, `F01 V3 Hub`, `v3_dist` (`> v2_dist`) |
| `10:37:00.000000` | `V2` (defect) | **`V3`** | `PLC-F01-V3`, `v3_dist` |
| Current operational after `10:36` | `V3` | **`V3`** (agrees with `10:36`/`10:37` across all 9 service/viewer interfaces) | `PLC-F01-V3`, `F01 V3 Hub`, `v3_dist`, viewer route = `v3_dist` |
| `10:39:59.999999` | — | `V3` | `PLC-F01-V3`, `v3_dist` |
| `10:40:00.000000` (rollback to `V1`) | — | `V1` | Base Münster place, `v1_dist` |
| `10:44:59.999999` | — | `V1` | Base Münster place, `v1_dist` |
| `10:45:00.000000` (deactivation) | — | `None` (`historical_reference_unavailable`) | Never resurrects `V1`/`V2`/`V3` |
| `10:49:59.999999` | — | `None` | Stays unavailable |
| `10:50:00.000000` (reactivation `V2`) | — | `V2` | `PLC-F01-V2` |
| `10:52:00.000000` (`V1` backdated replay after deactivation) | — | `V1` | Base Münster place; explicit pin of `V1` eligible at `10:52` |
| `11:10:00.000000` (`V3` `effective_until` expiry) | — | `None` (`historical_reference_unavailable`) | Never silently falls back to obsolete `V1`/`V2` |
| `11:15:00.000000` (explicit rollback to `V2`) | — | `V2` | `PLC-TIE-V2` |

## 9. Before-and-after dataset selection examples

- **Before F-01 fix:** After `V1 (10:01)` -> `V2 (10:26)` -> `V3 replay (eff 10:02, rec 10:36)`:
  - `svc.lookup_coordinate(MUENSTER_HBF)` -> `V3` (`PLC-V3`)
  - `svc.lookup_coordinate(MUENSTER_HBF, as_of=10:36)` -> `V2` (`PLC-V2`) — **inconsistent**
  - `svc.lookup_coordinate(MUENSTER_HBF, as_of=10:37)` -> `V2` (`PLC-V2`) — **inconsistent**
- **After F-01 fix:**
  - `svc.lookup_coordinate(MUENSTER_HBF)` -> `V3` (`PLC-F01-V3`)
  - `svc.lookup_coordinate(MUENSTER_HBF, as_of=10:35:59.999999)` -> `V2` (`PLC-F01-V2`)
  - `svc.lookup_coordinate(MUENSTER_HBF, as_of=10:36)` -> `V3` (`PLC-F01-V3`, `dataset_activated_at=10:02`, `dataset_activation_recorded_at=10:36`) — **consistent**
  - `svc.lookup_coordinate(MUENSTER_HBF, as_of=10:37)` -> `V3` (`PLC-F01-V3`) — **consistent**

## 10. Deterministic concurrent transition behavior

`test_f01_live_postgis_concurrent_replay_activation_and_pinned_read_consistency` executes concurrent writer transitions (normal activation `V2`, authorized backdated replay `V3`, rollback `V1`) synchronized via `threading.Barrier` alongside two concurrent reader threads calling `lookup_coordinate`, `route`, and `build_offline_viewer_scene`. Every read resolves one pinned `dataset_version_id` with matching marker place, road distance, and viewer scenario route, and the final operational version matches historical reconstruction at the latest `recorded_at`.

## 11. Files and contracts affected

- `src/geofintrust/geography/provenance.py` — Added optional `dataset_activation_recorded_at: UtcInstant | None = None` to `DatasetTemporalityResolution` and `build_temporality_resolution()`.
- `src/geofintrust/geography/repository.py` — Added `GeographyReadRepository.get_latest_activation_record()`; updated `resolve_dataset_version_for_cutoff()` to two-step `(recorded_at DESC, id DESC LIMIT 1)` operational reconstruction with zero obsolete-version fallback; updated `get_version_activation_at_cutoff()` to `(recorded_at DESC, id DESC LIMIT 1)`.
- `src/geofintrust/geography/service.py` — Populated `dataset_activation_recorded_at` consistently across explicit-pinned, current operational, historical, and retrospective resolutions in `resolve_dataset()`.
- `tests/test_phase05a_remediation.py` — Added 3 permanent live PostGIS F-01 regression test functions (`3` collected cases).
- `docs/delivery/PHASE_05A_CLOSURE_REPORT.md` (this report), `PROJECT_STATUS.md`, `docs/architecture/GEOGRAPHY.md`, `docs/architecture/DATA.md`, `docs/runbooks/STORAGE_OPERATIONS.md`, `docs/decisions/DECISIONS.md` (proposed `ADR-14` updated, still pending owner acceptance), `tools/check_kit.py`, and `GeoFinTrust-Full-Plan.md` mirror.

## 12. Database migration assessment

No schema change or new migration was required. Existing migration `0006_phase05a_activation_history.py` already stores `(id, dataset_version_id, action, activated_at, recorded_at, previous_dataset_version_id, reason)` with `CHECK (activated_at <= recorded_at)` and read-only application-role grants. Migrations `0001`–`0006` remain completely untouched.

## 13. Historical evidence preservation

All earlier phase reports remain preserved unchanged on disk, including `docs/delivery/PHASE_05_REPORT.md`, `docs/delivery/PHASE_05A_REPORT.md`, and `docs/delivery/PHASE_05A_FINAL_CORRECTION_REPORT.md`. All 122 previously passing tests remain preserved with every meaningful assertion intact.

## 14. Previous report test-count erratum

**Erratum for `docs/delivery/PHASE_05A_FINAL_CORRECTION_REPORT.md` (Section 6 — Previous correction preservation matrix):**

The historical report `docs/delivery/PHASE_05A_FINAL_CORRECTION_REPORT.md` (preserved unchanged as historical evidence) listed:
- `test_phase02_contracts.py`: reported as `46 passed` — **actual pre-correction count was `49` collected cases** (`20` test functions, including parametrized cases).
- `test_phase04_vertical_slice.py`: reported as `14 passed` — **actual pre-correction count was `11` collected cases** (`11` test functions).

The overall reported total (`122 passed`) was accurate because the `+3` / `-3` misattribution cancelled out. The exact verified pre-correction and post-correction per-module counts from `python -m pytest --collect-only -q tests` and `GFT_REQUIRE_LIVE_DB=1 python -m pytest -v tests` are recorded below.

## 15. Verified pre-correction test distribution

Measured directly via `python -m pytest --collect-only -q tests` prior to F-01 edits:

| Test module | Test functions | Collected cases (incl. parametrized) | Status |
|---|---:|---:|---|
| `tests/test_phase01_supply_chain.py` | 6 | 6 | Passed (6/6) |
| `tests/test_phase02_contracts.py` | 20 | 49 | Passed (49/49) |
| `tests/test_phase03_storage.py` | 15 | 15 | Passed (15/15) |
| `tests/test_phase04_vertical_slice.py` | 11 | 11 | Passed (11/11) |
| `tests/test_phase04a_remediation.py` | 11 | 12 | Passed (12/12) |
| `tests/test_phase05_geography.py` | 12 | 12 | Passed (12/12) |
| `tests/test_phase05a_remediation.py` | 15 | 17 | Passed (17/17) |
| **Total (pre-correction)** | **90** | **122** | **122 passed, 0 failed, 0 skipped** |

## 16. Verified post-correction test distribution

Measured directly via `python -m pytest --collect-only -q tests` and `GFT_REQUIRE_LIVE_DB=1 python -m pytest -v tests` after F-01 edits:

| Test module | Test functions | Collected cases (incl. parametrized) | Delta | Execution outcome |
|---|---:|---:|---:|---|
| `tests/test_phase01_supply_chain.py` | 6 | 6 | `0` | 6 passed, 0 failed, 0 skipped |
| `tests/test_phase02_contracts.py` | 20 | 49 | `0` | 49 passed, 0 failed, 0 skipped |
| `tests/test_phase03_storage.py` | 15 | 15 | `0` | 15 passed, 0 failed, 0 skipped |
| `tests/test_phase04_vertical_slice.py` | 11 | 11 | `0` | 11 passed, 0 failed, 0 skipped |
| `tests/test_phase04a_remediation.py` | 11 | 12 | `0` | 12 passed, 0 failed, 0 skipped |
| `tests/test_phase05_geography.py` | 12 | 12 | `0` | 12 passed, 0 failed, 0 skipped |
| `tests/test_phase05a_remediation.py` | 18 | 20 | `+3` | 20 passed, 0 failed, 0 skipped |
| **Total (post-correction)** | **93** | **125** | **`+3`** | **125 passed, 0 failed, 0 skipped** |

## 17. New F-01 regression cases

Three new permanent live PostGIS test functions (`3` collected cases) were added to `tests/test_phase05a_remediation.py`:

1. `test_f01_live_postgis_replay_timeline_boundaries_rollback_deactivation_and_all_interfaces` — Exercises `V1 (10:01)`, `V2 (10:26)`, staged `V3 (10:30)`, authorized `V3` replay (`eff 10:02 / rec 10:36`), microsecond boundaries (`10:00:59.999999`, `10:35:59.999999`, `10:36:00`, `10:37:00`), agreement across all 9 service and viewer interfaces with distinct marker places, hubs, and road distances, rollback `V3 → V1 (10:40)`, deactivation (`10:45`), reactivation (`V2` at `10:50`, `V1` backdated replay at `10:52`), idempotent repeat imports/activations, and explicit-pin eligibility/retrospective checks.
2. `test_f01_live_postgis_same_timestamp_tiebreak_effective_expiry_and_no_obsolete_fallback` — Exercises multiple transitions at identical `recorded_at = 10:55:00`, activation+deactivation at identical `recorded_at = 10:56:00`, and `effective_until = 11:10:00` expiry confirming `historical_reference_unavailable` with zero silent fallback to obsolete versions, followed by explicit rollback restoration at `11:15:00`.
3. `test_f01_live_postgis_concurrent_replay_activation_and_pinned_read_consistency` — Exercises concurrent normal activations, authorized backdated replays, and rollbacks against concurrent `lookup_coordinate`, `route`, and `build_offline_viewer_scene` readers, verifying single-version pinning and final operational/historical agreement.

## 18. Previous correction preservation matrix

| Phase / Scope | Preserved safeguards | Verified module & count |
|---|---|---|
| Phase 00–01B | Privacy boundaries, accepted attribution (`ADR-11`), approved hash-pinned Foundation locks & PostGIS digest (`ADR-12`), deterministic clean-room archive, CycloneDX 1.5 SBOM, 27 tamper rejections | `test_phase01_supply_chain.py` (`6/6`), `check_kit.py`, `check_privacy.py`, `check_supply_chain.py all` |
| Phase 02 | Strict v1 contracts, simulation truth isolation, `FeatureConsumerBoundary`, temporal visibility, secret redaction & quarantine allowlisting | `test_phase02_contracts.py` (`49/49`) |
| Phase 03 / 03A | Trusted auth clock, forced RLS, scoped roles, 100x replay deduplication, historical aliases, historical completeness availability (`confirmed_at <= as_of AND available_at <= as_of`), atomic outbox, quarantine purge audit, backup/restore | `test_phase03_storage.py` (`15/15`) |
| Phase 04 / 04A | `H-01` alias cutoffs, `H-02` `CaseTraceRegistry`, `H-03` conservative physical travel (`ADR-13`), `M-01` transfer consistency, `M-02` freshness vs completeness, `R-01`/`R-02` batch trace & timestamped aliases, HTTP/CLI parity | `test_phase04_vertical_slice.py` (`11/11`), `test_phase04a_remediation.py` (`12/12`) |
| Phase 05 / 05A | Real NRW/OSM/GeoNames corridor (`GEO-NRW-MS-DO@2026.12.30-r1`), WGS 84 geodesic & UTM 32N, offline SVG viewer (`T02`, 0 external requests), `H-01`–`H-03`, `M-01`–`M-02`, resource hardening A & B, `R-01`–`R-04`, and `F-01` | `test_phase05_geography.py` (`12/12`), `test_phase05a_remediation.py` (`20/20`) |

## 19. Actual verification commands and measured outcomes

| Command | Measured outcome |
|---|---|
| `ruff check src migrations tests tools/check_supply_chain.py` | Passed (`All checks passed!`) |
| `python -m pytest --collect-only -q tests` | `125 tests collected` (`93` test functions across 7 modules) |
| `GFT_REQUIRE_LIVE_DB=1 python -m pytest -v tests/test_phase05a_remediation.py -k test_f01` | `3 passed, 17 deselected in 15.31s` (`0 failed, 0 skipped`) |
| `GFT_REQUIRE_LIVE_DB=1 python -m pytest -v tests` | `125 passed in 55.93s` (`0 failed, 0 skipped`) |
| `python3 -I -B tools/read_demo.py first` / `update` / `compare` | Passed cleanly |
| `python3 -I -B tools/check_kit.py` | Passed (`OK: 63 Markdown files, 503 local links, 40 phases, offline case checks`) |
| `python3 -I -B tools/check_privacy.py` | Passed (`Git probes: 106 passed, 0 failed (88 exclusions, 18 eligible)`; `Docker static policy only: PASS`) |
| `python3 -I -B tools/check_supply_chain.py all` | Passed identically on Python `3.14.4` and `3.12.16` (`6` separated locks valid: `52` python, `0` browser, `1` images; deterministic archive `sha256=a0decd808b91122391ea7461f281037c23f2283e3af12a927a04e8e3cde72d46`, `75` files; CycloneDX 1.5 SBOM verified; `27` tamper rejections passed) |
| `git diff --check` | Passed cleanly (zero whitespace/conflict markers, zero staged files) |

## 20. Security, privacy and supply-chain review

- **Dependencies & locks:** Zero external packages installed; `pyproject.toml`, `supply_chain/locks/*`, `supply_chain/policy.json`, and the pinned PostGIS digest remain unchanged.
- **Privacy & classification:** Zero live customer records, private books, secrets, developer identities, or local paths in tracked files or reports. Shared `geography.*` tables hold zero tenant columns and remain strictly read-only for application roles.

## 21. Known limitations

- **Proposed `ADR-14`:** Updated in `docs/decisions/DECISIONS.md` with the final operational activation-history semantics; remains **`Proposed for owner review`** (not owner-accepted).
- **Bounded arterial scope:** Streets below `tertiary` class remain excluded by Phase 05 budget (`same_snapped_node` for sub-block urban hops); turn restrictions, live traffic, Phase 10 dashboard, and Phase 18 IAM remain out of Phase 05/05A scope.

## 22. Rollback procedure

No database migration was added. Code changes in `src/geofintrust/geography/{provenance,repository,service}.py` and `tests/test_phase05a_remediation.py` can be reverted cleanly without altering migrations `0001`–`0006` or database state. Operational dataset rollback remains `GeographyAdminRepository.activate_version(prior_version_id, is_rollback=True)`.

## 23. Phase 06 technical readiness assessment

With `F-01` resolved, the `PHASE_05A_FINAL_CORRECTION_REPORT.md` test-count erratum documented and reconciled (`93` test functions / `125` collected cases passing with `0` failures and `0` skips under `GFT_REQUIRE_LIVE_DB=1`), and all Phase 00–05A safeguards verified intact, Phase 05A is ready for final independent read-only review, owner review of proposed `ADR-14`, and subsequent separate owner authorization of **Phase 06**. Phase 06 has not started.
