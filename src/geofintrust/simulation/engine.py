"""Phase 06 synthetic customer, device and movement simulation engine.

Produces two strictly separated outputs from a verified Phase 05 geographical dataset:
1. ``ObservableSimulationOutput`` — validated v1 ``AuthenticationEvent`` and
   ``ObservationRecord`` events passing ``FeatureConsumerBoundary``, ordered
   deterministically with per-event and stream-level SHA-256 fingerprints.
2. ``SimulationTruthBundle`` (evaluation-only, via ``run_with_truth()``) —
   pseudonymous profiles, non-overlapping physical journeys, ``SimulationTruthRecord``
   entries compatible with ``EvaluationTruthRepository`` (``gft_eval_role``), Phase 07
   banking-activity hooks, and an isolated ``IncidentSlotPlan``.
"""

from __future__ import annotations

import hashlib
import json
import math
import random
from bisect import bisect_left
from collections import OrderedDict
from collections.abc import Sequence
from datetime import datetime, timedelta
from typing import Any, Literal

from pydantic import Field

from geofintrust.contracts.common import (
    ContractModel,
    EvidenceId,
    TenantId,
    UtcInstant,
)
from geofintrust.contracts.events import AuthenticationEvent, ObservationRecord
from geofintrust.contracts.feature_boundary import FeatureConsumerBoundary
from geofintrust.contracts.truth import SimulationTruthRecord
from geofintrust.geography.coordinates import Wgs84Coordinate
from geofintrust.geography.distance import geodesic_distance_meters
from geofintrust.geography.models import NetworkEndpointReference, RoadRouteResult
from geofintrust.geography.service import GeographyService
from geofintrust.simulation.config import (
    SIMULATION_CONTRACT_VERSION,
    SimulationBudgetExceededError,
    SimulationConfig,
    local_wall_to_utc,
)
from geofintrust.simulation.scheduler import DiscreteEventScheduler
from geofintrust.simulation.seeds import SeededStreamFactory
from geofintrust.simulation.truth import (
    BankingActivityKind,
    CohortRole,
    DeviceKind,
    EnrolledDeviceTruth,
    IncidentCandidateSlot,
    IncidentSlotPlan,
    PlannedBankingActivitySlot,
    PrivateSimulationManifest,
    RoutineChangeKind,
    RoutineChangeTruth,
    SimulatedCustomerProfile,
    SimulatedJourneyTruth,
    SimulatedSessionTruth,
    SimulationTruthBundle,
    TravelPreference,
    banking_handoff_digest,
)
from geofintrust.simulation.zones import (
    LongDistanceDestination,
    RegionalZone,
    ZoneCatalog,
    build_zone_catalog,
    offset_wgs84_meters,
)
from geofintrust.storage.fingerprint import canonical_payload_sha256

SimObservableEvent = AuthenticationEvent | ObservationRecord


class EventFingerprintEntry(ContractModel):
    """Per-event logical SHA-256 fingerprint entry for reproducibility verification."""

    event_id: EvidenceId
    event_type: str = Field(min_length=3, max_length=64)
    source: str = Field(min_length=2, max_length=64)
    occurred_at: UtcInstant
    payload_sha256: str = Field(min_length=64, max_length=64)


class SimulationRunSummary(ContractModel):
    """Observable-safe aggregate run summary (zero private ground-truth locations or seeds)."""

    contract_version: Literal["sim-1.0"] = SIMULATION_CONTRACT_VERSION
    config_id: str = Field(min_length=3, max_length=64)
    tenant_id: TenantId
    dataset_version_id: str = Field(min_length=3, max_length=64)
    local_timezone: str = Field(min_length=3, max_length=64)
    num_customers: int = Field(ge=1)
    num_days: int = Field(ge=1)
    window_start_utc: UtcInstant
    window_end_utc: UtcInstant
    total_events: int = Field(ge=0)
    auth_login_events: int = Field(ge=0)
    auth_step_up_events: int = Field(ge=0)
    network_endpoint_events: int = Field(ge=0)
    physical_estimate_events: int = Field(ge=0)
    sessions_without_physical_estimate: int = Field(ge=0)
    distinct_subjects_observed: int = Field(ge=0)
    distinct_devices_observed: int = Field(ge=0)
    international_network_endpoint_events: int = Field(ge=0)
    proxy_signal_counts: dict[str, int]
    route_cache_hits: int = Field(ge=0)
    route_cache_misses: int = Field(ge=0)
    scheduled_tasks_executed: int = Field(ge=0)
    dst_gap_adjustments: int = Field(ge=0)
    ordered_events_sha256: str = Field(min_length=64, max_length=64)


class ObservableSimulationOutput(ContractModel):
    """Validated observable-only output safe for ingestion and FeatureConsumerBoundary."""

    contract_version: Literal["sim-1.0"] = SIMULATION_CONTRACT_VERSION
    config_id: str = Field(min_length=3, max_length=64)
    tenant_id: TenantId
    dataset_version_id: str = Field(min_length=3, max_length=64)
    local_timezone: str = Field(min_length=3, max_length=64)
    window_start_utc: UtcInstant
    window_end_utc: UtcInstant
    events: tuple[SimObservableEvent, ...]
    event_fingerprints: tuple[EventFingerprintEntry, ...]
    ordered_events_sha256: str = Field(min_length=64, max_length=64)
    summary: SimulationRunSummary


def compute_ordered_events_sha256(
    fingerprints: Sequence[EventFingerprintEntry],
) -> str:
    """Compute a deterministic SHA-256 digest over ordered logical event fingerprints."""
    rows = [
        {
            "event_id": fp.event_id,
            "event_type": fp.event_type,
            "source": fp.source,
            "occurred_at": fp.occurred_at.isoformat(),
            "payload_sha256": fp.payload_sha256,
        }
        for fp in fingerprints
    ]
    encoded = json.dumps(rows, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _canonical_json_sha256(obj: Any) -> str:
    encoded = json.dumps(obj, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _scoped_id(prefix: str, scope: str, local_key: str) -> str:
    """Bind each key separately so visible IDs carry no shared seed or scenario label."""
    token = _canonical_json_sha256([prefix, scope, local_key])[:32].upper()
    return f"{prefix}-{token}"


def _weighted_choice(rng: random.Random, items: Sequence[Any], weights: Sequence[float]) -> Any:
    total = sum(weights)
    if total <= 0.0 or not items:
        raise ValueError("Weighted choice requires non-empty items and positive total weight")
    pick = rng.random() * total
    acc = 0.0
    for item, w in zip(items, weights, strict=True):
        acc += w
        if pick <= acc:
            return item
    return items[-1]


def _sample_point_in_zone(
    rng: random.Random,
    center: Wgs84Coordinate,
    max_radius_meters: float,
) -> Wgs84Coordinate:
    """Sample a coarse synthetic point inside a circular zone (never a real street address)."""
    r = max_radius_meters * math.sqrt(rng.random()) * 0.75
    angle = rng.random() * 2.0 * math.pi
    return offset_wgs84_meters(
        center,
        east_meters=r * math.cos(angle),
        north_meters=r * math.sin(angle),
    )


class _BoundedRouteCache:
    """Deterministic bounded LRU cache over Phase 05 RoadGraph.route() calls."""

    def __init__(self, catalog: ZoneCatalog, max_entries: int) -> None:
        self._graph = catalog.road_graph
        self._max_entries = max_entries
        self._cache: OrderedDict[tuple[str, str], RoadRouteResult] = OrderedDict()
        self.hits = 0
        self.misses = 0

    def route_between_zones(
        self,
        origin_zone: RegionalZone,
        dest_zone: RegionalZone,
    ) -> RoadRouteResult:
        key = (origin_zone.zone_id, dest_zone.zone_id)
        cached = self._cache.get(key)
        if cached is not None:
            self.hits += 1
            self._cache.move_to_end(key)
            return cached
        self.misses += 1
        result = self._graph.route(
            origin_zone.center,
            dest_zone.center,
            include_geodesic_fallback=True,
        )
        self._cache[key] = result
        if len(self._cache) > self._max_entries:
            self._cache.popitem(last=False)
        return result


class SimulationEngine:
    """Deterministic, CPU-first Phase 06 synthetic customer, device and movement simulator."""

    def __init__(
        self,
        geo_service: GeographyService,
        config: SimulationConfig | None = None,
    ) -> None:
        self._geo_service = geo_service
        self._config = config or SimulationConfig()
        self._catalog = build_zone_catalog(
            geo_service,
            dataset_version_id=self._config.dataset_version_id,
        )
        self._streams = SeededStreamFactory(self._config.seeds)

        # Scope identifiers by the inputs that can affect each stage. Operational
        # ceilings and the choice of offline vs database backend are replay-neutral.
        inputs = self._config.model_dump(mode="json", exclude={"limits", "seeds"})
        inputs["dataset_version_id"] = self._catalog.dataset_version_id
        inputs["revision"] = "06A"
        inputs["population"] = self._config.seeds.population_seed
        inputs["mobility"] = self._config.seeds.mobility_seed
        inputs["network"] = self._config.seeds.network_noise_seed
        self._event_scope = _canonical_json_sha256(inputs)
        inputs["incident"] = self._config.seeds.incident_selection_seed
        self._truth_scope = _canonical_json_sha256(inputs)

    @property
    def config(self) -> SimulationConfig:
        return self._config

    @property
    def geo_service(self) -> GeographyService:
        return self._geo_service

    @property
    def catalog(self) -> ZoneCatalog:
        return self._catalog

    def run_observable(self) -> ObservableSimulationOutput:
        """Run the simulation and return strictly observable v1 outputs (no truth bundle)."""
        observable, _ = self.run_with_truth()
        return observable

    def run_with_truth(self) -> tuple[ObservableSimulationOutput, SimulationTruthBundle]:
        """Run the simulation and return separated observable events and evaluation-only truth."""
        tz = self._config.zoneinfo()
        window_start_utc, _ = local_wall_to_utc(self._config.start_local_date, 0, 0, tz=tz)
        end_local_day = self._config.start_local_date + timedelta(days=self._config.num_days)
        window_end_utc, _ = local_wall_to_utc(end_local_day, 0, 0, tz=tz)

        # Stage 1: Population synthesis (population_seed ONLY)
        profiles = self._synthesize_population(window_start_utc)
        population_sha256 = _canonical_json_sha256(
            [p.model_dump(mode="json") for p in profiles]
        )

        # Stage 2: Discrete-event physical mobility & session scheduling (mobility_seed ONLY)
        route_cache = _BoundedRouteCache(
            self._catalog,
            max_entries=self._config.limits.max_route_cache_entries,
        )
        journeys, physical_sessions, scheduled_tasks_executed, dst_gap_adjustments = (
            self._simulate_mobility_and_sessions(
                profiles=profiles,
                window_start_utc=window_start_utc,
                window_end_utc=window_end_utc,
                route_cache=route_cache,
            )
        )
        truth_trajectories_sha256 = _canonical_json_sha256(
            {
                "journeys": [j.model_dump(mode="json") for j in journeys],
                "sessions_physical": [
                    {
                        "session_ref": s.session_ref,
                        "trace_id": s.trace_id,
                        "subject_ref": s.subject_ref,
                        "device_ref": s.device_ref,
                        "day_index": s.day_index,
                        "is_weekend": s.is_weekend,
                        "is_remote_work_day": s.is_remote_work_day,
                        "is_exception_day": s.is_exception_day,
                        "occurred_at_utc": s.occurred_at_utc.isoformat(),
                        "true_zone_id": s.true_zone_id,
                        "true_municipality": s.true_municipality,
                        "true_coord": s.true_coord.model_dump(mode="json"),
                        "activity_kind": s.activity_kind,
                    }
                    for s in physical_sessions
                ],
            }
        )

        # Stage 3: Network/sensor observation emission (network_noise_seed ONLY)
        (
            final_sessions,
            observable_events,
            sessions_without_physical,
            intl_net_events,
            proxy_counts,
        ) = self._emit_observable_events(
            profiles=profiles,
            physical_sessions=physical_sessions,
        )

        # Strict canonical ordering of observable events
        ordered_events = tuple(
            sorted(
                observable_events,
                key=lambda ev: (
                    ev.occurred_at,
                    ev.available_at,
                    ev.received_at,
                    ev.source,
                    ev.event_id,
                ),
            )
        )

        # Verify every observable event passes FeatureConsumerBoundary cleanly (zero truth leakage)
        max_avail = max((ev.available_at for ev in ordered_events), default=window_end_utc)
        boundary = FeatureConsumerBoundary(
            tenant_id=self._config.tenant_id,
            decision_at=max(window_end_utc, max_avail),
        )
        for ev in ordered_events:
            boundary.admit(ev, strict_temporal=True)

        fingerprints = tuple(
            EventFingerprintEntry(
                event_id=ev.event_id,
                event_type=ev.event_type,
                source=ev.source,
                occurred_at=ev.occurred_at,
                payload_sha256=canonical_payload_sha256(ev),
            )
            for ev in ordered_events
        )
        ordered_events_sha256 = compute_ordered_events_sha256(fingerprints)

        # Build evaluation-only Phase 02 SimulationTruthRecord entries & Phase 07 activity hooks
        truth_records, activity_slots = self._build_truth_records_and_slots(
            profiles=profiles,
            journeys=journeys,
            sessions=final_sessions,
        )
        ordered_truth_sha256 = _canonical_json_sha256(
            [tr.model_dump(mode="json") for tr in truth_records]
        )

        # Stage 4: Isolated incident-slot plan (incident_selection_seed ONLY)
        incident_plan = self._build_incident_slot_plan(final_sessions)
        incident_plan_sha256 = _canonical_json_sha256(incident_plan.model_dump(mode="json"))

        # Aggregate observable-safe summary counts
        auth_login_count = sum(
            1 for ev in ordered_events if isinstance(ev, AuthenticationEvent) and ev.event_type == "auth.login"
        )
        auth_step_up_count = sum(
            1 for ev in ordered_events if isinstance(ev, AuthenticationEvent) and ev.event_type == "auth.step_up"
        )
        net_obs_count = sum(
            1 for ev in ordered_events if isinstance(ev, ObservationRecord) and ev.event_type == "network.endpoint"
        )
        phys_obs_count = sum(
            1 for ev in ordered_events if isinstance(ev, ObservationRecord) and ev.event_type == "physical.estimate"
        )
        distinct_subjects = len({ev.subject_ref for ev in ordered_events})
        distinct_devices = len(
            {
                ev.observed_device_ref
                for ev in ordered_events
                if ev.observed_device_ref is not None
            }
        )

        summary = SimulationRunSummary(
            config_id=self._config.config_id,
            tenant_id=self._config.tenant_id,
            dataset_version_id=self._catalog.dataset_version_id,
            local_timezone=self._config.local_timezone,
            num_customers=self._config.num_customers,
            num_days=self._config.num_days,
            window_start_utc=window_start_utc,
            window_end_utc=window_end_utc,
            total_events=len(ordered_events),
            auth_login_events=auth_login_count,
            auth_step_up_events=auth_step_up_count,
            network_endpoint_events=net_obs_count,
            physical_estimate_events=phys_obs_count,
            sessions_without_physical_estimate=sessions_without_physical,
            distinct_subjects_observed=distinct_subjects,
            distinct_devices_observed=distinct_devices,
            international_network_endpoint_events=intl_net_events,
            proxy_signal_counts=proxy_counts,
            route_cache_hits=route_cache.hits,
            route_cache_misses=route_cache.misses,
            scheduled_tasks_executed=scheduled_tasks_executed,
            dst_gap_adjustments=dst_gap_adjustments,
            ordered_events_sha256=ordered_events_sha256,
        )

        observable_output = ObservableSimulationOutput(
            config_id=self._config.config_id,
            tenant_id=self._config.tenant_id,
            dataset_version_id=self._catalog.dataset_version_id,
            local_timezone=self._config.local_timezone,
            window_start_utc=window_start_utc,
            window_end_utc=window_end_utc,
            events=ordered_events,
            event_fingerprints=fingerprints,
            ordered_events_sha256=ordered_events_sha256,
            summary=summary,
        )

        private_manifest = PrivateSimulationManifest(
            config_id=self._config.config_id,
            tenant_id=self._config.tenant_id,
            dataset_version_id=self._catalog.dataset_version_id,
            local_timezone=self._config.local_timezone,
            seeds=self._config.seeds,
            seed_bundle_id=self._config.seeds.seed_bundle_id(),
            population_sha256=population_sha256,
            truth_trajectories_sha256=truth_trajectories_sha256,
            banking_handoff_sha256=banking_handoff_digest(
                observable_output, profiles, final_sessions, activity_slots, truth_records,
            ),
            ordered_truth_sha256=ordered_truth_sha256,
            incident_plan_sha256=incident_plan_sha256,
            customer_count=len(profiles),
            journey_count=len(journeys),
            session_count=len(final_sessions),
            truth_record_count=len(truth_records),
            repeat_vpn_customer_count=sum(1 for p in profiles if p.is_repeat_vpn_user),
            low_history_customer_count=sum(1 for p in profiles if p.is_low_history),
            normal_traveler_customer_count=sum(
                1
                for p in profiles
                if p.cohort_role in ("standard_commuter", "corridor_commuter", "frequent_traveler")
            ),
            routine_change_customer_count=sum(1 for p in profiles if p.routine_changes),
        )

        truth_bundle = SimulationTruthBundle(
            profiles=profiles,
            journeys=journeys,
            sessions=final_sessions,
            truth_records=truth_records,
            activity_slots=activity_slots,
            incident_plan=incident_plan,
            private_manifest=private_manifest,
        )
        return observable_output, truth_bundle

    # ------------------------------------------------------------------
    # Stage 1: Population synthesis (population_seed ONLY)
    # ------------------------------------------------------------------

    def _synthesize_population(
        self,
        window_start_utc: datetime,
    ) -> tuple[SimulatedCustomerProfile, ...]:
        plan_rng = self._streams.stream("population", "cohort_plan")
        n = self._config.num_customers

        # Build cohort role assignment vector using population_seed
        role_pool: list[CohortRole] = []
        if self._config.ensure_required_cohorts:
            # Guarantee normal travel, repeat VPN user, and low-history customer cohorts
            role_pool.extend(["corridor_commuter", "repeat_vpn_user", "low_history_customer"])
            if n >= 6:
                role_pool.extend(["frequent_traveler", "remote_worker", "standard_commuter"])
        cohort_choices: tuple[CohortRole, ...] = (
            "standard_commuter",
            "corridor_commuter",
            "remote_worker",
            "frequent_traveler",
            "repeat_vpn_user",
            "low_history_customer",
        )
        cohort_weights = (0.34, 0.22, 0.16, 0.10, 0.10, 0.08)
        while len(role_pool) < n:
            role_pool.append(_weighted_choice(plan_rng, cohort_choices, cohort_weights))
        plan_rng.shuffle(role_pool)

        home_zones = self._catalog.home_zones()
        home_weights = [z.population_weight for z in home_zones]
        work_zones = self._catalog.work_zones()
        work_weights = [z.employment_weight for z in work_zones]
        corridor_zones = tuple(z for z in home_zones if z.region_role == "corridor_municipality")
        core_work_zones = tuple(z for z in work_zones if z.region_role == "core_city")
        intl_endpoint_ids = tuple(ep.endpoint_ref_id for ep in self._catalog.network_endpoints)

        profiles: list[SimulatedCustomerProfile] = []
        for idx in range(1, n + 1):
            cust_id = f"CUST-{idx:04d}"
            subj_ref = f"SUBJ-{idx:04d}"
            role = role_pool[idx - 1]
            rng = self._streams.stream("population", "customer", subj_ref)

            # Home & work coarse zone sampling
            if role == "corridor_commuter" and corridor_zones and core_work_zones:
                if rng.random() < 0.70:
                    home_z = rng.choice(corridor_zones)
                    work_z = _weighted_choice(
                        rng, core_work_zones, [z.employment_weight for z in core_work_zones]
                    )
                else:
                    # Inter-city Münster <-> Dortmund commuter
                    ms_zones = [z for z in core_work_zones if z.municipality_name == "Münster"]
                    do_zones = [z for z in core_work_zones if z.municipality_name == "Dortmund"]
                    if ms_zones and do_zones:
                        if rng.random() < 0.5:
                            home_z, work_z = rng.choice(ms_zones), rng.choice(do_zones)
                        else:
                            home_z, work_z = rng.choice(do_zones), rng.choice(ms_zones)
                    else:
                        home_z = _weighted_choice(rng, home_zones, home_weights)
                        work_z = _weighted_choice(rng, work_zones, work_weights)
            else:
                home_z = _weighted_choice(rng, home_zones, home_weights)
                work_z = _weighted_choice(rng, work_zones, work_weights)
                # Prefer a distinct work zone for commuters so everyday commutes traverse the road graph
                if role in ("standard_commuter", "frequent_traveler") and work_z.zone_id == home_z.zone_id:
                    other_work = [z for z in work_zones if z.zone_id != home_z.zone_id]
                    if other_work:
                        work_z = _weighted_choice(
                            rng, other_work, [z.employment_weight for z in other_work]
                        )

            is_repeat_vpn = role == "repeat_vpn_user"
            is_low_history = role == "low_history_customer"

            # Account tenure & banking frequency
            if is_low_history:
                account_age_days = rng.randint(1, 14)
                banking_freq = round(rng.uniform(0.9, 2.2), 2)
            elif role == "frequent_traveler":
                account_age_days = rng.randint(180, 1_800)
                banking_freq = round(rng.uniform(7.0, 13.5), 2)
            else:
                account_age_days = rng.randint(60, 1_800)
                banking_freq = round(rng.uniform(3.5, 9.5), 2)

            # Remote work & travel preferences
            if role == "remote_worker":
                remote_prob = round(rng.uniform(0.70, 0.95), 3)
                travel_pref: TravelPreference = _weighted_choice(
                    rng, ("local_only", "regional_commuter", "intercity_rail"), (0.45, 0.35, 0.20)
                )
            elif role == "frequent_traveler":
                remote_prob = round(rng.uniform(0.20, 0.50), 3)
                travel_pref = _weighted_choice(rng, ("intercity_rail", "air_business"), (0.55, 0.45))
            elif role == "corridor_commuter":
                remote_prob = round(rng.uniform(0.10, 0.30), 3)
                travel_pref = "regional_commuter"
            elif is_low_history:
                remote_prob = round(rng.uniform(0.25, 0.65), 3)
                travel_pref = _weighted_choice(
                    rng, ("local_only", "regional_commuter"), (0.55, 0.45)
                )
            else:
                remote_prob = round(rng.uniform(0.15, 0.45), 3)
                travel_pref = _weighted_choice(
                    rng,
                    ("local_only", "regional_commuter", "intercity_rail"),
                    (0.25, 0.55, 0.20),
                )

            # VPN usage profile
            if is_repeat_vpn:
                vpn_prob = round(rng.uniform(0.78, 0.95), 3)
                # Ensure Singapore is frequently included among VPN hubs to mirror GF-017 lookalikes
                candidates = list(intl_endpoint_ids)
                rng.shuffle(candidates)
                preferred_vpn: list[str] = []
                if "NET-SG-SIN" in candidates and rng.random() < 0.65:
                    preferred_vpn.append("NET-SG-SIN")
                for ep_id in candidates:
                    if ep_id not in preferred_vpn and len(preferred_vpn) < 3:
                        preferred_vpn.append(ep_id)
                preferred_vpn_tuple = tuple(preferred_vpn)
            elif rng.random() < 0.14 and not is_low_history:
                vpn_prob = round(rng.uniform(0.08, 0.25), 3)
                preferred_vpn_tuple = (rng.choice(intl_endpoint_ids),) if intl_endpoint_ids else ()
            else:
                vpn_prob = 0.0
                preferred_vpn_tuple = ()

            # Enrolled devices (1 for low-history; 1-3 for established customers)
            primary_kind: DeviceKind = _weighted_choice(
                rng,
                ("mobile_ios", "mobile_android", "desktop_web"),
                (0.42, 0.43, 0.15),
            )
            primary_enrolled = window_start_utc - timedelta(
                days=account_age_days, hours=rng.randint(1, 20)
            )
            devices: list[EnrolledDeviceTruth] = [
                EnrolledDeviceTruth(
                    device_ref=f"DEV-{idx:04d}-01",
                    device_kind=primary_kind,
                    enrolled_at_utc=primary_enrolled,
                    is_primary=True,
                    supports_physical_sensor=primary_kind != "desktop_web",
                    vpn_installed=vpn_prob > 0.0,
                )
            ]
            if not is_low_history and rng.random() < 0.72:
                sec_kind: DeviceKind = (
                    "desktop_web"
                    if primary_kind in ("mobile_ios", "mobile_android")
                    else _weighted_choice(rng, ("mobile_ios", "mobile_android", "tablet"), (0.45, 0.45, 0.10))
                )
                sec_age = max(1, rng.randint(1, max(1, account_age_days)))
                devices.append(
                    EnrolledDeviceTruth(
                        device_ref=f"DEV-{idx:04d}-02",
                        device_kind=sec_kind,
                        enrolled_at_utc=window_start_utc - timedelta(days=sec_age, hours=rng.randint(1, 18)),
                        is_primary=False,
                        supports_physical_sensor=sec_kind != "desktop_web",
                        vpn_installed=vpn_prob > 0.0 and rng.random() < 0.85,
                    )
                )

            # Local daily schedule parameters (minutes past local midnight)
            weekday_wake = rng.randint(360, 480)  # 06:00 - 08:00
            work_start = min(630, weekday_wake + rng.randint(60, 120))  # 07:00 - 10:30
            work_end = min(1_170, work_start + rng.randint(480, 570))  # +8h to +9.5h
            weekend_wake = rng.randint(480, 630)  # 08:00 - 10:30

            # Changing routines inside the simulation window
            routine_changes: list[RoutineChangeTruth] = []
            if self._config.num_days >= 3 and not is_low_history and rng.random() < 0.34:
                eff_day = rng.randint(1, self._config.num_days - 1)
                change_kind: RoutineChangeKind = _weighted_choice(
                    rng,
                    (
                        "remote_work_shift",
                        "schedule_shift",
                        "secondary_device_enrolled",
                        "vpn_adoption_change",
                        "temporary_commute_exception",
                    ),
                    (0.28, 0.24, 0.20, 0.14, 0.14),
                )
                if change_kind == "remote_work_shift":
                    delta = 0.45 if remote_prob < 0.5 else -0.45
                    routine_changes.append(
                        RoutineChangeTruth(
                            effective_day_index=eff_day,
                            change_kind=change_kind,
                            description=f"Mid-window remote-work pattern change ({delta:+.2f})",
                            delta_remote_probability=delta,
                        )
                    )
                elif change_kind == "schedule_shift":
                    shift = rng.choice((-60, -45, 45, 60, 90))
                    routine_changes.append(
                        RoutineChangeTruth(
                            effective_day_index=eff_day,
                            change_kind=change_kind,
                            description=f"Shifted local daily start/end routine by {shift:+d} minutes",
                            delta_schedule_minutes=shift,
                        )
                    )
                elif change_kind == "secondary_device_enrolled":
                    new_dev_ref = f"DEV-{idx:04d}-{len(devices) + 1:02d}"
                    new_kind: DeviceKind = _weighted_choice(
                        rng, ("mobile_ios", "mobile_android", "tablet", "desktop_web"), (0.3, 0.3, 0.2, 0.2)
                    )
                    enr_day = self._config.start_local_date + timedelta(days=eff_day)
                    enr_utc, _ = local_wall_to_utc(enr_day, 540, 0, tz=self._config.zoneinfo())
                    devices.append(
                        EnrolledDeviceTruth(
                            device_ref=new_dev_ref,
                            device_kind=new_kind,
                            enrolled_at_utc=enr_utc,
                            is_primary=False,
                            supports_physical_sensor=new_kind != "desktop_web",
                            vpn_installed=vpn_prob > 0.0,
                        )
                    )
                    routine_changes.append(
                        RoutineChangeTruth(
                            effective_day_index=eff_day,
                            change_kind=change_kind,
                            description=f"Enrolled legitimate additional device {new_dev_ref}",
                            new_device_ref=new_dev_ref,
                        )
                    )
                elif change_kind == "vpn_adoption_change":
                    delta_vpn = 0.35 if vpn_prob < 0.5 else -0.20
                    # A future adopter has a dormant primary client until the
                    # effective day. Secondary devices retain their own capability.
                    if vpn_prob == 0.0:
                        devices[0] = devices[0].model_copy(update={"vpn_installed": True})
                    if vpn_prob == 0.0 and intl_endpoint_ids:
                        preferred_vpn_tuple = (rng.choice(intl_endpoint_ids),)
                    routine_changes.append(
                        RoutineChangeTruth(
                            effective_day_index=eff_day,
                            change_kind=change_kind,
                            description=f"Changed personal VPN usage propensity ({delta_vpn:+.2f})",
                            delta_vpn_probability=delta_vpn,
                        )
                    )
                else:
                    routine_changes.append(
                        RoutineChangeTruth(
                            effective_day_index=eff_day,
                            change_kind=change_kind,
                            description="Temporary off-routine commute exception day",
                        )
                    )

            profiles.append(
                SimulatedCustomerProfile(
                    customer_id=cust_id,
                    subject_ref=subj_ref,
                    cohort_role=role,
                    is_repeat_vpn_user=is_repeat_vpn,
                    is_low_history=is_low_history,
                    home_zone_id=home_z.zone_id,
                    work_zone_id=work_z.zone_id,
                    home_municipality=home_z.municipality_name,
                    work_municipality=work_z.municipality_name,
                    enrolled_devices=tuple(devices),
                    weekday_wake_minute=weekday_wake,
                    work_start_minute=work_start,
                    work_end_minute=work_end,
                    weekend_wake_minute=weekend_wake,
                    remote_work_probability=remote_prob,
                    banking_frequency_per_week=banking_freq,
                    account_age_days=account_age_days,
                    travel_preference=travel_pref,
                    vpn_usage_probability=vpn_prob,
                    preferred_vpn_endpoint_ids=preferred_vpn_tuple,
                    routine_changes=tuple(routine_changes),
                )
            )

        return tuple(profiles)

    # ------------------------------------------------------------------
    # Stage 2: Discrete-event mobility & daily activity (mobility_seed ONLY)
    # ------------------------------------------------------------------

    @staticmethod
    def _build_regional_leg(
        *,
        journey_id: str,
        subject_ref: str,
        rng: random.Random,
        route_cache: _BoundedRouteCache,
        tz: Any,
        window_end_utc: datetime,
        cust_busy_until: datetime,
        day_idx: int,
        is_weekend: bool,
        is_exception: bool,
        purpose: Literal[
            "commute_to_work",
            "commute_home",
            "local_errand",
            "weekend_leisure",
            "regional_visit",
            "long_distance_outbound",
            "long_distance_return",
        ],
        orig_zone: RegionalZone,
        dest_zone: RegionalZone,
        dep_utc: datetime,
        dst_adj: bool,
        peak_hour: bool,
    ) -> SimulatedJourneyTruth | None:
        actual_dep = max(dep_utc, cust_busy_until + timedelta(seconds=60))
        if actual_dep >= window_end_utc - timedelta(minutes=5):
            return None
        route_res = route_cache.route_between_zones(orig_zone, dest_zone)
        geod_m = geodesic_distance_meters(orig_zone.center, dest_zone.center).distance_meters

        if route_res.status == "connected" and route_res.estimated_duration_seconds is not None:
            congestion = rng.uniform(1.12, 1.38) if peak_hour else rng.uniform(0.95, 1.15)
            access_s = rng.randint(180, 420)
            dur_s = max(240, round(route_res.estimated_duration_seconds * congestion) + access_s)
            travel_mode: Literal[
                "motor_vehicle_regional",
                "local_urban_access",
                "rail_intercity",
                "air_commercial",
            ] = "motor_vehicle_regional"
            road_dist = route_res.road_distance_meters
        elif route_res.status in ("same_snapped_node", "same_point"):
            # Explicit sub-block local urban access handling (ADR-14): never fabricates
            # an arterial road distance or zero-second teleportation.
            speed_mps = rng.uniform(1.4, 6.5)
            dur_s = max(240, round(max(250.0, geod_m) / speed_mps) + rng.randint(120, 300))
            travel_mode = "local_urban_access"
            road_dist = None
        else:
            # Never silently replace a disconnected or unreachable regional road route
            # with a straight-line fallback.
            return None

        arr_utc = actual_dep + timedelta(seconds=dur_s)
        if arr_utc > window_end_utc:
            return None

        return SimulatedJourneyTruth(
            journey_id=journey_id,
            subject_ref=subject_ref,
            day_index=day_idx,
            is_weekend=is_weekend,
            is_exception_day=is_exception,
            purpose=purpose,
            origin_zone_id=orig_zone.zone_id,
            destination_zone_id=dest_zone.zone_id,
            origin_municipality=orig_zone.municipality_name,
            destination_municipality=dest_zone.municipality_name,
            origin_coord=orig_zone.center,
            destination_coord=dest_zone.center,
            travel_mode=travel_mode,
            route_status=route_res.status,
            road_distance_meters=road_dist,
            geodesic_distance_meters=round(geod_m, 3),
            departed_at_utc=actual_dep,
            arrived_at_utc=arr_utc,
            duration_seconds=dur_s,
            transfer_delay_seconds=0,
            local_departure_iso=actual_dep.astimezone(tz).isoformat(),
            local_arrival_iso=arr_utc.astimezone(tz).isoformat(),
            dst_gap_adjusted=dst_adj,
        )

    @staticmethod
    def _build_long_distance_leg(
        *,
        journey_id: str,
        subject_ref: str,
        rng: random.Random,
        tz: Any,
        window_end_utc: datetime,
        cust_busy_until: datetime,
        day_idx: int,
        is_weekend: bool,
        is_exception: bool,
        purpose: Literal["long_distance_outbound", "long_distance_return"],
        hub_zone: RegionalZone,
        dest: LongDistanceDestination,
        dep_utc: datetime,
        dst_adj: bool,
        outbound: bool,
    ) -> SimulatedJourneyTruth | None:
        actual_dep = max(dep_utc, cust_busy_until + timedelta(seconds=120))
        if actual_dep >= window_end_utc - timedelta(minutes=30):
            return None
        o_coord = hub_zone.center if outbound else dest.coordinate
        d_coord = dest.coordinate if outbound else hub_zone.center
        geod_m = geodesic_distance_meters(o_coord, d_coord).distance_meters
        speed_kph = rng.uniform(dest.cruise_speed_kph_min, dest.cruise_speed_kph_max)
        cruise_s = round((geod_m / 1000.0) / speed_kph * 3600.0)
        transfer_s = rng.randint(
            dest.transfer_delay_seconds_min, dest.transfer_delay_seconds_max
        )
        dur_s = max(1_800, cruise_s + transfer_s)
        arr_utc = actual_dep + timedelta(seconds=dur_s)
        if arr_utc > window_end_utc:
            return None
        return SimulatedJourneyTruth(
            journey_id=journey_id,
            subject_ref=subject_ref,
            day_index=day_idx,
            is_weekend=is_weekend,
            is_exception_day=is_exception,
            purpose=purpose,
            origin_zone_id=hub_zone.zone_id if outbound else dest.destination_id,
            destination_zone_id=dest.destination_id if outbound else hub_zone.zone_id,
            origin_municipality=hub_zone.municipality_name if outbound else dest.label,
            destination_municipality=dest.label if outbound else hub_zone.municipality_name,
            origin_coord=o_coord,
            destination_coord=d_coord,
            travel_mode=dest.supported_mode,
            route_status="long_distance_distribution",
            road_distance_meters=None,
            geodesic_distance_meters=round(geod_m, 3),
            departed_at_utc=actual_dep,
            arrived_at_utc=arr_utc,
            duration_seconds=dur_s,
            transfer_delay_seconds=transfer_s,
            local_departure_iso=actual_dep.astimezone(tz).isoformat(),
            local_arrival_iso=arr_utc.astimezone(tz).isoformat(),
            dst_gap_adjusted=dst_adj,
        )

    def _simulate_mobility_and_sessions(
        self,
        *,
        profiles: tuple[SimulatedCustomerProfile, ...],
        window_start_utc: datetime,
        window_end_utc: datetime,
        route_cache: _BoundedRouteCache,
    ) -> tuple[tuple[SimulatedJourneyTruth, ...], tuple[SimulatedSessionTruth, ...], int, int]:
        tz = self._config.zoneinfo()
        scheduler = DiscreteEventScheduler(
            start_utc=window_start_utc,
            max_tasks=self._config.limits.max_scheduled_tasks,
        )

        journeys_out: list[SimulatedJourneyTruth] = []
        sessions_out: list[SimulatedSessionTruth] = []
        dst_adjustments = 0
        journey_counter = 0
        scheduled_sessions = 0

        all_zones = self._catalog.zones
        ld_rail = tuple(
            d for d in self._catalog.long_distance_destinations if d.supported_mode == "rail_intercity"
        )
        ld_air = tuple(
            d for d in self._catalog.long_distance_destinations if d.supported_mode == "air_commercial"
        )

        for profile in profiles:
            rng = self._streams.stream("mobility", "customer", profile.subject_ref)
            home_zone = self._catalog.zones_by_id[profile.home_zone_id]
            work_zone = self._catalog.zones_by_id[profile.work_zone_id]

            cust_journeys: list[SimulatedJourneyTruth] = []
            cust_busy_until = window_start_utc

            low_hist_target_sessions = (
                rng.randint(1, min(3, max(1, self._config.num_days))) if profile.is_low_history else 0
            )
            low_hist_days: set[int] = set()
            if profile.is_low_history:
                day_indices = list(range(self._config.num_days))
                rng.shuffle(day_indices)
                low_hist_days = set(day_indices[:low_hist_target_sessions])

            vpn_target_days: set[int] = set()
            if profile.is_repeat_vpn_user:
                day_indices = list(range(self._config.num_days))
                rng.shuffle(day_indices)
                vpn_target_days = set(day_indices[: min(4, self._config.num_days)])

            has_done_long_distance = False
            day_session_candidates: list[
                tuple[int, bool, bool, bool, datetime, bool, BankingActivityKind]
            ] = []

            for day_idx in range(self._config.num_days):
                local_day = self._config.start_local_date + timedelta(days=day_idx)
                is_weekend = local_day.weekday() >= 5

                # Apply active routine changes up to day_idx
                eff_remote_prob = profile.remote_work_probability
                sched_shift_min = 0
                forced_exception = False
                for rc in profile.routine_changes:
                    if rc.effective_day_index <= day_idx:
                        if rc.delta_remote_probability is not None:
                            eff_remote_prob = max(0.0, min(1.0, eff_remote_prob + rc.delta_remote_probability))
                        if rc.delta_schedule_minutes is not None:
                            sched_shift_min += rc.delta_schedule_minutes
                        if rc.change_kind == "temporary_commute_exception" and rc.effective_day_index == day_idx:
                            forced_exception = True

                is_exception = forced_exception or (rng.random() < 0.07)
                is_remote_day = (not is_weekend) and (
                    is_exception or (rng.random() < eff_remote_prob)
                )

                # Decide daily physical trajectory
                did_long_distance_today = False
                if (
                    profile.travel_preference in ("intercity_rail", "air_business")
                    and not has_done_long_distance
                    and (day_idx in (1, 2, 3, 4, 5))
                    and (rng.random() < (0.45 if profile.cohort_role == "frequent_traveler" else 0.16))
                ):
                    pool = ld_air if (profile.travel_preference == "air_business" and ld_air) else ld_rail
                    if pool:
                        dest = rng.choice(pool)
                        hub = (
                            self._catalog.airport_zone
                            if dest.supported_mode == "air_commercial"
                            else self._catalog.rail_hub_zones.get(dest.departure_hub_municipality, home_zone)
                        )
                        dep_min = max(390, min(570, profile.weekday_wake_minute + 45 + rng.randint(-15, 30)))
                        dep_utc, adj1 = local_wall_to_utc(local_day, dep_min, rng.randint(0, 59), tz=tz)
                        if adj1:
                            dst_adjustments += 1
                        leg1 = self._build_regional_leg(
                            journey_id=f"JRN-P06-{journey_counter + 1:06d}",
                            subject_ref=profile.subject_ref,
                            rng=rng,
                            route_cache=route_cache,
                            tz=tz,
                            window_end_utc=window_end_utc,
                            cust_busy_until=cust_busy_until,
                            day_idx=day_idx,
                            is_weekend=is_weekend,
                            is_exception=True,
                            purpose="long_distance_outbound",
                            orig_zone=home_zone,
                            dest_zone=hub,
                            dep_utc=dep_utc,
                            dst_adj=adj1,
                            peak_hour=not is_weekend,
                        )
                        if leg1 is not None:
                            journey_counter += 1
                            cust_journeys.append(leg1)
                            cust_busy_until = leg1.arrived_at_utc
                            leg2 = self._build_long_distance_leg(
                                journey_id=f"JRN-P06-{journey_counter + 1:06d}",
                                subject_ref=profile.subject_ref,
                                rng=rng,
                                tz=tz,
                                window_end_utc=window_end_utc,
                                cust_busy_until=cust_busy_until,
                                day_idx=day_idx,
                                is_weekend=is_weekend,
                                is_exception=True,
                                purpose="long_distance_outbound",
                                hub_zone=hub,
                                dest=dest,
                                dep_utc=leg1.arrived_at_utc + timedelta(minutes=10),
                                dst_adj=False,
                                outbound=True,
                            )
                            if leg2 is not None:
                                journey_counter += 1
                                cust_journeys.append(leg2)
                                cust_busy_until = leg2.arrived_at_utc
                                has_done_long_distance = True
                                did_long_distance_today = True
                                dwell_s = rng.randint(4 * 3600, 6 * 3600)
                                ret_dep = leg2.arrived_at_utc + timedelta(seconds=dwell_s)
                                leg3 = self._build_long_distance_leg(
                                    journey_id=f"JRN-P06-{journey_counter + 1:06d}",
                                    subject_ref=profile.subject_ref,
                                    rng=rng,
                                    tz=tz,
                                    window_end_utc=window_end_utc,
                                    cust_busy_until=cust_busy_until,
                                    day_idx=day_idx,
                                    is_weekend=is_weekend,
                                    is_exception=True,
                                    purpose="long_distance_return",
                                    hub_zone=hub,
                                    dest=dest,
                                    dep_utc=ret_dep,
                                    dst_adj=False,
                                    outbound=False,
                                )
                                if leg3 is not None:
                                    journey_counter += 1
                                    cust_journeys.append(leg3)
                                    cust_busy_until = leg3.arrived_at_utc
                                    leg4 = self._build_regional_leg(
                                        journey_id=f"JRN-P06-{journey_counter + 1:06d}",
                                        subject_ref=profile.subject_ref,
                                        rng=rng,
                                        route_cache=route_cache,
                                        tz=tz,
                                        window_end_utc=window_end_utc,
                                        cust_busy_until=cust_busy_until,
                                        day_idx=day_idx,
                                        is_weekend=is_weekend,
                                        is_exception=True,
                                        purpose="long_distance_return",
                                        orig_zone=hub,
                                        dest_zone=home_zone,
                                        dep_utc=leg3.arrived_at_utc + timedelta(minutes=5),
                                        dst_adj=False,
                                        peak_hour=False,
                                    )
                                    if leg4 is not None:
                                        journey_counter += 1
                                        cust_journeys.append(leg4)
                                        cust_busy_until = leg4.arrived_at_utc

                if not did_long_distance_today:
                    if not is_weekend and not is_remote_day:
                        go_min = max(360, min(690, profile.work_start_minute + sched_shift_min + rng.randint(-20, 20)))
                        go_utc, adj_go = local_wall_to_utc(local_day, go_min, rng.randint(0, 59), tz=tz)
                        if adj_go:
                            dst_adjustments += 1
                        to_work = self._build_regional_leg(
                            journey_id=f"JRN-P06-{journey_counter + 1:06d}",
                            subject_ref=profile.subject_ref,
                            rng=rng,
                            route_cache=route_cache,
                            tz=tz,
                            window_end_utc=window_end_utc,
                            cust_busy_until=cust_busy_until,
                            day_idx=day_idx,
                            is_weekend=False,
                            is_exception=is_exception,
                            purpose="commute_to_work",
                            orig_zone=home_zone,
                            dest_zone=work_zone,
                            dep_utc=go_utc,
                            dst_adj=adj_go,
                            peak_hour=True,
                        )
                        if to_work is not None:
                            journey_counter += 1
                            cust_journeys.append(to_work)
                            cust_busy_until = to_work.arrived_at_utc

                        ret_min = max(
                            go_min + 240,
                            min(1_260, profile.work_end_minute + sched_shift_min + rng.randint(-25, 35)),
                        )
                        ret_utc, adj_ret = local_wall_to_utc(local_day, ret_min, rng.randint(0, 59), tz=tz)
                        if adj_ret:
                            dst_adjustments += 1
                        to_home = self._build_regional_leg(
                            journey_id=f"JRN-P06-{journey_counter + 1:06d}",
                            subject_ref=profile.subject_ref,
                            rng=rng,
                            route_cache=route_cache,
                            tz=tz,
                            window_end_utc=window_end_utc,
                            cust_busy_until=cust_busy_until,
                            day_idx=day_idx,
                            is_weekend=False,
                            is_exception=is_exception,
                            purpose="commute_home",
                            orig_zone=work_zone,
                            dest_zone=home_zone,
                            dep_utc=ret_utc,
                            dst_adj=adj_ret,
                            peak_hour=True,
                        )
                        if to_home is not None:
                            journey_counter += 1
                            cust_journeys.append(to_home)
                            cust_busy_until = to_home.arrived_at_utc
                    elif is_weekend:
                        if rng.random() < 0.55 and len(all_zones) > 1:
                            leisure_zone = rng.choice([z for z in all_zones if z.zone_id != home_zone.zone_id])
                            out_min = max(540, min(960, profile.weekend_wake_minute + rng.randint(60, 240)))
                            out_utc, adj_o = local_wall_to_utc(local_day, out_min, rng.randint(0, 59), tz=tz)
                            if adj_o:
                                dst_adjustments += 1
                            out_leg = self._build_regional_leg(
                                journey_id=f"JRN-P06-{journey_counter + 1:06d}",
                                subject_ref=profile.subject_ref,
                                rng=rng,
                                route_cache=route_cache,
                                tz=tz,
                                window_end_utc=window_end_utc,
                                cust_busy_until=cust_busy_until,
                                day_idx=day_idx,
                                is_weekend=True,
                                is_exception=is_exception,
                                purpose="weekend_leisure",
                                orig_zone=home_zone,
                                dest_zone=leisure_zone,
                                dep_utc=out_utc,
                                dst_adj=adj_o,
                                peak_hour=False,
                            )
                            if out_leg is not None:
                                journey_counter += 1
                                cust_journeys.append(out_leg)
                                cust_busy_until = out_leg.arrived_at_utc
                                dwell_min = rng.randint(90, 270)
                                back_utc = out_leg.arrived_at_utc + timedelta(minutes=dwell_min)
                                back_leg = self._build_regional_leg(
                                    journey_id=f"JRN-P06-{journey_counter + 1:06d}",
                                    subject_ref=profile.subject_ref,
                                    rng=rng,
                                    route_cache=route_cache,
                                    tz=tz,
                                    window_end_utc=window_end_utc,
                                    cust_busy_until=cust_busy_until,
                                    day_idx=day_idx,
                                    is_weekend=True,
                                    is_exception=is_exception,
                                    purpose="weekend_leisure",
                                    orig_zone=leisure_zone,
                                    dest_zone=home_zone,
                                    dep_utc=back_utc,
                                    dst_adj=False,
                                    peak_hour=False,
                                )
                                if back_leg is not None:
                                    journey_counter += 1
                                    cust_journeys.append(back_leg)
                                    cust_busy_until = back_leg.arrived_at_utc
                    else:
                        if rng.random() < 0.38 and len(all_zones) > 1:
                            nearby = [
                                z for z in all_zones
                                if z.zone_id != home_zone.zone_id
                                and z.municipality_name == home_zone.municipality_name
                            ] or [z for z in all_zones if z.zone_id != home_zone.zone_id]
                            errand_zone = rng.choice(nearby)
                            err_min = rng.randint(720, 1_110)
                            err_utc, adj_e = local_wall_to_utc(local_day, err_min, rng.randint(0, 59), tz=tz)
                            if adj_e:
                                dst_adjustments += 1
                            leg_out = self._build_regional_leg(
                                journey_id=f"JRN-P06-{journey_counter + 1:06d}",
                                subject_ref=profile.subject_ref,
                                rng=rng,
                                route_cache=route_cache,
                                tz=tz,
                                window_end_utc=window_end_utc,
                                cust_busy_until=cust_busy_until,
                                day_idx=day_idx,
                                is_weekend=False,
                                is_exception=is_exception,
                                purpose="local_errand",
                                orig_zone=home_zone,
                                dest_zone=errand_zone,
                                dep_utc=err_utc,
                                dst_adj=adj_e,
                                peak_hour=False,
                            )
                            if leg_out is not None:
                                journey_counter += 1
                                cust_journeys.append(leg_out)
                                cust_busy_until = leg_out.arrived_at_utc
                                back_utc = leg_out.arrived_at_utc + timedelta(minutes=rng.randint(35, 95))
                                leg_in = self._build_regional_leg(
                                    journey_id=f"JRN-P06-{journey_counter + 1:06d}",
                                    subject_ref=profile.subject_ref,
                                    rng=rng,
                                    route_cache=route_cache,
                                    tz=tz,
                                    window_end_utc=window_end_utc,
                                    cust_busy_until=cust_busy_until,
                                    day_idx=day_idx,
                                    is_weekend=False,
                                    is_exception=is_exception,
                                    purpose="local_errand",
                                    orig_zone=errand_zone,
                                    dest_zone=home_zone,
                                    dep_utc=back_utc,
                                    dst_adj=False,
                                    peak_hour=False,
                                )
                                if leg_in is not None:
                                    journey_counter += 1
                                    cust_journeys.append(leg_in)
                                    cust_busy_until = leg_in.arrived_at_utc

                # Sample daily banking sessions in local time
                if profile.is_low_history:
                    n_sess = 1 if day_idx in low_hist_days else 0
                else:
                    expected_daily = profile.banking_frequency_per_week / 7.0
                    if is_weekend:
                        expected_daily *= 0.80
                    base_k = int(expected_daily)
                    rem_p = expected_daily - base_k
                    n_sess = base_k + (1 if rng.random() < rem_p else 0)
                    if profile.is_repeat_vpn_user and day_idx in vpn_target_days and n_sess == 0:
                        n_sess = 1
                    n_sess = min(4, n_sess)

                wake_ref = profile.weekend_wake_minute if is_weekend else profile.weekday_wake_minute
                for _ in range(n_sess):
                    sess_min = max(
                        120,
                        min(1_410, wake_ref + sched_shift_min + rng.randint(10, 840)),
                    )
                    sess_sec = rng.randint(0, 59)
                    sess_utc, adj_s = local_wall_to_utc(local_day, sess_min, sess_sec, tz=tz)
                    if adj_s:
                        dst_adjustments += 1
                    if sess_utc < window_start_utc or sess_utc >= window_end_utc:
                        continue
                    act_kind: BankingActivityKind = _weighted_choice(
                        rng,
                        ("balance_check", "bill_payment", "p2p_transfer", "card_purchase", "atm_cash", "salary_check"),
                        (0.36, 0.18, 0.16, 0.18, 0.06, 0.06),
                    )
                    day_session_candidates.append(
                        (day_idx, is_weekend, is_remote_day, is_exception, sess_utc, adj_s, act_kind)
                    )

            journeys_out.extend(cust_journeys)

            # Derive stationary location spans between finalized journeys
            # so every customer session matches the customer's true non-overlapping physical state.
            cust_journeys.sort(key=lambda j: (j.departed_at_utc, j.journey_id))
            exact_spans: list[tuple[datetime, datetime, str, str, Wgs84Coordinate, float]] = []
            cur_t = window_start_utc
            cur_z_id = home_zone.zone_id
            cur_muni = home_zone.municipality_name
            cur_center = home_zone.center
            cur_rad = home_zone.zone_radius_meters
            for jrn in cust_journeys:
                if jrn.departed_at_utc > cur_t:
                    exact_spans.append((cur_t, jrn.departed_at_utc, cur_z_id, cur_muni, cur_center, cur_rad))
                cur_t = jrn.arrived_at_utc
                cur_z_id = jrn.destination_zone_id
                cur_muni = jrn.destination_municipality
                cur_center = jrn.destination_coord
                dest_zone_obj = self._catalog.zones_by_id.get(jrn.destination_zone_id)
                cur_rad = dest_zone_obj.zone_radius_meters if dest_zone_obj is not None else 2_000.0
            if cur_t < window_end_utc:
                exact_spans.append((cur_t, window_end_utc, cur_z_id, cur_muni, cur_center, cur_rad))

            # Schedule customer session callbacks onto DiscreteEventScheduler
            day_session_candidates.sort(key=lambda item: item[4])
            span_ends = [span[1] for span in exact_spans]
            stationary_points: dict[int, Wgs84Coordinate] = {}
            prof_ref = profile

            for sess_idx_in_cust, (
                d_idx,
                w_end,
                rem_day,
                exc_day,
                s_utc,
                s_dst_adj,
                act_k,
            ) in enumerate(day_session_candidates, start=1):
                # Login and network evidence are mandatory for every session.
                scheduled_sessions += 1
                if 2 * scheduled_sessions > self._config.limits.max_events:
                    raise SimulationBudgetExceededError(
                        f"Mandatory session events exceed max_events ({self._config.limits.max_events})"
                    )

                # A journey gap resolves to the next stay, or the last departure
                # if the customer is still travelling at the window boundary.
                span_idx = min(bisect_left(span_ends, s_utc), len(exact_spans) - 1)
                start, end, z_id, muni_name, z_center, z_rad = exact_spans[span_idx]
                resolved_utc = s_utc
                if s_utc < start:
                    resolved_utc = min(start + timedelta(minutes=2), end)
                    if resolved_utc >= window_end_utc:
                        resolved_utc = start
                elif s_utc > end:
                    resolved_utc = max(start, end - timedelta(minutes=2))

                # Movement occurs only on journeys. Sensor noise is sampled separately.
                if span_idx not in stationary_points:
                    stationary_points[span_idx] = _sample_point_in_zone(rng, z_center, z_rad)
                true_pt = stationary_points[span_idx]

                # Choose an enrolled device active at resolved_utc
                eligible_devs = [
                    d for d in prof_ref.enrolled_devices
                    if d.enrolled_at_utc <= resolved_utc and (d.retired_at_utc is None or resolved_utc < d.retired_at_utc)
                ] or [prof_ref.enrolled_devices[0]]
                dev_weights = [0.72 if d.is_primary else 0.28 for d in eligible_devs]
                chosen_dev = _weighted_choice(rng, eligible_devs, dev_weights)

                cust_num = prof_ref.subject_ref.split("-", 1)[1]
                # Local stream keys become run-scoped references at observation emission.
                local_key = f"{cust_num}-D{d_idx:02d}-{sess_idx_in_cust:02d}"
                sess_ref = f"SE-{local_key}"
                trace_id = f"TR-SIM-{local_key}"

                def _emit_session_callback(
                    _sched: DiscreteEventScheduler,
                    clock_utc: datetime,
                    *,
                    _prof: SimulatedCustomerProfile = prof_ref,
                    _dev: EnrolledDeviceTruth = chosen_dev,
                    _s_ref: str = sess_ref,
                    _tr_id: str = trace_id,
                    _d_idx: int = d_idx,
                    _w_end: bool = w_end,
                    _rem: bool = rem_day,
                    _exc: bool = exc_day,
                    _z_id: str = z_id,
                    _muni: str = muni_name,
                    _pt: Wgs84Coordinate = true_pt,
                    _act: BankingActivityKind = act_k,
                    _adj: bool = s_dst_adj,
                ) -> None:
                    sessions_out.append(
                        SimulatedSessionTruth(
                            session_ref=_s_ref,
                            trace_id=_tr_id,
                            subject_ref=_prof.subject_ref,
                            device_ref=_dev.device_ref,
                            day_index=_d_idx,
                            is_weekend=_w_end,
                            is_remote_work_day=_rem,
                            is_exception_day=_exc,
                            occurred_at_utc=clock_utc,
                            local_occurred_iso=clock_utc.astimezone(tz).isoformat(),
                            true_zone_id=_z_id,
                            true_municipality=_muni,
                            true_coord=_pt,
                            true_vpn_active=False,  # resolved in Stage 3 under network_noise_seed
                            true_vpn_endpoint_id=None,
                            activity_kind=_act,
                            dst_gap_adjusted=_adj,
                        )
                    )

                scheduler.schedule(
                    at_utc=resolved_utc,
                    process_name=f"session:{prof_ref.subject_ref}",
                    callback=_emit_session_callback,
                    priority=20,
                )

        scheduler.run(until_utc=window_end_utc)

        ordered_journeys = tuple(
            sorted(journeys_out, key=lambda j: (j.departed_at_utc, j.subject_ref, j.journey_id))
        )
        ordered_sessions = tuple(
            sorted(sessions_out, key=lambda s: (s.occurred_at_utc, s.subject_ref, s.session_ref))
        )
        return ordered_journeys, ordered_sessions, scheduler.executed_count, dst_adjustments

    # ------------------------------------------------------------------
    # Stage 3: Observable event & network noise emission (network_noise_seed ONLY)
    # ------------------------------------------------------------------

    def _emit_observable_events(
        self,
        *,
        profiles: tuple[SimulatedCustomerProfile, ...],
        physical_sessions: tuple[SimulatedSessionTruth, ...],
    ) -> tuple[
        tuple[SimulatedSessionTruth, ...],
        list[SimObservableEvent],
        int,
        int,
        dict[str, int],
    ]:
        profiles_by_subject = {p.subject_ref: p for p in profiles}
        ld_by_id = self._catalog.long_distance_by_id
        intl_eps = self._catalog.network_endpoints
        intl_eps_by_id = self._catalog.network_endpoints_by_id

        updated_sessions: list[SimulatedSessionTruth] = []
        events: list[SimObservableEvent] = []
        sessions_without_physical = 0
        intl_net_events = 0
        proxy_counts: dict[str, int] = {
            "none": 0,
            "possible": 0,
            "confirmed": 0,
            "unknown": 0,
        }

        def require_capacity() -> None:
            if len(events) >= self._config.limits.max_events:
                raise SimulationBudgetExceededError(
                    f"Next event exceeds max_events ({self._config.limits.max_events})"
                )

        for sess in physical_sessions:
            require_capacity()
            prof = profiles_by_subject[sess.subject_ref]
            dev = next(d for d in prof.enrolled_devices if d.device_ref == sess.device_ref)
            rng = self._streams.stream("network_noise", "session", sess.subject_ref, sess.session_ref)

            # Effective VPN probability including any routine changes up to sess.day_index
            eff_vpn_prob = prof.vpn_usage_probability
            for rc in prof.routine_changes:
                if rc.effective_day_index <= sess.day_index and rc.delta_vpn_probability is not None:
                    eff_vpn_prob = max(0.0, min(1.0, eff_vpn_prob + rc.delta_vpn_probability))

            vpn_active = bool(dev.vpn_installed and intl_eps and eff_vpn_prob > 0.0 and rng.random() < eff_vpn_prob)
            vpn_ep: NetworkEndpointReference | None = None
            if vpn_active:
                pref_ids = [eid for eid in prof.preferred_vpn_endpoint_ids if eid in intl_eps_by_id]
                chosen_ep_id = rng.choice(pref_ids) if pref_ids else rng.choice(intl_eps).endpoint_ref_id
                vpn_ep = intl_eps_by_id[chosen_ep_id]

            # Keep physical fingerprints independent of network noise while
            # preventing traces from different observation runs being joined.
            sess = sess.model_copy(
                update={
                    "session_ref": _scoped_id("SE", self._event_scope, sess.session_ref),
                    "trace_id": _scoped_id("TR-SIM", self._event_scope, sess.trace_id),
                    "true_vpn_active": vpn_active,
                    "true_vpn_endpoint_id": vpn_ep.endpoint_ref_id if vpn_ep is not None else None,
                }
            )
            updated_sessions.append(sess)

            ev_stem = _scoped_id("EV", self._event_scope, sess.session_ref)

            # 1. Authentication login event
            auth_recv = sess.occurred_at_utc + timedelta(seconds=rng.randint(1, 6))
            auth_avail = auth_recv + timedelta(seconds=rng.randint(0, 4))
            ver_class: Literal["aal1", "aal2", "aal3"] = (
                "aal2" if sess.activity_kind in ("p2p_transfer", "bill_payment") else "aal1"
            )
            events.append(
                AuthenticationEvent(
                    tenant_id=self._config.tenant_id,
                    source=self._config.source_auth,
                    event_id=f"{ev_stem}-AUTH",
                    event_type="auth.login",
                    occurred_at=sess.occurred_at_utc,
                    received_at=auth_recv,
                    available_at=auth_avail,
                    trace_id=sess.trace_id,
                    issuer=self._config.issuer,
                    subject_ref=sess.subject_ref,
                    session_ref=sess.session_ref,
                    verification_class=ver_class,
                    result="succeeded",
                    observed_device_ref=sess.device_ref,
                    mfa_fresh=(ver_class == "aal2"),
                )
            )

            # 2. Network endpoint observation (NEVER establishes physical position!)
            net_occ = sess.occurred_at_utc + timedelta(seconds=rng.randint(0, 3))
            net_recv = net_occ + timedelta(seconds=rng.randint(1, 10))
            net_avail = net_recv + timedelta(seconds=rng.randint(0, 6))

            if vpn_ep is not None:
                ep_label = vpn_ep.label
                ep_lon = vpn_ep.coordinate.longitude
                ep_lat = vpn_ep.coordinate.latitude
                ep_prec = vpn_ep.representative_uncertainty_meters
                ep_conf = round(rng.uniform(0.55, 0.85), 3)
                # Model imperfect VPN detection: confirmed, possible, unknown, or missed ("none")
                proxy_sig: Literal["none", "possible", "confirmed", "unknown"] = _weighted_choice(
                    rng, ("confirmed", "possible", "unknown", "none"), (0.45, 0.35, 0.12, 0.08)
                )
                intl_net_events += 1
            elif sess.true_zone_id in ld_by_id:
                ld_dest = ld_by_id[sess.true_zone_id]
                ep_label = ld_dest.local_network_label
                ep_lon = ld_dest.coordinate.longitude
                ep_lat = ld_dest.coordinate.latitude
                ep_prec = ld_dest.network_uncertainty_meters
                ep_conf = round(rng.uniform(0.50, 0.80), 3)
                proxy_sig = _weighted_choice(
                    rng, ("none", "unknown", "possible"), (0.84, 0.10, 0.06)
                )
                if ld_dest.country_code != "DE":
                    intl_net_events += 1
            else:
                isp = self._catalog.isp_for_municipality(sess.true_municipality)
                ep_label = isp.label
                ep_lon = isp.coordinate.longitude
                ep_lat = isp.coordinate.latitude
                ep_prec = isp.uncertainty_meters
                ep_conf = round(rng.uniform(0.55, 0.82), 3)
                # Occasional false-positive "possible" proxy signal on shared carrier NAT
                proxy_sig = _weighted_choice(
                    rng, ("none", "unknown", "possible"), (0.86, 0.08, 0.06)
                )

            proxy_counts[proxy_sig] += 1
            require_capacity()
            events.append(
                ObservationRecord(
                    tenant_id=self._config.tenant_id,
                    source=self._config.source_obs,
                    event_id=f"{ev_stem}-NET",
                    event_type="network.endpoint",
                    occurred_at=net_occ,
                    received_at=net_recv,
                    available_at=net_avail,
                    trace_id=sess.trace_id,
                    subject_ref=sess.subject_ref,
                    session_ref=sess.session_ref,
                    observed_device_ref=sess.device_ref,
                    endpoint_label=ep_label,
                    proxy_signal=proxy_sig,
                    longitude=ep_lon,
                    latitude=ep_lat,
                    precision_meters=ep_prec,
                    confidence=ep_conf,
                    physical_position_established=False,
                )
            )

            # 3. Optional physical estimate (only on sensor-capable devices when sensor is available)
            has_physical_signal = dev.supports_physical_sensor and (rng.random() < 0.62)
            if has_physical_signal:
                phys_occ = sess.occurred_at_utc + timedelta(seconds=rng.randint(1, 5))
                phys_recv = phys_occ + timedelta(seconds=rng.randint(1, 12))
                phys_avail = phys_recv + timedelta(seconds=rng.randint(0, 8))
                # GPS vs coarse Wi-Fi/cell uncertainty
                if rng.random() < 0.65:
                    prec_m = round(rng.uniform(35.0, 180.0), 1)
                    conf = round(rng.uniform(0.82, 0.96), 3)
                else:
                    prec_m = round(rng.uniform(250.0, 1_200.0), 1)
                    conf = round(rng.uniform(0.58, 0.79), 3)
                noisy_pt = _sample_point_in_zone(rng, sess.true_coord, prec_m)
                require_capacity()
                events.append(
                    ObservationRecord(
                        tenant_id=self._config.tenant_id,
                        source=self._config.source_obs,
                        event_id=f"{ev_stem}-PHY",
                        event_type="physical.estimate",
                        occurred_at=phys_occ,
                        received_at=phys_recv,
                        available_at=phys_avail,
                        trace_id=sess.trace_id,
                        subject_ref=sess.subject_ref,
                        session_ref=sess.session_ref,
                        observed_device_ref=sess.device_ref,
                        endpoint_label=None,
                        proxy_signal="none",
                        longitude=noisy_pt.longitude,
                        latitude=noisy_pt.latitude,
                        precision_meters=prec_m,
                        confidence=conf,
                        physical_position_established=True,
                    )
                )
            else:
                sessions_without_physical += 1

            # 4. Optional step-up MFA for transfer/bill-payment banking sessions
            if sess.activity_kind in ("p2p_transfer", "bill_payment") and rng.random() < 0.45:
                step_occ = sess.occurred_at_utc + timedelta(seconds=rng.randint(12, 45))
                step_recv = step_occ + timedelta(seconds=rng.randint(1, 6))
                step_avail = step_recv + timedelta(seconds=rng.randint(0, 4))
                require_capacity()
                events.append(
                    AuthenticationEvent(
                        tenant_id=self._config.tenant_id,
                        source=self._config.source_auth,
                        event_id=f"{ev_stem}-STEP",
                        event_type="auth.step_up",
                        occurred_at=step_occ,
                        received_at=step_recv,
                        available_at=step_avail,
                        trace_id=sess.trace_id,
                        issuer=self._config.issuer,
                        subject_ref=sess.subject_ref,
                        session_ref=sess.session_ref,
                        verification_class="aal2",
                        result="succeeded",
                        observed_device_ref=sess.device_ref,
                        mfa_fresh=True,
                    )
                )

        return tuple(updated_sessions), events, sessions_without_physical, intl_net_events, proxy_counts

    # ------------------------------------------------------------------
    # Evaluation-only Phase 02 SimulationTruthRecord & Phase 07 hooks
    # ------------------------------------------------------------------

    def _build_truth_records_and_slots(
        self,
        *,
        profiles: tuple[SimulatedCustomerProfile, ...],
        journeys: tuple[SimulatedJourneyTruth, ...],
        sessions: tuple[SimulatedSessionTruth, ...],
    ) -> tuple[tuple[SimulationTruthRecord, ...], tuple[PlannedBankingActivitySlot, ...]]:
        profiles_by_subject = {p.subject_ref: p for p in profiles}
        seed_id = self._config.seeds.seed_bundle_id()

        truth_records: list[SimulationTruthRecord] = []
        activity_slots: list[PlannedBankingActivitySlot] = []

        for sess in sessions:
            prof = profiles_by_subject[sess.subject_ref]
            truth_records.append(
                SimulationTruthRecord(
                    truth_id=_scoped_id("TRUTH-P06-S", self._truth_scope, sess.session_ref),
                    tenant_id=self._config.tenant_id,
                    subject_ref=sess.subject_ref,
                    simulator_clock=sess.occurred_at_utc,
                    seed_id=seed_id,
                    scenario_name=f"phase06_benign_{prof.cohort_role}",
                    is_compromised_truth=False,
                    is_fraud_truth=False,
                    true_longitude=sess.true_coord.longitude,
                    true_latitude=sess.true_coord.latitude,
                    incident_truth_id=None,
                )
            )
            activity_slots.append(
                PlannedBankingActivitySlot(
                    session_truth_id=truth_records[-1].truth_id,
                    slot_id=_scoped_id("SLOT-P06", self._event_scope, sess.session_ref),
                    tenant_id=self._config.tenant_id,
                    subject_ref=sess.subject_ref,
                    session_ref=sess.session_ref,
                    trace_id=sess.trace_id,
                    device_ref=sess.device_ref,
                    occurred_at_utc=sess.occurred_at_utc,
                    activity_kind=sess.activity_kind,
                    true_municipality=sess.true_municipality,
                )
            )

        for jrn in journeys:
            prof = profiles_by_subject[jrn.subject_ref]
            truth_records.append(
                SimulationTruthRecord(
                    truth_id=_scoped_id("TRUTH-P06-J", self._truth_scope, jrn.journey_id),
                    tenant_id=self._config.tenant_id,
                    subject_ref=jrn.subject_ref,
                    simulator_clock=jrn.arrived_at_utc,
                    seed_id=seed_id,
                    scenario_name=f"phase06_journey_{jrn.travel_mode}_{prof.cohort_role}"[:64],
                    is_compromised_truth=False,
                    is_fraud_truth=False,
                    true_longitude=jrn.destination_coord.longitude,
                    true_latitude=jrn.destination_coord.latitude,
                    incident_truth_id=None,
                )
            )

        truth_records.sort(key=lambda tr: (tr.simulator_clock, tr.subject_ref, tr.truth_id))
        return tuple(truth_records), tuple(activity_slots)

    # ------------------------------------------------------------------
    # Stage 4: Isolated incident-slot plan (incident_selection_seed ONLY)
    # ------------------------------------------------------------------

    def _build_incident_slot_plan(
        self,
        sessions: tuple[SimulatedSessionTruth, ...],
    ) -> IncidentSlotPlan:
        rng = self._streams.stream("incident_selection", "slot_ranking")
        families: tuple[
            Literal[
                "identity_compromise",
                "suspicious_session",
                "new_beneficiary_fraud",
                "inconsistent_device",
                "unusual_transfer",
                "benign_counterexample",
            ],
            ...,
        ] = (
            "identity_compromise",
            "suspicious_session",
            "new_beneficiary_fraud",
            "inconsistent_device",
            "unusual_transfer",
            "benign_counterexample",
        )
        scored: list[tuple[float, str, str]] = []
        for sess in sessions:
            score = round(rng.random(), 6)
            scored.append((score, sess.subject_ref, sess.session_ref))
        scored.sort(key=lambda item: (-item[0], item[1], item[2]))
        top_k = min(20, len(scored))
        slots: list[IncidentCandidateSlot] = []
        for rank, (score, subj_ref, sess_ref) in enumerate(scored[:top_k], start=1):
            slots.append(
                IncidentCandidateSlot(
                    slot_rank=rank,
                    subject_ref=subj_ref,
                    session_ref=sess_ref,
                    candidate_family=rng.choice(families),
                    selection_score=score,
                )
            )
        return IncidentSlotPlan(
            incident_selection_seed=self._config.seeds.incident_selection_seed,
            candidate_slots=tuple(slots),
        )


def run_phase06_simulation(
    geo_service: GeographyService,
    config: SimulationConfig | None = None,
) -> ObservableSimulationOutput:
    """Convenience entry point returning strictly observable Phase 06 simulation outputs."""
    return SimulationEngine(geo_service, config=config).run_observable()
