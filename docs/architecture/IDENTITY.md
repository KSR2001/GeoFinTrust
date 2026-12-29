# Identity, assurance and enforcement

## Actors and permissions

| Actor | Allowed | Separate authorization or prohibited |
|---|---|---|
| Customer | Own accounts and simulated transfer requests | Other customers, investigation data, policy editing |
| Fraud analyst | Assigned transfer cases, approved evidence, draft disposition | Approving policy or executing payments |
| Security analyst | Assigned sessions, pseudonymous risk evidence | Full banking data without additional scope |
| Control owner | Maintain draft controls, supply evidence, remediate findings | Sole approval of their own exception |
| Compliance reviewer | Approve applicable mappings, review results and exceptions | Operational money movement |
| Auditor | Approved, immutable views for a defined period | Altering evidence |
| Agent workload | Explicit operations for assigned purpose and principal | Interactive administrator credentials or general database access |

Enforce tenant, ownership, assignment, role, purpose, sensitivity and time limits server-side on every call. Use an external identity provider in institutional deployments. Test with a separate lab Keycloak realm. Map subject by issuer plus subject ID inside a tenant. Never trust a client-supplied email as a stable principal.

## Demonstration journey

1. A synthetic customer authenticates with OIDC authorization code and PKCE. Use registered exact callbacks and renewed, bounded sessions. Validate signatures, allowed algorithms, issuer, audience, required claims and time limits.
2. The protected API verifies ownership, permissions and requested action. An independently maintained case matrix provides expected outcomes.
3. Evaluate current risk with the available feature history. Store a sanitized decision receipt including time and applicable policy. A model cannot grant missing rights.
4. For additional authentication, use a configured identity flow and verify freshness and assurance from trusted evidence. Keep payment-specific intent verification separate. Bind the transfer confirmation to the exact intent. A successful ordinary login alone cannot prove transfer confirmation.
5. Recheck entitlement, changed intent, account state, proof, expiry and idempotency at execution. Commit once inside the synthetic ledger. Institutional systems remain responsible for their own posting.

## Minimum negative tests

| Condition | Required outcome |
|---|---|
| Invalid token and very low model score | Reject authentication |
| Valid identity, wrong account owner | Deny regardless of risk |
| Unfamiliar endpoint through VPN, otherwise normal | Mark physical location unknown and follow other evidence |
| New payee requiring verification, proof missing | No simulated posting while the requirement is unmet |
| Receipt references earlier amount or payee | Require confirmation of the changed intent |
| Model unavailable | Explicit unavailable status, approved fallback, never convert to a zero |
| Verification provider unavailable | Keep required actions pending or deny as approved |
| Assistant unavailable | Standard controls and analyst UI remain usable |

An after-login event listener is useful for telemetry. Inline enforcement belongs at a trusted decision point before the protected action. In shadow mode the institution's existing authority continues independently, even during a GeoFinTrust outage.

## Recovery and credential lifecycle requirements

These are future implementation gates. Recovery changes identity assurance and must never implicitly restore a payment approval.

| Phase and owner | Required behavior and evidence |
|---|---|
| 02 · Security | Threat-model stolen authenticators, compromised recovery channels, social engineering of support, enumeration, replay and lockout abuse. Define assurance levels, rate limits, evidence retention and escalation policy for each risk class. |
| 18 · IAM | Bind recovery to independently verified identity evidence appropriate to the target assurance. Use uniform responses, single-use expiring challenges, attempt limits and notification through an established channel. Revoke lost authenticators, verify replacement enrollment and invalidate prior sessions and pending proofs. Escalate ambiguous claims to a separately authorized human reviewer. |
| 18 · Session service | Enforce absolute and idle expiration server-side. Renew only with current entitlement and sufficient assurance. Rotate session identifiers on renewal or privilege change. Require session termination on logout, recovery, compromise or revocation. Rotate refresh tokens on use, detect replay atomically, revoke the token family and require fresh authentication on reuse. Bound propagation delay and deny protected operations when revocation status is unavailable. |
| 19–20 · Payments and policy | Restrict new payees, privilege changes and transfers during recovery. Require approved hold periods, fresh step-up and renewed intent confirmation. Restore privileges only after documented checks and required human approval. Monitor repeated recoveries, replacement events, replay and post-recovery activity. Refer anomalies for review and record scoped decision receipts without secrets. |
| 27 · Workload IAM | Inventory service principals by owner, audience and scope. Issue short-lived credentials through approved stores. Set expiry and rotation deadlines, verify replacement, end overlap and revoke old grants. Provide emergency disablement and monitor rejected reuse. No interactive customer recovery for workloads. |
| 29 · Independent security review | Test recovery impersonation, expired and reused challenges, concurrent refresh replay, old sessions after reset, revoked access during follow-up, premature restoration and rotated machine credentials. Verify denial across interfaces, appropriate notifications, escalation and redacted audit evidence. |
