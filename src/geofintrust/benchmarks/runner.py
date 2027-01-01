"""Phase 12 evaluation-only benchmark runner, T06 parity verifier, and register builder.

SECURITY & TRUTH BOUNDARY:
- ``BenchmarkRunResult`` carries ``_evaluation_only = True`` and is rejected unconditionally
  by ``FeatureConsumerBoundary``.
- Online/observable packages (including ``features``, ``dashboard``, ``policies``, ``cases``)
  MUST NEVER import this module.
- Features are computed strictly from observable events via ``PointInTimeFeatureExtractor``
  and verified bit-for-bit against ``OnlineFeatureReplayState`` before ground-truth labels
  are joined inside this isolated evaluation harness.
"""

from __future__ import annotations

import hashlib
import json
import random
import statistics
import time
from collections import defaultdict
from collections.abc import Sequence
from datetime import datetime
from typing import ClassVar

from pydantic import Field

from geofintrust.benchmarks.baselines import (
    RULE_BASELINE_MODEL_ID,
    STAT_BASELINE_MODEL_ID,
    STATISTICAL_BASELINE_JUSTIFICATION,
    TABULAR_BASELINE_MODEL_ID,
    DeterministicTravelRuleBaseline,
    RobustMadAnomalyBaseline,
    TabularLogisticBaseline,
    compute_pr_auc,
    evaluate_threshold,
)
from geofintrust.benchmarks.protocol import (
    BENCHMARK_PROTOCOL_VERSION,
    BaselineEvaluationSummary,
    BenchmarkProtocolConfig,
    BinaryBenchmarkMetrics,
    BootstrapInterval,
    ConfusionCounts,
    ModelEvaluationRegister,
    ModelEvaluationRegisterEntry,
    PerIncidentFamilyMetric,
    Sha256Hex,
    SubgroupMetric,
)
from geofintrust.contracts.common import ContractModel
from geofintrust.datasets.release import DatasetObservableEvent, DatasetReleaseRun
from geofintrust.features.extractor import (
    OnlineFeatureReplayState,
    PointInTimeFeatureExtractor,
)
from geofintrust.features.models import PointInTimeFeatureVector
from geofintrust.simulation.incidents import IncidentLabelRecord

ALL_INCIDENT_FAMILIES: tuple[str, ...] = (
    "identity_compromise",
    "suspicious_session",
    "new_beneficiary_fraud",
    "inconsistent_device_observations",
    "unusual_transfer_activity",
    "coordinated_accounts",
)


class BenchmarkRunResult(ContractModel):
    """Evaluation-only complete Phase 12 benchmark result across frozen folds and holdouts."""

    _evaluation_only: ClassVar[bool] = True

    contract_version: str = BENCHMARK_PROTOCOL_VERSION
    protocol: BenchmarkProtocolConfig
    dataset_id: str = Field(min_length=3, max_length=64)
    dataset_manifest_sha256: Sha256Hex
    by_region: bool = False
    transfer_dataset_id: str | None = None
    total_events_featurized: int = Field(ge=0)
    offline_online_parity_verified: bool
    t06_future_invariance_verified: bool
    train_event_count: int = Field(ge=0)
    train_positive_count: int = Field(ge=0)
    validation_event_count: int = Field(ge=0)
    validation_positive_count: int = Field(ge=0)
    calibration_event_count: int = Field(ge=0)
    test_event_count: int = Field(ge=0)
    customer_disjoint_event_count: int = Field(ge=0)
    unseen_region_event_count: int = Field(ge=0)
    new_seed_event_count: int = Field(ge=0)
    unseen_scenario_event_count: int = Field(ge=0)
    baselines: tuple[BaselineEvaluationSummary, ...]
    evaluation_register: ModelEvaluationRegister
    result_sha256: Sha256Hex


def _canonical_sha256(obj: object) -> str:
    encoded = json.dumps(obj, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _percentile(sorted_vals: Sequence[float], q: float) -> float:
    if not sorted_vals:
        return 0.0
    idx = (len(sorted_vals) - 1) * q
    lo = int(idx)
    hi = min(len(sorted_vals) - 1, lo + 1)
    frac = idx - lo
    return sorted_vals[lo] * (1.0 - frac) + sorted_vals[hi] * frac


def _bootstrap_binary_cis(
    scores: Sequence[float],
    labels: Sequence[int],
    subjects: Sequence[str],
    threshold: float,
    *,
    replicates: int,
    seed: int,
    confidence_level: float,
    sampling_unit: str,
) -> tuple[BootstrapInterval | None, BootstrapInterval | None, BootstrapInterval | None]:
    """Cluster-bootstrap precision, recall, and PR-AUC by composite_subject."""
    if not scores or not any(labels) or all(labels):
        return None, None, None
    by_subj: dict[str, list[int]] = defaultdict(list)
    for idx, subj in enumerate(subjects):
        by_subj[subj].append(idx)
    unique_subjs = sorted(by_subj)
    if len(unique_subjs) < 2:
        return None, None, None

    rng = random.Random(seed)
    alpha = (1.0 - confidence_level) / 2.0
    precs: list[float] = []
    recs: list[float] = []
    pr_aucs: list[float] = []

    for _ in range(replicates):
        sampled = rng.choices(unique_subjs, k=len(unique_subjs))
        b_scores: list[float] = []
        b_labels: list[int] = []
        for s in sampled:
            for idx in by_subj[s]:
                b_scores.append(scores[idx])
                b_labels.append(labels[idx])
        b_tp, b_fp, b_tn, b_fn, p, r, _f1, _a1k = evaluate_threshold(b_scores, b_labels, threshold)
        if b_tp + b_fp:
            precs.append(p)
        if b_tp + b_fn:
            recs.append(r)
        if b_tp + b_fn and b_tn + b_fp:
            pr_aucs.append(compute_pr_auc(b_scores, b_labels))

    def interval(samples: list[float]) -> BootstrapInterval | None:
        if len(samples) < 2:
            return None
        samples.sort()
        return BootstrapInterval(
            low=round(_percentile(samples, alpha), 6),
            high=round(_percentile(samples, 1.0 - alpha), 6),
            confidence_level=confidence_level,
            replicates=len(samples),
            sampling_unit=sampling_unit,
        )

    return interval(precs), interval(recs), interval(pr_aucs)


def _bootstrap_rate_ci(
    flags: Sequence[int],
    subjects: Sequence[str],
    *,
    replicates: int,
    seed: int,
    confidence_level: float,
    sampling_unit: str,
) -> BootstrapInterval | None:
    if not flags:
        return None
    by_subj: dict[str, list[int]] = defaultdict(list)
    for idx, subj in enumerate(subjects):
        by_subj[subj].append(idx)
    unique_subjs = sorted(by_subj)
    if len(unique_subjs) < 2:
        return None

    rng = random.Random(seed)
    alpha = (1.0 - confidence_level) / 2.0
    rates: list[float] = []
    for _ in range(replicates):
        sampled = rng.choices(unique_subjs, k=len(unique_subjs))
        hits = 0
        total = 0
        for s in sampled:
            for idx in by_subj[s]:
                hits += flags[idx]
                total += 1
        rates.append(hits / total if total > 0 else 0.0)
    rates.sort()
    return BootstrapInterval(
        low=round(_percentile(rates, alpha), 6),
        high=round(_percentile(rates, 1.0 - alpha), 6),
        confidence_level=confidence_level,
        replicates=replicates,
        sampling_unit=sampling_unit,
    )


def _compute_slice_metrics(
    slice_name: str,
    scores: Sequence[float],
    labels: Sequence[int],
    subjects: Sequence[str],
    *,
    threshold: float,
    compute_brier: bool,
    protocol: BenchmarkProtocolConfig,
    seed_salt: int,
) -> BinaryBenchmarkMetrics:
    total = len(scores)
    pos = sum(1 for y in labels if y == 1)
    neg = total - pos
    tp, fp, tn, fn, prec, rec, f1, alerts_1k = evaluate_threshold(scores, labels, threshold)
    pr_auc = compute_pr_auc(scores, labels)
    brier: float | None = None
    if compute_brier and total > 0:
        brier = round(
            sum((s - y) ** 2 for s, y in zip(scores, labels, strict=True)) / total,
            6,
        )
    p_ci, r_ci, pr_ci = _bootstrap_binary_cis(
        scores,
        labels,
        subjects,
        threshold,
        replicates=protocol.bootstrap_replicates,
        seed=protocol.bootstrap_seed + seed_salt,
        confidence_level=protocol.confidence_level,
        sampling_unit=protocol.independent_sampling_unit,
    )
    return BinaryBenchmarkMetrics(
        slice_name=slice_name,
        total_events=total,
        eligible_events=total,
        scored_events=total,
        positive_events=pos,
        negative_events=neg,
        coverage=1.0 if total > 0 else 0.0,
        threshold=threshold,
        confusion=ConfusionCounts(tp=tp, fp=fp, tn=tn, fn=fn),
        precision=round(prec, 6),
        recall=round(rec, 6),
        f1=round(f1, 6),
        pr_auc=pr_auc,
        alert_count=tp + fp,
        alerts_per_1000_benign=round(alerts_1k, 4),
        brier_score=brier,
        precision_ci=p_ci if tp + fp else None,
        recall_ci=r_ci if pos else None,
        pr_auc_ci=pr_ci if pos and neg else None,
    )


def _extract_and_verify_features(
    events: Sequence[DatasetObservableEvent],
) -> tuple[dict[tuple[str, str, str], PointInTimeFeatureVector], bool, bool]:
    """Extract offline features per tenant, verify online replay parity & T06 future-invariance."""
    by_tenant: dict[str, list[DatasetObservableEvent]] = defaultdict(list)
    for ev in events:
        by_tenant[ev.tenant_id].append(ev)

    extractor = PointInTimeFeatureExtractor()
    offline_map: dict[tuple[str, str, str], PointInTimeFeatureVector] = {}
    parity_ok = True
    t06_ok = True

    for tenant_id, tenant_events in sorted(by_tenant.items()):
        offline_vecs = extractor.extract_offline_batch(tenant_events, tenant_id=tenant_id)
        for v in offline_vecs:
            offline_map[(v.tenant_id, v.source, v.event_id)] = v

        # Online streaming replay in canonical available_at order
        replay = OnlineFeatureReplayState(tenant_id=tenant_id)
        avail_ordered = sorted(
            tenant_events,
            key=lambda e: (e.available_at, e.occurred_at, e.received_at, e.source, e.event_id),
        )
        for ev in avail_ordered:
            online_v = replay.ingest_and_extract(ev)
            expected_v = offline_map[(ev.tenant_id, ev.source, ev.event_id)]
            if online_v.feature_sha256 != expected_v.feature_sha256:
                parity_ok = False

        # T06 future-invariance check: prefix half vs full stream must leave prefix digests identical
        if len(avail_ordered) >= 4:
            cutoff_idx = len(avail_ordered) // 2
            prefix_events = avail_ordered[:cutoff_idx]
            prefix_vecs = extractor.extract_offline_batch(prefix_events, tenant_id=tenant_id)
            for pv in prefix_vecs:
                full_v = offline_map[(pv.tenant_id, pv.source, pv.event_id)]
                if pv.feature_sha256 != full_v.feature_sha256:
                    t06_ok = False

    return offline_map, parity_ok, t06_ok


def _compute_per_incident_family(
    incident_labels: Sequence[IncidentLabelRecord],
    eval_event_keys: set[tuple[str, str]],
    score_by_tenant_event: dict[tuple[str, str], tuple[float, datetime]],
    threshold: float,
) -> tuple[PerIncidentFamilyMetric, ...]:
    metrics: list[PerIncidentFamilyMetric] = []
    for family in ALL_INCIDENT_FAMILIES:
        fam_eps = [
            inc
            for inc in incident_labels
            if inc.pair_role == "incident"
            and family in inc.threat_labels
            and any((inc.tenant_id, eid) in eval_event_keys for eid in inc.event_ids)
        ]
        tot_eps = len(fam_eps)
        det_eps = 0
        tot_evs = 0
        det_evs = 0
        delays: list[float] = []
        for inc in fam_eps:
            ep_detected_times: list[datetime] = []
            for eid in inc.event_ids:
                key = (inc.tenant_id, eid)
                if key not in eval_event_keys or key not in score_by_tenant_event:
                    continue
                tot_evs += 1
                sc, avail_at = score_by_tenant_event[key]
                if sc >= threshold:
                    det_evs += 1
                    ep_detected_times.append(avail_at)
            if ep_detected_times:
                det_eps += 1
                first_det = min(ep_detected_times)
                delays.append(max(0.0, (first_det - inc.window_start).total_seconds()))

        metrics.append(
            PerIncidentFamilyMetric(
                incident_family=family,
                total_episodes=tot_eps,
                detected_episodes=det_eps,
                episode_recall=round(det_eps / tot_eps, 6) if tot_eps > 0 else None,
                total_events=tot_evs,
                detected_events=det_evs,
                event_recall=round(det_evs / tot_evs, 6) if tot_evs > 0 else None,
                mean_detection_delay_seconds=(
                    round(sum(delays) / len(delays), 3) if delays else None
                ),
            )
        )
    return tuple(metrics)


def _compute_subgroups(
    vectors: Sequence[PointInTimeFeatureVector],
    scores: Sequence[float],
    labels: Sequence[int],
    familiar_device_inc_keys: set[tuple[str, str]],
    valid_travel_benign_keys: set[tuple[str, str]],
    threshold: float,
    protocol: BenchmarkProtocolConfig,
    seed_salt: int,
) -> tuple[SubgroupMetric, ...]:
    definitions: list[tuple[str, list[int]]] = [
        ("established_vpn_users", []),
        ("missing_gps", []),
        ("low_history_cold_start", []),
        ("familiar_device_compromise", []),
        ("valid_travel_without_fraud", []),
        ("new_beneficiary_transfers", []),
    ]
    idx_map = {name: bucket for name, bucket in definitions}

    for i, vec in enumerate(vectors):
        ev_key = (vec.tenant_id, vec.event_id)
        if vec.proxy_signal_code in ("possible", "confirmed") and vec.network_endpoint_seen_before:
            idx_map["established_vpn_users"].append(i)
        if not vec.physical_position_present:
            idx_map["missing_gps"].append(i)
        if vec.is_cold_start:
            idx_map["low_history_cold_start"].append(i)
        if ev_key in familiar_device_inc_keys:
            idx_map["familiar_device_compromise"].append(i)
        if ev_key in valid_travel_benign_keys:
            idx_map["valid_travel_without_fraud"].append(i)
        if vec.new_beneficiary_flag is True:
            idx_map["new_beneficiary_transfers"].append(i)

    results: list[SubgroupMetric] = []
    for s_idx, (name, indices) in enumerate(definitions):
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
                seed=protocol.bootstrap_seed + seed_salt + (s_idx + 1) * 17,
                confidence_level=protocol.confidence_level,
                sampling_unit=protocol.independent_sampling_unit,
            )
            if legit_n > 0
            else None
        )
        results.append(
            SubgroupMetric(
                subgroup_name=name,
                eligible_events=elig,
                positive_events=pos_n,
                legitimate_events=legit_n,
                challenged_legitimate_events=chal_n,
                false_challenge_rate=fcr,
                false_challenge_rate_ci=fcr_ci,
                positive_recall=round(pos_hit / pos_n, 6) if pos_n > 0 else None,
                coverage=1.0 if elig > 0 else 0.0,
            )
        )
    return tuple(results)


def _verify_evaluation_releases(run: DatasetReleaseRun, new_population: DatasetReleaseRun | None) -> None:
    """Check release provenance and transfer isolation before any feature or label joins."""
    run.verify_evaluation_binding()
    if not run.manifest.leakage_audit.all_checks_passed or not run.manifest.ledger_reconciliation.reconciled:
        raise ValueError("Primary release requires a clean leakage audit and ledger reconciliation")
    if new_population is not None:
        new_population.verify_evaluation_binding()
        pm = run.private_manifest
        other = new_population.private_manifest
        tenants = {e.tenant_id for e in run.observable_events}
        if (
            pm.dataset_id == other.dataset_id
            or pm.seed_offset == other.seed_offset
            or not set(pm.shard_seed_bundles).isdisjoint(other.shard_seed_bundles)
            or any(e.tenant_id in tenants for e in new_population.observable_events)
            or run.manifest.geography_dataset_version_id != new_population.manifest.geography_dataset_version_id
            or run.manifest.chronological_splits.test_start_utc
            != new_population.manifest.chronological_splits.test_start_utc
            or run.manifest.chronological_splits.test_end_utc
            != new_population.manifest.chronological_splits.test_end_utc
            or not new_population.manifest.leakage_audit.all_checks_passed
            or not new_population.manifest.ledger_reconciliation.reconciled
        ):
            raise ValueError("Transfer requires a verified independent population and matched test window")


def _evaluation_slices(
    run: DatasetReleaseRun,
    features: dict[tuple[str, str, str], PointInTimeFeatureVector],
    *,
    by_region: bool,
    new_population: DatasetReleaseRun | None,
) -> dict[str, list[tuple[tuple[str, str, str], PointInTimeFeatureVector, int, str]]]:
    """Assign targets after extraction. Transfer rows never enter the fitting or pooled slices."""
    pm = run.private_manifest
    reserved = set(pm.unseen_region_subjects if by_region else pm.customer_holdout_subjects)
    scenarios = set(pm.scenario_holdout_subjects)
    unseen = {
        (inc.tenant_id, eid)
        for inc in run.incident_labels
        if inc.provenance.evaluation_split == "unseen_holdout"
        for eid in inc.event_ids
    }
    holdout = "unseen_region_holdout" if by_region else "customer_disjoint_holdout"
    slices: dict[str, list[tuple[tuple[str, str, str], PointInTimeFeatureVector, int, str]]] = {
        name: [] for name in (
            "train", "validation", "calibration", "test", holdout,
            "unseen_scenario_holdout", "non_train_eval",
        )
    }

    def assign(population: DatasetReleaseRun, *, transfer: bool) -> None:
        positives = {
            (label.tenant_id, label.source, label.event_id)
            for label in population.event_labels if label.provenance.pair_role == "incident"
        }
        for event, assignment in zip(
            population.observable_events, population.event_partition_assignments, strict=True
        ):
            key = (event.tenant_id, event.source, event.event_id)
            if assignment[:3] != key:
                raise ValueError("Mismatched event partition key")
            part = assignment[3]
            if part == "purged" or (transfer and part != "test"):
                continue
            vec = features[key]
            subj = f"{vec.tenant_id}:{vec.subject_ref}"
            row = (key, vec, int(key in positives), subj)
            if transfer:
                slices["new_seed_holdout"].append(row)
                continue
            held = subj in reserved
            scenario = (vec.tenant_id, vec.event_id) in unseen
            if held:
                slices[holdout].append(row)
            if scenario:
                slices["unseen_scenario_holdout"].append(row)
            if not held and not scenario:
                if subj in scenarios:
                    continue
                slices[part].append(row)
                if part != "test":
                    continue
            slices["non_train_eval"].append(row)

    assign(run, transfer=False)
    if new_population is not None:
        external, parity, invariant = _extract_and_verify_features(new_population.observable_events)
        if not parity or not invariant:
            raise RuntimeError("Transfer feature parity or T06 failure")
        features.update(external)
        slices["new_seed_holdout"] = []
        assign(new_population, transfer=True)

    for rows in slices.values():
        rows.sort(key=lambda r: (r[1].occurred_at, r[1].available_at, r[0]))
    return slices


def run_phase12_benchmark(
    dataset_run: DatasetReleaseRun,
    protocol: BenchmarkProtocolConfig | None = None,
    *,
    by_region: bool = False,
    new_population: DatasetReleaseRun | None = None,
) -> BenchmarkRunResult:
    """Execute the frozen Phase 12 benchmark over a Phase 11 DatasetReleaseRun."""
    _verify_evaluation_releases(dataset_run, new_population)
    cfg = protocol or BenchmarkProtocolConfig()
    manifest = dataset_run.manifest
    holdout = "unseen_region_holdout" if by_region else "customer_disjoint_holdout"
    transfer_id = new_population.manifest.dataset_id if new_population is not None else None

    # 1. Extract shared offline point-in-time features + verify online replay parity & T06
    feat_map, parity_ok, t06_ok = _extract_and_verify_features(dataset_run.observable_events)
    if not parity_ok:
        raise RuntimeError("Offline/online point-in-time feature parity check failed")
    if not t06_ok:
        raise RuntimeError("T06 future-invariance check failed")

    # 2. Build evaluation-only label and partition maps (NEVER passed to feature extraction)
    familiar_device_inc_keys: set[tuple[str, str]] = {
        (inc.tenant_id, eid)
        for inc in dataset_run.incident_labels
        if inc.pair_role == "incident" and inc.uses_familiar_device
        for eid in inc.event_ids
    }
    valid_travel_benign_keys: set[tuple[str, str]] = {
        (inc.tenant_id, eid)
        for inc in dataset_run.incident_labels
        if inc.pair_role == "benign_lookalike" and inc.has_travel_without_fraud
        for eid in inc.event_ids
    }

    assigned = _evaluation_slices(
        dataset_run, feat_map, by_region=by_region, new_population=new_population
    )
    slices = {name: [(v, y, subject) for _, v, y, subject in rows] for name, rows in assigned.items()}

    train_vecs = [r[0] for r in slices["train"]]
    train_labels = [r[1] for r in slices["train"]]
    benign_train_vecs = [v for v, y in zip(train_vecs, train_labels, strict=True) if y == 0]

    val_select_rows = slices["validation"]
    val_selection_note = "chronological validation only, abstain if a class is absent"
    val_select_vecs = [r[0] for r in val_select_rows]
    val_select_labels = [r[1] for r in val_select_rows]

    # 4. Fit & validate all 3 registered Phase 12 baselines
    rule_model = DeterministicTravelRuleBaseline()
    t0 = time.perf_counter()
    rule_model.select_on_validation(
        val_select_vecs,
        val_select_labels,
        speed_grid_mps=cfg.rule_speed_threshold_grid_mps,
        max_alerts_per_1000_benign=cfg.max_alerts_per_1000_benign,
    )
    rule_fit_s = time.perf_counter() - t0

    stat_model = RobustMadAnomalyBaseline()
    t0 = time.perf_counter()
    stat_model.fit_benign_train(benign_train_vecs)
    stat_model.select_on_validation(
        val_select_vecs,
        val_select_labels,
        z_clip_grid=cfg.stat_z_clip_grid,
        max_alerts_per_1000_benign=cfg.max_alerts_per_1000_benign,
    )
    stat_fit_s = time.perf_counter() - t0

    tab_model = TabularLogisticBaseline()
    t0 = time.perf_counter()
    tab_model.fit_and_select(
        train_vecs,
        train_labels,
        val_select_vecs,
        val_select_labels,
        l2_grid=cfg.logistic_l2_grid,
        max_epochs=cfg.logistic_max_epochs,
        learning_rate=cfg.logistic_learning_rate,
        max_alerts_per_1000_benign=cfg.max_alerts_per_1000_benign,
    )
    tab_fit_s = time.perf_counter() - t0

    # 5. Evaluate each baseline across all frozen slices, incident families, and subgroups
    non_train_rows = slices["non_train_eval"]
    non_train_vecs = [r[0] for r in non_train_rows]
    non_train_labels = [r[1] for r in non_train_rows]
    non_train_event_keys = {(v.tenant_id, v.event_id) for v in non_train_vecs}

    models_spec = [
        (
            rule_model,
            f"speed_threshold_mps={rule_model.speed_threshold_mps:.1f}",
            rule_fit_s,
            100,
        ),
        (
            stat_model,
            f"z_clip={stat_model.z_clip:.1f}, benign_train_n={len(benign_train_vecs)}",
            stat_fit_s,
            200,
        ),
        (
            tab_model,
            f"l2={tab_model.l2_strength:g}, max_epochs={cfg.logistic_max_epochs}",
            tab_fit_s,
            300,
        ),
    ]

    summaries: list[BaselineEvaluationSummary] = []
    for model, params_desc, fit_s, salt in models_spec:
        # Measure per-event inference latency deterministically on non_train_vecs
        lat_samples_us: list[float] = []
        sample_vecs = non_train_vecs[: min(250, len(non_train_vecs))]
        for v in sample_vecs:
            ts = time.perf_counter()
            model.score_one(v)
            lat_samples_us.append((time.perf_counter() - ts) * 1_000_000.0)
        med_us = round(statistics.median(lat_samples_us), 3) if lat_samples_us else 0.0

        compute_brier = model.score_semantics == "uncalibrated_probability"

        def _eval_slice(
            name: str,
            rows: Sequence[tuple[PointInTimeFeatureVector, int, str]],
            local_salt: int,
            *,
            _model=model,
            _brier=compute_brier,
        ) -> BinaryBenchmarkMetrics:
            vecs = [r[0] for r in rows]
            lbls = [r[1] for r in rows]
            subjs = [r[2] for r in rows]
            sc = _model.score_batch(vecs)
            return _compute_slice_metrics(
                name,
                sc,
                lbls,
                subjs,
                threshold=_model.threshold,
                compute_brier=_brier,
                protocol=cfg,
                seed_salt=local_salt,
            )

        val_m = _eval_slice("validation", slices["validation"], salt + 1)
        cal_m = _eval_slice("calibration", slices["calibration"], salt + 2)
        test_m = _eval_slice("test", slices["test"], salt + 3)
        cd_m = _eval_slice(holdout, slices[holdout], salt + 4)
        transfer = (
            _eval_slice("new_seed_holdout", slices["new_seed_holdout"], salt + 7)
            if new_population is not None else None
        )
        us_m = _eval_slice("unseen_scenario_holdout", slices["unseen_scenario_holdout"], salt + 5)
        nt_scores = model.score_batch(non_train_vecs)
        nt_m = _compute_slice_metrics(
            "non_train_eval",
            nt_scores,
            non_train_labels,
            [r[2] for r in non_train_rows],
            threshold=model.threshold,
            compute_brier=compute_brier,
            protocol=cfg,
            seed_salt=salt + 6,
        )

        score_by_ev = {
            (v.tenant_id, v.event_id): (s, v.available_at)
            for v, s in zip(non_train_vecs, nt_scores, strict=True)
        }
        fam_metrics = _compute_per_incident_family(
            dataset_run.incident_labels,
            non_train_event_keys,
            score_by_ev,
            model.threshold,
        )
        sub_metrics = _compute_subgroups(
            non_train_vecs,
            nt_scores,
            non_train_labels,
            familiar_device_inc_keys,
            valid_travel_benign_keys,
            model.threshold,
            cfg,
            salt + 50,
        )

        summaries.append(
            BaselineEvaluationSummary(
                model_id=model.model_id,
                variant=model.variant,
                implementation_revision=model.implementation_revision,
                model_family=model.model_family,
                score_semantics=model.score_semantics,
                selected_params_summary=params_desc,
                selected_threshold=model.threshold,
                artifact_sha256=model.artifact_sha256(),
                trials=model.trials,
                validation_metrics=val_m,
                calibration_metrics=cal_m,
                test_metrics=test_m,
                customer_disjoint_metrics=None if by_region else cd_m,
                unseen_region_metrics=cd_m if by_region else None,
                new_seed_metrics=transfer,
                unseen_scenario_metrics=us_m,
                non_train_eval_metrics=nt_m,
                per_incident_family=fam_metrics,
                subgroups=sub_metrics,
                fit_wall_seconds=round(fit_s, 4),
                median_inference_microseconds_per_event=med_us,
            )
        )

    # 6. Build reconciled ModelEvaluationRegister (T25 uniqueness + completeness)
    register_entries: list[ModelEvaluationRegisterEntry] = []
    family_labels = {
        RULE_BASELINE_MODEL_ID: "Rule — deterministic ADR-13/T04 travel & session heuristics v1",
        STAT_BASELINE_MODEL_ID: "Statistical — robust median/MAD + discrete NLL anomaly score v1",
        TABULAR_BASELINE_MODEL_ID: "Classical — L2-regularized tabular logistic regression v1",
    }
    objectives = {
        RULE_BASELINE_MODEL_ID: (
            "Establish deterministic observable-only reference workload and missed-incident baseline "
            "at decision_at=available_at without fabricating physical travel from VPN/network IPs."
        ),
        STAT_BASELINE_MODEL_ID: (
            "Provide a distribution-free unsupervised statistical anomaly baseline fitted strictly "
            "on benign train histories with explicit missingness masks, matched on validation alert budget."
        ),
        TABULAR_BASELINE_MODEL_ID: (
            "Provide a simple supervised tabular comparator over point-in-time features and explicit "
            "missingness indicators with L2 regularization tuned strictly on validation."
        ),
    }
    comparison_refs = {
        RULE_BASELINE_MODEL_ID: (
            f"Reference rule baseline; matched budget <= {cfg.max_alerts_per_1000_benign:g} "
            "alerts/1k benign."
        ),
        STAT_BASELINE_MODEL_ID: (
            f"`{RULE_BASELINE_MODEL_ID}` at matched budget <= {cfg.max_alerts_per_1000_benign:g} "
            "alerts/1k benign."
        ),
        TABULAR_BASELINE_MODEL_ID: (
            f"`{RULE_BASELINE_MODEL_ID}` & `{STAT_BASELINE_MODEL_ID}` at matched budget "
            f"<= {cfg.max_alerts_per_1000_benign:g} alerts/1k benign."
        ),
    }
    limitations_map = {
        RULE_BASELINE_MODEL_ID: (
            "Synthetic benchmark only; rule weights are fixed heuristics, cannot learn subtle "
            "multi-event sequence patterns or coordinated cross-account topologies, and outputs "
            "a severity score (not calibrated probability)."
        ),
        STAT_BASELINE_MODEL_ID: (
            "Synthetic benchmark only; unsupervised anomaly score is not a fraud probability "
            "(Brier score inapplicable), treats features marginally without cross-feature covariance "
            "or sequence memory, and relies on benign-only training histories."
        ),
        TABULAR_BASELINE_MODEL_ID: (
            "Synthetic benchmark only; linear decision boundary on single-event point-in-time "
            "aggregates lacks temporal sequence memory or multi-account graph structure; output "
            "probabilities are uncalibrated pending Phase 16 calibration."
        ),
    }

    for summ in summaries:
        nt = summ.non_train_eval_metrics
        tm = summ.test_metrics
        cd = summ.unseen_region_metrics if by_region else summ.customer_disjoint_metrics
        assert cd is not None
        us = summ.unseen_scenario_metrics
        missed_fams = [
            f"{m.incident_family} ({m.detected_episodes}/{m.total_episodes})"
            for m in summ.per_incident_family
            if m.total_episodes > 0 and m.detected_episodes < m.total_episodes
        ]
        neg_result_text = (
            f"Incomplete episode recall on non-train families: {', '.join(missed_fams)}."
            if missed_fams
            else "No additional missed families recorded on supported slices; "
            "performance remains strictly synthetic and unvalidated on real institutional feeds."
        )
        pr_ci_txt = (
            f"[{nt.pr_auc_ci.low:.3f}, {nt.pr_auc_ci.high:.3f}]"
            if nt.pr_auc_ci is not None
            else "N/A (insufficient support)"
        )
        brier_txt = f", Brier={nt.brier_score:.4f}" if nt.brier_score is not None else ""
        def ranking_text(metric: BinaryBenchmarkMetrics) -> str:
            return f"{metric.pr_auc:.4f}" if metric.has_class_support else "unavailable (one class)"

        metrics_text = (
            f"Non-train eval (n={nt.total_events}, pos={nt.positive_events}): "
            f"PR-AUC={nt.pr_auc:.4f} (95% CI {pr_ci_txt}), P={nt.precision:.4f}, "
            f"R={nt.recall:.4f}, F1={nt.f1:.4f}, alerts/1k_benign={nt.alerts_per_1000_benign:.2f}"
            f"{brier_txt}; Test (n={tm.total_events}, pos={tm.positive_events}): "
            f"PR-AUC={ranking_text(tm)}; {holdout} (n={cd.total_events}, "
            f"pos={cd.positive_events}): PR-AUC={ranking_text(cd)}; Unseen-scenario "
            f"(n={us.total_events}, pos={us.positive_events}): PR-AUC={ranking_text(us)}; "
            f"coverage={nt.coverage:.2f}."
        )
        if summ.new_seed_metrics is not None:
            transfer_metrics = summ.new_seed_metrics
            metrics_text += (
                f" Frozen transfer (n={transfer_metrics.total_events}, pos={transfer_metrics.positive_events}) "
                f"AP={ranking_text(transfer_metrics)}."
            )
        register_entries.append(
            ModelEvaluationRegisterEntry(
                model_id=summ.model_id,
                variant=summ.variant,
                implementation_revision=summ.implementation_revision,
                model_family=family_labels[summ.model_id],
                research_objective=objectives[summ.model_id],
                implementation_status=(
                    f"Implemented (rev {summ.implementation_revision}); "
                    f"selected `{summ.selected_params_summary}`, threshold={summ.selected_threshold:.6f}"
                ),
                dataset_and_split_references=(
                    f"Dataset `{manifest.dataset_id}` v{manifest.dataset_version} "
                    f"(manifest `{manifest.manifest_sha256[:12]}`); train={len(slices['train'])}, "
                    f"val={len(slices['validation'])}, cal={len(slices['calibration'])}, "
                    f"test={len(slices['test'])}, {holdout}={len(slices[holdout])}, transfer={transfer_id}, "
                    f"unseen_scen={len(slices['unseen_scenario_holdout'])}; "
                    f"T06={t06_ok}, offline/online parity={parity_ok}."
                ),
                experiment_references=(
                    f"Protocol `{cfg.protocol_id}` ({cfg.contract_version}), "
                    f"selection={val_selection_note}, bootstrap={cfg.bootstrap_replicates}x "
                    f"by `{cfg.independent_sampling_unit}` (seed={cfg.bootstrap_seed}), "
                    f"trials={len(summ.trials)}, artifact=`{summ.artifact_sha256[:12]}`."
                ),
                evaluation_metrics=metrics_text,
                comparison_baseline=comparison_refs[summ.model_id],
                disposition="Evaluated with limitations",
                evaluation_outcome=(
                    "Evaluated on synthetic Phase 11 release under frozen Phase 12 protocol "
                    "(Reviewer role: Research Reviewer, Phase 12 baseline freeze)."
                ),
                known_limitations=limitations_map[summ.model_id],
                negative_results=neg_result_text,
                reproducibility_status=(
                    f"Deterministic pure-Python cpu-only replay verified; offline/online feature "
                    f"parity=bit-for-bit ({parity_ok}); T06 future-invariance={t06_ok}; "
                    f"artifact SHA-256 `{summ.artifact_sha256}`."
                ),
                figures_and_tables="docs/delivery/PHASE_12_REPORT.md (Tables 1-3)",
            )
        )

    register = ModelEvaluationRegister(
        protocol_id=cfg.protocol_id,
        dataset_id=manifest.dataset_id,
        entries=tuple(register_entries),
    )

    digest_payload = {
        "protocol_id": cfg.protocol_id,
        "dataset_id": manifest.dataset_id,
        "subject_holdout": holdout,
        "transfer_manifest": new_population.manifest.manifest_sha256 if new_population else None,
        "dataset_manifest_sha256": manifest.manifest_sha256,
        "baselines": [
            {
                "model_id": b.model_id,
                "artifact_sha256": b.artifact_sha256,
                "threshold": b.selected_threshold,
                "non_train_pr_auc": b.non_train_eval_metrics.pr_auc,
            }
            for b in summaries
        ],
    }

    return BenchmarkRunResult(
        protocol=cfg,
        dataset_id=manifest.dataset_id,
        dataset_manifest_sha256=manifest.manifest_sha256,
        by_region=by_region,
        transfer_dataset_id=transfer_id,
        total_events_featurized=len(dataset_run.observable_events),
        offline_online_parity_verified=parity_ok,
        t06_future_invariance_verified=t06_ok,
        train_event_count=len(slices["train"]),
        train_positive_count=sum(train_labels),
        validation_event_count=len(slices["validation"]),
        validation_positive_count=sum(r[1] for r in slices["validation"]),
        calibration_event_count=len(slices["calibration"]),
        test_event_count=len(slices["test"]),
        customer_disjoint_event_count=len(slices.get("customer_disjoint_holdout", ())),
        unseen_region_event_count=len(slices.get("unseen_region_holdout", ())),
        new_seed_event_count=len(slices.get("new_seed_holdout", ())),
        unseen_scenario_event_count=len(slices["unseen_scenario_holdout"]),
        baselines=tuple(summaries),
        evaluation_register=register,
        result_sha256=_canonical_sha256(digest_payload),
    )


__all__ = [
    "ALL_INCIDENT_FAMILIES",
    "STATISTICAL_BASELINE_JUSTIFICATION",
    "BenchmarkRunResult",
    "run_phase12_benchmark",
]
