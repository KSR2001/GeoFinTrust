"""Phase 11 evaluation-only synthetic dataset release builder, splitter, and verifier.

SECURITY & TRUTH BOUNDARY:
- ``PrivateEvaluationManifest`` and ``DatasetReleaseRun`` carry ``_evaluation_only = True``
  and are rejected unconditionally by ``FeatureConsumerBoundary``.
- Online/observable packages MUST NEVER import this module.
- Generated dataset partitions belong strictly in git-ignored local paths
  (``datasets/generated/`` and ``datasets/private/``) and are never committed to Git.
"""

from __future__ import annotations

import gzip
import hashlib
import json
import re
from collections import Counter
from collections.abc import Iterable
from datetime import datetime, timedelta
from pathlib import Path
from typing import ClassVar

from pydantic import Field

from geofintrust.contracts.common import ContractModel, assert_no_secret_fields
from geofintrust.contracts.events import (
    AuthenticationEvent,
    ObservationRecord,
    TransferIntentEvent,
)
from geofintrust.contracts.feature_boundary import (
    TRUTH_ONLY_FIELDS,
    CrossTenantBoundaryError,
    FeatureConsumerBoundary,
    TemporalLeakageError,
    TruthLeakageError,
)
from geofintrust.contracts.truth import LaterOutcomeRecord, SimulationTruthRecord
from geofintrust.datasets.card import render_dataset_card_markdown
from geofintrust.datasets.models import (
    DATASET_GENERATOR_REVISION,
    ChronologicalPartition,
    ChronologicalSplitSpec,
    DataQualityReport,
    DatasetReleaseConfig,
    DatasetReleaseManifest,
    HoldoutSliceSummary,
    LeakageAuditReport,
    LedgerReconciliationReport,
    MissingnessSummary,
    PartitionArtifactRef,
    PrevalenceSummary,
    Sha256Hex,
)
from geofintrust.geography.service import GeographyService
from geofintrust.simulation.banking import BankingConfig, BankingRun, simulate_banking
from geofintrust.simulation.config import (
    SimulationBudgetExceededError,
    SimulationConfig,
    SimulationLimits,
)
from geofintrust.simulation.engine import (
    EventFingerprintEntry,
    SimulationEngine,
    compute_ordered_events_sha256,
)
from geofintrust.simulation.incidents import (
    EventLabelRecord,
    IncidentConfig,
    IncidentLabelRecord,
    simulate_incidents,
)
from geofintrust.simulation.observations import (
    ObservationConfig,
    simulate_observations,
)
from geofintrust.simulation.seeds import SimulationSeeds
from geofintrust.storage.fingerprint import canonical_payload_sha256

DatasetObservableEvent = AuthenticationEvent | ObservationRecord | TransferIntentEvent

_FORBIDDEN_OBSERVABLE_TOKENS: tuple[str, ...] = (
    "fraud",
    "compromise",
    "mule",
    "attacker",
    "benign",
    "lookalike",
    "incident",
    "scenario",
    "holdout",
    "counterexample",
    "suspicious",
    "malicious",
    "structuring",
    "coordinated",
)


class PrivateEvaluationManifest(ContractModel):
    """Evaluation-only manifest retaining private seed metadata and truth partition digests."""

    _evaluation_only: ClassVar[bool] = True

    dataset_id: str = Field(min_length=3, max_length=64)
    dataset_version: str = Field(min_length=3, max_length=32)
    seed_offset: int = Field(ge=0)
    shard_seed_bundles: tuple[str, ...]
    private_partitions: tuple[PartitionArtifactRef, ...] = ()
    event_label_count: int = Field(ge=0)
    incident_episode_count: int = Field(ge=0)
    benign_episode_count: int = Field(ge=0)
    simulation_truth_count: int = Field(ge=0)
    later_outcome_count: int = Field(ge=0)
    scenario_holdout_subjects: tuple[str, ...]
    customer_holdout_subjects: tuple[str, ...]
    unseen_region_subjects: tuple[str, ...]
    truth_isolation_verified: bool = True


class DatasetReleaseRun(ContractModel):
    """Evaluation-only complete Phase 11 dataset release pairing observable and private streams."""

    _evaluation_only: ClassVar[bool] = True

    manifest: DatasetReleaseManifest
    private_manifest: PrivateEvaluationManifest
    observable_events: tuple[DatasetObservableEvent, ...]
    research_balanced_events: tuple[DatasetObservableEvent, ...]
    event_partition_assignments: tuple[tuple[str, str, str, ChronologicalPartition], ...]
    event_labels: tuple[EventLabelRecord, ...]
    incident_labels: tuple[IncidentLabelRecord, ...]
    simulation_truth_records: tuple[SimulationTruthRecord, ...]
    later_outcomes: tuple[LaterOutcomeRecord, ...]

    evaluation_binding: Sha256Hex

    def verify_evaluation_binding(self) -> None:
        """Reject mixed release components before reading labels or reserving subjects."""
        private = self.private_manifest
        public = self.manifest
        if (
            private.dataset_id != public.dataset_id
            or private.dataset_version != public.dataset_version
            or private.seed_offset != public.config_summary.seed_offset
            or self.evaluation_binding != _evaluation_binding(self)
        ):
            raise ValueError("Evaluation inputs do not match the dataset release")

    def subject_holdout_indices(
        self, *, by_region: bool = False
    ) -> tuple[tuple[int, ...], tuple[int, ...]]:
        """Return separate development and holdout row indices into observable_events.

        Fit each regional or customer experiment separately. Reserve scenario
        participants' histories in either fold and respect chronological purges.
        """
        self.verify_evaluation_binding()
        pm = self.private_manifest
        reserved = set(pm.unseen_region_subjects if by_region else pm.customer_holdout_subjects)
        scenarios = set(pm.scenario_holdout_subjects)
        train: list[int] = []
        holdout: list[int] = []
        for i, (ev, assignment) in enumerate(
            zip(self.observable_events, self.event_partition_assignments, strict=True)
        ):
            if assignment[:3] != (ev.tenant_id, ev.source, ev.event_id):
                raise ValueError("Mismatched event partition key")
            if assignment[3] == "purged":
                continue
            subject = f"{ev.tenant_id}:{ev.subject_ref}"
            if subject in reserved:
                holdout.append(i)
            elif assignment[3] == "train" and subject not in scenarios:
                train.append(i)
        return tuple(train), tuple(holdout)


def _evaluation_binding(run: DatasetReleaseRun) -> str:
    """Bind the in-memory builder output without exposing private labels in public metadata.

    Stream each collection to keep working memory bounded. This detects accidental
    substitution within a run. It does not authenticate an untrusted release producer.
    """
    digest = hashlib.sha256()
    for name in DatasetReleaseRun.model_fields:
        if name == "evaluation_binding":
            continue
        value = getattr(run, name)
        rows = value if isinstance(value, tuple) else (value,)
        digest.update(f"{name}:{len(rows)}:".encode())
        for row in rows:
            if isinstance(row, ContractModel):
                encoded = row.model_dump_json().encode()
            else:
                encoded = json.dumps(row, separators=(",", ":")).encode()
            digest.update(len(encoded).to_bytes(8, "big"))
            digest.update(encoded)
    return digest.hexdigest()


def _canonical_sha256(obj: object) -> str:
    encoded = json.dumps(obj, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _percentile(sorted_vals: list[float], pct: float) -> float:
    if not sorted_vals:
        return 0.0
    idx = min(len(sorted_vals) - 1, max(0, int((len(sorted_vals) - 1) * pct)))
    return round(sorted_vals[idx], 3)


def _write_deterministic_jsonl_gz(
    path: Path,
    rows: Iterable[dict],
    *,
    relative_path: str,
    partition_kind: str,
) -> PartitionArtifactRef:
    """Write deterministic gzip-compressed JSONL (mtime=0) and return its SHA-256 metadata."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.is_symlink() or path.parent.is_symlink():
        raise ValueError("Synthetic partitions require a regular output directory")
    with path.open("wb") as raw_fh, gzip.GzipFile(
        filename="", mode="wb", fileobj=raw_fh, compresslevel=6, mtime=0
    ) as gz:
        count = 0
        for row in rows:
            count += 1
            gz.write(json.dumps(row, sort_keys=True, separators=(",", ":")).encode("utf-8") + b"\n")
    with path.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    return PartitionArtifactRef(
        relative_path=relative_path,
        partition_kind=partition_kind,  # type: ignore[arg-type]
        record_count=count,
        sha256=digest,
        byte_size=path.stat().st_size,
    )


def _reconcile_banking_shard(
    banking: BankingRun,
) -> tuple[tuple[int, int, int, int, int, int, int, set[str]], int, int]:
    """Audit one shard's synthetic EUR ledger for balance, reversal linkage, and non-overdraft."""
    settled_ids: set[str] = set()
    settled_count = 0
    reversed_count = 0
    unbalanced = 0
    orphan_reversals = 0
    currencies: set[str] = set()

    for jrn in banking.journals:
        debit, credit = jrn.entries
        currencies.add(debit.currency)
        currencies.add(credit.currency)
        if (
            debit.side != "debit"
            or credit.side != "credit"
            or debit.account_ref == credit.account_ref
            or debit.currency != credit.currency
            or debit.amount_minor != credit.amount_minor
        ):
            unbalanced += 1
        if jrn.reversal_of is None:
            settled_ids.add(jrn.journal_id)
            settled_count += 1
        else:
            reversed_count += 1
            if jrn.reversal_of not in settled_ids:
                orphan_reversals += 1

    customer_refs = {a.account_ref for a in banking.accounts}
    negative_cust = sum(
        1 for acct_ref, bal in banking.closing_balances if acct_ref in customer_refs and bal < 0
    )
    net_balance = sum(bal for _acct_ref, bal in banking.closing_balances)
    return (
        len(banking.accounts),
        len(banking.receipts),
        len(banking.journals),
        settled_count,
        reversed_count,
        unbalanced,
        negative_cust,
        currencies,
    ), orphan_reversals, net_balance


def _assign_single_event_partition(
    occurred_at: datetime,
    available_at: datetime,
    *,
    window_start: datetime,
    train_end: datetime,
    val_start: datetime,
    val_end: datetime,
    cal_start: datetime,
    cal_end: datetime,
    test_start: datetime,
    test_end: datetime,
) -> ChronologicalPartition:
    if window_start <= occurred_at <= train_end and available_at <= train_end:
        return "train"
    if val_start <= occurred_at <= val_end and available_at <= val_end:
        return "validation"
    if cal_start <= occurred_at <= cal_end and available_at <= cal_end:
        return "calibration"
    if test_start <= occurred_at <= test_end and available_at <= test_end:
        return "test"
    return "purged"


def _assign_episode_partition(
    ep_start: datetime,
    ep_max_avail: datetime,
    *,
    window_start: datetime,
    train_end: datetime,
    val_start: datetime,
    val_end: datetime,
    cal_start: datetime,
    cal_end: datetime,
    test_start: datetime,
    test_end: datetime,
) -> ChronologicalPartition:
    """Assign an entire incident/lookalike episode atomically so zero episodes split across cuts."""
    if window_start <= ep_start and ep_max_avail <= train_end:
        return "train"
    if val_start <= ep_start and ep_max_avail <= val_end:
        return "validation"
    if cal_start <= ep_start and ep_max_avail <= cal_end:
        return "calibration"
    if test_start <= ep_start and ep_max_avail <= test_end:
        return "test"
    return "purged"


def build_dataset_release(
    geo_service: GeographyService,
    config: DatasetReleaseConfig | None = None,
    *,
    output_dir: Path | None = None,
    generation_commit: str | None = None,
) -> DatasetReleaseRun:
    """Generate, split, audit, reconcile, and optionally write a Phase 11 synthetic dataset release."""
    cfg = config or DatasetReleaseConfig.from_preset("compact_ci")
    geo_manifest = geo_service.get_active_manifest()
    geo_dv_id = geo_manifest.dataset_version_id
    # Public generator revisions only. Never inspect local Git metadata.
    commit_ref = generation_commit or f"generator-{DATASET_GENERATOR_REVISION}"
    if re.fullmatch(r"[a-fA-F0-9]{7,64}(?:-dirty)?", commit_ref):
        raise ValueError("Use a synthetic release label instead of a repository revision")

    all_observable: list[DatasetObservableEvent] = []
    all_research_balanced: list[DatasetObservableEvent] = []
    all_event_labels: list[EventLabelRecord] = []
    all_incidents: list[IncidentLabelRecord] = []
    all_sim_truth: list[SimulationTruthRecord] = []
    all_later_outcomes: list[LaterOutcomeRecord] = []
    shard_seed_bundles: list[str] = []

    composite_subjects: set[str] = set()
    unseen_region_subjects: set[str] = set()
    unseen_region_set = {m.strip().lower() for m in cfg.unseen_region_municipalities}

    # Ledger reconciliation accumulators
    total_accounts = 0
    total_receipts = 0
    total_journals = 0
    total_settled = 0
    total_reversed = 0
    total_unbalanced = 0
    total_negative_cust = 0
    total_orphan_reversals = 0
    total_net_balance = 0
    currencies_seen: set[str] = set()
    total_background_sessions = 0

    window_start_utc: datetime | None = None
    window_end_utc: datetime | None = None

    for shard_idx in range(1, cfg.num_shards + 1):
        tenant_id = (
            cfg.base_tenant_id
            if cfg.num_shards == 1
            else f"{cfg.base_tenant_id}-S{shard_idx:02d}"
        )
        shard_cfg_id = (
            cfg.dataset_id
            if cfg.num_shards == 1
            else f"{cfg.dataset_id}-S{shard_idx:02d}"
        )
        offset = cfg.seed_offset * 10_007 + (shard_idx - 1) * 1_009
        seeds = SimulationSeeds(
            population_seed=601_001 + offset,
            mobility_seed=602_002 + offset,
            network_noise_seed=603_003 + offset,
            incident_selection_seed=604_004 + offset,
        )
        sim_cfg = SimulationConfig(
            config_id=shard_cfg_id,
            tenant_id=tenant_id,
            local_timezone=cfg.local_timezone,
            start_local_date=cfg.start_local_date,
            num_days=cfg.num_days,
            num_customers=cfg.customers_per_shard,
            seeds=seeds,
            dataset_version_id=geo_dv_id,
            limits=SimulationLimits(
                max_customers=max(1_000, cfg.customers_per_shard),
                max_days=max(90, cfg.num_days),
                max_events=min(2_000_000, max(250_000, cfg.max_total_events)),
                max_scheduled_tasks=min(2_000_000, max(250_000, cfg.max_total_events)),
            ),
        )
        obs06, truth06 = SimulationEngine(geo_service, sim_cfg).run_with_truth()
        bank = simulate_banking(
            obs06,
            truth06,
            BankingConfig(activity_seed=707_007 + offset, max_requests=250_000),
        )
        obs08 = simulate_observations(
            geo_service,
            obs06,
            truth06,
            bank,
            ObservationConfig(observation_seed=808_008 + offset, max_observations=2_000_000),
        )
        inc09 = simulate_incidents(
            geo_service,
            obs06,
            truth06,
            bank,
            obs08,
            IncidentConfig(
                incident_seed=909_009 + offset,
                replicates_per_pair=cfg.replicates_per_pair,
                include_unseen_holdout=cfg.include_unseen_holdout_scenarios,
                max_events=500_000,
            ),
        )

        if window_start_utc is None:
            window_start_utc = obs06.window_start_utc
            window_end_utc = obs06.window_end_utc

        shard_seed_bundles.append(seeds.seed_bundle_id())
        total_background_sessions += len(truth06.sessions)

        for prof in truth06.profiles:
            comp_id = f"{tenant_id}:{prof.subject_ref}"
            composite_subjects.add(comp_id)
            if (
                prof.home_municipality.strip().lower() in unseen_region_set
                or prof.work_municipality.strip().lower() in unseen_region_set
            ):
                unseen_region_subjects.add(comp_id)

        (
            acct_n,
            rcpt_n,
            jrn_n,
            set_n,
            rev_n,
            unbal_n,
            neg_n,
            curr_set,
        ), orphan_n, net_bal = _reconcile_banking_shard(bank)
        total_accounts += acct_n
        total_receipts += rcpt_n
        total_journals += jrn_n
        total_settled += set_n
        total_reversed += rev_n
        total_unbalanced += unbal_n
        total_negative_cust += neg_n
        total_orphan_reversals += orphan_n
        total_net_balance += net_bal
        currencies_seen.update(curr_set)

        # Merge clean observable streams:
        # Phase 06A Auth + Phase 07 Transfers + Phase 08 5-channel noisy observations + Phase 09 Incidents/Lookalikes
        shard_auth = [e for e in obs06.events if isinstance(e, AuthenticationEvent)]
        shard_events: list[DatasetObservableEvent] = [
            *shard_auth,
            *bank.transfer_events,
            *obs08.observable.observations,
            *inc09.observable.events,
        ]
        if len(all_observable) + len(shard_events) > cfg.max_total_events:
            raise SimulationBudgetExceededError(
                f"Phase 11 dataset event ceiling ({cfg.max_total_events}) exceeded"
            )
        all_observable.extend(shard_events)
        all_research_balanced.extend(inc09.observable.events)
        all_event_labels.extend(inc09.catalogue.event_labels)
        all_incidents.extend(inc09.catalogue.incidents)
        all_sim_truth.extend(truth06.truth_records)
        all_sim_truth.extend(inc09.catalogue.simulation_truth_records)
        all_later_outcomes.extend(inc09.catalogue.later_outcomes)

    assert window_start_utc is not None and window_end_utc is not None

    # Canonical ordering across all shards
    ordered_obs = tuple(
        sorted(
            all_observable,
            key=lambda e: (e.occurred_at, e.available_at, e.received_at, e.tenant_id, e.source, e.event_id),
        )
    )
    ordered_balanced = tuple(
        sorted(
            all_research_balanced,
            key=lambda e: (e.occurred_at, e.available_at, e.received_at, e.tenant_id, e.source, e.event_id),
        )
    )

    # 1. Quality, key uniqueness, timestamp order, FeatureConsumerBoundary & non-leakage audit
    seen_keys: set[tuple[str, str, str]] = set()
    dup_or_conflict = 0
    all_utc_ordered = True
    zero_truth_fields = True
    zero_leakage_tokens = True
    boundary_passed = True

    max_avail_by_tenant: dict[str, datetime] = {}
    for ev in ordered_obs:
        prev_max = max_avail_by_tenant.get(ev.tenant_id)
        if prev_max is None or ev.available_at > prev_max:
            max_avail_by_tenant[ev.tenant_id] = ev.available_at
    boundaries = {
        tid: FeatureConsumerBoundary(tenant_id=tid, decision_at=max(window_end_utc, ma))
        for tid, ma in max_avail_by_tenant.items()
    }

    avail_lags: list[float] = []
    obs_total = 0
    missing_coords = 0
    missing_devs = 0
    delayed_avail = 0

    for ev in ordered_obs:
        key = (ev.tenant_id, ev.source, ev.event_id)
        if key in seen_keys:
            dup_or_conflict += 1
        seen_keys.add(key)

        if not (
            ev.occurred_at.utcoffset() == timedelta(0)
            and ev.received_at.utcoffset() == timedelta(0)
            and ev.available_at.utcoffset() == timedelta(0)
            and ev.occurred_at <= ev.received_at <= ev.available_at
        ):
            all_utc_ordered = False

        try:
            boundaries[ev.tenant_id].admit(ev, strict_temporal=True)
        except (
            TruthLeakageError,
            CrossTenantBoundaryError,
            TemporalLeakageError,
            ValueError,
        ):
            boundary_passed = False

        dumped = ev.model_dump(mode="json")
        if not TRUTH_ONLY_FIELDS.isdisjoint(dumped.keys()):
            zero_truth_fields = False
        raw_lower = json.dumps(dumped, sort_keys=True, separators=(",", ":")).lower()
        if any(tok in raw_lower for tok in _FORBIDDEN_OBSERVABLE_TOKENS):
            zero_leakage_tokens = False

        lag_s = max(0.0, (ev.available_at - ev.received_at).total_seconds())
        avail_lags.append(lag_s)
        if ev.available_at > ev.received_at:
            delayed_avail += 1
        if isinstance(ev, ObservationRecord):
            obs_total += 1
            if ev.latitude is None or ev.longitude is None:
                missing_coords += 1
            if (
                ev.event_type in ("network.endpoint", "physical.estimate")
                and ev.observed_device_ref is None
            ):
                missing_devs += 1

    avail_lags.sort()
    missingness = MissingnessSummary(
        total_observations=obs_total,
        missing_coordinate_observations=missing_coords,
        missing_coordinate_rate=round(missing_coords / obs_total, 6) if obs_total else 0.0,
        missing_device_observations=missing_devs,
        missing_device_rate=round(missing_devs / obs_total, 6) if obs_total else 0.0,
        delayed_availability_events=delayed_avail,
        delayed_availability_rate=round(delayed_avail / len(ordered_obs), 6) if ordered_obs else 0.0,
        availability_lag_p50_seconds=_percentile(avail_lags, 0.50),
        availability_lag_p95_seconds=_percentile(avail_lags, 0.95),
        availability_lag_max_seconds=round(avail_lags[-1], 3) if avail_lags else 0.0,
    )

    quality_report = DataQualityReport(
        total_observable_events=len(ordered_obs),
        unique_event_keys=len(seen_keys),
        duplicate_or_conflicting_keys=dup_or_conflict,
        distinct_composite_subjects=len(composite_subjects),
        counts_by_type=dict(sorted(Counter(e.event_type for e in ordered_obs).items())),
        counts_by_source=dict(sorted(Counter(e.source for e in ordered_obs).items())),
        missingness=missingness,
        all_timestamps_utc_ordered=all_utc_ordered,
        feature_boundary_passed=boundary_passed,
        zero_truth_fields_in_observable=zero_truth_fields,
        zero_leakage_tokens_in_observable=zero_leakage_tokens,
    )

    # 2. Chronological split with purge gaps, embargo, and whole-incident atomic assignment
    train_days = max(1, int(cfg.num_days * cfg.train_day_fraction))
    val_days = max(1, int(cfg.num_days * cfg.validation_day_fraction))
    cal_days = max(1, int(cfg.num_days * cfg.calibration_day_fraction))
    test_days = cfg.num_days - train_days - val_days - cal_days
    if test_days < 1:
        raise ValueError("Chronological split leaves zero test days")

    purge_delta = timedelta(hours=cfg.purge_window_hours)
    b1 = window_start_utc + timedelta(days=train_days)
    b2 = b1 + timedelta(days=val_days)
    b3 = b2 + timedelta(days=cal_days)

    train_end = b1 - purge_delta
    val_start = b1
    val_end = b2 - purge_delta
    cal_start = b2
    cal_end = b3 - purge_delta
    test_start = b3
    test_end = window_end_utc

    # Build map of episode events -> atomic partition
    obs_by_event_id = {(e.tenant_id, e.event_id): e for e in ordered_obs}
    episode_partition_by_event_key: dict[tuple[str, str], ChronologicalPartition] = {}
    part_incident_counts: Counter[str] = Counter()
    embargo = timedelta(hours=cfg.label_embargo_hours)
    development_cutoffs = {"train": train_end, "validation": val_end, "calibration": cal_end}
    embargoed_outcomes = 0
    episode_split_violations = 0

    for inc in all_incidents:
        ep_events = [
            obs_by_event_id[(inc.tenant_id, eid)]
            for eid in inc.event_ids
            if (inc.tenant_id, eid) in obs_by_event_id
        ]
        ep_start = min(e.occurred_at for e in ep_events)
        ep_max_avail = max(e.available_at for e in ep_events)
        part = _assign_episode_partition(
            ep_start,
            ep_max_avail,
            window_start=window_start_utc,
            train_end=train_end,
            val_start=val_start,
            val_end=val_end,
            cal_start=cal_start,
            cal_end=cal_end,
            test_start=test_start,
            test_end=test_end,
        )
        # Treat both lookalikes and incidents as unknown until the whole
        # episode has matured. Test labels are retrospective evaluation only.
        cutoff = development_cutoffs.get(part)
        if cutoff and max(inc.adjudicated_at, ep_max_avail + embargo) > cutoff:
            if part == "train":
                embargoed_outcomes += sum(isinstance(ev, TransferIntentEvent) for ev in ep_events)
            part = "purged"
        if inc.pair_role == "incident":
            part_incident_counts[part] += 1
        for ev in ep_events:
            episode_partition_by_event_key[(ev.tenant_id, ev.event_id)] = part

    # Assign every observable event and audit zero future info in train & purge respect
    part_event_counts: Counter[str] = Counter()
    assignments: list[tuple[str, str, str, ChronologicalPartition]] = []
    future_in_train = 0
    purge_violations = 0

    for ev in ordered_obs:
        ep_part = episode_partition_by_event_key.get((ev.tenant_id, ev.event_id))
        if ep_part is not None:
            part = ep_part
        else:
            part = _assign_single_event_partition(
                ev.occurred_at,
                ev.available_at,
                window_start=window_start_utc,
                train_end=train_end,
                val_start=val_start,
                val_end=val_end,
                cal_start=cal_start,
                cal_end=cal_end,
                test_start=test_start,
                test_end=test_end,
            )
        if part == "train" and (ev.occurred_at > train_end or ev.available_at > train_end):
            future_in_train += 1
        if part != "purged" and (
            (train_end < ev.occurred_at < val_start)
            or (val_end < ev.occurred_at < cal_start)
            or (cal_end < ev.occurred_at < test_start)
        ):
            purge_violations += 1
        part_event_counts[part] += 1
        assignments.append((ev.tenant_id, ev.source, ev.event_id, part))

    # Double-check zero split incidents across partitions
    for inc in all_incidents:
        parts_for_inc = {
            episode_partition_by_event_key[(inc.tenant_id, eid)]
            for eid in inc.event_ids
            if (inc.tenant_id, eid) in episode_partition_by_event_key
        }
        if len(parts_for_inc) > 1:
            episode_split_violations += 1

    # Audit actual per-event label availability independently of the episode generator.
    embargo_respected = all(lo.observed_at > lo.effective_at for lo in all_later_outcomes)
    for label in all_event_labels:
        part = episode_partition_by_event_key[(label.tenant_id, label.event_id)]
        cutoff = development_cutoffs.get(part)
        event = obs_by_event_id[(label.tenant_id, label.event_id)]
        if cutoff and max(label.label_available_at, event.available_at + embargo) > cutoff:
            embargo_respected = False

    chrono_splits = ChronologicalSplitSpec(
        window_start_utc=window_start_utc,
        window_end_utc=window_end_utc,
        train_end_utc=train_end,
        validation_start_utc=val_start,
        validation_end_utc=val_end,
        calibration_start_utc=cal_start,
        calibration_end_utc=cal_end,
        test_start_utc=test_start,
        test_end_utc=test_end,
        purge_window_hours=cfg.purge_window_hours,
        label_embargo_hours=cfg.label_embargo_hours,
        train_days=train_days,
        validation_days=val_days,
        calibration_days=cal_days,
        test_days=test_days,
        partition_event_counts=dict(sorted(part_event_counts.items())),
        partition_incident_episode_counts=dict(sorted(part_incident_counts.items())),
    )

    # 3. Independent holdout slices (customer-disjoint, unseen-region, unseen-scenario, new-seed)
    ranked_subjects = sorted(
        composite_subjects,
        key=lambda s: hashlib.sha256(f"p11-holdout|{cfg.dataset_id}|{s}".encode()).hexdigest(),
    )
    n_holdout = max(1, round(len(ranked_subjects) * cfg.customer_holdout_fraction))
    customer_holdout_set = set(ranked_subjects[:n_holdout])

    def _slice_counts(subj_set: set[str]) -> tuple[int, int, int]:
        ev_n = sum(1 for e in ordered_obs if f"{e.tenant_id}:{e.subject_ref}" in subj_set)
        inc_n = sum(
            1
            for i in all_incidents
            if i.pair_role == "incident"
            and any(f"{i.tenant_id}:{sr}" in subj_set for sr in i.subject_refs)
        )
        ben_n = sum(
            1
            for i in all_incidents
            if i.pair_role == "benign_lookalike"
            and any(f"{i.tenant_id}:{sr}" in subj_set for sr in i.subject_refs)
        )
        return ev_n, inc_n, ben_n

    ch_ev, ch_inc, ch_ben = _slice_counts(customer_holdout_set)
    ur_ev, ur_inc, ur_ben = _slice_counts(unseen_region_subjects)

    unseen_scen_eps = [
        i for i in all_incidents if i.provenance.evaluation_split == "unseen_holdout"
    ]
    unseen_scen_event_ids = {
        (i.tenant_id, eid) for i in unseen_scen_eps for eid in i.event_ids
    }
    unseen_scen_subjects = {
        f"{i.tenant_id}:{sr}" for i in unseen_scen_eps for sr in i.subject_refs
    }

    # Reserve full histories of scenario participants. Otherwise subsequent
    # development rows can include held-out actions in rolling features.
    development_subjects = composite_subjects - customer_holdout_set - unseen_scen_subjects
    customer_train_set = {
        f"{event.tenant_id}:{event.subject_ref}"
        for event, (_, _, _, partition) in zip(ordered_obs, assignments, strict=True)
        if partition == "train" and f"{event.tenant_id}:{event.subject_ref}" in development_subjects
    }
    customer_overlap = len(customer_holdout_set & customer_train_set)
    # Region is a separate refit protocol, independent of the customer split.
    region_reserved = unseen_region_subjects | unseen_scen_subjects
    region_train_set = {
        f"{event.tenant_id}:{event.subject_ref}"
        for event, (_, _, _, partition) in zip(ordered_obs, assignments, strict=True)
        if partition == "train" and f"{event.tenant_id}:{event.subject_ref}" not in region_reserved
    }
    holdout_slices = (
        HoldoutSliceSummary(
            slice_name="customer_disjoint_holdout",
            description=(
                f"Deterministic {cfg.customer_holdout_fraction:.0%} customer-disjoint holdout "
                "partitioned on composite (tenant_id, subject_ref) with zero identity overlap."
            ),
            subject_count=len(customer_holdout_set),
            event_count=ch_ev,
            incident_episode_count=ch_inc,
            benign_episode_count=ch_ben,
            subject_overlap_with_train=customer_overlap,
        ),
        HoldoutSliceSummary(
            slice_name="unseen_region_holdout",
            description=(
                f"Geographical holdout covering subjects anchored in "
                f"{', '.join(cfg.unseen_region_municipalities)} for cross-municipality evaluation."
            ),
            subject_count=len(unseen_region_subjects),
            event_count=ur_ev,
            incident_episode_count=ur_inc,
            benign_episode_count=ur_ben,
            subject_overlap_with_train=len(unseen_region_subjects & region_train_set),
        ),
        HoldoutSliceSummary(
            slice_name="unseen_scenario_holdout",
            description=(
                "Reserved Phase 09 unseen_holdout scenario split (PAIR-08 coordinated_accounts "
                "and paired benign coworkers) excluded from development training."
            ),
            subject_count=len(unseen_scen_subjects),
            event_count=len(unseen_scen_event_ids),
            incident_episode_count=sum(1 for i in unseen_scen_eps if i.pair_role == "incident"),
            benign_episode_count=sum(
                1 for i in unseen_scen_eps if i.pair_role == "benign_lookalike"
            ),
            subject_overlap_with_train=len(unseen_scen_subjects & customer_train_set),
        ),
        HoldoutSliceSummary(
            slice_name="new_seed_holdout",
            description=(
                "Independent new-seed evaluation protocol: regenerate with a distinct seed_offset "
                "(e.g. seed_offset + 100) to obtain disjoint event keys and fresh population draws."
            ),
            subject_count=0,
            event_count=0,
            incident_episode_count=0,
            benign_episode_count=0,
            subject_overlap_with_train=None,
        ),
    )

    # 4. Prevalence summary (research-balanced vs documented-prevalence evaluation)
    inc_ep_n = sum(1 for i in all_incidents if i.pair_role == "incident")
    ben_ep_n = sum(1 for i in all_incidents if i.pair_role == "benign_lookalike")
    total_bal_eps = inc_ep_n + ben_ep_n
    inc_event_n = sum(1 for lbl in all_event_labels if lbl.provenance.pair_role == "incident")
    total_eval_sessions = total_background_sessions + total_bal_eps

    prevalence = PrevalenceSummary(
        research_balanced_incident_episodes=inc_ep_n,
        research_balanced_benign_episodes=ben_ep_n,
        research_balanced_episode_prevalence=(
            round(inc_ep_n / total_bal_eps, 6) if total_bal_eps else 0.0
        ),
        research_balanced_event_count=len(ordered_balanced),
        evaluation_total_events=len(ordered_obs),
        evaluation_incident_events=inc_event_n,
        evaluation_event_prevalence=(
            round(inc_event_n / len(ordered_obs), 6) if ordered_obs else 0.0
        ),
        evaluation_total_sessions_and_episodes=total_eval_sessions,
        evaluation_incident_episodes=inc_ep_n,
        evaluation_episode_prevalence=(
            round(inc_ep_n / total_eval_sessions, 6) if total_eval_sessions else 0.0
        ),
        prevalence_note=(
            "Controlled paired scenarios (1:1 balance) are explicitly separated from the "
            "full-population evaluation stream at documented synthetic prevalence."
        ),
    )

    ledger_report = LedgerReconciliationReport(
        shards_reconciled=cfg.num_shards,
        customer_accounts_count=total_accounts,
        receipts_count=total_receipts,
        journals_count=total_journals,
        settled_journals_count=total_settled,
        reversed_journals_count=total_reversed,
        unbalanced_journals_count=total_unbalanced,
        negative_customer_accounts_count=total_negative_cust,
        orphan_reversals_count=total_orphan_reversals,
        net_closing_balance_minor=total_net_balance,
        currencies_observed=tuple(sorted(currencies_seen)) or ("EUR",),
        reconciled=(
            total_unbalanced == 0
            and total_negative_cust == 0
            and total_orphan_reversals == 0
            and total_net_balance == 0
        ),
    )

    leakage_audit = LeakageAuditReport(
        zero_customer_overlap_in_holdout=(customer_overlap == 0),
        zero_future_events_in_train=(future_in_train == 0),
        zero_split_incidents_across_partitions=(episode_split_violations == 0),
        purge_window_respected=(purge_violations == 0),
        embargo_window_respected=embargo_respected,
        zero_truth_in_observable=(
            boundary_passed and zero_truth_fields and zero_leakage_tokens
        ),
        purged_boundary_event_count=part_event_counts.get("purged", 0),
        embargoed_train_outcome_count=embargoed_outcomes,
        all_checks_passed=(
            customer_overlap == 0
            and future_in_train == 0
            and episode_split_violations == 0
            and purge_violations == 0
            and embargo_respected
            and boundary_passed
            and zero_truth_fields
            and zero_leakage_tokens
        ),
    )

    # 5. Deterministic stream digests
    obs_fps = tuple(
        EventFingerprintEntry(
            event_id=e.event_id,
            event_type=e.event_type,
            source=e.source,
            occurred_at=e.occurred_at,
            payload_sha256=canonical_payload_sha256(e),
        )
        for e in ordered_obs
    )
    bal_fps = tuple(
        EventFingerprintEntry(
            event_id=e.event_id,
            event_type=e.event_type,
            source=e.source,
            occurred_at=e.occurred_at,
            payload_sha256=canonical_payload_sha256(e),
        )
        for e in ordered_balanced
    )
    obs_stream_sha256: Sha256Hex = compute_ordered_events_sha256(obs_fps)
    bal_stream_sha256: Sha256Hex = compute_ordered_events_sha256(bal_fps)

    # 6. Optional compressed disk partition emission (observable/ vs private_eval/)
    obs_partitions: list[PartitionArtifactRef] = []
    priv_partitions: list[PartitionArtifactRef] = []
    part_map = {(t, s, eid): p for t, s, eid, p in assignments}

    if output_dir is not None:
        if output_dir.is_symlink():
            raise ValueError("Release directory cannot be a symbolic link")
        for folder in ("observable", "private_eval"):
            parent = output_dir / folder
            if parent.is_symlink() or (parent.exists() and any(parent.iterdir())):
                raise ValueError("Release requires fresh, separate output directories")
        obs_dir = output_dir / "observable"
        priv_dir = output_dir / "private_eval"

        eval_rows = (
            {
                "chronological_partition": part_map[(e.tenant_id, e.source, e.event_id)],
                "event": e.model_dump(mode="json"),
            }
            for e in ordered_obs
        )
        obs_partitions.append(
            _write_deterministic_jsonl_gz(
                obs_dir / "evaluation_stream_part-0001.jsonl.gz",
                eval_rows,
                relative_path="observable/evaluation_stream_part-0001.jsonl.gz",
                partition_kind="observable_evaluation_stream",
            )
        )
        bal_rows = (
            {
                "chronological_partition": part_map[(e.tenant_id, e.source, e.event_id)],
                "event": e.model_dump(mode="json"),
            }
            for e in ordered_balanced
        )
        obs_partitions.append(
            _write_deterministic_jsonl_gz(
                obs_dir / "research_balanced_part-0001.jsonl.gz",
                bal_rows,
                relative_path="observable/research_balanced_part-0001.jsonl.gz",
                partition_kind="observable_research_balanced",
            )
        )

        priv_partitions.append(
            _write_deterministic_jsonl_gz(
                priv_dir / "event_labels.jsonl.gz",
                (lbl.model_dump(mode="json") for lbl in all_event_labels),
                relative_path="private_eval/event_labels.jsonl.gz",
                partition_kind="private_eval_labels",
            )
        )
        priv_partitions.append(
            _write_deterministic_jsonl_gz(
                priv_dir / "simulation_truth.jsonl.gz",
                (tr.model_dump(mode="json") for tr in all_sim_truth),
                relative_path="private_eval/simulation_truth.jsonl.gz",
                partition_kind="private_eval_truth",
            )
        )
        priv_partitions.append(
            _write_deterministic_jsonl_gz(
                priv_dir / "later_outcomes.jsonl.gz",
                (lo.model_dump(mode="json") for lo in all_later_outcomes),
                relative_path="private_eval/later_outcomes.jsonl.gz",
                partition_kind="private_eval_outcomes",
            )
        )

    manifest = DatasetReleaseManifest(
        dataset_id=cfg.dataset_id,
        dataset_version=cfg.dataset_version,
        generation_commit=commit_ref,
        generator_revisions={
            "geography": geo_dv_id,
            "simulation": "06A",
            "ledger": "07",
            "observations": "08A",
            "incidents": "09",
            "dataset_release": DATASET_GENERATOR_REVISION,
        },
        geography_dataset_version_id=geo_dv_id,
        config_summary=cfg,
        chronological_splits=chrono_splits,
        holdout_slices=holdout_slices,
        prevalence=prevalence,
        ledger_reconciliation=ledger_report,
        quality_report=quality_report,
        leakage_audit=leakage_audit,
        observable_partitions=tuple(obs_partitions),
        observable_stream_sha256=obs_stream_sha256,
        research_balanced_sha256=bal_stream_sha256,
        rights_and_attributions=geo_manifest.required_attributions(),
        manifest_sha256="0" * 64,
    )
    digest = _canonical_sha256(manifest.model_dump(mode="json", exclude={"manifest_sha256"}))
    manifest = manifest.model_copy(update={"manifest_sha256": digest})

    private_manifest = PrivateEvaluationManifest(
        dataset_id=cfg.dataset_id,
        dataset_version=cfg.dataset_version,
        seed_offset=cfg.seed_offset,
        shard_seed_bundles=tuple(shard_seed_bundles),
        private_partitions=tuple(priv_partitions),
        event_label_count=len(all_event_labels),
        incident_episode_count=inc_ep_n,
        benign_episode_count=ben_ep_n,
        simulation_truth_count=len(all_sim_truth),
        later_outcome_count=len(all_later_outcomes),
        scenario_holdout_subjects=tuple(sorted(unseen_scen_subjects)),
        customer_holdout_subjects=tuple(sorted(customer_holdout_set)),
        unseen_region_subjects=tuple(sorted(unseen_region_subjects)),
        truth_isolation_verified=leakage_audit.zero_truth_in_observable,
    )

    if output_dir is not None:
        (output_dir / "observable" / "manifest.json").write_bytes(_observable_manifest_bytes(manifest))
        (output_dir / "observable" / "DATA_CARD.md").write_bytes(
            render_dataset_card_markdown(manifest).encode("utf-8")
        )
        (output_dir / "private_eval" / "private_manifest.json").write_text(
            json.dumps(private_manifest.model_dump(mode="json"), indent=2, sort_keys=True),
            encoding="utf-8",
        )

    release = DatasetReleaseRun(
        evaluation_binding="0" * 64,
        manifest=manifest,
        private_manifest=private_manifest,
        observable_events=ordered_obs,
        research_balanced_events=ordered_balanced,
        event_partition_assignments=tuple(assignments),
        event_labels=tuple(all_event_labels),
        incident_labels=tuple(all_incidents),
        simulation_truth_records=tuple(all_sim_truth),
        later_outcomes=tuple(all_later_outcomes),
    )
    return release.model_copy(update={"evaluation_binding": _evaluation_binding(release)})


def _observable_manifest_bytes(manifest: DatasetReleaseManifest) -> bytes:
    return json.dumps(manifest.model_dump(mode="json"), indent=2, sort_keys=True).encode("utf-8")


def verify_written_partitions(output_dir: Path, manifest: DatasetReleaseManifest) -> bool:
    """Independently re-read and verify every written observable partition on disk."""
    content = manifest.model_dump(mode="json", exclude={"manifest_sha256"})
    if _canonical_sha256(content) != manifest.manifest_sha256:
        raise ValueError("Release manifest integrity mismatch")
    if (output_dir / "observable").is_symlink():
        raise ValueError("Observable directory must be local to the release")
    if output_dir.is_symlink():
        raise ValueError("Release directory cannot be a symbolic link")
    observable = output_dir / "observable"
    expected = {
        "observable/evaluation_stream_part-0001.jsonl.gz": "observable_evaluation_stream",
        "observable/research_balanced_part-0001.jsonl.gz": "observable_research_balanced",
    }
    partitions = manifest.observable_partitions
    if len(partitions) != len(expected) or {
        ref.relative_path: ref.partition_kind for ref in partitions
    } != expected:
        raise ValueError("Unexpected observable partition inventory")
    allowed = {"manifest.json", "DATA_CARD.md", *(Path(name).name for name in expected)}
    if not observable.is_dir() or {entry.name for entry in observable.iterdir()} != allowed:
        raise ValueError("Unexpected observable directory contents")
    for name in allowed:
        entry = observable / name
        if entry.is_symlink() or not entry.is_file() or entry.stat().st_nlink != 1:
            raise ValueError("Expected separate regular observable files")
    # Match the builder's exact public bytes. A JSON parser can discard duplicate fields.
    expected_card = render_dataset_card_markdown(manifest).encode("utf-8")
    if (observable / "DATA_CARD.md").read_bytes() != expected_card:
        raise ValueError("Written dataset card disagrees with expected release")
    if (observable / "manifest.json").read_bytes() != _observable_manifest_bytes(manifest):
        raise ValueError("Written manifest disagrees with expected release")
    for pref in manifest.observable_partitions:
        path = output_dir / pref.relative_path
        if path.stat().st_size != pref.byte_size:
            raise ValueError("Partition byte size mismatch")
        with path.open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != pref.sha256:
                raise ValueError("SHA-256 checksum mismatch")
            stream.seek(0)
            with gzip.GzipFile(fileobj=stream, mode="rb") as gz:
                count = 0
                for line in gz:
                    row = json.loads(line)
                    if not TRUTH_ONLY_FIELDS.isdisjoint(row["event"]):
                        raise ValueError("Truth-only field in observable partition")
                    assert_no_secret_fields(row)
                    count += 1
        if count != pref.record_count:
            raise ValueError("Partition record count mismatch")
    return True


def verify_dataset_regeneration(
    geo_service: GeographyService,
    config: DatasetReleaseConfig,
    *,
    generation_commit: str = "verified-replay",
) -> tuple[DatasetReleaseRun, bool]:
    """Build the dataset twice from scratch and verify bit-for-bit manifest and stream parity."""
    run_a = build_dataset_release(geo_service, config, generation_commit=generation_commit)
    run_b = build_dataset_release(geo_service, config, generation_commit=generation_commit)
    matched = (
        run_a.manifest.observable_stream_sha256 == run_b.manifest.observable_stream_sha256
        and run_a.manifest.research_balanced_sha256 == run_b.manifest.research_balanced_sha256
        and run_a.manifest.manifest_sha256 == run_b.manifest.manifest_sha256
        and run_a.manifest.ledger_reconciliation.reconciled
        and run_a.manifest.leakage_audit.all_checks_passed
    )
    return run_a, matched
