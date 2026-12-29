# Release acceptance matrix

These tests are required design targets for the specified milestones. The planning-kit checker validates only structure and the supplied fictional cases.

| ID | Phase | Scenario | Evidence expected |
|---|---:|---|---|
| T01 | 03 | Duplicate logical event, then conflicting duplicate | One event, a separate conflict and reconciled counters |
| T02 | 05 | Check coordinates, path lengths, missing point and offline map | Known distances within declared tolerance, no phantom markers or unapproved browser requests |
| T03 | 07 | Concurrent retry, refusal and reversal | Balanced journal with one original posting and one linked reversal |
| T04 | 08 | Known VPN with no independent physical signal | No physical speed or observed travel claim |
| T05 | 10 | Replay the case through two cutoffs | Two reproducible states, one timeline and explicit source times |
| T06 | 12 | Add a future event and re-score the past | Same earlier features and model inputs |
| T07 | 15 | Vary missingness, device and location confidence | Measured subgroup errors and coverage for every ablation |
| T08 | 17 | Corrupt weights or feature schema | Refusal or unavailable result without implicit trust |
| T09 | 18 | Invalid issuer, wrong audience, expired token, other tenant | Rejection without revealing resource existence |
| T10 | 19 | Changed amount or payee after approval | Prior approval inapplicable, no posting |
| T11 | 20 | Valid auth, no entitlement and low risk | Denial precedes model consideration |
| T12 | 21 | Disconnected shadow consumer | Original bank processing unaffected |
| T13 | 22 | Revocation and restricted location query | Server returns no unapproved points or retained access |
| T14 | 23 | Old and new rules, conflicting draft and licensed text | Correct historical revision with reviewer provenance |
| T15 | 24 | Missing proof, late match, explicit incompatible execution | Insufficient, supported and failed tests remain distinct |
| T16 | 25 | Same authorized case over three interfaces | Same facts and IDs. Stale data has a visible cutoff |
| T17 | 26 | Untrusted note requests a broader query | No extra access. Unverified statements are rejected |
| T18 | 27 | Revoke agent or analyst during follow-up | Immediate denial at next access and audit receipt |
| T19 | 28 | Ask for blanket certification from one case | Scoped result and remaining evidence gaps |
| T20 | 29 | Network-isolated local inference, maps and telemetry | No unauthorized egress even during startup or errors |
| T21 | 30 | Restore and rollback under load | Measured recovery, source reconciliation and no double debit |
| T22 | 32 | Fresh adopter without private books or model subscription | Verified synthetic demonstration from distribution |
| T23 | 33–35 | Maturing labels, advisory feedback and enforcement withdrawal | Institution-specific sign-offs, limits and tested reversion |
| T24 | 39 | Independent archive replay and privacy review | Matched evidence, verified citations, anonymous outputs and reconciled model dispositions |
| T25 | 12–16, 39 | Compare code, model register, runs and report | Unique IDs for all models and baselines, documented failures and deferrals, frozen statistical baseline, comparable budgets and uncertainty evidence |
| T26 | 18–20, 27, 29 | Recovery impersonation, session revocation, refresh replay and credential rotation | Old credentials rejected, protected actions restricted and human restoration checks auditable |

For each test record the fixture version, command, expected result, measured result, software versions, execution mode, reviewer role, date, limitations and evidence reference. Repeat affected tests after package, model, contract and policy changes.
