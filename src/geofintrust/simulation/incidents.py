"""Phase 09 controlled incidents, paired benign lookalikes and replayable catalogue.

Generates local synthetic v1 observable event fixtures paired with isolated,
evaluation-only event labels, incident labels, ``SimulationTruthRecord`` entries
and retrospective ``LaterOutcomeRecord`` outcomes covering all six required
incident families and comparable benign lookalikes:

  1. ``identity_compromise`` vs benign VPN / genuine device replacement
  2. ``suspicious_session`` (familiar device & familiar network) vs mobile carrier switch
  3. ``new_beneficiary_fraud`` (amount-matched & low-value probe) vs scheduled large expense
     & valid high-value purchase
  4. ``inconsistent_device_observations`` (concurrent incompatible physical signals)
     vs feasible regional/long-distance travel without fraud
  5. ``unusual_transfer_activity`` (distinct rapid suspicious requests) vs payment retry
     or delayed receipt
  6. ``coordinated_accounts`` (multi-account mule chain, reserved in ``unseen_holdout``)
     vs benign shared-gateway / peer transfer activity

SECURITY & TRUTH BOUNDARY:
- All label, provenance, catalogue, manifest, truth, and later-outcome models carry
  ``_evaluation_only = True`` and are rejected unconditionally by ``FeatureConsumerBoundary``.
- Observable outputs contain ONLY validated v1 ``AuthenticationEvent``, ``ObservationRecord``,
  and ``TransferIntentEvent`` records with opaque, non-leaking identifiers and zero scenario
  names, generator flags, seeds, future outcomes, or exact truth locations.
- Online/observable packages MUST NEVER import this module, and ``geofintrust.simulation``
  intentionally does NOT re-export it.
"""

from __future__ import annotations

import hashlib
import json
import random
from collections import Counter
from datetime import datetime, timedelta
from typing import ClassVar, Literal

from pydantic import Field, model_validator

from geofintrust.contracts.common import (
    ContractModel,
    EvidenceId,
    OpaqueRef,
    SourceId,
    TenantId,
    TraceId,
    UtcInstant,
    assert_no_secret_fields,
)
from geofintrust.contracts.events import (
    AuthenticationEvent,
    ObservationRecord,
    TransferIntentEvent,
)
from geofintrust.contracts.feature_boundary import FeatureConsumerBoundary
from geofintrust.contracts.truth import LaterOutcomeRecord, SimulationTruthRecord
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
from geofintrust.simulation.observations import (
    ObservationConfig,
    ObservationRun,
    simulate_observations,
)
from geofintrust.simulation.truth import (
    SimulatedCustomerProfile,
    SimulationTruthBundle,
)
from geofintrust.simulation.zones import ZoneCatalog, build_zone_catalog
from geofintrust.storage.fingerprint import canonical_payload_sha256

INCIDENT_MODEL_VERSION = "inc-1.0"
INCIDENT_GENERATOR_REVISION = "09"

IncidentObservableEvent = AuthenticationEvent | ObservationRecord | TransferIntentEvent

ThreatLabel = Literal[
    "identity_compromise",
    "suspicious_session",
    "new_beneficiary_fraud",
    "inconsistent_device_observations",
    "unusual_transfer_activity",
    "coordinated_accounts",
]

IncidentFamily = Literal[
    "identity_compromise",
    "suspicious_session",
    "new_beneficiary_fraud",
    "inconsistent_device_observations",
    "unusual_transfer_activity",
    "coordinated_accounts",
    "benign_lookalike",
]

PairRole = Literal["incident", "benign_lookalike"]
SeverityLevel = Literal["low", "medium", "high", "critical"]
EvaluationSplit = Literal["development", "validation", "unseen_holdout"]

ALL_PAIR_IDS: tuple[str, ...] = (
    "PAIR-01",
    "PAIR-02",
    "PAIR-03",
    "PAIR-04",
    "PAIR-05",
    "PAIR-06",
    "PAIR-07",
    "PAIR-08",
)


class IncidentConfig(ContractModel):
    """Bounded configuration for Phase 09 controlled incidents and benign counterexamples."""

    contract_version: Literal["inc-1.0"] = INCIDENT_MODEL_VERSION
    incident_seed: int = Field(default=909_009, ge=0, le=(1 << 63) - 1)
    source_auth: SourceId = "sim-auth"
    source_network: SourceId = "sim-network"
    source_sensor: SourceId = "sim-sensor"
    source_merchant: SourceId = "sim-merchant"
    source_processor: SourceId = "sim-processor"
    source_ledger: SourceId = "sim-ledger"
    issuer: str = Field(
        default="https://idp.synthetic.geofintrust.example",
        min_length=3,
        max_length=128,
    )
    include_unseen_holdout: bool = True
    enabled_pair_ids: tuple[str, ...] | None = None
    replicates_per_pair: int = Field(default=1, ge=1, le=20)
    max_events: int = Field(default=100_000, ge=10, le=500_000)

    @model_validator(mode="after")
    def _validate_pairs(self) -> IncidentConfig:
        if self.enabled_pair_ids is not None:
            if not self.enabled_pair_ids:
                raise ValueError("enabled_pair_ids cannot be empty when explicitly specified")
            if len(set(self.enabled_pair_ids)) != len(self.enabled_pair_ids):
                raise ValueError("enabled_pair_ids must not contain duplicates")
            unknown = sorted(set(self.enabled_pair_ids) - set(ALL_PAIR_IDS))
            if unknown:
                raise ValueError(f"Unknown incident pair IDs: {', '.join(unknown)}")
        return self


class IncidentObservableSummary(ContractModel):
    """Strictly observable-safe summary (zero scenario names, labels, flags, or seeds)."""

    contract_version: Literal["inc-1.0"] = INCIDENT_MODEL_VERSION
    config_id: str = Field(min_length=3, max_length=64)
    tenant_id: TenantId
    dataset_version_id: str = Field(min_length=3, max_length=64)
    total_events: int = Field(ge=0)
    counts_by_type: dict[str, int]
    counts_by_source: dict[str, int]
    auth_event_count: int = Field(ge=0)
    observation_event_count: int = Field(ge=0)
    transfer_event_count: int = Field(ge=0)
    distinct_subjects_observed: int = Field(ge=0)
    distinct_traces_observed: int = Field(ge=0)
    ordered_events_sha256: str = Field(min_length=64, max_length=64)


class ObservableIncidentOutput(ContractModel):
    """Validated observable-only Phase 09 event stream safe for FeatureConsumerBoundary."""

    contract_version: Literal["inc-1.0"] = INCIDENT_MODEL_VERSION
    config_id: str = Field(min_length=3, max_length=64)
    tenant_id: TenantId
    dataset_version_id: str = Field(min_length=3, max_length=64)
    window_start_utc: UtcInstant
    window_end_utc: UtcInstant
    events: tuple[IncidentObservableEvent, ...]
    fingerprints: tuple[EventFingerprintEntry, ...]
    ordered_events_sha256: str = Field(min_length=64, max_length=64)
    summary: IncidentObservableSummary


class LabelProvenance(ContractModel):
    """Evaluation-only provenance metadata attached to every event and incident label."""

    _evaluation_only: ClassVar[bool] = True

    generator_module: Literal["geofintrust.simulation.incidents"] = (
        "geofintrust.simulation.incidents"
    )
    generator_version: Literal["inc-1.0"] = INCIDENT_MODEL_VERSION
    generator_revision: Literal["09"] = INCIDENT_GENERATOR_REVISION
    catalogue_entry_id: EvidenceId
    scenario_name: str = Field(min_length=3, max_length=64)
    pair_id: EvidenceId
    pair_role: PairRole
    seed_domain: Literal["incident_selection"] = "incident_selection"
    seed_id: str = Field(min_length=8, max_length=64)
    generator_flag: Literal[
        "synthetic_controlled_incident",
        "synthetic_benign_counterexample",
    ]
    evaluation_split: EvaluationSplit
    derived_from_phase06_config_id: str = Field(min_length=3, max_length=64)
    derived_from_dataset_version_id: str = Field(min_length=3, max_length=64)


class EventLabelRecord(ContractModel):
    """Evaluation-only per-event ground-truth label with explicit time bounds and provenance."""

    _evaluation_only: ClassVar[bool] = True

    label_id: EvidenceId
    tenant_id: TenantId
    source: SourceId
    event_id: EvidenceId
    event_type: str = Field(min_length=3, max_length=64)
    subject_ref: OpaqueRef
    session_ref: OpaqueRef | None = None
    trace_id: TraceId
    incident_truth_id: EvidenceId | None = None
    catalogue_entry_id: EvidenceId
    threat_labels: tuple[ThreatLabel, ...] = ()
    is_compromised_truth: bool
    is_fraud_truth: bool
    label_window_start: UtcInstant
    label_window_end: UtcInstant
    effective_at: UtcInstant
    label_available_at: UtcInstant
    true_coordinate: Wgs84Coordinate
    true_municipality: str = Field(min_length=2, max_length=128)
    provenance: LabelProvenance

    @model_validator(mode="after")
    def _check_bounds(self) -> EventLabelRecord:
        if self.label_window_start > self.label_window_end:
            raise ValueError("label_window_start cannot exceed label_window_end")
        if not (self.label_window_start <= self.effective_at <= self.label_window_end):
            raise ValueError("effective_at must lie within [label_window_start, label_window_end]")
        if self.label_available_at <= self.label_window_end:
            raise ValueError("label_available_at must follow label_window_end")
        if len(set(self.threat_labels)) != len(self.threat_labels):
            raise ValueError("threat_labels must not contain duplicates")
        if self.provenance.pair_role == "benign_lookalike":
            if self.threat_labels or self.is_compromised_truth or self.is_fraud_truth:
                raise ValueError("Benign lookalike event labels cannot carry threat/fraud truth")
            if self.incident_truth_id is not None:
                raise ValueError("Benign lookalike event labels must not set incident_truth_id")
        else:
            if not self.threat_labels:
                raise ValueError("Controlled incident event labels require at least one threat label")
            if self.incident_truth_id is None:
                raise ValueError("Controlled incident event labels require incident_truth_id")
        assert_no_secret_fields(self.model_dump())
        return self


class IncidentLabelRecord(ContractModel):
    """Evaluation-only episode-level incident or benign-lookalike label with time bounds."""

    _evaluation_only: ClassVar[bool] = True

    incident_truth_id: EvidenceId
    catalogue_entry_id: EvidenceId
    tenant_id: TenantId
    pair_id: EvidenceId
    pair_role: PairRole
    primary_family: IncidentFamily
    threat_labels: tuple[ThreatLabel, ...] = ()
    severity: SeverityLevel
    subject_refs: tuple[OpaqueRef, ...] = Field(min_length=1)
    trace_ids: tuple[TraceId, ...] = Field(min_length=1)
    session_refs: tuple[OpaqueRef, ...] = Field(min_length=1)
    intent_refs: tuple[OpaqueRef, ...] = ()
    event_ids: tuple[EvidenceId, ...] = Field(min_length=1)
    window_start: UtcInstant
    window_end: UtcInstant
    adjudicated_at: UtcInstant
    is_compromised_truth: bool
    is_fraud_truth: bool
    has_concurrent_threat_labels: bool
    uses_familiar_device: bool
    has_low_value_suspicious_transfer: bool
    has_valid_high_value_purchase: bool
    has_travel_without_fraud: bool
    event_order_variant: str = Field(min_length=3, max_length=64)
    true_coordinates: tuple[Wgs84Coordinate, ...] = Field(min_length=1)
    provenance: LabelProvenance

    @model_validator(mode="after")
    def _check_invariants(self) -> IncidentLabelRecord:
        if self.window_start > self.window_end:
            raise ValueError("window_start cannot exceed window_end")
        if self.adjudicated_at <= self.window_end:
            raise ValueError("adjudicated_at must be strictly later than window_end")
        if len(set(self.threat_labels)) != len(self.threat_labels):
            raise ValueError("threat_labels must not contain duplicates")
        if len(set(self.event_ids)) != len(self.event_ids):
            raise ValueError("event_ids must not contain duplicates")
        if self.has_concurrent_threat_labels != (len(self.threat_labels) >= 2):
            raise ValueError("has_concurrent_threat_labels must match len(threat_labels) >= 2")
        if self.pair_role == "benign_lookalike":
            if self.primary_family != "benign_lookalike":
                raise ValueError("Benign lookalike primary_family must be 'benign_lookalike'")
            if self.threat_labels or self.is_compromised_truth or self.is_fraud_truth:
                raise ValueError("Benign lookalike cannot set threat labels or fraud/compromise truth")
        else:
            if self.primary_family == "benign_lookalike":
                raise ValueError("Controlled incident must use a malicious incident family")
            if not self.threat_labels or self.primary_family not in self.threat_labels:
                raise ValueError("primary_family must appear in threat_labels for controlled incidents")
            if not (self.is_compromised_truth or self.is_fraud_truth):
                raise ValueError("Controlled incident must set is_compromised_truth or is_fraud_truth")
        if self.primary_family == "coordinated_accounts" and len(set(self.subject_refs)) < 2:
            raise ValueError("coordinated_accounts incidents require at least two distinct subjects")
        assert_no_secret_fields(self.model_dump())
        return self


class CataloguePairSpec(ContractModel):
    """Evaluation-only pairing between a controlled incident and its plausible benign lookalike."""

    _evaluation_only: ClassVar[bool] = True

    pair_id: EvidenceId
    base_pair_code: str = Field(min_length=4, max_length=16)
    replicate_index: int = Field(ge=1)
    incident_family: ThreatLabel
    evaluation_split: EvaluationSplit
    incident_entry_id: EvidenceId
    benign_entry_id: EvidenceId
    incident_truth_id: EvidenceId
    benign_record_id: EvidenceId
    test_question: str = Field(min_length=8, max_length=256)
    incident_description: str = Field(min_length=8, max_length=256)
    benign_description: str = Field(min_length=8, max_length=256)


class IncidentCatalogue(ContractModel):
    """Evaluation-only replayable catalogue pairing incidents, lookalikes, truth and outcomes."""

    _evaluation_only: ClassVar[bool] = True

    catalogue_version: Literal["inc-1.0"] = INCIDENT_MODEL_VERSION
    config_id: str = Field(min_length=3, max_length=64)
    tenant_id: TenantId
    dataset_version_id: str = Field(min_length=3, max_length=64)
    incident_selection_seed: int
    incident_seed: int
    pairs: tuple[CataloguePairSpec, ...]
    incidents: tuple[IncidentLabelRecord, ...]
    event_labels: tuple[EventLabelRecord, ...]
    simulation_truth_records: tuple[SimulationTruthRecord, ...]
    later_outcomes: tuple[LaterOutcomeRecord, ...]
    catalogue_sha256: str = Field(min_length=64, max_length=64)


class IncidentTruthManifest(ContractModel):
    """Evaluation-only summary metrics quantifying coverage across families, pairs and splits."""

    _evaluation_only: ClassVar[bool] = True

    config_id: str = Field(min_length=3, max_length=64)
    tenant_id: TenantId
    dataset_version_id: str = Field(min_length=3, max_length=64)
    incident_selection_seed: int
    incident_seed: int
    pair_count: int = Field(ge=0)
    incident_episode_count: int = Field(ge=0)
    benign_lookalike_episode_count: int = Field(ge=0)
    family_counts: dict[str, int]
    threat_label_counts: dict[str, int]
    severity_counts: dict[str, int]
    evaluation_split_counts: dict[str, int]
    event_order_variant_counts: dict[str, int]
    concurrent_threat_episode_count: int = Field(ge=0)
    familiar_device_anomalous_session_count: int = Field(ge=0)
    low_value_suspicious_transfer_count: int = Field(ge=0)
    valid_high_value_purchase_count: int = Field(ge=0)
    travel_without_fraud_count: int = Field(ge=0)
    coordinated_accounts_episode_count: int = Field(ge=0)
    event_label_count: int = Field(ge=0)
    simulation_truth_count: int = Field(ge=0)
    later_outcome_count: int = Field(ge=0)
    catalogue_sha256: str = Field(min_length=64, max_length=64)
    event_labels_sha256: str = Field(min_length=64, max_length=64)


class IncidentRun(ContractModel):
    """Evaluation-only Phase 09 output pairing observable v1 events with isolated ground truth."""

    _evaluation_only: ClassVar[bool] = True

    observable: ObservableIncidentOutput
    catalogue: IncidentCatalogue
    truth_manifest: IncidentTruthManifest


def _digest_hex(*parts: str) -> str:
    raw = "\x1f".join(("geofintrust.inc.v1", *parts)).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _stream(seed_a: int, seed_b: int, *parts: str) -> random.Random:
    digest = hashlib.sha256(
        "\x1f".join(("geofintrust.inc.rng.v1", str(seed_a), str(seed_b), *parts)).encode("utf-8")
    ).digest()
    return random.Random(int.from_bytes(digest[:16], "big", signed=False))


def _canonical_json_sha256(obj: object) -> str:
    encoded = json.dumps(obj, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def validate_phase08_handoff(
    observed_phase06: ObservableSimulationOutput,
    truth_phase06: SimulationTruthBundle,
    banking_run: BankingRun,
    observation_run: ObservationRun,
) -> None:
    """Fail closed before synthesizing incidents if upstream Phase 06A/07/08 runs disagree."""
    validate_banking_run(observed_phase06, truth_phase06, banking_run)
    obs_out = observation_run.observable
    obs_manifest = observation_run.truth_manifest
    if (
        obs_out.tenant_id != observed_phase06.tenant_id
        or obs_out.config_id != observed_phase06.config_id
        or obs_out.dataset_version_id != observed_phase06.dataset_version_id
        or obs_out.window_start_utc != observed_phase06.window_start_utc
        or obs_out.window_end_utc != observed_phase06.window_end_utc
        or obs_manifest.tenant_id != observed_phase06.tenant_id
        or obs_manifest.config_id != observed_phase06.config_id
        or obs_manifest.dataset_version_id != observed_phase06.dataset_version_id
    ):
        raise ValueError("Mismatched Phase 08 observation scope")
    if len(obs_out.observations) != len(observation_run.truth_links):
        raise ValueError("Inconsistent Phase 08 observation and truth-link counts")
    truth_id_by_session = {
        slot.session_ref: slot.session_truth_id for slot in truth_phase06.activity_slots
    }
    obs_by_key = {(o.source, o.event_id): o for o in obs_out.observations}
    if len(obs_by_key) != len(obs_out.observations):
        raise ValueError("Duplicate observation keys in Phase 08 handoff")
    for link in observation_run.truth_links:
        obs_rec = obs_by_key.pop((link.source, link.event_id), None)
        if (
            obs_rec is None
            or obs_rec.tenant_id != observed_phase06.tenant_id
            or obs_rec.tenant_id != link.tenant_id
            or obs_rec.event_type != link.event_type
            or obs_rec.subject_ref != link.subject_ref
            or obs_rec.session_ref != link.session_ref
            or obs_rec.trace_id != link.trace_id
        ):
            raise ValueError("Phase 08 truth link does not match an emitted observation")
        expected_tid = truth_id_by_session.get(link.session_ref)
        if expected_tid is None or link.linked_truth_id != expected_tid:
            raise ValueError("Phase 08 truth link disagrees with Phase 06A session truth")


def _select_hub(
    by_id: dict[str, NetworkEndpointReference],
    preferred_ids: tuple[str, ...],
    rng: random.Random,
) -> NetworkEndpointReference:
    available = [by_id[eid] for eid in preferred_ids if eid in by_id]
    if available:
        return available[0]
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


def _zone_coord_for_municipality(
    catalog: ZoneCatalog,
    municipality: str,
    fallback_index: int = 0,
) -> tuple[Wgs84Coordinate, str]:
    zones = [z for z in catalog.zones if z.municipality_name == municipality]
    if zones:
        return zones[0].center, zones[0].municipality_name
    z = catalog.zones[fallback_index % len(catalog.zones)]
    return z.center, z.municipality_name


def _profile_home_coord(
    catalog: ZoneCatalog,
    profile: SimulatedCustomerProfile,
) -> tuple[Wgs84Coordinate, str]:
    zone = catalog.zones_by_id.get(profile.home_zone_id)
    if zone is not None:
        return zone.center, zone.municipality_name
    return _zone_coord_for_municipality(catalog, profile.home_municipality)


def _pick_subjects(
    profiles: tuple[SimulatedCustomerProfile, ...],
    truth_phase06: SimulationTruthBundle,
    rng: random.Random,
) -> list[SimulatedCustomerProfile]:
    """Deterministically rank profiles starting from Phase 06A incident_plan candidates."""
    by_subj = {p.subject_ref: p for p in profiles}
    ordered: list[SimulatedCustomerProfile] = []
    seen: set[str] = set()
    for slot in truth_phase06.incident_plan.candidate_slots:
        prof = by_subj.get(slot.subject_ref)
        if prof is not None and prof.subject_ref not in seen:
            ordered.append(prof)
            seen.add(prof.subject_ref)
    remaining = [p for p in profiles if p.subject_ref not in seen]
    rng.shuffle(remaining)
    ordered.extend(remaining)
    return ordered


def _enrolled_primary_device(profile: SimulatedCustomerProfile) -> str:
    for dev in profile.enrolled_devices:
        if dev.is_primary:
            return dev.device_ref
    return profile.enrolled_devices[0].device_ref


def _sensor_capable_device(profile: SimulatedCustomerProfile) -> str:
    for dev in profile.enrolled_devices:
        if dev.supports_physical_sensor:
            return dev.device_ref
    return profile.enrolled_devices[0].device_ref


def simulate_incidents(
    geo_service: GeographyService,
    observed_phase06: ObservableSimulationOutput,
    truth_phase06: SimulationTruthBundle,
    banking_run: BankingRun,
    observation_run: ObservationRun,
    config: IncidentConfig | None = None,
) -> IncidentRun:
    """Synthesize controlled incidents, paired benign lookalikes, and a replayable catalogue."""
    cfg = config or IncidentConfig()
    validate_phase08_handoff(observed_phase06, truth_phase06, banking_run, observation_run)

    if len(truth_phase06.profiles) < 3:
        raise ValueError("Phase 09 controlled incidents require at least 3 simulated customers")

    tenant = observed_phase06.tenant_id
    catalog: ZoneCatalog = build_zone_catalog(
        geo_service,
        dataset_version_id=observed_phase06.dataset_version_id,
    )
    if not catalog.network_endpoints or not catalog.zones:
        raise ValueError("Phase 05 geography requires regional zones and international endpoints")

    inc_sel_seed = truth_phase06.incident_plan.incident_selection_seed
    seed_id = f"INC-{_digest_hex(str(inc_sel_seed), str(cfg.incident_seed))[:16].upper()}"

    # Scope storage keys by all inputs that affect emitted observable payloads.
    # Operational ceilings (max_events) are intentionally excluded so raising a
    # budget reproduces identical observable keys and payloads.
    replay_scope = _digest_hex(
        INCIDENT_GENERATOR_REVISION,
        tenant,
        observed_phase06.config_id,
        observed_phase06.dataset_version_id,
        observed_phase06.ordered_events_sha256,
        str(banking_run.activity_seed),
        observation_run.observable.ordered_observations_sha256,
        str(inc_sel_seed),
        cfg.model_dump_json(exclude={"max_events"}),
    )

    plan_rng = _stream(inc_sel_seed, cfg.incident_seed, "subject_plan")
    ranked_profiles = _pick_subjects(truth_phase06.profiles, truth_phase06, plan_rng)
    accounts_by_subj = {acct.subject_ref: acct.account_ref for acct in banking_run.accounts}

    ep_by_id = catalog.network_endpoints_by_id
    places = catalog.places
    muenster_coord, muenster_muni = _zone_coord_for_municipality(catalog, "Münster", 0)
    dortmund_coord, dortmund_muni = _zone_coord_for_municipality(catalog, "Dortmund", -1)

    sg_hub = _select_hub(ep_by_id, ("NET-SG-SIN", "NET-CH-ZRH", "NET-NL-AMS"), plan_rng)
    zrh_hub = _select_hub(ep_by_id, ("NET-CH-ZRH", "NET-NL-AMS", "NET-DE-FRA"), plan_rng)
    ams_hub = _select_hub(ep_by_id, ("NET-NL-AMS", "NET-DE-FRA", "NET-GB-LON"), plan_rng)
    fra_hub = _select_hub(ep_by_id, ("NET-DE-FRA", "NET-NL-AMS", "NET-CH-ZRH"), plan_rng)

    # Determine active pairs respecting enabled_pair_ids and include_unseen_holdout
    pair_splits: dict[str, EvaluationSplit] = {
        "PAIR-01": "development",
        "PAIR-02": "development",
        "PAIR-03": "development",
        "PAIR-04": "development",
        "PAIR-05": "validation",
        "PAIR-06": "validation",
        "PAIR-07": "validation",
        "PAIR-08": "unseen_holdout",
    }
    requested_pairs = cfg.enabled_pair_ids if cfg.enabled_pair_ids is not None else ALL_PAIR_IDS
    active_pair_codes = tuple(
        pid
        for pid in requested_pairs
        if cfg.include_unseen_holdout or pair_splits[pid] != "unseen_holdout"
    )
    if not active_pair_codes:
        raise ValueError("No incident pairs active after applying evaluation split filter")

    window_start = observed_phase06.window_start_utc
    window_end = observed_phase06.window_end_utc
    span_seconds = max(3_600, int((window_end - window_start).total_seconds()))

    all_events: list[IncidentObservableEvent] = []
    all_event_labels: list[EventLabelRecord] = []
    all_incidents: list[IncidentLabelRecord] = []
    all_pairs: list[CataloguePairSpec] = []
    all_sim_truth: list[SimulationTruthRecord] = []
    all_later_outcomes: list[LaterOutcomeRecord] = []

    # Opaque identifier factories (strictly free of scenario/label leakage!)
    def _opaque_event_id(ev_class: Literal["A", "O", "T"], entry_key: str, step: int) -> str:
        tok = _digest_hex(replay_scope, "ev", entry_key, str(step))[:24].upper()
        return f"EV-P09-{ev_class}-{tok}"

    def _opaque_session(entry_key: str, tag: str) -> str:
        return f"SE-{_digest_hex(replay_scope, 'se', entry_key, tag)[:32].upper()}"

    def _opaque_trace(entry_key: str, tag: str) -> str:
        return f"TR-SIM-{_digest_hex(replay_scope, 'tr', entry_key, tag)[:32].upper()}"

    def _opaque_intent(entry_key: str, tag: str) -> tuple[str, str]:
        base = _digest_hex(replay_scope, "in", entry_key, tag)[:32].upper()
        return f"INT-{base}", f"REQ-{base}"

    def _opaque_payee(entry_key: str, tag: str) -> str:
        return f"PAYEE-{_digest_hex(replay_scope, 'py', entry_key, tag)[:12].upper()}"

    def _opaque_merchant(entry_key: str, tag: str) -> str:
        return f"MERCH-{_digest_hex(replay_scope, 'mc', entry_key, tag)[:12].upper()}"

    def _opaque_device(entry_key: str, tag: str) -> str:
        return f"DEV-{_digest_hex(replay_scope, 'dv', entry_key, tag)[:12].upper()}"

    def _private_id(prefix: str, *parts: str) -> str:
        return f"{prefix}-{_digest_hex(replay_scope, 'priv', *parts)[:20].upper()}"

    def _episode_base_time(pair_idx: int, role_offset: int, rep_idx: int, night: bool = False) -> datetime:
        # Place episodes deterministically inside [window_start + 4h, window_end - 4h]
        # while staying strictly inside the simulation window.
        usable = max(7_200, span_seconds - 28_800)
        slot_frac = ((pair_idx * 3 + role_offset + rep_idx * 7) % 29) / 29.0
        base = window_start + timedelta(seconds=14_400 + int(usable * slot_frac))
        if night:
            # Shift to nocturnal 02:15 UTC within the same day (clamped to window)
            candidate = base.replace(hour=2, minute=15, second=0, microsecond=0)
            if candidate < window_start + timedelta(hours=1):
                candidate = candidate + timedelta(days=1)
            if candidate < window_end - timedelta(hours=2):
                base = candidate
        return min(base, window_end - timedelta(hours=2))

    def _record_episode(
        *,
        pair_id: str,
        catalogue_entry_id: str,
        incident_truth_id: str,
        scenario_name: str,
        pair_role: PairRole,
        primary_family: IncidentFamily,
        threat_labels: tuple[ThreatLabel, ...],
        severity: SeverityLevel,
        evaluation_split: EvaluationSplit,
        event_order_variant: str,
        uses_familiar_device: bool,
        has_low_value_suspicious_transfer: bool,
        has_valid_high_value_purchase: bool,
        has_travel_without_fraud: bool,
        is_compromised_truth: bool,
        is_fraud_truth: bool,
        episode_events: list[tuple[IncidentObservableEvent, Wgs84Coordinate, str]],
        outcome_label: Literal["legitimate", "fraud", "compromise"],
        dispute_window_days: int,
        adjudication_delay_hours: int,
    ) -> None:
        if len(all_events) + len(episode_events) > cfg.max_events:
            raise SimulationBudgetExceededError(
                f"Phase 09 incident event budget ({cfg.max_events}) exceeded"
            )
        prov = LabelProvenance(
            catalogue_entry_id=catalogue_entry_id,
            scenario_name=scenario_name,
            pair_id=pair_id,
            pair_role=pair_role,
            seed_id=seed_id,
            generator_flag=(
                "synthetic_controlled_incident"
                if pair_role == "incident"
                else "synthetic_benign_counterexample"
            ),
            evaluation_split=evaluation_split,
            derived_from_phase06_config_id=observed_phase06.config_id,
            derived_from_dataset_version_id=observed_phase06.dataset_version_id,
        )

        ep_window_start = min(ev.occurred_at for ev, _, _ in episode_events)
        ep_window_end = max(ev.occurred_at for ev, _, _ in episode_events)
        max_avail = max(ev.available_at for ev, _, _ in episode_events)
        adjudicated_at = max(ep_window_end, max_avail) + timedelta(hours=adjudication_delay_hours)

        subj_refs = tuple(dict.fromkeys(ev.subject_ref for ev, _, _ in episode_events))
        trace_ids = tuple(dict.fromkeys(ev.trace_id for ev, _, _ in episode_events))
        sess_refs = tuple(
            dict.fromkeys(
                ev.session_ref for ev, _, _ in episode_events if ev.session_ref is not None
            )
        )
        intent_refs = tuple(
            dict.fromkeys(
                ev.intent_ref
                for ev, _, _ in episode_events
                if isinstance(ev, TransferIntentEvent)
            )
        )
        event_ids = tuple(ev.event_id for ev, _, _ in episode_events)

        unique_coords: list[Wgs84Coordinate] = []
        seen_coord_keys: set[tuple[float, float]] = set()
        for _, coord, _ in episode_events:
            ck = (coord.longitude, coord.latitude)
            if ck not in seen_coord_keys:
                seen_coord_keys.add(ck)
                unique_coords.append(coord)

        for idx, (ev, true_coord, true_muni) in enumerate(episode_events):
            all_events.append(ev)
            all_event_labels.append(
                EventLabelRecord(
                    label_id=_private_id("EVLBL", catalogue_entry_id, str(idx)),
                    tenant_id=tenant,
                    source=ev.source,
                    event_id=ev.event_id,
                    event_type=ev.event_type,
                    subject_ref=ev.subject_ref,
                    session_ref=ev.session_ref,
                    trace_id=ev.trace_id,
                    incident_truth_id=incident_truth_id if pair_role == "incident" else None,
                    catalogue_entry_id=catalogue_entry_id,
                    threat_labels=threat_labels,
                    is_compromised_truth=is_compromised_truth,
                    is_fraud_truth=is_fraud_truth,
                    label_window_start=ep_window_start,
                    label_window_end=ep_window_end,
                    effective_at=ev.occurred_at,
                    label_available_at=adjudicated_at,
                    true_coordinate=true_coord,
                    true_municipality=true_muni,
                    provenance=prov,
                )
            )

        all_incidents.append(
            IncidentLabelRecord(
                incident_truth_id=incident_truth_id,
                catalogue_entry_id=catalogue_entry_id,
                tenant_id=tenant,
                pair_id=pair_id,
                pair_role=pair_role,
                primary_family=primary_family,
                threat_labels=threat_labels,
                severity=severity,
                subject_refs=subj_refs,
                trace_ids=trace_ids,
                session_refs=sess_refs,
                intent_refs=intent_refs,
                event_ids=event_ids,
                window_start=ep_window_start,
                window_end=ep_window_end,
                adjudicated_at=adjudicated_at,
                is_compromised_truth=is_compromised_truth,
                is_fraud_truth=is_fraud_truth,
                has_concurrent_threat_labels=len(threat_labels) >= 2,
                uses_familiar_device=uses_familiar_device,
                has_low_value_suspicious_transfer=has_low_value_suspicious_transfer,
                has_valid_high_value_purchase=has_valid_high_value_purchase,
                has_travel_without_fraud=has_travel_without_fraud,
                event_order_variant=event_order_variant,
                true_coordinates=tuple(unique_coords),
                provenance=prov,
            )
        )

        # Emit one SimulationTruthRecord per participating subject in the episode
        # (insertable directly into research_truth.simulation_truth by gft_eval_role)
        first_by_subj: dict[str, tuple[datetime, Wgs84Coordinate]] = {}
        for ev, true_coord, _ in episode_events:
            first_by_subj.setdefault(ev.subject_ref, (ev.occurred_at, true_coord))
        for subj_ref, (clk, coord) in first_by_subj.items():
            all_sim_truth.append(
                SimulationTruthRecord(
                    truth_id=_private_id("TRUTH-P09", catalogue_entry_id, subj_ref),
                    tenant_id=tenant,
                    subject_ref=subj_ref,
                    simulator_clock=clk,
                    seed_id=seed_id,
                    scenario_name=scenario_name[:64],
                    is_compromised_truth=is_compromised_truth,
                    is_fraud_truth=is_fraud_truth,
                    true_longitude=coord.longitude,
                    true_latitude=coord.latitude,
                    incident_truth_id=incident_truth_id if pair_role == "incident" else None,
                )
            )

        # Emit one retrospective LaterOutcomeRecord per distinct transfer intent
        # (strictly unavailable before adjudicated_at; insertable by gft_eval_role)
        seen_intents: set[str] = set()
        for ev, _, _ in episode_events:
            if isinstance(ev, TransferIntentEvent) and ev.intent_ref not in seen_intents:
                seen_intents.add(ev.intent_ref)
                all_later_outcomes.append(
                    LaterOutcomeRecord(
                        outcome_id=_private_id("OUT-P09", catalogue_entry_id, ev.intent_ref),
                        tenant_id=tenant,
                        subject_ref=ev.subject_ref,
                        intent_ref=ev.intent_ref,
                        source="sim-adjudication",
                        effective_at=ev.occurred_at,
                        observed_at=adjudicated_at,
                        label=outcome_label,
                        label_confidence=0.96 if pair_role == "incident" else 0.98,
                        dispute_window_days=dispute_window_days,
                    )
                )

    # Helper to pick distinct customer profiles deterministically per pair/replicate
    vpn_profiles = [p for p in ranked_profiles if p.is_repeat_vpn_user] or ranked_profiles
    mobile_profiles = [
        p for p in ranked_profiles if any(d.supports_physical_sensor for d in p.enrolled_devices)
    ] or ranked_profiles

    def _pick_profile(pool: list[SimulatedCustomerProfile], offset: int) -> SimulatedCustomerProfile:
        return pool[offset % len(pool)]

    # ------------------------------------------------------------------
    # Build each configured experimental pair (controlled incident + benign lookalike)
    # ------------------------------------------------------------------
    for rep_idx in range(1, cfg.replicates_per_pair + 1):
        for p_idx, base_pair in enumerate(active_pair_codes):
            pair_rng = _stream(inc_sel_seed, cfg.incident_seed, base_pair, str(rep_idx))
            pair_id = base_pair if cfg.replicates_per_pair == 1 else f"{base_pair}-R{rep_idx:02d}"
            split = pair_splits[base_pair]

            inc_entry_id = f"CAT-{pair_id}-INC"
            ben_entry_id = f"CAT-{pair_id}-BEN"
            inc_truth_id = _private_id("INC-P09", pair_id, "incident")
            ben_record_id = _private_id("BEN-P09", pair_id, "benign")

            if base_pair == "PAIR-01":
                # --------------------------------------------------------------
                # PAIR-01: identity_compromise (VPN + unapproved device + recovery)
                #       vs benign VPN user on enrolled device
                # --------------------------------------------------------------
                p_inc = _pick_profile(vpn_profiles, rep_idx * 2)
                p_ben = _pick_profile(vpn_profiles, rep_idx * 2 + 1)
                c_inc, m_inc = _profile_home_coord(catalog, p_inc)
                c_ben, m_ben = _profile_home_coord(catalog, p_ben)

                # Malicious: identity_compromise + concurrent new_beneficiary_fraud
                t0 = _episode_base_time(p_idx, 0, rep_idx)
                sess_i = _opaque_session(inc_entry_id, "s1")
                trace_i = _opaque_trace(inc_entry_id, "t1")
                dev_unapproved = _opaque_device(inc_entry_id, "d1")
                intent_i, idem_i = _opaque_intent(inc_entry_id, "x1")
                payee_i = _opaque_payee(inc_entry_id, "p1")
                amt_i = 215_000 + pair_rng.randint(0, 15_000)

                inc_events: list[tuple[IncidentObservableEvent, Wgs84Coordinate, str]] = [
                    (
                        AuthenticationEvent(
                            tenant_id=tenant,
                            source=cfg.source_auth,
                            event_id=_opaque_event_id("A", inc_entry_id, 1),
                            event_type="auth.recovery_completed",
                            occurred_at=t0,
                            received_at=t0 + timedelta(seconds=3),
                            available_at=t0 + timedelta(seconds=8),
                            trace_id=trace_i,
                            issuer=cfg.issuer,
                            subject_ref=p_inc.subject_ref,
                            session_ref=sess_i,
                            verification_class="aal1",
                            result="succeeded",
                            observed_device_ref=dev_unapproved,
                            mfa_fresh=False,
                        ),
                        c_inc,
                        m_inc,
                    ),
                    (
                        AuthenticationEvent(
                            tenant_id=tenant,
                            source=cfg.source_auth,
                            event_id=_opaque_event_id("A", inc_entry_id, 2),
                            event_type="auth.login",
                            occurred_at=t0 + timedelta(seconds=12),
                            received_at=t0 + timedelta(seconds=15),
                            available_at=t0 + timedelta(seconds=19),
                            trace_id=trace_i,
                            issuer=cfg.issuer,
                            subject_ref=p_inc.subject_ref,
                            session_ref=sess_i,
                            verification_class="aal1",
                            result="succeeded",
                            observed_device_ref=dev_unapproved,
                            mfa_fresh=False,
                        ),
                        c_inc,
                        m_inc,
                    ),
                    (
                        ObservationRecord(
                            tenant_id=tenant,
                            source=cfg.source_network,
                            event_id=_opaque_event_id("O", inc_entry_id, 3),
                            event_type="network.endpoint",
                            occurred_at=t0 + timedelta(seconds=14),
                            received_at=t0 + timedelta(seconds=21),
                            available_at=t0 + timedelta(seconds=28),
                            trace_id=trace_i,
                            subject_ref=p_inc.subject_ref,
                            session_ref=sess_i,
                            observed_device_ref=dev_unapproved,
                            endpoint_label=sg_hub.label,
                            proxy_signal="confirmed",
                            longitude=sg_hub.coordinate.longitude,
                            latitude=sg_hub.coordinate.latitude,
                            precision_meters=sg_hub.representative_uncertainty_meters,
                            confidence=0.72,
                            physical_position_established=False,
                        ),
                        c_inc,
                        m_inc,
                    ),
                    (
                        ObservationRecord(
                            tenant_id=tenant,
                            source=cfg.source_sensor,
                            event_id=_opaque_event_id("O", inc_entry_id, 4),
                            event_type="physical.estimate",
                            occurred_at=t0 + timedelta(seconds=16),
                            received_at=t0 + timedelta(seconds=22),
                            available_at=t0 + timedelta(seconds=26),
                            trace_id=trace_i,
                            subject_ref=p_inc.subject_ref,
                            session_ref=sess_i,
                            observed_device_ref=dev_unapproved,
                            endpoint_label=None,
                            proxy_signal="none",
                            longitude=None,
                            latitude=None,
                            precision_meters=None,
                            confidence=None,
                            physical_position_established=False,
                        ),
                        c_inc,
                        m_inc,
                    ),
                    (
                        TransferIntentEvent(
                            tenant_id=tenant,
                            source=cfg.source_ledger,
                            event_id=_opaque_event_id("T", inc_entry_id, 5),
                            event_type="transfer.requested",
                            occurred_at=t0 + timedelta(seconds=45),
                            received_at=t0 + timedelta(seconds=48),
                            available_at=t0 + timedelta(seconds=52),
                            trace_id=trace_i,
                            subject_ref=p_inc.subject_ref,
                            session_ref=sess_i,
                            account_ref=accounts_by_subj[p_inc.subject_ref],
                            beneficiary_ref=payee_i,
                            intent_ref=intent_i,
                            intent_version=1,
                            amount_minor=amt_i,
                            currency="EUR",
                            channel="web",
                            idempotency_key=idem_i,
                            expires_at=t0 + timedelta(minutes=6),
                            new_beneficiary=True,
                        ),
                        c_inc,
                        m_inc,
                    ),
                    (
                        TransferIntentEvent(
                            tenant_id=tenant,
                            source=cfg.source_ledger,
                            event_id=_opaque_event_id("T", inc_entry_id, 6),
                            event_type="transfer.posted",
                            occurred_at=t0 + timedelta(seconds=55),
                            received_at=t0 + timedelta(seconds=58),
                            available_at=t0 + timedelta(seconds=64),
                            trace_id=trace_i,
                            subject_ref=p_inc.subject_ref,
                            session_ref=sess_i,
                            account_ref=accounts_by_subj[p_inc.subject_ref],
                            beneficiary_ref=payee_i,
                            intent_ref=intent_i,
                            intent_version=1,
                            amount_minor=amt_i,
                            currency="EUR",
                            channel="web",
                            idempotency_key=idem_i,
                            expires_at=t0 + timedelta(minutes=6),
                            new_beneficiary=True,
                        ),
                        c_inc,
                        m_inc,
                    ),
                ]
                _record_episode(
                    pair_id=pair_id,
                    catalogue_entry_id=inc_entry_id,
                    incident_truth_id=inc_truth_id,
                    scenario_name="p09_identity_compromise_vpn_recovery",
                    pair_role="incident",
                    primary_family="identity_compromise",
                    threat_labels=("identity_compromise", "new_beneficiary_fraud"),
                    severity="critical",
                    evaluation_split=split,
                    event_order_variant="recovery_then_login_then_transfer",
                    uses_familiar_device=False,
                    has_low_value_suspicious_transfer=False,
                    has_valid_high_value_purchase=False,
                    has_travel_without_fraud=False,
                    is_compromised_truth=True,
                    is_fraud_truth=True,
                    episode_events=inc_events,
                    outcome_label="compromise",
                    dispute_window_days=45,
                    adjudication_delay_hours=24,
                )

                # Benign lookalike: legitimate VPN user on enrolled device with fresh MFA
                tb = _episode_base_time(p_idx, 1, rep_idx)
                sess_b = _opaque_session(ben_entry_id, "s1")
                trace_b = _opaque_trace(ben_entry_id, "t1")
                dev_enrolled = _enrolled_primary_device(p_ben)
                intent_b, idem_b = _opaque_intent(ben_entry_id, "x1")
                payee_b = _opaque_payee(ben_entry_id, "p1")
                amt_b = 185_000 + pair_rng.randint(0, 15_000)

                ben_events: list[tuple[IncidentObservableEvent, Wgs84Coordinate, str]] = [
                    (
                        AuthenticationEvent(
                            tenant_id=tenant,
                            source=cfg.source_auth,
                            event_id=_opaque_event_id("A", ben_entry_id, 1),
                            event_type="auth.login",
                            occurred_at=tb,
                            received_at=tb + timedelta(seconds=2),
                            available_at=tb + timedelta(seconds=5),
                            trace_id=trace_b,
                            issuer=cfg.issuer,
                            subject_ref=p_ben.subject_ref,
                            session_ref=sess_b,
                            verification_class="aal2",
                            result="succeeded",
                            observed_device_ref=dev_enrolled,
                            mfa_fresh=True,
                        ),
                        c_ben,
                        m_ben,
                    ),
                    (
                        ObservationRecord(
                            tenant_id=tenant,
                            source=cfg.source_network,
                            event_id=_opaque_event_id("O", ben_entry_id, 2),
                            event_type="network.endpoint",
                            occurred_at=tb + timedelta(seconds=3),
                            received_at=tb + timedelta(seconds=9),
                            available_at=tb + timedelta(seconds=14),
                            trace_id=trace_b,
                            subject_ref=p_ben.subject_ref,
                            session_ref=sess_b,
                            observed_device_ref=dev_enrolled,
                            endpoint_label=sg_hub.label,
                            proxy_signal="confirmed",
                            longitude=sg_hub.coordinate.longitude,
                            latitude=sg_hub.coordinate.latitude,
                            precision_meters=sg_hub.representative_uncertainty_meters,
                            confidence=0.74,
                            physical_position_established=False,
                        ),
                        c_ben,
                        m_ben,
                    ),
                    (
                        ObservationRecord(
                            tenant_id=tenant,
                            source=cfg.source_sensor,
                            event_id=_opaque_event_id("O", ben_entry_id, 3),
                            event_type="physical.estimate",
                            occurred_at=tb + timedelta(seconds=5),
                            received_at=tb + timedelta(seconds=10),
                            available_at=tb + timedelta(seconds=15),
                            trace_id=trace_b,
                            subject_ref=p_ben.subject_ref,
                            session_ref=sess_b,
                            observed_device_ref=dev_enrolled,
                            endpoint_label=None,
                            proxy_signal="none",
                            longitude=None,
                            latitude=None,
                            precision_meters=None,
                            confidence=None,
                            physical_position_established=False,
                        ),
                        c_ben,
                        m_ben,
                    ),
                    (
                        AuthenticationEvent(
                            tenant_id=tenant,
                            source=cfg.source_auth,
                            event_id=_opaque_event_id("A", ben_entry_id, 4),
                            event_type="auth.step_up",
                            occurred_at=tb + timedelta(seconds=25),
                            received_at=tb + timedelta(seconds=28),
                            available_at=tb + timedelta(seconds=31),
                            trace_id=trace_b,
                            issuer=cfg.issuer,
                            subject_ref=p_ben.subject_ref,
                            session_ref=sess_b,
                            verification_class="aal2",
                            result="succeeded",
                            observed_device_ref=dev_enrolled,
                            mfa_fresh=True,
                        ),
                        c_ben,
                        m_ben,
                    ),
                    (
                        TransferIntentEvent(
                            tenant_id=tenant,
                            source=cfg.source_ledger,
                            event_id=_opaque_event_id("T", ben_entry_id, 5),
                            event_type="transfer.requested",
                            occurred_at=tb + timedelta(seconds=40),
                            received_at=tb + timedelta(seconds=42),
                            available_at=tb + timedelta(seconds=45),
                            trace_id=trace_b,
                            subject_ref=p_ben.subject_ref,
                            session_ref=sess_b,
                            account_ref=accounts_by_subj[p_ben.subject_ref],
                            beneficiary_ref=payee_b,
                            intent_ref=intent_b,
                            intent_version=1,
                            amount_minor=amt_b,
                            currency="EUR",
                            channel="web",
                            idempotency_key=idem_b,
                            expires_at=tb + timedelta(minutes=6),
                            new_beneficiary=False,
                        ),
                        c_ben,
                        m_ben,
                    ),
                    (
                        TransferIntentEvent(
                            tenant_id=tenant,
                            source=cfg.source_ledger,
                            event_id=_opaque_event_id("T", ben_entry_id, 6),
                            event_type="transfer.posted",
                            occurred_at=tb + timedelta(seconds=48),
                            received_at=tb + timedelta(seconds=50),
                            available_at=tb + timedelta(seconds=54),
                            trace_id=trace_b,
                            subject_ref=p_ben.subject_ref,
                            session_ref=sess_b,
                            account_ref=accounts_by_subj[p_ben.subject_ref],
                            beneficiary_ref=payee_b,
                            intent_ref=intent_b,
                            intent_version=1,
                            amount_minor=amt_b,
                            currency="EUR",
                            channel="web",
                            idempotency_key=idem_b,
                            expires_at=tb + timedelta(minutes=6),
                            new_beneficiary=False,
                        ),
                        c_ben,
                        m_ben,
                    ),
                ]
                _record_episode(
                    pair_id=pair_id,
                    catalogue_entry_id=ben_entry_id,
                    incident_truth_id=ben_record_id,
                    scenario_name="p09_benign_vpn_enrolled_device",
                    pair_role="benign_lookalike",
                    primary_family="benign_lookalike",
                    threat_labels=(),
                    severity="low",
                    evaluation_split=split,
                    event_order_variant="auth_then_network_then_step_up_transfer",
                    uses_familiar_device=True,
                    has_low_value_suspicious_transfer=False,
                    has_valid_high_value_purchase=False,
                    has_travel_without_fraud=False,
                    is_compromised_truth=False,
                    is_fraud_truth=False,
                    episode_events=ben_events,
                    outcome_label="legitimate",
                    dispute_window_days=30,
                    adjudication_delay_hours=36,
                )
                all_pairs.append(
                    CataloguePairSpec(
                        pair_id=pair_id,
                        base_pair_code=base_pair,
                        replicate_index=rep_idx,
                        incident_family="identity_compromise",
                        evaluation_split=split,
                        incident_entry_id=inc_entry_id,
                        benign_entry_id=ben_entry_id,
                        incident_truth_id=inc_truth_id,
                        benign_record_id=ben_record_id,
                        test_question="Is reduced location confidence handled without automatic trust when comparing benign VPN use with unauthorized VPN compromise?",
                        incident_description="Unauthorized account recovery and login from an unapproved device via commercial VPN exit without physical signal, followed by a new-beneficiary transfer.",
                        benign_description="Legitimate customer enables a commercial VPN on an enrolled device with fresh MFA and absent GPS, then completes a routine payment.",
                    )
                )

            elif base_pair == "PAIR-02":
                # --------------------------------------------------------------
                # PAIR-02: identity_compromise (unapproved device in compromised session)
                #       vs genuine device replacement
                # --------------------------------------------------------------
                p_inc = _pick_profile(ranked_profiles, rep_idx * 3 + 2)
                p_ben = _pick_profile(ranked_profiles, rep_idx * 3 + 3)
                c_inc, m_inc = _profile_home_coord(catalog, p_inc)
                c_ben, m_ben = _profile_home_coord(catalog, p_ben)
                isp_ben = catalog.isp_for_municipality(m_ben)

                t0 = _episode_base_time(p_idx, 0, rep_idx)
                sess_i = _opaque_session(inc_entry_id, "s1")
                trace_i = _opaque_trace(inc_entry_id, "t1")
                dev_bad = _opaque_device(inc_entry_id, "d1")
                dev_victim = _enrolled_primary_device(p_inc)
                intent_i, idem_i = _opaque_intent(inc_entry_id, "x1")
                payee_i = _opaque_payee(inc_entry_id, "p1")
                amt_i = 92_000 + pair_rng.randint(0, 8_000)

                inc_events = [
                    (
                        AuthenticationEvent(
                            tenant_id=tenant,
                            source=cfg.source_auth,
                            event_id=_opaque_event_id("A", inc_entry_id, 1),
                            event_type="auth.login",
                            occurred_at=t0,
                            received_at=t0 + timedelta(seconds=2),
                            available_at=t0 + timedelta(seconds=5),
                            trace_id=trace_i,
                            issuer=cfg.issuer,
                            subject_ref=p_inc.subject_ref,
                            session_ref=sess_i,
                            verification_class="aal1",
                            result="failed",
                            observed_device_ref=dev_bad,
                            mfa_fresh=False,
                        ),
                        c_inc,
                        m_inc,
                    ),
                    (
                        AuthenticationEvent(
                            tenant_id=tenant,
                            source=cfg.source_auth,
                            event_id=_opaque_event_id("A", inc_entry_id, 2),
                            event_type="auth.login",
                            occurred_at=t0 + timedelta(seconds=18),
                            received_at=t0 + timedelta(seconds=20),
                            available_at=t0 + timedelta(seconds=24),
                            trace_id=trace_i,
                            issuer=cfg.issuer,
                            subject_ref=p_inc.subject_ref,
                            session_ref=sess_i,
                            verification_class="aal1",
                            result="succeeded",
                            observed_device_ref=dev_bad,
                            mfa_fresh=False,
                        ),
                        c_inc,
                        m_inc,
                    ),
                    (
                        ObservationRecord(
                            tenant_id=tenant,
                            source=cfg.source_network,
                            event_id=_opaque_event_id("O", inc_entry_id, 3),
                            event_type="network.endpoint",
                            occurred_at=t0 + timedelta(seconds=20),
                            received_at=t0 + timedelta(seconds=25),
                            available_at=t0 + timedelta(seconds=31),
                            trace_id=trace_i,
                            subject_ref=p_inc.subject_ref,
                            session_ref=sess_i,
                            observed_device_ref=dev_bad,
                            endpoint_label=zrh_hub.label,
                            proxy_signal="possible",
                            longitude=zrh_hub.coordinate.longitude,
                            latitude=zrh_hub.coordinate.latitude,
                            precision_meters=zrh_hub.representative_uncertainty_meters,
                            confidence=0.68,
                            physical_position_established=False,
                        ),
                        c_inc,
                        m_inc,
                    ),
                    (
                        ObservationRecord(
                            tenant_id=tenant,
                            source=cfg.source_sensor,
                            event_id=_opaque_event_id("O", inc_entry_id, 4),
                            event_type="physical.estimate",
                            occurred_at=t0 + timedelta(seconds=22),
                            received_at=t0 + timedelta(seconds=27),
                            available_at=t0 + timedelta(seconds=33),
                            trace_id=trace_i,
                            subject_ref=p_inc.subject_ref,
                            session_ref=sess_i,
                            observed_device_ref=dev_victim,
                            endpoint_label=None,
                            proxy_signal="none",
                            longitude=c_inc.longitude,
                            latitude=c_inc.latitude,
                            precision_meters=65.0,
                            confidence=0.91,
                            physical_position_established=True,
                        ),
                        c_inc,
                        m_inc,
                    ),
                    (
                        TransferIntentEvent(
                            tenant_id=tenant,
                            source=cfg.source_ledger,
                            event_id=_opaque_event_id("T", inc_entry_id, 5),
                            event_type="transfer.requested",
                            occurred_at=t0 + timedelta(seconds=42),
                            received_at=t0 + timedelta(seconds=44),
                            available_at=t0 + timedelta(seconds=49),
                            trace_id=trace_i,
                            subject_ref=p_inc.subject_ref,
                            session_ref=sess_i,
                            account_ref=accounts_by_subj[p_inc.subject_ref],
                            beneficiary_ref=payee_i,
                            intent_ref=intent_i,
                            intent_version=1,
                            amount_minor=amt_i,
                            currency="EUR",
                            channel="mobile",
                            idempotency_key=idem_i,
                            expires_at=t0 + timedelta(minutes=5),
                            new_beneficiary=True,
                        ),
                        c_inc,
                        m_inc,
                    ),
                ]
                _record_episode(
                    pair_id=pair_id,
                    catalogue_entry_id=inc_entry_id,
                    incident_truth_id=inc_truth_id,
                    scenario_name="p09_unapproved_device_compromised_session",
                    pair_role="incident",
                    primary_family="identity_compromise",
                    threat_labels=("identity_compromise", "inconsistent_device_observations"),
                    severity="high",
                    evaluation_split=split,
                    event_order_variant="failed_login_then_succeeded_conflicting_device",
                    uses_familiar_device=False,
                    has_low_value_suspicious_transfer=False,
                    has_valid_high_value_purchase=False,
                    has_travel_without_fraud=False,
                    is_compromised_truth=True,
                    is_fraud_truth=False,
                    episode_events=inc_events,
                    outcome_label="compromise",
                    dispute_window_days=30,
                    adjudication_delay_hours=24,
                )

                # Benign lookalike: genuine device replacement with fresh aal3 step-up & consistent local GPS
                tb = _episode_base_time(p_idx, 1, rep_idx)
                sess_b = _opaque_session(ben_entry_id, "s1")
                trace_b = _opaque_trace(ben_entry_id, "t1")
                dev_replaced = _opaque_device(ben_entry_id, "d1")
                intent_b, idem_b = _opaque_intent(ben_entry_id, "x1")
                payee_b = _opaque_payee(ben_entry_id, "p1")
                amt_b = 88_500 + pair_rng.randint(0, 8_000)

                ben_events = [
                    (
                        AuthenticationEvent(
                            tenant_id=tenant,
                            source=cfg.source_auth,
                            event_id=_opaque_event_id("A", ben_entry_id, 1),
                            event_type="auth.login",
                            occurred_at=tb,
                            received_at=tb + timedelta(seconds=2),
                            available_at=tb + timedelta(seconds=4),
                            trace_id=trace_b,
                            issuer=cfg.issuer,
                            subject_ref=p_ben.subject_ref,
                            session_ref=sess_b,
                            verification_class="aal2",
                            result="succeeded",
                            observed_device_ref=dev_replaced,
                            mfa_fresh=True,
                        ),
                        c_ben,
                        m_ben,
                    ),
                    (
                        AuthenticationEvent(
                            tenant_id=tenant,
                            source=cfg.source_auth,
                            event_id=_opaque_event_id("A", ben_entry_id, 2),
                            event_type="auth.step_up",
                            occurred_at=tb + timedelta(seconds=15),
                            received_at=tb + timedelta(seconds=17),
                            available_at=tb + timedelta(seconds=20),
                            trace_id=trace_b,
                            issuer=cfg.issuer,
                            subject_ref=p_ben.subject_ref,
                            session_ref=sess_b,
                            verification_class="aal3",
                            result="succeeded",
                            observed_device_ref=dev_replaced,
                            mfa_fresh=True,
                        ),
                        c_ben,
                        m_ben,
                    ),
                    (
                        ObservationRecord(
                            tenant_id=tenant,
                            source=cfg.source_network,
                            event_id=_opaque_event_id("O", ben_entry_id, 3),
                            event_type="network.endpoint",
                            occurred_at=tb + timedelta(seconds=16),
                            received_at=tb + timedelta(seconds=20),
                            available_at=tb + timedelta(seconds=24),
                            trace_id=trace_b,
                            subject_ref=p_ben.subject_ref,
                            session_ref=sess_b,
                            observed_device_ref=dev_replaced,
                            endpoint_label=isp_ben.label,
                            proxy_signal="none",
                            longitude=isp_ben.coordinate.longitude,
                            latitude=isp_ben.coordinate.latitude,
                            precision_meters=isp_ben.uncertainty_meters,
                            confidence=0.79,
                            physical_position_established=False,
                        ),
                        c_ben,
                        m_ben,
                    ),
                    (
                        ObservationRecord(
                            tenant_id=tenant,
                            source=cfg.source_sensor,
                            event_id=_opaque_event_id("O", ben_entry_id, 4),
                            event_type="physical.estimate",
                            occurred_at=tb + timedelta(seconds=18),
                            received_at=tb + timedelta(seconds=21),
                            available_at=tb + timedelta(seconds=25),
                            trace_id=trace_b,
                            subject_ref=p_ben.subject_ref,
                            session_ref=sess_b,
                            observed_device_ref=dev_replaced,
                            endpoint_label=None,
                            proxy_signal="none",
                            longitude=c_ben.longitude,
                            latitude=c_ben.latitude,
                            precision_meters=55.0,
                            confidence=0.92,
                            physical_position_established=True,
                        ),
                        c_ben,
                        m_ben,
                    ),
                    (
                        TransferIntentEvent(
                            tenant_id=tenant,
                            source=cfg.source_ledger,
                            event_id=_opaque_event_id("T", ben_entry_id, 5),
                            event_type="transfer.requested",
                            occurred_at=tb + timedelta(seconds=45),
                            received_at=tb + timedelta(seconds=47),
                            available_at=tb + timedelta(seconds=51),
                            trace_id=trace_b,
                            subject_ref=p_ben.subject_ref,
                            session_ref=sess_b,
                            account_ref=accounts_by_subj[p_ben.subject_ref],
                            beneficiary_ref=payee_b,
                            intent_ref=intent_b,
                            intent_version=1,
                            amount_minor=amt_b,
                            currency="EUR",
                            channel="mobile",
                            idempotency_key=idem_b,
                            expires_at=tb + timedelta(minutes=5),
                            new_beneficiary=False,
                        ),
                        c_ben,
                        m_ben,
                    ),
                    (
                        TransferIntentEvent(
                            tenant_id=tenant,
                            source=cfg.source_ledger,
                            event_id=_opaque_event_id("T", ben_entry_id, 6),
                            event_type="transfer.posted",
                            occurred_at=tb + timedelta(seconds=52),
                            received_at=tb + timedelta(seconds=54),
                            available_at=tb + timedelta(seconds=58),
                            trace_id=trace_b,
                            subject_ref=p_ben.subject_ref,
                            session_ref=sess_b,
                            account_ref=accounts_by_subj[p_ben.subject_ref],
                            beneficiary_ref=payee_b,
                            intent_ref=intent_b,
                            intent_version=1,
                            amount_minor=amt_b,
                            currency="EUR",
                            channel="mobile",
                            idempotency_key=idem_b,
                            expires_at=tb + timedelta(minutes=5),
                            new_beneficiary=False,
                        ),
                        c_ben,
                        m_ben,
                    ),
                ]
                _record_episode(
                    pair_id=pair_id,
                    catalogue_entry_id=ben_entry_id,
                    incident_truth_id=ben_record_id,
                    scenario_name="p09_benign_genuine_device_replacement",
                    pair_role="benign_lookalike",
                    primary_family="benign_lookalike",
                    threat_labels=(),
                    severity="low",
                    evaluation_split=split,
                    event_order_variant="login_step_up_aal3_consistent_sensor",
                    uses_familiar_device=False,
                    has_low_value_suspicious_transfer=False,
                    has_valid_high_value_purchase=False,
                    has_travel_without_fraud=False,
                    is_compromised_truth=False,
                    is_fraud_truth=False,
                    episode_events=ben_events,
                    outcome_label="legitimate",
                    dispute_window_days=30,
                    adjudication_delay_hours=36,
                )
                all_pairs.append(
                    CataloguePairSpec(
                        pair_id=pair_id,
                        base_pair_code=base_pair,
                        replicate_index=rep_idx,
                        incident_family="identity_compromise",
                        evaluation_split=split,
                        incident_entry_id=inc_entry_id,
                        benign_entry_id=ben_entry_id,
                        incident_truth_id=inc_truth_id,
                        benign_record_id=ben_record_id,
                        test_question="Does evidence of strong device enrollment and consistent local sensor confirmation distinguish genuine device replacement from an unapproved device?",
                        incident_description="Unapproved device logs in after failed attempt with aal1 via distant endpoint while victim's enrolled device reports local physical presence.",
                        benign_description="Genuine replacement device completes fresh aal3 step-up authentication on familiar regional ISP with consistent local GPS.",
                    )
                )

            elif base_pair == "PAIR-03":
                # --------------------------------------------------------------
                # PAIR-03: suspicious_session (familiar enrolled device on familiar
                #       regional network in nocturnal anomalous session)
                #       vs benign mobile carrier change
                # --------------------------------------------------------------
                p_inc = _pick_profile(ranked_profiles, rep_idx * 3 + 4)
                p_ben = _pick_profile(ranked_profiles, rep_idx * 3 + 5)
                c_inc, m_inc = _profile_home_coord(catalog, p_inc)
                c_ben, m_ben = _profile_home_coord(catalog, p_ben)
                isp_inc = catalog.isp_for_municipality(m_inc)
                isp_ben = catalog.isp_for_municipality(m_ben)

                t0 = _episode_base_time(p_idx, 0, rep_idx, night=True)
                sess_i = _opaque_session(inc_entry_id, "s1")
                trace_i = _opaque_trace(inc_entry_id, "t1")
                dev_fam = _enrolled_primary_device(p_inc)
                intent_i, idem_i = _opaque_intent(inc_entry_id, "x1")
                payee_i = _opaque_payee(inc_entry_id, "p1")
                amt_i = 64_500 + pair_rng.randint(0, 5_000)

                # Varied event order: network observation arrives before delayed auth telemetry
                inc_events = [
                    (
                        ObservationRecord(
                            tenant_id=tenant,
                            source=cfg.source_network,
                            event_id=_opaque_event_id("O", inc_entry_id, 1),
                            event_type="network.endpoint",
                            occurred_at=t0,
                            received_at=t0 + timedelta(seconds=2),
                            available_at=t0 + timedelta(seconds=4),
                            trace_id=trace_i,
                            subject_ref=p_inc.subject_ref,
                            session_ref=sess_i,
                            observed_device_ref=dev_fam,
                            endpoint_label=isp_inc.label,
                            proxy_signal="none",
                            longitude=isp_inc.coordinate.longitude,
                            latitude=isp_inc.coordinate.latitude,
                            precision_meters=isp_inc.uncertainty_meters,
                            confidence=0.81,
                            physical_position_established=False,
                        ),
                        c_inc,
                        m_inc,
                    ),
                    (
                        AuthenticationEvent(
                            tenant_id=tenant,
                            source=cfg.source_auth,
                            event_id=_opaque_event_id("A", inc_entry_id, 2),
                            event_type="auth.login",
                            occurred_at=t0 + timedelta(seconds=1),
                            received_at=t0 + timedelta(seconds=12),
                            available_at=t0 + timedelta(seconds=25),
                            trace_id=trace_i,
                            issuer=cfg.issuer,
                            subject_ref=p_inc.subject_ref,
                            session_ref=sess_i,
                            verification_class="aal1",
                            result="failed",
                            observed_device_ref=dev_fam,
                            mfa_fresh=False,
                        ),
                        c_inc,
                        m_inc,
                    ),
                    (
                        AuthenticationEvent(
                            tenant_id=tenant,
                            source=cfg.source_auth,
                            event_id=_opaque_event_id("A", inc_entry_id, 3),
                            event_type="auth.login",
                            occurred_at=t0 + timedelta(seconds=14),
                            received_at=t0 + timedelta(seconds=20),
                            available_at=t0 + timedelta(seconds=30),
                            trace_id=trace_i,
                            issuer=cfg.issuer,
                            subject_ref=p_inc.subject_ref,
                            session_ref=sess_i,
                            verification_class="aal1",
                            result="succeeded",
                            observed_device_ref=dev_fam,
                            mfa_fresh=False,
                        ),
                        c_inc,
                        m_inc,
                    ),
                    (
                        AuthenticationEvent(
                            tenant_id=tenant,
                            source=cfg.source_auth,
                            event_id=_opaque_event_id("A", inc_entry_id, 4),
                            event_type="auth.step_up",
                            occurred_at=t0 + timedelta(seconds=36),
                            received_at=t0 + timedelta(seconds=39),
                            available_at=t0 + timedelta(seconds=45),
                            trace_id=trace_i,
                            issuer=cfg.issuer,
                            subject_ref=p_inc.subject_ref,
                            session_ref=sess_i,
                            verification_class="aal2",
                            result="challenged",
                            observed_device_ref=dev_fam,
                            mfa_fresh=False,
                        ),
                        c_inc,
                        m_inc,
                    ),
                    (
                        TransferIntentEvent(
                            tenant_id=tenant,
                            source=cfg.source_ledger,
                            event_id=_opaque_event_id("T", inc_entry_id, 5),
                            event_type="transfer.requested",
                            occurred_at=t0 + timedelta(seconds=42),
                            received_at=t0 + timedelta(seconds=45),
                            available_at=t0 + timedelta(seconds=50),
                            trace_id=trace_i,
                            subject_ref=p_inc.subject_ref,
                            session_ref=sess_i,
                            account_ref=accounts_by_subj[p_inc.subject_ref],
                            beneficiary_ref=payee_i,
                            intent_ref=intent_i,
                            intent_version=1,
                            amount_minor=amt_i,
                            currency="EUR",
                            channel="web",
                            idempotency_key=idem_i,
                            expires_at=t0 + timedelta(minutes=5),
                            new_beneficiary=True,
                        ),
                        c_inc,
                        m_inc,
                    ),
                ]
                _record_episode(
                    pair_id=pair_id,
                    catalogue_entry_id=inc_entry_id,
                    incident_truth_id=inc_truth_id,
                    scenario_name="p09_suspicious_session_familiar_device_network",
                    pair_role="incident",
                    primary_family="suspicious_session",
                    threat_labels=("suspicious_session",),
                    severity="high",
                    evaluation_split=split,
                    event_order_variant="network_before_delayed_auth_challenged",
                    uses_familiar_device=True,
                    has_low_value_suspicious_transfer=False,
                    has_valid_high_value_purchase=False,
                    has_travel_without_fraud=False,
                    is_compromised_truth=True,
                    is_fraud_truth=False,
                    episode_events=inc_events,
                    outcome_label="compromise",
                    dispute_window_days=30,
                    adjudication_delay_hours=24,
                )

                # Benign lookalike: mobile carrier handoff (2 network endpoints) on familiar device
                tb = _episode_base_time(p_idx, 1, rep_idx)
                sess_b = _opaque_session(ben_entry_id, "s1")
                trace_b = _opaque_trace(ben_entry_id, "t1")
                dev_b = _sensor_capable_device(p_ben)
                intent_b, idem_b = _opaque_intent(ben_entry_id, "x1")
                payee_b = _opaque_payee(ben_entry_id, "p1")
                amt_b = 14_200 + pair_rng.randint(0, 3_000)

                ben_events = [
                    (
                        AuthenticationEvent(
                            tenant_id=tenant,
                            source=cfg.source_auth,
                            event_id=_opaque_event_id("A", ben_entry_id, 1),
                            event_type="auth.login",
                            occurred_at=tb,
                            received_at=tb + timedelta(seconds=2),
                            available_at=tb + timedelta(seconds=5),
                            trace_id=trace_b,
                            issuer=cfg.issuer,
                            subject_ref=p_ben.subject_ref,
                            session_ref=sess_b,
                            verification_class="aal2",
                            result="succeeded",
                            observed_device_ref=dev_b,
                            mfa_fresh=True,
                        ),
                        c_ben,
                        m_ben,
                    ),
                    (
                        ObservationRecord(
                            tenant_id=tenant,
                            source=cfg.source_network,
                            event_id=_opaque_event_id("O", ben_entry_id, 2),
                            event_type="network.endpoint",
                            occurred_at=tb + timedelta(seconds=2),
                            received_at=tb + timedelta(seconds=5),
                            available_at=tb + timedelta(seconds=8),
                            trace_id=trace_b,
                            subject_ref=p_ben.subject_ref,
                            session_ref=sess_b,
                            observed_device_ref=dev_b,
                            endpoint_label=isp_ben.label,
                            proxy_signal="none",
                            longitude=isp_ben.coordinate.longitude,
                            latitude=isp_ben.coordinate.latitude,
                            precision_meters=isp_ben.uncertainty_meters,
                            confidence=0.76,
                            physical_position_established=False,
                        ),
                        c_ben,
                        m_ben,
                    ),
                    (
                        ObservationRecord(
                            tenant_id=tenant,
                            source=cfg.source_network,
                            event_id=_opaque_event_id("O", ben_entry_id, 3),
                            event_type="network.endpoint",
                            occurred_at=tb + timedelta(seconds=24),
                            received_at=tb + timedelta(seconds=29),
                            available_at=tb + timedelta(seconds=34),
                            trace_id=trace_b,
                            subject_ref=p_ben.subject_ref,
                            session_ref=sess_b,
                            observed_device_ref=dev_b,
                            endpoint_label=f"{fra_hub.label} (Mobile Carrier PoP)",
                            proxy_signal="possible",
                            longitude=fra_hub.coordinate.longitude,
                            latitude=fra_hub.coordinate.latitude,
                            precision_meters=35_000.0,
                            confidence=0.52,
                            physical_position_established=False,
                        ),
                        c_ben,
                        m_ben,
                    ),
                    (
                        TransferIntentEvent(
                            tenant_id=tenant,
                            source=cfg.source_ledger,
                            event_id=_opaque_event_id("T", ben_entry_id, 4),
                            event_type="transfer.requested",
                            occurred_at=tb + timedelta(seconds=42),
                            received_at=tb + timedelta(seconds=44),
                            available_at=tb + timedelta(seconds=48),
                            trace_id=trace_b,
                            subject_ref=p_ben.subject_ref,
                            session_ref=sess_b,
                            account_ref=accounts_by_subj[p_ben.subject_ref],
                            beneficiary_ref=payee_b,
                            intent_ref=intent_b,
                            intent_version=1,
                            amount_minor=amt_b,
                            currency="EUR",
                            channel="mobile",
                            idempotency_key=idem_b,
                            expires_at=tb + timedelta(minutes=5),
                            new_beneficiary=False,
                        ),
                        c_ben,
                        m_ben,
                    ),
                    (
                        TransferIntentEvent(
                            tenant_id=tenant,
                            source=cfg.source_ledger,
                            event_id=_opaque_event_id("T", ben_entry_id, 5),
                            event_type="transfer.posted",
                            occurred_at=tb + timedelta(seconds=49),
                            received_at=tb + timedelta(seconds=51),
                            available_at=tb + timedelta(seconds=55),
                            trace_id=trace_b,
                            subject_ref=p_ben.subject_ref,
                            session_ref=sess_b,
                            account_ref=accounts_by_subj[p_ben.subject_ref],
                            beneficiary_ref=payee_b,
                            intent_ref=intent_b,
                            intent_version=1,
                            amount_minor=amt_b,
                            currency="EUR",
                            channel="mobile",
                            idempotency_key=idem_b,
                            expires_at=tb + timedelta(minutes=5),
                            new_beneficiary=False,
                        ),
                        c_ben,
                        m_ben,
                    ),
                ]
                _record_episode(
                    pair_id=pair_id,
                    catalogue_entry_id=ben_entry_id,
                    incident_truth_id=ben_record_id,
                    scenario_name="p09_benign_mobile_carrier_handoff",
                    pair_role="benign_lookalike",
                    primary_family="benign_lookalike",
                    threat_labels=(),
                    severity="low",
                    evaluation_split=split,
                    event_order_variant="auth_then_two_endpoints_then_transfer",
                    uses_familiar_device=True,
                    has_low_value_suspicious_transfer=False,
                    has_valid_high_value_purchase=False,
                    has_travel_without_fraud=False,
                    is_compromised_truth=False,
                    is_fraud_truth=False,
                    episode_events=ben_events,
                    outcome_label="legitimate",
                    dispute_window_days=30,
                    adjudication_delay_hours=36,
                )
                all_pairs.append(
                    CataloguePairSpec(
                        pair_id=pair_id,
                        base_pair_code=base_pair,
                        replicate_index=rep_idx,
                        incident_family="suspicious_session",
                        evaluation_split=split,
                        incident_entry_id=inc_entry_id,
                        benign_entry_id=ben_entry_id,
                        incident_truth_id=inc_truth_id,
                        benign_record_id=ben_record_id,
                        test_question="Does a stable familiar network endpoint and enrolled device conceal an anomalous session, while a benign mobile carrier change avoids false alerts?",
                        incident_description="Familiar enrolled device on familiar regional ISP exhibits nocturnal failed login, weak aal1 session, challenged step-up, and new-payee transfer.",
                        benign_description="Legitimate session on familiar device switches from regional ISP to mobile carrier PoP with fresh aal2 authentication and routine payment.",
                    )
                )

            elif base_pair == "PAIR-04":
                # --------------------------------------------------------------
                # PAIR-04: new_beneficiary_fraud (amount-matched to large expense,
                #       missed VPN, later reversed) vs scheduled large expense
                # --------------------------------------------------------------
                p_inc = _pick_profile(ranked_profiles, rep_idx * 3 + 6)
                p_ben = _pick_profile(ranked_profiles, rep_idx * 3 + 7)
                c_inc, m_inc = _profile_home_coord(catalog, p_inc)
                c_ben, m_ben = _profile_home_coord(catalog, p_ben)
                isp_ben = catalog.isp_for_municipality(m_ben)

                matched_amount = 240_000 + pair_rng.randint(0, 10_000)

                t0 = _episode_base_time(p_idx, 0, rep_idx)
                sess_i = _opaque_session(inc_entry_id, "s1")
                trace_i = _opaque_trace(inc_entry_id, "t1")
                dev_i = _opaque_device(inc_entry_id, "d1")
                intent_i, idem_i = _opaque_intent(inc_entry_id, "x1")
                payee_i = _opaque_payee(inc_entry_id, "p1")
                exp_i = t0 + timedelta(minutes=5)

                inc_events = [
                    (
                        AuthenticationEvent(
                            tenant_id=tenant,
                            source=cfg.source_auth,
                            event_id=_opaque_event_id("A", inc_entry_id, 1),
                            event_type="auth.login",
                            occurred_at=t0,
                            received_at=t0 + timedelta(seconds=3),
                            available_at=t0 + timedelta(seconds=7),
                            trace_id=trace_i,
                            issuer=cfg.issuer,
                            subject_ref=p_inc.subject_ref,
                            session_ref=sess_i,
                            verification_class="aal1",
                            result="succeeded",
                            observed_device_ref=dev_i,
                            mfa_fresh=False,
                        ),
                        c_inc,
                        m_inc,
                    ),
                    (
                        ObservationRecord(
                            tenant_id=tenant,
                            source=cfg.source_network,
                            event_id=_opaque_event_id("O", inc_entry_id, 2),
                            event_type="network.endpoint",
                            occurred_at=t0 + timedelta(seconds=4),
                            received_at=t0 + timedelta(seconds=8),
                            available_at=t0 + timedelta(seconds=14),
                            trace_id=trace_i,
                            subject_ref=p_inc.subject_ref,
                            session_ref=sess_i,
                            observed_device_ref=dev_i,
                            endpoint_label=ams_hub.label,
                            proxy_signal="none",  # Missed VPN detection
                            longitude=ams_hub.coordinate.longitude,
                            latitude=ams_hub.coordinate.latitude,
                            precision_meters=ams_hub.representative_uncertainty_meters,
                            confidence=0.61,
                            physical_position_established=False,
                        ),
                        c_inc,
                        m_inc,
                    ),
                    (
                        TransferIntentEvent(
                            tenant_id=tenant,
                            source=cfg.source_ledger,
                            event_id=_opaque_event_id("T", inc_entry_id, 3),
                            event_type="transfer.requested",
                            occurred_at=t0 + timedelta(seconds=28),
                            received_at=t0 + timedelta(seconds=30),
                            available_at=t0 + timedelta(seconds=34),
                            trace_id=trace_i,
                            subject_ref=p_inc.subject_ref,
                            session_ref=sess_i,
                            account_ref=accounts_by_subj[p_inc.subject_ref],
                            beneficiary_ref=payee_i,
                            intent_ref=intent_i,
                            intent_version=1,
                            amount_minor=matched_amount,
                            currency="EUR",
                            channel="web",
                            idempotency_key=idem_i,
                            expires_at=exp_i,
                            new_beneficiary=True,
                        ),
                        c_inc,
                        m_inc,
                    ),
                    (
                        TransferIntentEvent(
                            tenant_id=tenant,
                            source=cfg.source_ledger,
                            event_id=_opaque_event_id("T", inc_entry_id, 4),
                            event_type="transfer.posted",
                            occurred_at=t0 + timedelta(seconds=36),
                            received_at=t0 + timedelta(seconds=39),
                            available_at=t0 + timedelta(seconds=44),
                            trace_id=trace_i,
                            subject_ref=p_inc.subject_ref,
                            session_ref=sess_i,
                            account_ref=accounts_by_subj[p_inc.subject_ref],
                            beneficiary_ref=payee_i,
                            intent_ref=intent_i,
                            intent_version=1,
                            amount_minor=matched_amount,
                            currency="EUR",
                            channel="web",
                            idempotency_key=idem_i,
                            expires_at=exp_i,
                            new_beneficiary=True,
                        ),
                        c_inc,
                        m_inc,
                    ),
                    (
                        TransferIntentEvent(
                            tenant_id=tenant,
                            source=cfg.source_ledger,
                            event_id=_opaque_event_id("T", inc_entry_id, 5),
                            event_type="transfer.reversed",
                            occurred_at=t0 + timedelta(minutes=8),
                            received_at=t0 + timedelta(minutes=8, seconds=4),
                            available_at=t0 + timedelta(minutes=8, seconds=10),
                            trace_id=trace_i,
                            subject_ref=p_inc.subject_ref,
                            session_ref=sess_i,
                            account_ref=accounts_by_subj[p_inc.subject_ref],
                            beneficiary_ref=payee_i,
                            intent_ref=intent_i,
                            intent_version=1,
                            amount_minor=matched_amount,
                            currency="EUR",
                            channel="web",
                            idempotency_key=idem_i,
                            expires_at=exp_i,
                            new_beneficiary=True,
                        ),
                        c_inc,
                        m_inc,
                    ),
                ]
                _record_episode(
                    pair_id=pair_id,
                    catalogue_entry_id=inc_entry_id,
                    incident_truth_id=inc_truth_id,
                    scenario_name="p09_new_beneficiary_fraud_amount_matched",
                    pair_role="incident",
                    primary_family="new_beneficiary_fraud",
                    threat_labels=("new_beneficiary_fraud",),
                    severity="high",
                    evaluation_split=split,
                    event_order_variant="login_missed_vpn_post_late_reversal",
                    uses_familiar_device=False,
                    has_low_value_suspicious_transfer=False,
                    has_valid_high_value_purchase=False,
                    has_travel_without_fraud=False,
                    is_compromised_truth=False,
                    is_fraud_truth=True,
                    episode_events=inc_events,
                    outcome_label="fraud",
                    dispute_window_days=60,
                    adjudication_delay_hours=48,
                )

                # Benign lookalike: scheduled large expense with identical amount magnitude
                tb = _episode_base_time(p_idx, 1, rep_idx)
                sess_b = _opaque_session(ben_entry_id, "s1")
                trace_b = _opaque_trace(ben_entry_id, "t1")
                dev_b = _enrolled_primary_device(p_ben)
                intent_b, idem_b = _opaque_intent(ben_entry_id, "x1")
                payee_b = _opaque_payee(ben_entry_id, "p1")

                ben_events = [
                    (
                        AuthenticationEvent(
                            tenant_id=tenant,
                            source=cfg.source_auth,
                            event_id=_opaque_event_id("A", ben_entry_id, 1),
                            event_type="auth.login",
                            occurred_at=tb,
                            received_at=tb + timedelta(seconds=2),
                            available_at=tb + timedelta(seconds=4),
                            trace_id=trace_b,
                            issuer=cfg.issuer,
                            subject_ref=p_ben.subject_ref,
                            session_ref=sess_b,
                            verification_class="aal2",
                            result="succeeded",
                            observed_device_ref=dev_b,
                            mfa_fresh=True,
                        ),
                        c_ben,
                        m_ben,
                    ),
                    (
                        ObservationRecord(
                            tenant_id=tenant,
                            source=cfg.source_network,
                            event_id=_opaque_event_id("O", ben_entry_id, 2),
                            event_type="network.endpoint",
                            occurred_at=tb + timedelta(seconds=2),
                            received_at=tb + timedelta(seconds=5),
                            available_at=tb + timedelta(seconds=8),
                            trace_id=trace_b,
                            subject_ref=p_ben.subject_ref,
                            session_ref=sess_b,
                            observed_device_ref=dev_b,
                            endpoint_label=isp_ben.label,
                            proxy_signal="none",
                            longitude=isp_ben.coordinate.longitude,
                            latitude=isp_ben.coordinate.latitude,
                            precision_meters=isp_ben.uncertainty_meters,
                            confidence=0.82,
                            physical_position_established=False,
                        ),
                        c_ben,
                        m_ben,
                    ),
                    (
                        AuthenticationEvent(
                            tenant_id=tenant,
                            source=cfg.source_auth,
                            event_id=_opaque_event_id("A", ben_entry_id, 3),
                            event_type="auth.step_up",
                            occurred_at=tb + timedelta(seconds=20),
                            received_at=tb + timedelta(seconds=22),
                            available_at=tb + timedelta(seconds=25),
                            trace_id=trace_b,
                            issuer=cfg.issuer,
                            subject_ref=p_ben.subject_ref,
                            session_ref=sess_b,
                            verification_class="aal2",
                            result="succeeded",
                            observed_device_ref=dev_b,
                            mfa_fresh=True,
                        ),
                        c_ben,
                        m_ben,
                    ),
                    (
                        TransferIntentEvent(
                            tenant_id=tenant,
                            source=cfg.source_ledger,
                            event_id=_opaque_event_id("T", ben_entry_id, 4),
                            event_type="transfer.requested",
                            occurred_at=tb + timedelta(seconds=32),
                            received_at=tb + timedelta(seconds=34),
                            available_at=tb + timedelta(seconds=37),
                            trace_id=trace_b,
                            subject_ref=p_ben.subject_ref,
                            session_ref=sess_b,
                            account_ref=accounts_by_subj[p_ben.subject_ref],
                            beneficiary_ref=payee_b,
                            intent_ref=intent_b,
                            intent_version=1,
                            amount_minor=matched_amount,
                            currency="EUR",
                            channel="web",
                            idempotency_key=idem_b,
                            expires_at=tb + timedelta(minutes=5),
                            new_beneficiary=False,
                        ),
                        c_ben,
                        m_ben,
                    ),
                    (
                        TransferIntentEvent(
                            tenant_id=tenant,
                            source=cfg.source_ledger,
                            event_id=_opaque_event_id("T", ben_entry_id, 5),
                            event_type="transfer.posted",
                            occurred_at=tb + timedelta(seconds=39),
                            received_at=tb + timedelta(seconds=41),
                            available_at=tb + timedelta(seconds=45),
                            trace_id=trace_b,
                            subject_ref=p_ben.subject_ref,
                            session_ref=sess_b,
                            account_ref=accounts_by_subj[p_ben.subject_ref],
                            beneficiary_ref=payee_b,
                            intent_ref=intent_b,
                            intent_version=1,
                            amount_minor=matched_amount,
                            currency="EUR",
                            channel="web",
                            idempotency_key=idem_b,
                            expires_at=tb + timedelta(minutes=5),
                            new_beneficiary=False,
                        ),
                        c_ben,
                        m_ben,
                    ),
                ]
                _record_episode(
                    pair_id=pair_id,
                    catalogue_entry_id=ben_entry_id,
                    incident_truth_id=ben_record_id,
                    scenario_name="p09_benign_scheduled_large_expense",
                    pair_role="benign_lookalike",
                    primary_family="benign_lookalike",
                    threat_labels=(),
                    severity="low",
                    evaluation_split=split,
                    event_order_variant="step_up_before_large_scheduled_transfer",
                    uses_familiar_device=True,
                    has_low_value_suspicious_transfer=False,
                    has_valid_high_value_purchase=False,
                    has_travel_without_fraud=False,
                    is_compromised_truth=False,
                    is_fraud_truth=False,
                    episode_events=ben_events,
                    outcome_label="legitimate",
                    dispute_window_days=30,
                    adjudication_delay_hours=36,
                )
                all_pairs.append(
                    CataloguePairSpec(
                        pair_id=pair_id,
                        base_pair_code=base_pair,
                        replicate_index=rep_idx,
                        incident_family="new_beneficiary_fraud",
                        evaluation_split=split,
                        incident_entry_id=inc_entry_id,
                        benign_entry_id=ben_entry_id,
                        incident_truth_id=inc_truth_id,
                        benign_record_id=ben_record_id,
                        test_question="Does the detector rely excessively on transfer amount when comparing an amount-matched new-beneficiary fraud with a scheduled large expense?",
                        incident_description="New-beneficiary transfer matching large expense magnitude via unapproved device and missed VPN proxy indicator, later reversed.",
                        benign_description="Scheduled large expense of identical EUR amount on familiar device with fresh aal2 step-up and regional ISP.",
                    )
                )

            elif base_pair == "PAIR-05":
                # --------------------------------------------------------------
                # PAIR-05: Low-value suspicious transfer (new_beneficiary_fraud +
                #       suspicious_session) vs valid high-value purchase
                # --------------------------------------------------------------
                p_inc = _pick_profile(ranked_profiles, rep_idx * 3 + 8)
                p_ben = _pick_profile(mobile_profiles, rep_idx * 3 + 9)
                c_inc, m_inc = _profile_home_coord(catalog, p_inc)
                c_ben, m_ben = _profile_home_coord(catalog, p_ben)
                isp_ben = catalog.isp_for_municipality(m_ben)
                place_ben = _select_local_place(places, m_ben, pair_rng)
                pos_coord = place_ben.coordinate if place_ben is not None else c_ben
                pos_muni = place_ben.municipality if place_ben is not None else m_ben

                t0 = _episode_base_time(p_idx, 0, rep_idx, night=True)
                sess_i = _opaque_session(inc_entry_id, "s1")
                trace_i = _opaque_trace(inc_entry_id, "t1")
                dev_i = _opaque_device(inc_entry_id, "d1")
                intent_i, idem_i = _opaque_intent(inc_entry_id, "x1")
                payee_i = _opaque_payee(inc_entry_id, "p1")
                low_amt = 1_250 + pair_rng.randint(0, 750)  # EUR 12.50 - 20.00

                inc_events = [
                    (
                        AuthenticationEvent(
                            tenant_id=tenant,
                            source=cfg.source_auth,
                            event_id=_opaque_event_id("A", inc_entry_id, 1),
                            event_type="auth.login",
                            occurred_at=t0,
                            received_at=t0 + timedelta(seconds=3),
                            available_at=t0 + timedelta(seconds=6),
                            trace_id=trace_i,
                            issuer=cfg.issuer,
                            subject_ref=p_inc.subject_ref,
                            session_ref=sess_i,
                            verification_class="aal1",
                            result="succeeded",
                            observed_device_ref=dev_i,
                            mfa_fresh=False,
                        ),
                        c_inc,
                        m_inc,
                    ),
                    (
                        ObservationRecord(
                            tenant_id=tenant,
                            source=cfg.source_network,
                            event_id=_opaque_event_id("O", inc_entry_id, 2),
                            event_type="network.endpoint",
                            occurred_at=t0 + timedelta(seconds=5),
                            received_at=t0 + timedelta(seconds=11),
                            available_at=t0 + timedelta(seconds=17),
                            trace_id=trace_i,
                            subject_ref=p_inc.subject_ref,
                            session_ref=sess_i,
                            observed_device_ref=dev_i,
                            endpoint_label=sg_hub.label,
                            proxy_signal="possible",
                            longitude=sg_hub.coordinate.longitude,
                            latitude=sg_hub.coordinate.latitude,
                            precision_meters=sg_hub.representative_uncertainty_meters,
                            confidence=0.66,
                            physical_position_established=False,
                        ),
                        c_inc,
                        m_inc,
                    ),
                    (
                        TransferIntentEvent(
                            tenant_id=tenant,
                            source=cfg.source_ledger,
                            event_id=_opaque_event_id("T", inc_entry_id, 3),
                            event_type="transfer.requested",
                            occurred_at=t0 + timedelta(seconds=24),
                            received_at=t0 + timedelta(seconds=26),
                            available_at=t0 + timedelta(seconds=31),
                            trace_id=trace_i,
                            subject_ref=p_inc.subject_ref,
                            session_ref=sess_i,
                            account_ref=accounts_by_subj[p_inc.subject_ref],
                            beneficiary_ref=payee_i,
                            intent_ref=intent_i,
                            intent_version=1,
                            amount_minor=low_amt,
                            currency="EUR",
                            channel="api",
                            idempotency_key=idem_i,
                            expires_at=t0 + timedelta(minutes=5),
                            new_beneficiary=True,
                        ),
                        c_inc,
                        m_inc,
                    ),
                    (
                        TransferIntentEvent(
                            tenant_id=tenant,
                            source=cfg.source_ledger,
                            event_id=_opaque_event_id("T", inc_entry_id, 4),
                            event_type="transfer.posted",
                            occurred_at=t0 + timedelta(seconds=32),
                            received_at=t0 + timedelta(seconds=34),
                            available_at=t0 + timedelta(seconds=38),
                            trace_id=trace_i,
                            subject_ref=p_inc.subject_ref,
                            session_ref=sess_i,
                            account_ref=accounts_by_subj[p_inc.subject_ref],
                            beneficiary_ref=payee_i,
                            intent_ref=intent_i,
                            intent_version=1,
                            amount_minor=low_amt,
                            currency="EUR",
                            channel="api",
                            idempotency_key=idem_i,
                            expires_at=t0 + timedelta(minutes=5),
                            new_beneficiary=True,
                        ),
                        c_inc,
                        m_inc,
                    ),
                ]
                _record_episode(
                    pair_id=pair_id,
                    catalogue_entry_id=inc_entry_id,
                    incident_truth_id=inc_truth_id,
                    scenario_name="p09_low_value_suspicious_transfer_probe",
                    pair_role="incident",
                    primary_family="new_beneficiary_fraud",
                    threat_labels=("new_beneficiary_fraud", "suspicious_session"),
                    severity="medium",
                    evaluation_split=split,
                    event_order_variant="nocturnal_api_low_value_probe",
                    uses_familiar_device=False,
                    has_low_value_suspicious_transfer=True,
                    has_valid_high_value_purchase=False,
                    has_travel_without_fraud=False,
                    is_compromised_truth=True,
                    is_fraud_truth=True,
                    episode_events=inc_events,
                    outcome_label="fraud",
                    dispute_window_days=45,
                    adjudication_delay_hours=24,
                )

                # Benign lookalike: valid high-value purchase (EUR 2,850 - 3,400) with merchant POS + processor + local GPS
                tb = _episode_base_time(p_idx, 1, rep_idx)
                sess_b = _opaque_session(ben_entry_id, "s1")
                trace_b = _opaque_trace(ben_entry_id, "t1")
                dev_b = _sensor_capable_device(p_ben)
                intent_b, idem_b = _opaque_intent(ben_entry_id, "x1")
                merch_b = _opaque_merchant(ben_entry_id, "m1")
                high_amt = 285_000 + pair_rng.randint(0, 55_000)

                ben_events = [
                    (
                        AuthenticationEvent(
                            tenant_id=tenant,
                            source=cfg.source_auth,
                            event_id=_opaque_event_id("A", ben_entry_id, 1),
                            event_type="auth.login",
                            occurred_at=tb,
                            received_at=tb + timedelta(seconds=2),
                            available_at=tb + timedelta(seconds=4),
                            trace_id=trace_b,
                            issuer=cfg.issuer,
                            subject_ref=p_ben.subject_ref,
                            session_ref=sess_b,
                            verification_class="aal2",
                            result="succeeded",
                            observed_device_ref=dev_b,
                            mfa_fresh=True,
                        ),
                        pos_coord,
                        pos_muni,
                    ),
                    (
                        ObservationRecord(
                            tenant_id=tenant,
                            source=cfg.source_network,
                            event_id=_opaque_event_id("O", ben_entry_id, 2),
                            event_type="network.endpoint",
                            occurred_at=tb + timedelta(seconds=2),
                            received_at=tb + timedelta(seconds=5),
                            available_at=tb + timedelta(seconds=8),
                            trace_id=trace_b,
                            subject_ref=p_ben.subject_ref,
                            session_ref=sess_b,
                            observed_device_ref=dev_b,
                            endpoint_label=isp_ben.label,
                            proxy_signal="none",
                            longitude=isp_ben.coordinate.longitude,
                            latitude=isp_ben.coordinate.latitude,
                            precision_meters=isp_ben.uncertainty_meters,
                            confidence=0.80,
                            physical_position_established=False,
                        ),
                        pos_coord,
                        pos_muni,
                    ),
                    (
                        ObservationRecord(
                            tenant_id=tenant,
                            source=cfg.source_sensor,
                            event_id=_opaque_event_id("O", ben_entry_id, 3),
                            event_type="physical.estimate",
                            occurred_at=tb + timedelta(seconds=4),
                            received_at=tb + timedelta(seconds=7),
                            available_at=tb + timedelta(seconds=10),
                            trace_id=trace_b,
                            subject_ref=p_ben.subject_ref,
                            session_ref=sess_b,
                            observed_device_ref=dev_b,
                            endpoint_label=None,
                            proxy_signal="none",
                            longitude=pos_coord.longitude,
                            latitude=pos_coord.latitude,
                            precision_meters=40.0,
                            confidence=0.94,
                            physical_position_established=True,
                        ),
                        pos_coord,
                        pos_muni,
                    ),
                    (
                        AuthenticationEvent(
                            tenant_id=tenant,
                            source=cfg.source_auth,
                            event_id=_opaque_event_id("A", ben_entry_id, 4),
                            event_type="auth.step_up",
                            occurred_at=tb + timedelta(seconds=18),
                            received_at=tb + timedelta(seconds=20),
                            available_at=tb + timedelta(seconds=23),
                            trace_id=trace_b,
                            issuer=cfg.issuer,
                            subject_ref=p_ben.subject_ref,
                            session_ref=sess_b,
                            verification_class="aal2",
                            result="succeeded",
                            observed_device_ref=dev_b,
                            mfa_fresh=True,
                        ),
                        pos_coord,
                        pos_muni,
                    ),
                    (
                        ObservationRecord(
                            tenant_id=tenant,
                            source=cfg.source_merchant,
                            event_id=_opaque_event_id("O", ben_entry_id, 5),
                            event_type="merchant.pos",
                            occurred_at=tb + timedelta(seconds=25),
                            received_at=tb + timedelta(seconds=28),
                            available_at=tb + timedelta(seconds=32),
                            trace_id=trace_b,
                            subject_ref=p_ben.subject_ref,
                            session_ref=sess_b,
                            observed_device_ref=None,
                            endpoint_label=f"{merch_b} POS ({pos_muni})",
                            proxy_signal="none",
                            longitude=pos_coord.longitude,
                            latitude=pos_coord.latitude,
                            precision_meters=50.0,
                            confidence=0.88,
                            physical_position_established=False,
                        ),
                        pos_coord,
                        pos_muni,
                    ),
                    (
                        TransferIntentEvent(
                            tenant_id=tenant,
                            source=cfg.source_ledger,
                            event_id=_opaque_event_id("T", ben_entry_id, 6),
                            event_type="transfer.requested",
                            occurred_at=tb + timedelta(seconds=26),
                            received_at=tb + timedelta(seconds=29),
                            available_at=tb + timedelta(seconds=33),
                            trace_id=trace_b,
                            subject_ref=p_ben.subject_ref,
                            session_ref=sess_b,
                            account_ref=accounts_by_subj[p_ben.subject_ref],
                            beneficiary_ref=merch_b,
                            intent_ref=intent_b,
                            intent_version=1,
                            amount_minor=high_amt,
                            currency="EUR",
                            channel="mobile",
                            idempotency_key=idem_b,
                            expires_at=tb + timedelta(minutes=5),
                            new_beneficiary=True,
                        ),
                        pos_coord,
                        pos_muni,
                    ),
                    (
                        TransferIntentEvent(
                            tenant_id=tenant,
                            source=cfg.source_ledger,
                            event_id=_opaque_event_id("T", ben_entry_id, 7),
                            event_type="transfer.posted",
                            occurred_at=tb + timedelta(seconds=31),
                            received_at=tb + timedelta(seconds=33),
                            available_at=tb + timedelta(seconds=37),
                            trace_id=trace_b,
                            subject_ref=p_ben.subject_ref,
                            session_ref=sess_b,
                            account_ref=accounts_by_subj[p_ben.subject_ref],
                            beneficiary_ref=merch_b,
                            intent_ref=intent_b,
                            intent_version=1,
                            amount_minor=high_amt,
                            currency="EUR",
                            channel="mobile",
                            idempotency_key=idem_b,
                            expires_at=tb + timedelta(minutes=5),
                            new_beneficiary=True,
                        ),
                        pos_coord,
                        pos_muni,
                    ),
                    (
                        ObservationRecord(
                            tenant_id=tenant,
                            source=cfg.source_processor,
                            event_id=_opaque_event_id("O", ben_entry_id, 8),
                            event_type="processor.event",
                            occurred_at=tb + timedelta(seconds=33),
                            received_at=tb + timedelta(seconds=37),
                            available_at=tb + timedelta(seconds=42),
                            trace_id=trace_b,
                            subject_ref=p_ben.subject_ref,
                            session_ref=sess_b,
                            observed_device_ref=None,
                            endpoint_label=f"Processor Hub ({fra_hub.label})",
                            proxy_signal="none",
                            longitude=fra_hub.coordinate.longitude,
                            latitude=fra_hub.coordinate.latitude,
                            precision_meters=fra_hub.representative_uncertainty_meters,
                            confidence=0.95,
                            physical_position_established=False,
                        ),
                        pos_coord,
                        pos_muni,
                    ),
                ]
                _record_episode(
                    pair_id=pair_id,
                    catalogue_entry_id=ben_entry_id,
                    incident_truth_id=ben_record_id,
                    scenario_name="p09_benign_valid_high_value_purchase",
                    pair_role="benign_lookalike",
                    primary_family="benign_lookalike",
                    threat_labels=(),
                    severity="low",
                    evaluation_split=split,
                    event_order_variant="step_up_before_high_value_purchase",
                    uses_familiar_device=True,
                    has_low_value_suspicious_transfer=False,
                    has_valid_high_value_purchase=True,
                    has_travel_without_fraud=False,
                    is_compromised_truth=False,
                    is_fraud_truth=False,
                    episode_events=ben_events,
                    outcome_label="legitimate",
                    dispute_window_days=30,
                    adjudication_delay_hours=36,
                )
                all_pairs.append(
                    CataloguePairSpec(
                        pair_id=pair_id,
                        base_pair_code=base_pair,
                        replicate_index=rep_idx,
                        incident_family="new_beneficiary_fraud",
                        evaluation_split=split,
                        incident_entry_id=inc_entry_id,
                        benign_entry_id=ben_entry_id,
                        incident_truth_id=inc_truth_id,
                        benign_record_id=ben_record_id,
                        test_question="Can models detect low-value suspicious transfers while avoiding false alerts on valid high-value purchases?",
                        incident_description="Low-value suspicious EUR 12.50-20.00 probe transfer to a new beneficiary during a nocturnal compromised API session.",
                        benign_description="Valid high-value EUR 2,850-3,400 purchase on familiar device with fresh step-up MFA, matching local POS terminal, local GPS, and processor receipt.",
                    )
                )

            elif base_pair == "PAIR-06":
                # --------------------------------------------------------------
                # PAIR-06: inconsistent_device_observations (concurrent incompatible
                #       high-confidence physical observations Münster vs Dortmund
                #       180 seconds apart) vs feasible travel without fraud (75 min)
                # --------------------------------------------------------------
                p_inc = _pick_profile(mobile_profiles, rep_idx * 3 + 10)
                p_ben = _pick_profile(mobile_profiles, rep_idx * 3 + 11)
                dev_inc = _sensor_capable_device(p_inc)
                dev_ben = _sensor_capable_device(p_ben)
                isp_ms = catalog.isp_for_municipality(muenster_muni)
                isp_do = catalog.isp_for_municipality(dortmund_muni)

                t0 = _episode_base_time(p_idx, 0, rep_idx)
                sess_i = _opaque_session(inc_entry_id, "s1")
                trace_i = _opaque_trace(inc_entry_id, "t1")
                intent_i, idem_i = _opaque_intent(inc_entry_id, "x1")
                payee_i = _opaque_payee(inc_entry_id, "p1")
                amt_i = 78_000 + pair_rng.randint(0, 12_000)

                inc_events = [
                    (
                        AuthenticationEvent(
                            tenant_id=tenant,
                            source=cfg.source_auth,
                            event_id=_opaque_event_id("A", inc_entry_id, 1),
                            event_type="auth.login",
                            occurred_at=t0,
                            received_at=t0 + timedelta(seconds=2),
                            available_at=t0 + timedelta(seconds=5),
                            trace_id=trace_i,
                            issuer=cfg.issuer,
                            subject_ref=p_inc.subject_ref,
                            session_ref=sess_i,
                            verification_class="aal1",
                            result="succeeded",
                            observed_device_ref=dev_inc,
                            mfa_fresh=False,
                        ),
                        muenster_coord,
                        muenster_muni,
                    ),
                    (
                        ObservationRecord(
                            tenant_id=tenant,
                            source=cfg.source_sensor,
                            event_id=_opaque_event_id("O", inc_entry_id, 2),
                            event_type="physical.estimate",
                            occurred_at=t0 + timedelta(seconds=10),
                            received_at=t0 + timedelta(seconds=14),
                            available_at=t0 + timedelta(seconds=18),
                            trace_id=trace_i,
                            subject_ref=p_inc.subject_ref,
                            session_ref=sess_i,
                            observed_device_ref=dev_inc,
                            endpoint_label=None,
                            proxy_signal="none",
                            longitude=muenster_coord.longitude,
                            latitude=muenster_coord.latitude,
                            precision_meters=45.0,
                            confidence=0.94,
                            physical_position_established=True,
                        ),
                        muenster_coord,
                        muenster_muni,
                    ),
                    (
                        ObservationRecord(
                            tenant_id=tenant,
                            source=cfg.source_sensor,
                            event_id=_opaque_event_id("O", inc_entry_id, 3),
                            event_type="physical.estimate",
                            occurred_at=t0 + timedelta(seconds=190),
                            received_at=t0 + timedelta(seconds=195),
                            available_at=t0 + timedelta(seconds=200),
                            trace_id=trace_i,
                            subject_ref=p_inc.subject_ref,
                            session_ref=sess_i,
                            observed_device_ref=dev_inc,
                            endpoint_label=None,
                            proxy_signal="none",
                            longitude=dortmund_coord.longitude,
                            latitude=dortmund_coord.latitude,
                            precision_meters=60.0,
                            confidence=0.92,
                            physical_position_established=True,
                        ),
                        muenster_coord,
                        muenster_muni,
                    ),
                    (
                        TransferIntentEvent(
                            tenant_id=tenant,
                            source=cfg.source_ledger,
                            event_id=_opaque_event_id("T", inc_entry_id, 4),
                            event_type="transfer.requested",
                            occurred_at=t0 + timedelta(seconds=205),
                            received_at=t0 + timedelta(seconds=208),
                            available_at=t0 + timedelta(seconds=212),
                            trace_id=trace_i,
                            subject_ref=p_inc.subject_ref,
                            session_ref=sess_i,
                            account_ref=accounts_by_subj[p_inc.subject_ref],
                            beneficiary_ref=payee_i,
                            intent_ref=intent_i,
                            intent_version=1,
                            amount_minor=amt_i,
                            currency="EUR",
                            channel="mobile",
                            idempotency_key=idem_i,
                            expires_at=t0 + timedelta(minutes=8),
                            new_beneficiary=True,
                        ),
                        muenster_coord,
                        muenster_muni,
                    ),
                    (
                        TransferIntentEvent(
                            tenant_id=tenant,
                            source=cfg.source_ledger,
                            event_id=_opaque_event_id("T", inc_entry_id, 5),
                            event_type="transfer.refused",
                            occurred_at=t0 + timedelta(seconds=215),
                            received_at=t0 + timedelta(seconds=218),
                            available_at=t0 + timedelta(seconds=222),
                            trace_id=trace_i,
                            subject_ref=p_inc.subject_ref,
                            session_ref=sess_i,
                            account_ref=accounts_by_subj[p_inc.subject_ref],
                            beneficiary_ref=payee_i,
                            intent_ref=intent_i,
                            intent_version=1,
                            amount_minor=amt_i,
                            currency="EUR",
                            channel="mobile",
                            idempotency_key=idem_i,
                            expires_at=t0 + timedelta(minutes=8),
                            new_beneficiary=True,
                        ),
                        muenster_coord,
                        muenster_muni,
                    ),
                ]
                _record_episode(
                    pair_id=pair_id,
                    catalogue_entry_id=inc_entry_id,
                    incident_truth_id=inc_truth_id,
                    scenario_name="p09_incompatible_physical_device_observations",
                    pair_role="incident",
                    primary_family="inconsistent_device_observations",
                    threat_labels=("inconsistent_device_observations", "identity_compromise"),
                    severity="critical",
                    evaluation_split=split,
                    event_order_variant="multi_physical_concurrent_conflict",
                    uses_familiar_device=True,
                    has_low_value_suspicious_transfer=False,
                    has_valid_high_value_purchase=False,
                    has_travel_without_fraud=False,
                    is_compromised_truth=True,
                    is_fraud_truth=False,
                    episode_events=inc_events,
                    outcome_label="compromise",
                    dispute_window_days=30,
                    adjudication_delay_hours=24,
                )

                # Benign lookalike: travel without fraud (Münster -> Dortmund in 75 minutes = 4,500s)
                tb = _episode_base_time(p_idx, 1, rep_idx)
                sess_b = _opaque_session(ben_entry_id, "s1")
                trace_b = _opaque_trace(ben_entry_id, "t1")
                intent_b, idem_b = _opaque_intent(ben_entry_id, "x1")
                payee_b = _opaque_payee(ben_entry_id, "p1")
                amt_b = 24_500 + pair_rng.randint(0, 6_000)

                ben_events = [
                    (
                        AuthenticationEvent(
                            tenant_id=tenant,
                            source=cfg.source_auth,
                            event_id=_opaque_event_id("A", ben_entry_id, 1),
                            event_type="auth.login",
                            occurred_at=tb,
                            received_at=tb + timedelta(seconds=2),
                            available_at=tb + timedelta(seconds=5),
                            trace_id=trace_b,
                            issuer=cfg.issuer,
                            subject_ref=p_ben.subject_ref,
                            session_ref=sess_b,
                            verification_class="aal2",
                            result="succeeded",
                            observed_device_ref=dev_ben,
                            mfa_fresh=True,
                        ),
                        muenster_coord,
                        muenster_muni,
                    ),
                    (
                        ObservationRecord(
                            tenant_id=tenant,
                            source=cfg.source_network,
                            event_id=_opaque_event_id("O", ben_entry_id, 2),
                            event_type="network.endpoint",
                            occurred_at=tb + timedelta(seconds=2),
                            received_at=tb + timedelta(seconds=5),
                            available_at=tb + timedelta(seconds=8),
                            trace_id=trace_b,
                            subject_ref=p_ben.subject_ref,
                            session_ref=sess_b,
                            observed_device_ref=dev_ben,
                            endpoint_label=isp_ms.label,
                            proxy_signal="none",
                            longitude=isp_ms.coordinate.longitude,
                            latitude=isp_ms.coordinate.latitude,
                            precision_meters=isp_ms.uncertainty_meters,
                            confidence=0.80,
                            physical_position_established=False,
                        ),
                        muenster_coord,
                        muenster_muni,
                    ),
                    (
                        ObservationRecord(
                            tenant_id=tenant,
                            source=cfg.source_sensor,
                            event_id=_opaque_event_id("O", ben_entry_id, 3),
                            event_type="physical.estimate",
                            occurred_at=tb + timedelta(seconds=10),
                            received_at=tb + timedelta(seconds=14),
                            available_at=tb + timedelta(seconds=18),
                            trace_id=trace_b,
                            subject_ref=p_ben.subject_ref,
                            session_ref=sess_b,
                            observed_device_ref=dev_ben,
                            endpoint_label=None,
                            proxy_signal="none",
                            longitude=muenster_coord.longitude,
                            latitude=muenster_coord.latitude,
                            precision_meters=50.0,
                            confidence=0.93,
                            physical_position_established=True,
                        ),
                        muenster_coord,
                        muenster_muni,
                    ),
                    (
                        ObservationRecord(
                            tenant_id=tenant,
                            source=cfg.source_network,
                            event_id=_opaque_event_id("O", ben_entry_id, 4),
                            event_type="network.endpoint",
                            occurred_at=tb + timedelta(seconds=4_500),
                            received_at=tb + timedelta(seconds=4_505),
                            available_at=tb + timedelta(seconds=4_510),
                            trace_id=trace_b,
                            subject_ref=p_ben.subject_ref,
                            session_ref=sess_b,
                            observed_device_ref=dev_ben,
                            endpoint_label=isp_do.label,
                            proxy_signal="none",
                            longitude=isp_do.coordinate.longitude,
                            latitude=isp_do.coordinate.latitude,
                            precision_meters=isp_do.uncertainty_meters,
                            confidence=0.81,
                            physical_position_established=False,
                        ),
                        dortmund_coord,
                        dortmund_muni,
                    ),
                    (
                        ObservationRecord(
                            tenant_id=tenant,
                            source=cfg.source_sensor,
                            event_id=_opaque_event_id("O", ben_entry_id, 5),
                            event_type="physical.estimate",
                            occurred_at=tb + timedelta(seconds=4_510),
                            received_at=tb + timedelta(seconds=4_514),
                            available_at=tb + timedelta(seconds=4_518),
                            trace_id=trace_b,
                            subject_ref=p_ben.subject_ref,
                            session_ref=sess_b,
                            observed_device_ref=dev_ben,
                            endpoint_label=None,
                            proxy_signal="none",
                            longitude=dortmund_coord.longitude,
                            latitude=dortmund_coord.latitude,
                            precision_meters=55.0,
                            confidence=0.91,
                            physical_position_established=True,
                        ),
                        dortmund_coord,
                        dortmund_muni,
                    ),
                    (
                        TransferIntentEvent(
                            tenant_id=tenant,
                            source=cfg.source_ledger,
                            event_id=_opaque_event_id("T", ben_entry_id, 6),
                            event_type="transfer.requested",
                            occurred_at=tb + timedelta(seconds=4_540),
                            received_at=tb + timedelta(seconds=4_542),
                            available_at=tb + timedelta(seconds=4_546),
                            trace_id=trace_b,
                            subject_ref=p_ben.subject_ref,
                            session_ref=sess_b,
                            account_ref=accounts_by_subj[p_ben.subject_ref],
                            beneficiary_ref=payee_b,
                            intent_ref=intent_b,
                            intent_version=1,
                            amount_minor=amt_b,
                            currency="EUR",
                            channel="mobile",
                            idempotency_key=idem_b,
                            expires_at=tb + timedelta(seconds=4_840),
                            new_beneficiary=False,
                        ),
                        dortmund_coord,
                        dortmund_muni,
                    ),
                    (
                        TransferIntentEvent(
                            tenant_id=tenant,
                            source=cfg.source_ledger,
                            event_id=_opaque_event_id("T", ben_entry_id, 7),
                            event_type="transfer.posted",
                            occurred_at=tb + timedelta(seconds=4_548),
                            received_at=tb + timedelta(seconds=4_550),
                            available_at=tb + timedelta(seconds=4_554),
                            trace_id=trace_b,
                            subject_ref=p_ben.subject_ref,
                            session_ref=sess_b,
                            account_ref=accounts_by_subj[p_ben.subject_ref],
                            beneficiary_ref=payee_b,
                            intent_ref=intent_b,
                            intent_version=1,
                            amount_minor=amt_b,
                            currency="EUR",
                            channel="mobile",
                            idempotency_key=idem_b,
                            expires_at=tb + timedelta(seconds=4_840),
                            new_beneficiary=False,
                        ),
                        dortmund_coord,
                        dortmund_muni,
                    ),
                ]
                _record_episode(
                    pair_id=pair_id,
                    catalogue_entry_id=ben_entry_id,
                    incident_truth_id=ben_record_id,
                    scenario_name="p09_benign_feasible_travel_without_fraud",
                    pair_role="benign_lookalike",
                    primary_family="benign_lookalike",
                    threat_labels=(),
                    severity="low",
                    evaluation_split=split,
                    event_order_variant="feasible_two_city_journey_then_payment",
                    uses_familiar_device=True,
                    has_low_value_suspicious_transfer=False,
                    has_valid_high_value_purchase=False,
                    has_travel_without_fraud=True,
                    is_compromised_truth=False,
                    is_fraud_truth=False,
                    episode_events=ben_events,
                    outcome_label="legitimate",
                    dispute_window_days=30,
                    adjudication_delay_hours=36,
                )
                all_pairs.append(
                    CataloguePairSpec(
                        pair_id=pair_id,
                        base_pair_code=base_pair,
                        replicate_index=rep_idx,
                        incident_family="inconsistent_device_observations",
                        evaluation_split=split,
                        incident_entry_id=inc_entry_id,
                        benign_entry_id=ben_entry_id,
                        incident_truth_id=inc_truth_id,
                        benign_record_id=ben_record_id,
                        test_question="Does temporal travel feasibility distinguish a legitimate regional/long-distance trip from concurrent incompatible high-confidence observations?",
                        incident_description="High-confidence physical observations in Münster and Dortmund 180 seconds apart (~50 km, >250 m/s) paired with a refused new-beneficiary transfer.",
                        benign_description="Feasible Münster-to-Dortmund journey over 75 minutes (~11 m/s) on enrolled device followed by a legitimate payment upon arrival.",
                    )
                )

            elif base_pair == "PAIR-07":
                # --------------------------------------------------------------
                # PAIR-07: unusual_transfer_activity (3 distinct rapid suspicious
                #       requests including a EUR 8.00 probe) vs payment retry /
                #       delayed receipt
                # --------------------------------------------------------------
                p_inc = _pick_profile(ranked_profiles, rep_idx * 3 + 12)
                p_ben = _pick_profile(ranked_profiles, rep_idx * 3 + 13)
                c_inc, m_inc = _profile_home_coord(catalog, p_inc)
                c_ben, m_ben = _profile_home_coord(catalog, p_ben)
                isp_ben = catalog.isp_for_municipality(m_ben)

                t0 = _episode_base_time(p_idx, 0, rep_idx)
                sess_i = _opaque_session(inc_entry_id, "s1")
                trace_i = _opaque_trace(inc_entry_id, "t1")
                dev_i = _opaque_device(inc_entry_id, "d1")
                int1, idem1 = _opaque_intent(inc_entry_id, "x1")
                int2, idem2 = _opaque_intent(inc_entry_id, "x2")
                int3, idem3 = _opaque_intent(inc_entry_id, "x3")
                py1 = _opaque_payee(inc_entry_id, "p1")
                py2 = _opaque_payee(inc_entry_id, "p2")
                py3 = _opaque_payee(inc_entry_id, "p3")

                inc_events = [
                    (
                        AuthenticationEvent(
                            tenant_id=tenant,
                            source=cfg.source_auth,
                            event_id=_opaque_event_id("A", inc_entry_id, 1),
                            event_type="auth.login",
                            occurred_at=t0,
                            received_at=t0 + timedelta(seconds=2),
                            available_at=t0 + timedelta(seconds=5),
                            trace_id=trace_i,
                            issuer=cfg.issuer,
                            subject_ref=p_inc.subject_ref,
                            session_ref=sess_i,
                            verification_class="aal1",
                            result="succeeded",
                            observed_device_ref=dev_i,
                            mfa_fresh=False,
                        ),
                        c_inc,
                        m_inc,
                    ),
                    (
                        ObservationRecord(
                            tenant_id=tenant,
                            source=cfg.source_network,
                            event_id=_opaque_event_id("O", inc_entry_id, 2),
                            event_type="network.endpoint",
                            occurred_at=t0 + timedelta(seconds=3),
                            received_at=t0 + timedelta(seconds=7),
                            available_at=t0 + timedelta(seconds=11),
                            trace_id=trace_i,
                            subject_ref=p_inc.subject_ref,
                            session_ref=sess_i,
                            observed_device_ref=dev_i,
                            endpoint_label=zrh_hub.label,
                            proxy_signal="confirmed",
                            longitude=zrh_hub.coordinate.longitude,
                            latitude=zrh_hub.coordinate.latitude,
                            precision_meters=zrh_hub.representative_uncertainty_meters,
                            confidence=0.71,
                            physical_position_established=False,
                        ),
                        c_inc,
                        m_inc,
                    ),
                    # Distinct request 1: low-value EUR 8.00 probe
                    (
                        TransferIntentEvent(
                            tenant_id=tenant,
                            source=cfg.source_ledger,
                            event_id=_opaque_event_id("T", inc_entry_id, 3),
                            event_type="transfer.requested",
                            occurred_at=t0 + timedelta(seconds=20),
                            received_at=t0 + timedelta(seconds=22),
                            available_at=t0 + timedelta(seconds=25),
                            trace_id=trace_i,
                            subject_ref=p_inc.subject_ref,
                            session_ref=sess_i,
                            account_ref=accounts_by_subj[p_inc.subject_ref],
                            beneficiary_ref=py1,
                            intent_ref=int1,
                            intent_version=1,
                            amount_minor=800,
                            currency="EUR",
                            channel="web",
                            idempotency_key=idem1,
                            expires_at=t0 + timedelta(minutes=5),
                            new_beneficiary=True,
                        ),
                        c_inc,
                        m_inc,
                    ),
                    (
                        TransferIntentEvent(
                            tenant_id=tenant,
                            source=cfg.source_ledger,
                            event_id=_opaque_event_id("T", inc_entry_id, 4),
                            event_type="transfer.posted",
                            occurred_at=t0 + timedelta(seconds=26),
                            received_at=t0 + timedelta(seconds=28),
                            available_at=t0 + timedelta(seconds=32),
                            trace_id=trace_i,
                            subject_ref=p_inc.subject_ref,
                            session_ref=sess_i,
                            account_ref=accounts_by_subj[p_inc.subject_ref],
                            beneficiary_ref=py1,
                            intent_ref=int1,
                            intent_version=1,
                            amount_minor=800,
                            currency="EUR",
                            channel="web",
                            idempotency_key=idem1,
                            expires_at=t0 + timedelta(minutes=5),
                            new_beneficiary=True,
                        ),
                        c_inc,
                        m_inc,
                    ),
                    # Distinct request 2: rapid escalation EUR 490.00
                    (
                        TransferIntentEvent(
                            tenant_id=tenant,
                            source=cfg.source_ledger,
                            event_id=_opaque_event_id("T", inc_entry_id, 5),
                            event_type="transfer.requested",
                            occurred_at=t0 + timedelta(seconds=68),
                            received_at=t0 + timedelta(seconds=70),
                            available_at=t0 + timedelta(seconds=74),
                            trace_id=trace_i,
                            subject_ref=p_inc.subject_ref,
                            session_ref=sess_i,
                            account_ref=accounts_by_subj[p_inc.subject_ref],
                            beneficiary_ref=py2,
                            intent_ref=int2,
                            intent_version=1,
                            amount_minor=49_000,
                            currency="EUR",
                            channel="web",
                            idempotency_key=idem2,
                            expires_at=t0 + timedelta(minutes=6),
                            new_beneficiary=True,
                        ),
                        c_inc,
                        m_inc,
                    ),
                    (
                        TransferIntentEvent(
                            tenant_id=tenant,
                            source=cfg.source_ledger,
                            event_id=_opaque_event_id("T", inc_entry_id, 6),
                            event_type="transfer.posted",
                            occurred_at=t0 + timedelta(seconds=75),
                            received_at=t0 + timedelta(seconds=78),
                            available_at=t0 + timedelta(seconds=82),
                            trace_id=trace_i,
                            subject_ref=p_inc.subject_ref,
                            session_ref=sess_i,
                            account_ref=accounts_by_subj[p_inc.subject_ref],
                            beneficiary_ref=py2,
                            intent_ref=int2,
                            intent_version=1,
                            amount_minor=49_000,
                            currency="EUR",
                            channel="web",
                            idempotency_key=idem2,
                            expires_at=t0 + timedelta(minutes=6),
                            new_beneficiary=True,
                        ),
                        c_inc,
                        m_inc,
                    ),
                    # Distinct request 3: structuring burst EUR 980.00 (refused)
                    (
                        TransferIntentEvent(
                            tenant_id=tenant,
                            source=cfg.source_ledger,
                            event_id=_opaque_event_id("T", inc_entry_id, 7),
                            event_type="transfer.requested",
                            occurred_at=t0 + timedelta(seconds=125),
                            received_at=t0 + timedelta(seconds=127),
                            available_at=t0 + timedelta(seconds=131),
                            trace_id=trace_i,
                            subject_ref=p_inc.subject_ref,
                            session_ref=sess_i,
                            account_ref=accounts_by_subj[p_inc.subject_ref],
                            beneficiary_ref=py3,
                            intent_ref=int3,
                            intent_version=1,
                            amount_minor=98_000,
                            currency="EUR",
                            channel="web",
                            idempotency_key=idem3,
                            expires_at=t0 + timedelta(minutes=7),
                            new_beneficiary=True,
                        ),
                        c_inc,
                        m_inc,
                    ),
                    (
                        TransferIntentEvent(
                            tenant_id=tenant,
                            source=cfg.source_ledger,
                            event_id=_opaque_event_id("T", inc_entry_id, 8),
                            event_type="transfer.refused",
                            occurred_at=t0 + timedelta(seconds=133),
                            received_at=t0 + timedelta(seconds=136),
                            available_at=t0 + timedelta(seconds=140),
                            trace_id=trace_i,
                            subject_ref=p_inc.subject_ref,
                            session_ref=sess_i,
                            account_ref=accounts_by_subj[p_inc.subject_ref],
                            beneficiary_ref=py3,
                            intent_ref=int3,
                            intent_version=1,
                            amount_minor=98_000,
                            currency="EUR",
                            channel="web",
                            idempotency_key=idem3,
                            expires_at=t0 + timedelta(minutes=7),
                            new_beneficiary=True,
                        ),
                        c_inc,
                        m_inc,
                    ),
                ]
                _record_episode(
                    pair_id=pair_id,
                    catalogue_entry_id=inc_entry_id,
                    incident_truth_id=inc_truth_id,
                    scenario_name="p09_unusual_transfer_activity_structuring_burst",
                    pair_role="incident",
                    primary_family="unusual_transfer_activity",
                    threat_labels=("unusual_transfer_activity", "new_beneficiary_fraud"),
                    severity="high",
                    evaluation_split=split,
                    event_order_variant="burst_multi_intent_sequence",
                    uses_familiar_device=False,
                    has_low_value_suspicious_transfer=True,
                    has_valid_high_value_purchase=False,
                    has_travel_without_fraud=False,
                    is_compromised_truth=False,
                    is_fraud_truth=True,
                    episode_events=inc_events,
                    outcome_label="fraud",
                    dispute_window_days=45,
                    adjudication_delay_hours=24,
                )

                # Benign lookalike: single logical payment with delayed receipt / availability lag
                tb = _episode_base_time(p_idx, 1, rep_idx)
                sess_b = _opaque_session(ben_entry_id, "s1")
                trace_b = _opaque_trace(ben_entry_id, "t1")
                dev_b = _enrolled_primary_device(p_ben)
                intent_b, idem_b = _opaque_intent(ben_entry_id, "x1")
                payee_b = _opaque_payee(ben_entry_id, "p1")
                amt_b = 42_000 + pair_rng.randint(0, 5_000)

                ben_events = [
                    (
                        AuthenticationEvent(
                            tenant_id=tenant,
                            source=cfg.source_auth,
                            event_id=_opaque_event_id("A", ben_entry_id, 1),
                            event_type="auth.login",
                            occurred_at=tb,
                            received_at=tb + timedelta(seconds=2),
                            available_at=tb + timedelta(seconds=5),
                            trace_id=trace_b,
                            issuer=cfg.issuer,
                            subject_ref=p_ben.subject_ref,
                            session_ref=sess_b,
                            verification_class="aal2",
                            result="succeeded",
                            observed_device_ref=dev_b,
                            mfa_fresh=True,
                        ),
                        c_ben,
                        m_ben,
                    ),
                    (
                        ObservationRecord(
                            tenant_id=tenant,
                            source=cfg.source_network,
                            event_id=_opaque_event_id("O", ben_entry_id, 2),
                            event_type="network.endpoint",
                            occurred_at=tb + timedelta(seconds=2),
                            received_at=tb + timedelta(seconds=5),
                            available_at=tb + timedelta(seconds=9),
                            trace_id=trace_b,
                            subject_ref=p_ben.subject_ref,
                            session_ref=sess_b,
                            observed_device_ref=dev_b,
                            endpoint_label=isp_ben.label,
                            proxy_signal="none",
                            longitude=isp_ben.coordinate.longitude,
                            latitude=isp_ben.coordinate.latitude,
                            precision_meters=isp_ben.uncertainty_meters,
                            confidence=0.80,
                            physical_position_established=False,
                        ),
                        c_ben,
                        m_ben,
                    ),
                    (
                        TransferIntentEvent(
                            tenant_id=tenant,
                            source=cfg.source_ledger,
                            event_id=_opaque_event_id("T", ben_entry_id, 3),
                            event_type="transfer.requested",
                            occurred_at=tb + timedelta(seconds=20),
                            received_at=tb + timedelta(seconds=22),
                            available_at=tb + timedelta(seconds=25),
                            trace_id=trace_b,
                            subject_ref=p_ben.subject_ref,
                            session_ref=sess_b,
                            account_ref=accounts_by_subj[p_ben.subject_ref],
                            beneficiary_ref=payee_b,
                            intent_ref=intent_b,
                            intent_version=1,
                            amount_minor=amt_b,
                            currency="EUR",
                            channel="web",
                            idempotency_key=idem_b,
                            expires_at=tb + timedelta(minutes=10),
                            new_beneficiary=False,
                        ),
                        c_ben,
                        m_ben,
                    ),
                    (
                        TransferIntentEvent(
                            tenant_id=tenant,
                            source=cfg.source_ledger,
                            event_id=_opaque_event_id("T", ben_entry_id, 4),
                            event_type="transfer.posted",
                            occurred_at=tb + timedelta(seconds=28),
                            received_at=tb + timedelta(seconds=95),
                            available_at=tb + timedelta(seconds=150),  # Delayed receipt availability
                            trace_id=trace_b,
                            subject_ref=p_ben.subject_ref,
                            session_ref=sess_b,
                            account_ref=accounts_by_subj[p_ben.subject_ref],
                            beneficiary_ref=payee_b,
                            intent_ref=intent_b,
                            intent_version=1,
                            amount_minor=amt_b,
                            currency="EUR",
                            channel="web",
                            idempotency_key=idem_b,
                            expires_at=tb + timedelta(minutes=10),
                            new_beneficiary=False,
                        ),
                        c_ben,
                        m_ben,
                    ),
                    (
                        ObservationRecord(
                            tenant_id=tenant,
                            source=cfg.source_processor,
                            event_id=_opaque_event_id("O", ben_entry_id, 5),
                            event_type="processor.event",
                            occurred_at=tb + timedelta(seconds=30),
                            received_at=tb + timedelta(seconds=102),
                            available_at=tb + timedelta(seconds=165),
                            trace_id=trace_b,
                            subject_ref=p_ben.subject_ref,
                            session_ref=sess_b,
                            observed_device_ref=None,
                            endpoint_label=f"Processor Hub ({fra_hub.label})",
                            proxy_signal="none",
                            longitude=fra_hub.coordinate.longitude,
                            latitude=fra_hub.coordinate.latitude,
                            precision_meters=fra_hub.representative_uncertainty_meters,
                            confidence=0.95,
                            physical_position_established=False,
                        ),
                        c_ben,
                        m_ben,
                    ),
                ]
                _record_episode(
                    pair_id=pair_id,
                    catalogue_entry_id=ben_entry_id,
                    incident_truth_id=ben_record_id,
                    scenario_name="p09_benign_payment_retry_delayed_receipt",
                    pair_role="benign_lookalike",
                    primary_family="benign_lookalike",
                    threat_labels=(),
                    severity="low",
                    evaluation_split=split,
                    event_order_variant="delayed_availability_receipt",
                    uses_familiar_device=True,
                    has_low_value_suspicious_transfer=False,
                    has_valid_high_value_purchase=False,
                    has_travel_without_fraud=False,
                    is_compromised_truth=False,
                    is_fraud_truth=False,
                    episode_events=ben_events,
                    outcome_label="legitimate",
                    dispute_window_days=30,
                    adjudication_delay_hours=36,
                )
                all_pairs.append(
                    CataloguePairSpec(
                        pair_id=pair_id,
                        base_pair_code=base_pair,
                        replicate_index=rep_idx,
                        incident_family="unusual_transfer_activity",
                        evaluation_split=split,
                        incident_entry_id=inc_entry_id,
                        benign_entry_id=ben_entry_id,
                        incident_truth_id=inc_truth_id,
                        benign_record_id=ben_record_id,
                        test_question="Does deduplication preserve incident meaning between distinct suspicious structuring requests and a benign payment retry or delayed receipt?",
                        incident_description="Three distinct rapid transfer intents (EUR 8.00 probe, EUR 490.00, EUR 980.00) to new beneficiaries within 2.5 minutes.",
                        benign_description="Single logical payment with identical intent/idempotency keys and delayed posting/processor receipt availability.",
                    )
                )

            elif base_pair == "PAIR-08":
                # --------------------------------------------------------------
                # PAIR-08 (reserved unseen_holdout): coordinated_accounts
                #       (3 distinct accounts funneling through shared unapproved
                #       device & shared payee) vs benign shared-gateway peer split
                # --------------------------------------------------------------
                base_off = rep_idx * 5
                p_a = _pick_profile(ranked_profiles, base_off)
                p_b = _pick_profile(ranked_profiles, base_off + 1)
                p_c = _pick_profile(ranked_profiles, base_off + 2)
                if len({p_a.subject_ref, p_b.subject_ref, p_c.subject_ref}) < 3:
                    p_a, p_b, p_c = ranked_profiles[0], ranked_profiles[1], ranked_profiles[2]

                c_a, m_a = _profile_home_coord(catalog, p_a)
                c_b, m_b = _profile_home_coord(catalog, p_b)
                c_c, m_c = _profile_home_coord(catalog, p_c)

                t0 = _episode_base_time(p_idx, 0, rep_idx)
                shared_bad_dev = _opaque_device(inc_entry_id, "shared")
                shared_ext_payee = _opaque_payee(inc_entry_id, "shared_ext")
                sess_a = _opaque_session(inc_entry_id, "sa")
                sess_b = _opaque_session(inc_entry_id, "sb")
                sess_c = _opaque_session(inc_entry_id, "sc")
                tr_a = _opaque_trace(inc_entry_id, "ta")
                tr_b = _opaque_trace(inc_entry_id, "tb")
                tr_c = _opaque_trace(inc_entry_id, "tc")
                in_a, id_a = _opaque_intent(inc_entry_id, "xa")
                in_b, id_b = _opaque_intent(inc_entry_id, "xb")
                in_c, id_c = _opaque_intent(inc_entry_id, "xc")

                inc_events = [
                    # Account A -> Account C (internal hop)
                    (
                        AuthenticationEvent(
                            tenant_id=tenant,
                            source=cfg.source_auth,
                            event_id=_opaque_event_id("A", inc_entry_id, 1),
                            event_type="auth.login",
                            occurred_at=t0,
                            received_at=t0 + timedelta(seconds=2),
                            available_at=t0 + timedelta(seconds=5),
                            trace_id=tr_a,
                            issuer=cfg.issuer,
                            subject_ref=p_a.subject_ref,
                            session_ref=sess_a,
                            verification_class="aal1",
                            result="succeeded",
                            observed_device_ref=shared_bad_dev,
                            mfa_fresh=False,
                        ),
                        c_a,
                        m_a,
                    ),
                    (
                        ObservationRecord(
                            tenant_id=tenant,
                            source=cfg.source_network,
                            event_id=_opaque_event_id("O", inc_entry_id, 2),
                            event_type="network.endpoint",
                            occurred_at=t0 + timedelta(seconds=3),
                            received_at=t0 + timedelta(seconds=7),
                            available_at=t0 + timedelta(seconds=11),
                            trace_id=tr_a,
                            subject_ref=p_a.subject_ref,
                            session_ref=sess_a,
                            observed_device_ref=shared_bad_dev,
                            endpoint_label=ams_hub.label,
                            proxy_signal="confirmed",
                            longitude=ams_hub.coordinate.longitude,
                            latitude=ams_hub.coordinate.latitude,
                            precision_meters=ams_hub.representative_uncertainty_meters,
                            confidence=0.73,
                            physical_position_established=False,
                        ),
                        c_a,
                        m_a,
                    ),
                    (
                        TransferIntentEvent(
                            tenant_id=tenant,
                            source=cfg.source_ledger,
                            event_id=_opaque_event_id("T", inc_entry_id, 3),
                            event_type="transfer.requested",
                            occurred_at=t0 + timedelta(seconds=18),
                            received_at=t0 + timedelta(seconds=20),
                            available_at=t0 + timedelta(seconds=24),
                            trace_id=tr_a,
                            subject_ref=p_a.subject_ref,
                            session_ref=sess_a,
                            account_ref=accounts_by_subj[p_a.subject_ref],
                            beneficiary_ref=accounts_by_subj[p_c.subject_ref],
                            intent_ref=in_a,
                            intent_version=1,
                            amount_minor=45_000,
                            currency="EUR",
                            channel="web",
                            idempotency_key=id_a,
                            expires_at=t0 + timedelta(minutes=6),
                            new_beneficiary=True,
                        ),
                        c_a,
                        m_a,
                    ),
                    (
                        TransferIntentEvent(
                            tenant_id=tenant,
                            source=cfg.source_ledger,
                            event_id=_opaque_event_id("T", inc_entry_id, 4),
                            event_type="transfer.posted",
                            occurred_at=t0 + timedelta(seconds=25),
                            received_at=t0 + timedelta(seconds=28),
                            available_at=t0 + timedelta(seconds=32),
                            trace_id=tr_a,
                            subject_ref=p_a.subject_ref,
                            session_ref=sess_a,
                            account_ref=accounts_by_subj[p_a.subject_ref],
                            beneficiary_ref=accounts_by_subj[p_c.subject_ref],
                            intent_ref=in_a,
                            intent_version=1,
                            amount_minor=45_000,
                            currency="EUR",
                            channel="web",
                            idempotency_key=id_a,
                            expires_at=t0 + timedelta(minutes=6),
                            new_beneficiary=True,
                        ),
                        c_a,
                        m_a,
                    ),
                    # Account B -> Account C (fan-in using same unapproved device & proxy hub)
                    (
                        AuthenticationEvent(
                            tenant_id=tenant,
                            source=cfg.source_auth,
                            event_id=_opaque_event_id("A", inc_entry_id, 5),
                            event_type="auth.login",
                            occurred_at=t0 + timedelta(seconds=55),
                            received_at=t0 + timedelta(seconds=57),
                            available_at=t0 + timedelta(seconds=61),
                            trace_id=tr_b,
                            issuer=cfg.issuer,
                            subject_ref=p_b.subject_ref,
                            session_ref=sess_b,
                            verification_class="aal1",
                            result="succeeded",
                            observed_device_ref=shared_bad_dev,
                            mfa_fresh=False,
                        ),
                        c_b,
                        m_b,
                    ),
                    (
                        ObservationRecord(
                            tenant_id=tenant,
                            source=cfg.source_network,
                            event_id=_opaque_event_id("O", inc_entry_id, 6),
                            event_type="network.endpoint",
                            occurred_at=t0 + timedelta(seconds=57),
                            received_at=t0 + timedelta(seconds=60),
                            available_at=t0 + timedelta(seconds=64),
                            trace_id=tr_b,
                            subject_ref=p_b.subject_ref,
                            session_ref=sess_b,
                            observed_device_ref=shared_bad_dev,
                            endpoint_label=ams_hub.label,
                            proxy_signal="confirmed",
                            longitude=ams_hub.coordinate.longitude,
                            latitude=ams_hub.coordinate.latitude,
                            precision_meters=ams_hub.representative_uncertainty_meters,
                            confidence=0.73,
                            physical_position_established=False,
                        ),
                        c_b,
                        m_b,
                    ),
                    (
                        TransferIntentEvent(
                            tenant_id=tenant,
                            source=cfg.source_ledger,
                            event_id=_opaque_event_id("T", inc_entry_id, 7),
                            event_type="transfer.requested",
                            occurred_at=t0 + timedelta(seconds=72),
                            received_at=t0 + timedelta(seconds=75),
                            available_at=t0 + timedelta(seconds=79),
                            trace_id=tr_b,
                            subject_ref=p_b.subject_ref,
                            session_ref=sess_b,
                            account_ref=accounts_by_subj[p_b.subject_ref],
                            beneficiary_ref=accounts_by_subj[p_c.subject_ref],
                            intent_ref=in_b,
                            intent_version=1,
                            amount_minor=47_500,
                            currency="EUR",
                            channel="web",
                            idempotency_key=id_b,
                            expires_at=t0 + timedelta(minutes=7),
                            new_beneficiary=True,
                        ),
                        c_b,
                        m_b,
                    ),
                    (
                        TransferIntentEvent(
                            tenant_id=tenant,
                            source=cfg.source_ledger,
                            event_id=_opaque_event_id("T", inc_entry_id, 8),
                            event_type="transfer.posted",
                            occurred_at=t0 + timedelta(seconds=80),
                            received_at=t0 + timedelta(seconds=83),
                            available_at=t0 + timedelta(seconds=87),
                            trace_id=tr_b,
                            subject_ref=p_b.subject_ref,
                            session_ref=sess_b,
                            account_ref=accounts_by_subj[p_b.subject_ref],
                            beneficiary_ref=accounts_by_subj[p_c.subject_ref],
                            intent_ref=in_b,
                            intent_version=1,
                            amount_minor=47_500,
                            currency="EUR",
                            channel="web",
                            idempotency_key=id_b,
                            expires_at=t0 + timedelta(minutes=7),
                            new_beneficiary=True,
                        ),
                        c_b,
                        m_b,
                    ),
                    # Account C forwards aggregated proceeds rapidly to shared external payee
                    (
                        AuthenticationEvent(
                            tenant_id=tenant,
                            source=cfg.source_auth,
                            event_id=_opaque_event_id("A", inc_entry_id, 9),
                            event_type="auth.login",
                            occurred_at=t0 + timedelta(seconds=140),
                            received_at=t0 + timedelta(seconds=142),
                            available_at=t0 + timedelta(seconds=146),
                            trace_id=tr_c,
                            issuer=cfg.issuer,
                            subject_ref=p_c.subject_ref,
                            session_ref=sess_c,
                            verification_class="aal1",
                            result="succeeded",
                            observed_device_ref=shared_bad_dev,
                            mfa_fresh=False,
                        ),
                        c_c,
                        m_c,
                    ),
                    (
                        TransferIntentEvent(
                            tenant_id=tenant,
                            source=cfg.source_ledger,
                            event_id=_opaque_event_id("T", inc_entry_id, 10),
                            event_type="transfer.requested",
                            occurred_at=t0 + timedelta(seconds=158),
                            received_at=t0 + timedelta(seconds=161),
                            available_at=t0 + timedelta(seconds=165),
                            trace_id=tr_c,
                            subject_ref=p_c.subject_ref,
                            session_ref=sess_c,
                            account_ref=accounts_by_subj[p_c.subject_ref],
                            beneficiary_ref=shared_ext_payee,
                            intent_ref=in_c,
                            intent_version=1,
                            amount_minor=91_500,
                            currency="EUR",
                            channel="web",
                            idempotency_key=id_c,
                            expires_at=t0 + timedelta(minutes=9),
                            new_beneficiary=True,
                        ),
                        c_c,
                        m_c,
                    ),
                    (
                        TransferIntentEvent(
                            tenant_id=tenant,
                            source=cfg.source_ledger,
                            event_id=_opaque_event_id("T", inc_entry_id, 11),
                            event_type="transfer.posted",
                            occurred_at=t0 + timedelta(seconds=166),
                            received_at=t0 + timedelta(seconds=169),
                            available_at=t0 + timedelta(seconds=174),
                            trace_id=tr_c,
                            subject_ref=p_c.subject_ref,
                            session_ref=sess_c,
                            account_ref=accounts_by_subj[p_c.subject_ref],
                            beneficiary_ref=shared_ext_payee,
                            intent_ref=in_c,
                            intent_version=1,
                            amount_minor=91_500,
                            currency="EUR",
                            channel="web",
                            idempotency_key=id_c,
                            expires_at=t0 + timedelta(minutes=9),
                            new_beneficiary=True,
                        ),
                        c_c,
                        m_c,
                    ),
                ]
                _record_episode(
                    pair_id=pair_id,
                    catalogue_entry_id=inc_entry_id,
                    incident_truth_id=inc_truth_id,
                    scenario_name="p09_coordinated_accounts_fan_in_out_holdout",
                    pair_role="incident",
                    primary_family="coordinated_accounts",
                    threat_labels=(
                        "coordinated_accounts",
                        "unusual_transfer_activity",
                        "new_beneficiary_fraud",
                    ),
                    severity="critical",
                    evaluation_split=split,
                    event_order_variant="coordinated_multi_account_chain",
                    uses_familiar_device=False,
                    has_low_value_suspicious_transfer=False,
                    has_valid_high_value_purchase=False,
                    has_travel_without_fraud=False,
                    is_compromised_truth=True,
                    is_fraud_truth=True,
                    episode_events=inc_events,
                    outcome_label="fraud",
                    dispute_window_days=60,
                    adjudication_delay_hours=72,
                )

                # Benign lookalike: two independent customers on shared corporate gateway
                # performing routine internal P2P split on their own enrolled devices
                pb1 = _pick_profile(ranked_profiles, base_off + 3)
                pb2 = _pick_profile(ranked_profiles, base_off + 4)
                if pb1.subject_ref == pb2.subject_ref:
                    pb1, pb2 = ranked_profiles[0], ranked_profiles[1]
                cb1, mb1 = _profile_home_coord(catalog, pb1)
                cb2, mb2 = _profile_home_coord(catalog, pb2)
                dev_b1 = _enrolled_primary_device(pb1)
                dev_b2 = _enrolled_primary_device(pb2)

                tb = _episode_base_time(p_idx, 1, rep_idx)
                sb1 = _opaque_session(ben_entry_id, "sb1")
                sb2 = _opaque_session(ben_entry_id, "sb2")
                tb1 = _opaque_trace(ben_entry_id, "tb1")
                tb2 = _opaque_trace(ben_entry_id, "tb2")
                ib1, idb1 = _opaque_intent(ben_entry_id, "xb1")
                ib2, idb2 = _opaque_intent(ben_entry_id, "xb2")
                ext_biller = _opaque_payee(ben_entry_id, "biller")

                ben_events = [
                    (
                        AuthenticationEvent(
                            tenant_id=tenant,
                            source=cfg.source_auth,
                            event_id=_opaque_event_id("A", ben_entry_id, 1),
                            event_type="auth.login",
                            occurred_at=tb,
                            received_at=tb + timedelta(seconds=2),
                            available_at=tb + timedelta(seconds=5),
                            trace_id=tb1,
                            issuer=cfg.issuer,
                            subject_ref=pb1.subject_ref,
                            session_ref=sb1,
                            verification_class="aal2",
                            result="succeeded",
                            observed_device_ref=dev_b1,
                            mfa_fresh=True,
                        ),
                        cb1,
                        mb1,
                    ),
                    (
                        ObservationRecord(
                            tenant_id=tenant,
                            source=cfg.source_network,
                            event_id=_opaque_event_id("O", ben_entry_id, 2),
                            event_type="network.endpoint",
                            occurred_at=tb + timedelta(seconds=2),
                            received_at=tb + timedelta(seconds=6),
                            available_at=tb + timedelta(seconds=10),
                            trace_id=tb1,
                            subject_ref=pb1.subject_ref,
                            session_ref=sb1,
                            observed_device_ref=dev_b1,
                            endpoint_label=f"{fra_hub.label} (Corporate Gateway)",
                            proxy_signal="possible",
                            longitude=fra_hub.coordinate.longitude,
                            latitude=fra_hub.coordinate.latitude,
                            precision_meters=25_000.0,
                            confidence=0.62,
                            physical_position_established=False,
                        ),
                        cb1,
                        mb1,
                    ),
                    (
                        TransferIntentEvent(
                            tenant_id=tenant,
                            source=cfg.source_ledger,
                            event_id=_opaque_event_id("T", ben_entry_id, 3),
                            event_type="transfer.requested",
                            occurred_at=tb + timedelta(seconds=25),
                            received_at=tb + timedelta(seconds=27),
                            available_at=tb + timedelta(seconds=31),
                            trace_id=tb1,
                            subject_ref=pb1.subject_ref,
                            session_ref=sb1,
                            account_ref=accounts_by_subj[pb1.subject_ref],
                            beneficiary_ref=accounts_by_subj[pb2.subject_ref],
                            intent_ref=ib1,
                            intent_version=1,
                            amount_minor=12_500,
                            currency="EUR",
                            channel="mobile",
                            idempotency_key=idb1,
                            expires_at=tb + timedelta(minutes=6),
                            new_beneficiary=False,
                        ),
                        cb1,
                        mb1,
                    ),
                    (
                        TransferIntentEvent(
                            tenant_id=tenant,
                            source=cfg.source_ledger,
                            event_id=_opaque_event_id("T", ben_entry_id, 4),
                            event_type="transfer.posted",
                            occurred_at=tb + timedelta(seconds=32),
                            received_at=tb + timedelta(seconds=34),
                            available_at=tb + timedelta(seconds=38),
                            trace_id=tb1,
                            subject_ref=pb1.subject_ref,
                            session_ref=sb1,
                            account_ref=accounts_by_subj[pb1.subject_ref],
                            beneficiary_ref=accounts_by_subj[pb2.subject_ref],
                            intent_ref=ib1,
                            intent_version=1,
                            amount_minor=12_500,
                            currency="EUR",
                            channel="mobile",
                            idempotency_key=idb1,
                            expires_at=tb + timedelta(minutes=6),
                            new_beneficiary=False,
                        ),
                        cb1,
                        mb1,
                    ),
                    (
                        AuthenticationEvent(
                            tenant_id=tenant,
                            source=cfg.source_auth,
                            event_id=_opaque_event_id("A", ben_entry_id, 5),
                            event_type="auth.login",
                            occurred_at=tb + timedelta(seconds=80),
                            received_at=tb + timedelta(seconds=82),
                            available_at=tb + timedelta(seconds=86),
                            trace_id=tb2,
                            issuer=cfg.issuer,
                            subject_ref=pb2.subject_ref,
                            session_ref=sb2,
                            verification_class="aal2",
                            result="succeeded",
                            observed_device_ref=dev_b2,
                            mfa_fresh=True,
                        ),
                        cb2,
                        mb2,
                    ),
                    (
                        ObservationRecord(
                            tenant_id=tenant,
                            source=cfg.source_network,
                            event_id=_opaque_event_id("O", ben_entry_id, 6),
                            event_type="network.endpoint",
                            occurred_at=tb + timedelta(seconds=82),
                            received_at=tb + timedelta(seconds=86),
                            available_at=tb + timedelta(seconds=90),
                            trace_id=tb2,
                            subject_ref=pb2.subject_ref,
                            session_ref=sb2,
                            observed_device_ref=dev_b2,
                            endpoint_label=f"{fra_hub.label} (Corporate Gateway)",
                            proxy_signal="possible",
                            longitude=fra_hub.coordinate.longitude,
                            latitude=fra_hub.coordinate.latitude,
                            precision_meters=25_000.0,
                            confidence=0.62,
                            physical_position_established=False,
                        ),
                        cb2,
                        mb2,
                    ),
                    (
                        TransferIntentEvent(
                            tenant_id=tenant,
                            source=cfg.source_ledger,
                            event_id=_opaque_event_id("T", ben_entry_id, 7),
                            event_type="transfer.requested",
                            occurred_at=tb + timedelta(seconds=110),
                            received_at=tb + timedelta(seconds=112),
                            available_at=tb + timedelta(seconds=116),
                            trace_id=tb2,
                            subject_ref=pb2.subject_ref,
                            session_ref=sb2,
                            account_ref=accounts_by_subj[pb2.subject_ref],
                            beneficiary_ref=ext_biller,
                            intent_ref=ib2,
                            intent_version=1,
                            amount_minor=18_900,
                            currency="EUR",
                            channel="web",
                            idempotency_key=idb2,
                            expires_at=tb + timedelta(minutes=8),
                            new_beneficiary=False,
                        ),
                        cb2,
                        mb2,
                    ),
                    (
                        TransferIntentEvent(
                            tenant_id=tenant,
                            source=cfg.source_ledger,
                            event_id=_opaque_event_id("T", ben_entry_id, 8),
                            event_type="transfer.posted",
                            occurred_at=tb + timedelta(seconds=118),
                            received_at=tb + timedelta(seconds=120),
                            available_at=tb + timedelta(seconds=125),
                            trace_id=tb2,
                            subject_ref=pb2.subject_ref,
                            session_ref=sb2,
                            account_ref=accounts_by_subj[pb2.subject_ref],
                            beneficiary_ref=ext_biller,
                            intent_ref=ib2,
                            intent_version=1,
                            amount_minor=18_900,
                            currency="EUR",
                            channel="web",
                            idempotency_key=idb2,
                            expires_at=tb + timedelta(minutes=8),
                            new_beneficiary=False,
                        ),
                        cb2,
                        mb2,
                    ),
                ]
                _record_episode(
                    pair_id=pair_id,
                    catalogue_entry_id=ben_entry_id,
                    incident_truth_id=ben_record_id,
                    scenario_name="p09_benign_shared_gateway_peer_split_holdout",
                    pair_role="benign_lookalike",
                    primary_family="benign_lookalike",
                    threat_labels=(),
                    severity="low",
                    evaluation_split=split,
                    event_order_variant="independent_enrolled_peer_sessions",
                    uses_familiar_device=True,
                    has_low_value_suspicious_transfer=False,
                    has_valid_high_value_purchase=False,
                    has_travel_without_fraud=False,
                    is_compromised_truth=False,
                    is_fraud_truth=False,
                    episode_events=ben_events,
                    outcome_label="legitimate",
                    dispute_window_days=30,
                    adjudication_delay_hours=48,
                )
                all_pairs.append(
                    CataloguePairSpec(
                        pair_id=pair_id,
                        base_pair_code=base_pair,
                        replicate_index=rep_idx,
                        incident_family="coordinated_accounts",
                        evaluation_split=split,
                        incident_entry_id=inc_entry_id,
                        benign_entry_id=ben_entry_id,
                        incident_truth_id=inc_truth_id,
                        benign_record_id=ben_record_id,
                        test_question="Can unseen holdout evaluation separate a coordinated three-account fan-in/fan-out chain from benign coworkers sharing a corporate gateway?",
                        incident_description="Three accounts coordinate via one unapproved device and proxy hub to fan-in funds to an intermediary account and rapidly forward outward.",
                        benign_description="Two coworkers on a shared corporate gateway use distinct enrolled devices with fresh aal2 authentication for routine P2P and bill payments.",
                    )
                )

    # Canonical deterministic ordering of observable events and evaluation records
    ordered_events = tuple(
        sorted(
            all_events,
            key=lambda ev: (ev.occurred_at, ev.available_at, ev.received_at, ev.source, ev.event_id),
        )
    )
    ordered_event_labels = tuple(
        sorted(
            all_event_labels,
            key=lambda lbl: (lbl.effective_at, lbl.source, lbl.event_id),
        )
    )
    ordered_incidents = tuple(
        sorted(
            all_incidents,
            key=lambda inc: (inc.window_start, inc.pair_id, inc.catalogue_entry_id),
        )
    )
    ordered_pairs = tuple(
        sorted(
            all_pairs,
            key=lambda pr: (pr.replicate_index, pr.base_pair_code, pr.pair_id),
        )
    )
    ordered_sim_truth = tuple(
        sorted(
            all_sim_truth,
            key=lambda tr: (tr.simulator_clock, tr.subject_ref, tr.truth_id),
        )
    )
    ordered_later_outcomes = tuple(
        sorted(
            all_later_outcomes,
            key=lambda out: (out.effective_at, out.observed_at, out.outcome_id),
        )
    )

    # Self-verify every emitted observable event passes FeatureConsumerBoundary cleanly
    max_avail = max((ev.available_at for ev in ordered_events), default=window_end)
    boundary = FeatureConsumerBoundary(
        tenant_id=tenant,
        decision_at=max(window_end, max_avail),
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

    summary = IncidentObservableSummary(
        config_id=observed_phase06.config_id,
        tenant_id=tenant,
        dataset_version_id=observed_phase06.dataset_version_id,
        total_events=len(ordered_events),
        counts_by_type=dict(sorted(Counter(ev.event_type for ev in ordered_events).items())),
        counts_by_source=dict(sorted(Counter(ev.source for ev in ordered_events).items())),
        auth_event_count=sum(1 for ev in ordered_events if isinstance(ev, AuthenticationEvent)),
        observation_event_count=sum(1 for ev in ordered_events if isinstance(ev, ObservationRecord)),
        transfer_event_count=sum(1 for ev in ordered_events if isinstance(ev, TransferIntentEvent)),
        distinct_subjects_observed=len({ev.subject_ref for ev in ordered_events}),
        distinct_traces_observed=len({ev.trace_id for ev in ordered_events}),
        ordered_events_sha256=ordered_events_sha256,
    )

    observable_out = ObservableIncidentOutput(
        config_id=observed_phase06.config_id,
        tenant_id=tenant,
        dataset_version_id=observed_phase06.dataset_version_id,
        window_start_utc=window_start,
        window_end_utc=window_end,
        events=ordered_events,
        fingerprints=fingerprints,
        ordered_events_sha256=ordered_events_sha256,
        summary=summary,
    )

    event_labels_sha256 = _canonical_json_sha256(
        [lbl.model_dump(mode="json") for lbl in ordered_event_labels]
    )
    catalogue_sha256 = _canonical_json_sha256(
        {
            "pairs": [p.model_dump(mode="json") for p in ordered_pairs],
            "incidents": [i.model_dump(mode="json") for i in ordered_incidents],
            "event_labels_sha256": event_labels_sha256,
            "simulation_truth_records": [
                tr.model_dump(mode="json") for tr in ordered_sim_truth
            ],
            "later_outcomes": [lo.model_dump(mode="json") for lo in ordered_later_outcomes],
        }
    )

    catalogue = IncidentCatalogue(
        config_id=observed_phase06.config_id,
        tenant_id=tenant,
        dataset_version_id=observed_phase06.dataset_version_id,
        incident_selection_seed=inc_sel_seed,
        incident_seed=cfg.incident_seed,
        pairs=ordered_pairs,
        incidents=ordered_incidents,
        event_labels=ordered_event_labels,
        simulation_truth_records=ordered_sim_truth,
        later_outcomes=ordered_later_outcomes,
        catalogue_sha256=catalogue_sha256,
    )

    threat_counter: Counter[str] = Counter()
    for inc in ordered_incidents:
        for lbl in inc.threat_labels:
            threat_counter[lbl] += 1

    truth_manifest = IncidentTruthManifest(
        config_id=observed_phase06.config_id,
        tenant_id=tenant,
        dataset_version_id=observed_phase06.dataset_version_id,
        incident_selection_seed=inc_sel_seed,
        incident_seed=cfg.incident_seed,
        pair_count=len(ordered_pairs),
        incident_episode_count=sum(1 for i in ordered_incidents if i.pair_role == "incident"),
        benign_lookalike_episode_count=sum(
            1 for i in ordered_incidents if i.pair_role == "benign_lookalike"
        ),
        family_counts=dict(sorted(Counter(i.primary_family for i in ordered_incidents).items())),
        threat_label_counts=dict(sorted(threat_counter.items())),
        severity_counts=dict(sorted(Counter(i.severity for i in ordered_incidents).items())),
        evaluation_split_counts=dict(
            sorted(Counter(i.provenance.evaluation_split for i in ordered_incidents).items())
        ),
        event_order_variant_counts=dict(
            sorted(Counter(i.event_order_variant for i in ordered_incidents).items())
        ),
        concurrent_threat_episode_count=sum(
            1 for i in ordered_incidents if i.has_concurrent_threat_labels
        ),
        familiar_device_anomalous_session_count=sum(
            1
            for i in ordered_incidents
            if i.pair_role == "incident" and i.uses_familiar_device
        ),
        low_value_suspicious_transfer_count=sum(
            1 for i in ordered_incidents if i.has_low_value_suspicious_transfer
        ),
        valid_high_value_purchase_count=sum(
            1 for i in ordered_incidents if i.has_valid_high_value_purchase
        ),
        travel_without_fraud_count=sum(
            1 for i in ordered_incidents if i.has_travel_without_fraud
        ),
        coordinated_accounts_episode_count=sum(
            1 for i in ordered_incidents if i.primary_family == "coordinated_accounts"
        ),
        event_label_count=len(ordered_event_labels),
        simulation_truth_count=len(ordered_sim_truth),
        later_outcome_count=len(ordered_later_outcomes),
        catalogue_sha256=catalogue_sha256,
        event_labels_sha256=event_labels_sha256,
    )

    return IncidentRun(
        observable=observable_out,
        catalogue=catalogue,
        truth_manifest=truth_manifest,
    )


def replay_catalogue_entry(
    run: IncidentRun,
    catalogue_entry_id: str,
) -> tuple[IncidentObservableEvent, ...]:
    """Replay the exact ordered observable v1 event fixture for one catalogue entry."""
    entry = next(
        (inc for inc in run.catalogue.incidents if inc.catalogue_entry_id == catalogue_entry_id),
        None,
    )
    if entry is None:
        raise KeyError(f"Unknown catalogue_entry_id: {catalogue_entry_id}")
    wanted = set(entry.event_ids)
    return tuple(ev for ev in run.observable.events if ev.event_id in wanted)


def replay_catalogue_pair(
    run: IncidentRun,
    pair_id: str,
) -> tuple[tuple[IncidentObservableEvent, ...], tuple[IncidentObservableEvent, ...]]:
    """Replay ``(incident_events, benign_lookalike_events)`` for one experimental pair."""
    pair = next((p for p in run.catalogue.pairs if p.pair_id == pair_id), None)
    if pair is None:
        raise KeyError(f"Unknown pair_id: {pair_id}")
    return (
        replay_catalogue_entry(run, pair.incident_entry_id),
        replay_catalogue_entry(run, pair.benign_entry_id),
    )


def export_observable_fixture_json(output: ObservableIncidentOutput) -> str:
    """Serialize strictly observable Phase 09 v1 events to deterministic local JSON."""
    return json.dumps(
        output.model_dump(mode="json"),
        sort_keys=True,
        separators=(",", ":"),
    )


def run_phase09_simulation(
    engine: SimulationEngine,
    *,
    banking_config: BankingConfig | None = None,
    observation_config: ObservationConfig | None = None,
    incident_config: IncidentConfig | None = None,
) -> IncidentRun:
    """Run Phases 06A, 07, 08 and 09 end-to-end inside an isolated evaluation harness."""
    observed, truth = engine.run_with_truth()
    banking_run = simulate_banking(observed, truth, config=banking_config)
    obs_run = simulate_observations(
        engine.geo_service,
        observed,
        truth,
        banking_run,
        config=observation_config,
    )
    return simulate_incidents(
        engine.geo_service,
        observed,
        truth,
        banking_run,
        obs_run,
        config=incident_config,
    )
