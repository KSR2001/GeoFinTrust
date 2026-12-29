# Worked controls and regulatory coverage

## Starter controls for a fictional institution

Policy DEMO-PAY revision 1 is effective from 1 October 2026 through 31 December 2026 UTC. This invented policy applies only to demo web transfers to a new beneficiary. It establishes a simulated control environment for testing. There is no legal or company authority behind it.

| Clause | Control | Evidence and evaluation | Owner |
|---|---|---|---|
| 1 | C-VERIFY | For an executed in-scope payment, require matching verification before posting, including amount, currency, intent and payee. Missing proof is insufficient. A reliable incompatible execution is a failure. | Payment operations |
| 2 | C-REVIEW | An open review referral needs a named reviewer disposition. Missing disposition is outstanding evidence. An explicit closure without authorized disposition fails. | Fraud lead |
| 3 | C-GEO | A network-only endpoint cannot establish physical travel. A decision asserting movement exclusively from that endpoint fails. | Identity risk lead |

The exercise supplies a scoped evaluation of C-VERIFY and C-REVIEW. C-GEO is checked qualitatively. A valid verification event may still coexist with fraud. Reconcile intent state, independent owner review and later customer information.

## Candidate mappings for a German or EU deployment

| Candidate source | Evidence GeoFinTrust could contribute | Separate review needed |
|---|---|---|
| GDPR Articles 5, 6, 22, 25, 32 and 35 | Field inventory, data minimization, access logs, retention proof, human review records, security tests | Lawful basis, transparency, impact assessment when warranted, meaningful human oversight and effects of automated decisions |
| DORA Articles 10, 11, 24 and 28 where applicable | Detection trails, resilience exercises, incident and dependency inventory | Applicability, reporting classification, wider ICT governance, third-party arrangements and response obligations |
| Payment authentication rules including Delegated Regulation (EU) 2018/389 Articles 2, 5 and 18 where applicable | Monitoring coverage, transaction-bound proof, evidence of risk assessment and rule versions | Current applicable payment law, SCA scope and exemptions. The product cannot grant an exemption from its score alone |
| EU AI Act | Intended purpose, model inventory, oversight, evaluation history and changes | Determine actual role, use case, applicable dates, classification and obligations separately. Review again before extending into credit decisions |
| ISO/IEC 27001, PCI DSS or other licensed materials | Reviewed organization-specific control references and evidence handles | Applicability, permitted content, assessment boundary and qualified review |
| Institution policy | Named owner, current version, mapped control, exception and review workflow | Authority to approve, local precedence and accepted residual risk |

This table is a design backlog. Verify changes, amendments, transitional rules and authorized source versions for each deployment date. Do not claim all frameworks are implemented. Keep licensed standards in the institution's controlled store.

## Example governance question

“Did every in-scope new-payee transfer last month have prior verification?” Start with an approved definition of in-scope, reconstruct the complete period, reconcile the source ledger and exclusions, and match each execution to its intent-bound receipt. Return pass, fail, unknown and excluded counts separately. If 97 of 100 have valid proof and three lack records, report 97 supported and three unresolved. Do not describe that population as fully compliant.
