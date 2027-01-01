"""Observable-only point-in-time sequence window builder for Phase 13 neural models.

SECURITY & RESEARCH BOUNDARY:
- Consumes strictly ``PointInTimeFeatureVector`` instances (zero truth fields, zero labels,
  zero future outcomes).
- Every window ending at target event ``t`` includes ONLY same-tenant, same-subject events
  satisfying ``occurred_at <= t.occurred_at AND available_at <= t.available_at`` (T06).
- Keeps continuous values, binary indicators, explicit presence masks, temporal encodings,
  and step padding masks cleanly separated so missing/inapplicable fields are never silently
  treated as observed zeros.
"""

from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

from geofintrust.features.models import PointInTimeFeatureVector

CONTINUOUS_FEATURE_NAMES: tuple[str, ...] = (
    "prior_event_count_1h_log1p",
    "prior_event_count_24h_log1p",
    "prior_event_count_7d_log1p",
    "prior_distinct_devices_count",
    "prior_failed_auth_count_1h",
    "prior_recovery_event_count_24h",
    "amount_minor_log1p",
    "amount_deviation_zscore",
    "amount_ratio_to_prior_mean_log1p",
    "prior_distinct_intents_10m",
    "physical_confidence",
    "physical_precision_meters_log1p",
    "observed_region_transition_count_24h",
    "implied_min_physical_speed_mps_log1p",
)

BINARY_FEATURE_NAMES: tuple[str, ...] = (
    "is_cold_start",
    "observed_device_present",
    "device_seen_before",
    "device_changed_from_prev_event",
    "auth_mfa_fresh",
    "is_transfer_event",
    "new_beneficiary_flag",
    "beneficiary_familiar",
    "physical_position_present",
    "network_endpoint_present",
    "proxy_confirmed_or_possible",
    "network_endpoint_seen_before",
    "is_nocturnal_utc",
)

TIME_FEATURE_NAMES: tuple[str, ...] = (
    "seconds_since_prev_event_log1p",
    "seconds_to_window_end_log1p",
    "availability_lag_seconds_log1p",
    "utc_hour_sin",
    "utc_hour_cos",
)

NUM_CONTINUOUS = len(CONTINUOUS_FEATURE_NAMES)
NUM_BINARY = len(BINARY_FEATURE_NAMES)
NUM_TIME = len(TIME_FEATURE_NAMES)
# Model input per timestep: [cont_vals, cont_mask, bin_vals, bin_mask, time_vals]
STEP_INPUT_DIM = NUM_CONTINUOUS * 2 + NUM_BINARY * 2 + NUM_TIME


@dataclass(frozen=True)
class SequenceTensorBatch:
    """Typed NumPy sequence batch ready for CPU PyTorch LSTM AE and Causal TCN."""

    inputs: np.ndarray  # [N, L, STEP_INPUT_DIM] float32
    cont_targets: np.ndarray  # [N, L, NUM_CONTINUOUS] float32 (standardized)
    cont_masks: np.ndarray  # [N, L, NUM_CONTINUOUS] float32 (1=present, 0=missing/pad)
    bin_targets: np.ndarray  # [N, L, NUM_BINARY] float32 (0/1)
    bin_masks: np.ndarray  # [N, L, NUM_BINARY] float32 (1=present, 0=missing/pad)
    valid_steps: np.ndarray  # [N, L] float32 (1=real event, 0=left-pad)
    event_keys: tuple[tuple[str, str, str], ...]


def _extract_raw_continuous(vec: PointInTimeFeatureVector) -> tuple[list[float], list[float]]:
    raw: list[float | None] = [
        math.log1p(vec.prior_event_count_1h),
        math.log1p(vec.prior_event_count_24h),
        math.log1p(vec.prior_event_count_7d),
        float(vec.prior_distinct_devices_count),
        float(vec.prior_failed_auth_count_1h),
        float(vec.prior_recovery_event_count_24h),
        math.log1p(vec.amount_minor) if vec.amount_minor is not None else None,
        max(-10.0, min(10.0, vec.amount_deviation_zscore))
        if vec.amount_deviation_zscore is not None
        else None,
        math.log1p(vec.amount_ratio_to_prior_mean)
        if vec.amount_ratio_to_prior_mean is not None
        else None,
        float(vec.prior_distinct_intents_10m),
        vec.physical_confidence,
        math.log1p(vec.physical_precision_meters)
        if vec.physical_precision_meters is not None
        else None,
        float(vec.observed_region_transition_count_24h),
        math.log1p(vec.implied_min_physical_speed_mps)
        if vec.implied_min_physical_speed_mps is not None
        else None,
    ]
    vals = [0.0 if v is None else float(v) for v in raw]
    masks = [0.0 if v is None else 1.0 for v in raw]
    return vals, masks


def _extract_raw_binary(vec: PointInTimeFeatureVector) -> tuple[list[float], list[float]]:
    raw: list[bool | None] = [
        vec.is_cold_start,
        vec.observed_device_present,
        vec.device_seen_before,
        vec.device_changed_from_prev_event,
        vec.auth_mfa_fresh,
        vec.is_transfer_event,
        vec.new_beneficiary_flag,
        vec.beneficiary_familiar,
        vec.physical_position_present,
        vec.network_endpoint_present,
        (
            vec.proxy_signal_code in ("possible", "confirmed")
            if vec.proxy_signal_code != "inapplicable"
            else None
        ),
        vec.network_endpoint_seen_before,
        vec.is_nocturnal_utc,
    ]
    vals = [1.0 if v is True else 0.0 for v in raw]
    masks = [0.0 if v is None else 1.0 for v in raw]
    return vals, masks


def _extract_time_encoding(
    vec: PointInTimeFeatureVector,
    *,
    seconds_to_end: float,
) -> list[float]:
    angle = 2.0 * math.pi * (vec.utc_hour_of_day / 24.0)
    prev_gap = vec.seconds_since_prev_event if vec.seconds_since_prev_event is not None else 0.0
    return [
        math.log1p(max(0.0, prev_gap)) / 12.0,
        math.log1p(max(0.0, seconds_to_end)) / 12.0,
        math.log1p(max(0.0, vec.availability_lag_seconds)) / 10.0,
        math.sin(angle),
        math.cos(angle),
    ]


class SequenceWindowBuilder:
    """Fits train-only continuous feature scaling and builds causal L-step history windows."""

    def __init__(self, *, sequence_length: int = 32) -> None:
        if not 4 <= sequence_length <= 64:
            raise ValueError("Sequence length must be between 4 and 64")
        self.sequence_length = sequence_length
        self.means: tuple[float, ...] = (0.0,) * NUM_CONTINUOUS
        self.stds: tuple[float, ...] = (1.0,) * NUM_CONTINUOUS

    def fit_scaler(self, train_vectors: Sequence[PointInTimeFeatureVector]) -> None:
        """Fit mean and std strictly on observed (non-missing) continuous features in train."""
        sums = [0.0] * NUM_CONTINUOUS
        counts = [0] * NUM_CONTINUOUS
        raw_rows: list[tuple[list[float], list[float]]] = []
        for vec in train_vectors:
            vals, masks = _extract_raw_continuous(vec)
            raw_rows.append((vals, masks))
            for j in range(NUM_CONTINUOUS):
                if masks[j] > 0.5:
                    sums[j] += vals[j]
                    counts[j] += 1

        means = [sums[j] / counts[j] if counts[j] > 0 else 0.0 for j in range(NUM_CONTINUOUS)]
        sq_diffs = [0.0] * NUM_CONTINUOUS
        for vals, masks in raw_rows:
            for j in range(NUM_CONTINUOUS):
                if masks[j] > 0.5:
                    sq_diffs[j] += (vals[j] - means[j]) ** 2
        stds: list[float] = []
        for j in range(NUM_CONTINUOUS):
            if counts[j] > 1:
                sd = math.sqrt(sq_diffs[j] / (counts[j] - 1))
                stds.append(sd if sd > 1e-6 else 1.0)
            else:
                stds.append(1.0)

        self.means = tuple(round(m, 6) for m in means)
        self.stds = tuple(round(s, 6) for s in stds)

    def _standardize_cont(self, vals: Sequence[float], masks: Sequence[float]) -> list[float]:
        out: list[float] = []
        for j in range(NUM_CONTINUOUS):
            if masks[j] > 0.5:
                z = (vals[j] - self.means[j]) / self.stds[j]
                out.append(max(-8.0, min(8.0, z)))
            else:
                out.append(0.0)
        return out

    def build_windows(
        self,
        all_vectors: Sequence[PointInTimeFeatureVector],
        target_keys: Sequence[tuple[str, str, str]],
    ) -> SequenceTensorBatch:
        """Build causal L-step windows for target_keys using strictly prior visible events."""
        # Pre-encode static per-event continuous/binary vectors once for speed
        by_subject: dict[tuple[str, str], list[PointInTimeFeatureVector]] = defaultdict(list)
        encoded_cache: dict[
            tuple[str, str, str],
            tuple[list[float], list[float], list[float], list[float]],
        ] = {}
        vec_by_key: dict[tuple[str, str, str], PointInTimeFeatureVector] = {}

        for vec in all_vectors:
            key = (vec.tenant_id, vec.source, vec.event_id)
            if vec.decision_at != vec.available_at:
                raise ValueError("Sequence windows require availability-time features")
            if key in vec_by_key:
                raise ValueError("Duplicate event in sequence history")
            vec_by_key[key] = vec
            by_subject[(vec.tenant_id, vec.subject_ref)].append(vec)
            c_raw, c_mask = _extract_raw_continuous(vec)
            c_std = self._standardize_cont(c_raw, c_mask)
            b_vals, b_mask = _extract_raw_binary(vec)
            encoded_cache[key] = (c_std, c_mask, b_vals, b_mask)

        for subj_list in by_subject.values():
            subj_list.sort(
                key=lambda v: (v.occurred_at, v.available_at, v.source, v.event_id)
            )

        n = len(target_keys)
        seq_len = self.sequence_length
        inputs = np.zeros((n, seq_len, STEP_INPUT_DIM), dtype=np.float32)
        cont_targets = np.zeros((n, seq_len, NUM_CONTINUOUS), dtype=np.float32)
        cont_masks = np.zeros((n, seq_len, NUM_CONTINUOUS), dtype=np.float32)
        bin_targets = np.zeros((n, seq_len, NUM_BINARY), dtype=np.float32)
        bin_masks = np.zeros((n, seq_len, NUM_BINARY), dtype=np.float32)
        valid_steps = np.zeros((n, seq_len), dtype=np.float32)

        for row_idx, key in enumerate(target_keys):
            target = vec_by_key[key]
            subj_events = by_subject[(target.tenant_id, target.subject_ref)]
            t_sort = (target.occurred_at, target.available_at, target.source, target.event_id)

            # Strict point-in-time T06 filter: occurred_at <= target AND available_at <= target
            eligible = [
                ev
                for ev in subj_events
                if ev.occurred_at <= target.occurred_at
                and ev.available_at <= target.available_at
                and (ev.occurred_at, ev.available_at, ev.source, ev.event_id) <= t_sort
            ]
            window = eligible[-seq_len:]
            offset = seq_len - len(window)

            for w_idx, ev in enumerate(window):
                pos = offset + w_idx
                ev_key = (ev.tenant_id, ev.source, ev.event_id)
                c_std, c_mask, b_vals, b_mask = encoded_cache[ev_key]
                sec_to_end = max(0.0, (target.occurred_at - ev.occurred_at).total_seconds())
                t_enc = _extract_time_encoding(ev, seconds_to_end=sec_to_end)

                cont_targets[row_idx, pos, :] = c_std
                cont_masks[row_idx, pos, :] = c_mask
                bin_targets[row_idx, pos, :] = b_vals
                bin_masks[row_idx, pos, :] = b_mask
                valid_steps[row_idx, pos] = 1.0
                inputs[row_idx, pos, :] = c_std + c_mask + b_vals + b_mask + t_enc

        return SequenceTensorBatch(
            inputs=inputs,
            cont_targets=cont_targets,
            cont_masks=cont_masks,
            bin_targets=bin_targets,
            bin_masks=bin_masks,
            valid_steps=valid_steps,
            event_keys=tuple(target_keys),
        )
