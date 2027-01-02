"""Phase 16 observable-safe validation, calibration, ablation, and lab-freeze contracts.

SECURITY & RESEARCH BOUNDARY:
- All contracts and helpers in this module are strictly observable-safe (zero private seeds,
  zero truth labels, zero secrets, zero host/OS inventory — only generic execution mode
  ``cpu-only``).
- Evaluation-only confirmatory benchmarking, label joining, calibration fitting, and model
  selection orchestration live exclusively in ``geofintrust.models.phase16_selection`` with
  ``_evaluation_only = True``.
- No pickle or executable model deserialization is ever used.
"""

from __future__ import annotations

import hashlib
import json
import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Annotated, Any, Literal

import numpy as np
from pydantic import BeforeValidator, Field, model_validator

from geofintrust.benchmarks.protocol import (
    BootstrapInterval,
    Sha256Hex,
)
from geofintrust.contracts.common import ContractModel, assert_no_secret_fields
from geofintrust.features.models import PointInTimeFeatureVector
from geofintrust.models.sequences import (
    NUM_BINARY,
    NUM_CONTINUOUS,
    STEP_INPUT_DIM,
    SequenceTensorBatch,
    SequenceWindowBuilder,
)

PHASE16_PROTOCOL_VERSION = "p16-1.0"
PHASE16_PROTOCOL_ID = "GFT-BENCH-P16-V1"

AblationVariantId = Literal[
    "A_NO_GEO",
    "B_OBS_GEO_ONLY",
    "C_GEO_UNCERT",
    "D1_NO_DEVICE",
    "D2_NO_FINANCIAL",
]

CandidateDisposition = Literal[
    "promote-for-lab",
    "retain-for-research",
    "reject",
]

Phase16ScoreSemantics = Literal[
    "rule_severity",
    "unsupervised_anomaly",
    "uncalibrated_probability",
    "calibrated_probability",
]

ABLATION_MODEL_IDS: dict[AblationVariantId, str] = {
    "A_NO_GEO": "ABL-TCN-NO-GEO-V1",
    "B_OBS_GEO_ONLY": "ABL-TCN-OBS-GEO-ONLY-V1",
    "C_GEO_UNCERT": "ABL-TCN-GEO-UNCERT-V1",
    "D1_NO_DEVICE": "ABL-TCN-NO-DEVICE-V1",
    "D2_NO_FINANCIAL": "ABL-TCN-NO-FINANCIAL-V1",
}

CALIBRATED_LOGREG_MODEL_ID = "CAL-TAB-LOGREG-PLATT-V1"
CALIBRATED_TCN_MODEL_ID = "CAL-CAUSAL-TCN-PLATT-V1"


def _to_tuple(value: Any) -> Any:
    if isinstance(value, (list, tuple)):
        return tuple(value)
    return value


def _canonical_sha256(obj: object) -> str:
    encoded = json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False).encode(
        "utf-8"
    )
    return hashlib.sha256(encoded).hexdigest()


# Exact STEP_INPUT_DIM (59) layout in sequences.py:
#   [0..13]  cont_vals (14)
#   [14..27] cont_masks (14)
#   [28..40] bin_vals (13)
#   [41..53] bin_masks (13)
#   [54..58] time_vals (5)
_GEO_CONT_VAL_COLS = frozenset({10, 11, 12, 13})
_GEO_CONT_MASK_COLS = frozenset({24, 25, 26, 27})
_GEO_BIN_VAL_COLS = frozenset({36, 37, 38, 39})
_GEO_BIN_MASK_COLS = frozenset({49, 50, 51, 52})
_ALL_GEO_COLS = _GEO_CONT_VAL_COLS | _GEO_CONT_MASK_COLS | _GEO_BIN_VAL_COLS | _GEO_BIN_MASK_COLS

# Observed geography ONLY (no confidence, precision, availability, proxy, or geo missingness masks)
_OBS_GEO_ONLY_COLS = frozenset({12, 13, 39})

# Device modality columns (continuous + binary + masks)
_DEVICE_COLS = frozenset({3, 17, 29, 30, 31, 42, 43, 44})

# Financial modality columns (continuous + binary + masks)
_FINANCIAL_COLS = frozenset({6, 7, 8, 9, 20, 21, 22, 23, 33, 34, 35, 46, 47, 48})


@dataclass(frozen=True)
class AblationVariantSpec:
    """Exact channel-selection specification for one Phase 16 ablation variant."""

    variant_id: AblationVariantId
    model_id: str
    description: str
    kept_columns: tuple[int, ...]

    @property
    def input_dim(self) -> int:
        return len(self.kept_columns)


def _build_variant_specs() -> dict[AblationVariantId, AblationVariantSpec]:
    all_cols = tuple(range(STEP_INPUT_DIM))
    no_geo = tuple(c for c in all_cols if c not in _ALL_GEO_COLS)
    obs_geo = tuple(c for c in all_cols if (c not in _ALL_GEO_COLS) or (c in _OBS_GEO_ONLY_COLS))
    no_dev = tuple(c for c in all_cols if c not in _DEVICE_COLS)
    no_fin = tuple(c for c in all_cols if c not in _FINANCIAL_COLS)
    specs = {
        "A_NO_GEO": AblationVariantSpec(
            variant_id="A_NO_GEO",
            model_id=ABLATION_MODEL_IDS["A_NO_GEO"],
            description="No geographic inputs or derived geographic proxies (temporal, auth, device, financial only).",
            kept_columns=no_geo,
        ),
        "B_OBS_GEO_ONLY": AblationVariantSpec(
            variant_id="B_OBS_GEO_ONLY",
            model_id=ABLATION_MODEL_IDS["B_OBS_GEO_ONLY"],
            description=(
                "Observed geography values only (region transitions, ADR-13 physical speed, "
                "endpoint familiarity) without confidence, precision, availability, proxy, or geo missingness masks."
            ),
            kept_columns=obs_geo,
        ),
        "C_GEO_UNCERT": AblationVariantSpec(
            variant_id="C_GEO_UNCERT",
            model_id=ABLATION_MODEL_IDS["C_GEO_UNCERT"],
            description=(
                "Full seq-1.0 geography with confidence, precision radius, physical/network "
                "availability, proxy indicator, and explicit missingness/inapplicability masks."
            ),
            kept_columns=all_cols,
        ),
        "D1_NO_DEVICE": AblationVariantSpec(
            variant_id="D1_NO_DEVICE",
            model_id=ABLATION_MODEL_IDS["D1_NO_DEVICE"],
            description="Variant C with all device signals and device missingness masks removed.",
            kept_columns=no_dev,
        ),
        "D2_NO_FINANCIAL": AblationVariantSpec(
            variant_id="D2_NO_FINANCIAL",
            model_id=ABLATION_MODEL_IDS["D2_NO_FINANCIAL"],
            description="Variant C with all financial signals and financial missingness masks removed.",
            kept_columns=no_fin,
        ),
    }
    assert specs["A_NO_GEO"].input_dim == 43
    assert specs["B_OBS_GEO_ONLY"].input_dim == 46
    assert specs["C_GEO_UNCERT"].input_dim == STEP_INPUT_DIM == 59
    assert specs["D1_NO_DEVICE"].input_dim == 51
    assert specs["D2_NO_FINANCIAL"].input_dim == 45
    return specs


ABLATION_VARIANT_SPECS: dict[AblationVariantId, AblationVariantSpec] = _build_variant_specs()


def select_ablation_inputs(
    batch: SequenceTensorBatch,
    variant: AblationVariantId,
) -> np.ndarray:
    """Slice exact deterministic input channels for the requested ablation variant."""
    cols = ABLATION_VARIANT_SPECS[variant].kept_columns
    return np.ascontiguousarray(batch.inputs[:, :, cols], dtype=np.float32)


class AblationLeakageAuditResult(ContractModel):
    """Direct perturbation audit verifying zero channel leakage between ablation variants."""

    variant_a_geo_max_diff: float = Field(ge=0.0)
    variant_b_uncertainty_max_diff: float = Field(ge=0.0)
    variant_b_responds_to_obs_geo: bool = True
    variant_d1_device_max_diff: float = Field(ge=0.0)
    variant_d2_financial_max_diff: float = Field(ge=0.0)
    variant_c_responds_to_uncertainty: bool
    indirect_dependencies_documented: Annotated[tuple[str, ...], BeforeValidator(_to_tuple)]
    all_passed: bool


def audit_ablation_feature_leakage(
    sample_vectors: Sequence[PointInTimeFeatureVector],
    *,
    sequence_length: int = 8,
) -> AblationLeakageAuditResult:
    """Verify by direct perturbation that excluded modalities produce exact 0.0 input change."""
    if not sample_vectors:
        raise ValueError("audit_ablation_feature_leakage requires at least one feature vector")

    # Select up to 16 vectors from one subject for fast deterministic perturbation checking
    first_subj = (sample_vectors[0].tenant_id, sample_vectors[0].subject_ref)
    subj_vecs = [
        v for v in sample_vectors if (v.tenant_id, v.subject_ref) == first_subj
    ][:16]
    keys = [(v.tenant_id, v.source, v.event_id) for v in subj_vecs]

    builder = SequenceWindowBuilder(sequence_length=max(4, min(sequence_length, 64)))
    builder.fit_scaler(subj_vecs)
    base_batch = builder.build_windows(subj_vecs, keys)

    # 1. Perturb ALL geographic fields -> Variant A must have exact 0.0 diff
    geo_pert_vecs = [
        v.model_copy(
            update={
                "physical_position_present": not v.physical_position_present,
                "physical_confidence": 0.15 if v.physical_confidence != 0.15 else 0.99,
                "physical_precision_meters": 4500.0,
                "network_endpoint_present": not v.network_endpoint_present,
                "proxy_signal_code": "confirmed" if v.proxy_signal_code != "confirmed" else "none",
                "network_endpoint_seen_before": v.network_endpoint_seen_before is False,
                "observed_region_transition_count_24h": v.observed_region_transition_count_24h + 5,
                "implied_min_physical_speed_mps": 120.0,
            }
        )
        for v in subj_vecs
    ]
    geo_pert_batch = builder.build_windows(geo_pert_vecs, keys)
    diff_a = float(
        np.max(
            np.abs(
                select_ablation_inputs(base_batch, "A_NO_GEO")
                - select_ablation_inputs(geo_pert_batch, "A_NO_GEO")
            )
        )
    )
    diff_b_obs_geo = float(
        np.max(
            np.abs(
                select_ablation_inputs(base_batch, "B_OBS_GEO_ONLY")
                - select_ablation_inputs(geo_pert_batch, "B_OBS_GEO_ONLY")
            )
        )
    )

    # 2. Perturb ONLY uncertainty/availability/proxy fields -> Variant B must have exact 0.0 diff,
    # while Variant C MUST respond (> 0.0)
    uncert_pert_vecs = [
        v.model_copy(
            update={
                "physical_position_present": not v.physical_position_present,
                "physical_confidence": 0.20 if v.physical_confidence != 0.20 else 0.95,
                "physical_precision_meters": 2500.0 if v.physical_precision_meters != 2500.0 else 10.0,
                "network_endpoint_present": not v.network_endpoint_present,
                "proxy_signal_code": "confirmed" if v.proxy_signal_code != "confirmed" else "inapplicable",
            }
        )
        for v in subj_vecs
    ]
    uncert_pert_batch = builder.build_windows(uncert_pert_vecs, keys)
    diff_b = float(
        np.max(
            np.abs(
                select_ablation_inputs(base_batch, "B_OBS_GEO_ONLY")
                - select_ablation_inputs(uncert_pert_batch, "B_OBS_GEO_ONLY")
            )
        )
    )
    diff_c_uncert = float(
        np.max(
            np.abs(
                select_ablation_inputs(base_batch, "C_GEO_UNCERT")
                - select_ablation_inputs(uncert_pert_batch, "C_GEO_UNCERT")
            )
        )
    )

    # 3. Perturb ONLY device fields -> Variant D1 must have exact 0.0 diff
    dev_pert_vecs = [
        v.model_copy(
            update={
                "observed_device_present": not v.observed_device_present,
                "device_seen_before": v.device_seen_before is False,
                "device_changed_from_prev_event": v.device_changed_from_prev_event is not True,
                "prior_distinct_devices_count": v.prior_distinct_devices_count + 3,
            }
        )
        for v in subj_vecs
    ]
    dev_pert_batch = builder.build_windows(dev_pert_vecs, keys)
    diff_d1 = float(
        np.max(
            np.abs(
                select_ablation_inputs(base_batch, "D1_NO_DEVICE")
                - select_ablation_inputs(dev_pert_batch, "D1_NO_DEVICE")
            )
        )
    )

    # 4. Perturb ONLY financial fields -> Variant D2 must have exact 0.0 diff
    fin_pert_vecs = [
        v.model_copy(
            update={
                "is_transfer_event": not v.is_transfer_event,
                "amount_minor": 999_999,
                "amount_deviation_zscore": 6.5,
                "amount_ratio_to_prior_mean": 8.0,
                "new_beneficiary_flag": v.new_beneficiary_flag is not True,
                "beneficiary_familiar": v.beneficiary_familiar is False,
                "prior_distinct_intents_10m": v.prior_distinct_intents_10m + 4,
            }
        )
        for v in subj_vecs
    ]
    fin_pert_batch = builder.build_windows(fin_pert_vecs, keys)
    diff_d2 = float(
        np.max(
            np.abs(
                select_ablation_inputs(base_batch, "D2_NO_FINANCIAL")
                - select_ablation_inputs(fin_pert_batch, "D2_NO_FINANCIAL")
            )
        )
    )

    indirect_notes = (
        (
            "ADR-13 upstream physical-speed safety: in feat-1.0, implied_min_physical_speed_mps is "
            "computed strictly from consecutive same-device physical.estimate records with confidence >= 0.80 "
            "and explicit precision subtraction; Variant B inherits this mandatory T04 non-fabrication guard "
            "(network endpoints are never treated as proof of physical presence) while removing all explicit "
            "confidence, precision, availability, proxy, and missingness-mask channels."
        ),
        (
            "Same-device physical-pair coupling in D1: removing device channels in D1 does not recompute "
            "upstream feat-1.0 implied_min_physical_speed_mps, which still pairs physical observations by "
            "device reference inside extractor.py."
        ),
        (
            "Shared timeline cadence in A/D1/D2: event-rate and inter-event gap features (prior_event_count_*, "
            "seconds_since_prev_event) summarize the customer's full observable timeline across auth, "
            "observation, and transfer events without exposing excluded modality attributes."
        ),
        (
            "seq-1.0 proxy encoding limit: seq-1.0 maps proxy_signal_code='unknown' to value=0.0 with mask=1.0 "
            "(collapsed with 'none') and merges 'possible'/'confirmed', and omits categorical location_source_kind "
            "and physical_speed_suppression_reason; dedicated source-kind and uncertainty encoders remain "
            "deferred to Phase 15."
        ),
    )
    all_ok = (
        diff_a == 0.0
        and diff_b == 0.0
        and diff_b_obs_geo > 0.0
        and diff_d1 == 0.0
        and diff_d2 == 0.0
        and diff_c_uncert > 0.0
    )
    return AblationLeakageAuditResult(
        variant_a_geo_max_diff=diff_a,
        variant_b_uncertainty_max_diff=diff_b,
        variant_b_responds_to_obs_geo=diff_b_obs_geo > 0.0,
        variant_d1_device_max_diff=diff_d1,
        variant_d2_financial_max_diff=diff_d2,
        variant_c_responds_to_uncertainty=diff_c_uncert > 0.0,
        indirect_dependencies_documented=indirect_notes,
        all_passed=all_ok,
    )


class PlattCalibrator(ContractModel):
    """Deterministic post-hoc Platt scaling calibrator fitted strictly on calibration split."""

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
    def _check_finite(self) -> PlattCalibrator:
        if not (math.isfinite(self.slope) and math.isfinite(self.intercept)):
            raise ValueError("PlattCalibrator parameters must be finite")
        return self

    def calibrate_score(self, raw_score: float) -> float:
        """Transform a raw probability score in [0, 1] into a calibrated probability."""
        p = min(max(float(raw_score), self.logit_eps), 1.0 - self.logit_eps)
        logit = math.log(p / (1.0 - p))
        z = self.slope * logit + self.intercept
        if z >= 35.0:
            return round(1.0 - 1e-12, 6)
        if z <= -35.0:
            return round(1e-12, 6)
        return round(1.0 / (1.0 + math.exp(-z)), 6)

    def calibrate_batch(self, raw_scores: Sequence[float]) -> tuple[float, ...]:
        return tuple(self.calibrate_score(s) for s in raw_scores)

    def verify_integrity(self) -> None:
        payload = self.model_dump(mode="json", exclude={"artifact_sha256"})
        if _canonical_sha256(payload) != self.artifact_sha256:
            raise ValueError("PlattCalibrator SHA-256 integrity verification failed")


def build_platt_calibrator(
    *,
    source_model_id: str,
    calibrated_model_id: str,
    slope: float,
    intercept: float,
    calibration_n: int,
    calibration_positives: int,
    l2_strength: float = 1e-2,
    logit_eps: float = 1e-6,
) -> PlattCalibrator:
    """Create a digest-bound PlattCalibrator instance."""
    draft = PlattCalibrator(
        source_model_id=source_model_id,
        calibrated_model_id=calibrated_model_id,
        slope=round(float(slope), 8),
        intercept=round(float(intercept), 8),
        logit_eps=logit_eps,
        l2_strength=l2_strength,
        calibration_n=calibration_n,
        calibration_positives=calibration_positives,
        artifact_sha256="0" * 64,
    )
    digest = _canonical_sha256(draft.model_dump(mode="json", exclude={"artifact_sha256"}))
    return draft.model_copy(update={"artifact_sha256": digest})


class CalibrationAssessment(ContractModel):
    """Probability calibration evaluation across raw and post-hoc Platt-calibrated outputs."""

    model_id: str = Field(min_length=3, max_length=64)
    slice_name: str = Field(min_length=2, max_length=64)
    score_semantics: Phase16ScoreSemantics
    calibration_supported: bool
    calibration_positive_count: int = Field(ge=0)
    calibration_negative_count: int = Field(ge=0)
    raw_brier_score: float | None = Field(default=None, ge=0.0, le=1.0)
    raw_ece_10bin: float | None = Field(default=None, ge=0.0, le=1.0)
    calibrated_brier_score: float | None = Field(default=None, ge=0.0, le=1.0)
    calibrated_ece_10bin: float | None = Field(default=None, ge=0.0, le=1.0)
    calibrator_sha256: Sha256Hex | None = None
    calibrated_threshold: float | None = Field(default=None, ge=0.0, le=1.000001)
    note: str = Field(min_length=5, max_length=512)


class IncidentDetectionSummary(ContractModel):
    """Episode-level detection, missed incidents, and time-to-detection summary for one slice."""

    slice_name: str = Field(min_length=2, max_length=64)
    total_episodes: int = Field(ge=0)
    detected_episodes: int = Field(ge=0)
    missed_episodes: int = Field(ge=0)
    episode_recall: float | None = Field(default=None, ge=0.0, le=1.0)
    mean_ttd_seconds: float | None = Field(default=None, ge=0.0)
    median_ttd_seconds: float | None = Field(default=None, ge=0.0)


class ExtendedSubgroupMetric(ContractModel):
    """Subgroup false-challenge, recall, coverage, and explicit support status."""

    subgroup_name: str = Field(min_length=3, max_length=64)
    eligible_events: int = Field(ge=0)
    positive_events: int = Field(ge=0)
    legitimate_events: int = Field(ge=0)
    challenged_legitimate_events: int = Field(ge=0)
    false_challenge_rate: float | None = Field(default=None, ge=0.0, le=1.0)
    false_challenge_rate_ci: BootstrapInterval | None = None
    positive_recall: float | None = Field(default=None, ge=0.0, le=1.0)
    coverage: float = Field(ge=0.0, le=1.0)
    supported_for_fcr: bool
    supported_for_recall: bool
    unsupported_reason: str | None = None


class MatchedRecallComparison(ContractModel):
    """Validation-matched incident-recall operating point and subgroup false-challenge audit."""

    variant_id: AblationVariantId
    model_id: str = Field(min_length=3, max_length=64)
    slice_name: str = Field(min_length=2, max_length=64)
    target_validation_episode_recall: float = Field(ge=0.0, le=1.0)
    achieved_validation_episode_recall: float = Field(ge=0.0, le=1.0)
    validation_recall_gap: float
    selected_threshold: float = Field(ge=0.0, le=1.000001)
    test_episode_recall: float | None = Field(default=None, ge=0.0, le=1.0)
    test_event_recall: float = Field(ge=0.0, le=1.0)
    test_precision: float = Field(ge=0.0, le=1.0)
    test_alerts_per_1000_benign: float = Field(ge=0.0)
    coverage: float = Field(ge=0.0, le=1.0)
    subgroups: Annotated[tuple[ExtendedSubgroupMetric, ...], BeforeValidator(_to_tuple)]


class GateCheckResult(ContractModel):
    """Outcome of one predeclared Phase 16 selection gate (G1-G6)."""

    gate_id: Literal["G1", "G2", "G3", "G4", "G5", "G6"]
    passed: bool
    detail: str = Field(min_length=5, max_length=512)


class CandidateSelectionDecision(ContractModel):
    """Documented promote-for-lab / retain-for-research / reject decision for one candidate."""

    model_id: str = Field(min_length=3, max_length=64)
    implementation_revision: str = Field(min_length=1, max_length=32)
    disposition: CandidateDisposition
    score_semantics: Phase16ScoreSemantics
    selected_threshold: float = Field(ge=0.0, le=1.000001)
    artifact_sha256: Sha256Hex
    calibrator_sha256: Sha256Hex | None = None
    gates: Annotated[tuple[GateCheckResult, ...], BeforeValidator(_to_tuple)]
    rationale: str = Field(min_length=10, max_length=1024)


class FrozenLabCandidateManifest(ContractModel):
    """Immutable Phase 16 -> Phase 17 lab-candidate freeze manifest (synthetic lab use only)."""

    manifest_format: Literal["geofintrust-lab-freeze-v1"] = "geofintrust-lab-freeze-v1"
    synthetic_lab_only: Literal[True] = True
    candidate_model_id: str = Field(min_length=3, max_length=64)
    implementation_revision: str = Field(min_length=1, max_length=32)
    model_family: str = Field(min_length=3, max_length=64)
    feature_schema_version: Literal["feat-1.0"] = "feat-1.0"
    sequence_schema_version: str | None = None
    artifact_format: str = Field(min_length=3, max_length=64)
    artifact_sha256: Sha256Hex
    preprocessing_version: str = Field(min_length=3, max_length=128)
    selected_parameters: dict[str, Any]
    selected_threshold: float = Field(ge=0.0, le=1.000001)
    score_semantics: Phase16ScoreSemantics
    calibrator: PlattCalibrator | None = None
    policy_version: str = Field(default="DEMO-PAY@1", min_length=3, max_length=64)
    benchmark_protocol_id: str = Field(default=PHASE16_PROTOCOL_ID, min_length=3, max_length=64)
    geography_dataset_version_id: str = Field(min_length=3, max_length=64)
    confirmatory_dataset_ids: Annotated[tuple[str, ...], BeforeValidator(_to_tuple)]
    manifest_sha256: Sha256Hex

    @model_validator(mode="after")
    def _check_hygiene(self) -> FrozenLabCandidateManifest:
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
        if _canonical_sha256(payload) != self.manifest_sha256:
            raise ValueError("FrozenLabCandidateManifest SHA-256 integrity verification failed")


def build_frozen_lab_manifest(**kwargs: Any) -> FrozenLabCandidateManifest:
    """Create a digest-bound FrozenLabCandidateManifest."""
    draft = FrozenLabCandidateManifest(**kwargs, manifest_sha256="0" * 64)
    digest = _canonical_sha256(draft.model_dump(mode="json", exclude={"manifest_sha256"}))
    return draft.model_copy(update={"manifest_sha256": digest})


__all__ = [
    "ABLATION_MODEL_IDS",
    "ABLATION_VARIANT_SPECS",
    "CALIBRATED_LOGREG_MODEL_ID",
    "CALIBRATED_TCN_MODEL_ID",
    "NUM_BINARY",
    "NUM_CONTINUOUS",
    "PHASE16_PROTOCOL_ID",
    "PHASE16_PROTOCOL_VERSION",
    "AblationLeakageAuditResult",
    "AblationVariantId",
    "AblationVariantSpec",
    "CalibrationAssessment",
    "CandidateDisposition",
    "CandidateSelectionDecision",
    "ExtendedSubgroupMetric",
    "FrozenLabCandidateManifest",
    "GateCheckResult",
    "IncidentDetectionSummary",
    "MatchedRecallComparison",
    "Phase16ScoreSemantics",
    "PlattCalibrator",
    "audit_ablation_feature_leakage",
    "build_frozen_lab_manifest",
    "build_platt_calibrator",
    "select_ablation_inputs",
]
