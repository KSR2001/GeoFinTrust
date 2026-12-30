"""Isolated evaluation-only simulation truth records and private run manifest.

SECURITY BOUNDARY:
- Every model in this module sets ``_evaluation_only = True`` and lives under the
  ``.truth`` module suffix enforced by ``FeatureConsumerBoundary``.
- Online ingestion, feature extraction, case rules, HTTP/CLI query surfaces, and
  serving inference MUST NEVER import this module.
- Only offline simulation orchestration and isolated evaluation harnesses (``gft_eval_role``)
  may access ``SimulationTruthBundle`` or ``PrivateSimulationManifest``.
"""

from __future__ import annotations

import hashlib
from typing import ClassVar, Literal

from pydantic import Field, model_validator

from geofintrust.contracts.common import (
    ContractModel,
    EvidenceId,
    ImmutableStrTuple,
    OpaqueRef,
    TenantId,
    TraceId,
    UtcInstant,
)
from geofintrust.contracts.truth import SimulationTruthRecord
from geofintrust.geography.coordinates import Wgs84Coordinate
from geofintrust.simulation.seeds import SimulationSeeds

CohortRole = Literal[
    "standard_commuter",
    "corridor_commuter",
    "remote_worker",
    "frequent_traveler",
    "repeat_vpn_user",
    "low_history_customer",
]

TravelPreference = Literal[
    "local_only",
    "regional_commuter",
    "intercity_rail",
    "air_business",
]

DeviceKind = Literal["mobile_ios", "mobile_android", "desktop_web", "tablet"]

RoutineChangeKind = Literal[
    "remote_work_shift",
    "schedule_shift",
    "secondary_device_enrolled",
    "vpn_adoption_change",
    "temporary_commute_exception",
]

TravelMode = Literal[
    "motor_vehicle_regional",
    "local_urban_access",
    "rail_intercity",
    "air_commercial",
]

BankingActivityKind = Literal[
    "balance_check",
    "bill_payment",
    "p2p_transfer",
    "card_purchase",
    "atm_cash",
    "salary_check",
]


class EnrolledDeviceTruth(ContractModel):
    """Evaluation-only enrolled customer device specification."""

    _evaluation_only: ClassVar[bool] = True

    device_ref: OpaqueRef
    device_kind: DeviceKind
    enrolled_at_utc: UtcInstant
    is_primary: bool
    supports_physical_sensor: bool
    vpn_installed: bool
    retired_at_utc: UtcInstant | None = None


class RoutineChangeTruth(ContractModel):
    """Evaluation-only scheduled routine evolution during the simulation window."""

    _evaluation_only: ClassVar[bool] = True

    effective_day_index: int = Field(ge=0, le=365)
    change_kind: RoutineChangeKind
    description: str = Field(min_length=4, max_length=256)
    new_device_ref: OpaqueRef | None = None
    delta_remote_probability: float | None = Field(default=None, ge=-1.0, le=1.0)
    delta_schedule_minutes: int | None = Field(default=None, ge=-240, le=240)
    delta_vpn_probability: float | None = Field(default=None, ge=-1.0, le=1.0)


class SimulatedCustomerProfile(ContractModel):
    """Evaluation-only pseudonymous customer profile (zero real PII or residential addresses)."""

    _evaluation_only: ClassVar[bool] = True

    customer_id: OpaqueRef
    subject_ref: OpaqueRef
    cohort_role: CohortRole
    is_repeat_vpn_user: bool
    is_low_history: bool
    home_zone_id: str = Field(min_length=3, max_length=64)
    work_zone_id: str = Field(min_length=3, max_length=64)
    home_municipality: str = Field(min_length=2, max_length=64)
    work_municipality: str = Field(min_length=2, max_length=64)
    enrolled_devices: tuple[EnrolledDeviceTruth, ...] = Field(min_length=1)
    weekday_wake_minute: int = Field(ge=240, le=720)
    work_start_minute: int = Field(ge=360, le=840)
    work_end_minute: int = Field(ge=660, le=1_320)
    weekend_wake_minute: int = Field(ge=360, le=840)
    remote_work_probability: float = Field(ge=0.0, le=1.0)
    banking_frequency_per_week: float = Field(ge=0.25, le=28.0)
    account_age_days: int = Field(ge=1, le=3_650)
    travel_preference: TravelPreference
    vpn_usage_probability: float = Field(ge=0.0, le=1.0)
    preferred_vpn_endpoint_ids: ImmutableStrTuple = ()
    routine_changes: tuple[RoutineChangeTruth, ...] = ()


class SimulatedJourneyTruth(ContractModel):
    """Evaluation-only ground-truth physical journey record with strict non-overlap invariants."""

    _evaluation_only: ClassVar[bool] = True

    journey_id: EvidenceId
    subject_ref: OpaqueRef
    day_index: int = Field(ge=0, le=366)
    is_weekend: bool
    is_exception_day: bool
    purpose: Literal[
        "commute_to_work",
        "commute_home",
        "local_errand",
        "weekend_leisure",
        "regional_visit",
        "long_distance_outbound",
        "long_distance_return",
    ]
    origin_zone_id: str = Field(min_length=3, max_length=64)
    destination_zone_id: str = Field(min_length=3, max_length=64)
    origin_municipality: str = Field(min_length=2, max_length=64)
    destination_municipality: str = Field(min_length=2, max_length=64)
    origin_coord: Wgs84Coordinate
    destination_coord: Wgs84Coordinate
    travel_mode: TravelMode
    route_status: str = Field(min_length=3, max_length=64)
    road_distance_meters: float | None = Field(default=None, ge=0.0)
    geodesic_distance_meters: float = Field(ge=0.0)
    departed_at_utc: UtcInstant
    arrived_at_utc: UtcInstant
    duration_seconds: int = Field(gt=0)
    transfer_delay_seconds: int = Field(default=0, ge=0)
    local_departure_iso: str = Field(min_length=10, max_length=64)
    local_arrival_iso: str = Field(min_length=10, max_length=64)
    dst_gap_adjusted: bool = False

    @model_validator(mode="after")
    def _check_times(self) -> SimulatedJourneyTruth:
        if self.arrived_at_utc <= self.departed_at_utc:
            raise ValueError("arrived_at_utc must be strictly later than departed_at_utc")
        if self.travel_mode in ("rail_intercity", "air_commercial") and self.road_distance_meters is not None:
            raise ValueError("Long-distance rail/air journeys must not report regional road_distance_meters")
        return self


class SimulatedSessionTruth(ContractModel):
    """Evaluation-only ground-truth customer session state prior to noisy observation emission."""

    _evaluation_only: ClassVar[bool] = True

    session_ref: OpaqueRef
    trace_id: TraceId
    subject_ref: OpaqueRef
    device_ref: OpaqueRef
    day_index: int = Field(ge=0, le=366)
    is_weekend: bool
    is_remote_work_day: bool
    is_exception_day: bool
    occurred_at_utc: UtcInstant
    local_occurred_iso: str = Field(min_length=10, max_length=64)
    true_zone_id: str = Field(min_length=3, max_length=64)
    true_municipality: str = Field(min_length=2, max_length=64)
    true_coord: Wgs84Coordinate
    true_vpn_active: bool
    true_vpn_endpoint_id: str | None = None
    activity_kind: BankingActivityKind
    dst_gap_adjusted: bool = False


class PlannedBankingActivitySlot(ContractModel):
    """Evaluation-only Phase 07 hook linking customer sessions to future ledger activity."""

    _evaluation_only: ClassVar[bool] = True

    slot_id: EvidenceId
    # Stable private foreign key for concurrent sessions, even at the same instant.
    session_truth_id: EvidenceId
    tenant_id: TenantId
    subject_ref: OpaqueRef
    session_ref: OpaqueRef
    trace_id: TraceId
    device_ref: OpaqueRef
    occurred_at_utc: UtcInstant
    activity_kind: BankingActivityKind
    true_municipality: str = Field(min_length=2, max_length=64)


class IncidentCandidateSlot(ContractModel):
    """Evaluation-only incident eligibility slot selected purely from ``incident_selection_seed``."""

    _evaluation_only: ClassVar[bool] = True

    slot_rank: int = Field(ge=1)
    subject_ref: OpaqueRef
    session_ref: OpaqueRef
    candidate_family: Literal[
        "identity_compromise",
        "suspicious_session",
        "new_beneficiary_fraud",
        "inconsistent_device",
        "unusual_transfer",
        "benign_counterexample",
    ]
    selection_score: float = Field(ge=0.0, le=1.0)
    injected_in_phase06: Literal[False] = False


class IncidentSlotPlan(ContractModel):
    """Isolated incident selection metadata driven exclusively by ``incident_selection_seed``."""

    _evaluation_only: ClassVar[bool] = True

    incident_selection_seed: int
    active_incidents_injected: Literal[0] = 0
    note: str = Field(
        default=(
            "Phase 06 generates a benign baseline world; incident_selection_seed deterministically "
            "ranks candidate slots for Phase 09 without perturbing population, mobility, or baseline observations."
        )
    )
    candidate_slots: tuple[IncidentCandidateSlot, ...] = ()


class PrivateSimulationManifest(ContractModel):
    """Evaluation-only provenance and fingerprint manifest (never exposed to feature consumers)."""

    _evaluation_only: ClassVar[bool] = True

    config_id: str = Field(min_length=3, max_length=64)
    tenant_id: TenantId
    dataset_version_id: str = Field(min_length=3, max_length=64)
    local_timezone: str = Field(min_length=3, max_length=64)
    seeds: SimulationSeeds
    seed_bundle_id: str = Field(min_length=8, max_length=64)
    population_sha256: str = Field(min_length=64, max_length=64)
    truth_trajectories_sha256: str = Field(min_length=64, max_length=64)
    banking_handoff_sha256: str = Field(min_length=64, max_length=64)
    ordered_truth_sha256: str = Field(min_length=64, max_length=64)
    incident_plan_sha256: str = Field(min_length=64, max_length=64)
    customer_count: int = Field(ge=1)
    journey_count: int = Field(ge=0)
    session_count: int = Field(ge=0)
    truth_record_count: int = Field(ge=0)
    repeat_vpn_customer_count: int = Field(ge=0)
    low_history_customer_count: int = Field(ge=0)
    normal_traveler_customer_count: int = Field(ge=0)
    routine_change_customer_count: int = Field(ge=0)


class SimulationTruthBundle(ContractModel):
    """Complete evaluation-only ground truth bundle produced alongside observable simulation events."""

    _evaluation_only: ClassVar[bool] = True

    profiles: tuple[SimulatedCustomerProfile, ...]
    journeys: tuple[SimulatedJourneyTruth, ...]
    sessions: tuple[SimulatedSessionTruth, ...]
    truth_records: tuple[SimulationTruthRecord, ...]
    activity_slots: tuple[PlannedBankingActivitySlot, ...]
    incident_plan: IncidentSlotPlan
    private_manifest: PrivateSimulationManifest


def banking_handoff_digest(
    observed: ContractModel,
    profiles: tuple[SimulatedCustomerProfile, ...],
    sessions: tuple[SimulatedSessionTruth, ...],
    slots: tuple[PlannedBankingActivitySlot, ...],
    records: tuple[SimulationTruthRecord, ...],
) -> str:
    """Bind the offline stage inputs, including delivery times omitted from storage replay keys.

    This integrity check detects mixed fixtures inside the trusted evaluator. It does
    not authenticate untrusted submissions. Stream rows to avoid a second full dump.
    """
    digest = hashlib.sha256(b"private-simulation-handoff-v1")
    digest.update(observed.model_dump_json(exclude={"events", "event_fingerprints", "summary"}).encode())
    for batch in (observed.events, profiles, sessions, slots, records):
        digest.update(len(batch).to_bytes(8, "big"))
        for row in batch:
            digest.update(row.model_dump_json().encode())
            digest.update(b"\n")
    return digest.hexdigest()
