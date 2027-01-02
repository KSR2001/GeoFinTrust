# Deep learning design

**Research question** At comparable incident recall and analyst workload, can explicit geographical uncertainty reduce false alerts on legitimate VPN users, mobile networks and travellers while retaining detection of compromised sessions?

## Inputs and sequence construction

Build one time-ordered stream per protected identity in its tenant, with session boundaries, observed event type, gap since the preceding event, source availability, prior region familiarity, device enrollment evidence, network quality, transfer amount relative to past activity and beneficiary novelty. Keep missing and inapplicable fields distinct. Reject future-derived fields and use populations fitted only on allowed training history.

For a new event at time t, build history strictly before the target, with an availability cutoff. Prediction of the next event uses past history alone. A supervised score at request time can additionally use the current request fields known then. An outcome arriving later cannot be used to approve the earlier request. Cold starts receive an explicit insufficient-history marker.

## Models and roles

| Candidate | Training objective | Intended comparison |
|---|---|---|
| Deterministic rules and tabular classifier | Fixed checks and supervised baseline | Detect shortcuts and test the value of temporal context |
| Masked LSTM Autoencoder | Reconstruct sufficiently reliable benign histories with masked continuous and categorical losses | Investigate unknown deviations |
| Causal TCN | Multi-label classification over time-aligned request windows | Compare causal convolutions with recurrent histories |
| Causal event Transformer | Self-supervised next type, time gap and selected attributes | `DEFERRED` (Phase 14, resumes after Phase 32 under separate owner authorization) |
| Uncertainty-aware multimodal Transformer | Joint representations with distinct compromise and fraud heads | `DEFERRED` (Phase 15, resumes after Phase 14 under separate owner authorization); focused location-uncertainty ablation runs on an existing trainable model in Phase 16 |
| TranAD-inspired variant | Reconstruct aligned multivariate windows with documented adaptation | `DEFERRED` (Phase 14, resumes after Phase 32 under separate owner authorization) |
| Optional temporal graph | Past-only account, beneficiary and device associations | `SKIPPED BY OWNER / OUT OF SCOPE` (Phase 36 under ADR-24) |

## Architecture of the deferred multimodal geospatial Transformer (Phase 15)

> **Scope status ([ADR-24](../decisions/DECISIONS.md#adr-24--revised-roadmap-scope-deferred-transformer-research-skipped-phases-and-local-only-phase-39-archive)):** Phases 14 and 15 are **DEFERRED** until after Phase 32. Phase 16 executes confirmatory selection over the five implemented Phase 12–13 models plus a focused location-uncertainty experiment on an existing trainable model (`NEURAL-CAUSAL-TCN-V1`), without building the deferred Transformers. Phases 17–32 proceed without assuming these deferred architectures exist.

```text
Identity + device + network → categorical embeddings ┐
Time gaps and event order → temporal encoding        ├→ event vectors
Money, past activity and payee novelty → small MLP   │
Region, source, age, confidence and masks → geo MLP  ┘
                         ↓
               causal attention blocks
                         ↓
       latest valid representation + current context
                         ↓
      compromise head | fraud head | anomaly evidence
                         ↓
           calibration and coverage checks
                         ↓
                independent policy engine
```

Initial trial parameters are 32 events, width 64, two blocks, four heads and batch size 16. Test 64 events after measuring peak application memory. Consider native PyTorch modules with attention masks and AdamW with a validation-selected learning rate, subject to approval. Use the [execution profiles](../delivery/DEPENDENCIES.md) and run training separately from optional local inference. Phase 13 implements the owner-approved CPU-only PyTorch research track ([DEPENDENCY_PROPOSAL_02.md](../delivery/DEPENDENCY_PROPOSAL_02.md)), causal 32-event sequence windowing with explicit missingness and time-gap encodings, the independently written `MaskedLstmAutoencoder` (`NEURAL-LSTM-AE-V1`) and `CausalTcnClassifier` (`NEURAL-CAUSAL-TCN-V1`) under `src/geofintrust/models/`, non-pickle SHA-256 weight manifests, `L = 32` versus `L = 64` CPU memory/duration profiling, and a published [Phase 13 Model Card](MODEL_CARD_PHASE13.md).

Train the anomaly model on eligible legitimate histories. For the supervised heads use multi-label losses and mask labels that are unknown or inapplicable. If sampling or weighting rare events, calibrate on a time-separated validation distribution. Never report raw anomaly scores as fraud probabilities. Unavailable or unreliable outputs are explicit states.

## Model lifecycle

- Record dataset, split, versions, seeds, generic execution mode, metrics and failure slices. Save weights separately from reviewed code. Package the preprocessing schema, supported features, calibrator, cutoffs, weights digest and model card together.
- Pin artifact provenance. Validate input shapes, bounded vocabulary, output ranges, runtime resource limits and model-feature compatibility. Verify before promotion. Reject untrusted serialized executable objects.
- Generate evidence from verified domain facts and model diagnostics. Model associations and attribution are not causal proof. Use a simple baseline's feature attributions only to explain that baseline. Do not use LLM narratives as reasons for a risk decision.
- Retrain offline only with approved data and independent validation. No automatic self-training on agent narratives, analyst approvals alone or unreviewed live inputs. Keep the last known compatible deployment for rollback.
