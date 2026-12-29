# Contributing to GeoFinTrust

1. Read [status](PROJECT_STATUS.md), [scope](docs/delivery/CHARTER.md) and the authorized milestone. Confirm the working tree and preserve concurrent edits. Stay in this repository. Obtain explicit owner instructions for Git changes to the index, configuration, history, branches, remotes or releases.
2. Follow [security and privacy rules](SECURITY.md) even for private work. Use original work or document provenance and licence. Use only reviewed synthetic inputs. Obtain [dependency approval](docs/delivery/DEPENDENCIES.md) before installation.
3. Make one reviewable change. Document contracts and record breaking schema or control decisions with the [decision template](templates/DECISION.md). Edit modular documents first and mirror their sections in the full plan with root-relative links.
4. Inspect the scripts and run the five [offline checks](README.md) plus relevant negative and regression tests. Inspect both tracked and new files for privacy, rights and unintended outputs. Document research using the [protocol](docs/research/REPORT_PROTOCOL.md).

## Definition of Done

Map scope to [acceptance tests](docs/delivery/ACCEPTANCE.md). Record reproducible commands, expected and actual outcomes, failures, skips, rollback, limitations, review roles and remaining approvals in a [phase report](templates/PHASE_REPORT.md). Update status with evidence. Require independent review where specified. A failed gate stays open. Never infer permission for the next phase or publication.
