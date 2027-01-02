"""Phase 16 evaluation-only confirmatory selection, calibration, and location-uncertainty runner.

SECURITY & TRUTH BOUNDARY:
- ``Phase16ConfirmatoryResult`` carries ``_evaluation_only = True`` and is rejected
  unconditionally by ``FeatureConsumerBoundary``.
- Online/observable packages (including ``features``, ``dashboard``, ``policies``, ``cases``,
  and ``geofintrust.models.__init__``) MUST NEVER import this module.
- Release-integrity checks (``verify_evaluation_binding()``, clean leakage audit, clean ledger
  reconciliation, cross-population independence) and ``T06`` / offline-online parity checks run
  strictly BEFORE any feature join, label join, training, calibration, or transfer scoring.
"""

from __future__ import annotations

import hashlib
import json
import math
import statistics
import time
import tracemalloc
from collections import defaultdict
from collections.abc import Sequence
from datetime import datetime
from typing import Annotated, Any, ClassVar, Literal

import numpy as np
import torch
import torch.nn.functional as F
from pydantic import BeforeValidator, Field

from geofintrust.benchmarks.baselines import (
    RULE_BASELINE_MODEL_ID,
    STAT_BASELINE_MODEL_ID,
    TABULAR_BASELINE_MODEL_ID,
    DeterministicTravelRuleBaseline,
    RobustMadAnomalyBaseline,
    TabularLogisticBaseline,
    compute_pr_auc,
    evaluate_threshold,
    select_validation_threshold,
)
from geofintrust.benchmarks.protocol import (
    BenchmarkProtocolConfig,
    BinaryBenchmarkMetrics,
    ModelEvaluationRegister,
    ModelEvaluationRegisterEntry,
    PerIncidentFamilyMetric,
    Sha256Hex,
)
from geofintrust.benchmarks.runner import (
    _bootstrap_rate_ci,
    _compute_per_incident_family,
    _compute_slice_metrics,
    _evaluation_slices,
    _extract_and_verify_features,
    _verify_evaluation_releases,
)
from geofintrust.contracts.common import ContractModel
from geofintrust.contracts.events import ObservationRecord
from geofintrust.datasets.models import DatasetReleaseConfig
from geofintrust.datasets.release import DatasetReleaseRun, build_dataset_release
from geofintrust.features.models import PointInTimeFeatureVector
from geofintrust.geography.service import GeographyService
from geofintrust.models.contracts import (
    CAUSAL_TCN_MODEL_ID,
    LSTM_AE_MODEL_ID,
    NEURAL_MODEL_REVISION,
    THREAT_LABEL_ORDER,
    SafeModelArtifact,
    SequenceModelConfig,
)
from geofintrust.models.neural import (
    CausalTcnClassifier,
    MaskedLstmAutoencoder,
    count_parameters,
    export_safe_model_artifact,
    load_safe_model_artifact,
)
from geofintrust.models.phase16_contracts import (
    ABLATION_MODEL_IDS,
    ABLATION_VARIANT_SPECS,
    CALIBRATED_LOGREG_MODEL_ID,
    CALIBRATED_TCN_MODEL_ID,
    PHASE16_PROTOCOL_ID,
    PHASE16_PROTOCOL_VERSION,
    AblationLeakageAuditResult,
    AblationVariantId,
    CalibrationAssessment,
    CandidateDisposition,
    CandidateSelectionDecision,
    ExtendedSubgroupMetric,
    FrozenLabCandidateManifest,
    GateCheckResult,
    IncidentDetectionSummary,
    MatchedRecallComparison,
    Phase16ScoreSemantics,
    PlattCalibrator,
    audit_ablation_feature_leakage,
    build_frozen_lab_manifest,
    build_platt_calibrator,
    select_ablation_inputs,
)
from geofintrust.models.sequences import SequenceWindowBuilder
from geofintrust.models.training import (
    _process_rss_mib,
    _score_lstm_batch,
    _score_tcn_batch,
    _set_deterministic_cpu,
    _train_causal_tcn,
    _train_lstm_ae,
    run_phase13_sanity_check,
)
from geofintrust.simulation.incidents import IncidentLabelRecord

EXTENDED_SUBGROUP_ORDER: tuple[str, ...] = (
    "established_vpn_users",
    "vpn_proxy_flagged_sessions",
    "mobile_network_users",
    "valid_travel_without_fraud",
    "observed_legitimate_travel",
    "missing_gps",
    "low_history_cold_start",
    "familiar_device_compromise",
    "new_beneficiary_transfers",
)


def _to_tuple(value: Any) -> Any:
    if isinstance(value, (list, tuple)):
        return tuple(value)
    return value


def _canonical_sha256(obj: object) -> str:
    encoded = json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False).encode(
        "utf-8"
    )
    return hashlib.sha256(encoded).hexdigest()


# ---------------------------------------------------------------------------
# Phase 16 population builder & pre-fit support gates (P16-CONF-V1)
# ---------------------------------------------------------------------------


_C_OFFSET = 242
_D_OFFSET = 342


def make_phase16_release_config(
    *,
    arm: str,
    seed_offset: int,
    num_shards: int = 48,
    customers_per_shard: int = 16,
    num_days: int = 20,
    replicates_per_pair: int = 1,
    max_total_events: int = 100_000,
) -> DatasetReleaseConfig:
    """Return the frozen P16-CONF-V1a dataset release configuration for one fresh population."""
    return DatasetReleaseConfig(
        preset="custom",
        dataset_id=f"GFT-P16-{arm}",
        base_tenant_id=f"SIM-P16-{arm}",
        num_shards=num_shards,
        customers_per_shard=customers_per_shard,
        num_days=num_days,
        replicates_per_pair=replicates_per_pair,
        train_day_fraction=0.60,  # int(20 * 0.60) = 12 days
        validation_day_fraction=0.15,  # int(20 * 0.15) = 3 days
        calibration_day_fraction=0.10,  # int(20 * 0.10) = 2 days -> 3 test days
        purge_window_hours=6,
        label_embargo_hours=24,
        seed_offset=seed_offset,
        max_total_events=max_total_events,
    )


def build_phase16_populations(
    geo_service: GeographyService,
    *,
    c_seed_offset: int = _C_OFFSET,
    d_seed_offset: int = _D_OFFSET,
    num_shards: int = 48,
    customers_per_shard: int = 16,
    num_days: int = 20,
    replicates_per_pair: int = 1,
    max_total_events: int = 100_000,
) -> tuple[DatasetReleaseRun, DatasetReleaseRun]:
    """Generate fresh, independent synthetic populations P16-C and P16-D with verified integrity."""
    if c_seed_offset in (0, 42, 142) or d_seed_offset in (0, 42, 142) or c_seed_offset == d_seed_offset:
        raise ValueError("Confirmatory populations require fresh, distinct seed offsets outside R2c/dev")
    cfg_c = make_phase16_release_config(
        arm="C",
        seed_offset=c_seed_offset,
        num_shards=num_shards,
        customers_per_shard=customers_per_shard,
        num_days=num_days,
        replicates_per_pair=replicates_per_pair,
        max_total_events=max_total_events,
    )
    cfg_d = make_phase16_release_config(
        arm="D",
        seed_offset=d_seed_offset,
        num_shards=num_shards,
        customers_per_shard=customers_per_shard,
        num_days=num_days,
        replicates_per_pair=replicates_per_pair,
        max_total_events=max_total_events,
    )
    pop_c = build_dataset_release(geo_service, cfg_c)
    pop_d = build_dataset_release(geo_service, cfg_d)
    _verify_evaluation_releases(pop_c, pop_d)
    return pop_c, pop_d


class SupportSliceCount(ContractModel):
    """Pre-fit class and episode support counts for one fold and evaluation slice."""

    fold_name: str
    slice_name: str
    total_events: int = Field(ge=0)
    positive_events: int = Field(ge=0)
    negative_events: int = Field(ge=0)
    distinct_positive_episodes: int = Field(ge=0)
    distinct_positive_subjects: int = Field(ge=0)
    gate_passed: bool


class SupportGateReport(ContractModel):
    """Complete pre-fit support audit across C-customer, C-region, D-customer, and transfer."""

    min_episodes: int = Field(default=8, ge=1)
    min_positive_subjects: int = Field(default=5, ge=1)
    min_negatives: int = Field(default=100, ge=1)
    slices: Annotated[tuple[SupportSliceCount, ...], BeforeValidator(_to_tuple)]
    all_gates_passed: bool


def check_phase16_support_gates(
    pop_c: DatasetReleaseRun,
    pop_d: DatasetReleaseRun,
    *,
    min_episodes: int = 8,
    min_positive_subjects: int = 5,
    min_negatives: int = 100,
) -> SupportGateReport:
    """Verify P16-CONF-V1 pre-fit support minima across all folds BEFORE any model fitting."""
    _verify_evaluation_releases(pop_c, pop_d)
    arms = (
        ("C-customer", pop_c, False, False),
        ("C-region", pop_c, True, False),
        ("D-customer", pop_d, False, True),
    )
    counts: list[SupportSliceCount] = []
    for fold_name, run, by_region, include_transfer in arms:
        pm = run.private_manifest
        reserved = set(pm.unseen_region_subjects if by_region else pm.customer_holdout_subjects)
        scenarios = set(pm.scenario_holdout_subjects)
        pos_ep_by_key = {
            (lbl.tenant_id, lbl.source, lbl.event_id): (lbl.tenant_id, lbl.catalogue_entry_id)
            for lbl in run.event_labels
            if lbl.provenance.pair_role == "incident"
        }
        buckets: dict[str, list[tuple[str, tuple[str, str] | None]]] = {
            "train": [],
            "validation": [],
            "calibration": [],
            "test": [],
            "reserved": [],
        }
        if include_transfer:
            buckets["transfer"] = []

        for ev, assign in zip(run.observable_events, run.event_partition_assignments, strict=True):
            key = (ev.tenant_id, ev.source, ev.event_id)
            if assign[:3] != key:
                raise ValueError("Mismatched event partition key during support audit")
            part = assign[3]
            if part == "purged":
                continue
            subj = f"{ev.tenant_id}:{ev.subject_ref}"
            row = (subj, pos_ep_by_key.get(key))
            if include_transfer and part == "test":
                buckets["transfer"].append(row)
            if subj in reserved:
                buckets["reserved"].append(row)
            elif subj not in scenarios and part in ("train", "validation", "calibration", "test"):
                buckets[part].append(row)

        for slice_name, rows in buckets.items():
            total = len(rows)
            pos_evs = sum(1 for _, ep in rows if ep is not None)
            neg_evs = total - pos_evs
            n_eps = len({ep for _, ep in rows if ep is not None})
            n_subjs = len({s for s, ep in rows if ep is not None})
            ok = (
                n_eps >= min_episodes
                and n_subjs >= min_positive_subjects
                and neg_evs >= min_negatives
            )
            counts.append(
                SupportSliceCount(
                    fold_name=fold_name,
                    slice_name=slice_name,
                    total_events=total,
                    positive_events=pos_evs,
                    negative_events=neg_evs,
                    distinct_positive_episodes=n_eps,
                    distinct_positive_subjects=n_subjs,
                    gate_passed=ok,
                )
            )
    return SupportGateReport(
        min_episodes=min_episodes,
        min_positive_subjects=min_positive_subjects,
        min_negatives=min_negatives,
        slices=tuple(counts),
        all_gates_passed=all(c.gate_passed for c in counts),
    )


# ---------------------------------------------------------------------------
# Calibration (Platt scaling + Brier + 10-bin ECE)
# ---------------------------------------------------------------------------


def compute_brier_score(scores: Sequence[float], labels: Sequence[int]) -> float | None:
    if not scores or len(scores) != len(labels):
        return None
    return round(
        sum((float(s) - float(y)) ** 2 for s, y in zip(scores, labels, strict=True)) / len(scores),
        6,
    )


def compute_ece(
    scores: Sequence[float],
    labels: Sequence[int],
    *,
    num_bins: int = 10,
) -> float | None:
    """Compute 10-bin equal-width Expected Calibration Error (ECE) on [0, 1]."""
    if num_bins < 1:
        raise ValueError("ECE requires at least one bin")
    if not scores or len(scores) != len(labels):
        return None
    n = len(scores)
    bin_sums_p = [0.0] * num_bins
    bin_sums_y = [0.0] * num_bins
    bin_counts = [0] * num_bins
    for s, y in zip(scores, labels, strict=True):
        clipped = min(max(float(s), 0.0), 1.0)
        b_idx = min(num_bins - 1, int(clipped * num_bins))
        bin_sums_p[b_idx] += clipped
        bin_sums_y[b_idx] += float(y)
        bin_counts[b_idx] += 1
    ece = 0.0
    for cnt, sp, sy in zip(bin_counts, bin_sums_p, bin_sums_y, strict=True):
        if cnt > 0:
            ece += (cnt / n) * abs((sp / cnt) - (sy / cnt))
    return round(ece, 6)


def fit_platt_calibrator(
    scores: Sequence[float],
    labels: Sequence[int],
    *,
    source_model_id: str,
    calibrated_model_id: str,
    l2_strength: float = 1e-2,
    max_iter: int = 120,
    logit_eps: float = 1e-6,
) -> PlattCalibrator | None:
    """Fit deterministic L2-regularized Platt scaling strictly on calibration split."""
    n = len(scores)
    pos = sum(1 for y in labels if y == 1)
    neg = n - pos
    if len(labels) != n or any(y not in (0, 1) for y in labels):
        raise ValueError("Calibration requires one binary label per score")
    if any(not 0.0 <= score <= 1.0 for score in scores):
        raise ValueError("Calibration requires finite probabilities in [0, 1]")
    if n < 2 or pos == 0 or neg == 0:
        return None

    logits = [
        math.log(
            min(max(float(s), logit_eps), 1.0 - logit_eps)
            / (1.0 - min(max(float(s), logit_eps), 1.0 - logit_eps))
        )
        for s in scores
    ]
    # Initialize slope=1.0 and intercept from empirical base rate
    slope = 1.0
    intercept = math.log((pos + 0.5) / (neg + 0.5))

    def _sig(z: float) -> float:
        if z >= 35.0:
            return 1.0 - 1e-15
        if z <= -35.0:
            return 1e-15
        return 1.0 / (1.0 + math.exp(-z))

    # Damped Newton-Raphson for convex 2-parameter regularized logistic loss
    for _ in range(max_iter):
        g_s = l2_strength * (slope - 1.0)
        g_b = 0.0
        h_ss = l2_strength + 1e-6
        h_sb = 0.0
        h_bb = 1e-6
        for x, y in zip(logits, labels, strict=True):
            p = _sig(slope * x + intercept)
            diff = p - y
            w = max(p * (1.0 - p), 1e-9)
            g_s += diff * x
            g_b += diff
            h_ss += w * x * x
            h_sb += w * x
            h_bb += w
        det = h_ss * h_bb - h_sb * h_sb
        if abs(det) < 1e-12:
            break
        step_s = (h_bb * g_s - h_sb * g_b) / det
        step_b = (-h_sb * g_s + h_ss * g_b) / det
        # Damp large Newton steps for numerical stability
        step_norm = math.hypot(step_s, step_b)
        scale = min(1.0, 2.0 / step_norm) if step_norm > 2.0 else 1.0
        slope -= scale * step_s
        intercept -= scale * step_b
        if step_norm < 1e-7:
            break

    # Keep slope non-negative so calibration preserves score rank monotonicity
    if slope < 0.0:
        slope = 0.0
        intercept = math.log((pos + 0.5) / (neg + 0.5))

    return build_platt_calibrator(
        source_model_id=source_model_id,
        calibrated_model_id=calibrated_model_id,
        slope=slope,
        intercept=intercept,
        calibration_n=n,
        calibration_positives=pos,
        l2_strength=l2_strength,
        logit_eps=logit_eps,
    )


# ---------------------------------------------------------------------------
# Incident-level detection, TTD, and extended 9-subgroup evaluation
# ---------------------------------------------------------------------------


def _build_subgroup_context(
    run: DatasetReleaseRun,
) -> dict[str, set[tuple[str, str]]]:
    """Build evaluation-only subgroup membership sets for VPN, mobile, travel, and familiar device."""
    familiar_device_inc_keys = {
        (inc.tenant_id, eid)
        for inc in run.incident_labels
        if inc.pair_role == "incident" and inc.uses_familiar_device
        for eid in inc.event_ids
    }
    valid_travel_benign_keys = {
        (inc.tenant_id, eid)
        for inc in run.incident_labels
        if inc.pair_role == "benign_lookalike" and inc.has_travel_without_fraud
        for eid in inc.event_ids
    }
    mobile_lookalike_keys = {
        (inc.tenant_id, eid)
        for inc in run.incident_labels
        if inc.pair_role == "benign_lookalike"
        and "mobile" in inc.provenance.scenario_name.lower()
        for eid in inc.event_ids
    }
    # Sessions carrying a Mobile Carrier PoP network endpoint observation
    mobile_sessions: set[tuple[str, str]] = set()
    for ev in run.observable_events:
        if (
            isinstance(ev, ObservationRecord)
            and ev.event_type == "network.endpoint"
            and ev.endpoint_label
            and "mobile carrier" in ev.endpoint_label.lower()
            and ev.session_ref is not None
        ):
            mobile_sessions.add((ev.tenant_id, ev.session_ref))

    # Evaluation-only Phase 06 normal_travel / rail / air cohort subjects
    travel_cohort_subjects: set[tuple[str, str]] = {
        (tr.tenant_id, tr.subject_ref)
        for tr in run.simulation_truth_records
        if (
            "normal_travel" in tr.scenario_name
            or "rail_intercity" in tr.scenario_name
            or "air_commercial" in tr.scenario_name
        )
    }
    return {
        "familiar_device_inc_keys": familiar_device_inc_keys,
        "valid_travel_benign_keys": valid_travel_benign_keys,
        "mobile_lookalike_keys": mobile_lookalike_keys,
        "mobile_sessions": mobile_sessions,
        "travel_cohort_subjects": travel_cohort_subjects,
    }


def compute_extended_subgroups(
    vectors: Sequence[PointInTimeFeatureVector],
    scores: Sequence[float],
    labels: Sequence[int],
    context: dict[str, set[tuple[str, str]]],
    threshold: float,
    protocol: BenchmarkProtocolConfig,
    seed_salt: int,
) -> tuple[ExtendedSubgroupMetric, ...]:
    """Compute all 9 Phase 16 subgroup audits with explicit denominators, CIs, and support flags."""
    buckets: dict[str, list[int]] = {name: [] for name in EXTENDED_SUBGROUP_ORDER}
    familiar_keys = context["familiar_device_inc_keys"]
    valid_travel_keys = context["valid_travel_benign_keys"]
    mobile_keys = context["mobile_lookalike_keys"]
    mobile_sessions = context["mobile_sessions"]
    travel_subjects = context["travel_cohort_subjects"]

    for i, vec in enumerate(vectors):
        ev_key = (vec.tenant_id, vec.event_id)
        sess_key = (vec.tenant_id, vec.session_ref) if vec.session_ref is not None else None
        subj_key = (vec.tenant_id, vec.subject_ref)

        if vec.proxy_signal_code in ("possible", "confirmed") and vec.network_endpoint_seen_before:
            buckets["established_vpn_users"].append(i)
        if vec.proxy_signal_code in ("possible", "confirmed"):
            buckets["vpn_proxy_flagged_sessions"].append(i)
        is_mobile = (
            ev_key in mobile_keys
            or (sess_key is not None and sess_key in mobile_sessions)
            or (
                vec.physical_position_present
                and (
                    (vec.physical_confidence is not None and vec.physical_confidence < 0.80)
                    or (
                        vec.physical_precision_meters is not None
                        and vec.physical_precision_meters >= 350.0
                    )
                )
            )
        )
        if is_mobile:
            buckets["mobile_network_users"].append(i)
        if ev_key in valid_travel_keys:
            buckets["valid_travel_without_fraud"].append(i)
        is_obs_travel = (
            ev_key in valid_travel_keys
            or vec.implied_min_physical_speed_mps is not None
            or (subj_key in travel_subjects and vec.physical_position_present)
        )
        if is_obs_travel:
            buckets["observed_legitimate_travel"].append(i)
        if not vec.physical_position_present:
            buckets["missing_gps"].append(i)
        if vec.is_cold_start:
            buckets["low_history_cold_start"].append(i)
        if ev_key in familiar_keys:
            buckets["familiar_device_compromise"].append(i)
        if vec.new_beneficiary_flag is True:
            buckets["new_beneficiary_transfers"].append(i)

    results: list[ExtendedSubgroupMetric] = []
    for s_idx, name in enumerate(EXTENDED_SUBGROUP_ORDER):
        indices = buckets[name]
        elig = len(indices)
        pos_n = sum(1 for i in indices if labels[i] == 1)
        pos_hit = sum(1 for i in indices if labels[i] == 1 and scores[i] >= threshold)
        legit_indices = [i for i in indices if labels[i] == 0]
        legit_n = len(legit_indices)
        legit_flags = [1 if scores[i] >= threshold else 0 for i in legit_indices]
        legit_subjs = [f"{vectors[i].tenant_id}:{vectors[i].subject_ref}" for i in legit_indices]
        chal_n = sum(legit_flags)
        fcr = round(chal_n / legit_n, 6) if legit_n > 0 else None
        fcr_ci = (
            _bootstrap_rate_ci(
                legit_flags,
                legit_subjs,
                replicates=protocol.bootstrap_replicates,
                seed=protocol.bootstrap_seed + seed_salt + (s_idx + 1) * 19,
                confidence_level=protocol.confidence_level,
                sampling_unit=protocol.independent_sampling_unit,
            )
            if legit_n > 0
            else None
        )
        unsup_parts: list[str] = []
        if elig == 0:
            unsup_parts.append("empty subgroup (0 eligible events)")
        else:
            if legit_n == 0:
                unsup_parts.append("0 benign events (FCR unsupported)")
            if pos_n == 0:
                unsup_parts.append("0 positive events (recall unsupported)")
        results.append(
            ExtendedSubgroupMetric(
                subgroup_name=name,
                eligible_events=elig,
                positive_events=pos_n,
                legitimate_events=legit_n,
                challenged_legitimate_events=chal_n,
                false_challenge_rate=fcr,
                false_challenge_rate_ci=fcr_ci,
                positive_recall=round(pos_hit / pos_n, 6) if pos_n > 0 else None,
                coverage=1.0 if elig > 0 else 0.0,
                supported_for_fcr=legit_n > 0,
                supported_for_recall=pos_n > 0,
                unsupported_reason="; ".join(unsup_parts) if unsup_parts else None,
            )
        )
    return tuple(results)


def compute_incident_detection_summary(
    slice_name: str,
    incident_labels: Sequence[IncidentLabelRecord],
    slice_event_keys: set[tuple[str, str]],
    score_by_tenant_event: dict[tuple[str, str], tuple[float, datetime]],
    threshold: float,
) -> IncidentDetectionSummary:
    """Compute episode-level recall, missed incidents, and mean/median time to detection."""
    eligible_eps = [
        inc
        for inc in incident_labels
        if inc.pair_role == "incident"
        and any((inc.tenant_id, eid) in slice_event_keys for eid in inc.event_ids)
    ]
    total = len(eligible_eps)
    detected = 0
    delays: list[float] = []
    for inc in eligible_eps:
        det_times: list[datetime] = []
        for eid in inc.event_ids:
            key = (inc.tenant_id, eid)
            if key not in slice_event_keys or key not in score_by_tenant_event:
                continue
            sc, avail_at = score_by_tenant_event[key]
            if sc >= threshold:
                det_times.append(avail_at)
        if det_times:
            detected += 1
            delays.append(max(0.0, (min(det_times) - inc.window_start).total_seconds()))
    return IncidentDetectionSummary(
        slice_name=slice_name,
        total_episodes=total,
        detected_episodes=detected,
        missed_episodes=total - detected,
        episode_recall=round(detected / total, 6) if total > 0 else None,
        mean_ttd_seconds=round(sum(delays) / len(delays), 3) if delays else None,
        median_ttd_seconds=round(statistics.median(delays), 3) if delays else None,
    )


def select_validation_matched_recall_threshold(
    val_scores: Sequence[float],
    val_vectors: Sequence[PointInTimeFeatureVector],
    incident_labels: Sequence[IncidentLabelRecord],
    *,
    target_episode_recall: float,
) -> tuple[float, float]:
    """Choose strictly on VALIDATION the highest threshold achieving >= target_episode_recall.

    Returns ``(threshold, achieved_validation_episode_recall)``. If no threshold can reach
    the exact target, selects the threshold closest to target with fewest alerts.
    """
    val_keys = {(v.tenant_id, v.event_id) for v in val_vectors}
    score_by_ev = {
        (v.tenant_id, v.event_id): (float(s), v.available_at)
        for v, s in zip(val_vectors, val_scores, strict=True)
    }
    eligible_eps = [
        inc
        for inc in incident_labels
        if inc.pair_role == "incident"
        and any((inc.tenant_id, eid) in val_keys for eid in inc.event_ids)
    ]
    if not eligible_eps:
        return 1.000001, 0.0

    # Each episode is detected at threshold T iff max_score_in_episode >= T
    ep_max_scores: list[float] = []
    for inc in eligible_eps:
        sc_vals = [
            score_by_ev[(inc.tenant_id, eid)][0]
            for eid in inc.event_ids
            if (inc.tenant_id, eid) in val_keys and (inc.tenant_id, eid) in score_by_ev
        ]
        if sc_vals:
            ep_max_scores.append(max(sc_vals))
    if not ep_max_scores:
        return 1.000001, 0.0

    candidate_thresholds = sorted({*ep_max_scores, 1.000001}, reverse=True)
    total_eps = len(ep_max_scores)

    # First try highest threshold achieving >= target_episode_recall (minimizes false alerts)
    best_meeting: tuple[float, float] | None = None
    best_closest: tuple[float, float, float] | None = None
    for thr in candidate_thresholds:
        det = sum(1 for ms in ep_max_scores if ms >= thr)
        rec = det / total_eps
        if rec + 1e-9 >= target_episode_recall:
            best_meeting = (thr, round(rec, 6))
            break
        gap = abs(rec - target_episode_recall)
        cand = (-gap, rec, thr)
        if best_closest is None or cand > best_closest:
            best_closest = cand

    if best_meeting is not None:
        return best_meeting
    assert best_closest is not None
    return best_closest[2], round(best_closest[1], 6)


# ---------------------------------------------------------------------------
# Latency helper (p50, p95, p99 single-event CPU timing)
# ---------------------------------------------------------------------------


def _latency_percentiles_us(latencies: list[float]) -> tuple[float, float, float]:
    if not latencies:
        return 0.0, 0.0, 0.0
    ordered = sorted(latencies)
    n = len(ordered)
    p50 = statistics.median(ordered)
    p95 = ordered[min(n - 1, int(0.95 * (n - 1)))]
    p99 = ordered[min(n - 1, int(0.99 * (n - 1)))]
    return round(p50, 2), round(p95, 2), round(p99, 2)


# ---------------------------------------------------------------------------
# Variant-specific TCN trainer & scorer for location-uncertainty ablation
# ---------------------------------------------------------------------------


def _train_variant_tcn(
    train_x: np.ndarray,
    train_targets: np.ndarray,
    val_x: np.ndarray,
    val_targets: np.ndarray,
    *,
    input_dim: int,
    config: SequenceModelConfig,
    seed: int,
) -> tuple[CausalTcnClassifier, float, float, float, float, float, float]:
    """Train CausalTcnClassifier on projected ablation channels and check causal invariance."""
    _set_deterministic_cpu(seed, config.cpu_threads)
    model = CausalTcnClassifier(
        input_dim=input_dim,
        channels=config.tcn_channels,
        kernel_size=config.tcn_kernel_size,
        dilations=config.tcn_dilations,
        dropout=config.tcn_dropout,
        num_threat_labels=len(THREAT_LABEL_ORDER),
    )
    optimizer = torch.optim.AdamW(
        model.parameters(),
        lr=config.tcn_learning_rate,
        weight_decay=config.weight_decay,
    )

    n_train = train_x.shape[0]
    pos_counts = train_targets.sum(axis=0)
    neg_counts = np.maximum(n_train - pos_counts, 1.0)
    pos_weights_arr = np.where(
        pos_counts > 0,
        np.clip(neg_counts / np.maximum(pos_counts, 1.0), 1.0, 25.0),
        1.0,
    ).astype(np.float32)
    pos_weight_t = torch.from_numpy(pos_weights_arr)
    active_head_mask = torch.from_numpy(
        np.array(
            [1.0] + [1.0 if pos_counts[j] > 0 else 0.0 for j in range(1, train_targets.shape[1])],
            dtype=np.float32,
        )
    )

    def _batch_loss(x_np: np.ndarray, y_np: np.ndarray) -> torch.Tensor:
        logits = model(torch.from_numpy(x_np))
        y_t = torch.from_numpy(y_np)
        raw = F.binary_cross_entropy_with_logits(
            logits, y_t, pos_weight=pos_weight_t, reduction="none"
        )
        weighted = raw * active_head_mask.unsqueeze(0)
        return weighted.sum(dim=1).mean() / active_head_mask.sum()

    rng = np.random.default_rng(seed)
    tracemalloc.start()
    t0 = time.perf_counter()

    model.eval()
    with torch.no_grad():
        init_loss = float(
            _batch_loss(train_x[: min(512, n_train)], train_targets[: min(512, n_train)]).item()
        )
    final_train_loss = init_loss

    for _epoch in range(config.tcn_epochs):
        model.train()
        order = rng.permutation(n_train)
        epoch_losses: list[float] = []
        for start in range(0, n_train, config.batch_size):
            idx = order[start : start + config.batch_size]
            optimizer.zero_grad(set_to_none=True)
            loss = _batch_loss(train_x[idx], train_targets[idx])
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), max_norm=2.0)
            optimizer.step()
            epoch_losses.append(float(loss.item()))
        if epoch_losses:
            final_train_loss = sum(epoch_losses) / len(epoch_losses)

    fit_wall_s = time.perf_counter() - t0
    _, peak_b = tracemalloc.get_traced_memory()
    tracemalloc.stop()

    model.eval()
    with torch.no_grad():
        val_loss = float(_batch_loss(val_x, val_targets).item()) if val_x.shape[0] > 0 else 0.0
        # Carried-forward Phase 14 check: single-channel future perturbation invariance
        sample_x = torch.from_numpy(val_x[: min(8, val_x.shape[0])].copy())
        if sample_x.shape[0] > 0 and sample_x.shape[1] >= 4:
            mid = sample_x.shape[1] // 2
            pert_x = sample_x.clone()
            pert_x[:, mid:, 0] += 9.5
            orig_pref = model.forward_sequence_logits(sample_x)[:, :mid, :]
            pert_pref = model.forward_sequence_logits(pert_x)[:, :mid, :]
            causal_max_diff = float((orig_pref - pert_pref).abs().max().item())
        else:
            raise ValueError("Insufficient validation history for ablation causality audit")

    return (
        model,
        round(init_loss, 6),
        round(final_train_loss, 6),
        round(val_loss, 6),
        round(fit_wall_s, 4),
        round(peak_b / (1024.0 * 1024.0), 3),
        causal_max_diff,
    )


def _score_variant_tcn(
    model: CausalTcnClassifier,
    x_np: np.ndarray,
    *,
    batch_size: int = 128,
) -> tuple[list[float], np.ndarray]:
    model.eval()
    n = x_np.shape[0]
    if n == 0:
        return [], np.zeros((0, 1 + len(THREAT_LABEL_ORDER)), dtype=np.float32)
    chunks: list[np.ndarray] = []
    with torch.no_grad():
        for start in range(0, n, batch_size):
            sl = slice(start, min(start + batch_size, n))
            probs = torch.sigmoid(model(torch.from_numpy(x_np[sl]))).numpy()
            chunks.append(probs)
    all_probs = np.concatenate(chunks, axis=0)
    return [round(float(v), 6) for v in all_probs[:, 0].tolist()], all_probs


# ---------------------------------------------------------------------------
# Phase 16 Evaluation Result Contracts (_evaluation_only = True)
# ---------------------------------------------------------------------------


class FoldModelRecord(ContractModel):
    """Complete evaluation record for one candidate (or neural seed) on one confirmatory fold."""

    fold_name: str
    model_id: str
    implementation_revision: str
    model_family: str
    score_semantics: Phase16ScoreSemantics
    seed: int | None = None
    is_representative: bool = True
    selected_params_summary: str
    selected_threshold: float = Field(ge=0.0, le=1.000001)
    artifact_sha256: Sha256Hex
    fit_wall_seconds: float = Field(ge=0.0)
    tracemalloc_peak_mib: float | None = Field(default=None, ge=0.0)
    process_peak_rss_mib: float = Field(ge=0.0)
    latency_p50_us: float = Field(ge=0.0)
    latency_p95_us: float = Field(ge=0.0)
    latency_p99_us: float = Field(ge=0.0)
    initial_train_loss: float | None = None
    final_train_loss: float | None = None
    final_validation_loss: float | None = None
    causal_perturbation_max_diff: float | None = None
    validation_metrics: BinaryBenchmarkMetrics
    calibration_metrics: BinaryBenchmarkMetrics
    test_metrics: BinaryBenchmarkMetrics
    test_incident_summary: IncidentDetectionSummary
    reserved_metrics: BinaryBenchmarkMetrics
    reserved_incident_summary: IncidentDetectionSummary
    unseen_scenario_metrics: BinaryBenchmarkMetrics
    unseen_scenario_incident_summary: IncidentDetectionSummary
    non_train_eval_metrics: BinaryBenchmarkMetrics
    non_train_incident_summary: IncidentDetectionSummary
    transfer_metrics: BinaryBenchmarkMetrics | None = None
    transfer_incident_summary: IncidentDetectionSummary | None = None
    per_incident_family: Annotated[tuple[PerIncidentFamilyMetric, ...], BeforeValidator(_to_tuple)]
    non_train_subgroups: Annotated[tuple[ExtendedSubgroupMetric, ...], BeforeValidator(_to_tuple)]
    transfer_subgroups: Annotated[
        tuple[ExtendedSubgroupMetric, ...], BeforeValidator(_to_tuple)
    ] = ()
    calibration_test: CalibrationAssessment
    calibration_transfer: CalibrationAssessment | None = None
    budget_breaches: Annotated[tuple[str, ...], BeforeValidator(_to_tuple)] = ()
    per_threat_pr_auc: dict[str, float | None] = Field(default_factory=dict)


class AblationSeedRecord(ContractModel):
    """One seed run of one location-uncertainty ablation variant (A/B/C/D1/D2)."""

    variant_id: AblationVariantId
    model_id: str
    input_dim: int
    seed: int
    is_representative: bool = False
    parameter_count: int
    fit_wall_seconds: float
    initial_train_loss: float
    final_train_loss: float
    final_validation_loss: float
    causal_perturbation_max_diff: float
    budget_threshold: float
    validation_metrics: BinaryBenchmarkMetrics
    test_metrics: BinaryBenchmarkMetrics
    test_incident_summary: IncidentDetectionSummary
    unseen_scenario_metrics: BinaryBenchmarkMetrics
    unseen_scenario_incident_summary: IncidentDetectionSummary
    unseen_coordinated_head_pr_auc: float | None = None
    non_train_eval_metrics: BinaryBenchmarkMetrics
    non_train_incident_summary: IncidentDetectionSummary
    non_train_subgroups_at_budget: Annotated[
        tuple[ExtendedSubgroupMetric, ...], BeforeValidator(_to_tuple)
    ]
    transfer_metrics: BinaryBenchmarkMetrics
    transfer_incident_summary: IncidentDetectionSummary
    transfer_subgroups_at_budget: Annotated[
        tuple[ExtendedSubgroupMetric, ...], BeforeValidator(_to_tuple)
    ]
    matched_recall_non_train: MatchedRecallComparison
    matched_recall_transfer: MatchedRecallComparison
    budget_breaches: Annotated[tuple[str, ...], BeforeValidator(_to_tuple)] = ()


class LocationUncertaintyExperimentResult(ContractModel):
    """Complete Phase 16 focused location-uncertainty ablation result."""

    _evaluation_only: ClassVar[bool] = True

    host_model_id: str = CAUSAL_TCN_MODEL_ID
    host_model_justification: str
    leakage_audit: AblationLeakageAuditResult
    target_validation_episode_recall: float
    variant_seed_runs: Annotated[tuple[AblationSeedRecord, ...], BeforeValidator(_to_tuple)]
    t07_satisfied_items: Annotated[tuple[str, ...], BeforeValidator(_to_tuple)]
    t07_deferred_items: Annotated[tuple[str, ...], BeforeValidator(_to_tuple)]
    phase14_carried_checks_summary: str


class Phase16ConfirmatoryResult(ContractModel):
    """Evaluation-only complete Phase 16 confirmatory validation, ablation, and selection result."""

    _evaluation_only: ClassVar[bool] = True

    protocol_version: str = PHASE16_PROTOCOL_VERSION
    protocol_id: str = PHASE16_PROTOCOL_ID
    dataset_c_id: str
    dataset_c_manifest_sha256: Sha256Hex
    dataset_d_id: str
    dataset_d_manifest_sha256: Sha256Hex
    geography_dataset_version_id: str
    offline_online_parity_verified: bool
    t06_future_invariance_verified: bool
    sanity_check_all_passed: bool
    support_gate_report: SupportGateReport
    fold_records: Annotated[tuple[FoldModelRecord, ...], BeforeValidator(_to_tuple)]
    location_uncertainty_experiment: LocationUncertaintyExperimentResult
    selection_decisions: Annotated[
        tuple[CandidateSelectionDecision, ...], BeforeValidator(_to_tuple)
    ]
    selection_gate_status: Literal["PROMOTED_FOR_LAB", "BLOCKED"]
    promoted_model_id: str | None = None
    frozen_lab_manifest: FrozenLabCandidateManifest | None = None
    blocking_reasons: Annotated[tuple[str, ...], BeforeValidator(_to_tuple)] = ()
    evaluation_register: ModelEvaluationRegister
    result_sha256: Sha256Hex


# ---------------------------------------------------------------------------
# Internal helpers for 5-model fitting & evaluation on one fold
# ---------------------------------------------------------------------------


def _build_multilabel_map(run: DatasetReleaseRun) -> dict[tuple[str, str, str], list[float]]:
    threat_index = {name: i for i, name in enumerate(THREAT_LABEL_ORDER)}
    out: dict[tuple[str, str, str], list[float]] = {}
    for lbl in run.event_labels:
        if lbl.provenance.pair_role == "incident":
            k = (lbl.tenant_id, lbl.source, lbl.event_id)
            row_y = out.setdefault(k, [0.0] * (1 + len(THREAT_LABEL_ORDER)))
            row_y[0] = 1.0
            for th in lbl.threat_labels:
                if th in threat_index:
                    row_y[1 + threat_index[th]] = 1.0
    return out


def _targets_for(
    rows: Sequence[tuple[tuple[str, str, str], PointInTimeFeatureVector, int, str]],
    ml_map: dict[tuple[str, str, str], list[float]],
) -> np.ndarray:
    out = np.zeros((len(rows), 1 + len(THREAT_LABEL_ORDER)), dtype=np.float32)
    for i, r in enumerate(rows):
        ml = ml_map.get(r[0])
        if ml is not None:
            out[i] = ml
    return out


def _pick_representative_seed(records: Sequence[FoldModelRecord]) -> int:
    """Pick median validation AP representative (ties broken by val F1 then seed order)."""
    ranked = sorted(
        records,
        key=lambda r: (r.validation_metrics.pr_auc, r.validation_metrics.f1, r.seed or 0),
    )
    rep = ranked[len(ranked) // 2]
    assert rep.seed is not None
    return rep.seed


def _evaluate_fold_five_models(
    *,
    fold_name: str,
    primary_run: DatasetReleaseRun,
    primary_feat_map: dict[tuple[str, str, str], PointInTimeFeatureVector],
    primary_subgroup_ctx: dict[str, set[tuple[str, str]]],
    by_region: bool,
    transfer_run: DatasetReleaseRun | None,
    transfer_feat_map: dict[tuple[str, str, str], PointInTimeFeatureVector] | None,
    transfer_subgroup_ctx: dict[str, set[tuple[str, str]]] | None,
    protocol: BenchmarkProtocolConfig,
    seq_config: SequenceModelConfig,
) -> tuple[
    list[FoldModelRecord],
    dict[str, dict[str, Any]],  # freeze payload by model_id (only populated for C-customer)
]:
    """Fit and evaluate all 5 registered candidates on one confirmatory fold."""
    combined_feats = dict(primary_feat_map)
    if transfer_feat_map is not None:
        combined_feats.update(transfer_feat_map)

    holdout_name = "unseen_region_holdout" if by_region else "customer_disjoint_holdout"
    # Build slices without re-running feature extraction on transfer_run
    assigned = _evaluation_slices(
        primary_run,
        dict(primary_feat_map),
        by_region=by_region,
        new_population=None,
    )
    if transfer_run is not None:
        assert transfer_feat_map is not None
        transfer_positives = {
            (lbl.tenant_id, lbl.source, lbl.event_id)
            for lbl in transfer_run.event_labels
            if lbl.provenance.pair_role == "incident"
        }
        t_rows: list[tuple[tuple[str, str, str], PointInTimeFeatureVector, int, str]] = []
        for ev, assign in zip(
            transfer_run.observable_events,
            transfer_run.event_partition_assignments,
            strict=True,
        ):
            key = (ev.tenant_id, ev.source, ev.event_id)
            if assign[:3] != key:
                raise ValueError("Mismatched transfer event partition key")
            if assign[3] != "test":
                continue
            vec = transfer_feat_map[key]
            t_rows.append((key, vec, int(key in transfer_positives), f"{vec.tenant_id}:{vec.subject_ref}"))
        t_rows.sort(key=lambda r: (r[1].occurred_at, r[1].available_at, r[0]))
        assigned["new_seed_holdout"] = t_rows

    train_rows = assigned["train"]
    val_rows = assigned["validation"]
    cal_rows = assigned["calibration"]
    test_rows = assigned["test"]
    res_rows = assigned[holdout_name]
    unseen_rows = assigned["unseen_scenario_holdout"]
    nt_rows = assigned["non_train_eval"]
    tr_rows = assigned.get("new_seed_holdout")

    train_vecs = [r[1] for r in train_rows]
    train_lbls = [r[2] for r in train_rows]
    benign_train_vecs = [r[1] for r in train_rows if r[2] == 0]
    val_vecs = [r[1] for r in val_rows]
    val_lbls = [r[2] for r in val_rows]
    cal_lbls = [r[2] for r in cal_rows]
    test_vecs = [r[1] for r in test_rows]
    test_lbls = [r[2] for r in test_rows]
    nt_vecs = [r[1] for r in nt_rows]
    nt_lbls = [r[2] for r in nt_rows]
    tr_vecs = [r[1] for r in tr_rows] if tr_rows is not None else None
    tr_lbls = [r[2] for r in tr_rows] if tr_rows is not None else None

    def _package_record(
        *,
        model_id: str,
        revision: str,
        family: str,
        score_sem: Phase16ScoreSemantics,
        seed: int | None,
        params_desc: str,
        threshold: float,
        artifact_sha: str,
        fit_s: float,
        tracemalloc_mib: float | None,
        lat_tuple: tuple[float, float, float],
        val_sc: Sequence[float],
        cal_sc: Sequence[float],
        test_sc: Sequence[float],
        res_sc: Sequence[float],
        unseen_sc: Sequence[float],
        nt_sc: Sequence[float],
        tr_sc: Sequence[float] | None,
        salt: int,
        init_loss: float | None = None,
        fin_loss: float | None = None,
        val_loss: float | None = None,
        causal_diff: float | None = None,
        per_threat: dict[str, float | None] | None = None,
    ) -> tuple[FoldModelRecord, PlattCalibrator | None]:
        is_prob = score_sem in ("uncalibrated_probability", "calibrated_probability")
        val_m = _compute_slice_metrics(
            "validation", val_sc, val_lbls, [r[3] for r in val_rows],
            threshold=threshold, compute_brier=is_prob, protocol=protocol, seed_salt=salt + 1,
        )
        cal_m = _compute_slice_metrics(
            "calibration", cal_sc, cal_lbls, [r[3] for r in cal_rows],
            threshold=threshold, compute_brier=is_prob, protocol=protocol, seed_salt=salt + 2,
        )
        test_m = _compute_slice_metrics(
            "test", test_sc, test_lbls, [r[3] for r in test_rows],
            threshold=threshold, compute_brier=is_prob, protocol=protocol, seed_salt=salt + 3,
        )
        res_m = _compute_slice_metrics(
            holdout_name, res_sc, [r[2] for r in res_rows], [r[3] for r in res_rows],
            threshold=threshold, compute_brier=is_prob, protocol=protocol, seed_salt=salt + 4,
        )
        unseen_m = _compute_slice_metrics(
            "unseen_scenario_holdout", unseen_sc, [r[2] for r in unseen_rows], [r[3] for r in unseen_rows],
            threshold=threshold, compute_brier=is_prob, protocol=protocol, seed_salt=salt + 5,
        )
        nt_m = _compute_slice_metrics(
            "non_train_eval", nt_sc, nt_lbls, [r[3] for r in nt_rows],
            threshold=threshold, compute_brier=is_prob, protocol=protocol, seed_salt=salt + 6,
        )
        tr_m = (
            _compute_slice_metrics(
                "new_seed_holdout", tr_sc, tr_lbls, [r[3] for r in tr_rows],
                threshold=threshold, compute_brier=is_prob, protocol=protocol, seed_salt=salt + 7,
            )
            if (tr_sc is not None and tr_rows is not None and tr_lbls is not None)
            else None
        )

        def _inc_sum(name: str, run: DatasetReleaseRun, rows_arg, scores_arg) -> IncidentDetectionSummary:
            keys_set = {(r[1].tenant_id, r[1].event_id) for r in rows_arg}
            sc_map = {
                (r[1].tenant_id, r[1].event_id): (float(s), r[1].available_at)
                for r, s in zip(rows_arg, scores_arg, strict=True)
            }
            return compute_incident_detection_summary(
                name, run.incident_labels, keys_set, sc_map, threshold
            )

        test_inc = _inc_sum("test", primary_run, test_rows, test_sc)
        res_inc = _inc_sum(holdout_name, primary_run, res_rows, res_sc)
        unseen_inc = _inc_sum("unseen_scenario_holdout", primary_run, unseen_rows, unseen_sc)
        nt_inc = _inc_sum("non_train_eval", primary_run, nt_rows, nt_sc)
        tr_inc = (
            _inc_sum("new_seed_holdout", transfer_run, tr_rows, tr_sc)
            if (transfer_run is not None and tr_rows is not None and tr_sc is not None)
            else None
        )

        nt_keys = {(v.tenant_id, v.event_id) for v in nt_vecs}
        nt_sc_map = {
            (v.tenant_id, v.event_id): (float(s), v.available_at)
            for v, s in zip(nt_vecs, nt_sc, strict=True)
        }
        fam_metrics = _compute_per_incident_family(
            primary_run.incident_labels, nt_keys, nt_sc_map, threshold
        )
        nt_subs = compute_extended_subgroups(
            nt_vecs, nt_sc, nt_lbls, primary_subgroup_ctx, threshold, protocol, salt + 30
        )
        tr_subs = (
            compute_extended_subgroups(
                tr_vecs, tr_sc, tr_lbls, transfer_subgroup_ctx, threshold, protocol, salt + 60
            )
            if (
                tr_vecs is not None
                and tr_sc is not None
                and tr_lbls is not None
                and transfer_subgroup_ctx is not None
            )
            else ()
        )

        # Calibration audit (dedicated calibration split only)
        cal_pos = sum(1 for y in cal_lbls if y == 1)
        cal_neg = len(cal_lbls) - cal_pos
        calibrator: PlattCalibrator | None = None
        if not is_prob:
            cal_test = CalibrationAssessment(
                model_id=model_id,
                slice_name="test",
                score_semantics=score_sem,
                calibration_supported=False,
                calibration_positive_count=cal_pos,
                calibration_negative_count=cal_neg,
                note=(
                    f"Score semantics are '{score_sem}' (non-probability score); "
                    "Brier score, ECE, and probability calibration are inapplicable."
                ),
            )
            cal_tr = (
                CalibrationAssessment(
                    model_id=model_id,
                    slice_name="new_seed_holdout",
                    score_semantics=score_sem,
                    calibration_supported=False,
                    calibration_positive_count=cal_pos,
                    calibration_negative_count=cal_neg,
                    note=(
                        f"Score semantics are '{score_sem}' (non-probability score); "
                        "Brier score, ECE, and probability calibration are inapplicable."
                    ),
                )
                if tr_m is not None
                else None
            )
        else:
            cal_id = (
                CALIBRATED_LOGREG_MODEL_ID
                if model_id == TABULAR_BASELINE_MODEL_ID
                else CALIBRATED_TCN_MODEL_ID
            )
            calibrator = fit_platt_calibrator(
                cal_sc, cal_lbls, source_model_id=model_id, calibrated_model_id=cal_id
            )
            # Rounded Platt scores can merge opposite sides of the raw decision boundary.
            # G2-G4 are measured on raw alerts, so only freeze an equivalent operating point.
            if calibrator is not None and threshold <= 1.0:
                mapped = calibrator.calibrate_score(threshold)
                threshold_preserved = all(
                    (score >= threshold) == (calibrator.calibrate_score(score) >= mapped)
                    for scores in (val_sc, test_sc, nt_sc, tr_sc)
                    if scores is not None
                    for score in scores
                )
            else:
                threshold_preserved = True
            raw_brier_t = compute_brier_score(test_sc, test_lbls)
            raw_ece_t = compute_ece(test_sc, test_lbls)
            if calibrator is not None:
                cal_test_sc = calibrator.calibrate_batch(test_sc)
                cal_brier_t = compute_brier_score(cal_test_sc, test_lbls)
                cal_ece_t = compute_ece(cal_test_sc, test_lbls)
                mapped_thr = (
                    1.000001 if threshold > 1.0 else calibrator.calibrate_score(threshold)
                )
                cal_test = CalibrationAssessment(
                    model_id=model_id,
                    slice_name="test",
                    score_semantics=score_sem,
                    calibration_supported=True,
                    calibration_positive_count=cal_pos,
                    calibration_negative_count=cal_neg,
                    raw_brier_score=raw_brier_t,
                    raw_ece_10bin=raw_ece_t,
                    calibrated_brier_score=cal_brier_t,
                    calibrated_ece_10bin=cal_ece_t,
                    calibrator_sha256=calibrator.artifact_sha256,
                    calibrated_threshold=mapped_thr if threshold_preserved else None,
                    note=(
                        f"Platt calibrator fitted strictly on calibration split (n={len(cal_lbls)}, "
                        f"pos={cal_pos}); slope={calibrator.slope:.4f}, intercept={calibrator.intercept:.4f}."
                    ),
                )
            else:
                cal_test = CalibrationAssessment(
                    model_id=model_id,
                    slice_name="test",
                    score_semantics=score_sem,
                    calibration_supported=False,
                    calibration_positive_count=cal_pos,
                    calibration_negative_count=cal_neg,
                    raw_brier_score=raw_brier_t,
                    raw_ece_10bin=raw_ece_t,
                    note="Calibration split lacked both classes; raw scores remain uncalibrated.",
                )

            if tr_sc is not None and tr_lbls is not None:
                raw_brier_tr = compute_brier_score(tr_sc, tr_lbls)
                raw_ece_tr = compute_ece(tr_sc, tr_lbls)
                if calibrator is not None:
                    cal_tr_sc = calibrator.calibrate_batch(tr_sc)
                    cal_brier_tr = compute_brier_score(cal_tr_sc, tr_lbls)
                    cal_ece_tr = compute_ece(cal_tr_sc, tr_lbls)
                    mapped_thr_tr = (
                        1.000001 if threshold > 1.0 else calibrator.calibrate_score(threshold)
                    )
                    cal_tr = CalibrationAssessment(
                        model_id=model_id,
                        slice_name="new_seed_holdout",
                        score_semantics=score_sem,
                        calibration_supported=True,
                        calibration_positive_count=cal_pos,
                        calibration_negative_count=cal_neg,
                        raw_brier_score=raw_brier_tr,
                        raw_ece_10bin=raw_ece_tr,
                        calibrated_brier_score=cal_brier_tr,
                        calibrated_ece_10bin=cal_ece_tr,
                        calibrator_sha256=calibrator.artifact_sha256,
                        calibrated_threshold=mapped_thr_tr if threshold_preserved else None,
                        note="Frozen calibration-split Platt calibrator applied to C->D transfer.",
                    )
                else:
                    cal_tr = CalibrationAssessment(
                        model_id=model_id,
                        slice_name="new_seed_holdout",
                        score_semantics=score_sem,
                        calibration_supported=False,
                        calibration_positive_count=cal_pos,
                        calibration_negative_count=cal_neg,
                        raw_brier_score=raw_brier_tr,
                        raw_ece_10bin=raw_ece_tr,
                        note="Calibration split lacked both classes; transfer scores remain uncalibrated.",
                    )
            else:
                cal_tr = None

        breaches: list[str] = []
        limit = protocol.max_alerts_per_1000_benign + 1e-9
        for s_label, m_obj in (
            ("validation", val_m),
            ("test", test_m),
            (holdout_name, res_m),
            ("non_train_eval", nt_m),
            ("new_seed_holdout", tr_m),
        ):
            if m_obj is not None and m_obj.alerts_per_1000_benign > limit:
                breaches.append(f"{s_label}={m_obj.alerts_per_1000_benign:.2f}/1k")

        rec = FoldModelRecord(
            fold_name=fold_name,
            model_id=model_id,
            implementation_revision=revision,
            model_family=family,
            score_semantics=score_sem,
            seed=seed,
            is_representative=True,
            selected_params_summary=params_desc,
            selected_threshold=threshold,
            artifact_sha256=artifact_sha,
            fit_wall_seconds=round(fit_s, 4),
            tracemalloc_peak_mib=tracemalloc_mib,
            process_peak_rss_mib=_process_rss_mib(),
            latency_p50_us=lat_tuple[0],
            latency_p95_us=lat_tuple[1],
            latency_p99_us=lat_tuple[2],
            initial_train_loss=init_loss,
            final_train_loss=fin_loss,
            final_validation_loss=val_loss,
            causal_perturbation_max_diff=causal_diff,
            validation_metrics=val_m,
            calibration_metrics=cal_m,
            test_metrics=test_m,
            test_incident_summary=test_inc,
            reserved_metrics=res_m,
            reserved_incident_summary=res_inc,
            unseen_scenario_metrics=unseen_m,
            unseen_scenario_incident_summary=unseen_inc,
            non_train_eval_metrics=nt_m,
            non_train_incident_summary=nt_inc,
            transfer_metrics=tr_m,
            transfer_incident_summary=tr_inc,
            per_incident_family=fam_metrics,
            non_train_subgroups=nt_subs,
            transfer_subgroups=tr_subs,
            calibration_test=cal_test,
            calibration_transfer=cal_tr,
            budget_breaches=tuple(breaches),
            per_threat_pr_auc=per_threat or {},
        )
        return rec, calibrator

    records: list[FoldModelRecord] = []
    freeze_payloads: dict[str, dict[str, Any]] = {}

    # --- 1–3. Phase 12 Baselines ---
    rule_m = DeterministicTravelRuleBaseline()
    t0 = time.perf_counter()
    rule_m.select_on_validation(
        val_vecs, val_lbls,
        speed_grid_mps=protocol.rule_speed_threshold_grid_mps,
        max_alerts_per_1000_benign=protocol.max_alerts_per_1000_benign,
    )
    rule_fit_s = time.perf_counter() - t0

    stat_m = RobustMadAnomalyBaseline()
    t0 = time.perf_counter()
    stat_m.fit_benign_train(benign_train_vecs)
    stat_m.select_on_validation(
        val_vecs, val_lbls,
        z_clip_grid=protocol.stat_z_clip_grid,
        max_alerts_per_1000_benign=protocol.max_alerts_per_1000_benign,
    )
    stat_fit_s = time.perf_counter() - t0

    tab_m = TabularLogisticBaseline()
    t0 = time.perf_counter()
    tab_m.fit_and_select(
        train_vecs, train_lbls, val_vecs, val_lbls,
        l2_grid=protocol.logistic_l2_grid,
        max_epochs=protocol.logistic_max_epochs,
        learning_rate=protocol.logistic_learning_rate,
        max_alerts_per_1000_benign=protocol.max_alerts_per_1000_benign,
    )
    tab_fit_s = time.perf_counter() - t0

    baseline_specs = [
        (
            rule_m,
            f"speed_threshold_mps={rule_m.speed_threshold_mps:.1f}",
            rule_fit_s,
            100,
            {"speed_threshold_mps": rule_m.speed_threshold_mps},
            "deterministic-rule-v12.1",
            "feat-1.0 observable point-in-time (no scaler)",
        ),
        (
            stat_m,
            f"z_clip={stat_m.z_clip:.1f}, benign_train_n={len(benign_train_vecs)}",
            stat_fit_s,
            200,
            {"z_clip": stat_m.z_clip, "benign_train_n": len(benign_train_vecs)},
            "robust-mad-json-v12.1",
            "benign-train median/MAD + Laplace discrete rates",
        ),
        (
            tab_m,
            f"l2={tab_m.l2_strength:g}, max_epochs={protocol.logistic_max_epochs}",
            tab_fit_s,
            300,
            {
                "l2_strength": tab_m.l2_strength,
                "max_epochs": protocol.logistic_max_epochs,
                "learning_rate": protocol.logistic_learning_rate,
            },
            "tabular-logreg-json-v12.1",
            "train-only z-score standardization + missingness masks",
        ),
    ]

    for model, desc, fit_s, salt, params_dict, art_fmt, prep_desc in baseline_specs:
        lat_us: list[float] = []
        for v in nt_vecs[: min(250, len(nt_vecs))]:
            ts = time.perf_counter()
            model.score_one(v)
            lat_us.append((time.perf_counter() - ts) * 1_000_000.0)
        lat_t = _latency_percentiles_us(lat_us)
        rec, cal_obj = _package_record(
            model_id=model.model_id,
            revision=model.implementation_revision,
            family=model.model_family,
            score_sem=model.score_semantics,
            seed=None,
            params_desc=desc,
            threshold=model.threshold,
            artifact_sha=model.artifact_sha256(),
            fit_s=fit_s,
            tracemalloc_mib=None,
            lat_tuple=lat_t,
            val_sc=model.score_batch(val_vecs),
            cal_sc=model.score_batch([r[1] for r in cal_rows]),
            test_sc=model.score_batch(test_vecs),
            res_sc=model.score_batch([r[1] for r in res_rows]),
            unseen_sc=model.score_batch([r[1] for r in unseen_rows]),
            nt_sc=model.score_batch(nt_vecs),
            tr_sc=model.score_batch(tr_vecs) if tr_vecs is not None else None,
            salt=salt,
        )
        records.append(rec)
        if fold_name == "C-customer":
            freeze_payloads[model.model_id] = {
                "implementation_revision": model.implementation_revision,
                "model_family": model.model_family,
                "sequence_schema_version": None,
                "artifact_format": art_fmt,
                "artifact_sha256": rec.artifact_sha256,
                "preprocessing_version": prep_desc,
                "selected_parameters": params_dict,
                "selected_threshold": rec.selected_threshold,
                "calibrated_threshold": rec.calibration_test.calibrated_threshold,
                "score_semantics": rec.score_semantics,
                "calibrator": cal_obj,
            }

    # --- 4–5. Phase 13 Neural Sequence Models (3 seeds each) ---
    all_vecs = sorted(
        combined_feats.values(),
        key=lambda v: (v.occurred_at, v.available_at, v.tenant_id, v.source, v.event_id),
    )
    builder = SequenceWindowBuilder(sequence_length=seq_config.sequence_length)
    builder.fit_scaler(benign_train_vecs)
    benign_train_keys = [r[0] for r in train_rows if r[2] == 0]
    train_keys = [r[0] for r in train_rows]
    benign_train_batch = builder.build_windows(benign_train_vecs, benign_train_keys)
    train_batch = builder.build_windows(train_vecs, train_keys)

    ml_map = _build_multilabel_map(primary_run)
    train_y = _targets_for(train_rows, ml_map)
    val_y = _targets_for(val_rows, ml_map)
    nt_y = _targets_for(nt_rows, ml_map)

    val_batch = builder.build_windows(all_vecs, [r[0] for r in val_rows])
    cal_batch = builder.build_windows(all_vecs, [r[0] for r in cal_rows])
    test_batch = builder.build_windows(all_vecs, [r[0] for r in test_rows])
    res_batch = builder.build_windows(all_vecs, [r[0] for r in res_rows])
    unseen_batch = builder.build_windows(all_vecs, [r[0] for r in unseen_rows])
    nt_batch = builder.build_windows(all_vecs, [r[0] for r in nt_rows])
    tr_batch = (
        builder.build_windows(all_vecs, [r[0] for r in tr_rows])
        if tr_rows is not None
        else None
    )

    lstm_fold_recs: list[FoldModelRecord] = []
    tcn_fold_recs: list[FoldModelRecord] = []
    lstm_arts: dict[int, tuple[SafeModelArtifact, float]] = {}
    tcn_arts: dict[int, tuple[SafeModelArtifact, PlattCalibrator | None]] = {}

    for s_idx, seed in enumerate(seq_config.seeds):
        # LSTM Autoencoder
        lstm_m, l_scale, l_init, l_fin, l_val, l_fit_s, l_peak_mib = _train_lstm_ae(
            benign_train_batch, val_batch, config=seq_config, seed=seed
        )
        l_val_sc, _ = _score_lstm_batch(lstm_m, val_batch, loss_scale=l_scale)
        l_thr, _, _ = select_validation_threshold(
            l_val_sc, val_lbls, max_alerts_per_1000_benign=protocol.max_alerts_per_1000_benign
        )
        l_art = export_safe_model_artifact(
            lstm_m,
            model_id=LSTM_AE_MODEL_ID,
            sequence_length=seq_config.sequence_length,
            selected_threshold=l_thr,
            scaler_means=builder.means,
            scaler_stds=builder.stds,
            architecture_params={
                "hidden_dim": seq_config.lstm_hidden_dim,
                "latent_dim": seq_config.lstm_latent_dim,
                "loss_scale": l_scale,
                "seed": seed,
            },
        )
        # Verify safe artifact roundtrip on every fit
        l_check = MaskedLstmAutoencoder(
            hidden_dim=seq_config.lstm_hidden_dim, latent_dim=seq_config.lstm_latent_dim
        )
        load_safe_model_artifact(l_check, l_art)
        lstm_arts[seed] = (l_art, l_scale)

        l_lat: list[float] = []
        with torch.no_grad():
            for i in range(min(120, nt_batch.inputs.shape[0])):
                ts = time.perf_counter()
                lstm_m.anomaly_score_from_loss(
                    lstm_m.masked_reconstruction_loss_per_sample(
                        torch.from_numpy(nt_batch.inputs[i : i + 1]),
                        torch.from_numpy(nt_batch.cont_targets[i : i + 1]),
                        torch.from_numpy(nt_batch.cont_masks[i : i + 1]),
                        torch.from_numpy(nt_batch.bin_targets[i : i + 1]),
                        torch.from_numpy(nt_batch.bin_masks[i : i + 1]),
                        torch.from_numpy(nt_batch.valid_steps[i : i + 1]),
                    ),
                    scale=l_scale,
                )
                l_lat.append((time.perf_counter() - ts) * 1_000_000.0)

        l_rec, _ = _package_record(
            model_id=LSTM_AE_MODEL_ID,
            revision=NEURAL_MODEL_REVISION,
            family="neural",
            score_sem="unsupervised_anomaly",
            seed=seed,
            params_desc=(
                f"seq_len={seq_config.sequence_length}, hidden={seq_config.lstm_hidden_dim}, "
                f"latent={seq_config.lstm_latent_dim}, epochs={seq_config.lstm_epochs}, seed={seed}"
            ),
            threshold=l_thr,
            artifact_sha=l_art.weights_sha256,
            fit_s=l_fit_s,
            tracemalloc_mib=l_peak_mib,
            lat_tuple=_latency_percentiles_us(l_lat),
            val_sc=l_val_sc,
            cal_sc=_score_lstm_batch(lstm_m, cal_batch, loss_scale=l_scale)[0],
            test_sc=_score_lstm_batch(lstm_m, test_batch, loss_scale=l_scale)[0],
            res_sc=_score_lstm_batch(lstm_m, res_batch, loss_scale=l_scale)[0],
            unseen_sc=_score_lstm_batch(lstm_m, unseen_batch, loss_scale=l_scale)[0],
            nt_sc=_score_lstm_batch(lstm_m, nt_batch, loss_scale=l_scale)[0],
            tr_sc=(
                _score_lstm_batch(lstm_m, tr_batch, loss_scale=l_scale)[0]
                if tr_batch is not None
                else None
            ),
            salt=1400 + s_idx * 100,
            init_loss=l_init,
            fin_loss=l_fin,
            val_loss=l_val,
        )
        lstm_fold_recs.append(l_rec)

        # Causal TCN
        tcn_m, t_init, t_fin, t_val, t_fit_s, t_peak_mib = _train_causal_tcn(
            train_batch, train_y, val_batch, val_y, config=seq_config, seed=seed
        )
        t_val_sc, _ = _score_tcn_batch(tcn_m, val_batch)
        t_thr, _, _ = select_validation_threshold(
            t_val_sc, val_lbls, max_alerts_per_1000_benign=protocol.max_alerts_per_1000_benign
        )
        t_art = export_safe_model_artifact(
            tcn_m,
            model_id=CAUSAL_TCN_MODEL_ID,
            sequence_length=seq_config.sequence_length,
            selected_threshold=t_thr,
            scaler_means=builder.means,
            scaler_stds=builder.stds,
            architecture_params={
                "channels": seq_config.tcn_channels,
                "kernel_size": seq_config.tcn_kernel_size,
                "dilations": list(seq_config.tcn_dilations),
                "dropout": seq_config.tcn_dropout,
                "seed": seed,
            },
        )
        t_check = CausalTcnClassifier(
            channels=seq_config.tcn_channels,
            kernel_size=seq_config.tcn_kernel_size,
            dilations=seq_config.tcn_dilations,
            dropout=seq_config.tcn_dropout,
        )
        load_safe_model_artifact(t_check, t_art)

        # Causal future-perturbation invariance check on trained TCN
        tcn_m.eval()
        with torch.no_grad():
            samp_x = torch.from_numpy(val_batch.inputs[: min(8, val_batch.inputs.shape[0])].copy())
            if samp_x.shape[0] > 0 and samp_x.shape[1] >= 4:
                mid = samp_x.shape[1] // 2
                pert_x = samp_x.clone()
                pert_x[:, mid:, 0] += 9.5
                t_causal_diff = float(
                    (
                        tcn_m.forward_sequence_logits(samp_x)[:, :mid, :]
                        - tcn_m.forward_sequence_logits(pert_x)[:, :mid, :]
                    )
                    .abs()
                    .max()
                    .item()
                )
            else:
                raise ValueError("Insufficient validation history for TCN causality audit")

        t_lat: list[float] = []
        with torch.no_grad():
            for i in range(min(120, nt_batch.inputs.shape[0])):
                ts = time.perf_counter()
                torch.sigmoid(tcn_m(torch.from_numpy(nt_batch.inputs[i : i + 1])))
                t_lat.append((time.perf_counter() - ts) * 1_000_000.0)

        t_nt_sc, t_nt_all = _score_tcn_batch(tcn_m, nt_batch)
        per_threat_ap: dict[str, float | None] = {}
        for j, th_name in enumerate(THREAT_LABEL_ORDER):
            th_y = [int(v) for v in nt_y[:, 1 + j].tolist()]
            per_threat_ap[th_name] = (
                compute_pr_auc(t_nt_all[:, 1 + j].tolist(), th_y)
                if (any(th_y) and not all(th_y))
                else None
            )

        t_rec, t_cal = _package_record(
            model_id=CAUSAL_TCN_MODEL_ID,
            revision=NEURAL_MODEL_REVISION,
            family="neural",
            score_sem="uncalibrated_probability",
            seed=seed,
            params_desc=(
                f"seq_len={seq_config.sequence_length}, channels={seq_config.tcn_channels}, "
                f"dilations={list(seq_config.tcn_dilations)}, epochs={seq_config.tcn_epochs}, seed={seed}"
            ),
            threshold=t_thr,
            artifact_sha=t_art.weights_sha256,
            fit_s=t_fit_s,
            tracemalloc_mib=t_peak_mib,
            lat_tuple=_latency_percentiles_us(t_lat),
            val_sc=t_val_sc,
            cal_sc=_score_tcn_batch(tcn_m, cal_batch)[0],
            test_sc=_score_tcn_batch(tcn_m, test_batch)[0],
            res_sc=_score_tcn_batch(tcn_m, res_batch)[0],
            unseen_sc=_score_tcn_batch(tcn_m, unseen_batch)[0],
            nt_sc=t_nt_sc,
            tr_sc=_score_tcn_batch(tcn_m, tr_batch)[0] if tr_batch is not None else None,
            salt=2400 + s_idx * 100,
            init_loss=t_init,
            fin_loss=t_fin,
            val_loss=t_val,
            causal_diff=t_causal_diff,
            per_threat=per_threat_ap,
        )
        tcn_fold_recs.append(t_rec)
        tcn_arts[seed] = (t_art, t_cal)

    rep_lstm_seed = _pick_representative_seed(lstm_fold_recs)
    rep_tcn_seed = _pick_representative_seed(tcn_fold_recs)
    for rec in lstm_fold_recs:
        records.append(rec.model_copy(update={"is_representative": rec.seed == rep_lstm_seed}))
    for rec in tcn_fold_recs:
        records.append(rec.model_copy(update={"is_representative": rec.seed == rep_tcn_seed}))

    if fold_name == "C-customer":
        l_rep_rec = next(r for r in lstm_fold_recs if r.seed == rep_lstm_seed)
        l_art, l_scale = lstm_arts[rep_lstm_seed]
        freeze_payloads[LSTM_AE_MODEL_ID] = {
            "implementation_revision": NEURAL_MODEL_REVISION,
            "model_family": "neural",
            "sequence_schema_version": "seq-1.0",
            "artifact_format": l_art.artifact_format,
            "artifact_sha256": l_art.weights_sha256,
            "preprocessing_version": "seq-1.0 benign-train z-score + explicit missingness masks",
            "selected_parameters": {
                "sequence_length": seq_config.sequence_length,
                "hidden_dim": seq_config.lstm_hidden_dim,
                "latent_dim": seq_config.lstm_latent_dim,
                "loss_scale": l_scale,
                "representative_seed": rep_lstm_seed,
            },
            "selected_threshold": l_rep_rec.selected_threshold,
            "score_semantics": "unsupervised_anomaly",
            "calibrator": None,
        }
        t_rep_rec = next(r for r in tcn_fold_recs if r.seed == rep_tcn_seed)
        t_art, t_cal = tcn_arts[rep_tcn_seed]
        freeze_payloads[CAUSAL_TCN_MODEL_ID] = {
            "implementation_revision": NEURAL_MODEL_REVISION,
            "model_family": "neural",
            "sequence_schema_version": "seq-1.0",
            "artifact_format": t_art.artifact_format,
            "artifact_sha256": t_art.weights_sha256,
            "preprocessing_version": "seq-1.0 benign-train z-score + explicit missingness masks",
            "selected_parameters": {
                "sequence_length": seq_config.sequence_length,
                "channels": seq_config.tcn_channels,
                "dilations": list(seq_config.tcn_dilations),
                "representative_seed": rep_tcn_seed,
            },
            "selected_threshold": t_rep_rec.selected_threshold,
            "calibrated_threshold": t_rep_rec.calibration_test.calibrated_threshold,
            "score_semantics": t_rep_rec.score_semantics,
            "calibrator": t_cal,
        }

    return records, freeze_payloads


# ---------------------------------------------------------------------------
# Focused Location-Uncertainty Experiment (Variants A, B, C, D1, D2)
# ---------------------------------------------------------------------------


def run_location_uncertainty_experiment(
    *,
    pop_c: DatasetReleaseRun,
    pop_d: DatasetReleaseRun,
    feat_c: dict[tuple[str, str, str], PointInTimeFeatureVector],
    feat_d: dict[tuple[str, str, str], PointInTimeFeatureVector],
    ctx_c: dict[str, set[tuple[str, str]]],
    ctx_d: dict[str, set[tuple[str, str]]],
    protocol: BenchmarkProtocolConfig,
    seq_config: SequenceModelConfig,
) -> LocationUncertaintyExperimentResult:
    """Execute Variants A/B/C/D1/D2 on identical C-customer and C->D transfer splits."""
    # 1. Automated indirect-leakage audit BEFORE fitting
    sample_vecs = list(feat_c.values())[:256]
    leakage_audit = audit_ablation_feature_leakage(sample_vecs, sequence_length=8)
    if not leakage_audit.all_passed:
        raise RuntimeError("Location-uncertainty ablation feature isolation audit failed")

    # 2. Build identical C-customer and C->D transfer sequence batches once
    assigned = _evaluation_slices(pop_c, dict(feat_c), by_region=False, new_population=None)
    transfer_positives = {
        (lbl.tenant_id, lbl.source, lbl.event_id)
        for lbl in pop_d.event_labels
        if lbl.provenance.pair_role == "incident"
    }
    tr_rows: list[tuple[tuple[str, str, str], PointInTimeFeatureVector, int, str]] = []
    for ev, assign in zip(pop_d.observable_events, pop_d.event_partition_assignments, strict=True):
        key = (ev.tenant_id, ev.source, ev.event_id)
        if assign[3] != "test":
            continue
        vec = feat_d[key]
        tr_rows.append((key, vec, int(key in transfer_positives), f"{vec.tenant_id}:{vec.subject_ref}"))
    tr_rows.sort(key=lambda r: (r[1].occurred_at, r[1].available_at, r[0]))

    train_rows = assigned["train"]
    val_rows = assigned["validation"]
    test_rows = assigned["test"]
    unseen_rows = assigned["unseen_scenario_holdout"]
    nt_rows = assigned["non_train_eval"]

    combined_feats = dict(feat_c)
    combined_feats.update(feat_d)
    all_vecs = sorted(
        combined_feats.values(),
        key=lambda v: (v.occurred_at, v.available_at, v.tenant_id, v.source, v.event_id),
    )
    builder = SequenceWindowBuilder(sequence_length=seq_config.sequence_length)
    benign_train_vecs = [r[1] for r in train_rows if r[2] == 0]
    builder.fit_scaler(benign_train_vecs)

    train_batch = builder.build_windows([r[1] for r in train_rows], [r[0] for r in train_rows])
    val_batch = builder.build_windows(all_vecs, [r[0] for r in val_rows])
    test_batch = builder.build_windows(all_vecs, [r[0] for r in test_rows])
    unseen_batch = builder.build_windows(all_vecs, [r[0] for r in unseen_rows])
    nt_batch = builder.build_windows(all_vecs, [r[0] for r in nt_rows])
    tr_batch = builder.build_windows(all_vecs, [r[0] for r in tr_rows])

    ml_map = _build_multilabel_map(pop_c)
    train_y = _targets_for(train_rows, ml_map)
    val_y = _targets_for(val_rows, ml_map)

    val_vecs = [r[1] for r in val_rows]
    val_lbls = [r[2] for r in val_rows]
    test_lbls = [r[2] for r in test_rows]
    unseen_lbls = [r[2] for r in unseen_rows]
    nt_vecs = [r[1] for r in nt_rows]
    nt_lbls = [r[2] for r in nt_rows]
    tr_vecs = [r[1] for r in tr_rows]
    tr_lbls = [r[2] for r in tr_rows]

    # Pre-fit run order: evaluate C_GEO_UNCERT first ONLY to determine the validation-only
    # matched-recall reference point (zero test peeking — strictly validation episode recall!).
    variant_order: tuple[AblationVariantId, ...] = (
        "C_GEO_UNCERT",
        "A_NO_GEO",
        "B_OBS_GEO_ONLY",
        "D1_NO_DEVICE",
        "D2_NO_FINANCIAL",
    )

    # First pass: train & score all variants and seeds, collect validation scores
    trained_cache: list[dict[str, Any]] = []
    variant_c_val_ep_recalls: list[float] = []

    for v_idx, var_id in enumerate(variant_order):
        spec = ABLATION_VARIANT_SPECS[var_id]
        tr_x = select_ablation_inputs(train_batch, var_id)
        va_x = select_ablation_inputs(val_batch, var_id)
        te_x = select_ablation_inputs(test_batch, var_id)
        un_x = select_ablation_inputs(unseen_batch, var_id)
        nt_x = select_ablation_inputs(nt_batch, var_id)
        xf_x = select_ablation_inputs(tr_batch, var_id)

        seed_items: list[dict[str, Any]] = []
        for s_idx, seed in enumerate(seq_config.seeds):
            model, init_l, fin_l, val_l, fit_s, _peak_mib, causal_diff = _train_variant_tcn(
                tr_x, train_y, va_x, val_y,
                input_dim=spec.input_dim,
                config=seq_config,
                seed=seed,
            )
            if not 0.0 <= causal_diff <= 1e-5:
                raise RuntimeError(f"Causal invariance failed for {var_id}, seed {seed}")
            val_sc, _ = _score_variant_tcn(model, va_x)
            budget_thr, _, _ = select_validation_threshold(
                val_sc, val_lbls, max_alerts_per_1000_benign=protocol.max_alerts_per_1000_benign
            )
            val_m = _compute_slice_metrics(
                "validation", val_sc, val_lbls, [r[3] for r in val_rows],
                threshold=budget_thr, compute_brier=True, protocol=protocol,
                seed_salt=5000 + v_idx * 300 + s_idx * 30 + 1,
            )
            val_keys = {(v.tenant_id, v.event_id) for v in val_vecs}
            val_sc_map = {
                (v.tenant_id, v.event_id): (float(s), v.available_at)
                for v, s in zip(val_vecs, val_sc, strict=True)
            }
            val_inc = compute_incident_detection_summary(
                "validation", pop_c.incident_labels, val_keys, val_sc_map, budget_thr
            )

            test_sc, _ = _score_variant_tcn(model, te_x)
            unseen_sc, unseen_all = _score_variant_tcn(model, un_x)
            nt_sc, _ = _score_variant_tcn(model, nt_x)
            xf_sc, _ = _score_variant_tcn(model, xf_x)

            # Dedicated coordinated_accounts head (index 1 + 5 = 6) on unseen_scenario_holdout
            coord_idx = 1 + THREAT_LABEL_ORDER.index("coordinated_accounts")
            unseen_coord_ap = (
                compute_pr_auc(unseen_all[:, coord_idx].tolist(), unseen_lbls)
                if (any(unseen_lbls) and not all(unseen_lbls))
                else None
            )

            seed_items.append(
                {
                    "variant_id": var_id,
                    "spec": spec,
                    "seed": seed,
                    "v_idx": v_idx,
                    "s_idx": s_idx,
                    "params": count_parameters(model),
                    "fit_s": fit_s,
                    "init_l": init_l,
                    "fin_l": fin_l,
                    "val_l": val_l,
                    "causal_diff": causal_diff,
                    "budget_thr": budget_thr,
                    "val_m": val_m,
                    "val_ep_recall": val_inc.episode_recall or 0.0,
                    "val_sc": val_sc,
                    "test_sc": test_sc,
                    "unseen_sc": unseen_sc,
                    "unseen_coord_ap": unseen_coord_ap,
                    "nt_sc": nt_sc,
                    "xf_sc": xf_sc,
                }
            )
        # Mark validation-median AP representative for this variant
        ranked_s = sorted(
            seed_items,
            key=lambda d: (d["val_m"].pr_auc, d["val_m"].f1, d["seed"]),
        )
        rep_seed = ranked_s[len(ranked_s) // 2]["seed"]
        for item in seed_items:
            item["is_rep"] = item["seed"] == rep_seed
            if var_id == "C_GEO_UNCERT" and item["is_rep"]:
                variant_c_val_ep_recalls.append(item["val_ep_recall"])
        trained_cache.extend(seed_items)

    # Validation-only matched incident recall target: Variant C representative's validation
    # episode recall at the frozen budget (or 0.75 floor if lower, still strictly validation-only)
    target_val_ep_recall = round(
        variant_c_val_ep_recalls[0] if variant_c_val_ep_recalls else 0.75, 6
    )

    # Second pass: compute budget & matched-recall metrics across all variants & seeds
    seed_records: list[AblationSeedRecord] = []
    # Reorder output cleanly: A, B, C, D1, D2
    display_order = {
        "A_NO_GEO": 0,
        "B_OBS_GEO_ONLY": 1,
        "C_GEO_UNCERT": 2,
        "D1_NO_DEVICE": 3,
        "D2_NO_FINANCIAL": 4,
    }
    trained_cache.sort(key=lambda d: (display_order[d["variant_id"]], d["seed"]))

    for item in trained_cache:
        var_id: AblationVariantId = item["variant_id"]
        spec = item["spec"]
        salt = 6000 + display_order[var_id] * 400 + item["s_idx"] * 50
        thr = item["budget_thr"]

        test_m = _compute_slice_metrics(
            "test", item["test_sc"], test_lbls, [r[3] for r in test_rows],
            threshold=thr, compute_brier=True, protocol=protocol, seed_salt=salt + 2,
        )
        unseen_m = _compute_slice_metrics(
            "unseen_scenario_holdout", item["unseen_sc"], unseen_lbls, [r[3] for r in unseen_rows],
            threshold=thr, compute_brier=True, protocol=protocol, seed_salt=salt + 3,
        )
        nt_m = _compute_slice_metrics(
            "non_train_eval", item["nt_sc"], nt_lbls, [r[3] for r in nt_rows],
            threshold=thr, compute_brier=True, protocol=protocol, seed_salt=salt + 4,
        )
        xf_m = _compute_slice_metrics(
            "new_seed_holdout", item["xf_sc"], tr_lbls, [r[3] for r in tr_rows],
            threshold=thr, compute_brier=True, protocol=protocol, seed_salt=salt + 5,
        )

        def _inc(name: str, run: DatasetReleaseRun, rows_arg, sc_arg, t_val: float) -> IncidentDetectionSummary:
            kset = {(r[1].tenant_id, r[1].event_id) for r in rows_arg}
            smap = {
                (r[1].tenant_id, r[1].event_id): (float(s), r[1].available_at)
                for r, s in zip(rows_arg, sc_arg, strict=True)
            }
            return compute_incident_detection_summary(name, run.incident_labels, kset, smap, t_val)

        test_inc = _inc("test", pop_c, test_rows, item["test_sc"], thr)
        unseen_inc = _inc("unseen_scenario_holdout", pop_c, unseen_rows, item["unseen_sc"], thr)
        nt_inc = _inc("non_train_eval", pop_c, nt_rows, item["nt_sc"], thr)
        xf_inc = _inc("new_seed_holdout", pop_d, tr_rows, item["xf_sc"], thr)

        nt_subs_budget = compute_extended_subgroups(
            nt_vecs, item["nt_sc"], nt_lbls, ctx_c, thr, protocol, salt + 10
        )
        xf_subs_budget = compute_extended_subgroups(
            tr_vecs, item["xf_sc"], tr_lbls, ctx_d, thr, protocol, salt + 20
        )

        # Matched incident recall operating point (selected strictly on VALIDATION!)
        mr_thr, achieved_val_ep_rec = select_validation_matched_recall_threshold(
            item["val_sc"],
            val_vecs,
            pop_c.incident_labels,
            target_episode_recall=target_val_ep_recall,
        )
        val_gap = round(achieved_val_ep_rec - target_val_ep_recall, 6)

        def _matched_comp(
            slice_name: str,
            run: DatasetReleaseRun,
            rows_arg,
            vecs_arg,
            lbls_arg,
            sc_arg,
            ctx_arg,
            local_salt: int,
            *,
            _var_id=var_id,
            _spec=spec,
            _mr_thr=mr_thr,
            _ach_rec=achieved_val_ep_rec,
            _gap=val_gap,
        ) -> MatchedRecallComparison:
            inc_s = _inc(slice_name, run, rows_arg, sc_arg, _mr_thr)
            _tp, _fp, _tn, _fn, prec, rec, _f1, a1k = evaluate_threshold(sc_arg, lbls_arg, _mr_thr)
            subs = compute_extended_subgroups(
                vecs_arg, sc_arg, lbls_arg, ctx_arg, _mr_thr, protocol, local_salt
            )
            return MatchedRecallComparison(
                variant_id=_var_id,
                model_id=_spec.model_id,
                slice_name=slice_name,
                target_validation_episode_recall=target_val_ep_recall,
                achieved_validation_episode_recall=_ach_rec,
                validation_recall_gap=_gap,
                selected_threshold=_mr_thr,
                test_episode_recall=inc_s.episode_recall,
                test_event_recall=round(rec, 6),
                test_precision=round(prec, 6),
                test_alerts_per_1000_benign=round(a1k, 4),
                coverage=1.0 if vecs_arg else 0.0,
                subgroups=subs,
            )

        mr_nt = _matched_comp(
            "non_train_eval", pop_c, nt_rows, nt_vecs, nt_lbls, item["nt_sc"], ctx_c, salt + 30
        )
        mr_xf = _matched_comp(
            "new_seed_holdout", pop_d, tr_rows, tr_vecs, tr_lbls, item["xf_sc"], ctx_d, salt + 40
        )

        breaches: list[str] = []
        lim = protocol.max_alerts_per_1000_benign + 1e-9
        for s_lbl, m_obj in (("test", test_m), ("non_train_eval", nt_m), ("new_seed_holdout", xf_m)):
            if m_obj.alerts_per_1000_benign > lim:
                breaches.append(f"{s_lbl}={m_obj.alerts_per_1000_benign:.2f}/1k")

        seed_records.append(
            AblationSeedRecord(
                variant_id=var_id,
                model_id=spec.model_id,
                input_dim=spec.input_dim,
                seed=item["seed"],
                is_representative=item["is_rep"],
                parameter_count=item["params"],
                fit_wall_seconds=item["fit_s"],
                initial_train_loss=item["init_l"],
                final_train_loss=item["fin_l"],
                final_validation_loss=item["val_l"],
                causal_perturbation_max_diff=item["causal_diff"],
                budget_threshold=thr,
                validation_metrics=item["val_m"],
                test_metrics=test_m,
                test_incident_summary=test_inc,
                unseen_scenario_metrics=unseen_m,
                unseen_scenario_incident_summary=unseen_inc,
                unseen_coordinated_head_pr_auc=item["unseen_coord_ap"],
                non_train_eval_metrics=nt_m,
                non_train_incident_summary=nt_inc,
                non_train_subgroups_at_budget=nt_subs_budget,
                transfer_metrics=xf_m,
                transfer_incident_summary=xf_inc,
                transfer_subgroups_at_budget=xf_subs_budget,
                matched_recall_non_train=mr_nt,
                matched_recall_transfer=mr_xf,
                budget_breaches=tuple(breaches),
            )
        )

    return LocationUncertaintyExperimentResult(
        host_model_id=CAUSAL_TCN_MODEL_ID,
        host_model_justification=(
            "NEURAL-CAUSAL-TCN-V1 is selected pre-fit because it is the sole existing trainable "
            "supervised sequence model consuming all four modalities (temporal, device, financial, "
            "and observed geography + explicit confidence, precision, availability, missingness, "
            "and proxy masks) while supporting strict causal future-perturbation invariance tests. "
            "BASE-TAB-LOGREG-V1 omits physical confidence/precision and temporal sequence windows; "
            "NEURAL-LSTM-AE-V1 is unsupervised reconstruction with weak discrimination on realistic streams."
        ),
        leakage_audit=leakage_audit,
        target_validation_episode_recall=target_val_ep_recall,
        variant_seed_runs=tuple(seed_records),
        t07_satisfied_items=(
            (
                "Controlled ablation of no-geography (Variant A), observed-geography-only (Variant B), "
                "and explicit uncertainty/confidence/availability/missingness/proxy geography (Variant C) "
                "on identical eligible examples and splits with automated zero-channel-leakage verification."
            ),
            (
                "Separate removal of device (Variant D1) and financial (Variant D2) modalities to measure "
                "dependence on each modality."
            ),
            (
                "Measured subgroup false-challenge rates, denominators, 95% subject-cluster bootstrap CIs, "
                "and coverage across VPN, mobile-network, legitimate-travel, missing-GPS, and cold-start slices "
                "at both frozen workload budget and validation-matched incident recall."
            ),
            (
                "Carried-forward Phase 14 checks: cold-start subgroup audit, strict future-event perturbation "
                "invariance (max diff <= 1e-5) across every ablation variant, and evaluation on the genuinely "
                "unseen PAIR-08 coordinated_accounts incident family."
            ),
        ),
        t07_deferred_items=(
            (
                "Dedicated Phase 14 self-supervised causal event Transformer next-event surprise model and "
                "TranAD-inspired reconstruction comparison (DEFERRED until after Phase 32 under ADR-24)."
            ),
            (
                "Dedicated Phase 15 multimodal geospatial Transformer with separate categorical location_source_kind "
                "and fine-grained proxy certainty ('possible' vs 'confirmed' vs 'unknown') encoders, distinct "
                "compromise vs fraud vs anomaly heads, and out-of-fold stacked prediction (DEFERRED until after Phase 32)."
            ),
        ),
        phase14_carried_checks_summary=(
            "Cold-start subgroup audited across all 5 candidates and all 5 ablation variants; "
            "strict causal future-perturbation max diff <= 1e-5 verified on every variant and seed; "
            "genuinely unseen incident family (PAIR-08 coordinated_accounts) evaluated on overall score "
            "and dedicated unseen threat head. Executing these checks on NEURAL-CAUSAL-TCN-V1 does NOT "
            "complete the deferred Phase 14 or Phase 15 Transformer architecture work."
        ),
    )


# ---------------------------------------------------------------------------
# Predeclared G1–G6 Candidate Selection Gate Evaluator
# ---------------------------------------------------------------------------


def _evaluate_candidate_gates(
    *,
    model_id: str,
    fold_records: Sequence[FoldModelRecord],
    parity_ok: bool,
    t06_ok: bool,
    sanity_ok: bool,
    promotion_eligible: bool,
    protocol: BenchmarkProtocolConfig,
) -> CandidateSelectionDecision:
    """Evaluate one registered candidate strictly against frozen G1–G6 gates without test retuning."""
    by_fold: dict[str, list[FoldModelRecord]] = defaultdict(list)
    for rec in fold_records:
        if rec.model_id == model_id:
            by_fold[rec.fold_name].append(rec)

    c_cust_all = by_fold["C-customer"]
    c_reg_all = by_fold["C-region"]
    d_cust_all = by_fold["D-customer"]
    c_cust = next(r for r in c_cust_all if r.is_representative)
    c_reg = next(r for r in c_reg_all if r.is_representative)
    d_cust = next(r for r in d_cust_all if r.is_representative)

    is_neural = c_cust.model_family == "neural"
    is_prob = c_cust.score_semantics in ("uncalibrated_probability", "calibrated_probability")

    # G1: Integrity & causality
    causal_ok = True
    if model_id == CAUSAL_TCN_MODEL_ID:
        causal_ok = all(
            (r.causal_perturbation_max_diff is not None and r.causal_perturbation_max_diff <= 1e-5)
            for r in (*c_cust_all, *c_reg_all, *d_cust_all)
        )
    g1_ok = promotion_eligible and parity_ok and t06_ok and (not is_neural or sanity_ok) and causal_ok
    g1 = GateCheckResult(
        gate_id="G1",
        passed=g1_ok,
        detail=(
            f"confirmatory_inputs={promotion_eligible}, "
            f"parity={parity_ok}, T06={t06_ok}, sanity={sanity_ok}, causal_invariance={causal_ok}."
        ),
    )

    # G2: Workload stability (<= 50/1k on validation AND all 4 confirmatory slices)
    lim = protocol.max_alerts_per_1000_benign + 1e-9
    workloads: list[str] = []
    breaches: list[str] = []
    for fold, records in by_fold.items():
        for record in records:
            checks = {"validation": record.validation_metrics, "test": record.test_metrics}
            if fold == "C-customer":
                checks["transfer"] = record.transfer_metrics
            for name, metrics in checks.items():
                label = f"{fold} seed={record.seed} {name}"
                if metrics is None:
                    breaches.append(f"{label} missing")
                    continue
                rate = metrics.alerts_per_1000_benign
                if rate > lim:
                    breaches.append(f"{label}={rate:.2f}")
                if record.is_representative:
                    workloads.append(f"{label}={rate:.2f}")
    g2_ok = not breaches
    budget = f"{protocol.max_alerts_per_1000_benign:g} alerts/1k benign"
    g2_detail = (
        f"Failed workload check ({budget}): " + "; ".join(breaches)
        if breaches
        else f"All seeds within {budget}: " + ", ".join(workloads)
    )
    g2 = GateCheckResult(gate_id="G2", passed=g2_ok, detail=g2_detail[:512])

    # G3: Detection floor (event recall >= 0.25, episode recall >= 0.50, AP >= 0.40 on all 4 slices
    # + unseen_scenario_holdout episode recall >= 0.25)
    g3_fails: list[str] = []
    slices_for_g3 = [
        ("C-cust test", c_cust.test_metrics, c_cust.test_incident_summary),
        ("C-reg test", c_reg.test_metrics, c_reg.test_incident_summary),
        ("D-cust test", d_cust.test_metrics, d_cust.test_incident_summary),
    ]
    if c_cust.transfer_metrics is not None and c_cust.transfer_incident_summary is not None:
        slices_for_g3.append(
            ("C->D transfer", c_cust.transfer_metrics, c_cust.transfer_incident_summary)
        )
    else:
        g3_fails.append("missing C->D transfer evidence")
    for lbl, bm, inc in slices_for_g3:
        ep_r = inc.episode_recall if inc.episode_recall is not None else 0.0
        if bm.recall < 0.25:
            g3_fails.append(f"{lbl} ev_rec={bm.recall:.3f}<0.25")
        if ep_r < 0.50:
            g3_fails.append(f"{lbl} ep_rec={ep_r:.3f}<0.50")
        if bm.pr_auc < 0.40:
            g3_fails.append(f"{lbl} AP={bm.pr_auc:.3f}<0.40")
    unseen_ep_r = c_cust.unseen_scenario_incident_summary.episode_recall or 0.0
    if unseen_ep_r < 0.25:
        g3_fails.append(f"unseen_scenario ep_rec={unseen_ep_r:.3f}<0.25")
    g3_ok = len(g3_fails) == 0
    g3 = GateCheckResult(
        gate_id="G3",
        passed=g3_ok,
        detail=(
            "Met detection floor across all 4 confirmatory slices and unseen scenario "
            f"(C-cust test AP={c_cust.test_metrics.pr_auc:.3f}, transfer AP="
            f"{c_cust.transfer_metrics.pr_auc:.3f}, unseen ep_rec={unseen_ep_r:.3f})."
            if (g3_ok and c_cust.transfer_metrics is not None)
            else "Failed detection floor: " + "; ".join(g3_fails)
        )[:512],
    )

    # G4: Subgroup safety & coverage (coverage == 1.0 & FCR <= 0.05 on supported VPN, mobile, travel)
    g4_fails: list[str] = []
    req_subs = ("established_vpn_users", "mobile_network_users", "observed_legitimate_travel")
    for s_lbl, sub_list in (
        ("C-cust", c_cust.non_train_subgroups),
        ("C->D transfer", c_cust.transfer_subgroups),
    ):
        sub_map = {s.subgroup_name: s for s in sub_list}
        for s_name in req_subs:
            sm = sub_map.get(s_name)
            if sm is None or not sm.supported_for_fcr:
                g4_fails.append(f"{s_lbl} {s_name} unsupported")
                continue
            if sm.coverage < 1.0:
                g4_fails.append(f"{s_lbl} {s_name} cov={sm.coverage:.3f}<1.0")
            if sm.false_challenge_rate is None:
                g4_fails.append(f"{s_lbl} {s_name} missing false-challenge rate")
            elif sm.false_challenge_rate > 0.05:
                g4_fails.append(f"{s_lbl} {s_name} FCR={sm.false_challenge_rate:.4f}>0.05")
    g4_ok = len(g4_fails) == 0
    g4 = GateCheckResult(
        gate_id="G4",
        passed=g4_ok,
        detail=(
            "Coverage=1.0 and FCR<=0.05 across supported VPN, mobile-network, and travel slices."
            if g4_ok
            else "Subgroup safety failed: " + "; ".join(g4_fails)
        )[:512],
    )

    # G5: Calibration & score honesty
    if not is_prob:
        g5_ok = True
        g5_detail = (
            f"Non-probability score accurately labelled '{c_cust.score_semantics}' "
            "(Brier/ECE marked inapplicable)."
        )
    else:
        ct = c_cust.calibration_test
        cx = c_cust.calibration_transfer
        cal_ok = (
            cx is not None
            and ct.calibrator_sha256 is not None
            and ct.calibrated_threshold is not None
            and cx.calibrator_sha256 == ct.calibrator_sha256
            and cx.calibrated_threshold == ct.calibrated_threshold
            and ct.calibration_supported
            and ct.calibrated_ece_10bin is not None
            and ct.calibrated_ece_10bin <= 0.05
            and ct.calibrated_brier_score is not None
            and ct.raw_brier_score is not None
            and ct.calibrated_brier_score <= ct.raw_brier_score + 1e-6
        )
        if cx is not None:
            cal_ok = cal_ok and (
                cx.calibration_supported
                and cx.calibrated_ece_10bin is not None
                and cx.calibrated_ece_10bin <= 0.05
                and cx.calibrated_brier_score is not None
                and cx.raw_brier_score is not None
                and cx.calibrated_brier_score <= cx.raw_brier_score + 1e-6
            )
        g5_ok = cal_ok
        g5_detail = (
            f"Threshold preserved={ct.calibrated_threshold is not None}. Test raw/cal ECE={ct.raw_ece_10bin}/{ct.calibrated_ece_10bin}, "
            f"Brier={ct.raw_brier_score}/{ct.calibrated_brier_score}; "
            f"Transfer raw/cal ECE={cx.raw_ece_10bin if cx else None}/{cx.calibrated_ece_10bin if cx else None}, "
            f"Brier={cx.raw_brier_score if cx else None}/{cx.calibrated_brier_score if cx else None}."
        )
    g5 = GateCheckResult(gate_id="G5", passed=g5_ok, detail=g5_detail[:512])

    # G6: CPU resource bound (median single-event latency <= 5,000 us)
    max_p50 = max(c_cust.latency_p50_us, c_reg.latency_p50_us, d_cust.latency_p50_us)
    g6_ok = max_p50 <= 5_000.0
    g6 = GateCheckResult(
        gate_id="G6",
        passed=g6_ok,
        detail=(
            f"Max median CPU latency={max_p50:.2f} us/event (p95={c_cust.latency_p95_us:.2f}, "
            f"p99={c_cust.latency_p99_us:.2f}, peak RSS={c_cust.process_peak_rss_mib:.1f} MiB)."
        ),
    )

    gates = (g1, g2, g3, g4, g5, g6)
    all_passed = all(g.passed for g in gates)
    failed_ids = [g.gate_id for g in gates if not g.passed]

    # Disposition assignment:
    # - promote-for-lab: passes G1-G6 (best qualifying candidate chosen at coordinator level)
    # - reject: fails G3 badly (mean confirmatory AP < 0.25) AND fails G2/G4 (e.g. LSTM AE)
    # - retain-for-research: promising comparator or neural model kept for research/deferred work
    mean_ap = statistics.mean(
        [
            c_cust.test_metrics.pr_auc,
            c_reg.test_metrics.pr_auc,
            d_cust.test_metrics.pr_auc,
            *(
                [c_cust.transfer_metrics.pr_auc]
                if c_cust.transfer_metrics is not None
                else []
            ),
        ]
    )
    if all_passed:
        disp: CandidateDisposition = "promote-for-lab"
        rationale = (
            f"Passed all six predeclared gates G1–G6 on fresh confirmatory populations "
            f"(mean confirmatory AP={mean_ap:.4f}, C->D transfer workload="
            f"{c_cust.transfer_metrics.alerts_per_1000_benign:.2f}/1k). Eligible for Phase 17 lab freeze."
            if c_cust.transfer_metrics is not None
            else f"Passed all six predeclared gates G1–G6 (mean AP={mean_ap:.4f})."
        )
    elif mean_ap < 0.25 and not g3_ok:
        disp = "reject"
        rationale = (
            f"Rejected for lab promotion: failed gates {', '.join(failed_ids)} with weak confirmatory "
            f"discrimination (mean AP={mean_ap:.4f}); retained only in historical/negative-result records."
        )
    else:
        disp = "retain-for-research"
        rationale = (
            f"Retained for research (not promoted for lab): failed gates {', '.join(failed_ids)} "
            f"(mean confirmatory AP={mean_ap:.4f}); kept as comparator for future post-Phase-32 research."
        )

    eff_sem: Phase16ScoreSemantics = c_cust.score_semantics
    use_cal = bool(is_prob and g5_ok and c_cust.calibration_test.calibrator_sha256 is not None)
    if use_cal:
        eff_sem = "calibrated_probability"
    eff_thr = (
        c_cust.calibration_test.calibrated_threshold
        if (use_cal and c_cust.calibration_test.calibrated_threshold is not None)
        else c_cust.selected_threshold
    )

    return CandidateSelectionDecision(
        model_id=model_id,
        implementation_revision=c_cust.implementation_revision,
        disposition=disp,
        score_semantics=eff_sem,
        selected_threshold=eff_thr,
        artifact_sha256=c_cust.artifact_sha256,
        calibrator_sha256=c_cust.calibration_test.calibrator_sha256 if use_cal else None,
        gates=gates,
        rationale=rationale,
    )


# ---------------------------------------------------------------------------
# Main Phase 16 Confirmatory Runner
# ---------------------------------------------------------------------------


def run_phase16_confirmatory_evaluation(
    pop_c: DatasetReleaseRun,
    pop_d: DatasetReleaseRun,
    *,
    protocol: BenchmarkProtocolConfig | None = None,
    seq_config: SequenceModelConfig | None = None,
    enforce_support_gates: bool = True,
) -> Phase16ConfirmatoryResult:
    """Run P16-CONF-V1a. Only the frozen design with enforced support can promote a candidate."""
    frozen_protocol = BenchmarkProtocolConfig(protocol_id=PHASE16_PROTOCOL_ID)
    proto = protocol or frozen_protocol
    frozen_sequence = SequenceModelConfig()
    cfg = seq_config or frozen_sequence

    # Support audit verifies release integrity before accessing labels or training.
    support_report = check_phase16_support_gates(pop_c, pop_d)
    if enforce_support_gates and not support_report.all_gates_passed:
        failed = [
            f"{s.fold_name}.{s.slice_name}(ep={s.distinct_positive_episodes},subj={s.distinct_positive_subjects},neg={s.negative_events})"
            for s in support_report.slices
            if not s.gate_passed
        ]
        raise ValueError("Pre-fit Phase 16 support gate failed: " + ", ".join(failed))

    # 3. Separable sanity & causality pre-check on neural implementations
    sanity = run_phase13_sanity_check(cfg)
    if not sanity.all_passed:
        raise RuntimeError("Phase 13 neural sanity/causality pre-check failed before Phase 16")

    # 4. Point-in-time feature extraction + offline/online parity + T06 on both populations
    feat_c, parity_c, t06_c = _extract_and_verify_features(pop_c.observable_events)
    feat_d, parity_d, t06_d = _extract_and_verify_features(pop_d.observable_events)
    if not (parity_c and parity_d):
        raise RuntimeError("Offline/online point-in-time feature parity failed on P16 populations")
    if not (t06_c and t06_d):
        raise RuntimeError("T06 future-invariance failed on P16 populations")

    ctx_c = _build_subgroup_context(pop_c)
    ctx_d = _build_subgroup_context(pop_d)

    # 5. Evaluate all 5 registered models across C-customer (+ C->D transfer), C-region, D-customer
    all_records: list[FoldModelRecord] = []
    c_cust_recs, freeze_payloads = _evaluate_fold_five_models(
        fold_name="C-customer",
        primary_run=pop_c,
        primary_feat_map=feat_c,
        primary_subgroup_ctx=ctx_c,
        by_region=False,
        transfer_run=pop_d,
        transfer_feat_map=feat_d,
        transfer_subgroup_ctx=ctx_d,
        protocol=proto,
        seq_config=cfg,
    )
    all_records.extend(c_cust_recs)

    c_reg_recs, _ = _evaluate_fold_five_models(
        fold_name="C-region",
        primary_run=pop_c,
        primary_feat_map=feat_c,
        primary_subgroup_ctx=ctx_c,
        by_region=True,
        transfer_run=None,
        transfer_feat_map=None,
        transfer_subgroup_ctx=None,
        protocol=proto,
        seq_config=cfg,
    )
    all_records.extend(c_reg_recs)

    d_cust_recs, _ = _evaluate_fold_five_models(
        fold_name="D-customer",
        primary_run=pop_d,
        primary_feat_map=feat_d,
        primary_subgroup_ctx=ctx_d,
        by_region=False,
        transfer_run=None,
        transfer_feat_map=None,
        transfer_subgroup_ctx=None,
        protocol=proto,
        seq_config=cfg,
    )
    all_records.extend(d_cust_recs)

    # 6. Execute focused location-uncertainty ablation (A, B, C, D1, D2) on C-customer + transfer
    ablation_res = run_location_uncertainty_experiment(
        pop_c=pop_c,
        pop_d=pop_d,
        feat_c=feat_c,
        feat_d=feat_d,
        ctx_c=ctx_c,
        ctx_d=ctx_d,
        protocol=proto,
        seq_config=cfg,
    )

    # 7. Evaluate predeclared G1–G6 gates for all 5 registered models
    five_ids = (
        RULE_BASELINE_MODEL_ID,
        STAT_BASELINE_MODEL_ID,
        TABULAR_BASELINE_MODEL_ID,
        LSTM_AE_MODEL_ID,
        CAUSAL_TCN_MODEL_ID,
    )
    # Exploratory runs can report diagnostics but cannot mint a frozen lab candidate.
    promotion_eligible = (
        enforce_support_gates
        and support_report.all_gates_passed
        and proto == frozen_protocol
        and cfg == frozen_sequence
        and pop_c.manifest.config_summary == make_phase16_release_config(arm="C", seed_offset=_C_OFFSET)
        and pop_d.manifest.config_summary == make_phase16_release_config(arm="D", seed_offset=_D_OFFSET)
    )
    raw_decisions = [
        _evaluate_candidate_gates(
            model_id=mid,
            fold_records=all_records,
            parity_ok=parity_c and parity_d,
            t06_ok=t06_c and t06_d,
            sanity_ok=sanity.all_passed,
            promotion_eligible=promotion_eligible,
            protocol=proto,
        )
        for mid in five_ids
    ]

    qualifying = [d for d in raw_decisions if d.disposition == "promote-for-lab"]
    promoted_id: str | None = None
    frozen_manifest: FrozenLabCandidateManifest | None = None
    blocking_reasons: list[str] = []

    if qualifying:
        # Rank qualifying candidates by mean confirmatory test+transfer AP (tie-break: lower transfer workload)
        def _rank_key(dec: CandidateSelectionDecision) -> tuple[float, float]:
            recs = [r for r in all_records if r.model_id == dec.model_id and r.is_representative]
            aps = [r.test_metrics.pr_auc for r in recs]
            c_rec = next(r for r in recs if r.fold_name == "C-customer")
            if c_rec.transfer_metrics is not None:
                aps.append(c_rec.transfer_metrics.pr_auc)
                tr_work = c_rec.transfer_metrics.alerts_per_1000_benign
            else:
                tr_work = 0.0
            return (statistics.mean(aps), -tr_work)

        winner = max(qualifying, key=_rank_key)
        promoted_id = winner.model_id
        # Demote any secondary qualifying candidate to retain-for-research so exactly one lab candidate is frozen
        final_decisions: list[CandidateSelectionDecision] = []
        for dec in raw_decisions:
            if dec.disposition == "promote-for-lab" and dec.model_id != promoted_id:
                final_decisions.append(
                    dec.model_copy(
                        update={
                            "disposition": "retain-for-research",
                            "rationale": (
                                dec.rationale
                                + f" Retained as secondary comparator while {promoted_id} is frozen for Phase 17."
                            )[:1024],
                        }
                    )
                )
            else:
                final_decisions.append(dec)

        fp = freeze_payloads[promoted_id]
        attach_cal = winner.score_semantics == "calibrated_probability"
        if attach_cal and (
            fp.get("calibrator") is None or fp.get("calibrated_threshold") != winner.selected_threshold
        ):
            raise ValueError(
                f"Calibrated lab candidate {promoted_id} has missing or inconsistent calibration data"
            )
        if attach_cal and fp["calibrator"].artifact_sha256 != winner.calibrator_sha256:
            raise ValueError("Frozen calibrator differs from the evaluated candidate")
        frozen_manifest = build_frozen_lab_manifest(
            candidate_model_id=promoted_id,
            implementation_revision=fp["implementation_revision"],
            model_family=fp["model_family"],
            sequence_schema_version=fp["sequence_schema_version"],
            artifact_format=fp["artifact_format"],
            artifact_sha256=fp["artifact_sha256"],
            preprocessing_version=fp["preprocessing_version"],
            selected_parameters=fp["selected_parameters"],
            selected_threshold=winner.selected_threshold,
            score_semantics=winner.score_semantics,
            calibrator=fp["calibrator"] if attach_cal else None,
            policy_version="DEMO-PAY@1",
            benchmark_protocol_id=proto.protocol_id,
            geography_dataset_version_id=pop_c.manifest.geography_dataset_version_id,
            confirmatory_dataset_ids=(pop_c.manifest.dataset_id, pop_d.manifest.dataset_id),
        )
        frozen_manifest.verify_integrity()
        gate_status: Literal["PROMOTED_FOR_LAB", "BLOCKED"] = "PROMOTED_FOR_LAB"
    else:
        final_decisions = raw_decisions
        gate_status = "BLOCKED"
        for dec in final_decisions:
            failed = [f"{g.gate_id} ({g.detail})" for g in dec.gates if not g.passed]
            blocking_reasons.append(f"{dec.model_id}: " + "; ".join(failed))

    # 8. Build complete reconciled T25 ModelEvaluationRegister (5 models + 5 ablations + 2 calibrators)
    register_entries: list[ModelEvaluationRegisterEntry] = []
    for dec in final_decisions:
        c_rec = next(
            r for r in all_records if r.model_id == dec.model_id and r.fold_name == "C-customer" and r.is_representative
        )
        tr_ap = f"{c_rec.transfer_metrics.pr_auc:.4f}" if c_rec.transfer_metrics else "N/A"
        tr_w = f"{c_rec.transfer_metrics.alerts_per_1000_benign:.2f}" if c_rec.transfer_metrics else "N/A"
        register_entries.append(
            ModelEvaluationRegisterEntry(
                model_id=dec.model_id,
                variant=c_rec.model_family,
                implementation_revision=dec.implementation_revision,
                predecessor_model_id="Phase 12/13 R2c experimental baseline",
                model_family=f"{c_rec.model_family} ({dec.score_semantics})",
                research_objective=f"Phase 16 confirmatory validation and selection ({dec.disposition}).",
                implementation_status=f"Confirmatory evaluated; disposition={dec.disposition}",
                dataset_and_split_references=(
                    f"{pop_c.manifest.dataset_id} & {pop_d.manifest.dataset_id} "
                    "(C-customer, C-region, D-customer, C->D frozen transfer)"
                ),
                experiment_references=f"Phase 16 {proto.protocol_id} confirmatory run",
                evaluation_metrics=(
                    f"C-test AP={c_rec.test_metrics.pr_auc:.4f}, R={c_rec.test_metrics.recall:.4f}, "
                    f"W={c_rec.test_metrics.alerts_per_1000_benign:.2f}/1k; "
                    f"Transfer AP={tr_ap}, W={tr_w}/1k; ep_rec={c_rec.test_incident_summary.episode_recall}."
                ),
                comparison_baseline=f"{RULE_BASELINE_MODEL_ID} & {STAT_BASELINE_MODEL_ID} at <=50/1k budget",
                disposition="Evaluated with limitations",
                evaluation_outcome=f"Phase 16 disposition: {dec.disposition}. {dec.rationale}"[:512],
                failure_reason=(
                    "None — passed G1–G6 for synthetic lab freeze."
                    if dec.disposition == "promote-for-lab"
                    else "Failed one or more predeclared Phase 16 lab-promotion gates (see rationale)."
                ),
                known_limitations="Synthetic-only populations; no real institutional data or production approval.",
                negative_results=(
                    "Budget breaches: " + ", ".join(c_rec.budget_breaches)
                    if c_rec.budget_breaches
                    else "See Phase 16 report for subgroup and missed-incident error analysis."
                ),
                reproducibility_status=(
                    f"Deterministic CPU-only replay; artifact={dec.artifact_sha256[:16]}; "
                    f"T06={t06_c and t06_d}, parity={parity_c and parity_d}."
                ),
                figures_and_tables="docs/delivery/PHASE_16_REPORT.md & docs/research/MODEL_EVALUATION_REGISTER.md",
            )
        )

    for var_id in ("A_NO_GEO", "B_OBS_GEO_ONLY", "C_GEO_UNCERT", "D1_NO_DEVICE", "D2_NO_FINANCIAL"):
        rep = next(
            r for r in ablation_res.variant_seed_runs if r.variant_id == var_id and r.is_representative
        )
        register_entries.append(
            ModelEvaluationRegisterEntry(
                model_id=ABLATION_MODEL_IDS[var_id],
                variant=var_id.lower(),
                implementation_revision=NEURAL_MODEL_REVISION,
                predecessor_model_id=CAUSAL_TCN_MODEL_ID,
                model_family=f"neural ablation ({rep.input_dim} dims)",
                research_objective=ABLATION_VARIANT_SPECS[var_id].description,
                implementation_status="Ablation evaluated; retain-for-research",
                dataset_and_split_references=(
                    f"{pop_c.manifest.dataset_id} C-customer & {pop_d.manifest.dataset_id} C->D transfer"
                ),
                experiment_references=f"Phase 16 {proto.protocol_id} location-uncertainty ablation",
                evaluation_metrics=(
                    f"C-test AP={rep.test_metrics.pr_auc:.4f}, R={rep.test_metrics.recall:.4f}, "
                    f"W={rep.test_metrics.alerts_per_1000_benign:.2f}/1k; "
                    f"Transfer AP={rep.transfer_metrics.pr_auc:.4f}, "
                    f"W={rep.transfer_metrics.alerts_per_1000_benign:.2f}/1k; "
                    f"causal_diff={rep.causal_perturbation_max_diff:.2e}."
                ),
                comparison_baseline=f"{ABLATION_MODEL_IDS['B_OBS_GEO_ONLY']} & {ABLATION_MODEL_IDS['A_NO_GEO']}",
                disposition="Evaluated with limitations",
                evaluation_outcome="Retain-for-research ablation variant on CausalTcnClassifier.",
                failure_reason="Not a standalone promotion candidate; research ablation variant.",
                known_limitations="Synthetic-only; reduced T07 study on CausalTcnClassifier (Phase 15 Transformer deferred).",
                negative_results=(
                    "Budget breaches: " + ", ".join(rep.budget_breaches)
                    if rep.budget_breaches
                    else "See Phase 16 ablation matched-recall and subgroup tables."
                ),
                reproducibility_status=f"Deterministic {len(cfg.seeds)}-seed CPU-only ablation; rep_seed={rep.seed}.",
                figures_and_tables="docs/delivery/PHASE_16_REPORT.md (Location-Uncertainty Tables)",
            )
        )

    for src_id, cal_id in (
        (TABULAR_BASELINE_MODEL_ID, CALIBRATED_LOGREG_MODEL_ID),
        (CAUSAL_TCN_MODEL_ID, CALIBRATED_TCN_MODEL_ID),
    ):
        c_rec = next(
            r for r in all_records if r.model_id == src_id and r.fold_name == "C-customer" and r.is_representative
        )
        ct = c_rec.calibration_test
        cx = c_rec.calibration_transfer
        register_entries.append(
            ModelEvaluationRegisterEntry(
                model_id=cal_id,
                variant="post-hoc-platt-calibration",
                implementation_revision="16.0",
                predecessor_model_id=src_id,
                model_family="calibration wrapper (Platt scaling)",
                research_objective=f"Evaluate calibration-split Platt scaling over {src_id} outputs.",
                implementation_status="Evaluated; retain-for-research",
                dataset_and_split_references=(
                    f"{pop_c.manifest.dataset_id} calibration -> test & {pop_d.manifest.dataset_id} transfer"
                ),
                experiment_references=f"Phase 16 {proto.protocol_id} probability calibration audit",
                evaluation_metrics=(
                    f"Test raw/cal Brier={ct.raw_brier_score}/{ct.calibrated_brier_score}, "
                    f"ECE={ct.raw_ece_10bin}/{ct.calibrated_ece_10bin}; "
                    f"Transfer raw/cal ECE={cx.raw_ece_10bin if cx else None}/{cx.calibrated_ece_10bin if cx else None}."
                ),
                comparison_baseline=f"Uncalibrated {src_id}",
                disposition="Evaluated with limitations",
                evaluation_outcome=ct.note,
                failure_reason=(
                    "Calibration wrapper evaluated independently of threshold promotion."
                    if ct.calibration_supported
                    else "Calibration split lacked both classes."
                ),
                known_limitations="2-parameter monotone Platt map fitted on synthetic calibration partition only.",
                negative_results="Monotone calibration cannot fix rank-order errors or unseen-family misses.",
                reproducibility_status=f"Deterministic Newton-Raphson Platt fit; sha256={ct.calibrator_sha256 or 'N/A'}.",
                figures_and_tables="docs/delivery/PHASE_16_REPORT.md (Calibration Audit)",
            )
        )

    register = ModelEvaluationRegister(
        protocol_id=proto.protocol_id,
        dataset_id=pop_c.manifest.dataset_id,
        entries=tuple(register_entries),
    )

    result_digest = _canonical_sha256(
        {
            "protocol_id": proto.protocol_id,
            "dataset_c": pop_c.manifest.manifest_sha256,
            "dataset_d": pop_d.manifest.manifest_sha256,
            "status": gate_status,
            "promoted": promoted_id,
            "decisions": [d.model_dump(mode="json") for d in final_decisions],
        }
    )

    return Phase16ConfirmatoryResult(
        protocol_id=proto.protocol_id,
        dataset_c_id=pop_c.manifest.dataset_id,
        dataset_c_manifest_sha256=pop_c.manifest.manifest_sha256,
        dataset_d_id=pop_d.manifest.dataset_id,
        dataset_d_manifest_sha256=pop_d.manifest.manifest_sha256,
        geography_dataset_version_id=pop_c.manifest.geography_dataset_version_id,
        offline_online_parity_verified=parity_c and parity_d,
        t06_future_invariance_verified=t06_c and t06_d,
        sanity_check_all_passed=sanity.all_passed,
        support_gate_report=support_report,
        fold_records=tuple(all_records),
        location_uncertainty_experiment=ablation_res,
        selection_decisions=tuple(final_decisions),
        selection_gate_status=gate_status,
        promoted_model_id=promoted_id,
        frozen_lab_manifest=frozen_manifest,
        blocking_reasons=tuple(blocking_reasons),
        evaluation_register=register,
        result_sha256=result_digest,
    )
