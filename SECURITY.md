# Security and confidentiality

**Planning kit. Synthetic inputs only. Do not connect this kit to real bank accounts, secrets or production networks.** Software that runs locally can still communicate with an external model provider. Before permitting any real investigation, verify tool permissions and network paths through an independently administered operating environment.

## Trust boundaries and release tests

| Risk | Proposed safeguards | Evidence before release |
|---|---|---|
| Wrong customer or tenant | Verified organization, role, purpose, case and resource ownership | Cross-scope failures across UI, read interfaces and exports |
| Unintended external disclosure | Denied outbound traffic by default, local map assets, minimal logs and no external LLM in the operational baseline | Controlled egress test, review of caches, telemetry and traces |
| Malicious instructions in free text or documents | Treat values as data, constrain tool choices and validate output against evidence | Untrusted note cannot alter scope, send data or cause an action |
| Unexpected ledger changes | Immutable intent, verification, idempotency, independent enforcement | Concurrent replay and changed-payee checks |
| False confidence and model drift | Calibrated outputs, explicit unavailable state, monitoring and rollback | Holdout report, degradation drill and restored model bundle |
| Supply-chain compromise | Approved origins, locks, integrity checks, provenance and patch ownership | Clean-room rebuild, SBOM, artifact verification and exception log |
| Stale or poisoned policy | Controlled ingestion, authoritative source, revision windows and human approval | Conflicting and withdrawn versions never activate silently |
| Physical inference from network activity | Separate source types and suppress uncertain movement | VPN and mobile case regressions |

## Reporting and release hygiene

Before publishing the project, enable a verified private vulnerability reporting channel and list supported release lines, disclosure handling, owners and expected response windows. Never submit production data, personal records or credentials to public issues. Use synthetic reproductions. Preserve restricted evidence inside the organization under approved retention.

If a private source is exposed, stop the affected integration, notify the accountable security owner through the approved channel, preserve minimal evidence, revoke exposed access, determine the recipients and follow institutional incident and notification procedures. Do not ask a model to decide legal reportability.

## Data classification and handling

| Class | Boundary and treatment |
|---|---|
| Public | Reviewed code, original notes and licensed citations only. Confirm rights and attribution before distribution. |
| Synthetic | Fictional identities and events only. Review fixtures, screenshots and metadata before inclusion. Keep generated datasets and hidden labels out of distribution by default. |
| Confidential | Actual transactions, cases, identifiers, private policy, precise locations and derived prompts stay in approved institutional systems with scoped access, retention and audited deletion. No development copies. |
| Restricted | Secrets belong in dedicated secret stores. Private publications and derivatives remain isolated under the [reference policy](docs/guides/BOOKS.md). No repository, CI, container or hosted model access. |

Apply the strictest source classification to derivatives and unknown inputs pending review. Deny unnecessary reads and outbound traffic independently of prompts. Ignore rules neither protect tracked content nor control access. Review the actual Git diff, history, build context and release manifest separately. Docker builds are closed to project inputs until an explicit file allowlist is reviewed.

### Privacy across all outputs

The owner approved exactly three narrow attribution exceptions in [decision ADR-11](docs/decisions/DECISIONS.md). Preserve the existing copyright attribution only in the unchanged licence (H-01), the previously reviewed historical Git attribution only in that history (H-02), and the approved account username and GitHub-provided no-reply address only in Git author and committer fields (H-03). These remain identifying. Acceptance grants no permission to commit, publish, change the licence or rewrite history.

Never copy those values into commit messages, documentation, examples, reports, source, logs, screenshots, generated data or artifacts. Never infer approval from a no-reply domain alone. Check scope internally and emit only a sanitized outcome. Flag any mismatch, private mailbox or newly discovered exposure. The following restrictions apply everywhere outside those exact exceptions.

Exclude developer and owner names, contact details, account and Git identities or configuration, photographs, signatures, education, employment, finances, locations, private associations and personal directory names. Exclude host and network details, addresses, local paths, usernames, device identifiers, specifications, manufacturers, OS and virtualization details, storage and system inventories. Never substitute hashes of identifiers. Use roles, fictional examples, relative paths and generic variables.

This applies even privately to code, comments, instructions, commits, issues, reviews, CI, configuration, datasets, research, diagnostics, exports, screenshots and embedded metadata. Suppress sensitive output at collection. Inspect final files and metadata before sharing. Retain required legal attribution and established public citations. Report conflicts by category, relative file and disposition only. Escalate protected notices and history to the owner without editing them.

### Coordinated disclosure

No verified reporting endpoint or supported release is declared here. Until one is confirmed, withhold exploit details from public channels and request a private route from project security. Provide the affected version, impact and minimal synthetic reproduction privately. Security should acknowledge, triage, restrict evidence, coordinate remediation and retesting, then agree disclosure timing and a redacted advisory with the reporter.
