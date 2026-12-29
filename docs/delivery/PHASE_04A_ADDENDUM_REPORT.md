# Phase 04A corrective addendum

Engineering verified R-01 and R-02 on 2026-12-29 UTC using synthetic v1 data. **Pass with limitations.** The [original record](PHASE_04A_REPORT.md) covers the earlier five findings. Independent recheck and owner review of [ADR-13](../decisions/DECISIONS.md) remain pending.

## Changes and evidence

- **R-01.** The pipeline in `src/geofintrust/cases/service.py` checks every live and replay payload against the resolved tenant trace before calling storage. A missing or unrelated trace rejects the batch. Both mixed-batch regression cases previously reached the first write. Both now reject the batch before storage. The live H-02 test also verifies that the reader sees zero events after rejection. This check covers trace attribution. Individual storage transactions still govern other failures.
- **R-02.** The evaluator in `src/geofintrust/cases/rules.py` previously accepted bare alias IDs. It now validates detection and consolidation metadata and applies the cutoff to original detection. The finding model and response validator require exact ordered correspondence between IDs and metadata. The regression covers bare IDs, incomplete metadata and a copied response with injected IDs. Current finding resolution remains available independently.

## Reproduction and limits

Using the approved isolated Foundation environment, run `GFT_REQUIRE_LIVE_DB=1 python -m pytest -q tests`. The two new test functions in `tests/test_phase04a_remediation.py` produce three cases. All three failed before correction. The corrected suite passed 93 tests with zero failures and zero skips, including disposable PostGIS, HTTP and CLI checks. Ruff passed for source, migrations, tests and the supply-chain checker.

Run the [offline commands](../../README.md) to check the demo, documentation mirror, privacy and deterministic build. All passed. The source changes produce a new archive digest. The previous report records its own baseline.

Rollback requires restoring the preceding Phase 04A case service, rules, models, regression tests and accompanying documentation together. The findings would reopen. The roadmap assigns Phase 05 to a separate owner decision.
