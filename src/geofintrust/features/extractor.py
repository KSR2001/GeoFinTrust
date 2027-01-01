"""Shared offline and online point-in-time feature extractor (Acceptance Test T06).

Guarantees:
1. Strict ``FeatureConsumerBoundary`` enforcement on every event (zero truth leakage,
   zero cross-tenant reads, strict ``occurred_at <= decision_at AND available_at <= decision_at``).
2. Adding future events (occurring after ``target.occurred_at`` or becoming available after
   ``decision_at``) leaves every earlier ``PointInTimeFeatureVector`` bit-for-bit unchanged (T06).
3. ``extract_offline_batch()`` and ``OnlineFeatureReplayState`` invoke the exact same pure
   point-in-time feature kernel and produce identical ``feature_sha256`` digests.
4. ADR-13 / T04 non-fabrication: conservative physical separation and implied minimum speed
   are computed ONLY between consecutive same-device high-confidence ``physical.estimate``
   records; network endpoints and missing coordinates always suppress physical speed with an
   explicit reason.
"""

from __future__ import annotations

import hashlib
import json
import math
from collections.abc import Iterable, Sequence
from datetime import datetime, timedelta

from geofintrust.contracts.common import is_visible_at_cutoff
from geofintrust.contracts.events import (
    AuthenticationEvent,
    ObservationRecord,
    TransferIntentEvent,
)
from geofintrust.contracts.feature_boundary import (
    FeatureConsumerBoundary,
    ObservableRecord,
)
from geofintrust.features.models import (
    LocationSourceKind,
    PointInTimeFeatureVector,
    ProxySignalCode,
)

EARTH_MEAN_RADIUS_METERS = 6_371_008.8
SPHERE_TO_ELLIPSOID_CONSERVATIVE_FACTOR = 0.995
MIN_PHYSICAL_TRAVEL_CONFIDENCE = 0.80
MIN_PHYSICAL_TRAVEL_SEPARATION_METERS = 100.0
COLD_START_EVENT_THRESHOLD = 3


def _is_replay(previous: ObservableRecord | None, event: ObservableRecord) -> bool:
    """Only an identical record may reuse the same tenant, source and event key."""
    if previous is None:
        return False
    if previous != event:
        raise ValueError("Conflicting event replay")
    return True


def _event_sort_key(ev: ObservableRecord) -> tuple[datetime, datetime, datetime, str, str]:
    return (ev.occurred_at, ev.available_at, ev.received_at, ev.source, ev.event_id)


def _haversine_meters(lon1: float, lat1: float, lon2: float, lat2: float) -> float:
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlam = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2.0) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlam / 2.0) ** 2
    c = 2.0 * math.asin(min(1.0, math.sqrt(a)))
    return EARTH_MEAN_RADIUS_METERS * c


def _feature_digest(payload: dict) -> str:
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _location_source_kind(ev: ObservableRecord) -> LocationSourceKind:
    if not isinstance(ev, ObservationRecord):
        return "none"
    mapping: dict[str, LocationSourceKind] = {
        "physical.estimate": "physical_estimate",
        "network.endpoint": "network_endpoint",
        "merchant.pos": "merchant_pos",
        "atm.terminal": "atm_terminal",
        "processor.event": "processor_event",
    }
    return mapping[ev.event_type]


def _compute_feature_vector(
    target: ObservableRecord,
    prior_events: Sequence[ObservableRecord],
    *,
    decision_at: datetime,
) -> PointInTimeFeatureVector:
    """Pure point-in-time feature kernel shared identically by offline and online execution."""
    occ = target.occurred_at
    win_10m = occ - timedelta(minutes=10)
    win_1h = occ - timedelta(hours=1)
    win_24h = occ - timedelta(hours=24)
    win_7d = occ - timedelta(days=7)
    win_30d = occ - timedelta(days=30)

    prior_total = len(prior_events)
    cnt_1h = 0
    cnt_24h = 0
    cnt_7d = 0

    seen_devices: dict[str, int] = {}
    last_device: str | None = None
    last_event_occ: datetime | None = None
    last_session_occ: datetime | None = None
    failed_auth_1h = 0
    recovery_24h = 0

    prior_transfer_amounts_30d: list[int] = []
    beneficiary_counts: dict[str, int] = {}
    recent_intents_10m: set[str] = set()

    seen_network_labels: set[str] = set()
    recent_network_labels_24h: set[str] = set()
    last_valid_phys_by_device: dict[str, ObservationRecord] = {}
    latest_session_auth: AuthenticationEvent | None = None
    latest_session_network: ObservationRecord | None = None
    latest_session_phys: ObservationRecord | None = None

    for ev in prior_events:
        e_occ = ev.occurred_at
        if e_occ >= win_1h:
            cnt_1h += 1
        if e_occ >= win_24h:
            cnt_24h += 1
        if e_occ >= win_7d:
            cnt_7d += 1

        last_event_occ = e_occ
        if target.session_ref is not None and ev.session_ref == target.session_ref:
            last_session_occ = e_occ

        dev = getattr(ev, "observed_device_ref", None)
        if dev is not None:
            seen_devices[dev] = seen_devices.get(dev, 0) + 1
            last_device = dev

        if isinstance(ev, AuthenticationEvent):
            if target.session_ref is not None and ev.session_ref == target.session_ref:
                latest_session_auth = ev
            if e_occ >= win_1h and ev.result in ("failed", "challenged"):
                failed_auth_1h += 1
            if e_occ >= win_24h and ev.event_type in (
                "auth.recovery_requested",
                "auth.recovery_completed",
            ):
                recovery_24h += 1
        elif isinstance(ev, TransferIntentEvent):
            if e_occ >= win_30d and ev.event_type in ("transfer.requested", "transfer.posted"):
                prior_transfer_amounts_30d.append(ev.amount_minor)
            if ev.event_type == "transfer.posted":
                beneficiary_counts[ev.beneficiary_ref] = (
                    beneficiary_counts.get(ev.beneficiary_ref, 0) + 1
                )
            if e_occ >= win_10m and ev.event_type == "transfer.requested":
                recent_intents_10m.add(ev.intent_ref)
        elif isinstance(ev, ObservationRecord):
            if ev.event_type == "network.endpoint":
                if target.session_ref is not None and ev.session_ref == target.session_ref:
                    latest_session_network = ev
                if ev.endpoint_label:
                    seen_network_labels.add(ev.endpoint_label)
                    if e_occ >= win_24h:
                        recent_network_labels_24h.add(ev.endpoint_label)
            elif ev.event_type == "physical.estimate":
                if target.session_ref is not None and ev.session_ref == target.session_ref:
                    latest_session_phys = ev
                if (
                    ev.physical_position_established
                    and ev.longitude is not None
                    and ev.latitude is not None
                    and ev.precision_meters is not None
                    and ev.confidence is not None
                    and ev.confidence >= MIN_PHYSICAL_TRAVEL_CONFIDENCE
                    and ev.observed_device_ref is not None
                ):
                    last_valid_phys_by_device[ev.observed_device_ref] = ev

    # Resolve target-or-session device & auth context (using only current target + strictly prior state)
    target_dev = getattr(target, "observed_device_ref", None)
    if target_dev is None and latest_session_auth is not None:
        target_dev = latest_session_auth.observed_device_ref

    observed_dev_present = target_dev is not None
    dev_seen_before = (target_dev in seen_devices) if target_dev is not None else None
    dev_changed = (
        (last_device is not None and target_dev != last_device)
        if target_dev is not None
        else None
    )
    dev_prior_count = seen_devices.get(target_dev, 0) if target_dev is not None else 0

    auth_ref_ev = target if isinstance(target, AuthenticationEvent) else latest_session_auth
    if auth_ref_ev is not None:
        ver_level: int | None = {"aal1": 1, "aal2": 2, "aal3": 3}[auth_ref_ev.verification_class]
        mfa_fresh: bool | None = auth_ref_ev.mfa_fresh
    else:
        ver_level = None
        mfa_fresh = None

    # Financial amount deviations & beneficiary familiarity
    is_transfer = isinstance(target, TransferIntentEvent)
    amount_minor: int | None = target.amount_minor if is_transfer else None
    prior_tx_count = len(prior_transfer_amounts_30d)
    prior_tx_mean: float | None = None
    amt_zscore: float | None = None
    amt_ratio: float | None = None
    if prior_tx_count >= 1:
        prior_tx_mean = round(sum(prior_transfer_amounts_30d) / prior_tx_count, 3)
        if is_transfer and amount_minor is not None and prior_tx_mean > 0.0:
            amt_ratio = round(amount_minor / prior_tx_mean, 4)
            if prior_tx_count >= 2:
                var = sum((x - prior_tx_mean) ** 2 for x in prior_transfer_amounts_30d) / (
                    prior_tx_count - 1
                )
                std = math.sqrt(var)
                amt_zscore = round((amount_minor - prior_tx_mean) / max(std, 100.0), 4)

    if isinstance(target, TransferIntentEvent):
        new_ben_flag: bool | None = target.new_beneficiary
        ben_prior_cnt: int | None = beneficiary_counts.get(target.beneficiary_ref, 0)
        ben_familiar: bool | None = ben_prior_cnt > 0
        recent_intents_excl_self = len(recent_intents_10m - {target.intent_ref})
    else:
        new_ben_flag = None
        ben_prior_cnt = None
        ben_familiar = None
        recent_intents_excl_self = len(recent_intents_10m)

    # Temporal gaps
    sec_since_prev = (
        round(max(0.0, (occ - last_event_occ).total_seconds()), 3)
        if last_event_occ is not None
        else None
    )
    sec_since_prev_sess = (
        round(max(0.0, (occ - last_session_occ).total_seconds()), 3)
        if last_session_occ is not None
        else None
    )
    avail_lag = round(max(0.0, (target.available_at - target.received_at).total_seconds()), 3)
    utc_hour = occ.hour
    is_nocturnal = 0 <= utc_hour <= 5

    # Location, network & conservative physical travel features (ADR-13 / T04)
    loc_kind = _location_source_kind(target)
    net_ev = (
        target
        if isinstance(target, ObservationRecord) and target.event_type == "network.endpoint"
        else latest_session_network
    )
    phys_ev = (
        target
        if isinstance(target, ObservationRecord) and target.event_type == "physical.estimate"
        else latest_session_phys
    )

    net_present = net_ev is not None
    proxy_code: ProxySignalCode = net_ev.proxy_signal if net_ev is not None else "inapplicable"
    net_label_seen: bool | None = (
        (net_ev.endpoint_label in seen_network_labels)
        if (net_ev is not None and net_ev.endpoint_label is not None)
        else None
    )
    region_transitions_24h = len(recent_network_labels_24h)
    if (
        isinstance(target, ObservationRecord)
        and target.event_type == "network.endpoint"
        and target.endpoint_label
    ):
        region_transitions_24h = len(recent_network_labels_24h | {target.endpoint_label})

    phys_present = bool(
        phys_ev is not None
        and phys_ev.physical_position_established
        and phys_ev.longitude is not None
        and phys_ev.latitude is not None
    )
    phys_conf = phys_ev.confidence if phys_present and phys_ev is not None else None
    phys_prec = phys_ev.precision_meters if phys_present and phys_ev is not None else None

    # Conservative physical separation & implied speed (strictly ADR-13 physical.estimate pairs)
    cons_sep_m: float | None = None
    implied_speed_mps: float | None = None
    suppression_reason: str | None = None

    if isinstance(target, ObservationRecord) and target.event_type == "network.endpoint":
        suppression_reason = "NETWORK_ENDPOINT_NOT_PHYSICAL"
    elif not phys_present or phys_ev is None:
        suppression_reason = "MISSING_PHYSICAL_COORDINATE"
    elif (
        phys_ev.precision_meters is None
        or phys_ev.confidence is None
        or phys_ev.confidence < MIN_PHYSICAL_TRAVEL_CONFIDENCE
    ):
        suppression_reason = "LOW_CONFIDENCE_OR_MISSING_PRECISION"
    elif phys_ev.observed_device_ref is None:
        suppression_reason = "MISSING_DEVICE_ATTRIBUTION"
    else:
        prev_phys = last_valid_phys_by_device.get(phys_ev.observed_device_ref)
        if prev_phys is None or prev_phys.event_id == phys_ev.event_id:
            suppression_reason = "INSUFFICIENT_PHYSICAL_HISTORY"
        elif phys_ev.occurred_at <= prev_phys.occurred_at:
            suppression_reason = "NON_POSITIVE_ELAPSED_TIME"
        else:
            assert prev_phys.longitude is not None and prev_phys.latitude is not None
            assert phys_ev.longitude is not None and phys_ev.latitude is not None
            assert prev_phys.precision_meters is not None
            raw_d = _haversine_meters(
                prev_phys.longitude,
                prev_phys.latitude,
                phys_ev.longitude,
                phys_ev.latitude,
            )
            cons_d = raw_d * SPHERE_TO_ELLIPSOID_CONSERVATIVE_FACTOR
            net_sep = max(0.0, cons_d - prev_phys.precision_meters - phys_ev.precision_meters)
            cons_sep_m = round(net_sep, 3)
            if cons_d < (
                prev_phys.precision_meters
                + phys_ev.precision_meters
                + MIN_PHYSICAL_TRAVEL_SEPARATION_METERS
            ):
                suppression_reason = "OVERLAPPING_UNCERTAINTY_OR_JITTER"
            else:
                elapsed_s = (phys_ev.occurred_at - prev_phys.occurred_at).total_seconds()
                implied_speed_mps = round(net_sep / elapsed_s, 4)

    fields = {
        "tenant_id": target.tenant_id,
        "subject_ref": target.subject_ref,
        "source": target.source,
        "event_id": target.event_id,
        "event_type": target.event_type,
        "trace_id": target.trace_id,
        "session_ref": target.session_ref,
        "intent_ref": getattr(target, "intent_ref", None),
        "occurred_at": target.occurred_at,
        "available_at": target.available_at,
        "decision_at": decision_at,
        "prior_event_count_total": prior_total,
        "prior_event_count_1h": cnt_1h,
        "prior_event_count_24h": cnt_24h,
        "prior_event_count_7d": cnt_7d,
        "is_cold_start": prior_total < COLD_START_EVENT_THRESHOLD,
        "observed_device_present": observed_dev_present,
        "device_seen_before": dev_seen_before,
        "prior_distinct_devices_count": len(seen_devices),
        "device_changed_from_prev_event": dev_changed,
        "device_prior_event_count": dev_prior_count,
        "auth_verification_level": ver_level,
        "auth_mfa_fresh": mfa_fresh,
        "prior_failed_auth_count_1h": failed_auth_1h,
        "prior_recovery_event_count_24h": recovery_24h,
        "is_transfer_event": is_transfer,
        "amount_minor": amount_minor,
        "prior_transfer_count_30d": prior_tx_count,
        "prior_transfer_mean_minor": prior_tx_mean,
        "amount_deviation_zscore": amt_zscore,
        "amount_ratio_to_prior_mean": amt_ratio,
        "new_beneficiary_flag": new_ben_flag,
        "beneficiary_prior_count": ben_prior_cnt,
        "beneficiary_familiar": ben_familiar,
        "prior_distinct_intents_10m": recent_intents_excl_self,
        "seconds_since_prev_event": sec_since_prev,
        "seconds_since_prev_session_event": sec_since_prev_sess,
        "availability_lag_seconds": avail_lag,
        "utc_hour_of_day": utc_hour,
        "is_nocturnal_utc": is_nocturnal,
        "location_source_kind": loc_kind,
        "physical_position_present": phys_present,
        "physical_confidence": phys_conf,
        "physical_precision_meters": phys_prec,
        "network_endpoint_present": net_present,
        "proxy_signal_code": proxy_code,
        "network_endpoint_seen_before": net_label_seen,
        "observed_region_transition_count_24h": region_transitions_24h,
        "conservative_physical_separation_meters": cons_sep_m,
        "implied_min_physical_speed_mps": implied_speed_mps,
        "physical_speed_suppression_reason": suppression_reason,
    }
    digest_payload = {
        k: (v.isoformat() if isinstance(v, datetime) else v) for k, v in fields.items()
    }
    return PointInTimeFeatureVector(**fields, feature_sha256=_feature_digest(digest_payload))


class PointInTimeFeatureExtractor:
    """Shared offline/online point-in-time feature extractor enforcing T06 future-invariance."""

    def extract_for_event(
        self,
        target_event: ObservableRecord,
        history_events: Iterable[ObservableRecord],
        *,
        tenant_id: str,
        decision_at: datetime | None = None,
    ) -> PointInTimeFeatureVector:
        """Compute point-in-time features for one event using strictly prior visible history."""
        eff_decision_at = decision_at if decision_at is not None else target_event.available_at
        boundary = FeatureConsumerBoundary(tenant_id=tenant_id, decision_at=eff_decision_at)
        admitted_target = boundary.admit(target_event, strict_temporal=True)
        assert admitted_target is not None
        target_key = _event_sort_key(admitted_target)

        # Check visible replays before filtering causal history. Never compare a delayed
        # revision with the target until the revision is actually available.
        visible = {(admitted_target.source, admitted_target.event_id): admitted_target}
        prior = []
        for item in history_events:
            admitted = boundary.admit(item, strict_temporal=False)
            if admitted is None:
                continue
            if not is_visible_at_cutoff(admitted.occurred_at, admitted.available_at, eff_decision_at):
                continue
            key = (admitted.source, admitted.event_id)
            if _is_replay(visible.get(key), admitted):
                continue
            visible[key] = admitted
            if admitted.subject_ref == admitted_target.subject_ref and _event_sort_key(admitted) < target_key:
                prior.append(admitted)

        ordered_prior = sorted(prior, key=_event_sort_key)
        return _compute_feature_vector(admitted_target, ordered_prior, decision_at=eff_decision_at)

    def extract_offline_batch(
        self,
        events: Sequence[ObservableRecord],
        *,
        tenant_id: str,
    ) -> tuple[PointInTimeFeatureVector, ...]:
        """Compute point-in-time features across an offline batch, scoring each event at available_at."""
        if not events:
            return ()
        max_avail = max(ev.available_at for ev in events)
        boundary = FeatureConsumerBoundary(tenant_id=tenant_id, decision_at=max_avail)
        admitted = [boundary.admit(ev, strict_temporal=True) for ev in events]
        valid = [ev for ev in admitted if ev is not None]
        # Group by subject and process in availability/causal order while filtering strictly by
        # both occurred_at <= target.occurred_at AND available_at <= target.available_at (T06)
        by_subject: dict[str, list[ObservableRecord]] = {}
        unique: dict[tuple[str, str], ObservableRecord] = {}
        for ev in valid:
            key = (ev.source, ev.event_id)
            if _is_replay(unique.get(key), ev):
                continue
            unique[key] = ev
            by_subject.setdefault(ev.subject_ref, []).append(ev)

        ordered_all = sorted(unique.values(), key=_event_sort_key)
        results: list[PointInTimeFeatureVector] = []
        for target in ordered_all:
            results.append(
                self.extract_for_event(
                    target,
                    by_subject[target.subject_ref],
                    tenant_id=tenant_id,
                    decision_at=target.available_at,
                )
            )
        return tuple(results)


class OnlineFeatureReplayState:
    """Streaming online replay engine producing bit-for-bit parity with offline extraction."""

    def __init__(self, *, tenant_id: str, max_events_per_subject: int = 20_000) -> None:
        self._tenant_id = tenant_id
        if max_events_per_subject < 1:
            raise ValueError("History capacity must be positive")
        self._max_events_per_subject = max_events_per_subject
        self._extractor = PointInTimeFeatureExtractor()
        self._subject_by_key: dict[tuple[str, str], str] = {}
        self._seen_by_subject: dict[str, dict[tuple[str, str], ObservableRecord]] = {}

    def ingest_and_extract(self, event: ObservableRecord) -> PointInTimeFeatureVector:
        """Ingest one observable event at its availability instant and return its feature vector."""
        boundary = FeatureConsumerBoundary(
            tenant_id=self._tenant_id, decision_at=event.available_at
        )
        admitted = boundary.admit(event, strict_temporal=True)
        assert admitted is not None
        key = (admitted.source, admitted.event_id)
        subject = self._subject_by_key.get(key, admitted.subject_ref)
        subj_store = self._seen_by_subject.setdefault(subject, {})
        replay = _is_replay(subj_store.get(key), admitted)
        if not replay and len(subj_store) >= self._max_events_per_subject:
            raise ValueError("History capacity exhausted, restore a complete replay state")
        vec = self._extractor.extract_for_event(
            admitted,
            subj_store.values(),
            tenant_id=self._tenant_id,
            decision_at=admitted.available_at,
        )
        self._subject_by_key[key] = subject
        subj_store[key] = admitted
        return vec
