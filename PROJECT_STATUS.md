# Project status

| Item | Status | Evidence |
|---|---|---|
| Architecture and roadmap | Proposed | [Overview](README.md) |
| Offline example | Included | [Exercise](examples/README.md) |
| Phase 00A | PASS WITH LIMITATIONS | [Evidence](docs/delivery/PHASE_00_REPORT.md) |
| Phase 00B | Historical review completed, findings reassessed in 00D | Findings summarized in [remediation matrix](docs/delivery/PHASE_00C_REPORT.md) |
| Phase 00C | PASS WITH LIMITATIONS | [Remediation report](docs/delivery/PHASE_00C_REPORT.md) |
| Phase 00D | PASS WITH LIMITATIONS | [Verification and decisions](docs/delivery/PHASE_00D_REPORT.md) |
| Phase 00 | Complete, PASS WITH LIMITATIONS | [Acceptance evidence](docs/delivery/PHASE_00D_REPORT.md) |
| Phase 01A | PASS WITH LIMITATIONS | [Phase 01A report](docs/delivery/PHASE_01_REPORT.md) |
| Phase 01B | PASS WITH LIMITATIONS | [Phase 01B closure report](docs/delivery/PHASE_01B_REPORT.md) and [approved dependencies](docs/delivery/DEPENDENCY_PROPOSAL_01.md) |
| Phase 01 | Complete, PASS WITH LIMITATIONS | [Acceptance evidence](docs/delivery/PHASE_01B_REPORT.md) |
| Phase 02 | Complete, PASS WITH LIMITATIONS | [Phase 02 report](docs/delivery/PHASE_02_REPORT.md) and [threat model](docs/architecture/THREAT_MODEL.md) |
| Phase 03 | Historical baseline complete, findings remediated in 03A | [Phase 03 report](docs/delivery/PHASE_03_REPORT.md) and [03A remediation](docs/delivery/PHASE_03A_REPORT.md) |
| Phase 03A | PASS WITH LIMITATIONS (H-01 & M-01 final correction verified) | [Remediation](docs/delivery/PHASE_03A_REPORT.md), [addendum](docs/delivery/PHASE_03A_ADDENDUM_REPORT.md), [final correction](docs/delivery/PHASE_03A_FINAL_CORRECTION_REPORT.md) and [storage runbook](docs/runbooks/STORAGE_OPERATIONS.md) |
| Phase 04 | Historical baseline complete, findings remediated in 04A | [Phase 04 report](docs/delivery/PHASE_04_REPORT.md) and [04A remediation](docs/delivery/PHASE_04A_REPORT.md) |
| Phase 04A | PASS WITH LIMITATIONS (H-01, H-02, H-03, M-01, M-02, R-01 and R-02 verified) | [Phase 04A report](docs/delivery/PHASE_04A_REPORT.md) and [ADR-13](docs/decisions/DECISIONS.md) · [Corrective addendum](docs/delivery/PHASE_04A_ADDENDUM_REPORT.md) |
| Phase 05 | Historical baseline complete, findings remediated in 05A | [Phase 05 report](docs/delivery/PHASE_05_REPORT.md) and [05A remediation](docs/delivery/PHASE_05A_REPORT.md) |
| Phase 05A | PASS WITH LIMITATIONS (H-01–H-03, M-01–M-02, R-01–R-04, F-01 and resource hardening verified; real Münster–Dortmund corridor, PostGIS `0006`, offline viewer `T02`) | [Phase 05A report](docs/delivery/PHASE_05A_REPORT.md), [final correction](docs/delivery/PHASE_05A_FINAL_CORRECTION_REPORT.md), [closure report](docs/delivery/PHASE_05A_CLOSURE_REPORT.md), [geography architecture](docs/architecture/GEOGRAPHY.md) and accepted [ADR-14](docs/decisions/DECISIONS.md) |
| Phase 06 | PASS WITH LIMITATIONS (zero-new-dependency discrete-event simulator, 100 pseudonymous customers / 7 days, 4-domain seed isolation, DST-safe `Europe/Berlin`→UTC, SCC road + rail/air journeys, repeat VPN & low-history cohorts, ordered event fingerprints, offline/PostGIS parity & truth isolation verified) | [Phase 06 report](docs/delivery/PHASE_06_REPORT.md), [simulation design](docs/research/SIMULATION_GIS.md) and accepted [ADR-15](docs/decisions/DECISIONS.md) |
| Phase 06A | PASS WITH LIMITATIONS (four corrections verified, 136/136 tests passed with live PostGIS, owner accepted ADR-14 through ADR-16 for the synthetic baseline) | [Correction evidence](docs/delivery/PHASE_06A_REPORT.md) and accepted [ADR-16](docs/decisions/DECISIONS.md) |
| Phase 07 | PASS WITH LIMITATIONS (offline synthetic EUR ledger `T03`, balanced double-entry journals, clearing separation, concurrent retry/refusal/expiry/reversal idempotency, request-time payee novelty & channel observability, Phase 03/04 live PostGIS replay & case-read parity, and static non-transfer isolation verified) | [Phase 07 report](docs/delivery/PHASE_07_REPORT.md), [data design](docs/architecture/DATA.md) and accepted [ADR-17](docs/decisions/DECISIONS.md) |
| Phase 08 | PASS WITH LIMITATIONS (noisy observation & location uncertainty `T04`, five separate v1 channels, commercial VPN/corporate gateway/mobile routing/shared NAT, missed & mistaken VPN flags, multi-endpoint legitimate sessions, stale mobile estimates, explicit absent GPS, device changes, delays & bidirectional clock skew, and `gft_eval_role`-only truth joins verified) | [Phase 08 report](docs/delivery/PHASE_08_REPORT.md), [simulation design](docs/research/SIMULATION_GIS.md) and accepted [ADR-18](docs/decisions/DECISIONS.md) |
| Phase 07 and 08 corrections | PASS WITH LIMITATIONS (eight findings addressed, T03 and T04 verified, ADR-17 and ADR-18 accepted for the synthetic baseline only) | [Corrective verification](docs/delivery/PHASE_07_08_CORRECTION_REPORT.md) |
| Phases 09–32 | Planned (owner explicitly withheld Phase 09 authorization) | [Foundation](docs/delivery/ROADMAP.md) and [continuation](docs/delivery/ROADMAP_II.md) |
| Phases 33–35 | Deferred, no live deployment or approval | [Operations](docs/runbooks/OPERATIONS.md) |
| Phases 36–38 | Optional, unscheduled | [Advanced work](docs/delivery/ROADMAP_II.md) |
| Phase 39 | Planned, requires explicit future owner instruction | [Protocol](docs/research/REPORT_PROTOCOL.md) |

Follow the [development workflow](docs/delivery/DEVELOPMENT_WORKFLOW.md). [ADR-11](docs/decisions/DECISIONS.md) records accepted attribution, [ADR-12](docs/decisions/DECISIONS.md) records the accepted Phase 01 toolchain and Foundation lock baseline, owner-accepted [ADR-13](docs/decisions/DECISIONS.md) records the Phase 04A case attribution, travel, transfer and completeness contract discipline, accepted [ADR-14](docs/decisions/DECISIONS.md) records the Phase 05/05A zero-new-dependency geographical architecture, activation history, scoped cutoff enforcement, short-journey resolution and offline viewer boundary, accepted [ADR-15](docs/decisions/DECISIONS.md) records the Phase 06 zero-new-dependency discrete-event customer, device and movement simulation architecture, four-domain seed isolation and evaluation-only truth boundary, accepted [ADR-16](docs/decisions/DECISIONS.md) records the Phase 06A scenario-scoped identifiers and replay contract, accepted [ADR-17](docs/decisions/DECISIONS.md) records the Phase 07 offline synthetic EUR ledger, clearing separation, idempotency and evaluation boundary (synthetic baseline only), and accepted [ADR-18](docs/decisions/DECISIONS.md) records the Phase 08 observation uncertainty, five-channel separation, `T04` non-fabrication and evaluation-only truth join boundary (synthetic baseline only). Earlier reports describe their original gates. No Git operation or release is authorized by closure.

## Status discipline

Use planned, in progress, blocked, passed with limitations or passed. Store dated redacted evidence in a phase report. State scope, schema version, software versions and generic execution mode, counts, owner role, tests skipped and known caveats. A later defect reopens the relevant gate. Product versions and planning-document versions are separate.

Only the Foundation lockset recorded in [ADR-12](docs/decisions/DECISIONS.md) and [the Phase 01 dependency record](docs/delivery/DEPENDENCY_PROPOSAL_01.md) is owner-approved; no deferred research/browser packages, agents, integrations, models, real transactions, legal mappings or production infrastructure are approved by this document.
