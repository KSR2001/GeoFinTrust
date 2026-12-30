# Corrective verification for Phases 07 and 08

**PASS WITH LIMITATIONS** • 2026-12-30 UTC • Synthetic baseline only

Owner roles are simulation and payments engineering for Phase 07 and GIS and data engineering for Phase 08. The owner authorized correction of eight independently reproduced findings and full live regression. Implementation verification is complete. On 2026-12-30 UTC the owner accepted [ADR-17 and ADR-18](../decisions/DECISIONS.md) for the synthetic baseline only and explicitly withheld authorization for Phase 09. Independent review of the corrections remains pending. The [Phase 06A fixes](PHASE_06A_REPORT.md) and accepted ADR-14 through ADR-16 remain the prerequisites.

## Evidence and corrective work

The original 161 tests passed before remediation. The independent probes below exercised additional combinations. Counts refer to synthetic records. The baseline uses 100 customers over seven Berlin days, the approved Phase 05 regional fixture and the default Phase 06A, banking and observation configurations. The checks extend [T03 and T04](ACCEPTANCE.md).

| Finding | Earlier reproduction | Correction and exit evidence |
|---|---|---|
| 1 · Late ledger evidence | A late reversal restored the balance while the stream ended at posting. | Preserve the original deadline and terminal time for both refusals and reversals. In live replay the same case showed posted immediately before the reversal and reversed at its availability. Identical replay deduplicated. Requests, confirmations and postings at expiry still fail validation. |
| 2 · Changed activity | Exchanging a bill for a peer payment reused two event keys under different payloads. | Validate the private handoff and require agreement between each slot, session, customer, device, trace, login and evaluation record. Reject changed activities, slot bindings or delivery times before the book runs. |
| 3 · Mixed inputs | Another run under the same tenant lost all financial observations. A substituted customer produced two wrong-customer joins. | Validate account and receipt contents against their scenario, then rederive the payment plan. Reject missing, foreign, altered and duplicate inputs before emitting any record. |
| 4 · Replay collisions | Changing the delay cap produced 308 changed canonical payloads under prior keys. | Separate the noise stream from the storage key scope. Changed delay, skew, scenario planning, source and banking seed produced disjoint keys. A larger capacity ceiling preserved identical evidence. Live replay accepted each tested variant once and classified every retry as a duplicate. |
| 5 · Timing and evaluation joins | 178 records had inconsistent skew. One pair of simultaneous sessions shared a truth key. | Use a single sensor capture instant and a private session-to-record link. All 661 sessions retained separate evaluation references, including the pair at the same instant. Zero clock reconstruction mismatches. |
| 6 · VPN capability | 44 secondary endpoints indicated a VPN on devices without the client. | Check device capability on both endpoints. Zero unsupported VPN activations. A separate three-customer fixture with no active VPN produced zero forced VPN sessions. |
| 7 · Delivery ceiling | 317 observations exceeded a five-second limit. The earlier maximum was 45 seconds. | Budget transport and availability together, allowing for positive skew and forced delays. Every event in the five-second run met the limit, including the worst configured clock-skew setting. |
| 8 · Refund timing | All 11 reversed card purchases inherited the refund time. | Anchor merchant and terminal capture to the original request and sample the processor delay separately. All 11 original purchases now precede their refunds. |

## Corrected seven-day measurements

The book consumed 661 customer activity slots and retained 469 receipts, 292 inquiries, 472 balanced journals and 438 projected transfer events. Net closing balances across the customer and clearing book summed to zero cents. The default scenario retains its original financial outcomes. The dedicated expiry fixtures exercise the new late refusal and reversal projection.

The observation stream contained **1,634 events** across five channels. There were 775 network endpoints, 340 physical estimates including 106 explicit absences, 31 ATM terminals, 119 merchant records and 369 processor events. Of the 661 sessions, 114 had multiple endpoints. The evaluation harness found 43 known VPN sessions without physical evidence. Clock errors included 265 positive and 300 negative offsets. The longest capture-to-availability interval measured 497 seconds against the default 600-second ceiling. The five-second stress run emitted 1,643 records and its longest interval was five seconds.

## Permanent regressions and commands

- `tests/test_phase07_ledger.py` covers late refusal and reversal, expiry rejection for active events, changed activities and timestamps, continuous replay and live point-in-time case visibility.
- `tests/test_phase08_observations.py` covers combined timing identities, simultaneous sessions, VPN capability and absence, refunded card timing, mixed financial inputs, key isolation, real storage retries, legitimate multi-endpoint sessions and evaluation-only access.
- `GFT_REQUIRE_LIVE_DB=1 python -B -m pytest -p no:cacheprovider -q tests` in the locked CPU environment passed **175 cases with zero failures and zero skips**, including disposable live PostgreSQL/PostGIS. The run covered the 161 earlier cases plus 14 additional collected cases. The final financial and observation modules contributed 25 and 13 cases respectively, plus the retained Phase 07 database scenario in the Phase 06 simulation module.
- The approved Foundation environment and verified regional data from the [Phase 08 baseline](PHASE_08_REPORT.md) were reused. The code targets Python 3.12 and the approved PostGIS image. No external package, migration or application permission change was required.

- `ruff check --no-cache src migrations tests tools/check_supply_chain.py` passed. `python3 -I -B tools/read_demo.py` passed in each of the `first`, `update` and `compare` modes. `tools/check_kit.py` verified 68 Markdown files, 568 local links, 40 phases, the plan mirror and offline cases. `tools/check_privacy.py` passed all 106 probes and the static Docker policy check.
- `python -I -B tools/check_supply_chain.py all` passed all five modes in the locked environment. It verified six locks, an 86-file deterministic rebuild and the software bill of materials. Five isolated CPU checks passed. All 27 negative cases were rejected and the approved lock passed.

## Verification notes

Reproduction used offline synthetic fixtures and pinned disposable PostgreSQL 17 / PostGIS 3.7 instances under the live gate. Repeated sensor generation exercises the complete seven-day fixture under separate projection settings. Concurrent session evidence remains isolated by private record ID. The existing network-only T04 case retained unknown physical location and inferred no travel or action. The case reader could not read evaluation truth.

The earlier Phase 07 and Phase 08 acceptance reports remain historical measurements. During documentation verification, a numerical subheading initially failed the roadmap parser. The section was renamed and its full-plan mirror was updated together. The original owner review requirements remain in effect.

## Privacy, operational limits and rollback

Inputs were synthetic customer activities and the already reviewed geography. The slot foreign key, financial seed, handoff digests, device capability and clock details stay in the evaluation context. The handoff integrity checks assume a trusted offline generator. They detect inconsistent fixtures and do not authenticate hostile submitters. The existing tenant, time and database access controls still apply independently.

Regenerate the matched private fixtures together. Old private bundles lack the explicit linkage and content binding. Keep the original observation revision and its fingerprints separate from the corrected replay scope. Before replaying earlier deployments, update readers for terminal outcomes recorded after expiry. Preserve the active-request deadline and keep the original journal and compensating entry together. The in-memory EUR book and engineering noise distributions retain their prior limitations.

To roll back, restore the compatible synthetic generator, expiry interpretation, private models, tests and reports together. Retain previously collected evidence with its version. Rolling back reopens the eight findings. Stop at this checkpoint. The owner has not authorized Phase 09.
