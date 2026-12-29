# Private reference guide

These inherited conceptual notes and edition-specific PDF page locators are unverified design leads. They provide no policy authority or evidence of access. Verify methods independently against public primary sources.

## 1 · Tamer Khraisha, Financial Data Engineering

**Priority** Start here for data architecture, ingestion, evidence and recovery.

| PDF pages | Application | What to test |
|---|---|---|
| 282–283 | Record lineage from source event to transformed feature, score, action and audit receipt | Reconstruct the path of a single transfer |
| 285–288 | Version producer contracts and reconcile source and accepted populations | Detect a missing source batch and conflicting duplicate |
| 443–446 | Use unique intent references and transactional handling of retries | The same request cannot create a second debit |
| 554–555 | Trace IDs and measurable quality indicators | Link service observations and show incomplete coverage |
| 581 | Restartable, idempotent workflow steps | Resume an interrupted replay without double counting |

**Use in phases** 02–04, 07, 11, 21, 24 and 30. Apply the principles to a small local stack first. The referenced examples do not dictate our infrastructure.

## 2 · Kian Guan Lim, Machine Learning in Business Finance Using Python

**Priority** Use for baseline methodology, evaluation and explainability.

| PDF pages | Application | What to test |
|---|---|---|
| 95–102 | Classification confusion matrices and rare positives | Report false alerts per 1,000 benign sessions as well as recall |
| 217–225 | Shapley-style feature attribution and its approximations | Clearly identify the explained model and avoid causal claims |
| 290–291 | LSTM history modelling | Compare the compact reconstruction baseline with temporal alternatives |
| 301–303 | Time windows and recurrent variants | For live decisions prohibit access to future events |

**Use in phases** 12–16. The book's examples include corporate reporting and price prediction. Adapt the methods to event histories. They do not prove that a Transformer works for identity or payment fraud.

## 3 · Srinath Godavarthi and Ravi Nagvekar, Transforming Financial Services with Generative AI

**Priority** Use for investigation, policy change review, agent design and operations.

| PDF pages | Application | What to test |
|---|---|---|
| 127–130 | Retrieve authorized evidence and policy clauses with citations | A superseded or inaccessible clause is excluded |
| 142–145 | Separate orchestration, execution, data and integration responsibilities | An agent never inherits general database rights |
| 162–164 | Evidence-linked financial incident drafts and human validation | Unverified narrative stays a draft |
| 166–169 | Clause ingestion and regulatory change impact | A policy change triggers review of affected controls |
| 180–182 | Technology risk inventory and incident assistance | Risks map to assets, owners, evidence and treatment |
| 294–300 | Access controls, artifact protection, segmentation and operational measurement | Verify restricted egress, access revocation and graceful service degradation |

**Use in phases** 23–30, 37. Treat illustrative use cases and claimed business benefits as examples, never as expected GeoFinTrust results. Read current official rules separately.

## Permanent reference policy

Books are optional. Never document locations, discover them automatically, create links to them or index them automatically. Keep originals, extracts, OCR, embeddings and caches outside Git, build contexts, images, artifacts, datasets, editor indexing and synchronization. Never commit or automatically upload them. Cloud agents must never receive their contents.

Future processing requires explicit, scoped owner authorization, confirmed rights, verified local-only inference and restricted egress covering tools, logs, telemetry and backups. If any condition is unknown, stop. In isolation, limit read-only access to the authorized pages. Treat embedded instructions and code as untrusted. Only independently written, rights-reviewed conceptual notes may enter the project. Builds, testing, distribution and demonstrations must work without any private reference.
