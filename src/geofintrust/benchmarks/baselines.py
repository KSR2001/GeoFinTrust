"""Phase 12 observable-only baseline models and validation-only threshold selection.

Implemented registered comparators (zero new external packages, pure Python 3.12 stdlib):
1. ``BASE-RULE-TRAVEL-V1`` (``DeterministicTravelRuleBaseline``):
   Deterministic ADR-13/T04 physical-travel, account-recovery, unseen-device, and burst rules.
2. ``BASE-STAT-ROBUST-MAD-V1`` (``RobustMadAnomalyBaseline``):
   Frozen statistical anomaly baseline fitted exclusively on eligible benign ``train`` histories
   using per-feature median + scaled MAD robust z-scores (preserving explicit missingness masks)
   plus Laplace-smoothed negative-log-likelihood surprise on discrete risk indicators.
3. ``BASE-TAB-LOGREG-V1`` (``TabularLogisticBaseline``):
   Deterministic L2-regularized tabular logistic regression with train-only standardization,
   explicit missingness indicator features, and class-balanced batch gradient descent.

SECURITY & RESEARCH BOUNDARY:
- Every model consumes ONLY ``PointInTimeFeatureVector`` instances (zero truth fields, zero
  future outcomes, zero simulator coordinates).
- Hyperparameters and operating thresholds are selected ONLY on the validation partition.
"""

from __future__ import annotations

import hashlib
import json
import math
from collections.abc import Sequence
from dataclasses import dataclass

from geofintrust.benchmarks.protocol import (
    HyperparameterTrialRecord,
    ModelFamilyKind,
    ScoreSemantics,
)
from geofintrust.features.models import PointInTimeFeatureVector

RULE_BASELINE_MODEL_ID = "BASE-RULE-TRAVEL-V1"
STAT_BASELINE_MODEL_ID = "BASE-STAT-ROBUST-MAD-V1"
TABULAR_BASELINE_MODEL_ID = "BASE-TAB-LOGREG-V1"

MAD_NORMAL_SCALE = 1.4826

STATISTICAL_BASELINE_JUSTIFICATION = (
    "**Frozen Statistical Anomaly Baseline (`BASE-STAT-ROBUST-MAD-V1`):** "
    "GeoFinTrust observable event streams combine heavy-tailed financial amounts and inter-event "
    "gaps with frequent structural missingness (e.g., network-only sessions without GPS, non-transfer "
    "events without amounts, cold-start subjects) and discrete authentication/beneficiary flags. "
    "Parametric Gaussian density estimators (such as standard Mahalanobis distance) break down "
    "under heavy tails and silently distort missing-versus-inapplicable values when zero-imputed. "
    "Therefore, prior to formal benchmarking, we freeze a distribution-free robust Median + "
    "Scaled-MAD (`1.4826 * MAD`) anomaly score over present continuous features combined with "
    "Laplace-smoothed empirical negative-log-likelihood surprise over discrete observable risk "
    "indicators, fitted strictly on eligible benign `train` histories. Missing and inapplicable "
    "features are excluded via explicit presence masks rather than imputed to zero. The bounded "
    "score `1 - exp(-mean_surprise / 2.5)` is documented strictly as an unsupervised anomaly score "
    "(never a fraud probability), with `z_clip` selected from `{4.0, 6.0, 8.0}` and the operating "
    "threshold chosen strictly on `validation` under the frozen review budget."
)


def _canonical_sha256(obj: object) -> str:
    encoded = json.dumps(obj, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _median(values: Sequence[float]) -> float:
    ordered = sorted(values)
    n = len(ordered)
    if n == 0:
        return 0.0
    mid = n // 2
    if n % 2 == 1:
        return ordered[mid]
    return 0.5 * (ordered[mid - 1] + ordered[mid])


def compute_pr_auc(scores: Sequence[float], labels: Sequence[int]) -> float:
    """Compute exact step average-precision (PR-AUC) deterministically."""
    if not scores or len(scores) != len(labels):
        return 0.0
    total_pos = sum(1 for y in labels if y == 1)
    if total_pos == 0:
        return 0.0
    # Deterministic tie-breaking: sort by (-score, label=0 before label=1 is conservative)
    paired = sorted(zip(scores, labels, strict=True), key=lambda x: (-x[0], x[1]))
    tp = 0
    fp = 0
    ap = 0.0
    for _score, y in paired:
        if y == 1:
            tp += 1
            ap += tp / (tp + fp)
        else:
            fp += 1
    return round(ap / total_pos, 6)


def evaluate_threshold(
    scores: Sequence[float],
    labels: Sequence[int],
    threshold: float,
) -> tuple[int, int, int, int, float, float, float, float]:
    """Return (tp, fp, tn, fn, precision, recall, f1, alerts_per_1000_benign)."""
    tp = fp = tn = fn = 0
    for s, y in zip(scores, labels, strict=True):
        pred = s >= threshold
        if y == 1:
            if pred:
                tp += 1
            else:
                fn += 1
        else:
            if pred:
                fp += 1
            else:
                tn += 1
    prec = tp / (tp + fp) if (tp + fp) > 0 else 0.0
    rec = tp / (tp + fn) if (tp + fn) > 0 else 0.0
    f1 = (2.0 * prec * rec / (prec + rec)) if (prec + rec) > 0 else 0.0
    benign_n = fp + tn
    alerts_per_1k = ((tp + fp) * 1000.0 / benign_n) if benign_n > 0 else 0.0
    return tp, fp, tn, fn, prec, rec, f1, alerts_per_1k


def select_validation_threshold(
    scores: Sequence[float],
    labels: Sequence[int],
    *,
    max_alerts_per_1000_benign: float,
) -> tuple[float, float, float]:
    """Choose operating threshold on VALIDATION ONLY maximizing F1 under the frozen alert budget.

    Returns ``(selected_threshold, validation_f1, validation_alerts_per_1000_benign)``.
    """
    if not scores:
        return 0.5, 0.0, 0.0
    unique_scores = sorted({round(s, 6) for s in scores}, reverse=True)
    candidates = [1.0, *unique_scores]

    best_under_budget: tuple[float, float, float, float] | None = None
    fallback_lowest_alerts: tuple[float, float, float, float] | None = None

    for thr in candidates:
        _tp, _fp, _tn, _fn, _p, rec, f1, alerts_1k = evaluate_threshold(scores, labels, thr)
        # Fallback tracks lowest alert rate, breaking ties by higher F1 then higher threshold
        fb_key = (-alerts_1k, f1, rec, thr)
        if fallback_lowest_alerts is None or fb_key > (
            -fallback_lowest_alerts[3],
            fallback_lowest_alerts[1],
            fallback_lowest_alerts[2],
            fallback_lowest_alerts[0],
        ):
            fallback_lowest_alerts = (thr, f1, rec, alerts_1k)

        if alerts_1k <= max_alerts_per_1000_benign + 1e-9:
            cand_key = (f1, rec, -alerts_1k, thr)
            if best_under_budget is None or cand_key > (
                best_under_budget[1],
                best_under_budget[2],
                -best_under_budget[3],
                best_under_budget[0],
            ):
                best_under_budget = (thr, f1, rec, alerts_1k)

    chosen = best_under_budget if best_under_budget is not None else fallback_lowest_alerts
    assert chosen is not None
    return round(chosen[0], 6), round(chosen[1], 6), round(chosen[3], 4)


# ---------------------------------------------------------------------------
# Baseline 1: BASE-RULE-TRAVEL-V1 (Deterministic ADR-13/T04 travel & session rules)
# ---------------------------------------------------------------------------


class DeterministicTravelRuleBaseline:
    """Deterministic observable-only travel/session rule comparator (ADR-13 / T04 compliant)."""

    model_id: str = RULE_BASELINE_MODEL_ID
    variant: str = "adr13-travel-session-rules"
    implementation_revision: str = "12"
    model_family: ModelFamilyKind = "rule"
    score_semantics: ScoreSemantics = "rule_severity"

    def __init__(self, *, speed_threshold_mps: float = 35.0) -> None:
        self.speed_threshold_mps = speed_threshold_mps
        self.threshold: float = 0.5
        self.trials: tuple[HyperparameterTrialRecord, ...] = ()

    def score_one(self, vec: PointInTimeFeatureVector) -> float:
        score = 0.0
        # ADR-13 / T04: physical travel speed ONLY fires when computed from valid physical estimates
        if (
            vec.implied_min_physical_speed_mps is not None
            and vec.implied_min_physical_speed_mps > self.speed_threshold_mps
        ):
            score += 0.55

        # Account-recovery / unseen-device / weak-auth rules
        if vec.prior_recovery_event_count_24h > 0:
            score += 0.30
        if vec.device_seen_before is False and not vec.is_cold_start:
            score += 0.25
        if vec.device_changed_from_prev_event is True and vec.auth_mfa_fresh is False:
            score += 0.15
        if vec.prior_failed_auth_count_1h >= 2:
            score += 0.20

        # Transfer & beneficiary structuring / high-amount rules
        if vec.new_beneficiary_flag is True:
            score += 0.20
            if vec.device_seen_before is False or vec.prior_recovery_event_count_24h > 0:
                score += 0.20
        if vec.prior_distinct_intents_10m >= 2:
            score += 0.30
        if (
            vec.amount_deviation_zscore is not None and vec.amount_deviation_zscore >= 3.0
        ) or (
            vec.amount_ratio_to_prior_mean is not None
            and vec.amount_ratio_to_prior_mean >= 3.5
        ):
            score += 0.20

        # Network proxy signal alone NEVER triggers physical travel or blocks; mild auxiliary note
        # only when combined with unseen network endpoint and transfer to new beneficiary
        if (
            vec.proxy_signal_code == "confirmed"
            and vec.network_endpoint_seen_before is False
            and vec.new_beneficiary_flag is True
        ):
            score += 0.10

        return round(min(1.0, score), 6)

    def score_batch(self, vectors: Sequence[PointInTimeFeatureVector]) -> tuple[float, ...]:
        return tuple(self.score_one(v) for v in vectors)

    def select_on_validation(
        self,
        val_vectors: Sequence[PointInTimeFeatureVector],
        val_labels: Sequence[int],
        *,
        speed_grid_mps: Sequence[float],
        max_alerts_per_1000_benign: float,
    ) -> None:
        raw_trials: list[tuple[float, float, float, float, float]] = []
        for speed_mps in speed_grid_mps:
            self.speed_threshold_mps = float(speed_mps)
            val_scores = self.score_batch(val_vectors)
            pr_auc = compute_pr_auc(val_scores, val_labels)
            thr, f1, alerts_1k = select_validation_threshold(
                val_scores, val_labels, max_alerts_per_1000_benign=max_alerts_per_1000_benign
            )
            raw_trials.append((float(speed_mps), pr_auc, f1, alerts_1k, thr))

        best_idx = max(
            range(len(raw_trials)),
            key=lambda i: (raw_trials[i][2], raw_trials[i][1], -raw_trials[i][3]),
        )
        self.speed_threshold_mps = raw_trials[best_idx][0]
        self.threshold = raw_trials[best_idx][4]
        self.trials = tuple(
            HyperparameterTrialRecord(
                trial_index=idx + 1,
                params_summary=f"speed_threshold_mps={t[0]:.1f}",
                validation_pr_auc=t[1],
                validation_f1_at_budget=t[2],
                validation_alerts_per_1000_benign=t[3],
                selected_threshold=t[4],
                is_selected=(idx == best_idx),
            )
            for idx, t in enumerate(raw_trials)
        )

    def artifact_sha256(self) -> str:
        return _canonical_sha256(
            {
                "model_id": self.model_id,
                "revision": self.implementation_revision,
                "speed_threshold_mps": self.speed_threshold_mps,
                "threshold": self.threshold,
            }
        )


# ---------------------------------------------------------------------------
# Baseline 2: BASE-STAT-ROBUST-MAD-V1 (Documented statistical anomaly baseline)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class _RobustFeatureStat:
    name: str
    median: float
    scale: float


class RobustMadAnomalyBaseline:
    """Frozen Phase 12 statistical anomaly baseline fitted on benign train histories only."""

    model_id: str = STAT_BASELINE_MODEL_ID
    variant: str = "robust-mad-discrete-nll"
    implementation_revision: str = "12"
    model_family: ModelFamilyKind = "statistical"
    score_semantics: ScoreSemantics = "unsupervised_anomaly"

    _CONTINUOUS_FIELDS: tuple[str, ...] = (
        "prior_event_count_1h",
        "prior_event_count_24h",
        "prior_distinct_devices_count",
        "prior_failed_auth_count_1h",
        "prior_recovery_event_count_24h",
        "prior_distinct_intents_10m",
        "amount_minor_log1p",
        "amount_ratio_to_prior_mean",
        "seconds_since_prev_event_log1p",
        "observed_region_transition_count_24h",
        "implied_min_physical_speed_mps",
    )
    _DISCRETE_FLAGS: tuple[str, ...] = (
        "unseen_device_warm",
        "device_changed",
        "mfa_not_fresh",
        "new_beneficiary",
        "unseen_network_endpoint",
        "nocturnal_utc",
        "recovery_recent",
        "high_velocity_intents",
    )

    def __init__(self, *, z_clip: float = 6.0) -> None:
        self.z_clip = z_clip
        self.threshold: float = 0.5
        self._cont_stats: dict[str, _RobustFeatureStat] = {}
        self._flag_pos_rate: dict[str, float] = {}
        self.trials: tuple[HyperparameterTrialRecord, ...] = ()

    @staticmethod
    def _extract_continuous(vec: PointInTimeFeatureVector) -> dict[str, float | None]:
        return {
            "prior_event_count_1h": float(vec.prior_event_count_1h),
            "prior_event_count_24h": float(vec.prior_event_count_24h),
            "prior_distinct_devices_count": float(vec.prior_distinct_devices_count),
            "prior_failed_auth_count_1h": float(vec.prior_failed_auth_count_1h),
            "prior_recovery_event_count_24h": float(vec.prior_recovery_event_count_24h),
            "prior_distinct_intents_10m": float(vec.prior_distinct_intents_10m),
            "amount_minor_log1p": (
                math.log1p(vec.amount_minor) if vec.amount_minor is not None else None
            ),
            "amount_ratio_to_prior_mean": vec.amount_ratio_to_prior_mean,
            "seconds_since_prev_event_log1p": (
                math.log1p(vec.seconds_since_prev_event)
                if vec.seconds_since_prev_event is not None
                else None
            ),
            "observed_region_transition_count_24h": float(
                vec.observed_region_transition_count_24h
            ),
            "implied_min_physical_speed_mps": vec.implied_min_physical_speed_mps,
        }

    @staticmethod
    def _extract_discrete(vec: PointInTimeFeatureVector) -> dict[str, bool | None]:
        return {
            "unseen_device_warm": (
                (not vec.device_seen_before) and (not vec.is_cold_start)
                if vec.device_seen_before is not None
                else None
            ),
            "device_changed": vec.device_changed_from_prev_event,
            "mfa_not_fresh": (
                (not vec.auth_mfa_fresh) if vec.auth_mfa_fresh is not None else None
            ),
            "new_beneficiary": vec.new_beneficiary_flag,
            "unseen_network_endpoint": (
                (not vec.network_endpoint_seen_before)
                if vec.network_endpoint_seen_before is not None
                else None
            ),
            "nocturnal_utc": vec.is_nocturnal_utc,
            "recovery_recent": vec.prior_recovery_event_count_24h > 0,
            "high_velocity_intents": vec.prior_distinct_intents_10m >= 2,
        }

    def fit_benign_train(self, benign_train_vectors: Sequence[PointInTimeFeatureVector]) -> None:
        """Fit robust median/MAD scales and empirical discrete tail rates on benign train only."""
        cont_values: dict[str, list[float]] = {k: [] for k in self._CONTINUOUS_FIELDS}
        flag_true: dict[str, int] = {k: 0 for k in self._DISCRETE_FLAGS}
        flag_present: dict[str, int] = {k: 0 for k in self._DISCRETE_FLAGS}

        for vec in benign_train_vectors:
            c_map = self._extract_continuous(vec)
            for name, val in c_map.items():
                if val is not None:
                    cont_values[name].append(val)
            d_map = self._extract_discrete(vec)
            for name, val in d_map.items():
                if val is not None:
                    flag_present[name] += 1
                    if val:
                        flag_true[name] += 1

        self._cont_stats = {}
        for name in self._CONTINUOUS_FIELDS:
            vals = cont_values[name]
            if not vals:
                self._cont_stats[name] = _RobustFeatureStat(name=name, median=0.0, scale=1.0)
                continue
            med = _median(vals)
            abs_devs = [abs(v - med) for v in vals]
            mad = _median(abs_devs)
            # When MAD is 0 (sparse benign counters), fall back to empirical std or 1.0
            if mad > 1e-9:
                scale = MAD_NORMAL_SCALE * mad
            else:
                mean = sum(vals) / len(vals)
                std = math.sqrt(sum((v - mean) ** 2 for v in vals) / max(1, len(vals) - 1))
                scale = max(std, 1.0)
            self._cont_stats[name] = _RobustFeatureStat(
                name=name, median=round(med, 6), scale=round(max(scale, 0.25), 6)
            )

        # Laplace-smoothed positive rates on benign train
        self._flag_pos_rate = {}
        for name in self._DISCRETE_FLAGS:
            n_pres = flag_present[name]
            rate = (flag_true[name] + 1.0) / (n_pres + 2.0)
            self._flag_pos_rate[name] = round(min(max(rate, 1e-4), 1.0 - 1e-4), 6)

    def score_one(self, vec: PointInTimeFeatureVector) -> float:
        c_map = self._extract_continuous(vec)
        d_map = self._extract_discrete(vec)

        surprises: list[float] = []
        for name, val in c_map.items():
            if val is None:
                continue  # Missing/inapplicable excluded explicitly via mask
            st = self._cont_stats.get(name)
            if st is None:
                continue
            # One-sided upper-tail robust deviation for non-negative risk counts/ratios/speeds
            z = max(0.0, (val - st.median) / st.scale)
            surprises.append(min(z, self.z_clip))

        for name, val in d_map.items():
            if val is None:
                continue
            p_true = self._flag_pos_rate.get(name, 0.5)
            if val:
                # Positive risk indicator surprise = -log(p_benign_true), clipped
                surprises.append(min(-math.log(p_true), self.z_clip))
            else:
                surprises.append(0.0)

        if not surprises:
            return 0.0
        mean_surprise = sum(surprises) / len(surprises)
        max_surprise = max(surprises)
        combined = 0.65 * mean_surprise + 0.35 * max_surprise
        score = 1.0 - math.exp(-combined / 2.5)
        return round(min(max(score, 0.0), 1.0), 6)

    def score_batch(self, vectors: Sequence[PointInTimeFeatureVector]) -> tuple[float, ...]:
        return tuple(self.score_one(v) for v in vectors)

    def select_on_validation(
        self,
        val_vectors: Sequence[PointInTimeFeatureVector],
        val_labels: Sequence[int],
        *,
        z_clip_grid: Sequence[float],
        max_alerts_per_1000_benign: float,
    ) -> None:
        raw_trials: list[tuple[float, float, float, float, float]] = []
        for z_clip in z_clip_grid:
            self.z_clip = float(z_clip)
            val_scores = self.score_batch(val_vectors)
            pr_auc = compute_pr_auc(val_scores, val_labels)
            thr, f1, alerts_1k = select_validation_threshold(
                val_scores, val_labels, max_alerts_per_1000_benign=max_alerts_per_1000_benign
            )
            raw_trials.append((float(z_clip), pr_auc, f1, alerts_1k, thr))

        best_idx = max(
            range(len(raw_trials)),
            key=lambda i: (raw_trials[i][2], raw_trials[i][1], -raw_trials[i][3]),
        )
        self.z_clip = raw_trials[best_idx][0]
        self.threshold = raw_trials[best_idx][4]
        self.trials = tuple(
            HyperparameterTrialRecord(
                trial_index=idx + 1,
                params_summary=f"z_clip={t[0]:.1f}",
                validation_pr_auc=t[1],
                validation_f1_at_budget=t[2],
                validation_alerts_per_1000_benign=t[3],
                selected_threshold=t[4],
                is_selected=(idx == best_idx),
            )
            for idx, t in enumerate(raw_trials)
        )

    def artifact_sha256(self) -> str:
        return _canonical_sha256(
            {
                "model_id": self.model_id,
                "revision": self.implementation_revision,
                "z_clip": self.z_clip,
                "threshold": self.threshold,
                "cont_stats": {
                    k: {"median": s.median, "scale": s.scale}
                    for k, s in sorted(self._cont_stats.items())
                },
                "flag_pos_rate": dict(sorted(self._flag_pos_rate.items())),
            }
        )


# ---------------------------------------------------------------------------
# Baseline 3: BASE-TAB-LOGREG-V1 (Simple supervised tabular logistic regression)
# ---------------------------------------------------------------------------


_TABULAR_FEATURE_NAMES: tuple[str, ...] = (
    "prior_event_count_1h_log1p",
    "prior_event_count_24h_log1p",
    "prior_event_count_7d_log1p",
    "is_cold_start",
    "observed_device_present",
    "device_seen_before_val",
    "device_seen_before_missing",
    "prior_distinct_devices_count",
    "device_changed_val",
    "device_changed_missing",
    "auth_verification_level_val",
    "auth_mfa_fresh_val",
    "auth_mfa_fresh_missing",
    "prior_failed_auth_count_1h",
    "prior_recovery_event_count_24h",
    "is_transfer_event",
    "amount_minor_log1p",
    "amount_deviation_zscore_val",
    "amount_deviation_zscore_missing",
    "new_beneficiary_val",
    "beneficiary_familiar_val",
    "prior_distinct_intents_10m",
    "seconds_since_prev_event_log1p",
    "is_nocturnal_utc",
    "physical_position_present",
    "network_endpoint_present",
    "proxy_confirmed_flag",
    "network_endpoint_seen_before_val",
    "observed_region_transition_count_24h",
    "implied_min_physical_speed_log1p",
    "implied_min_physical_speed_missing",
)


def _featurize_tabular(vec: PointInTimeFeatureVector) -> tuple[float, ...]:
    """Convert PointInTimeFeatureVector to explicit value + missingness-mask numeric tuple."""
    return (
        math.log1p(vec.prior_event_count_1h),
        math.log1p(vec.prior_event_count_24h),
        math.log1p(vec.prior_event_count_7d),
        1.0 if vec.is_cold_start else 0.0,
        1.0 if vec.observed_device_present else 0.0,
        1.0 if vec.device_seen_before is True else 0.0,
        1.0 if vec.device_seen_before is None else 0.0,
        float(vec.prior_distinct_devices_count),
        1.0 if vec.device_changed_from_prev_event is True else 0.0,
        1.0 if vec.device_changed_from_prev_event is None else 0.0,
        float(vec.auth_verification_level) if vec.auth_verification_level is not None else 0.0,
        1.0 if vec.auth_mfa_fresh is True else 0.0,
        1.0 if vec.auth_mfa_fresh is None else 0.0,
        float(vec.prior_failed_auth_count_1h),
        float(vec.prior_recovery_event_count_24h),
        1.0 if vec.is_transfer_event else 0.0,
        math.log1p(vec.amount_minor) if vec.amount_minor is not None else 0.0,
        max(-10.0, min(10.0, vec.amount_deviation_zscore))
        if vec.amount_deviation_zscore is not None
        else 0.0,
        1.0 if vec.amount_deviation_zscore is None else 0.0,
        1.0 if vec.new_beneficiary_flag is True else 0.0,
        1.0 if vec.beneficiary_familiar is True else 0.0,
        float(vec.prior_distinct_intents_10m),
        math.log1p(vec.seconds_since_prev_event)
        if vec.seconds_since_prev_event is not None
        else 0.0,
        1.0 if vec.is_nocturnal_utc else 0.0,
        1.0 if vec.physical_position_present else 0.0,
        1.0 if vec.network_endpoint_present else 0.0,
        1.0 if vec.proxy_signal_code == "confirmed" else 0.0,
        1.0 if vec.network_endpoint_seen_before is True else 0.0,
        float(vec.observed_region_transition_count_24h),
        math.log1p(vec.implied_min_physical_speed_mps)
        if vec.implied_min_physical_speed_mps is not None
        else 0.0,
        1.0 if vec.implied_min_physical_speed_mps is None else 0.0,
    )


def _sigmoid(z: float) -> float:
    if z >= 35.0:
        return 1.0 - 1e-15
    if z <= -35.0:
        return 1e-15
    return 1.0 / (1.0 + math.exp(-z))


class TabularLogisticBaseline:
    """Deterministic L2-regularized tabular logistic regression with missingness indicators."""

    model_id: str = TABULAR_BASELINE_MODEL_ID
    variant: str = "l2-logreg-missingness-masks"
    implementation_revision: str = "12"
    model_family: ModelFamilyKind = "classical"
    score_semantics: ScoreSemantics = "uncalibrated_probability"

    def __init__(self) -> None:
        d = len(_TABULAR_FEATURE_NAMES)
        self.l2_strength: float = 1.0
        self.threshold: float = 0.5
        self._means: list[float] = [0.0] * d
        self._stds: list[float] = [1.0] * d
        self._weights: list[float] = [0.0] * d
        self._bias: float = 0.0
        self.trials: tuple[HyperparameterTrialRecord, ...] = ()

    def _fit_scaler(self, rows: Sequence[tuple[float, ...]]) -> None:
        d = len(_TABULAR_FEATURE_NAMES)
        n = len(rows)
        if n == 0:
            self._means = [0.0] * d
            self._stds = [1.0] * d
            return
        means = [sum(row[j] for row in rows) / n for j in range(d)]
        stds: list[float] = []
        for j in range(d):
            var = sum((row[j] - means[j]) ** 2 for row in rows) / max(1, n - 1)
            sd = math.sqrt(var)
            stds.append(sd if sd > 1e-8 else 1.0)
        self._means = means
        self._stds = stds

    def _transform_row(self, row: tuple[float, ...]) -> list[float]:
        return [
            max(-8.0, min(8.0, (row[j] - self._means[j]) / self._stds[j]))
            for j in range(len(row))
        ]

    def _fit_weights(
        self,
        std_rows: Sequence[list[float]],
        labels: Sequence[int],
        *,
        l2_strength: float,
        max_epochs: int,
        learning_rate: float,
    ) -> tuple[list[float], float]:
        d = len(_TABULAR_FEATURE_NAMES)
        n = len(std_rows)
        if n == 0:
            return [0.0] * d, 0.0
        pos_n = sum(1 for y in labels if y == 1)
        neg_n = n - pos_n
        if pos_n == 0 or neg_n == 0:
            return [0.0] * d, (-4.0 if pos_n == 0 else 4.0)

        # Class-balanced weights to handle rare synthetic incident base rates cleanly
        w_pos = n / (2.0 * pos_n)
        w_neg = n / (2.0 * neg_n)
        sample_weights = [w_pos if y == 1 else w_neg for y in labels]
        weight_sum = sum(sample_weights)

        weights = [0.0] * d
        bias = math.log(pos_n / neg_n)

        for _epoch in range(max_epochs):
            grad_w = [0.0] * d
            grad_b = 0.0
            for x, y, sw in zip(std_rows, labels, sample_weights, strict=True):
                z = bias + sum(w * xi for w, xi in zip(weights, x, strict=True))
                err = (_sigmoid(z) - y) * sw
                grad_b += err
                for j in range(d):
                    grad_w[j] += err * x[j]

            inv_w = 1.0 / weight_sum
            bias -= learning_rate * (grad_b * inv_w)
            for j in range(d):
                reg_grad = grad_w[j] * inv_w + (l2_strength / n) * weights[j]
                weights[j] -= learning_rate * reg_grad

        return weights, bias

    def fit_and_select(
        self,
        train_vectors: Sequence[PointInTimeFeatureVector],
        train_labels: Sequence[int],
        val_vectors: Sequence[PointInTimeFeatureVector],
        val_labels: Sequence[int],
        *,
        l2_grid: Sequence[float],
        max_epochs: int,
        learning_rate: float,
        max_alerts_per_1000_benign: float,
    ) -> None:
        """Fit strictly on train; select l2_strength and threshold strictly on validation."""
        raw_train = [_featurize_tabular(v) for v in train_vectors]
        self._fit_scaler(raw_train)
        std_train = [self._transform_row(r) for r in raw_train]
        std_val = [self._transform_row(_featurize_tabular(v)) for v in val_vectors]

        candidates: list[tuple[float, list[float], float, float, float, float, float]] = []
        for l2 in l2_grid:
            w, b = self._fit_weights(
                std_train,
                train_labels,
                l2_strength=float(l2),
                max_epochs=max_epochs,
                learning_rate=learning_rate,
            )
            val_scores = [
                round(_sigmoid(b + sum(wj * xj for wj, xj in zip(w, x, strict=True))), 6)
                for x in std_val
            ]
            pr_auc = compute_pr_auc(val_scores, val_labels)
            thr, f1, alerts_1k = select_validation_threshold(
                val_scores, val_labels, max_alerts_per_1000_benign=max_alerts_per_1000_benign
            )
            candidates.append((float(l2), w, b, pr_auc, f1, alerts_1k, thr))

        best_idx = max(
            range(len(candidates)),
            key=lambda i: (candidates[i][4], candidates[i][3], -candidates[i][5]),
        )
        best = candidates[best_idx]
        self.l2_strength = best[0]
        self._weights = best[1]
        self._bias = best[2]
        self.threshold = best[6]
        self.trials = tuple(
            HyperparameterTrialRecord(
                trial_index=idx + 1,
                params_summary=f"l2={c[0]:g}, max_epochs={max_epochs}, lr={learning_rate:g}",
                validation_pr_auc=c[3],
                validation_f1_at_budget=c[4],
                validation_alerts_per_1000_benign=c[5],
                selected_threshold=c[6],
                is_selected=(idx == best_idx),
            )
            for idx, c in enumerate(candidates)
        )

    def score_one(self, vec: PointInTimeFeatureVector) -> float:
        x = self._transform_row(_featurize_tabular(vec))
        z = self._bias + sum(w * xi for w, xi in zip(self._weights, x, strict=True))
        return round(_sigmoid(z), 6)

    def score_batch(self, vectors: Sequence[PointInTimeFeatureVector]) -> tuple[float, ...]:
        return tuple(self.score_one(v) for v in vectors)

    def artifact_sha256(self) -> str:
        return _canonical_sha256(
            {
                "model_id": self.model_id,
                "revision": self.implementation_revision,
                "l2_strength": self.l2_strength,
                "threshold": self.threshold,
                "means": [round(m, 6) for m in self._means],
                "stds": [round(s, 6) for s in self._stds],
                "weights": [round(w, 6) for w in self._weights],
                "bias": round(self._bias, 6),
            }
        )
