"""CPU-first local inference service, offline/online replay parity, and profiling (Phase 17 / T08).

SECURITY & BOUNDARY GUARANTEES:
- Keeps training and evaluation truth completely separate from local serving.
- Verifies bundle provenance, digests, feature schema, policy, geography version, and limits
  before serving any prediction.
- Corrupt artifacts, schema mismatches, missing dependencies, boundary violations, and
  timeouts NEVER silently yield a low-risk score (``score_value=None``,
  ``recommended_action='unavailable_fail_closed'``).
- Explicit ``degraded`` state (e.g., stale upstream feed watermark or explicit upstream quality
  degradation) emits ``score_value=None`` and ``recommended_action='review_advisory'`` with
  explicit ``DEGRADED_*`` reason codes rather than silent ``allow_advisory``.
"""

from __future__ import annotations

import re
import resource
import statistics
import time
from collections.abc import Callable, Sequence
from copy import copy, deepcopy
from datetime import UTC, datetime
from pathlib import Path
from threading import RLock

from geofintrust.benchmarks.baselines import DeterministicTravelRuleBaseline
from geofintrust.contracts.feature_boundary import (
    CrossTenantBoundaryError,
    ObservableRecord,
    TemporalLeakageError,
    TruthLeakageError,
)
from geofintrust.features.extractor import (
    OnlineFeatureReplayState,
    PointInTimeFeatureExtractor,
)
from geofintrust.features.models import FEATURE_SCHEMA_VERSION, PointInTimeFeatureVector
from geofintrust.inference.loader import (
    DEFAULT_FROZEN_BUNDLE_DIR,
    InferenceProvenanceError,
    LoadedInferenceArtifact,
    compute_observable_uncertainty,
    load_verified_inference_bundle,
    score_and_explain_rule_vector,
)
from geofintrust.inference.models import (
    DEFAULT_POLICY_VERSION,
    InferenceFailureCode,
    InferenceLimits,
    InferencePerformanceReport,
    InferencePredictionReceipt,
    InferenceRecommendedAction,
    InferenceServiceHealth,
    InferenceServiceStatus,
    InferenceUncertaintySummary,
    ReplayParityReport,
    canonical_inference_sha256,
)

DEGRADED_REASON_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{1,63}$")


def _utc_now() -> datetime:
    return datetime.now(UTC)


def _deterministic_receipt_digest(
    *,
    tenant_id: str,
    subject_ref: str | None,
    event_id: str,
    source: str,
    model_id: str | None,
    implementation_revision: str | None,
    manifest_sha256: str | None,
    artifact_sha256: str | None,
    policy_version: str,
    features_version: str,
    feature_sha256: str | None,
    decision_at: datetime,
    score_status: str,
    score_semantics: str,
    score_value: float | None,
    threshold: float | None,
    triggered: bool | None,
    recommended_action: str,
    uncertainty: InferenceUncertaintySummary | None,
    reason_codes: tuple[str, ...],
    failure_code: str | None,
) -> str:
    payload = {
        "tenant_id": tenant_id,
        "subject_ref": subject_ref,
        "event_id": event_id,
        "source": source,
        "model_id": model_id,
        "implementation_revision": implementation_revision,
        "manifest_sha256": manifest_sha256,
        "artifact_sha256": artifact_sha256,
        "policy_version": policy_version,
        "features_version": features_version,
        "feature_sha256": feature_sha256,
        "decision_at": decision_at.isoformat(),
        "score_status": score_status,
        "score_semantics": score_semantics,
        "score_value": score_value,
        "threshold": threshold,
        "triggered": triggered,
        "recommended_action": recommended_action,
        "uncertainty": uncertainty.model_dump(mode="json") if uncertainty is not None else None,
        "reason_codes": list(reason_codes),
        "failure_code": failure_code,
    }
    return canonical_inference_sha256(payload)


def _make_receipt_id(
    *,
    tenant_id: str,
    source: str,
    event_id: str,
    decision_at: datetime,
    deterministic_sha: str,
) -> str:
    short = canonical_inference_sha256(
        {
            "tenant_id": tenant_id,
            "source": source,
            "event_id": event_id,
            "decision_at": decision_at.isoformat(),
            "digest": deterministic_sha,
        }
    )[:16]
    return f"INF-{short.upper()}"


def _latency_percentiles_us(latencies: Sequence[float]) -> tuple[float, float, float]:
    if not latencies:
        return 0.0, 0.0, 0.0
    ordered = sorted(latencies)
    n = len(ordered)
    p50 = statistics.median(ordered)
    p95 = ordered[min(n - 1, int(0.95 * (n - 1)))]
    p99 = ordered[min(n - 1, int(0.99 * (n - 1)))]
    return round(p50, 2), round(p95, 2), round(p99, 2)


class LocalInferenceService:
    """CPU-only local inference worker serving a provenance-verified Phase 16 frozen candidate."""

    def __init__(
        self,
        bundle_dir: Path = DEFAULT_FROZEN_BUNDLE_DIR,
        *,
        limits: InferenceLimits | None = None,
        dependency_probe: Callable[[str], bool] | None = None,
        now_provider: Callable[[], datetime] = _utc_now,
        monotonic_provider: Callable[[], float] = time.perf_counter,
        fail_on_load_error: bool = False,
    ) -> None:
        self._bundle_dir = bundle_dir
        self._limits = limits or InferenceLimits()
        self._now = now_provider
        self._monotonic = monotonic_provider
        self._loaded: LoadedInferenceArtifact | None = None
        self._status: InferenceServiceStatus = "unavailable"
        self._load_failure_code: InferenceFailureCode | None = None
        self._load_failure_detail: str | None = None
        self._online_lock = RLock()
        self._online_states: dict[str, OnlineFeatureReplayState] = {}
        self._extractor = PointInTimeFeatureExtractor()

        t0 = self._monotonic()
        try:
            kwargs: dict[str, object] = {"limits": self._limits}
            if dependency_probe is not None:
                kwargs["dependency_probe"] = dependency_probe
            self._loaded = load_verified_inference_bundle(bundle_dir, **kwargs)  # type: ignore[arg-type]
            self._status = "ready"
        except InferenceProvenanceError as exc:
            self._status = "unavailable"
            self._load_failure_code = exc.failure_code
            self._load_failure_detail = f"Bundle verification failed ({exc.failure_code})"
            if fail_on_load_error:
                raise
        self._cold_start_ms = round(max(0.0, (self._monotonic() - t0) * 1_000.0), 3)

    @property
    def limits(self) -> InferenceLimits:
        return self._limits

    @property
    def cold_start_ms(self) -> float:
        return self._cold_start_ms

    @property
    def loaded_artifact(self) -> LoadedInferenceArtifact | None:
        # The baseline has mutable fitted parameters. Expose a diagnostic snapshot only.
        return deepcopy(self._loaded)

    def health(self) -> InferenceServiceHealth:
        """Return explicit service readiness, provenance digests, or failure state."""
        if self._loaded is None or self._status == "unavailable":
            return InferenceServiceHealth(
                status="unavailable",
                cold_start_ms=self._cold_start_ms,
                failure_code=self._load_failure_code or "NOT_LOADED",
                failure_detail=self._load_failure_detail or "Inference artifact not loaded",
            )
        m = self._loaded.manifest
        return InferenceServiceHealth(
            status=self._status,
            model_id=m.candidate_model_id,
            implementation_revision=m.implementation_revision,
            model_family=m.model_family,
            manifest_sha256=m.manifest_sha256,
            artifact_sha256=m.artifact_sha256,
            features_version=m.feature_schema_version,
            policy_version=m.policy_version,
            geography_dataset_version_id=m.geography_dataset_version_id,
            cold_start_ms=self._cold_start_ms,
        )

    def _unavailable_receipt(
        self,
        *,
        tenant_id: str,
        subject_ref: str | None,
        event_id: str,
        source: str,
        trace_id: str | None,
        features_version: str,
        feature_sha256: str | None,
        decision_at: datetime,
        t_start: float,
        failure_code: InferenceFailureCode,
        failure_detail: str,
        extra_reasons: Sequence[str] = (),
    ) -> InferencePredictionReceipt:
        predicted_at = self._now()
        latency_us = round(max(0.0, (self._monotonic() - t_start) * 1_000_000.0), 2)
        m = self._loaded.manifest if self._loaded is not None else None
        reasons = tuple(dict.fromkeys([f"INFERENCE_UNAVAILABLE_{failure_code}", *extra_reasons]))
        det_sha = _deterministic_receipt_digest(
            tenant_id=tenant_id,
            subject_ref=subject_ref,
            event_id=event_id,
            source=source,
            model_id=m.candidate_model_id if m is not None else None,
            implementation_revision=m.implementation_revision if m is not None else None,
            manifest_sha256=m.manifest_sha256 if m is not None else None,
            artifact_sha256=m.artifact_sha256 if m is not None else None,
            policy_version=m.policy_version if m is not None else DEFAULT_POLICY_VERSION,
            features_version=features_version,
            feature_sha256=feature_sha256,
            decision_at=decision_at,
            score_status="unavailable",
            score_semantics="none",
            score_value=None,
            threshold=None,
            triggered=None,
            recommended_action="unavailable_fail_closed",
            uncertainty=None,
            reason_codes=reasons,
            failure_code=failure_code,
        )
        return InferencePredictionReceipt(
            receipt_id=_make_receipt_id(
                tenant_id=tenant_id,
                source=source,
                event_id=event_id,
                decision_at=decision_at,
                deterministic_sha=det_sha,
            ),
            tenant_id=tenant_id,
            subject_ref=subject_ref,
            event_id=event_id,
            source=source,
            trace_id=trace_id,
            model_id=m.candidate_model_id if m is not None else None,
            implementation_revision=m.implementation_revision if m is not None else None,
            manifest_sha256=m.manifest_sha256 if m is not None else None,
            artifact_sha256=m.artifact_sha256 if m is not None else None,
            policy_version=m.policy_version if m is not None else DEFAULT_POLICY_VERSION,
            features_version=features_version,
            feature_sha256=feature_sha256,
            decision_at=decision_at,
            predicted_at=predicted_at,
            latency_us=latency_us,
            score_status="unavailable",
            score_semantics="none",
            score_value=None,
            threshold=None,
            triggered=None,
            recommended_action="unavailable_fail_closed",
            uncertainty=None,
            reason_codes=reasons,
            failure_code=failure_code,
            failure_detail=failure_detail[:512],
            deterministic_prediction_sha256=det_sha,
        )

    def _boundary_rejection(self, tenant_id: str, started: float) -> InferencePredictionReceipt:
        # A foreign record's identifiers must not appear on an authorized tenant's receipt.
        return self._unavailable_receipt(
            tenant_id=tenant_id,
            subject_ref=None,
            event_id="REJECTED",
            source="inference",
            trace_id=None,
            features_version=FEATURE_SCHEMA_VERSION,
            feature_sha256=None,
            decision_at=self._now(),
            t_start=started,
            failure_code="BOUNDARY_VIOLATION",
            failure_detail="Record outside authorized tenant scope",
        )

    def score_feature_vector(
        self,
        vec: PointInTimeFeatureVector,
        *,
        expected_tenant_id: str | None = None,
        trace_id: str | None = None,
        feed_degraded: bool = False,
        degraded_reason: str | None = None,
    ) -> InferencePredictionReceipt:
        """Score one point-in-time feature vector on CPU, failing closed on any defect."""
        return self._score_feature_vector(
            vec,
            expected_tenant_id=expected_tenant_id,
            trace_id=trace_id,
            feed_degraded=feed_degraded,
            degraded_reason=degraded_reason,
            t0=self._monotonic(),
        )

    def _score_feature_vector(
        self,
        vec: PointInTimeFeatureVector,
        *,
        expected_tenant_id: str | None,
        trace_id: str | None,
        feed_degraded: bool,
        degraded_reason: str | None,
        t0: float,
    ) -> InferencePredictionReceipt:
        # 1. Cross-tenant boundary check before touching model
        if expected_tenant_id is not None and vec.tenant_id != expected_tenant_id:
            return self._boundary_rejection(expected_tenant_id, t0)

        # 2. Service readiness / provenance verification gate (T08)
        if self._loaded is None or self._loaded.rule_scorer is None or self._status == "unavailable":
            return self._unavailable_receipt(
                tenant_id=vec.tenant_id,
                subject_ref=vec.subject_ref,
                event_id=vec.event_id,
                source=vec.source,
                trace_id=trace_id,
                features_version=vec.feature_schema_version,
                feature_sha256=vec.feature_sha256,
                decision_at=vec.decision_at,
                t_start=t0,
                failure_code=self._load_failure_code or "NOT_LOADED",
                failure_detail=self._load_failure_detail or "Verified inference artifact unavailable",
            )

        manifest = self._loaded.manifest

        # 3. Feature schema compatibility gate (T08)
        if vec.feature_schema_version != manifest.feature_schema_version:
            return self._unavailable_receipt(
                tenant_id=vec.tenant_id,
                subject_ref=vec.subject_ref,
                event_id=vec.event_id,
                source=vec.source,
                trace_id=trace_id,
                features_version=vec.feature_schema_version,
                feature_sha256=vec.feature_sha256,
                decision_at=vec.decision_at,
                t_start=t0,
                failure_code="SCHEMA_MISMATCH",
                failure_detail=(
                    f"Feature schema {vec.feature_schema_version!r} incompatible with frozen "
                    f"manifest {manifest.feature_schema_version!r}"
                ),
            )

        # 3b. Feature integrity & finite-float verification gate (T08, F-01 & F-02)
        try:
            vec.verify_integrity()
        except (TypeError, ValueError, OverflowError):
            return self._unavailable_receipt(
                tenant_id=vec.tenant_id,
                subject_ref=vec.subject_ref,
                event_id=vec.event_id,
                source=vec.source,
                trace_id=trace_id,
                features_version=vec.feature_schema_version,
                feature_sha256=None,
                decision_at=vec.decision_at,
                t_start=t0,
                failure_code="CORRUPT_FEATURE_VECTOR",
                failure_detail="Feature contract validation failed",
            )

        if degraded_reason is not None and (
            not isinstance(degraded_reason, str) or not DEGRADED_REASON_PATTERN.fullmatch(degraded_reason)
        ):
            return self._unavailable_receipt(
                tenant_id=vec.tenant_id,
                subject_ref=vec.subject_ref,
                event_id=vec.event_id,
                source=vec.source,
                trace_id=trace_id,
                features_version=vec.feature_schema_version,
                feature_sha256=vec.feature_sha256,
                decision_at=vec.decision_at,
                t_start=t0,
                failure_code="BOUNDARY_VIOLATION",
                failure_detail="Invalid degraded_reason format (controlled identifier required)",
            )

        try:
            receipt = self._score_validated_vector(
                vec, trace_id=trace_id, feed_degraded=feed_degraded, degraded_reason=degraded_reason
            )
        except (ArithmeticError, RuntimeError, ValueError):
            # A scorer/explanation disagreement invalidates readiness until a verified reload.
            self._status = "unavailable"
            self._load_failure_code = "CORRUPT_ARTIFACT"
            self._load_failure_detail = "Rule scoring or explanation parity check failed"
            return self._unavailable_receipt(
                tenant_id=vec.tenant_id,
                subject_ref=vec.subject_ref,
                event_id=vec.event_id,
                source=vec.source,
                trace_id=trace_id,
                features_version=vec.feature_schema_version,
                feature_sha256=vec.feature_sha256,
                decision_at=vec.decision_at,
                t_start=t0,
                failure_code="CORRUPT_ARTIFACT",
                failure_detail=self._load_failure_detail,
            )
        # Include explanation, receipt hashing and contract validation in the deadline.
        elapsed_ms = (self._monotonic() - t0) * 1_000.0
        if not 0.0 <= elapsed_ms <= self._limits.inference_timeout_ms:
            return self._unavailable_receipt(
                tenant_id=vec.tenant_id,
                subject_ref=vec.subject_ref,
                event_id=vec.event_id,
                source=vec.source,
                trace_id=trace_id,
                features_version=vec.feature_schema_version,
                feature_sha256=vec.feature_sha256,
                decision_at=vec.decision_at,
                t_start=t0,
                failure_code="INFERENCE_TIMEOUT",
                failure_detail=(
                    f"Inference exceeded timeout budget ({elapsed_ms:.2f}ms > "
                    f"{self._limits.inference_timeout_ms:.2f}ms)"
                ),
            )

        return receipt.model_copy(update={"latency_us": round(elapsed_ms * 1_000.0, 2)})

    def _score_validated_vector(
        self,
        vec: PointInTimeFeatureVector,
        *,
        trace_id: str | None,
        feed_degraded: bool,
        degraded_reason: str | None,
    ) -> InferencePredictionReceipt:
        assert self._loaded is not None and self._loaded.rule_scorer is not None
        manifest = self._loaded.manifest
        scorer = self._loaded.rule_scorer
        # 4. Observable uncertainty & explicit degraded state check
        uncertainty = compute_observable_uncertainty(vec)
        if feed_degraded or self._status == "degraded":
            deg_code = (
                f"DEGRADED_{degraded_reason.upper()}"
                if degraded_reason
                else "DEGRADED_UPSTREAM_FEED_COMPLETENESS"
            )
            deg_reasons = tuple(
                dict.fromkeys(
                    [
                        deg_code,
                        *(
                            ["LOCATION_NETWORK_ONLY_NO_PHYSICAL_CLAIM"]
                            if uncertainty.network_only_location
                            else []
                        ),
                        *(["COLD_START_LOW_HISTORY"] if uncertainty.is_cold_start else []),
                    ]
                )
            )
            elevated_unc = uncertainty.model_copy(
                update={
                    "uncertainty_score": round(min(1.0, max(uncertainty.uncertainty_score, 0.75)), 6),
                    "data_quality_notes": (*uncertainty.data_quality_notes, deg_code.lower()),
                }
            )
            predicted_at = self._now()
            det_sha = _deterministic_receipt_digest(
                tenant_id=vec.tenant_id,
                subject_ref=vec.subject_ref,
                event_id=vec.event_id,
                source=vec.source,
                model_id=manifest.candidate_model_id,
                implementation_revision=manifest.implementation_revision,
                manifest_sha256=manifest.manifest_sha256,
                artifact_sha256=manifest.artifact_sha256,
                policy_version=manifest.policy_version,
                features_version=vec.feature_schema_version,
                feature_sha256=vec.feature_sha256,
                decision_at=vec.decision_at,
                score_status="degraded",
                score_semantics=manifest.score_semantics,
                score_value=None,
                threshold=manifest.selected_threshold,
                triggered=None,
                recommended_action="review_advisory",
                uncertainty=elevated_unc,
                reason_codes=deg_reasons,
                failure_code=None,
            )
            return InferencePredictionReceipt(
                receipt_id=_make_receipt_id(
                    tenant_id=vec.tenant_id,
                    source=vec.source,
                    event_id=vec.event_id,
                    decision_at=vec.decision_at,
                    deterministic_sha=det_sha,
                ),
                tenant_id=vec.tenant_id,
                subject_ref=vec.subject_ref,
                event_id=vec.event_id,
                source=vec.source,
                trace_id=trace_id,
                model_id=manifest.candidate_model_id,
                implementation_revision=manifest.implementation_revision,
                manifest_sha256=manifest.manifest_sha256,
                artifact_sha256=manifest.artifact_sha256,
                policy_version=manifest.policy_version,
                features_version=vec.feature_schema_version,
                feature_sha256=vec.feature_sha256,
                decision_at=vec.decision_at,
                predicted_at=predicted_at,
                latency_us=0.0,
                score_status="degraded",
                score_semantics=manifest.score_semantics,
                score_value=None,
                threshold=manifest.selected_threshold,
                triggered=None,
                recommended_action="review_advisory",
                uncertainty=elevated_unc,
                reason_codes=deg_reasons,
                failure_code=None,
                failure_detail=None,
                deterministic_prediction_sha256=det_sha,
            )

        # 5. Deterministic verified rule scoring & explanation
        score, reasons = score_and_explain_rule_vector(scorer, vec)
        threshold = manifest.selected_threshold
        triggered = score >= threshold
        action: InferenceRecommendedAction
        if triggered and score >= 0.75:
            action = "review_advisory"
        elif triggered:
            action = "step_up_advisory"
        else:
            action = "allow_advisory"

        predicted_at = self._now()
        det_sha = _deterministic_receipt_digest(
            tenant_id=vec.tenant_id,
            subject_ref=vec.subject_ref,
            event_id=vec.event_id,
            source=vec.source,
            model_id=manifest.candidate_model_id,
            implementation_revision=manifest.implementation_revision,
            manifest_sha256=manifest.manifest_sha256,
            artifact_sha256=manifest.artifact_sha256,
            policy_version=manifest.policy_version,
            features_version=vec.feature_schema_version,
            feature_sha256=vec.feature_sha256,
            decision_at=vec.decision_at,
            score_status="available",
            score_semantics=manifest.score_semantics,
            score_value=score,
            threshold=threshold,
            triggered=triggered,
            recommended_action=action,
            uncertainty=uncertainty,
            reason_codes=reasons,
            failure_code=None,
        )
        return InferencePredictionReceipt(
            receipt_id=_make_receipt_id(
                tenant_id=vec.tenant_id,
                source=vec.source,
                event_id=vec.event_id,
                decision_at=vec.decision_at,
                deterministic_sha=det_sha,
            ),
            tenant_id=vec.tenant_id,
            subject_ref=vec.subject_ref,
            event_id=vec.event_id,
            source=vec.source,
            trace_id=trace_id,
            model_id=manifest.candidate_model_id,
            implementation_revision=manifest.implementation_revision,
            manifest_sha256=manifest.manifest_sha256,
            artifact_sha256=manifest.artifact_sha256,
            policy_version=manifest.policy_version,
            features_version=vec.feature_schema_version,
            feature_sha256=vec.feature_sha256,
            decision_at=vec.decision_at,
            predicted_at=predicted_at,
            latency_us=0.0,
            score_status="available",
            score_semantics=manifest.score_semantics,
            score_value=score,
            threshold=threshold,
            triggered=triggered,
            recommended_action=action,
            uncertainty=uncertainty,
            reason_codes=reasons,
            failure_code=None,
            failure_detail=None,
            deterministic_prediction_sha256=det_sha,
        )

    def score_feature_batch(
        self,
        vectors: Sequence[PointInTimeFeatureVector],
        *,
        expected_tenant_id: str | None = None,
        feed_degraded: bool = False,
    ) -> tuple[InferencePredictionReceipt, ...]:
        """Score a bounded batch of feature vectors, failing closed if batch limit is exceeded."""
        if len(vectors) > self._limits.max_batch_size:
            raise InferenceProvenanceError(
                "LIMIT_EXCEEDED",
                f"Batch size {len(vectors)} exceeds max_batch_size={self._limits.max_batch_size}",
            )
        return tuple(
            self.score_feature_vector(
                v, expected_tenant_id=expected_tenant_id, feed_degraded=feed_degraded
            )
            for v in vectors
        )

    def score_event_with_history(
        self,
        target_event: ObservableRecord,
        history_events: Sequence[ObservableRecord],
        *,
        tenant_id: str,
        decision_at: datetime | None = None,
        feed_degraded: bool = False,
        degraded_reason: str | None = None,
    ) -> InferencePredictionReceipt:
        """Extract point-in-time features for one observable event and score fail-closed."""
        t0 = self._monotonic()
        eff_decision = decision_at if decision_at is not None else target_event.available_at
        if target_event.tenant_id != tenant_id:
            return self._boundary_rejection(tenant_id, t0)
        if len(history_events) > self._limits.max_history_events:
            return self._unavailable_receipt(
                tenant_id=tenant_id,
                subject_ref=getattr(target_event, "subject_ref", None),
                event_id=target_event.event_id,
                source=target_event.source,
                trace_id=getattr(target_event, "trace_id", None),
                features_version=FEATURE_SCHEMA_VERSION,
                feature_sha256=None,
                decision_at=eff_decision,
                t_start=t0,
                failure_code="LIMIT_EXCEEDED",
                failure_detail=(
                    f"History length {len(history_events)} exceeds "
                    f"max_history_events={self._limits.max_history_events}"
                ),
            )
        try:
            vec = self._extractor.extract_for_event(
                target_event,
                history_events,
                tenant_id=tenant_id,
                decision_at=eff_decision,
            )
        except (CrossTenantBoundaryError, TemporalLeakageError, TruthLeakageError):
            return self._unavailable_receipt(
                tenant_id=tenant_id,
                subject_ref=None,
                event_id=target_event.event_id,
                source=target_event.source,
                trace_id=None,
                features_version=FEATURE_SCHEMA_VERSION,
                feature_sha256=None,
                decision_at=eff_decision,
                t_start=t0,
                failure_code="BOUNDARY_VIOLATION",
                failure_detail="Event failed history or boundary checks",
            )
        except ValueError as exc:
            code: InferenceFailureCode = (
                "CONFLICTING_REPLAY" if "Conflicting event replay" in str(exc) else "BOUNDARY_VIOLATION"
            )
            return self._unavailable_receipt(
                tenant_id=tenant_id,
                subject_ref=getattr(target_event, "subject_ref", None),
                event_id=target_event.event_id,
                source=target_event.source,
                trace_id=getattr(target_event, "trace_id", None),
                features_version=FEATURE_SCHEMA_VERSION,
                feature_sha256=None,
                decision_at=eff_decision,
                t_start=t0,
                failure_code=code,
                failure_detail="Event failed history or boundary checks",
            )
        return self._score_feature_vector(
            vec,
            expected_tenant_id=tenant_id,
            trace_id=getattr(target_event, "trace_id", None),
            feed_degraded=feed_degraded,
            degraded_reason=degraded_reason,
            t0=t0,
        )

    def reset_online_state(self, tenant_id: str | None = None) -> None:
        """Clear streaming online replay state for one tenant or all tenants."""
        with self._online_lock:
            if tenant_id is None:
                self._online_states.clear()
            else:
                self._online_states.pop(tenant_id, None)

    def score_event_online(
        self,
        event: ObservableRecord,
        *,
        tenant_id: str,
        feed_degraded: bool = False,
        degraded_reason: str | None = None,
    ) -> InferencePredictionReceipt:
        """Ingest one observable event into streaming ``OnlineFeatureReplayState`` and score it."""
        t0 = self._monotonic()
        if event.tenant_id != tenant_id:
            return self._boundary_rejection(tenant_id, t0)
        # Do not mutate per-tenant online replay state while the worker itself is unavailable
        if self._loaded is None or self._loaded.rule_scorer is None or self._status == "unavailable":
            return self._unavailable_receipt(
                tenant_id=tenant_id,
                subject_ref=getattr(event, "subject_ref", None),
                event_id=event.event_id,
                source=event.source,
                trace_id=getattr(event, "trace_id", None),
                features_version=FEATURE_SCHEMA_VERSION,
                feature_sha256=None,
                decision_at=event.available_at,
                t_start=t0,
                failure_code=self._load_failure_code or "NOT_LOADED",
                failure_detail=self._load_failure_detail or "Verified inference artifact unavailable",
            )
        try:
            with self._online_lock:
                state = self._online_states.get(tenant_id)
                if state is None:
                    state = OnlineFeatureReplayState(
                        tenant_id=tenant_id,
                        max_events_per_subject=self._limits.max_history_events,
                    )
                vec = state.ingest_and_extract(event)
                self._online_states[tenant_id] = state
        except (CrossTenantBoundaryError, TemporalLeakageError, TruthLeakageError):
            return self._unavailable_receipt(
                tenant_id=tenant_id,
                subject_ref=None,
                event_id=event.event_id,
                source=event.source,
                trace_id=None,
                features_version=FEATURE_SCHEMA_VERSION,
                feature_sha256=None,
                decision_at=event.available_at,
                t_start=t0,
                failure_code="BOUNDARY_VIOLATION",
                failure_detail="Event failed history or boundary checks",
            )
        except ValueError as exc:
            msg = str(exc)
            code: InferenceFailureCode = (
                "CONFLICTING_REPLAY"
                if "Conflicting event replay" in msg
                else ("LIMIT_EXCEEDED" if "History capacity" in msg else "BOUNDARY_VIOLATION")
            )
            return self._unavailable_receipt(
                tenant_id=tenant_id,
                subject_ref=getattr(event, "subject_ref", None),
                event_id=event.event_id,
                source=event.source,
                trace_id=getattr(event, "trace_id", None),
                features_version=FEATURE_SCHEMA_VERSION,
                feature_sha256=None,
                decision_at=event.available_at,
                t_start=t0,
                failure_code=code,
                failure_detail="Event failed replay or capacity checks",
            )
        return self._score_feature_vector(
            vec,
            expected_tenant_id=tenant_id,
            trace_id=getattr(event, "trace_id", None),
            feed_degraded=feed_degraded,
            degraded_reason=degraded_reason,
            t0=t0,
        )

    def score_events_offline(
        self,
        events: Sequence[ObservableRecord],
        *,
        tenant_id: str,
    ) -> tuple[InferencePredictionReceipt, ...]:
        """Extract offline point-in-time features in batch and score them with the frozen candidate."""
        if len(events) > self._limits.max_batch_size:
            raise InferenceProvenanceError("LIMIT_EXCEEDED", "Offline input exceeds batch capacity")
        vecs = self._extractor.extract_offline_batch(events, tenant_id=tenant_id)
        return self.score_feature_batch(vecs, expected_tenant_id=tenant_id)


def verify_offline_online_parity(
    service: LocalInferenceService,
    events: Sequence[ObservableRecord],
    *,
    tenant_id: str,
) -> ReplayParityReport:
    """Compare offline Phase 12/16 scoring, offline batch service scoring, and online streaming replay."""
    if not events:
        raise ValueError("verify_offline_online_parity requires at least one observable event")
    loaded = service.loaded_artifact
    if loaded is None or loaded.rule_scorer is None or service.health().status == "unavailable":
        raise InferenceProvenanceError("NOT_LOADED", "Cannot verify parity on an unavailable service")

    manifest = loaded.manifest
    baseline = DeterministicTravelRuleBaseline(
        speed_threshold_mps=float(manifest.selected_parameters["speed_threshold_mps"])
    )
    baseline.threshold = manifest.selected_threshold

    # 1. Offline batch feature extraction + canonical baseline + offline batch inference receipts
    extractor = PointInTimeFeatureExtractor()
    offline_vecs = extractor.extract_offline_batch(events, tenant_id=tenant_id)
    baseline_scores = baseline.score_batch(offline_vecs)
    offline_receipts = service.score_feature_batch(offline_vecs, expected_tenant_id=tenant_id)

    # 2. Online streaming replay in exact availability/causal arrival order
    ordered_events = sorted(
        events,
        key=lambda ev: (ev.available_at, ev.occurred_at, ev.received_at, ev.source, ev.event_id),
    )
    # Verification must never reset or populate the caller's live replay history.
    replay = copy(service)
    replay._online_states = {}
    replay._online_lock = RLock()
    online_by_key: dict[tuple[str, str], InferencePredictionReceipt] = {}
    replay_mismatch = False
    for ev in ordered_events:
        rec = replay.score_event_online(ev, tenant_id=tenant_id)
        key = (ev.source, ev.event_id)
        prev = online_by_key.get(key)
        if prev is not None and prev.deterministic_prediction_sha256 != rec.deterministic_prediction_sha256:
            replay_mismatch = True
        online_by_key[key] = rec

    exact_feat = 0
    exact_trig = 0
    exact_reason = 0
    exact_pred = 0
    max_diff = 0.0

    for vec, b_score, off_rec in zip(offline_vecs, baseline_scores, offline_receipts, strict=True):
        on_rec = online_by_key[(vec.source, vec.event_id)]
        if off_rec.score_status != "available" or on_rec.score_status != "available":
            max_diff = float("inf")
            continue
        assert off_rec.score_value is not None and on_rec.score_value is not None
        d_off_base = abs(off_rec.score_value - b_score)
        d_off_on = abs(off_rec.score_value - on_rec.score_value)
        max_diff = max(max_diff, d_off_base, d_off_on)
        if off_rec.feature_sha256 == on_rec.feature_sha256 == vec.feature_sha256:
            exact_feat += 1
        if off_rec.triggered == on_rec.triggered == (b_score >= manifest.selected_threshold):
            exact_trig += 1
        if off_rec.reason_codes == on_rec.reason_codes:
            exact_reason += 1
        if off_rec.deterministic_prediction_sha256 == on_rec.deterministic_prediction_sha256:
            exact_pred += 1

    total = len(offline_vecs)
    tol = service.limits.parity_abs_tolerance
    passed = (
        not replay_mismatch
        and max_diff <= tol
        and exact_feat == total
        and exact_trig == total
        and exact_reason == total
        and exact_pred == total
    )
    return ReplayParityReport(
        model_id=manifest.candidate_model_id,
        manifest_sha256=manifest.manifest_sha256,
        artifact_sha256=manifest.artifact_sha256,
        features_version=manifest.feature_schema_version,
        total_events=total,
        exact_feature_digest_matches=exact_feat,
        exact_trigger_matches=exact_trig,
        exact_reason_code_matches=exact_reason,
        exact_prediction_digest_matches=exact_pred,
        max_abs_score_diff=round(max_diff, 9) if max_diff != float("inf") else 1.0,
        tolerance=tol,
        parity_passed=passed,
    )


def benchmark_local_inference(
    vectors: Sequence[PointInTimeFeatureVector],
    *,
    bundle_dir: Path = DEFAULT_FROZEN_BUNDLE_DIR,
    limits: InferenceLimits | None = None,
) -> InferencePerformanceReport:
    """Measure CPU-only cold start, throughput, peak traced memory, RSS, and p50/p95/p99 latency."""
    if not vectors:
        raise ValueError("benchmark_local_inference requires at least one feature vector")

    import tracemalloc

    already_tracing = tracemalloc.is_tracing()
    if not already_tracing:
        tracemalloc.start()
    try:
        service = LocalInferenceService(bundle_dir, limits=limits, fail_on_load_error=True)
        loaded = service.loaded_artifact
        assert loaded is not None
        manifest = loaded.manifest

        latencies_us: list[float] = []
        t_batch_start = time.perf_counter()
        for vec in vectors:
            t0 = time.perf_counter()
            rec = service.score_feature_vector(vec)
            latencies_us.append((time.perf_counter() - t0) * 1_000_000.0)
            if rec.score_status != "available":
                raise RuntimeError(f"Benchmark encountered non-available status: {rec.failure_code}")
        total_wall_s = max(time.perf_counter() - t_batch_start, 1e-9)
        _, peak_bytes = tracemalloc.get_traced_memory()
    finally:
        if not already_tracing:
            tracemalloc.stop()

    rss_kb = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    p50, p95, p99 = _latency_percentiles_us(latencies_us)
    return InferencePerformanceReport(
        model_id=manifest.candidate_model_id,
        manifest_sha256=manifest.manifest_sha256,
        events_scored=len(vectors),
        cold_start_ms=service.cold_start_ms,
        total_score_wall_ms=round(total_wall_s * 1_000.0, 3),
        throughput_events_per_sec=round(len(vectors) / total_wall_s, 2),
        latency_p50_us=p50,
        latency_p95_us=p95,
        latency_p99_us=p99,
        peak_traced_memory_mib=round(peak_bytes / (1024.0 * 1024.0), 4),
        process_peak_rss_mib=round(rss_kb / 1024.0, 2),
    )


__all__ = [
    "LocalInferenceService",
    "benchmark_local_inference",
    "verify_offline_online_parity",
]
