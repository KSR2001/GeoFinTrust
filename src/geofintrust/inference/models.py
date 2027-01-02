"""Observable-only Phase 17 local inference contracts (Acceptance Test T08).

SECURITY & BOUNDARY GUARANTEES:
- Strictly observable-only: zero evaluation truth, zero training code, zero PyTorch/pickle.
- Fail-closed score semantics aligned with ``DecisionRecord``:
  * ``available``: finite ``score_value`` in ``[0.0, 1.0]``, explicit ``uncertainty`` summary.
  * ``degraded``: ``score_value`` is ``None`` (never coerced to ``0.0``), ``uncertainty`` is
    populated, ``recommended_action`` routes to ``review_advisory`` (never ``allow_advisory``).
  * ``unavailable``: ``score_value``, ``triggered``, and ``uncertainty`` are ``None``,
    ``recommended_action`` is ``unavailable_fail_closed``, and ``failure_code`` is mandatory.
"""

from __future__ import annotations

import hashlib
import json
import math
from typing import Annotated, Any, Literal

from pydantic import BeforeValidator, Field, model_validator

from geofintrust.benchmarks.protocol import Sha256Hex
from geofintrust.contracts.common import (
    SCHEMA_VERSION_V1,
    ContractModel,
    EvidenceId,
    ImmutableStrTuple,
    OpaqueRef,
    PolicyRevision,
    SourceId,
    TenantId,
    UtcInstant,
    assert_no_secret_fields,
)
from geofintrust.contracts.governance import DecisionRecord
from geofintrust.features.models import (
    FEATURE_SCHEMA_VERSION,
    LocationSourceKind,
    ProxySignalCode,
)

INFERENCE_CONTRACT_VERSION = "inf-1.0"
PHASE16_BENCHMARK_PROTOCOL_ID = "GFT-BENCH-P16-V1"
DEFAULT_GEOGRAPHY_DATASET_VERSION = "GEO-NRW-MS-DO@2026.12.30-r1"
DEFAULT_POLICY_VERSION = "DEMO-PAY@1"

InferenceScoreSemantics = Literal[
    "rule_severity",
    "unsupervised_anomaly",
    "uncalibrated_probability",
    "calibrated_probability",
]

InferenceScoreStatus = Literal["available", "degraded", "unavailable"]
InferenceServiceStatus = Literal["ready", "degraded", "unavailable"]
InferenceRecommendedAction = Literal[
    "allow_advisory",
    "step_up_advisory",
    "review_advisory",
    "unavailable_fail_closed",
]
InferenceFailureCode = Literal[
    "CORRUPT_MANIFEST",
    "CORRUPT_ARTIFACT",
    "CORRUPT_FEATURE_VECTOR",
    "PROVENANCE_MISMATCH",
    "SYMLINK_REJECTED",
    "UNEXPECTED_BUNDLE_FILE",
    "ARTIFACT_SIZE_LIMIT_EXCEEDED",
    "SCHEMA_MISMATCH",
    "POLICY_MISMATCH",
    "GEOGRAPHY_VERSION_MISMATCH",
    "MISSING_DEPENDENCY",
    "INFERENCE_TIMEOUT",
    "LIMIT_EXCEEDED",
    "BOUNDARY_VIOLATION",
    "CONFLICTING_REPLAY",
    "NOT_LOADED",
    "NON_SYNTHETIC_REJECTED",
]


def _to_str_tuple(value: object) -> tuple[str, ...]:
    if isinstance(value, tuple):
        return value
    if isinstance(value, list):
        return tuple(value)
    return value  # type: ignore[return-value]


def canonical_inference_sha256(obj: object) -> str:
    """Compute canonical SHA-256 over deterministic strict RFC-8259 JSON representation."""
    encoded = json.dumps(
        obj, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _assert_all_finite_json(value: object) -> None:
    if isinstance(value, float):
        if not math.isfinite(value):
            raise ValueError(f"Non-finite float rejected in inference contract: {value!r}")
    elif isinstance(value, dict):
        for v in value.values():
            _assert_all_finite_json(v)
    elif isinstance(value, (list, tuple)):
        for v in value:
            _assert_all_finite_json(v)


class InferenceLimits(ContractModel):
    """Explicit resource, provenance, and schema bounds for local CPU inference."""

    max_artifact_bytes: int = Field(default=1_048_576, ge=256, le=33_554_432)
    max_history_events: int = Field(default=20_000, ge=1, le=200_000)
    max_batch_size: int = Field(default=5_000, ge=1, le=50_000)
    inference_timeout_ms: float = Field(default=500.0, gt=0.0, le=60_000.0)
    parity_abs_tolerance: float = Field(default=1e-6, ge=0.0, le=1e-3)
    expected_feature_schema_version: str = Field(default=FEATURE_SCHEMA_VERSION, min_length=3, max_length=32)
    expected_policy_version: PolicyRevision = DEFAULT_POLICY_VERSION
    expected_geography_dataset_version_id: str = Field(
        default=DEFAULT_GEOGRAPHY_DATASET_VERSION, min_length=3, max_length=64
    )
    require_synthetic_lab_only: bool = True


class BundleFileEntry(ContractModel):
    """Expected file record in a provenance-checked local inference artifact bundle."""

    filename: str = Field(min_length=3, max_length=128)
    size_bytes: int = Field(ge=1)
    sha256: Sha256Hex

    @model_validator(mode="after")
    def _check_single_segment(self) -> BundleFileEntry:
        if "/" in self.filename or "\\" in self.filename or self.filename in (".", ".."):
            raise ValueError("Bundle filenames must be single-segment relative names")
        return self


class InferenceBundleProvenance(ContractModel):
    """Pinned provenance manifest for a frozen Phase 16 -> Phase 17 local lab bundle."""

    provenance_format: Literal["geofintrust-inference-bundle-v1"] = "geofintrust-inference-bundle-v1"
    synthetic_lab_only: Literal[True] = True
    benchmark_protocol_id: str = Field(default=PHASE16_BENCHMARK_PROTOCOL_ID, min_length=3, max_length=64)
    candidate_model_id: str = Field(min_length=3, max_length=64)
    implementation_revision: str = Field(min_length=1, max_length=32)
    manifest_file: str = Field(default="frozen_lab_manifest.json", min_length=3, max_length=128)
    artifact_file: str = Field(default="artifact.json", min_length=3, max_length=128)
    expected_manifest_sha256: Sha256Hex
    expected_artifact_sha256: Sha256Hex
    files: Annotated[tuple[BundleFileEntry, ...], BeforeValidator(_to_str_tuple)] = Field(
        min_length=2, max_length=8
    )
    provenance_sha256: Sha256Hex

    @model_validator(mode="after")
    def _check_hygiene(self) -> InferenceBundleProvenance:
        names = [f.filename for f in self.files]
        if len(set(names)) != len(names):
            raise ValueError("Duplicate filenames in provenance bundle")
        if self.manifest_file not in names or self.artifact_file not in names:
            raise ValueError("Provenance files must include manifest_file and artifact_file")
        assert_no_secret_fields(self.model_dump(mode="json"))
        return self

    def verify_integrity(self) -> None:
        payload = self.model_dump(mode="json", exclude={"provenance_sha256"})
        if canonical_inference_sha256(payload) != self.provenance_sha256:
            raise ValueError("InferenceBundleProvenance SHA-256 verification failed")


class DeterministicRuleArtifact(ContractModel):
    """Pure-JSON non-pickle parameter artifact for ``BASE-RULE-TRAVEL-V1``."""

    artifact_format: Literal["deterministic-rule-v12.1"] = "deterministic-rule-v12.1"
    synthetic_lab_only: Literal[True] = True
    model_id: str = Field(min_length=3, max_length=64)
    revision: str = Field(min_length=1, max_length=32)
    feature_schema_version: Literal["feat-1.0"] = "feat-1.0"
    speed_threshold_mps: float = Field(gt=0.0, le=1_000.0)
    threshold: float = Field(ge=0.0, le=1.000001)
    artifact_sha256: Sha256Hex

    @model_validator(mode="after")
    def _check_finite(self) -> DeterministicRuleArtifact:
        if not (math.isfinite(self.speed_threshold_mps) and math.isfinite(self.threshold)):
            raise ValueError("Rule parameters must be finite")
        assert_no_secret_fields(self.model_dump(mode="json"))
        return self

    def verify_integrity(self) -> None:
        canonical = {
            "model_id": self.model_id,
            "revision": self.revision,
            "speed_threshold_mps": self.speed_threshold_mps,
            "threshold": self.threshold,
        }
        if canonical_inference_sha256(canonical) != self.artifact_sha256:
            raise ValueError("DeterministicRuleArtifact SHA-256 verification failed")


class VerifiedPlattCalibrator(ContractModel):
    """Zero-NumPy/zero-PyTorch integrity verifier for a frozen Platt calibrator JSON payload."""

    calibrator_format: Literal["geofintrust-platt-calibrator-v1"] = "geofintrust-platt-calibrator-v1"
    source_model_id: str = Field(min_length=3, max_length=64)
    calibrated_model_id: str = Field(min_length=3, max_length=64)
    slope: float
    intercept: float
    logit_eps: float = Field(default=1e-6, gt=0.0, lt=0.1)
    l2_strength: float = Field(default=1e-2, ge=0.0)
    calibration_n: int = Field(ge=1)
    calibration_positives: int = Field(ge=0)
    artifact_sha256: Sha256Hex

    @model_validator(mode="after")
    def _check_finite(self) -> VerifiedPlattCalibrator:
        if not (math.isfinite(self.slope) and math.isfinite(self.intercept)):
            raise ValueError("Platt calibrator parameters must be finite")
        return self

    def verify_integrity(self) -> None:
        payload = self.model_dump(mode="json", exclude={"artifact_sha256"})
        if canonical_inference_sha256(payload) != self.artifact_sha256:
            raise ValueError("VerifiedPlattCalibrator SHA-256 verification failed")


class VerifiedLabCandidateManifest(ContractModel):
    """Zero-PyTorch/zero-NumPy verifier for the ``geofintrust-lab-freeze-v1`` manifest JSON."""

    manifest_format: Literal["geofintrust-lab-freeze-v1"] = "geofintrust-lab-freeze-v1"
    synthetic_lab_only: Literal[True] = True
    candidate_model_id: str = Field(min_length=3, max_length=64)
    implementation_revision: str = Field(min_length=1, max_length=32)
    model_family: str = Field(min_length=3, max_length=64)
    feature_schema_version: str = Field(min_length=3, max_length=32)
    sequence_schema_version: str | None = None
    artifact_format: str = Field(min_length=3, max_length=64)
    artifact_sha256: Sha256Hex
    preprocessing_version: str = Field(min_length=3, max_length=128)
    selected_parameters: dict[str, Any]
    selected_threshold: float = Field(ge=0.0, le=1.000001)
    score_semantics: InferenceScoreSemantics
    calibrator: VerifiedPlattCalibrator | None = None
    policy_version: str = Field(default=DEFAULT_POLICY_VERSION, min_length=3, max_length=64)
    benchmark_protocol_id: str = Field(default=PHASE16_BENCHMARK_PROTOCOL_ID, min_length=3, max_length=64)
    geography_dataset_version_id: str = Field(min_length=3, max_length=64)
    confirmatory_dataset_ids: Annotated[tuple[str, ...], BeforeValidator(_to_str_tuple)]
    manifest_sha256: Sha256Hex

    @model_validator(mode="after")
    def _check_hygiene(self) -> VerifiedLabCandidateManifest:
        if not math.isfinite(self.selected_threshold):
            raise ValueError("selected_threshold must be finite")
        _assert_all_finite_json(self.selected_parameters)
        self._check_calibrator()
        assert_no_secret_fields(self.model_dump(mode="json"))
        return self

    def _check_calibrator(self) -> None:
        if self.score_semantics == "calibrated_probability":
            if self.calibrator is None or self.calibrator.source_model_id != self.candidate_model_id:
                raise ValueError("Calibrated probability requires a matching candidate calibrator")
            self.calibrator.verify_integrity()
        elif self.calibrator is not None:
            raise ValueError("Calibrator requires calibrated probability semantics")

    def verify_integrity(self) -> None:
        self._check_calibrator()
        payload = self.model_dump(mode="json", exclude={"manifest_sha256"})
        if canonical_inference_sha256(payload) != self.manifest_sha256:
            raise ValueError("VerifiedLabCandidateManifest SHA-256 verification failed")


class ProvenanceVerificationResult(ContractModel):
    """Audit result of loading and verifying a local inference bundle."""

    verified: bool
    bundle_name: str = Field(min_length=1, max_length=128)
    candidate_model_id: str | None = None
    implementation_revision: str | None = None
    model_family: str | None = None
    feature_schema_version: str | None = None
    policy_version: str | None = None
    geography_dataset_version_id: str | None = None
    score_semantics: InferenceScoreSemantics | None = None
    manifest_sha256: Sha256Hex | None = None
    artifact_sha256: Sha256Hex | None = None
    synthetic_lab_only: bool = True
    failure_code: InferenceFailureCode | None = None
    failure_detail: str | None = Field(default=None, max_length=512)


class InferenceUncertaintySummary(ContractModel):
    """Observable input-uncertainty and data-quality summary attached to each prediction."""

    uncertainty_score: float = Field(ge=0.0, le=1.0)
    location_source_kind: LocationSourceKind
    physical_location_established: bool
    network_only_location: bool
    proxy_signal_code: ProxySignalCode
    is_cold_start: bool
    missing_signal_count: int = Field(ge=0)
    physical_speed_suppressed: bool
    physical_speed_suppression_reason: str | None = Field(default=None, max_length=128)
    data_quality_notes: Annotated[tuple[str, ...], BeforeValidator(_to_str_tuple)] = ()


class InferencePredictionReceipt(ContractModel):
    """Immutable local CPU inference receipt with explicit degraded/unavailable fail-closed states."""

    schema_version: Literal["1.0"] = SCHEMA_VERSION_V1
    inference_contract_version: Literal["inf-1.0"] = INFERENCE_CONTRACT_VERSION
    synthetic_lab_only: Literal[True] = True
    execution_mode: Literal["cpu-only"] = "cpu-only"
    receipt_id: EvidenceId
    tenant_id: TenantId
    subject_ref: OpaqueRef | None = None
    event_id: EvidenceId
    source: SourceId
    trace_id: OpaqueRef | None = None
    model_id: str | None = None
    implementation_revision: str | None = None
    manifest_sha256: Sha256Hex | None = None
    artifact_sha256: Sha256Hex | None = None
    policy_version: PolicyRevision = DEFAULT_POLICY_VERSION
    features_version: str = Field(min_length=1, max_length=64)
    feature_sha256: Sha256Hex | None = None
    decision_at: UtcInstant
    predicted_at: UtcInstant
    latency_us: float = Field(ge=0.0)
    score_status: InferenceScoreStatus
    score_semantics: InferenceScoreSemantics | Literal["none"]
    score_value: float | None = Field(default=None, ge=0.0, le=1.0)
    threshold: float | None = Field(default=None, ge=0.0, le=1.000001)
    triggered: bool | None = None
    recommended_action: InferenceRecommendedAction
    uncertainty: InferenceUncertaintySummary | None = None
    reason_codes: ImmutableStrTuple = Field(min_length=1, max_length=32)
    failure_code: InferenceFailureCode | None = None
    failure_detail: str | None = Field(default=None, max_length=512)
    deterministic_prediction_sha256: Sha256Hex

    @model_validator(mode="after")
    def _check_fail_closed_semantics(self) -> InferencePredictionReceipt:
        if any(not c.strip() for c in self.reason_codes) or len(set(self.reason_codes)) != len(
            self.reason_codes
        ):
            raise ValueError("reason_codes must be non-empty unique strings")

        if not self.reason_codes:
            raise ValueError("Prediction requires a reason code")
        if self.score_status == "available":
            if self.score_value is None or not math.isfinite(self.score_value):
                raise ValueError("available prediction requires a finite score_value")
            if self.threshold is None or self.triggered is None:
                raise ValueError("available prediction requires threshold and triggered decision")
            if self.uncertainty is None:
                raise ValueError("available prediction requires uncertainty summary")
            if self.score_semantics == "none":
                raise ValueError("available prediction cannot have score_semantics='none'")
            if self.recommended_action == "unavailable_fail_closed":
                raise ValueError("available prediction cannot use unavailable_fail_closed action")
            if self.triggered != (self.score_value >= self.threshold):
                raise ValueError("Trigger must match the frozen threshold")
            if self.triggered and self.recommended_action == "allow_advisory":
                raise ValueError("A triggered prediction cannot recommend allowing the event")
            if self.failure_code is not None:
                raise ValueError("available prediction cannot carry a failure_code")
        elif self.score_status == "degraded":
            if self.score_value is not None or self.triggered is not None:
                raise ValueError(
                    "degraded prediction must set score_value=None and triggered=None "
                    "(never coerce degraded scores to 0.0)"
                )
            if self.uncertainty is None:
                raise ValueError("degraded prediction requires explicit uncertainty summary")
            if self.recommended_action in ("allow_advisory", "unavailable_fail_closed"):
                raise ValueError("degraded prediction must route to review_advisory or step_up_advisory")
        else:  # unavailable
            if (
                self.score_value is not None
                or self.threshold is not None
                or self.triggered is not None
                or self.uncertainty is not None
            ):
                raise ValueError(
                    "unavailable prediction must set score_value=None, triggered=None, "
                    "and uncertainty=None (never silently yield a low-risk score)"
                )
            if self.recommended_action != "unavailable_fail_closed":
                raise ValueError("unavailable prediction must use unavailable_fail_closed action")
            if self.failure_code is None:
                raise ValueError("unavailable prediction requires an explicit failure_code")

        assert_no_secret_fields(self.model_dump(mode="json"))
        return self

    def to_decision_record(
        self,
        *,
        decision_id: str,
        case_id: str,
        intent_ref: str | None = None,
    ) -> DecisionRecord:
        """Convert this inference receipt into a validated v1 ``DecisionRecord``."""
        score_kind: Literal["rule", "statistical", "ml", "none"]
        if self.score_status == "unavailable" or self.score_semantics == "none":
            score_kind = "none"
        elif self.score_semantics == "rule_severity":
            score_kind = "rule"
        elif self.score_semantics == "unsupervised_anomaly":
            score_kind = "statistical"
        else:
            score_kind = "ml"

        decision_map: dict[
            InferenceRecommendedAction, Literal["allow", "step_up", "review", "deny", "unavailable"]
        ] = {
            "allow_advisory": "allow",
            "step_up_advisory": "step_up",
            "review_advisory": "review",
            "unavailable_fail_closed": "unavailable",
        }
        return DecisionRecord(
            decision_id=decision_id,
            tenant_id=self.tenant_id,
            case_id=case_id,
            intent_ref=intent_ref,
            evidence_ids=(self.event_id,),
            features_version=self.features_version,
            decision_at=self.decision_at,
            score_status=self.score_status,
            score_kind=score_kind,
            score_value=self.score_value,
            uncertainty=(self.uncertainty.uncertainty_score if self.uncertainty is not None else None),
            policy_revision=self.policy_version,
            decision=decision_map[self.recommended_action],
            reason_codes=self.reason_codes,
        )


class InferenceServiceHealth(ContractModel):
    """Explicit readiness and provenance status of the local inference worker."""

    inference_contract_version: Literal["inf-1.0"] = INFERENCE_CONTRACT_VERSION
    status: InferenceServiceStatus
    execution_mode: Literal["cpu-only"] = "cpu-only"
    synthetic_lab_only: Literal[True] = True
    model_id: str | None = None
    implementation_revision: str | None = None
    model_family: str | None = None
    manifest_sha256: Sha256Hex | None = None
    artifact_sha256: Sha256Hex | None = None
    features_version: str | None = None
    policy_version: str | None = None
    geography_dataset_version_id: str | None = None
    cold_start_ms: float = Field(ge=0.0)
    failure_code: InferenceFailureCode | None = None
    failure_detail: str | None = Field(default=None, max_length=512)


class ReplayParityReport(ContractModel):
    """Measured offline-vs-online local inference parity report."""

    model_id: str
    manifest_sha256: Sha256Hex
    artifact_sha256: Sha256Hex
    features_version: str
    total_events: int = Field(ge=0)
    exact_feature_digest_matches: int = Field(ge=0)
    exact_trigger_matches: int = Field(ge=0)
    exact_reason_code_matches: int = Field(ge=0)
    exact_prediction_digest_matches: int = Field(ge=0)
    max_abs_score_diff: float = Field(ge=0.0)
    tolerance: float = Field(ge=0.0)
    parity_passed: bool


class InferencePerformanceReport(ContractModel):
    """Measured CPU-only cold start, throughput, peak memory, and tail latency report."""

    execution_mode: Literal["cpu-only"] = "cpu-only"
    model_id: str
    manifest_sha256: Sha256Hex
    events_scored: int = Field(ge=1)
    cold_start_ms: float = Field(ge=0.0)
    total_score_wall_ms: float = Field(gt=0.0)
    throughput_events_per_sec: float = Field(gt=0.0)
    latency_p50_us: float = Field(ge=0.0)
    latency_p95_us: float = Field(ge=0.0)
    latency_p99_us: float = Field(ge=0.0)
    peak_traced_memory_mib: float = Field(ge=0.0)
    process_peak_rss_mib: float = Field(ge=0.0)


__all__ = [
    "DEFAULT_GEOGRAPHY_DATASET_VERSION",
    "DEFAULT_POLICY_VERSION",
    "INFERENCE_CONTRACT_VERSION",
    "BundleFileEntry",
    "DeterministicRuleArtifact",
    "InferenceBundleProvenance",
    "InferenceFailureCode",
    "InferenceLimits",
    "InferencePerformanceReport",
    "InferencePredictionReceipt",
    "InferenceRecommendedAction",
    "InferenceScoreSemantics",
    "InferenceScoreStatus",
    "InferenceServiceHealth",
    "InferenceServiceStatus",
    "InferenceUncertaintySummary",
    "ProvenanceVerificationResult",
    "ReplayParityReport",
    "VerifiedLabCandidateManifest",
    "VerifiedPlattCalibrator",
    "canonical_inference_sha256",
]
