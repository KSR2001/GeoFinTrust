# Threat model and trust boundaries

**Phase 02 design baseline (2026-12-29 UTC).** This threat model covers the GeoFinTrust trust boundaries, actors, tenant and identifier scope, expiry and retention rules, abuse cases, account recovery threats, and time-semantics invariants under [system architecture](SYSTEM.md), [event contracts](DATA.md), [identity assurance](IDENTITY.md), and [security policy](../../SECURITY.md). No production deployment or institutional authorization is implied.

## Trust boundary architecture

```mermaid
flowchart TD
    subgraph B1["Boundary 1: Public repository and synthetic dev"]
        REPO["Public source, contracts and synthetic fixtures"]
        LOCK["Hash-pinned locks and SBOM verifier"]
    end

    subgraph B2["Boundary 2: Isolated private references (Out of band)"]
        BOOKS["Private books and extracts (Never in Git or cloud AI)"]
    end

    subgraph B3["Boundary 3: Isolated simulation truth (Evaluation only)"]
        TRUTH["SimulationTruthRecord and LaterOutcomeRecord"]
    end

    subgraph B4["Boundary 4: Institutional ingestion and evidence"]
        GW["Authenticated ingestion gateway (Derives tenant and source)"]
        QUAR["Redacted quarantine store"]
        EVID["Tenant-scoped immutable events and evidence store"]
    end

    subgraph B5["Boundary 5: Point-in-time features and local inference"]
        FEAT["FeatureConsumerBoundary (Cutoff and truth-isolation check)"]
        INF["Local model worker (Verified weights, no outbound egress)"]
    end

    subgraph B6["Boundary 6: Policy, operator clients and optional local AI"]
        IAM["Independent IAM and PDP enforcement"]
        READ["Scoped read service (File, CLI, REST, optional MCP)"]
        AI["Optional local assistant (No write or payment rights)"]
    end

    subgraph B7["Boundary 7: Institution-owned enforcement"]
        BANK["Institution core ledger and human approvals"]
    end

    REPO --> GW
    GW -->|"Invalid / secret / mismatch"| QUAR
    GW -->|"Validated v1 contract"| EVID
    EVID --> FEAT
    TRUTH -.->|"Prohibited path (Blocked by boundary)"| FEAT
    FEAT --> INF
    INF --> IAM
    EVID --> READ
    IAM --> READ
    READ --> AI
    IAM -->|"Advisory or pre-authorized check"| BANK
```

Boundary invariants:

- **B1 vs B2:** Private references never enter the public repository, build context, lockfiles, containers, or externally hosted AI services ([reference policy](../guides/BOOKS.md)).
- **B3 vs B5:** Evaluation-only truth (`SimulationTruthRecord`, `LaterOutcomeRecord`) is isolated in a separate contract module (`geofintrust.contracts.truth`) and rejected by the feature consumer boundary.
- **B4 ingestion authority:** Organization (`tenant_id`), authenticated source (`source`), authoritative live receive timestamp (`received_at`), and governed feature availability (`available_at`) are stamped from the authenticated gateway context, never trusted from untrusted payloads. Historical archive replay uses a separate explicitly trusted `HistoricalReplayContext`. All repository operations additionally verify an HMAC-SHA256 sealed, role-scoped, expiring `TenantExecutionContext` (`TenantContextAuthority`) strictly against a server-owned trusted current execution clock (completely separated from historical `as_of` cutoffs, event `received_at`, `replayed_at`, `confirmed_at`, and retention `cutoff_at`) prior to activating fail-closed PostgreSQL `FORCE ROW LEVEL SECURITY`. Quarantine diagnostics emit allowlisted schema categories only, suppress `event_id_hint` on all untrusted preflight failures, and never echo untrusted keys or values; quarantine purge audits derive actor provenance strictly from the verified execution context, require controlled reason codes, and block future cutoffs (`cutoff_at <= auth_now`).
- **B5 vs B6/B7:** Model inference runs locally without external network egress; an unavailable model score stays explicit (`unavailable`) and never coerces to `0.0` or grants missing authorization.
- **B6 vs B7:** Operator clients (CLI, REST, file export, optional MCP) and any optional local assistant share one server-side authorization layer and hold zero payment-execution, policy-publishing, or IAM-grant rights.

## Actors, tenant scope, identifier scope, expiry and retention

Per [ADR-02](../decisions/DECISIONS.md), initial deployments run one institution per installation while retaining strict `tenant_id` scoping on every record, query, and boundary check.

| Actor | Permitted scope | Prohibited scope | Identifier scope and expiry |
|---|---|---|---|
| Customer | Own accounts and synthetic/permitted transfer intents within assigned tenant | Other customers, investigation queues, policy editing, truth tables | Opaque `issuer + subject_ref` per tenant (never email); bounded OIDC session with idle and absolute expiry |
| Fraud analyst | Assigned cases, scoped evidence, draft dispositions | Policy approval, money movement, unassigned tenants or cases | Delegated identity re-checked on every follow-up; short-lived scoped cursor bound to case and cutoff |
| Security analyst | Assigned sessions and pseudonymous risk evidence | Unscoped banking ledgers or raw secrets | Pseudonymous `subject_ref` and `session_ref`; explicit role and purpose binding |
| Control owner | Draft controls, evidence attachment, remediation tracking | Self-approval of own compliance exceptions | Named role audit receipts; immutable version links |
| Compliance reviewer | Approve applicability, review control results and exceptions | Operational payment execution or raw truth modification | Effective-dated policy approvals; signed review receipts |
| Auditor | Read-only period-scoped immutable views and manifests | Mutating evidence, extending scope, exporting raw customer secrets | Time-boxed read grant; handle-based evidence export |
| Agent workload | Explicit read/draft operations intersected with user grant and purpose | Interactive admin login, arbitrary SQL, shell, payment actions, broad exports | Short-lived machine credentials rotated on schedule with emergency revocation |
| Ingestion source | Append-only v1 events for its single authenticated `(tenant_id, source)` pair | Cross-tenant writes, arbitrary schema versions, secret submission | Authenticated source identity bound to `(tenant_id, source)`; event ID idempotency key |

### Identifier, expiry and retention classes

| Class | Minimum fields retained | Expiry and deletion policy |
|---|---|---|
| Session and auth proof | `issuer`, `subject_ref`, `session_ref`, `verification_class`, `result`, `observed_device_ref` (no passwords, OTPs, access/refresh tokens) | Idle and absolute session expiry enforced server-side; immediate invalidation on logout, recovery, or revocation |
| Transfer intent | `tenant_id`, `account_ref`, `beneficiary_ref`, `amount_minor`, `currency`, `intent_ref`, `intent_version`, `expires_at` | Single-use intent expiry; any change to amount, currency, or payee invalidates prior confirmation |
| Quarantine record | `quarantine_id`, `tenant_id`, `authenticated_source`, `received_at`, redacted `reason_code` and `error_summary` (no raw secret values) | Short bounded operational triage retention with audited purge |
| Evidence and decision receipts | Immutable IDs, UTC timestamps, policy/feature revisions, reason codes, evidence pointers | Institutional retention period covering projections, caches, exports, and backups; corrections are append-only |
| Research simulation truth | `truth_id`, `scenario_name`, `seed_id`, true coordinates, `LaterOutcomeRecord` | Isolated offline evaluation storage only; excluded from online databases, features, and Git |

## Critical assets and primary abuse cases

| Abuse case | Target asset | Attack vector | Required control and verification |
|---|---|---|---|
| Cross-tenant or cross-account read/write | Customer accounts, cases, evidence | Manipulated `tenant_id`, `case_id`, or `account_ref` in payload or query | Gateway derives `tenant_id` from authenticated context; mismatch quarantined (`TENANT_MISMATCH`); `FeatureConsumerBoundary` raises `CrossTenantBoundaryError` |
| Secret and token leakage | Passwords, OTPs, bearer/refresh tokens, API keys, raw prompts | Upstream app emits secret keys or JWT strings inside event `attrs` or logs | Deep recursive key and token-pattern scanner rejects and quarantines (`FORBIDDEN_SECRET_FIELD`) without echoing raw secret values |
| Schema downgrade or currency ambiguity | Financial ledger and risk assessments | Unrecognized `schema_version`, float amounts, symbols (`€`, `$`), lowercase or unknown currency codes | Strict `schema_version == "1.0"`, integer `amount_minor > 0` (`strict=True`), explicit ISO-4217 allowlist (`AMBIGUOUS_CURRENCY`) |
| Replay and conflicting duplicates | Event store and transfer ledger | Resubmitting same `event_id` with altered payload or replaying confirmed transfer intent | Event `(tenant_id, source, event_id)` + payload fingerprint deduplication (Phase 03); intent confirmation bound to exact `(intent_ref, version, amount, currency, payee)` |
| Future or truth-label leakage | Point-in-time features and ML models | Passing `SimulationTruthRecord`, `LaterOutcomeRecord`, truth fields, or `available_at > decision_at` events into feature extraction | Separate `geofintrust.contracts.truth` module; `FeatureConsumerBoundary` raises `TruthLeakageError` or `TemporalLeakageError` |
| Prompt injection via untrusted text | Operator assistant and read tools | Malicious merchant description or note requests broader case query or payment action | Bounded field lengths, strict allowlisted operations, output validator, and zero payment/privilege-grant tools |
| Silent fail-open on missing data or model outage | Risk decisions and control assessments | Unavailable score coerced to `0.0` (low risk) or absent verification counted as `PASS` | `DecisionRecord` forbids numeric score when `score_status != "available"`; `ControlAssessmentRecord` forbids `PASS` with empty evidence or zero population |
| False physical travel claim from VPN, cross-tenant/cross-trace leakage, or uncertain/future observations | Customer friction and audit record | Treating a `network.endpoint` jump, merchant/processor event, identical timestamps, missing precision/confidence, overlapping uncertainty circles, post-cutoff observations, or cross-tenant/cross-trace records sharing subject/device IDs as observed physical travel | `ObservationRecord` forbids `network.endpoint` from asserting physical presence; Phase 04A/05/05A enforce explicit trusted `GeographicAssessmentScope`, `FeatureConsumerBoundary` (`occurred_at <= as_of AND available_at <= as_of`), strict UTC timestamps, same-tenant/same-trace (unless explicitly multi-session authorized), strictly ordered, same-subject, same-device `physical.estimate` observations with explicit precision, `confidence >= 0.80`, and conservative non-overlapping uncertainty separation beyond anti-jitter margin (`ADR-13`), keeping international network endpoints separate and never manufacturing travel from public landmarks, road routes, or shared snapped arterial nodes (`same_snapped_node`) |
| Same-tenant case-to-trace evidence relabelling | Case decisions, control assessments and audit receipts | Caller supplies one valid `case_id` paired with a different same-tenant `trace_id` to attribute another trace's evidence to the requested case | Server-owned `CaseTraceRegistry` enforces a per-tenant 1-to-1 bijection (`case_id` defaults strictly to `trace_id == case_id` unless explicitly bound); caller `trace_id` only verifies the authoritative binding and mismatches fail closed with non-disclosing `404` / exit `4` |
| Unauthorized external map egress, decompression bombs, or poisoned/staged geographical extracts | Analyst query privacy, availability and geographical integrity | Browser viewer fetching third-party map tiles, CDN scripts/fonts, or external APIs; crafted ZIP/gzip decompression bombs or path-traversal entries; tampering with extracts; staged or backdated versions overriding active or historical geography; unbounded pairwise observation memory exhaustion | Phase 05/05A serves strictly local SVG/CSS/JS map assets under `Content-Security-Policy: default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; font-src 'self'`, verifies SHA-256 dataset manifests on load, enforces streaming bounded gzip/ZIP decompression with path-traversal/symlink/entry/feature/vertex caps and explicit observation/pair assessment budgets, isolates shared public `geography.*` tables read-only for application roles, prevents overwrites of registered dataset versions, and pins queries to authoritative `geography.dataset_activation_history` (`0006_phase05a_activation`) |

## Account recovery, authenticator replacement, replay and privilege restoration

Per [identity lifecycle requirements](IDENTITY.md), recovery lowers or resets identity assurance and must never silently carry over prior payment approvals.

### Recovery threat matrix

| Threat | Abuse scenario | Mitigation | Target verification phases |
|---|---|---|---|
| Stolen authenticator | Attacker uses lost device or copied credential to approve new payee or re-enroll factor | Require fresh step-up bound to exact intent; revoke lost authenticators immediately; invalidate prior sessions and pending proofs | 18, 19, 29 (`T26`) |
| Compromised recovery channel | Attacker hijacks email or SMS reset link to enroll replacement authenticator | Bind high-assurance recovery to independently verified identity evidence; send out-of-band alerts through established channels; apply hold period | 18, 20, 29 (`T26`) |
| Support social engineering | Attacker persuades support to bypass MFA or restore transfer limits | Enforce dual control and separately authorized human reviewer for ambiguous recovery claims and early privilege restoration; log scoped receipts | 18, 20, 29 (`T26`) |
| Account and state enumeration | Attacker probes recovery endpoints to discover valid subjects or active holds | Uniform non-disclosing responses, constant-shape error payloads, strict per-IP/per-subject rate limits | 18, 29 (`T09`, `T26`) |
| Challenge and refresh-token replay | Attacker reuses expired recovery challenge or replays rotated refresh token | Single-use expiring challenges; atomic refresh-token rotation with replay detection that revokes the entire token family and forces fresh login | 18, 29 (`T26`) |
| Lockout abuse (denial of service) | Attacker floods recovery/login failures to lock out legitimate customer | Progressive backoff, separate challenge vs login buckets, non-destructive verification escalation rather than permanent automated lockout | 18, 30 |
| Premature privilege restoration | Attacker initiates high-value new-payee transfer immediately after recovery | Freeze new payees, privilege changes, and high-risk transfers during recovery window; require fresh step-up, renewed intent confirmation, and documented checks | 19, 20, 29 (`T10`, `T26`) |

### Assurance levels, rate limits, retention and escalation by risk class

| Risk class | Target assurance | Rate limits and expiry | Restricted actions and hold | Evidence retention and escalation |
|---|---|---|---|---|
| Low · Read-only account enquiry | `AAL-1` (valid OIDC session) | Bounded session idle/absolute expiry; standard API rate limit | None beyond tenant and owner check | Routine redacted access receipt; automated anomaly telemetry only |
| Medium · Routine known-payee payment or device enrollment | `AAL-2` (fresh MFA step-up + intent binding) | Challenge single-use (`<= 5 min`), bounded retries (`<= 5` attempts per window) | Intent expires if unconfirmed; changed intent forces new confirmation | Decision and verification receipts retained per financial audit window; escalate repeated failures to security analyst |
| High · Authenticator replacement, recovery, or new-payee transfer after recovery | `AAL-3` (independent identity verification + fresh hardware/strong factor + human check where ambiguous) | Single-use recovery token (`<= 15 min`), strict daily attempt cap (`<= 3`), immediate prior-session revocation | Block new payees, privilege changes, and transfers during hold period; require fresh step-up and renewed intent confirmation after restoration | Full redacted recovery audit trail (actor, channel, assurance evidence handles, approver role); mandatory human compliance/fraud-lead escalation for ambiguous claims or repeated recoveries |
| Workload · Service and agent identities | Scoped short-lived machine credential (no interactive customer recovery) | Short TTL, mandatory scheduled rotation, bounded overlap, instant disablement | Intersected delegated user + workload scope; zero payment or policy-write rights | Log allowed and denied tool receipts; alert and disable immediately on rejected post-rotation credential reuse (Phase 27) |

## Time semantics specification

Every v1 contract enforces timezone-aware UTC instants (`Z` or `+00:00`) and separates five distinct timestamps so historical decisions remain reproducible when delayed or retrospective records arrive:

| Timestamp | Field name | Meaning | Ordering and visibility invariant |
|---|---|---|---|
| Event time | `occurred_at` | When the event happened at the origin system | `occurred_at <= received_at` (reject future-dated events beyond ingestion time) |
| Ingestion time | `received_at` | Authoritative UTC instant stamped unconditionally by the gateway on live receipt (or verified `<= replayed_at` under separate `HistoricalReplayContext`) | Derived from gateway clock on live ingestion; immutable once stored |
| Feature availability time | `available_at` | Earliest UTC instant at which the event is eligible for feature computation | Independently governed (`available_at >= received_at`); prevents untrusted payloads from backdating feature availability |
| Source completeness watermark | `complete_through_at` (with append-only `confirmed_at` and platform `available_at` history) | Authoritative time through which a source feed is confirmed complete, when the source confirmed or observed status (`confirmed_at`), and when the platform learned it (`available_at`) | Distinct from `latest_occurred_at` and `latest_received_at`; enforced monotonically at the database level (`complete_through_at` and `completeness_available_at`); `as_of` queries and historical reconciliation read only history with `confirmed_at <= as_of` **and** `available_at <= as_of`, preventing late-arriving confirmations or status changes from retrospectively altering earlier cutoffs while preserving explicit `unknown` and `stale` states |
| Decision time (cutoff) | `decision_at` / `as_of` | Point-in-time cutoff for feature extraction, risk scoring, and control checks | A feature consumer may read an event only when `occurred_at <= decision_at` **and** `available_at <= decision_at` |
| Later outcome time | `effective_at` and `observed_at` | When a retrospective fraud/dispute label applied (`effective_at`) and became known (`observed_at`) | Isolated in `LaterOutcomeRecord` (evaluation-only); strictly excluded from any earlier prediction or feature consumer |
| Authorization execution clock | Server-owned `TenantContextAuthority` UTC clock | Current wall-clock instant used exclusively to verify capability issuance and expiry | Strictly separated from historical cutoffs, receipt, replay, confirmation, and purge cutoffs; untrusted callers cannot choose authorization time (deterministic test clocks are injected only at authority construction) |
