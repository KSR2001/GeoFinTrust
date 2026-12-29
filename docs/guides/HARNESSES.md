# How to use your own AI harness

## Start with the workspace, then choose the evidence

| User question | Minimum capability | Valid answer |
|---|---|---|
| How does the uncertainty model work? | Read public Markdown | Cite proposed design and current implementation status |
| What happened in the example? | Read a synthetic snapshot | Answer as of the stated cutoff |
| What has changed since my last review? | Authorized new snapshot or cursor-based service | List added, corrected and withdrawn records with IDs |
| What is happening now? | Authenticated fresh feeds and assignments | Report coverage, cutoff and gaps or explicitly say live status is unavailable |
| What should I do next? | Applicable approved runbook and current evidence | Present an authorized step, responsible role and approval requirement |
| Are we compliant? | Approved policy version, scope, complete evidence and reviewer | Return scoped findings, limitations and remaining decisions |

## Development environment

Keep the public repository, reviewed synthetic examples and docs here. Codex and Antigravity can use the root AGENTS.md as project guidance where enabled. CLAUDE.md points Claude Code at the same instructions. For an unfamiliar client, explicitly direct it to read the file. Verify discovery by asking it to name the current phase, allowed data and available commands. Configuration can vary by version, trust state, working directory and organizational settings.

A generic file-reading agent can open the two case snapshots. A shell-capable agent can invoke the supplied demo reader after reviewing it. A hosted coding assistant is suitable only for approved public or synthetic material under this baseline. If books or live records are visible to indexing, extensions, prompts or telemetry, move to a separately restricted environment.

## Private development reference environment

Only after explicit authorization and verification of local-only inference and restricted egress, use a separate isolated workspace with read-only mounts for specific authorized sources. Verify the model, OCR, embeddings and logs all remain within the approved boundary. Restrict connectivity. A coding agent that normally relies on remote inference must use the public design notes instead of confidential sources. See the [book guide](BOOKS.md).

## Institutional investigation environment

Provide a separate, read-only operator distribution built from a reviewed release. No mutable checkout, install hooks, broad shell, developer credentials or unknown plugins. The institution can supply an agent that consumes structured tools or a local model that only generates summaries.

- File-only mode uses a bounded, approved, encrypted-at-rest export outside Git, including expiry and custody terms. Reissue it for updated cases. Revoke online access promptly. A previous copy is not remotely erasable by the service.
- CLI mode runs only an approved signed client with fixed argument types under a restricted identity. An internal broker authenticates the real human and the agent independently. Never paste secrets into chat.
- REST mode gives the organization a documented read interface. The orchestrator validates the user's request, queries permitted evidence, minimizes it, then passes only a bounded representation to the local model.
- MCP mode is an optional wrapper over the same read interface. Test each client and transport separately before advertising compatibility. No new rights come from the choice of protocol.

## Prompt examples

1. “Use only the first synthetic snapshot. What is known, what remains uncertain, and what should payment operations verify? Cite the IDs and do not take action.”
2. “Read the update. Which prior assessment has changed? Which case action is still outstanding? Use the policy version that applied at execution.”
3. “Which observations are endpoints and which establish physical presence? Describe what the map should display.”
4. “Which control can we evaluate, which legal conclusions still need human review, and what do we lack for a period-wide conclusion?”
5. “What happened in my bank in the last ten minutes?” A plain checkout must answer that live status is unavailable.

Always distinguish cloud-hosted inference, a corporate service inside an approved boundary, and genuinely local on-device inference. An application name does not establish privacy.
