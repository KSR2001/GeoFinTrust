# Model evaluation register

Create one record for each baseline and model variant when implementation starts. Use immutable project IDs and link repeated runs to the same variant. Keep superseded records and link corrections. Use anonymous roles, synthetic evidence and repository-relative references under the [report protocol](../docs/research/REPORT_PROTOCOL.md).

| Field | Required entry |
|---|---|
| Model identifier | Unique ID, variant, implementation revision and predecessor if any |
| Model family | Rule, statistical, classical or neural method and version |
| Research objective | Hypothesis, task, decision cutoff and comparison criterion |
| Implementation status | Planned, attempted, implemented, failed or retired, with evidence |
| Dataset and split references | Manifest ID, window and holdout IDs, leakage checks |
| Experiment references | Protocol, configuration, seed and run IDs including failed attempts |
| Evaluation metrics | Values, units, denominators, uncertainty, slices and coverage |
| Comparison baseline | Baseline ID and matched budgets, or explain reference status |
| Evaluation outcome | Disposition, decision rationale, date and reviewer role |
| Failure reason | Cause, evidence and retry or stop decision where applicable |
| Known limitations | Missing inputs, unsupported claims and confounding factors |
| Negative results | Null findings, regressions and underperformance |
| Reproducibility status | Replay procedure, artifacts, tolerances and observed discrepancies |
| Figures and tables | IDs and relative evidence references |

Choose one disposition per assessed revision. Use **Evaluated successfully**, **Evaluated with limitations**, **Evaluation failed**, **Implementation failed**, **Evaluation unavailable** or **Deferred with justification**. A completed evaluation can show poor performance. For any missing field record the reason, accountable role and review trigger. Never enter an invented metric.

Before closing a comparison or archive, reconcile implementation revisions, experiment logs and report tables by model ID. Resolve duplicate IDs, orphan runs and missing outcomes. Preserve unavailable and failed entries visibly.
