# Governance, risk and compliance

## Scope and trust

Provide a framework-independent mechanism for approved laws, regulatory guidance, internal policies, contractual obligations and licensed standards. Coverage depends on the actual reviewed modules installed. An unsupported rule returns unmapped. A reviewer determines applicability to a legal entity, product, territory, activity and time. A language model may propose a mapping or draft text but cannot authorize a binding rule, certify compliance, close a finding or submit a filing.

## Lifecycle

1. **Register a source.** Capture authority, official URL or controlled internal location, exact clause, language, jurisdiction, scope, revision, effective and retirement dates, integrity digest, review owner and redistribution rights. Record when the organization learned of the change separately from the effective date.
2. **Prepare a mapping.** Extract bounded passages locally where permitted. Compare with the prior version. Map each requirement to zero or more controls. Preserve link type, assumptions, exception criteria, conflicts and uncovered clauses. A textbook or agent suggestion is research material.
3. **Approve applicability.** A legal or policy reviewer verifies scope, precedence, interpretation, exclusions and evidence expectations. A separate control owner implements the check. Draft and historical versions stay queryable with authorization. A conflict goes to the responsible reviewer.
4. **Test and publish.** Validate schema and approved predicate types. Use bounded declarative checks or reviewed code. Never evaluate arbitrary expressions from YAML, policies or generated text. Test positive, negative, missing, stale, conflicting and out-of-scope cases. Record approver, activation time, prior version and rollback.
5. **Observe and assess.** Resolve the policy effective at the event and the evidence known by the assessment cutoff. Collect source IDs, query parameters, time period, denominator, population coverage, exclusions, missing feeds, owner and retention class. Record a revised assessment if later evidence changes it.
6. **Remediate.** Open a finding where necessary, record impact and owner, agree corrective action and due date, retest and have a reviewer close it. Link temporary exceptions with compensating controls, approver, expiry and planned reassessment.
7. **Monitor changes.** A refreshed official source produces a review diff. Identify affected products, controls, tests and open cases. No automatic publication. A stale module is visible to the analyst. Retain historical conclusions and annotation of corrections.

## Evidence states

| Result | Meaning |
|---|---|
| PASS | A defined test for a named scope and period has all required evidence and satisfies the reviewed criteria |
| FAIL | Reliable evidence contradicts the defined control |
| INSUFFICIENT_EVIDENCE | Required information is missing, partial or too stale |
| CONFLICT | Authoritative sources or approved interpretations disagree |
| NOT_APPLICABLE | A documented scope rule excludes the case |
| UNMAPPED | No approved interpretation or test is installed |
| MANUAL_REVIEW | A named person must exercise judgment |

An exception is a separate record and must never erase the underlying result. Use separate statuses for case disposition, control effectiveness, residual risk acceptance and legal compliance. A passed evidence check answers only that check.

## Risk register and reporting

Every risk needs a scenario, impacted asset and population, plausible consequence, likelihood and impact rationale, existing controls, remaining exposure, risk owner, treatment, due date, acceptance authority and expiry. Include model risks such as biased labels, excessive challenges, stale geolocation and unreliable agents. Use institution-defined bands. Preserve evidence and assumptions alongside any aggregate ranking.

Give an auditor a read-only period-specific export with a manifest, scope, counts, unresolved gaps, evidence handles, reviewer identities, change history, exceptions, retests and rule digests. Avoid exporting the underlying customer record by default. Allow an authorized reviewer to resolve a handle to the exact protected source. Keep an access log and enforce retention. A future adapter may map to NIST OSCAL assessment results after validating the profile, plan and schema.
