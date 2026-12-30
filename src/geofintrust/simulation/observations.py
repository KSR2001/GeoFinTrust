"""Phase 08 observation and location uncertainty simulator (Acceptance Test T04).

Transforms Phase 06A ground-truth movement/sessions and Phase 07 synthetic financial
receipts into incomplete, noisy v1 ``ObservationRecord`` streams across all five
structurally separate observation channels:
  - ``network.endpoint`` (commercial VPNs, corporate gateways, mobile routing, shared NAT, regional ISP)
  - ``physical.estimate`` (GPS, Wi-Fi/cell, stale mobile estimates, and explicit absent-GPS records)
  - ``atm.terminal`` (ATM terminal locations for cash withdrawals)
  - ``merchant.pos`` (local POS terminals and distant merchant headquarters for card payments)
  - ``processor.event`` (separate payment processor hubs for banking receipts)

SECURITY & TRUTH BOUNDARY:
- Evaluation-only truth links (``ObservationTruthLink``, ``ObservationTruthManifest``,
  ``ObservationRun``) carry ``_evaluation_only = True`` and are rejected unconditionally
  by ``FeatureConsumerBoundary``.
- ``ObservableObservationOutput`` exports strictly validated v1 ``ObservationRecord``
  contracts containing ZERO true coordinates, scenario flags, VPN ground-truth labels,
  clock-skew internals, or seed values.
- Online/observable packages MUST NEVER import this module.
"""

from __future__ import annotations

import hashlib
import json
import math
import random
from collections import Counter
from datetime import datetime, timedelta
from typing import ClassVar, Literal

from pydantic import Field

from geofintrust.contracts.common import (
    ContractModel,
    EvidenceId,
    OpaqueRef,
    SourceId,
    TenantId,
    TraceId,
    UtcInstant,
)
from geofintrust.contracts.events import ObservationRecord
from geofintrust.contracts.feature_boundary import FeatureConsumerBoundary
from geofintrust.geography.coordinates import Wgs84Coordinate
from geofintrust.geography.models import NetworkEndpointReference, PublicPlaceRecord
from geofintrust.geography.service import GeographyService
from geofintrust.simulation.banking import (
    BankingConfig,
    BankingRun,
    simulate_banking,
    validate_banking_run,
)
from geofintrust.simulation.config import SimulationBudgetExceededError
from geofintrust.simulation.engine import (
    EventFingerprintEntry,
    ObservableSimulationOutput,
    SimulationEngine,
    compute_ordered_events_sha256,
)
from geofintrust.simulation.truth import (
    SimulatedCustomerProfile,
    SimulatedSessionTruth,
    SimulationTruthBundle,
)
from geofintrust.simulation.zones import (
    ZoneCatalog,
    build_zone_catalog,
    offset_wgs84_meters,
)
from geofintrust.storage.fingerprint import canonical_payload_sha256

OBSERVATION_MODEL_VERSION = "obs-1.0"

NetworkClass = Literal[
    "regional_isp",
    "commercial_vpn",
    "corporate_gateway",
    "mobile_carrier_routing",
    "shared_nat",
    "long_distance_isp",
]

ProxyDetectionOutcome = Literal[
    "true_negative",
    "true_positive",
    "missed_vpn",
    "mistaken_vpn_flag",
    "unknown_indicator",
    "not_applicable",
]

PhysicalSignalKind = Literal[
    "gps_high_precision",
    "wifi_cell_coarse",
    "stale_mobile_estimate",
    "absent_gps_explicit",
    "not_applicable",
]

DeviceChangeKind = Literal[
    "enrolled_primary",
    "enrolled_secondary_switch",
    "newly_enrolled_device",
    "missing_device_signal",
    "terminal_or_processor",
]


class ObservationConfig(ContractModel):
    """Bounded configuration for Phase 08 noisy observation synthesis."""

    contract_version: Literal["obs-1.0"] = OBSERVATION_MODEL_VERSION
    observation_seed: int = Field(default=808_008, ge=0, le=(1 << 63) - 1)
    source_network: SourceId = "sim-network"
    source_sensor: SourceId = "sim-sensor"
    source_atm: SourceId = "sim-atm"
    source_merchant: SourceId = "sim-merchant"
    source_processor: SourceId = "sim-processor"
    max_observations: int = Field(default=250_000, ge=100, le=2_000_000)
    # Truth capture to final availability, including delivery and queue lag.
    max_delay_seconds: int = Field(default=600, ge=5, le=86_400)
    max_clock_skew_seconds: int = Field(default=45, ge=0, le=600)
    ensure_required_scenarios: bool = True


class ObservationRunSummary(ContractModel):
    """Observable-safe aggregate counts (zero true locations, seeds, or hidden VPN labels)."""

    contract_version: Literal["obs-1.0"] = OBSERVATION_MODEL_VERSION
    config_id: str = Field(min_length=3, max_length=64)
    tenant_id: TenantId
    dataset_version_id: str = Field(min_length=3, max_length=64)
    total_observations: int = Field(ge=0)
    counts_by_type: dict[str, int]
    counts_by_source: dict[str, int]
    proxy_signal_counts: dict[str, int]
    missing_coordinate_observations: int = Field(ge=0)
    missing_device_observations: int = Field(ge=0)
    multi_endpoint_sessions: int = Field(ge=0)
    sessions_with_proxy_flag_and_no_physical: int = Field(ge=0)
    delayed_availability_observations: int = Field(ge=0)
    ordered_observations_sha256: str = Field(min_length=64, max_length=64)


class ObservableObservationOutput(ContractModel):
    """Validated observable-only Phase 08 observation stream safe for FeatureConsumerBoundary."""

    contract_version: Literal["obs-1.0"] = OBSERVATION_MODEL_VERSION
    config_id: str = Field(min_length=3, max_length=64)
    tenant_id: TenantId
    dataset_version_id: str = Field(min_length=3, max_length=64)
    window_start_utc: UtcInstant
    window_end_utc: UtcInstant
    observations: tuple[ObservationRecord, ...]
    fingerprints: tuple[EventFingerprintEntry, ...]
    ordered_observations_sha256: str = Field(min_length=64, max_length=64)
    summary: ObservationRunSummary


class ObservationTruthLink(ContractModel):
    """Evaluation-only link between one observable record and private ground truth.

    SECURITY BOUNDARY: Only an isolated evaluation identity may join an observation
    back to true physical location, hidden VPN state, proxy error class, or clock skew.
    """

    _evaluation_only: ClassVar[bool] = True

    tenant_id: TenantId
    source: SourceId
    event_id: EvidenceId
    event_type: str = Field(min_length=3, max_length=64)
    subject_ref: OpaqueRef
    session_ref: OpaqueRef
    trace_id: TraceId
    linked_truth_id: EvidenceId
    true_occurred_at_utc: UtcInstant
    reported_occurred_at_utc: UtcInstant
    clock_skew_seconds: int
    delivery_delay_seconds: int = Field(ge=0)
    availability_lag_seconds: int = Field(ge=0)
    true_coordinate: Wgs84Coordinate
    true_municipality: str = Field(min_length=2, max_length=128)
    true_network_class: NetworkClass | None = None
    true_vpn_active: bool = False
    proxy_detection_outcome: ProxyDetectionOutcome = "not_applicable"
    physical_signal_kind: PhysicalSignalKind = "not_applicable"
    device_change_kind: DeviceChangeKind = "enrolled_primary"
    is_stale_estimate: bool = False
    is_merchant_headquarters: bool = False
    is_multi_endpoint_session: bool = False


class ObservationTruthManifest(ContractModel):
    """Evaluation-only diagnostics quantifying noise, error rates and coverage."""

    _evaluation_only: ClassVar[bool] = True

    config_id: str = Field(min_length=3, max_length=64)
    tenant_id: TenantId
    dataset_version_id: str = Field(min_length=3, max_length=64)
    observation_seed: int
    network_class_counts: dict[str, int]
    proxy_detection_outcome_counts: dict[str, int]
    physical_signal_kind_counts: dict[str, int]
    device_change_kind_counts: dict[str, int]
    stale_estimate_count: int = Field(ge=0)
    absent_gps_explicit_count: int = Field(ge=0)
    nonzero_clock_skew_count: int = Field(ge=0)
    positive_clock_skew_count: int = Field(ge=0)
    negative_clock_skew_count: int = Field(ge=0)
    merchant_hq_count: int = Field(ge=0)
    merchant_local_pos_count: int = Field(ge=0)
    atm_terminal_count: int = Field(ge=0)
    processor_event_count: int = Field(ge=0)
    multi_endpoint_session_refs: tuple[str, ...]
    t04_vpn_no_physical_session_refs: tuple[str, ...]
    truth_links_sha256: str = Field(min_length=64, max_length=64)


class ObservationRun(ContractModel):
    """Evaluation-only Phase 08 output pairing observable records with private truth links."""

    _evaluation_only: ClassVar[bool] = True

    observable: ObservableObservationOutput
    truth_links: tuple[ObservationTruthLink, ...]
    truth_manifest: ObservationTruthManifest


def _digest_hex(*parts: str) -> str:
    raw = "\x1f".join(("geofintrust.obs.v1", *parts)).encode()
    return hashlib.sha256(raw).hexdigest()


def _stream(seed: int, *parts: str) -> random.Random:
    digest = hashlib.sha256(
        "\x1f".join(("geofintrust.obs.rng.v1", str(seed), *parts)).encode()
    ).digest()
    return random.Random(int.from_bytes(digest[:16], "big", signed=False))


def _weighted_choice(rng: random.Random, items: tuple, weights: tuple[float, ...]):
    total = sum(weights)
    pick = rng.random() * total
    acc = 0.0
    for item, w in zip(items, weights, strict=True):
        acc += w
        if pick <= acc:
            return item
    return items[-1]


def _jitter_coord(rng: random.Random, center: Wgs84Coordinate, radius_m: float) -> Wgs84Coordinate:
    r = radius_m * math.sqrt(rng.random()) * 0.8
    angle = rng.random() * 2.0 * math.pi
    return offset_wgs84_meters(
        center,
        east_meters=r * math.cos(angle),
        north_meters=r * math.sin(angle),
    )


def _sample_clock_and_delivery(
    rng: random.Random,
    *,
    true_at: datetime,
    max_skew: int,
    max_delay: int,
    force_long_delay: bool = False,
) -> tuple[datetime, datetime, datetime, int, int, int]:
    """Sample realistic bidirectional clock error and delivery/availability delays.

    Strictly preserves v1 contract ordering ``occurred_at <= received_at <= available_at``.
    """
    skew = 0
    if max_skew > 0 and rng.random() < 0.35:
        if rng.random() < 0.55:
            skew = -rng.randint(1, max_skew)
        else:
            skew = rng.randint(1, min(20, max_skew))

    # Reserve room for transport before applying a positive client clock error.
    # The configured cap covers capture through final consumer availability.
    skew = min(skew, max_delay - 1)
    if force_long_delay:
        min_delay = min(max_delay, max(45, skew + 5))
        delivery_delay = rng.randint(min_delay, min(max_delay, 360))
        avail_lag = rng.randint(15, min(180, max(15, max_delay // 2)))
    else:
        min_delay = max(1, skew + 1)
        upper_delay = max(min_delay, min(max_delay, 40 if skew <= 0 else 90))
        delivery_delay = rng.randint(min_delay, upper_delay)
        avail_lag = rng.randint(0, min(30, max(1, max_delay // 4)))

    avail_lag = min(avail_lag, max_delay - delivery_delay)
    reported_occ = true_at + timedelta(seconds=skew)
    received_at = true_at + timedelta(seconds=delivery_delay)
    available_at = received_at + timedelta(seconds=avail_lag)
    return reported_occ, received_at, available_at, skew, delivery_delay, avail_lag


def _select_hub(
    by_id: dict[str, NetworkEndpointReference],
    preferred_ids: tuple[str, ...],
    rng: random.Random,
) -> NetworkEndpointReference:
    available = [by_id[eid] for eid in preferred_ids if eid in by_id]
    if available:
        return rng.choice(available)
    return rng.choice(tuple(by_id.values()))


def _select_local_place(
    places: tuple[PublicPlaceRecord, ...],
    municipality: str,
    rng: random.Random,
) -> PublicPlaceRecord | None:
    same = [p for p in places if p.municipality == municipality]
    if same:
        return rng.choice(same)
    return rng.choice(places) if places else None


def simulate_observations(
    geo_service: GeographyService,
    observed_phase06: ObservableSimulationOutput,
    truth_phase06: SimulationTruthBundle,
    banking_run: BankingRun,
    config: ObservationConfig | None = None,
) -> ObservationRun:
    """Transform Phase 06A movement/sessions and Phase 07 banking into noisy v1 observations."""
    cfg = config or ObservationConfig()
    tenant = observed_phase06.tenant_id
    manifest = truth_phase06.private_manifest
    if (
        tenant != manifest.tenant_id
        or observed_phase06.config_id != manifest.config_id
        or observed_phase06.dataset_version_id != manifest.dataset_version_id
    ):
        raise ValueError("Mismatched Phase 06A observable and truth bundle scope")

    validate_banking_run(observed_phase06, truth_phase06, banking_run)

    catalog: ZoneCatalog = build_zone_catalog(
        geo_service,
        dataset_version_id=observed_phase06.dataset_version_id,
    )
    if not catalog.network_endpoints:
        raise ValueError("Phase 05 geography requires international network endpoints for Phase 08")

    # Validate scope-bound identifier prefix so independent scenarios never collide on replay
    run_scope = _digest_hex(
        observed_phase06.config_id,
        observed_phase06.dataset_version_id,
        observed_phase06.ordered_events_sha256,
        str(cfg.observation_seed),
    )[:20].upper()

    # Keep the existing per-session random draws independent of banking
    # variants. Scope storage keys separately by every payload-changing option.
    replay_scope = _digest_hex(
        "08A", tenant, run_scope, str(banking_run.activity_seed),
        cfg.model_dump_json(exclude={"max_observations"}),
    )

    profiles_by_subj: dict[str, SimulatedCustomerProfile] = {
        p.subject_ref: p for p in truth_phase06.profiles
    }
    ep_by_id = catalog.network_endpoints_by_id
    ld_by_id = catalog.long_distance_by_id
    places = catalog.places

    # Use the validated private slot reference. A subject can have multiple
    # sessions at the same instant, including the instant a journey ends.
    truth_id_by_session = {slot.session_ref: slot.session_truth_id for slot in truth_phase06.activity_slots}

    sessions_ordered = tuple(
        sorted(
            truth_phase06.sessions,
            key=lambda s: (s.occurred_at_utc, s.subject_ref, s.session_ref),
        )
    )
    sessions_by_ref: dict[str, SimulatedSessionTruth] = {
        s.session_ref: s for s in sessions_ordered
    }

    # Pre-plan deterministic guaranteed scenarios (when ensure_required_scenarios=True)
    plan_rng = _stream(cfg.observation_seed, run_scope, "scenario_plan")
    t04_guaranteed_sess: str | None = None
    multi_ep_guaranteed_sess: str | None = None
    stale_guaranteed_sess: str | None = None
    if cfg.ensure_required_scenarios and sessions_ordered:
        # Guarantee coverage only where the underlying population permits it.
        vpn_sessions = [s for s in sessions_ordered if s.true_vpn_active]
        if vpn_sessions:
            t04_guaranteed_sess = plan_rng.choice(vpn_sessions).session_ref
        candidates = [s for s in sessions_ordered if s.session_ref != t04_guaranteed_sess]
        multi_ep_guaranteed_sess = (
            plan_rng.choice(candidates).session_ref if candidates else t04_guaranteed_sess
        )

        # Pick a mobile session with a prior distinct zone for a guaranteed stale mobile estimate
        last_zone_by_subj: dict[str, tuple[str, Wgs84Coordinate]] = {}
        stale_candidates: list[str] = []
        for s in sessions_ordered:
            prof = profiles_by_subj[s.subject_ref]
            dev = next(
                (d for d in prof.enrolled_devices if d.device_ref == s.device_ref),
                prof.enrolled_devices[0],
            )
            prev = last_zone_by_subj.get(s.subject_ref)
            if (
                prev is not None
                and prev[0] != s.true_zone_id
                and dev.supports_physical_sensor
                and s.session_ref != t04_guaranteed_sess
            ):
                stale_candidates.append(s.session_ref)
            last_zone_by_subj[s.subject_ref] = (s.true_zone_id, s.true_coord)
        if stale_candidates:
            stale_guaranteed_sess = plan_rng.choice(stale_candidates)

    observations: list[ObservationRecord] = []
    truth_links: list[ObservationTruthLink] = []

    def _append_obs(record: ObservationRecord, link: ObservationTruthLink) -> None:
        if len(observations) >= cfg.max_observations:
            raise SimulationBudgetExceededError(
                f"Phase 08 observation budget ({cfg.max_observations}) exceeded"
            )
        if (
            link.reported_occurred_at_utc != record.occurred_at
            or record.occurred_at != link.true_occurred_at_utc + timedelta(seconds=link.clock_skew_seconds)
            or record.received_at != link.true_occurred_at_utc + timedelta(seconds=link.delivery_delay_seconds)
            or record.available_at != record.received_at + timedelta(seconds=link.availability_lag_seconds)
            or record.available_at - link.true_occurred_at_utc > timedelta(seconds=cfg.max_delay_seconds)
            or abs(link.clock_skew_seconds) > cfg.max_clock_skew_seconds
        ):
            raise ValueError("Observation timing disagrees with evaluation evidence")
        observations.append(record)
        truth_links.append(link)

    def _event_id(tag: str, local_key: str) -> str:
        return f"EV-P08-{tag}-{_digest_hex(replay_scope, tag, local_key)[:24].upper()}"

    # Track per-subject prior device and prior physical location for device-change & stale-cell modelling
    prev_device_by_subj: dict[str, str] = {}
    prev_stay_by_subj: dict[str, tuple[str, str, Wgs84Coordinate]] = {}
    multi_endpoint_sessions: list[str] = []
    t04_vpn_no_physical_sessions: list[str] = []

    # ------------------------------------------------------------------
    # 1. Transform Phase 06A sessions into noisy network & physical observations
    # ------------------------------------------------------------------
    for sess in sessions_ordered:
        prof = profiles_by_subj[sess.subject_ref]
        dev = next(
            (d for d in prof.enrolled_devices if d.device_ref == sess.device_ref),
        )
        rng = _stream(cfg.observation_seed, run_scope, "session", sess.session_ref)
        linked_truth_id = truth_id_by_session[sess.session_ref]

        # Device change classification + occasional benign missing-device observation (cookie reset)
        is_newly_enrolled = any(
            rc.change_kind == "secondary_device_enrolled" and rc.new_device_ref == sess.device_ref
            for rc in prof.routine_changes
        )
        prev_dev = prev_device_by_subj.get(sess.subject_ref)
        missing_dev_obs = (
            not dev.supports_physical_sensor
            and sess.session_ref != t04_guaranteed_sess
            and rng.random() < 0.08
        )
        if missing_dev_obs:
            obs_device_ref: str | None = None
            dev_change_kind: DeviceChangeKind = "missing_device_signal"
        else:
            obs_device_ref = sess.device_ref
            if is_newly_enrolled:
                dev_change_kind = "newly_enrolled_device"
            elif prev_dev is not None and prev_dev != sess.device_ref:
                dev_change_kind = "enrolled_secondary_switch"
            else:
                dev_change_kind = "enrolled_primary"
        prev_device_by_subj[sess.subject_ref] = sess.device_ref

        # Determine true network access class & endpoint
        is_t04_forced = sess.session_ref == t04_guaranteed_sess
        if sess.true_vpn_active and not dev.vpn_installed:
            raise ValueError("Active VPN on an unequipped device")
        if sess.true_vpn_active:
            net_class: NetworkClass = "commercial_vpn"
            true_vpn = True
            if sess.true_vpn_endpoint_id and sess.true_vpn_endpoint_id in ep_by_id:
                ep = ep_by_id[sess.true_vpn_endpoint_id]
            else:
                ep = _select_hub(ep_by_id, ("NET-SG-SIN", "NET-CH-ZRH", "NET-NL-AMS"), rng)
            ep_label = ep.label
            ep_coord = ep.coordinate
            ep_prec = ep.representative_uncertainty_meters
            ep_conf = round(rng.uniform(0.55, 0.85), 3)
        elif sess.true_zone_id in ld_by_id:
            net_class = "long_distance_isp"
            true_vpn = False
            ld = ld_by_id[sess.true_zone_id]
            ep_label = ld.local_network_label
            ep_coord = ld.coordinate
            ep_prec = ld.network_uncertainty_meters
            ep_conf = round(rng.uniform(0.50, 0.78), 3)
        else:
            true_vpn = False
            # Distinguish corporate gateway, mobile carrier routing, shared NAT, and regional ISP
            if not sess.is_weekend and (sess.is_remote_work_day or prof.cohort_role == "remote_worker") and rng.random() < 0.28:
                net_class = "corporate_gateway"
                ep = _select_hub(ep_by_id, ("NET-DE-FRA", "NET-NL-AMS", "NET-CH-ZRH"), rng)
                ep_label = f"{ep.label} (Corporate Gateway)"
                ep_coord = ep.coordinate
                ep_prec = max(ep.representative_uncertainty_meters, 25_000.0)
                ep_conf = round(rng.uniform(0.48, 0.75), 3)
            elif dev.supports_physical_sensor and rng.random() < 0.26:
                net_class = "mobile_carrier_routing"
                ep = _select_hub(ep_by_id, ("NET-DE-FRA", "NET-NL-AMS"), rng)
                ep_label = f"{ep.label} (Mobile Carrier PoP)"
                ep_coord = ep.coordinate
                ep_prec = 35_000.0
                ep_conf = round(rng.uniform(0.35, 0.65), 3)
            elif rng.random() < 0.18:
                net_class = "shared_nat"
                isp = catalog.isp_for_municipality(sess.true_municipality)
                ep_label = f"{isp.municipality_name} (Shared NAT)"
                ep_coord = isp.coordinate
                ep_prec = max(isp.uncertainty_meters, 18_000.0)
                ep_conf = round(rng.uniform(0.40, 0.70), 3)
            else:
                net_class = "regional_isp"
                isp = catalog.isp_for_municipality(sess.true_municipality)
                ep_label = isp.label
                ep_coord = isp.coordinate
                ep_prec = isp.uncertainty_meters
                ep_conf = round(rng.uniform(0.55, 0.82), 3)

        # Proxy indicator model: explicit BOTH missed VPN detection AND mistaken VPN flags
        if is_t04_forced:
            proxy_sig: Literal["none", "possible", "confirmed", "unknown"] = "confirmed"
            proxy_outcome: ProxyDetectionOutcome = "true_positive"
        elif true_vpn:
            proxy_sig = _weighted_choice(
                rng,
                ("confirmed", "possible", "none", "unknown"),
                (0.42, 0.30, 0.18, 0.10),
            )
            if proxy_sig in ("confirmed", "possible"):
                proxy_outcome = "true_positive"
            elif proxy_sig == "none":
                proxy_outcome = "missed_vpn"
            else:
                proxy_outcome = "unknown_indicator"
        elif net_class in ("shared_nat", "corporate_gateway", "mobile_carrier_routing"):
            # Elevated false-positive VPN/proxy flag rate on shared NAT / corporate / carrier PoPs
            proxy_sig = _weighted_choice(
                rng,
                ("none", "possible", "confirmed", "unknown"),
                (0.52, 0.28, 0.08, 0.12),
            )
            if proxy_sig in ("possible", "confirmed"):
                proxy_outcome = "mistaken_vpn_flag"
            elif proxy_sig == "none":
                proxy_outcome = "true_negative"
            else:
                proxy_outcome = "unknown_indicator"
        else:
            proxy_sig = _weighted_choice(
                rng,
                ("none", "possible", "unknown"),
                (0.84, 0.07, 0.09),
            )
            if proxy_sig == "possible":
                proxy_outcome = "mistaken_vpn_flag"
            elif proxy_sig == "none":
                proxy_outcome = "true_negative"
            else:
                proxy_outcome = "unknown_indicator"

        # Decide whether this legitimate session appears through TWO different network endpoints
        # (e.g., Wi-Fi/ISP -> commercial VPN or mobile carrier handoff) without physical travel
        is_multi_ep = (sess.session_ref == multi_ep_guaranteed_sess) or (
            sess.session_ref != t04_guaranteed_sess and rng.random() < 0.16
        )

        # Primary network.endpoint observation
        force_delay = rng.random() < 0.12
        occ1, recv1, avail1, skew1, dly1, lag1 = _sample_clock_and_delivery(
            rng,
            true_at=sess.occurred_at_utc,
            max_skew=cfg.max_clock_skew_seconds,
            max_delay=cfg.max_delay_seconds,
            force_long_delay=force_delay,
        )
        net1_id = _event_id("NET1", sess.session_ref)
        _append_obs(
            ObservationRecord(
                tenant_id=tenant,
                source=cfg.source_network,
                event_id=net1_id,
                event_type="network.endpoint",
                occurred_at=occ1,
                received_at=recv1,
                available_at=avail1,
                trace_id=sess.trace_id,
                subject_ref=sess.subject_ref,
                session_ref=sess.session_ref,
                observed_device_ref=obs_device_ref,
                endpoint_label=ep_label,
                proxy_signal=proxy_sig,
                longitude=ep_coord.longitude,
                latitude=ep_coord.latitude,
                precision_meters=ep_prec,
                confidence=ep_conf,
                physical_position_established=False,
            ),
            ObservationTruthLink(
                tenant_id=tenant,
                source=cfg.source_network,
                event_id=net1_id,
                event_type="network.endpoint",
                subject_ref=sess.subject_ref,
                session_ref=sess.session_ref,
                trace_id=sess.trace_id,
                linked_truth_id=linked_truth_id,
                true_occurred_at_utc=sess.occurred_at_utc,
                reported_occurred_at_utc=occ1,
                clock_skew_seconds=skew1,
                delivery_delay_seconds=dly1,
                availability_lag_seconds=lag1,
                true_coordinate=sess.true_coord,
                true_municipality=sess.true_municipality,
                true_network_class=net_class,
                true_vpn_active=true_vpn,
                proxy_detection_outcome=proxy_outcome,
                physical_signal_kind="not_applicable",
                device_change_kind=dev_change_kind,
                is_multi_endpoint_session=is_multi_ep,
            ),
        )

        # Secondary network.endpoint observation in the SAME legitimate session (distinct endpoint)
        if is_multi_ep:
            multi_endpoint_sessions.append(sess.session_ref)
            if true_vpn:
                # Reconnect from VPN to regional ISP OR switch to a different international VPN hub
                other_eps = [e for e in catalog.network_endpoints if e.label != ep_label]
                if other_eps and rng.random() < 0.55:
                    ep2 = rng.choice(other_eps)
                    ep2_label, ep2_coord, ep2_prec = ep2.label, ep2.coordinate, ep2.representative_uncertainty_meters
                    net2_class: NetworkClass = "commercial_vpn"
                    net2_vpn = True
                    p2_sig: Literal["none", "possible", "confirmed", "unknown"] = _weighted_choice(
                        rng, ("confirmed", "possible", "none"), (0.50, 0.35, 0.15)
                    )
                    p2_out: ProxyDetectionOutcome = "true_positive" if p2_sig != "none" else "missed_vpn"
                else:
                    isp2 = catalog.isp_for_municipality(sess.true_municipality)
                    ep2_label, ep2_coord, ep2_prec = isp2.label, isp2.coordinate, isp2.uncertainty_meters
                    net2_class = "regional_isp"
                    net2_vpn = False
                    p2_sig = "none"
                    p2_out = "true_negative"
            else:
                # Mid-session toggle onto commercial VPN (e.g. Singapore) or mobile carrier PoP
                alt_pool = [e for e in catalog.network_endpoints if e.label != ep_label]
                ep2 = _select_hub(ep_by_id, ("NET-SG-SIN", "NET-NL-AMS", "NET-DE-FRA"), rng)
                if ep2.label == ep_label and alt_pool:
                    ep2 = rng.choice(alt_pool)
                if dev.vpn_installed and rng.random() < 0.55:
                    ep2_label, ep2_coord, ep2_prec = ep2.label, ep2.coordinate, ep2.representative_uncertainty_meters
                    net2_class = "commercial_vpn"
                    net2_vpn = True
                    p2_sig = _weighted_choice(rng, ("possible", "confirmed", "none"), (0.45, 0.40, 0.15))
                    p2_out = "true_positive" if p2_sig != "none" else "missed_vpn"
                else:
                    ep2_label = f"{ep2.label} (Mobile Carrier PoP)"
                    ep2_coord = ep2.coordinate
                    ep2_prec = 35_000.0
                    net2_class = "mobile_carrier_routing"
                    net2_vpn = False
                    p2_sig = _weighted_choice(rng, ("none", "possible", "unknown"), (0.60, 0.25, 0.15))
                    p2_out = "mistaken_vpn_flag" if p2_sig == "possible" else (
                        "true_negative" if p2_sig == "none" else "unknown_indicator"
                    )

            if ep2_label == ep_label:
                isp_fb = catalog.isp_for_municipality(sess.true_municipality)
                ep2_label = (
                    isp_fb.label
                    if isp_fb.label != ep_label
                    else f"{isp_fb.municipality_name} (Mobile Carrier PoP)"
                )
                ep2_coord = isp_fb.coordinate
                ep2_prec = isp_fb.uncertainty_meters
                net2_class = "regional_isp"
                net2_vpn = False
                p2_sig = "none"
                p2_out = "true_negative"

            true_at2 = sess.occurred_at_utc + timedelta(seconds=rng.randint(15, 75))
            occ2, recv2, avail2, skew2, dly2, lag2 = _sample_clock_and_delivery(
                rng,
                true_at=true_at2,
                max_skew=cfg.max_clock_skew_seconds,
                max_delay=cfg.max_delay_seconds,
            )
            net2_id = _event_id("NET2", sess.session_ref)
            _append_obs(
                ObservationRecord(
                    tenant_id=tenant,
                    source=cfg.source_network,
                    event_id=net2_id,
                    event_type="network.endpoint",
                    occurred_at=occ2,
                    received_at=recv2,
                    available_at=avail2,
                    trace_id=sess.trace_id,
                    subject_ref=sess.subject_ref,
                    session_ref=sess.session_ref,
                    observed_device_ref=obs_device_ref,
                    endpoint_label=ep2_label,
                    proxy_signal=p2_sig,
                    longitude=ep2_coord.longitude,
                    latitude=ep2_coord.latitude,
                    precision_meters=ep2_prec,
                    confidence=round(rng.uniform(0.45, 0.80), 3),
                    physical_position_established=False,
                ),
                ObservationTruthLink(
                    tenant_id=tenant,
                    source=cfg.source_network,
                    event_id=net2_id,
                    event_type="network.endpoint",
                    subject_ref=sess.subject_ref,
                    session_ref=sess.session_ref,
                    trace_id=sess.trace_id,
                    linked_truth_id=linked_truth_id,
                    true_occurred_at_utc=true_at2,
                    reported_occurred_at_utc=occ2,
                    clock_skew_seconds=skew2,
                    delivery_delay_seconds=dly2,
                    availability_lag_seconds=lag2,
                    true_coordinate=sess.true_coord,
                    true_municipality=sess.true_municipality,
                    true_network_class=net2_class,
                    true_vpn_active=net2_vpn,
                    proxy_detection_outcome=p2_out,
                    physical_signal_kind="not_applicable",
                    device_change_kind=dev_change_kind,
                    is_multi_endpoint_session=True,
                ),
            )

        # Physical observation channel (explicit absent GPS, stale mobile estimate, coarse Wi-Fi/cell, or GPS)
        prev_stay = prev_stay_by_subj.get(sess.subject_ref)
        emitted_physical_position = False

        if is_t04_forced:
            # T04: Known VPN with NO independent physical signal (explicit absent-GPS record)
            phys_kind: PhysicalSignalKind = "absent_gps_explicit"
            t04_vpn_no_physical_sessions.append(sess.session_ref)
            occ_p, recv_p, avail_p, skew_p, dly_p, lag_p = _sample_clock_and_delivery(
                rng,
                true_at=sess.occurred_at_utc + timedelta(seconds=2),
                max_skew=cfg.max_clock_skew_seconds,
                max_delay=cfg.max_delay_seconds,
            )
            phy_id = _event_id("PHY", sess.session_ref)
            _append_obs(
                ObservationRecord(
                    tenant_id=tenant,
                    source=cfg.source_sensor,
                    event_id=phy_id,
                    event_type="physical.estimate",
                    occurred_at=occ_p,
                    received_at=recv_p,
                    available_at=avail_p,
                    trace_id=sess.trace_id,
                    subject_ref=sess.subject_ref,
                    session_ref=sess.session_ref,
                    observed_device_ref=obs_device_ref,
                    endpoint_label=None,
                    proxy_signal="none",
                    longitude=None,
                    latitude=None,
                    precision_meters=None,
                    confidence=None,
                    physical_position_established=False,
                ),
                ObservationTruthLink(
                    tenant_id=tenant,
                    source=cfg.source_sensor,
                    event_id=phy_id,
                    event_type="physical.estimate",
                    subject_ref=sess.subject_ref,
                    session_ref=sess.session_ref,
                    trace_id=sess.trace_id,
                    linked_truth_id=linked_truth_id,
                    true_occurred_at_utc=sess.occurred_at_utc + timedelta(seconds=2),
                    reported_occurred_at_utc=occ_p,
                    clock_skew_seconds=skew_p,
                    delivery_delay_seconds=dly_p,
                    availability_lag_seconds=lag_p,
                    true_coordinate=sess.true_coord,
                    true_municipality=sess.true_municipality,
                    true_network_class=None,
                    true_vpn_active=true_vpn,
                    proxy_detection_outcome="not_applicable",
                    physical_signal_kind=phys_kind,
                    device_change_kind=dev_change_kind,
                    is_multi_endpoint_session=is_multi_ep,
                ),
            )
        elif dev.supports_physical_sensor:
            is_stale_forced = sess.session_ref == stale_guaranteed_sess and prev_stay is not None
            draw = rng.random()
            if is_stale_forced or (prev_stay is not None and prev_stay[0] != sess.true_zone_id and draw < 0.14):
                # Stale mobile network estimate from the prior stay (low confidence, wide radius)
                assert prev_stay is not None
                phys_kind = "stale_mobile_estimate"
                prec_m = round(rng.uniform(1_800.0, 6_500.0), 1)
                conf = round(rng.uniform(0.35, 0.68), 3)
                noisy = _jitter_coord(rng, prev_stay[2], prec_m)
                sensor_at = sess.occurred_at_utc + timedelta(seconds=rng.randint(1, 5))
                occ_p, recv_p, avail_p, skew_p, dly_p, lag_p = _sample_clock_and_delivery(
                    rng,
                    true_at=sensor_at,
                    max_skew=cfg.max_clock_skew_seconds,
                    max_delay=cfg.max_delay_seconds,
                    force_long_delay=True,
                )
                phy_id = _event_id("PHY", sess.session_ref)
                _append_obs(
                    ObservationRecord(
                        tenant_id=tenant,
                        source=cfg.source_sensor,
                        event_id=phy_id,
                        event_type="physical.estimate",
                        occurred_at=occ_p,
                        received_at=recv_p,
                        available_at=avail_p,
                        trace_id=sess.trace_id,
                        subject_ref=sess.subject_ref,
                        session_ref=sess.session_ref,
                        observed_device_ref=obs_device_ref,
                        endpoint_label=None,
                        proxy_signal="none",
                        longitude=noisy.longitude,
                        latitude=noisy.latitude,
                        precision_meters=prec_m,
                        confidence=conf,
                        physical_position_established=True,
                    ),
                    ObservationTruthLink(
                        tenant_id=tenant,
                        source=cfg.source_sensor,
                        event_id=phy_id,
                        event_type="physical.estimate",
                        subject_ref=sess.subject_ref,
                        session_ref=sess.session_ref,
                        trace_id=sess.trace_id,
                        linked_truth_id=linked_truth_id,
                        true_occurred_at_utc=sensor_at,
                        reported_occurred_at_utc=occ_p,
                        clock_skew_seconds=skew_p,
                        delivery_delay_seconds=dly_p,
                        availability_lag_seconds=lag_p,
                        true_coordinate=sess.true_coord,
                        true_municipality=sess.true_municipality,
                        true_network_class=None,
                        true_vpn_active=true_vpn,
                        proxy_detection_outcome="not_applicable",
                        physical_signal_kind=phys_kind,
                        device_change_kind=dev_change_kind,
                        is_stale_estimate=True,
                        is_multi_endpoint_session=is_multi_ep,
                    ),
                )
                emitted_physical_position = True
            elif draw < 0.56:
                # Present GPS or coarse Wi-Fi/cell estimate
                if rng.random() < 0.62:
                    phys_kind = "gps_high_precision"
                    prec_m = round(rng.uniform(25.0, 160.0), 1)
                    conf = round(rng.uniform(0.83, 0.96), 3)
                else:
                    phys_kind = "wifi_cell_coarse"
                    prec_m = round(rng.uniform(350.0, 2_200.0), 1)
                    conf = round(rng.uniform(0.55, 0.78), 3)
                noisy = _jitter_coord(rng, sess.true_coord, prec_m)
                sensor_at = sess.occurred_at_utc + timedelta(seconds=rng.randint(1, 5))
                occ_p, recv_p, avail_p, skew_p, dly_p, lag_p = _sample_clock_and_delivery(
                    rng,
                    true_at=sensor_at,
                    max_skew=cfg.max_clock_skew_seconds,
                    max_delay=cfg.max_delay_seconds,
                )
                phy_id = _event_id("PHY", sess.session_ref)
                _append_obs(
                    ObservationRecord(
                        tenant_id=tenant,
                        source=cfg.source_sensor,
                        event_id=phy_id,
                        event_type="physical.estimate",
                        occurred_at=occ_p,
                        received_at=recv_p,
                        available_at=avail_p,
                        trace_id=sess.trace_id,
                        subject_ref=sess.subject_ref,
                        session_ref=sess.session_ref,
                        observed_device_ref=obs_device_ref,
                        endpoint_label=None,
                        proxy_signal="none",
                        longitude=noisy.longitude,
                        latitude=noisy.latitude,
                        precision_meters=prec_m,
                        confidence=conf,
                        physical_position_established=True,
                    ),
                    ObservationTruthLink(
                        tenant_id=tenant,
                        source=cfg.source_sensor,
                        event_id=phy_id,
                        event_type="physical.estimate",
                        subject_ref=sess.subject_ref,
                        session_ref=sess.session_ref,
                        trace_id=sess.trace_id,
                        linked_truth_id=linked_truth_id,
                        true_occurred_at_utc=sensor_at,
                        reported_occurred_at_utc=occ_p,
                        clock_skew_seconds=skew_p,
                        delivery_delay_seconds=dly_p,
                        availability_lag_seconds=lag_p,
                        true_coordinate=sess.true_coord,
                        true_municipality=sess.true_municipality,
                        true_network_class=None,
                        true_vpn_active=true_vpn,
                        proxy_detection_outcome="not_applicable",
                        physical_signal_kind=phys_kind,
                        device_change_kind=dev_change_kind,
                        is_multi_endpoint_session=is_multi_ep,
                    ),
                )
                emitted_physical_position = True
            elif draw < 0.78:
                # Explicit absent-GPS telemetry record (None coordinates, never (0.0, 0.0))
                phys_kind = "absent_gps_explicit"
                occ_p, recv_p, avail_p, skew_p, dly_p, lag_p = _sample_clock_and_delivery(
                    rng,
                    true_at=sess.occurred_at_utc + timedelta(seconds=2),
                    max_skew=cfg.max_clock_skew_seconds,
                    max_delay=cfg.max_delay_seconds,
                )
                phy_id = _event_id("PHY", sess.session_ref)
                _append_obs(
                    ObservationRecord(
                        tenant_id=tenant,
                        source=cfg.source_sensor,
                        event_id=phy_id,
                        event_type="physical.estimate",
                        occurred_at=occ_p,
                        received_at=recv_p,
                        available_at=avail_p,
                        trace_id=sess.trace_id,
                        subject_ref=sess.subject_ref,
                        session_ref=sess.session_ref,
                        observed_device_ref=obs_device_ref,
                        endpoint_label=None,
                        proxy_signal="none",
                        longitude=None,
                        latitude=None,
                        precision_meters=None,
                        confidence=None,
                        physical_position_established=False,
                    ),
                    ObservationTruthLink(
                        tenant_id=tenant,
                        source=cfg.source_sensor,
                        event_id=phy_id,
                        event_type="physical.estimate",
                        subject_ref=sess.subject_ref,
                        session_ref=sess.session_ref,
                        trace_id=sess.trace_id,
                        linked_truth_id=linked_truth_id,
                        true_occurred_at_utc=sess.occurred_at_utc + timedelta(seconds=2),
                        reported_occurred_at_utc=occ_p,
                        clock_skew_seconds=skew_p,
                        delivery_delay_seconds=dly_p,
                        availability_lag_seconds=lag_p,
                        true_coordinate=sess.true_coord,
                        true_municipality=sess.true_municipality,
                        true_network_class=None,
                        true_vpn_active=true_vpn,
                        proxy_detection_outcome="not_applicable",
                        physical_signal_kind=phys_kind,
                        device_change_kind=dev_change_kind,
                        is_multi_endpoint_session=is_multi_ep,
                    ),
                )
            # else (~22% of mobile sessions + 100% of desktop sessions): no physical.estimate emitted

        if true_vpn and not emitted_physical_position and not is_t04_forced and proxy_sig in ("confirmed", "possible"):
            t04_vpn_no_physical_sessions.append(sess.session_ref)

        prev_stay_by_subj[sess.subject_ref] = (
            sess.true_zone_id,
            sess.true_municipality,
            sess.true_coord,
        )

    # ------------------------------------------------------------------
    # 2. Separate ATM, merchant POS/HQ, and payment processor observations from Phase 07 receipts
    # ------------------------------------------------------------------
    processor_hubs = ("NET-DE-FRA", "NET-NL-AMS", "NET-CH-ZRH")
    merchant_hq_hubs = ("NET-DE-FRA", "NET-NL-AMS", "NET-GB-LON", "NET-CH-ZRH")

    for receipt in sorted(
        banking_run.receipts,
        key=lambda r: (r.payment.requested_at, r.payment.intent_ref),
    ):
        req = receipt.payment
        if req.kind == "salary":
            continue
        sess = sessions_by_ref[req.session_ref]
        rng = _stream(cfg.observation_seed, run_scope, "receipt", req.intent_ref)
        linked_truth_id = truth_id_by_session[sess.session_ref]
        # A purchase takes place at submission. Refunds and other later
        # bookkeeping cannot move the original terminal or processor evidence.
        event_base_at = req.requested_at

        if req.kind == "atm":
            # ATM terminal observation anchored at a public landmark in the customer's municipality
            local_place = _select_local_place(places, sess.true_municipality, rng)
            atm_coord = local_place.coordinate if local_place is not None else sess.true_coord
            atm_label = (
                f"{req.beneficiary_ref} ({local_place.municipality})"
                if local_place is not None
                else f"{req.beneficiary_ref} ({sess.true_municipality})"
            )
            occ_a, recv_a, avail_a, skew_a, dly_a, lag_a = _sample_clock_and_delivery(
                rng,
                true_at=event_base_at,
                max_skew=min(15, cfg.max_clock_skew_seconds),
                max_delay=cfg.max_delay_seconds,
            )
            atm_id = _event_id("ATM", req.intent_ref)
            _append_obs(
                ObservationRecord(
                    tenant_id=tenant,
                    source=cfg.source_atm,
                    event_id=atm_id,
                    event_type="atm.terminal",
                    occurred_at=occ_a,
                    received_at=recv_a,
                    available_at=avail_a,
                    trace_id=req.trace_id,
                    subject_ref=req.subject_ref,
                    session_ref=req.session_ref,
                    observed_device_ref=None,
                    endpoint_label=atm_label,
                    proxy_signal="none",
                    longitude=atm_coord.longitude,
                    latitude=atm_coord.latitude,
                    precision_meters=25.0,
                    confidence=0.92,
                    physical_position_established=False,
                ),
                ObservationTruthLink(
                    tenant_id=tenant,
                    source=cfg.source_atm,
                    event_id=atm_id,
                    event_type="atm.terminal",
                    subject_ref=req.subject_ref,
                    session_ref=req.session_ref,
                    trace_id=req.trace_id,
                    linked_truth_id=linked_truth_id,
                    true_occurred_at_utc=event_base_at,
                    reported_occurred_at_utc=occ_a,
                    clock_skew_seconds=skew_a,
                    delivery_delay_seconds=dly_a,
                    availability_lag_seconds=lag_a,
                    true_coordinate=sess.true_coord,
                    true_municipality=sess.true_municipality,
                    device_change_kind="terminal_or_processor",
                ),
            )
        elif req.kind == "card":
            # Merchant observation: ~45% distant merchant headquarters vs ~55% local POS terminal
            is_hq = rng.random() < 0.45
            if is_hq:
                hq_ep = _select_hub(ep_by_id, merchant_hq_hubs, rng)
                merch_coord = hq_ep.coordinate
                merch_label = f"{req.beneficiary_ref} HQ ({hq_ep.label})"
                merch_prec = hq_ep.representative_uncertainty_meters
                merch_conf = 0.60
            else:
                local_place = _select_local_place(places, sess.true_municipality, rng)
                merch_coord = local_place.coordinate if local_place is not None else sess.true_coord
                merch_muni = local_place.municipality if local_place is not None else sess.true_municipality
                merch_label = f"{req.beneficiary_ref} POS ({merch_muni})"
                merch_prec = 50.0
                merch_conf = 0.85

            occ_m, recv_m, avail_m, skew_m, dly_m, lag_m = _sample_clock_and_delivery(
                rng,
                true_at=event_base_at,
                max_skew=min(20, cfg.max_clock_skew_seconds),
                max_delay=cfg.max_delay_seconds,
            )
            merch_id = _event_id("POS", req.intent_ref)
            _append_obs(
                ObservationRecord(
                    tenant_id=tenant,
                    source=cfg.source_merchant,
                    event_id=merch_id,
                    event_type="merchant.pos",
                    occurred_at=occ_m,
                    received_at=recv_m,
                    available_at=avail_m,
                    trace_id=req.trace_id,
                    subject_ref=req.subject_ref,
                    session_ref=req.session_ref,
                    observed_device_ref=None,
                    endpoint_label=merch_label,
                    proxy_signal="none",
                    longitude=merch_coord.longitude,
                    latitude=merch_coord.latitude,
                    precision_meters=merch_prec,
                    confidence=merch_conf,
                    physical_position_established=False,
                ),
                ObservationTruthLink(
                    tenant_id=tenant,
                    source=cfg.source_merchant,
                    event_id=merch_id,
                    event_type="merchant.pos",
                    subject_ref=req.subject_ref,
                    session_ref=req.session_ref,
                    trace_id=req.trace_id,
                    linked_truth_id=linked_truth_id,
                    true_occurred_at_utc=event_base_at,
                    reported_occurred_at_utc=occ_m,
                    clock_skew_seconds=skew_m,
                    delivery_delay_seconds=dly_m,
                    availability_lag_seconds=lag_m,
                    true_coordinate=sess.true_coord,
                    true_municipality=sess.true_municipality,
                    device_change_kind="terminal_or_processor",
                    is_merchant_headquarters=is_hq,
                ),
            )

        # Separate payment processor event anchored at an independent clearing/processor hub
        proc_hub = _select_hub(ep_by_id, processor_hubs, rng)
        proc_at = event_base_at + timedelta(seconds=rng.randint(1, 5))
        occ_r, recv_r, avail_r, skew_r, dly_r, lag_r = _sample_clock_and_delivery(
            rng,
            true_at=proc_at,
            max_skew=min(10, cfg.max_clock_skew_seconds),
            max_delay=cfg.max_delay_seconds,
            force_long_delay=(rng.random() < 0.10),
        )
        proc_id = _event_id("PROC", req.intent_ref)
        _append_obs(
            ObservationRecord(
                tenant_id=tenant,
                source=cfg.source_processor,
                event_id=proc_id,
                event_type="processor.event",
                occurred_at=occ_r,
                received_at=recv_r,
                available_at=avail_r,
                trace_id=req.trace_id,
                subject_ref=req.subject_ref,
                session_ref=req.session_ref,
                observed_device_ref=None,
                endpoint_label=f"Processor Hub ({proc_hub.label})",
                proxy_signal="none",
                longitude=proc_hub.coordinate.longitude,
                latitude=proc_hub.coordinate.latitude,
                precision_meters=proc_hub.representative_uncertainty_meters,
                confidence=0.95,
                physical_position_established=False,
            ),
            ObservationTruthLink(
                tenant_id=tenant,
                source=cfg.source_processor,
                event_id=proc_id,
                event_type="processor.event",
                subject_ref=req.subject_ref,
                session_ref=req.session_ref,
                trace_id=req.trace_id,
                linked_truth_id=linked_truth_id,
                true_occurred_at_utc=proc_at,
                reported_occurred_at_utc=occ_r,
                clock_skew_seconds=skew_r,
                delivery_delay_seconds=dly_r,
                availability_lag_seconds=lag_r,
                true_coordinate=sess.true_coord,
                true_municipality=sess.true_municipality,
                device_change_kind="terminal_or_processor",
            ),
        )

    # Canonical deterministic ordering
    ordered_obs = tuple(
        sorted(
            observations,
            key=lambda o: (o.occurred_at, o.available_at, o.received_at, o.source, o.event_id),
        )
    )
    ordered_links = tuple(
        sorted(
            truth_links,
            key=lambda lnk: (lnk.reported_occurred_at_utc, lnk.source, lnk.event_id),
        )
    )

    # Self-verify every emitted ObservationRecord passes FeatureConsumerBoundary with zero truth leakage
    max_avail = max((o.available_at for o in ordered_obs), default=observed_phase06.window_end_utc)
    boundary = FeatureConsumerBoundary(
        tenant_id=tenant,
        decision_at=max(observed_phase06.window_end_utc, max_avail),
    )
    for obs_rec in ordered_obs:
        boundary.admit(obs_rec, strict_temporal=True)

    fingerprints = tuple(
        EventFingerprintEntry(
            event_id=o.event_id,
            event_type=o.event_type,
            source=o.source,
            occurred_at=o.occurred_at,
            payload_sha256=canonical_payload_sha256(o),
        )
        for o in ordered_obs
    )
    ordered_obs_sha256 = compute_ordered_events_sha256(fingerprints)

    counts_by_type = dict(sorted(Counter(o.event_type for o in ordered_obs).items()))
    counts_by_source = dict(sorted(Counter(o.source for o in ordered_obs).items()))
    proxy_counts = dict(sorted(Counter(o.proxy_signal for o in ordered_obs if o.event_type == "network.endpoint").items()))
    missing_coord_count = sum(1 for o in ordered_obs if o.latitude is None or o.longitude is None)
    missing_dev_count = sum(
        1 for o in ordered_obs
        if o.event_type in ("network.endpoint", "physical.estimate") and o.observed_device_ref is None
    )
    delayed_avail_count = sum(1 for o in ordered_obs if o.available_at > o.received_at)

    # Compute observable-only summary metrics strictly from ordered_obs (zero truth leakage)
    net_labels_by_sess: dict[str, set[str]] = {}
    proxy_flagged_sessions: set[str] = set()
    phys_established_sessions: set[str] = set()
    for o in ordered_obs:
        if o.session_ref is None:
            continue
        if o.event_type == "network.endpoint":
            if o.endpoint_label:
                net_labels_by_sess.setdefault(o.session_ref, set()).add(o.endpoint_label)
            if o.proxy_signal in ("confirmed", "possible"):
                proxy_flagged_sessions.add(o.session_ref)
        elif o.event_type == "physical.estimate" and o.physical_position_established:
            phys_established_sessions.add(o.session_ref)

    observable_multi_ep_count = sum(1 for labels in net_labels_by_sess.values() if len(labels) >= 2)
    observable_proxy_no_phys_count = len(proxy_flagged_sessions - phys_established_sessions)

    summary = ObservationRunSummary(
        config_id=observed_phase06.config_id,
        tenant_id=tenant,
        dataset_version_id=observed_phase06.dataset_version_id,
        total_observations=len(ordered_obs),
        counts_by_type=counts_by_type,
        counts_by_source=counts_by_source,
        proxy_signal_counts=proxy_counts,
        missing_coordinate_observations=missing_coord_count,
        missing_device_observations=missing_dev_count,
        multi_endpoint_sessions=observable_multi_ep_count,
        sessions_with_proxy_flag_and_no_physical=observable_proxy_no_phys_count,
        delayed_availability_observations=delayed_avail_count,
        ordered_observations_sha256=ordered_obs_sha256,
    )

    observable_out = ObservableObservationOutput(
        config_id=observed_phase06.config_id,
        tenant_id=tenant,
        dataset_version_id=observed_phase06.dataset_version_id,
        window_start_utc=observed_phase06.window_start_utc,
        window_end_utc=observed_phase06.window_end_utc,
        observations=ordered_obs,
        fingerprints=fingerprints,
        ordered_observations_sha256=ordered_obs_sha256,
        summary=summary,
    )

    links_sha256 = hashlib.sha256(
        json.dumps(
            [lnk.model_dump(mode="json") for lnk in ordered_links],
            sort_keys=True,
            separators=(",", ":"),
        ).encode()
    ).hexdigest()

    truth_manifest = ObservationTruthManifest(
        config_id=observed_phase06.config_id,
        tenant_id=tenant,
        dataset_version_id=observed_phase06.dataset_version_id,
        observation_seed=cfg.observation_seed,
        network_class_counts=dict(
            sorted(Counter(lnk.true_network_class for lnk in ordered_links if lnk.true_network_class).items())
        ),
        proxy_detection_outcome_counts=dict(
            sorted(Counter(lnk.proxy_detection_outcome for lnk in ordered_links).items())
        ),
        physical_signal_kind_counts=dict(
            sorted(Counter(lnk.physical_signal_kind for lnk in ordered_links).items())
        ),
        device_change_kind_counts=dict(
            sorted(Counter(lnk.device_change_kind for lnk in ordered_links).items())
        ),
        stale_estimate_count=sum(1 for lnk in ordered_links if lnk.is_stale_estimate),
        absent_gps_explicit_count=sum(
            1 for lnk in ordered_links if lnk.physical_signal_kind == "absent_gps_explicit"
        ),
        nonzero_clock_skew_count=sum(1 for lnk in ordered_links if lnk.clock_skew_seconds != 0),
        positive_clock_skew_count=sum(1 for lnk in ordered_links if lnk.clock_skew_seconds > 0),
        negative_clock_skew_count=sum(1 for lnk in ordered_links if lnk.clock_skew_seconds < 0),
        merchant_hq_count=sum(1 for lnk in ordered_links if lnk.is_merchant_headquarters),
        merchant_local_pos_count=sum(
            1 for lnk in ordered_links
            if lnk.event_type == "merchant.pos" and not lnk.is_merchant_headquarters
        ),
        atm_terminal_count=sum(1 for lnk in ordered_links if lnk.event_type == "atm.terminal"),
        processor_event_count=sum(1 for lnk in ordered_links if lnk.event_type == "processor.event"),
        multi_endpoint_session_refs=tuple(sorted(set(multi_endpoint_sessions))),
        t04_vpn_no_physical_session_refs=tuple(sorted(set(t04_vpn_no_physical_sessions))),
        truth_links_sha256=links_sha256,
    )

    return ObservationRun(
        observable=observable_out,
        truth_links=ordered_links,
        truth_manifest=truth_manifest,
    )


def run_phase08_simulation(
    engine: SimulationEngine,
    *,
    banking_config: BankingConfig | None = None,
    observation_config: ObservationConfig | None = None,
) -> ObservationRun:
    """Run Phases 06A, 07 and 08 end-to-end inside an isolated evaluation harness."""
    observed, truth = engine.run_with_truth()
    banking_run = simulate_banking(observed, truth, config=banking_config)
    return simulate_observations(
        engine.geo_service,
        observed,
        truth,
        banking_run,
        config=observation_config,
    )
