# Phase 06A simulation corrections and Phase 07 readiness

Simulation engineering • 2026-12-30 UTC • PASS WITH LIMITATIONS • Independent owner review pending

The [Phase 06 record](PHASE_06_REPORT.md) describes the earlier baseline. This review covers the four subsequent findings and the activity slots consumed by the proposed financial ledger. Phase 07 depends on both storage and simulation.

## Corrective work and regression evidence

| Finding | Implemented change | Evidence in `tests/test_phase06_simulation.py` |
|---|---|---|
| H-01 · Simultaneous sessions | Resolve requests against ordered stationary spans. Clamp transit requests to an actual stay and cache one point per stay per customer. Retain each activity and its trace. | `test_phase06a_stationary_truth_and_slot_continuity` compares all positions within a stay and checks the corresponding slot links, including coincident sessions. |
| H-02 · Reused keys | Generate deterministic scenario-specific identifiers under proposed [ADR-16](../decisions/DECISIONS.md). | `test_phase06a_run_keys_and_replay` exercises dates, configurations, limits and four seed domains. The extended live test ingests two mobility scenarios in one tenant, retries each event, writes private truth and exercises reader denial. |
| M-01 · VPN capability | Check the selected device and endpoint availability before activation. Keep an installed but dormant primary client for scheduled adoption. | `test_phase06a_vpn_requires_installed_device` checks the baseline and forces maximum propensity with each capability state. |
| M-02 · Event allocation | Reject excess mandatory work while scheduling. Check remaining capacity before each constructor. | `test_phase06a_event_budget_before_construction` counts both event types at five limits, including exact fit. |

## Verification record

Engineering verification used Python 3.12.16, pytest 9.2.0, Pydantic 2.14.4, Ruff 0.17.8 and the approved disposable PostgreSQL 17 / PostGIS 3.7 fixture in CPU mode. The simulator retains the sim-1.0 fields and v1 observable contracts. The generator revision changes key derivation and the recorded event sequence. The dependency locks, database schema and geography inputs follow the Phase 06 baseline.

- The original seven Phase 06 tests passed before remediation. The first expanded run had 135 passes and one failure. The new budget test reprocessed final sessions through the observation stage and changed its random stream keys. The corrected test counts constructions through the public entry point and uses a fresh simulator per limit. All four targeted Phase 06A tests passed.
- `GFT_REQUIRE_LIVE_DB=1 python -B -m pytest -q -p no:cacheprovider tests` passed **136 cases, 0 failures, 0 skips**. This includes all 125 pre-simulation cases, seven existing Phase 06 cases and four added regressions. Coverage includes historical cutoffs, replay conflicts, restore, tenant and truth isolation, travel evidence, graph routing, activation and concurrent reads, DST, four seed domains, cross-process determinism and offline/PostGIS parity. The live replay sample covered 60 observable events with one retry each and 40 evaluation records across the two scenarios.
- The corrected synthetic baseline used the Phase 06 defaults for 100 customers over seven Berlin days on the verified Phase 05 corridor. It produced 988 journeys, 661 sessions, 661 planned slots, 1,663 observable events, 1,649 truth records and 102 VPN-active sessions. One pair of coincident sessions shared one position and retained both slots. Separate seven-day checks with population and mobility seeds each increased by one and by two produced 630 and 633 sessions respectively. Across all three runs, every stay had one position, all slot keys were unique within each run and every active VPN had an installed client and endpoint.
- `ruff check src migrations tests tools/check_supply_chain.py` passed. All three modes of `tools/read_demo.py`, `tools/check_kit.py`, `tools/check_privacy.py` and `tools/check_supply_chain.py all` passed. The kit covered 65 Markdown files, 527 local links and 40 phases. All 106 privacy probes passed. The supply-chain check verifies the approved locks, deterministic archive, SBOM, offline checks and tamper rejection. The privacy probe checks ignore rules and the static build policy. Engineering also checked the edited source, tests and reports for protected content.

## Limitations, rollback and decision

The synthetic model holds the customer still within each stay. Measured positions may differ because of sensor uncertainty. The event limit bounds the number of observable models constructed. Peak memory also depends on the customer, day, scheduler and route limits. Use the evaluation harness to select a single scenario when analysing multiple runs under the same tenant. Customer and device labels can repeat between scenarios.

Earlier Phase 06 artifacts retain their legacy identifiers. Preserve their original metadata and regenerate linked fixtures as a unit for 06A. To roll back, restore the prior simulator, tests, kit inventory and mirrored documentation together. Keep the two sets of generated evidence separate. A rollback reopens the four findings and the ledger prerequisite.

The Phase 03 and corrected Phase 06 technical prerequisites pass for synthetic ledger development. The simulation owner reviews proposed ADR-14 through ADR-16 and decides whether to authorize Phase 07. The next phase must verify balanced postings, request idempotency, rejected payment balances and linked reversals under the [roadmap](ROADMAP.md).
