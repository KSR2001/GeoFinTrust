# Phase 17 completion record — Local inference and replay parity (T08)

> **SYNTHETIC LAB NOTICE:** All artifacts, provenance bundles, synthetic datasets (`compact_ci`, `dev_baseline`), HTTP requests, prediction receipts, and CPU performance measurements documented in this record are **100% synthetic**. They carry zero production, institutional, or regulatory compliance approval.

## Phase ID and objective

- **Phase ID:** Phase 17 (`17 · Local inference and replay parity`, Acceptance Test `T08`) under [ROADMAP.md](ROADMAP.md) and owner-accepted [ADR-24](../decisions/DECISIONS.md#adr-24--revised-roadmap-scope-deferred-transformer-research-skipped-phases-and-local-only-phase-39-archive).
- **Objectives:**
  1. Package and serve the Phase 16 frozen synthetic-lab candidate (`BASE-RULE-TRAVEL-V1`, revision `12.1`, manifest `8e5edf3cbdf9165c3068a01775b86f194069b50f41f3ab9a7e9af982e8c8435e`) as a provenance-checked CPU-only local inference worker completely separated from training and evaluation truth (`zero PyTorch`, `zero NumPy`, `zero pickle`).
  2. Verify file provenance, SHA-256 digests, non-symlink file discipline, size bounds, JSON duplicate-key rejection, feature schema (`feat-1.0`), policy (`DEMO-PAY@1`), geography dataset version (`GEO-NRW-MS-DO@2026.12.30-r1`), and execution limits before serving any prediction.
  3. Record `features_version`, `decision_at`, `predicted_at`, observable `uncertainty`, controlled `reason_codes`, and `deterministic_prediction_sha256` on every prediction receipt, with clean mapping into v1 `DecisionRecord`.
  4. Enforce explicit `degraded` and fail-closed `unavailable` states (`T08`): corrupt artifacts, schema/policy mismatches, missing optional runtime dependencies, boundary violations, and timeouts never silently return a low-risk score.
  5. Verify bit-for-bit offline-vs-online replay parity (`0.0` score diff within `1e-6` tolerance) and measure CPU-only cold start, throughput, peak memory, and p50/p95/p99 latency.

## Owner role, reviewer role and review date

- **Owner role:** Project Owner / ML Platform Owner (accepted `ADR-24` and Phase 16 closure; authorized Phase 17).
- **Engineering role:** ML Platform Engineer (synthetic CPU-only implementation).
- **Independent reviewer role:** Independent Automated Read-Only Technical Reviewer (initial review `BLOCKED` on `F-01`–`F-08`; all eight findings remediated and verified on `2027-01-02 UTC`; full review record below).
- **Review date:** `2027-01-02 UTC`.

## Status, unmet prerequisites and dependencies

- **Status:** **COMPLETE · PASS WITH LIMITATIONS for synthetic lab** (pending owner sign-off on `ADR-25` and separate authorization before Phase 18).
- **Prerequisites satisfied:** Phase 16 selected and froze `BASE-RULE-TRAVEL-V1` (`manifest_sha256 = 8e5edf3cbdf9165c3068a01775b86f194069b50f41f3ab9a7e9af982e8c8435e`, `artifact_sha256 = b2c75dc09dfdad05f655f63d73c03a5ef5672f55ce36b1f128a3959630fc60e5`, [MODEL_CARD_PHASE16.md](../research/MODEL_CARD_PHASE16.md)); Phases 14–15 remain `DEFERRED` under `ADR-24` and are not assumed by Phase 17.
- **Resumption rule (`ADR-24`):** If future post-Phase-32 deferred research changes the selected lab candidate, Phase 17 and all affected downstream checks must be repeated.

## Changes and affected contracts

- **Frozen Phase 16 -> Phase 17 reference bundle (`data/reference/phase17_lab_candidate/`):**
  - [frozen_lab_manifest.json](../../data/reference/phase17_lab_candidate/frozen_lab_manifest.json) (`940` bytes, file SHA-256 `a274a11a46eadb7f51418631da25626e2fc9e6e69769fa6323bb2bf0f5d331a0`, binds exact Phase 16 `manifest_sha256 = 8e5edf3c...`).
  - [artifact.json](../../data/reference/phase17_lab_candidate/artifact.json) (`321` bytes, file SHA-256 `4d0695d2a4d915d9853c5c0bff3e00c2efa16e5dc134c5d6e413511a7d1e4158`, binds exact Phase 16 `artifact_sha256 = b2c75dc0...`).
  - [bundle_provenance.json](../../data/reference/phase17_lab_candidate/bundle_provenance.json) (`provenance_sha256 = ce5f81b00c5749b30b8cc7a65c7eef8d91f1339367e9f956cb43ddf7e2a45fd7`).
- **Local inference package (`src/geofintrust/inference/`, zero new packages, zero migrations, zero PyTorch/NumPy):**
  - `src/geofintrust/inference/models.py`: observable-only `inf-1.0` contracts (`InferenceLimits`, `InferenceBundleProvenance`, `DeterministicRuleArtifact`, `VerifiedLabCandidateManifest`, `VerifiedPlattCalibrator`, `InferenceUncertaintySummary`, `InferencePredictionReceipt` with `to_decision_record()`, `InferenceServiceHealth`, `ReplayParityReport`, `InferencePerformanceReport`).
  - `src/geofintrust/inference/loader.py`: provenance-checked non-symlink/bounded-size/no-duplicate-key JSON loader (`load_verified_inference_bundle`), optional runtime dependency fail-closed probe (`MISSING_DEPENDENCY`), observable uncertainty calculator (`compute_observable_uncertainty`), and deterministic rule scorer + auditable explanation parity check (`score_and_explain_rule_vector`).
  - `src/geofintrust/inference/service.py`: `LocalInferenceService` (CPU-only scoring, explicit `available`/`degraded`/`unavailable` states, `OnlineFeatureReplayState` streaming replay, `PointInTimeFeatureExtractor` offline batch scoring), `verify_offline_online_parity()`, and `benchmark_local_inference()`.
  - `src/geofintrust/inference/http_app.py`: scoped local FastAPI app (`create_local_inference_app`, `GET /v1/inference/health`, `POST /v1/inference/score`) requiring verified `reader` `TenantExecutionContext`, `Cache-Control: no-store`, disabled `/docs` and `/redoc`, strict tenant matching, and HTTP `503` returning explicit `unavailable_fail_closed` receipts on corrupt/unavailable states.
  - `src/geofintrust/inference/__init__.py`: observable-only package exports.
- **Tests, policy and governance:**
  - Added `tests/test_phase17_local_inference.py` (`5` comprehensive tests covering `T08` fail-closed suite, `T04` VPN uncertainty, `degraded` state, `T06` future invariance, offline/online replay parity, CPU benchmarking, HTTP auth/503 fail-closed checks, and static + subprocess zero-PyTorch/zero-NumPy isolation).
  - Updated [supply_chain/policy.json](../../supply_chain/policy.json) `clean_build_manifest` (`119` files) and [tools/check_kit.py](../../tools/check_kit.py).
  - Added [ADR-25](../decisions/DECISIONS.md#adr-25--phase-17-cpu-first-local-inference-worker-provenance-checked-frozen-lab-bundle-and-fail-closed-replay-parity-t08).

## Software versions, generic execution mode, command and fixture versions

- **Software locksets:** Phase 01B Foundation lockset only (`Python 3.12`, `pydantic`, `fastapi`, `uvicorn`); zero PyTorch, NumPy, or unapproved packages imported by `src/geofintrust/inference/`.
- **Generic execution mode:** `cpu-only` (`OMP_NUM_THREADS=2`, `OPENBLAS_NUM_THREADS=1`, `MKL_NUM_THREADS=2`).
- **Contracts and fixtures:** `inf-1.0`, `feat-1.0`, `DEMO-PAY@1`, `GEO-NRW-MS-DO@2026.12.30-r1`, frozen Phase 16 manifest `8e5edf3cbdf9165c3068a01775b86f194069b50f41f3ab9a7e9af982e8c8435e`, synthetic Phase 11 fixtures `compact_ci` (`1,295` events, `18` subjects, `15` days) and `dev_baseline` (`12,338` events, `100` subjects, `30` days).

## Replay parity and CPU performance measurements

### Offline-vs-online replay parity (`verify_offline_online_parity`)

Compared (1) Phase 12/16 offline `DeterministicTravelRuleBaseline`, (2) offline batch `LocalInferenceService.score_feature_batch()`, and (3) online streaming `LocalInferenceService.score_event_online()` (`OnlineFeatureReplayState` fed event-by-event in arrival order):

| Synthetic fixture | Total events | Feature digest matches | Trigger matches | Reason-code matches | Prediction digest matches | Max abs score diff | Tolerance | Parity result |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| `compact_ci` (`18` customers, `15d`) | 1,295 | 1,295 / 1,295 | 1,295 / 1,295 | 1,295 / 1,295 | 1,295 / 1,295 | **0.0** | `1e-6` | **PASS** |
| `dev_baseline` (`100` customers, `30d`) | 12,338 | 12,338 / 12,338 | 12,338 / 12,338 | 12,338 / 12,338 | 12,338 / 12,338 | **0.0** | `1e-6` | **PASS** |

### CPU-only cold start, throughput, memory and latency (`benchmark_local_inference`)

Includes full per-event `PointInTimeFeatureVector.verify_integrity()` SHA-256 verification, finite-float validation, `InferencePredictionReceipt` construction, Pydantic validation, observable uncertainty calculation, secret-hygiene scanning, and deterministic SHA-256 hashing (`cpu-only`; `dev_baseline` ran with `InferenceLimits(max_batch_size=20_000)` to cover all `12,338` events in one batch):

| Synthetic fixture | Events scored | Cold start (ms) | Total score wall (ms) | Throughput (events/s) | Latency p50 (µs) | Latency p95 (µs) | Latency p99 (µs) | Peak traced mem (MiB) | Process peak RSS (MiB) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `compact_ci` | 1,295 | 1.182 | 678.770 | 1,907.86 | 518.28 | 571.37 | 604.96 | 0.0748 | 134.01 |
| `dev_baseline` | 12,338 | 1.363 | 6,615.326 | 1,865.06 | 533.00 | 572.89 | 592.72 | 0.4123 | 325.07 |

*(Process peak RSS reflects the in-memory synthetic dataset generator fixtures held in the same benchmark process; traced inference worker memory remained `< 0.5 MiB`.)*

### Acceptance Test `T08` fail-closed matrix

Every failure scenario verified `score_status = "unavailable"`, `score_value = None`, `triggered = None`, `uncertainty = None`, `recommended_action = "unavailable_fail_closed"`, HTTP `503` (over HTTP), and valid `DecisionRecord(decision="unavailable", score_value=None)` — **zero** silent low-risk fallbacks:

| Scenario | Trigger | Observed `failure_code` | Result |
|---|---|---|---|
| Tampered frozen manifest (`35.0 -> 36.0`) | `frozen_lab_manifest.json` 1-byte edit | `CORRUPT_MANIFEST` | PASS (fail closed) |
| Tampered rule artifact (`35.0 -> 99.0`) | `artifact.json` 1-byte edit | `CORRUPT_ARTIFACT` | PASS (fail closed) |
| Unexpected extra bundle file | `rogue.pkl` added to bundle dir | `UNEXPECTED_BUNDLE_FILE` | PASS (fail closed) |
| Symlinked artifact or parent dir | Symlink on `artifact.json` or ancestor dir | `SYMLINK_REJECTED` | PASS (fail closed, `O_NOFOLLOW`) |
| Oversized artifact file | `max_artifact_bytes=256` exceeded | `ARTIFACT_SIZE_LIMIT_EXCEEDED` | PASS (bounded `os.read` fail closed) |
| Duplicate JSON keys / non-finite `NaN` | Duplicate keys or `NaN`/`Infinity` in JSON | `CORRUPT_ARTIFACT` / `CORRUPT_MANIFEST` | PASS (fail closed) |
| Tampered feature vector / `feature_sha256` | Altered feature value or spoofed digest | `CORRUPT_FEATURE_VECTOR` (HTTP `503`) | PASS (fail closed) |
| Non-finite `NaN` feature / bad `degraded_reason` | `NaN` float or secret/whitespace `degraded_reason` | HTTP `422` redacted / `CORRUPT_FEATURE_VECTOR` / `BOUNDARY_VIOLATION` | PASS (fail closed) |
| Policy / geography / rule-param mismatch | `OTHER-PAY@9` / `GEO-OTHER@1` / non-float speed | `POLICY_MISMATCH` / `GEOGRAPHY_VERSION_MISMATCH` / `CORRUPT_MANIFEST` | PASS (fail closed) |
| Incompatible feature schema | `feature_schema_version="feat-2.0"` | `SCHEMA_MISMATCH` (Python) / HTTP `422` (HTTP boundary) | PASS (fail closed) |
| Missing optional runtime dependency | Signed neural manifest + unavailable `torch` | `MISSING_DEPENDENCY` | PASS (fail closed) |
| End-to-end inference timeout exceeded | Deterministic clock `> inference_timeout_ms` (incl. extraction) | `INFERENCE_TIMEOUT` | PASS (fail closed) |
| Batch / history limit exceeded | `max_batch_size=1` / `max_history_events` | `LIMIT_EXCEEDED` | PASS (fail closed) |
| Cross-tenant / conflicting replay | Foreign `tenant_id` / altered duplicate event | `BOUNDARY_VIOLATION` / `CONFLICTING_REPLAY` | PASS (fail closed) |
| Explicit degraded feed state | `feed_degraded=True` (`stale_verification_watermark`) | `score_status="degraded"`, `score_value=None`, `review_advisory` | PASS (explicit degraded) |

## Expected versus measured results, pass, fail and skipped counts

All repository regression, strict live-PostGIS, documentation, privacy, supply-chain, lint, syntax, and whitespace checks passed after remediating all independent review findings (`F-01`–`F-08`; `0` failures, `0` skipped tests):

| Verification check | Command (generic `cpu-only` mode) | Result | Pass / Fail / Skip |
|---|---|---|---|
| Full strict pytest suite (live synthetic PostGIS) | `GFT_REQUIRE_LIVE_DB=1 OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=2 .venv/bin/python -B -m pytest -p no:cacheprovider -q tests` | PASS (post-remediation full rerun verified) | **219 passed / 0 failed / 0 skipped** |
| Kit, links, lifecycle & full-plan mirror | `.venv/bin/python -I -B tools/check_kit.py` | PASS (`80` Markdown files, `888` local links, `40` phases, offline case & lifecycle checks) | **PASS / 0 failed** |
| Privacy & Docker static policy | `.venv/bin/python -I -B tools/check_privacy.py` | PASS (`106` Git probes passed, `88` exclusions, `18` eligible; Docker static policy PASS) | **106 passed / 0 failed** |
| Supply chain, SBOM & clean rebuild | `.venv/bin/python -I -B tools/check_supply_chain.py all` | PASS (`6` separated locks: `63` python, `0` browser, `1` pinned PostGIS image; deterministic clean rebuild across `119` files; CycloneDX 1.5 SBOM verified; `5` offline checks; `27` tamper rejections) | **PASS / 0 failed** |
| Offline case exercise | `.venv/bin/python -I -B tools/read_demo.py first / update / compare` | PASS (all three subcommands exited `0`) | **3 passed / 0 failed** |
| Python static lint | `.venv/bin/ruff check --no-cache src migrations tests tools/check_supply_chain.py` | PASS (`All checks passed!`) | **0 warnings / 0 errors** |
| Browser JS syntax | `node --check src/geofintrust/dashboard/assets/dashboard.js` | PASS | **PASS / 0 errors** |
| Whitespace & conflict hygiene | `git diff --check` | PASS (clean output) | **PASS / 0 errors** |

## Redacted evidence locations and test IDs

- Bundle: `data/reference/phase17_lab_candidate/` (`frozen_lab_manifest.json`, `artifact.json`, `bundle_provenance.json`).
- Implementation & tests: `src/geofintrust/inference/` (`models.py`, `loader.py`, `service.py`, `http_app.py`, `__init__.py`), `tests/test_phase17_local_inference.py`.
- Acceptance IDs verified: `T08` (corrupt artifacts, schema/policy mismatch, missing dependency, timeout, fail-closed unavailable & degraded states), `T06` (future-event invariance through `LocalInferenceService`), `T04` (known VPN network-only observation never fabricates physical travel).

## Security, data rights, safety and privacy review

- **Zero training/truth/ML runtime coupling:** Static AST and fresh-subprocess checks confirm importing `geofintrust.inference` loads zero evaluation truth, zero dataset release/training modules, zero `pickle`, zero `sqlalchemy`, zero `torch`, and zero `numpy`.
- **HTTP & tenant isolation:** Local inference HTTP middleware enforces HMAC-sealed `TenantExecutionContext` (`reader` role) BEFORE body validation (`401`/`403` precedes `422`), sets `Cache-Control: no-store` on all responses (including error responses), returns non-echoing `422` responses on schema/finite-float/secret-hygiene failures, rejects cross-tenant requests (`403`), disables `/docs` & `/redoc`, and returns HTTP `503` on fail-closed unavailable states.
- **Privacy & data rights:** Zero new external packages, zero database migrations, zero developer identities or local host paths, synthetic-only fixtures.

## Limitations, residual risks and rollback

1. **Synthetic lab scope only:** Serves the frozen synthetic-lab rule candidate (`BASE-RULE-TRAVEL-V1`, `synthetic_lab_only = True`). Neural serving (`NEURAL-CAUSAL-TCN-V1` or future post-Phase-32 Transformers) intentionally fails closed with `MISSING_DEPENDENCY` until a future phase promotes a verified neural manifest.
2. **In-memory streaming state:** `OnlineFeatureReplayState` inside `LocalInferenceService` is bounded per subject (`max_events_per_subject = 20_000`) and process-local; durable persistence and federated OIDC/Keycloak integration belong to Phases 18–20.
3. **Rule candidate trade-offs inherited from Phase 16:** `BASE-RULE-TRAVEL-V1` provides deterministic `~533 µs` full-receipt CPU inference (including per-event `feature_sha256` verification) and `100%` episode recall, while retaining its disclosed Phase 16 limitations (`34.1%–41.4%` event recall, `6.71%` `non_train_eval` `new_beneficiary_transfers` FCR).
4. **Rollback:** Zero migrations or runtime schema changes were introduced; reverting Phase 17 leaves Phase 00–16 untouched.

## Independent read-only technical review

- **Review type & date:** **Automated** strictly read-only technical review completed `2027-01-02 UTC` (zero files modified by the reviewer; does **not** constitute human or institutional sign-off).
- **Initial verdict & remediation cycle:** Initial adversarial review returned **`BLOCKED`** with two `HIGH` (`F-01`, `F-02`), four `MEDIUM` (`F-03`–`F-06`), and two `LOW` (`F-07`, `F-08`) findings. All eight findings were remediated in code, tests, and documentation, followed by post-remediation independent re-verification (`PASS WITH LIMITATIONS`) and full strict suite re-run:
  - **`F-01` (HIGH · Remediated):** Added canonical `PointInTimeFeatureVector.compute_feature_sha256()` and `verify_integrity()` in `src/geofintrust/features/models.py` and enforced them inside `score_feature_vector()`, failing closed with `CORRUPT_FEATURE_VECTOR` (HTTP `503`, `score_value = None`) on tampered values or spoofed digests.
  - **`F-02` (HIGH · Remediated):** Rejected non-finite JSON constants (`NaN`/`Infinity`) via `parse_constant` in `loader.py`, `allow_nan=False` in `canonical_inference_sha256()`, recursive finite-float checks on `selected_parameters`, `@model_validator` finite-float checks on `PointInTimeFeatureVector`, and a non-echoing `RequestValidationError` handler (HTTP `422`).
  - **`F-03` (MEDIUM · Remediated):** Enforced strict `score_semantics == "rule_severity"`, `calibrator is None`, and finite numeric `speed_threshold_mps` validation in `loader.py` (failing closed as `CORRUPT_MANIFEST` with zero uncaught exceptions).
  - **`F-04` (MEDIUM · Remediated):** Added ancestor-path symlink checks and replaced path-based TOCTOU calls with atomic `os.open(..., O_NOFOLLOW)`, `os.fstat()` regular-file/size checks, and bounded `os.read()` loops.
  - **`F-05` (MEDIUM · Remediated):** Added HTTP middleware enforcing `401`/`403` reader context before body parsing and setting `Cache-Control: no-store` on all responses; enforced strict regex `^[A-Za-z0-9][A-Za-z0-9_-]{1,63}$` on `degraded_reason` and moved `assert_no_secret_fields` into `@model_validator` (HTTP `422` without echoing values); documented HTTP `422` schema rejection vs Python `SCHEMA_MISMATCH`.
  - **`F-06` (MEDIUM · Remediated):** Threaded `_t_start` from `score_event_with_history()` and `score_event_online()` into `score_feature_vector()` so end-to-end extraction + scoring time enforces `inference_timeout_ms`.
  - **`F-07` (LOW · Remediated):** Guarded `score_event_online()` against mutating `_online_states` when unavailable; rejected empty event sequences and verified duplicate-replay receipt equality in `verify_offline_online_parity()`; documented `max_batch_size=20_000` for `dev_baseline`.
  - **`F-08` (LOW · Remediated):** Lazy-imported `tracemalloc` inside `benchmark_local_inference()` and decoupled `CONTEXT_HEADER` / `TenantContextAuthority` from `integrations.http_app` / top-level `storage` so fresh-subprocess `import geofintrust.inference` loads zero `torch`, `numpy`, `pickle`, or `sqlalchemy`; populated all verification and review tables in this report.
- **Explicitly NOT verified by the automated reviewer:** Live TCP `uvicorn` socket binding (HTTP tested via in-process ASGI); regeneration of Phase 16 confirmatory populations from scratch (Phase 16 digests verified against `MODEL_CARD_PHASE16.md` and `DeterministicTravelRuleBaseline.artifact_sha256()`); human owner or institutional sign-off.

## Follow-up engineering review · 2027-01-02 UTC

The original engineering and read-only review figures above describe the submitted implementation. The follow-up review covered the synthetic CPU worker, API and replay verifier under T04, T06 and T08.

- **Bundle substitution.** A synthetic replacement manifest with a different benchmark protocol and recomputed file and inventory digests reached ready status before the correction. Verification now pins the accepted Phase 16 manifest and the Phase 17 inventory outside the supplied folder. Replacing and resealing the bundle returns `PROVENANCE_MISMATCH`. The loader rejects unexpected names, bounds reads of special files, and handles deeply nested JSON as a load failure. The exporter requires an empty destination and creates each file exclusively.
- **Feature evidence.** A vector rehashed after moving its decision cutoff ahead of evidence availability previously received a score. Integrity checks now reject future evidence and contradictory physical-speed claims. Receipt validation checks the trigger against the operating point and prevents a triggered advisory from allowing the event. Direct tenant rejections omit foreign event references.
- **Worker behavior.** A diagnostic snapshot cannot mutate the serving scorer. The deadline includes digest generation and receipt validation for available and degraded paths. Rule explanation drift returns an explicit unavailable receipt and makes health unavailable. Streaming ingestion and resets use a lock. Parity runs use an independent replay map. Offline event batches enforce the cap before extraction.
- **HTTP boundary.** Reader verification precedes the 64 KiB streaming request bound. An oversized unauthenticated request returned 401 and an authorized oversized request returned 413. Both responses used no-store caching. Strict JSON decoding rejects duplicate keys, non-finite constants and excessive nesting.
- **Replay.** Generated both fixtures with the geography and release constructors from the Phase 17 parity test. Ran `verify_offline_online_parity` with an explicit 20,000-event batch cap for the larger fixture. The 1,295-event and 12,338-event runs passed every parity comparison with zero maximum score difference. Both left the serving histories empty. The frozen bundle and operating point are unchanged.
- **Repeat CPU profile.** Called `benchmark_local_inference` on each offline feature batch. The first compact measurement hit a reporting attribute typo after scoring. After correcting the measurement command, both runs completed.

| Synthetic fixture | Cold start (ms) | Events/s | p50 (µs) | p95 (µs) | p99 (µs) | Peak traced memory (MiB) |
|---|---:|---:|---:|---:|---:|---:|
| Compact | 1.226 | 1,880.74 | 527.21 | 576.81 | 605.92 | 0.0758 |
| Development | 1.300 | 1,901.60 | 520.53 | 570.32 | 598.69 | 0.4211 |

### Corrective verification and limits

- Ran the strict live synthetic PostGIS pytest command in the verification table on the corrected tree. **223 passed, 0 failed, 0 skipped**, including all nine Phase 17 tests. The initial focused regression run exposed the feature-cutoff defect and a missing import in the bundle test. With the import fixed, the replacement bundle reproduced the readiness defect. All three conditions are covered in the passing suite.
- Repeated the kit, privacy, supply-chain, offline case, Ruff, dashboard syntax and whitespace commands listed above. All passed after fixing an unused import, test import ordering and the HTTP dependency annotation. The first benchmark wrapper used an incorrect throughput field name and the corrected command produced the measurements above.
- HTTP checks ran in-process using synthetic execution contexts. The feature digest alone cannot authenticate a caller's history. Reader context and trusted construction of point-in-time vectors remain necessary. Streaming history remains process-local and capped per subject. Limits apply separately to artifact size, HTTP request bytes, batch length and per-event processing. The timeout suppresses late results and does not interrupt work already running.
- The engineering review covers T08 and synthetic replay. Owner review of ADR-25 remains pending. If a replacement bundle is refused, restore the approved bundle and matching verifier together and rerun T08 before admitting scores.

## Next permitted milestone and owner decision

- **STOP boundary reached:** Authorization covered Phase 17 only. Phase 18 has **not** been started, and no Git staging, committing, pushing, or publishing has been performed.
- **Owner decisions:**
  1. Review and accept [ADR-25](../decisions/DECISIONS.md#adr-25--phase-17-cpu-first-local-inference-worker-provenance-checked-frozen-lab-bundle-and-fail-closed-replay-parity-t08) and Phase 17 synthetic-lab closure (`T08` verified).
  2. Authorize Phase 18 (real Keycloak OIDC/JWKS identity integration and `T09`) in a separate instruction when ready.
