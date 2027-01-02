# Research evidence and final report protocol

Open a record before each run. Freeze the question, metrics, review budget and split strategy before testing. Compare uncertainty-aware features with geography omitted and with naive location features at matched recall. Test whether gains persist for roaming, shared networks, proxies and legitimate travel. Follow the [evaluation protocol](EVALUATION.md) and [model designs](DEEP_LEARNING.md).

Retain deterministic rules, statistical anomaly detection, classical machine learning, LSTM Autoencoder and causal temporal convolutional networks in the active Phase 12–16 comparison. Under [ADR-24](../decisions/DECISIONS.md#adr-24--revised-roadmap-scope-deferred-transformer-research-skipped-phases-and-local-only-phase-39-archive), self-supervised temporal prediction, event and multimodal geospatial Transformers, and TranAD-inspired variants are `DEFERRED` (Phases 14–15) until after Phase 32 under separate owner authorization, and optional temporal graph neural networks (Phase 36) are `SKIPPED BY OWNER / OUT OF SCOPE`. Justify extensions and document departures from published methods.

## Reusable registers

Copy the applicable row as field names for each record. Join by immutable IDs. Record unavailable values and reasons explicitly. Correct by linked revision. Use UTC, relative references, anonymous roles and [privacy review](../../SECURITY.md). Store only reviewed summaries in Git. Keep private results separate. Hash only approved non-identifying artifacts.

| Record | Required fields where applicable |
|---|---|
| Experiment | Unique experiment ID, date, question, hypothesis, code revision, run status, protocol version, linked records, deviations |
| Dataset | Dataset ID, version, digest algorithm and hash, synthetic source, rights, generator revision, schema, transformations, counts, quality checks, truth isolation |
| Simulation | Configuration ID, seeds by process, time range, size, region, network and location uncertainty, missingness, delay, incident mix, parameters and manifest |
| Split | Dataset ID, training, validation, calibration and evaluation windows, holdout groups, purge gaps, label maturity, availability cutoffs, leakage test results |
| Model | Model ID, revision, inputs, objective and loss, architecture, sequence length, embeddings, layers, heads, hidden dimensions, artifact digest and card |
| Hyperparameters | Search space, optimizer, learning rate, weights, epochs, batch size, stopping rule, selection criterion, chosen values and seeds |
| Replay | Exact procedure and commands, software and dependency versions, lock digest, generic execution mode, configured limits, deterministic flags, known nondeterminism, tolerance and independent replay outcome |
| Evaluation | Unit, prevalence, thresholds, confusion counts, precision, recall, F1-score, PR-AUC and integration method, ROC-AUC when meaningful, false positive and false negative rates, detection delay, calibration, coverage and workload |
| Slices | Scenario-specific performance, subgroup support, uncertainty intervals, resampling unit, seeds, missing strata, errors and explanation fidelity |
| Ablation | Parent experiment, single change, controlled factors, matched operating point, paired metric differences, uncertainty and interpretation |
| Resources | Workload size and concurrency, training duration, inference latency percentiles, throughput, peak application memory, model size, storage consumption, resource efficiency per event, scalability across workload sizes |
| Negative result | Experiment ID, failure or null finding, expected and observed behavior, evidence, possible confounders, known limitations, retry ID or reason to stop |
| Figure or table | ID, caption, input record IDs, units, generation command, version, relative evidence reference, rights and privacy disposition |
| Reference | Citation ID, source class, title, public authors, publication year, venue, DOI and publisher link where available, edition or version, locator, supported claim, verification date and outcome |

Use repeated runs with declared warm-up and measurement boundaries. Report application metrics without host inventory. Distinguish model timing from end-to-end timing. Quantify variability across seeds and report unsupported comparisons. Preserve unsuccessful experiments alongside selected runs.

## Screenshot register and privacy gate

For every implemented dashboard and important state, capture actual synthetic runs, including empty, stale, denied and unavailable states where applicable. Cover security overview, interactive geographical map, transaction monitoring, identity risk, authentication investigation timeline, anomaly detection, model comparison, risk assessment, governance, compliance assessment, investigation case, agent-assisted investigation and system performance. Record gaps explicitly. Never substitute mockups.

| Figure ID | Dashboard and state | Application version | Synthetic scenario | Filters and cutoff | Capture date UTC | Descriptive caption | Repository-relative evidence reference | Privacy review role, date and result |
|---|---|---|---|---|---|---|---|---|
| Required | View and state | Revision | Fixture ID | Exact selection | Date | What the view demonstrates | Reviewed image only | Pending until checked |

Capture the application area alone. Exclude desktop panels, browser profiles, notifications, accounts, usernames, terminals, local paths, device information and confidential data. Strip metadata and inspect pixels, filenames, layers and embedded metadata independently before inclusion. Reject and recapture any unsafe image.

## Phase 39 local-only archive specification

Execution requires a fresh, explicit repository owner instruction at execution time. Under [ADR-24](../decisions/DECISIONS.md#adr-24--revised-roadmap-scope-deferred-transformer-research-skipped-phases-and-local-only-phase-39-archive), Phase 39 may proceed after Phase 32 and any separately authorized post-Phase-32 deferred research (Phases 14–15 and associated re-selection), without requiring Phases 33–38 (`SKIPPED BY OWNER / OUT OF SCOPE`). This protocol records requirements only and does not authorize generating the final report early.

**Delivery policy: LOCAL ONLY.** The Phase 39 report, drafts, figures, bibliography, generated files, and reproducibility archive must remain strictly outside Git and all publication or synchronization workflows. Never upload them to GitHub, attach them to a release, include them in `GeoFinTrust-Full-Plan.md`, or submit them to an external service. Keep only the planning instructions and privacy-safe status in tracked documentation. Store local-only deliverables exclusively in git-ignored local output paths (such as `reports/generated/` or `research/evidence/`).

Use genuine primary papers and authoritative technical documentation. Classify peer-reviewed research, preprints, technical standards, official software documentation and regulatory publications separately. Check the original publisher record, identifiers, version, corrections and cited claim before inclusion. Mark missing metadata with reasons. The [source register](../guides/SOURCES.md) is a starting list. Never invent references, outcomes, screenshots, deployments or compliance findings.

### Required report sections

1. Abstract
2. Executive summary
3. Introduction and motivation
4. Research questions
5. Literature review
6. Related work
7. Fintech cybersecurity background
8. Identity and access management architecture
9. Threat model
10. System architecture
11. Synthetic data generation
12. Geospatial data processing
13. Deep learning methodologies
14. Mathematical formulation of implemented models
15. Experimental methodology
16. Dataset evaluation
17. Model performance comparison
18. Ablation studies
19. Explainability and error analysis
20. VPN and geospatial uncertainty evaluation
21. Interactive maps and dashboard screenshots
22. Agentic AI architecture and evaluation
23. Governance, risk and compliance
24. Security testing results
25. Performance and scalability evaluation
26. Computational efficiency
27. Real-world applicability
28. Privacy and ethical considerations
29. Limitations
30. Future research
31. Conclusion
32. Verified academic references
33. Reproducibility appendices

### Archive acceptance

Produce anonymous local-only Markdown and PDF from one reviewed source with figures, tables, bibliography and linked evidence, keeping all generated files, drafts, figures, bibliography, and archive bundles strictly outside Git, GitHub, releases, `GeoFinTrust-Full-Plan.md`, and external services. Include a versioned manifest, rights inventory, integrity checks, code revision, software locks, synthetic regeneration recipes, configurations, commands, expected outputs, observed differences, negative results, uncertainty, limitations, and replay limitations. Exclude private and institutional evidence. Mark unresumed Phases 14–15 as `DEFERRED` and Phases 33–38 as `SKIPPED BY OWNER / OUT OF SCOPE`.

Have an independent reviewer regenerate the artifacts locally in isolation, compare results against declared tolerances, verify citations and inspect the archive and document metadata for identifying details. Record failures and withhold unsupported claims. Local archive acceptance does not authorize publication, upload, or external distribution.

## Model accounting from implementation through Phase 39

Open a [model evaluation register](../../templates/MODEL_EVALUATION_REGISTER.md) record at the first implementation attempt for every model, baseline and variant, including optional studies. Apply [comparison admission](EVALUATION.md) before formal benchmarking. Keep a unique model identifier across code revisions, datasets, experiments, results, figures and tables. Preserve failed attempts, poor results and superseded variants.

At Phase 16 and again at Phase 39, compare the complete implementation inventory to evaluation records in both directions. The final report must list every ID with its disposition, evidence and limitations. Block acceptance on unexplained omissions, duplicate IDs, orphan evaluations or unsupported outcomes. A justified deferral remains visible and does not count as a successful evaluation.
