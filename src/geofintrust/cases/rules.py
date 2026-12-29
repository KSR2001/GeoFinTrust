"""Pure deterministic Phase 04/04A rules, evidence pointer construction and cross-record checks.

SECURITY & RESEARCH BOUNDARY:
- Zero LLMs, zero MCP, zero ML model calls, zero external network requests.
- Zero imports of evaluation-only truth contracts or truth storage.
- Every observable event passes ``FeatureConsumerBoundary(tenant_id, decision_at=as_of)``.
- Every cited evidence ID in ``DecisionRecord`` and ``ControlAssessmentRecord`` is verified
  against the tenant's persisted observable evidence pointers at or before ``as_of``.
- Physical travel requires strictly ordered, same-subject, same-device ``physical.estimate``
  observations with explicit precision, sufficient confidence and non-overlapping uncertainty
  regions beyond a conservative anti-jitter margin; otherwise travel remains ``unestablished``.
"""

from __future__ import annotations

import hashlib
import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

from geofintrust.cases.models import (
    CaseEvidenceReference,
    CaseIdentitySummary,
    CaseObservationsSummary,
    CasePolicyContext,
    CaseQualityFindingAliasRef,
    CaseQualityFindingRef,
    CaseResponse,
    CaseSourceWatermark,
    CaseTimelineEntry,
    CaseTransferSummary,
    CompletenessSummary,
    MissingEvidenceGap,
    NextStepRecommendation,
)
from geofintrust.contracts.common import assert_no_secret_fields
from geofintrust.contracts.events import (
    AuthenticationEvent,
    ObservationRecord,
    TransferIntentEvent,
)
from geofintrust.contracts.feature_boundary import (
    FeatureConsumerBoundary,
    ObservableRecord,
)
from geofintrust.contracts.governance import (
    ControlAssessmentRecord,
    ControlOutcome,
    DecisionRecord,
    EvidencePointer,
    QueryReceiptRecord,
)
from geofintrust.policies.demo_pay import (
    DEMO_PAY_V1,
    RULE_ENGINE_VERSION,
    PolicyControlSpec,
    PolicyDefinition,
    get_declared_policy,
)
from geofintrust.storage.context import TenantExecutionContext
from geofintrust.storage.repository import SourceCompletenessSnapshot

_AUTH_TYPES = frozenset(
    {
        "auth.login",
        "auth.step_up",
        "auth.recovery_requested",
        "auth.recovery_completed",
        "auth.session_revoked",
    }
)
_OBS_TYPES = frozenset(
    {
        "network.endpoint",
        "physical.estimate",
        "atm.terminal",
        "merchant.pos",
        "processor.event",
    }
)
_TRANSFER_TYPES = frozenset(
    {
        "transfer.requested",
        "transfer.confirmed",
        "transfer.posted",
        "transfer.refused",
        "transfer.reversed",
    }
)

# Conservative spherical WGS 84 parameters for Phase 04A travel non-fabrication (stdlib math only).
EARTH_MEAN_RADIUS_METERS = 6_371_008.8
SPHERE_TO_ELLIPSOID_CONSERVATIVE_FACTOR = 0.995
MIN_PHYSICAL_TRAVEL_CONFIDENCE = 0.80
MIN_PHYSICAL_TRAVEL_SEPARATION_METERS = 100.0


class EvidenceIntegrityError(ValueError):
    """Raised when a decision, control, finding or trace violates point-in-time or scope rules."""


@dataclass(frozen=True)
class _TransferEvaluation:
    summary: CaseTransferSummary
    primary_request: TransferIntentEvent | None
    confirmations: tuple[TransferIntentEvent, ...]
    posts: tuple[TransferIntentEvent, ...]
    refusals: tuple[TransferIntentEvent, ...]
    reversals: tuple[TransferIntentEvent, ...]
    req_conflict: bool
    post_conflict: bool
    conf_conflict: bool
    lifecycle_conflict: bool
    missing_request: bool


def _deserialize_observable(payload: Mapping[str, Any]) -> ObservableRecord:
    event_type = payload.get("event_type")
    if event_type in _AUTH_TYPES:
        return AuthenticationEvent.model_validate(payload)
    if event_type in _OBS_TYPES:
        return ObservationRecord.model_validate(payload)
    if event_type in _TRANSFER_TYPES:
        return TransferIntentEvent.model_validate(payload)
    raise EvidenceIntegrityError(f"Unsupported persisted observable event_type: {event_type!r}")


def _compact_utc(ts: datetime) -> str:
    return ts.astimezone(UTC).strftime("%Y%m%dT%H%M%SZ")


def _deterministic_id(prefix: str, *parts: str) -> str:
    raw = "-".join([prefix, *parts])
    if len(raw) <= 64:
        return raw
    digest = hashlib.sha256("|".join(parts).encode("utf-8")).hexdigest()[:12].upper()
    head = raw[: 64 - 13].rstrip("-")
    return f"{head}-{digest}"


def _receipt_id(
    *,
    tenant_id: str,
    case_id: str,
    as_of: datetime,
    queried_at: datetime,
    context_id: str,
    workload_id: str,
    operation: str,
) -> str:
    material = "|".join(
        (
            tenant_id,
            case_id,
            as_of.astimezone(UTC).isoformat(),
            queried_at.astimezone(UTC).isoformat(),
            context_id,
            workload_id,
            operation,
        )
    )
    return "QR-" + hashlib.sha256(material.encode("utf-8")).hexdigest()[:12].upper()


def _unique_ordered(items: Sequence[str]) -> tuple[str, ...]:
    return tuple(dict.fromkeys(items))


def _haversine_meters(lon1: float, lat1: float, lon2: float, lat2: float) -> float:
    """Compute great-circle distance in meters using standard-library spherical trigonometry."""
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlam = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2.0) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlam / 2.0) ** 2
    c = 2.0 * math.asin(min(1.0, math.sqrt(a)))
    return EARTH_MEAN_RADIUS_METERS * c


def _is_supported_physical_travel_pair(
    earlier: ObservationRecord,
    later: ObservationRecord,
    *,
    expected_subject_ref: str | None = None,
) -> bool:
    """Return True only when two observations conservatively establish physical movement.

    Requires:
    1. Both records are ``physical.estimate`` with ``physical_position_established=True`` and
       WGS 84 coordinates (excludes ``network.endpoint``, ``merchant.pos``, ``processor.event``,
       and ``atm.terminal``).
    2. Compatible attribution: identical ``subject_ref`` (matching identity subject if known)
       and identical non-null ``observed_device_ref``.
    3. Strict chronological ordering: ``earlier.occurred_at < later.occurred_at``.
    4. Explicit measurement uncertainty and sufficient confidence on both observations:
       ``precision_meters is not None`` and ``confidence >= MIN_PHYSICAL_TRAVEL_CONFIDENCE``.
    5. Strictly non-overlapping uncertainty regions beyond a conservative anti-jitter margin:
       ``haversine * 0.995 >= precision_1 + precision_2 + MIN_PHYSICAL_TRAVEL_SEPARATION_METERS``.
    """
    if (
        earlier.event_type != "physical.estimate"
        or later.event_type != "physical.estimate"
        or not earlier.physical_position_established
        or not later.physical_position_established
    ):
        return False
    if (
        earlier.longitude is None
        or earlier.latitude is None
        or later.longitude is None
        or later.latitude is None
    ):
        return False
    if earlier.subject_ref != later.subject_ref:
        return False
    if expected_subject_ref is not None and earlier.subject_ref != expected_subject_ref:
        return False
    if (
        earlier.observed_device_ref is None
        or later.observed_device_ref is None
        or earlier.observed_device_ref != later.observed_device_ref
    ):
        return False
    if not (earlier.occurred_at < later.occurred_at):
        return False
    if earlier.precision_meters is None or later.precision_meters is None:
        return False
    if (
        earlier.confidence is None
        or later.confidence is None
        or earlier.confidence < MIN_PHYSICAL_TRAVEL_CONFIDENCE
        or later.confidence < MIN_PHYSICAL_TRAVEL_CONFIDENCE
    ):
        return False

    dist_m = _haversine_meters(
        earlier.longitude, earlier.latitude, later.longitude, later.latitude
    )
    conservative_dist_m = dist_m * SPHERE_TO_ELLIPSOID_CONSERVATIVE_FACTOR
    required_separation_m = (
        earlier.precision_meters + later.precision_meters + MIN_PHYSICAL_TRAVEL_SEPARATION_METERS
    )
    return conservative_dist_m >= required_separation_m


def _summarize_event(record: ObservableRecord) -> str:
    if isinstance(record, AuthenticationEvent):
        device = record.observed_device_ref or "unknown"
        return (
            f"{record.event_type} {record.result} "
            f"({record.verification_class}, mfa_fresh={record.mfa_fresh}, device={device})"
        )
    if isinstance(record, ObservationRecord):
        if record.event_type == "network.endpoint":
            label = record.endpoint_label or "unknown"
            return (
                f"network.endpoint observed ({label}, proxy_signal={record.proxy_signal}, "
                "physical_position=unknown)"
            )
        phys = "established" if record.physical_position_established else "unknown"
        label = record.endpoint_label or "unlabeled"
        return f"{record.event_type} observed ({label}, physical_position={phys})"
    return (
        f"{record.event_type} (intent={record.intent_ref} v{record.intent_version}, "
        f"{record.amount_minor} {record.currency} to {record.beneficiary_ref} via "
        f"{record.channel}, new_beneficiary={record.new_beneficiary})"
    )


def _make_source_watermark(
    *,
    source: str,
    source_role: Literal["identity", "network", "bank", "verification", "additional"],
    as_of: datetime,
    snap: SourceCompletenessSnapshot | None,
    freshness_budget_seconds: int | None,
) -> CaseSourceWatermark:
    status: Literal["unknown", "confirmed", "stale"] = (
        snap.completeness_status if snap is not None else "unknown"
    )
    ct = snap.complete_through_at if snap is not None else None
    stale_budget = snap.is_stale_for_budget if snap is not None else False
    if ct is None:
        gap_seconds: float | None = None
        covers = False
    else:
        raw_gap = (as_of - ct).total_seconds()
        gap_seconds = 0.0 if raw_gap <= 0.0 else round(raw_gap, 6)
        covers = status == "confirmed" and not stale_budget and ct >= as_of
    return CaseSourceWatermark(
        source=source,
        source_role=source_role,
        as_of=as_of,
        completeness_status=status,
        complete_through_at=ct,
        confirmed_at=snap.confirmed_at if snap is not None else None,
        available_at=snap.available_at if snap is not None else None,
        manifest_ref=snap.manifest_ref if snap is not None else None,
        freshness_budget_seconds=freshness_budget_seconds,
        is_stale_for_budget=stale_budget,
        covers_cutoff=covers,
        coverage_gap_seconds=gap_seconds,
    )


def build_source_watermarks(
    *,
    policy: PolicyDefinition | None,
    observed_sources: Sequence[str],
    completeness_snapshots: Mapping[str, SourceCompletenessSnapshot],
    as_of: datetime,
) -> tuple[
    tuple[CaseSourceWatermark, ...],
    datetime | None,
    CompletenessSummary,
]:
    """Build deterministic per-source watermarks distinguishing freshness from cutoff coverage.

    ``complete_for_cutoff`` is returned ONLY when every required source is ``confirmed``,
    within its freshness budget, and confirmed through ``complete_through_at >= as_of``.
    Confirmed, within-budget sources with ``effective_complete_through_at < as_of`` report
    ``fresh_partial_coverage`` explicitly rather than conflating freshness with full coverage.
    """
    watermarks: list[CaseSourceWatermark] = []
    required_sources: list[str] = []
    seen: set[str] = set()

    if policy is not None:
        for req in policy.required_sources:
            seen.add(req.source)
            required_sources.append(req.source)
            watermarks.append(
                _make_source_watermark(
                    source=req.source,
                    source_role=req.role,
                    as_of=as_of,
                    snap=completeness_snapshots.get(req.source),
                    freshness_budget_seconds=req.freshness_budget_seconds,
                )
            )

    for src in sorted(set(observed_sources)):
        if src in seen:
            continue
        seen.add(src)
        watermarks.append(
            _make_source_watermark(
                source=src,
                source_role="additional",
                as_of=as_of,
                snap=completeness_snapshots.get(src),
                freshness_budget_seconds=None,
            )
        )

    scope_wms = (
        [w for w in watermarks if w.source in set(required_sources)]
        if required_sources
        else list(watermarks)
    )
    if not scope_wms or any(
        w.completeness_status == "unknown" or w.complete_through_at is None for w in scope_wms
    ):
        effective_through = None
        summary: CompletenessSummary = "incomplete_unknown"
    else:
        effective_through = min(
            w.complete_through_at for w in scope_wms if w.complete_through_at is not None
        )
        has_stale = any(
            w.completeness_status == "stale" or w.is_stale_for_budget for w in scope_wms
        )
        if has_stale:
            summary = "partial_or_stale"
        elif all(w.covers_cutoff for w in scope_wms) and effective_through >= as_of:
            summary = "complete_for_cutoff"
        else:
            summary = "fresh_partial_coverage"

    return tuple(watermarks), effective_through, summary


def validate_case_response_evidence(response: CaseResponse) -> None:
    """Service-level Phase 04/04A cross-record governance validator.

    Verifies:
    1. Every evidence pointer belongs to the case tenant and trace with
       ``occurred_at <= received_at <= available_at <= as_of``.
    2. Every timeline entry belongs to the case trace.
    3. Every evidence ID cited by ``DecisionRecord`` and every ``ControlAssessmentRecord``
       exists in the verified pre-cutoff evidence pointers.
    4. Every quality finding and every consolidated historical alias satisfies
       ``detected_at <= as_of`` / ``original_detected_at <= as_of``.
    5. Physical travel assertions are backed by at least two ``physical.estimate`` pointers
       and never by network-only observations.
    6. Completeness summary ``complete_for_cutoff`` agrees with watermark cutoff coverage.
    7. Read-only action invariants and zero secret fields hold.
    """
    if not response.evidence_pointers:
        raise EvidenceIntegrityError("Case response must contain at least one evidence pointer")

    known_ids: set[str] = set()
    seen_source_event: set[tuple[str, str]] = set()
    physical_estimate_count = 0
    for ref in response.evidence_pointers:
        ptr = ref.pointer
        if ptr.tenant_id != response.tenant_id:
            raise EvidenceIntegrityError("Evidence pointer tenant_id disagrees with case tenant_id")
        if ref.trace_id != response.trace_id:
            raise EvidenceIntegrityError("Evidence pointer trace_id disagrees with case trace_id")
        if not (ptr.occurred_at <= ptr.received_at <= ref.available_at <= response.as_of):
            raise EvidenceIntegrityError(
                f"Evidence pointer {ptr.evidence_id} violates point-in-time cutoff ordering"
            )
        pair = (ptr.source, ptr.evidence_id)
        if pair in seen_source_event:
            raise EvidenceIntegrityError(f"Duplicate evidence pointer detected: {pair}")
        seen_source_event.add(pair)
        known_ids.add(ptr.evidence_id)
        if ptr.record_kind == "physical.estimate":
            physical_estimate_count += 1

    for entry in response.timeline:
        if entry.trace_id != response.trace_id:
            raise EvidenceIntegrityError("Timeline entry trace_id disagrees with case trace_id")

    missing_dec = [eid for eid in response.decision.evidence_ids if eid not in known_ids]
    if missing_dec:
        raise EvidenceIntegrityError(
            "Decision cites unknown or post-cutoff evidence_ids: " + ", ".join(missing_dec)
        )
    if response.decision.tenant_id != response.tenant_id:
        raise EvidenceIntegrityError("Decision tenant_id disagrees with case tenant_id")

    for ctrl in response.control_assessments:
        if ctrl.tenant_id != response.tenant_id:
            raise EvidenceIntegrityError("ControlAssessment tenant_id disagrees with case tenant")
        missing_ctrl = [eid for eid in ctrl.evidence_ids if eid not in known_ids]
        if missing_ctrl:
            raise EvidenceIntegrityError(
                f"Control {ctrl.control_id} cites unknown or post-cutoff evidence_ids: "
                + ", ".join(missing_ctrl)
            )

    for qf in response.quality_findings:
        if qf.detected_at > response.as_of:
            raise EvidenceIntegrityError(
                f"Quality finding {qf.finding_id} detected_at exceeds case as_of cutoff"
            )
        if qf.historical_finding_ids != qf.alias_ids():
            raise EvidenceIntegrityError("Historical alias identifiers require matching metadata")
        for alias in qf.historical_aliases:
            if alias.original_detected_at > response.as_of:
                raise EvidenceIntegrityError(
                    f"Historical finding alias {alias.historical_finding_id} "
                    "original_detected_at exceeds case as_of cutoff"
                )

    if (
        response.observations_summary.physical_location_status == "unknown"
        and response.physical_travel_status != "unestablished"
    ):
        raise EvidenceIntegrityError(
            "Cannot assert physical travel when physical location observations are unknown"
        )
    if response.physical_travel_status == "observed_physical" and physical_estimate_count < 2:
        raise EvidenceIntegrityError(
            "observed_physical travel requires at least two physical.estimate evidence pointers"
        )
    if response.completeness_summary == "complete_for_cutoff" and (
        response.effective_complete_through_at is None
        or response.effective_complete_through_at < response.as_of
    ):
        raise EvidenceIntegrityError(
            "complete_for_cutoff requires effective_complete_through_at >= as_of"
        )
    if response.action_status != "none" or response.actions_performed:
        raise EvidenceIntegrityError("Read-only case response cannot claim performed actions")

    assert_no_secret_fields(response.model_dump(mode="json"))


def _evaluate_identity(auth_events: Sequence[AuthenticationEvent]) -> CaseIdentitySummary:
    if not auth_events:
        return CaseIdentitySummary(status="unknown")
    primary = auth_events[-1]
    for ev in reversed(auth_events):
        if ev.event_type in ("auth.login", "auth.step_up"):
            primary = ev
            break
    recovery_or_revocation = any(
        ev.event_type
        in ("auth.recovery_requested", "auth.recovery_completed", "auth.session_revoked")
        or ev.result == "revoked"
        for ev in auth_events
    )
    return CaseIdentitySummary(
        status="observed",
        subject_ref=primary.subject_ref,
        session_ref=primary.session_ref,
        verification_class=primary.verification_class,
        auth_result=primary.result,
        observed_device_ref=primary.observed_device_ref,
        mfa_fresh=primary.mfa_fresh,
        recovery_or_revocation_observed=recovery_or_revocation,
        evidence_ids=_unique_ordered([ev.event_id for ev in auth_events]),
    )


def _evaluate_observations(
    obs_events: Sequence[ObservationRecord],
    *,
    expected_subject_ref: str | None = None,
) -> CaseObservationsSummary:
    if not obs_events:
        return CaseObservationsSummary(
            network_observation_status="unknown",
            physical_location_status="unknown",
            physical_travel_status="unestablished",
            network_endpoints=(),
            proxy_signal="unknown",
            observed_device_refs=(),
            evidence_ids=(),
        )

    net_events = [o for o in obs_events if o.event_type == "network.endpoint"]
    phys_events = [o for o in obs_events if o.physical_position_established]

    endpoints = _unique_ordered(
        [o.endpoint_label for o in net_events if o.endpoint_label is not None]
    )
    devices = _unique_ordered(
        [o.observed_device_ref for o in obs_events if o.observed_device_ref is not None]
    )

    proxy_rank = {"unknown": 0, "none": 1, "possible": 2, "confirmed": 3}
    proxy_signal: Literal["none", "possible", "confirmed", "unknown"] = "unknown"
    if net_events:
        proxy_signal = max(
            (o.proxy_signal for o in net_events),
            key=lambda s: proxy_rank[s],
        )

    phys_status: Literal["observed", "unknown"] = "observed" if phys_events else "unknown"

    # H-03: Conservative physical travel evaluation requiring strict chronology, compatible
    # subject/device attribution, explicit precision, sufficient confidence and non-overlapping
    # uncertainty regions beyond anti-jitter separation.
    candidate_estimates = sorted(
        (o for o in phys_events if o.event_type == "physical.estimate"),
        key=lambda o: (o.occurred_at, o.available_at, o.event_id),
    )
    travel_established = False
    for idx, earlier in enumerate(candidate_estimates):
        for later in candidate_estimates[idx + 1 :]:
            if _is_supported_physical_travel_pair(
                earlier,
                later,
                expected_subject_ref=expected_subject_ref,
            ):
                travel_established = True
                break
        if travel_established:
            break

    phys_travel: Literal["unestablished", "observed_physical"] = (
        "observed_physical" if travel_established else "unestablished"
    )

    return CaseObservationsSummary(
        network_observation_status="observed" if net_events else "unknown",
        physical_location_status=phys_status,
        physical_travel_status=phys_travel,
        network_endpoints=endpoints,
        proxy_signal=proxy_signal,
        observed_device_refs=devices,
        evidence_ids=_unique_ordered([o.event_id for o in obs_events]),
    )


def _same_intent_and_subject(a: TransferIntentEvent, b: TransferIntentEvent) -> bool:
    return a.matches_intent(b) and a.subject_ref == b.subject_ref


def _evaluate_transfer(transfer_events: Sequence[TransferIntentEvent]) -> _TransferEvaluation:
    """Evaluate transfer intent binding and lifecycle consistency without unsupported positives.

    M-01 invariant:
    - Returns ``intent_binding_consistent=True`` ONLY when an original ``transfer.requested``
      exists and at least one downstream lifecycle comparison actually succeeded without conflict.
    - Returns ``intent_binding_consistent=False`` whenever a genuine binding or lifecycle conflict
      is established across visible transfer events.
    - Returns ``intent_binding_consistent=None`` whenever comparison evidence is unavailable
      (e.g., posted-only, confirmation-only, request-only, or reversal without posting).
    """
    if not transfer_events:
        return _TransferEvaluation(
            summary=CaseTransferSummary(status="unknown"),
            primary_request=None,
            confirmations=(),
            posts=(),
            refusals=(),
            reversals=(),
            req_conflict=False,
            post_conflict=False,
            conf_conflict=False,
            lifecycle_conflict=False,
            missing_request=False,
        )

    reqs = tuple(e for e in transfer_events if e.event_type == "transfer.requested")
    confs = tuple(e for e in transfer_events if e.event_type == "transfer.confirmed")
    posts = tuple(e for e in transfer_events if e.event_type == "transfer.posted")
    refused = tuple(e for e in transfer_events if e.event_type == "transfer.refused")
    reversed_ev = tuple(e for e in transfer_events if e.event_type == "transfer.reversed")

    primary = reqs[0] if reqs else transfer_events[0]

    if reversed_ev:
        status: Literal["requested", "confirmed", "posted", "refused", "reversed", "unknown"] = (
            "reversed"
        )
    elif refused:
        status = "refused"
    elif posts:
        status = "posted"
    elif confs:
        status = "confirmed"
    else:
        status = "requested"

    if not reqs:
        # Missing original transfer.requested: NEVER return intent_binding_consistent=True or
        # verification_matched=True. Detect genuine contradictions among orphaned lifecycle events.
        cross_event_conflict = False
        verification_matched: bool | None = None

        if len(posts) > 1:
            cross_event_conflict = True
        if len(confs) > 1:
            verification_matched = False
            if any(not _same_intent_and_subject(confs[0], c) for c in confs[1:]):
                cross_event_conflict = True
        if len(refused) > 1 and any(
            not _same_intent_and_subject(refused[0], r) for r in refused[1:]
        ):
            cross_event_conflict = True
        if len(reversed_ev) > 1 and any(
            not _same_intent_and_subject(reversed_ev[0], rv) for rv in reversed_ev[1:]
        ):
            cross_event_conflict = True
        if posts and refused:
            cross_event_conflict = True
        if posts and confs:
            for c in confs:
                for p in posts:
                    if not _same_intent_and_subject(c, p) or c.occurred_at >= p.occurred_at:
                        cross_event_conflict = True
                        verification_matched = False
        if posts and reversed_ev:
            earliest_post_at = min(p.occurred_at for p in posts)
            for rv in reversed_ev:
                if not _same_intent_and_subject(posts[0], rv) or rv.occurred_at < earliest_post_at:
                    cross_event_conflict = True
        if confs and refused:
            for c in confs:
                for r in refused:
                    if not _same_intent_and_subject(c, r):
                        cross_event_conflict = True
                        verification_matched = False

        summary = CaseTransferSummary(
            status=status,
            intent_ref=primary.intent_ref,
            intent_version=primary.intent_version,
            account_ref=primary.account_ref,
            beneficiary_ref=primary.beneficiary_ref,
            amount_minor=primary.amount_minor,
            currency=primary.currency,
            channel=primary.channel,
            new_beneficiary=primary.new_beneficiary,
            intent_binding_consistent=False if cross_event_conflict else None,
            verification_matched=verification_matched,
            evidence_ids=_unique_ordered([e.event_id for e in transfer_events]),
        )
        return _TransferEvaluation(
            summary=summary,
            primary_request=None,
            confirmations=confs,
            posts=posts,
            refusals=refused,
            reversals=reversed_ev,
            req_conflict=False,
            post_conflict=False,
            conf_conflict=(verification_matched is False),
            lifecycle_conflict=cross_event_conflict,
            missing_request=True,
        )

    # Original transfer.requested is present: validate every lifecycle transition against primary.
    req_conflict = len(reqs) > 1 and any(
        not _same_intent_and_subject(primary, r)
        or r.channel != primary.channel
        or r.new_beneficiary != primary.new_beneficiary
        for r in reqs[1:]
    )
    post_conflict = any(
        not _same_intent_and_subject(primary, p)
        or p.occurred_at < primary.occurred_at
        or p.occurred_at > primary.expires_at
        for p in posts
    )
    refused_conflict = any(
        not _same_intent_and_subject(primary, rf) or rf.occurred_at < primary.occurred_at
        for rf in refused
    )
    posted_and_refused_conflict = bool(posts and refused)
    double_post_conflict = len(posts) > 1
    earliest_post = min((p.occurred_at for p in posts), default=None)
    reversal_conflict = any(
        not _same_intent_and_subject(primary, rv)
        or rv.occurred_at < primary.occurred_at
        or (earliest_post is not None and rv.occurred_at < earliest_post)
        for rv in reversed_ev
    )
    reversal_without_post = bool(reversed_ev and not posts)

    conf_intent_conflict = False
    verification_matched = None
    if confs:
        if len(confs) == 1:
            conf = confs[0]
            matches = _same_intent_and_subject(primary, conf)
            timing_ok = primary.occurred_at <= conf.occurred_at <= primary.expires_at
            before_post = all(conf.occurred_at < p.occurred_at for p in posts)
            verification_matched = matches and timing_ok and before_post
            conf_intent_conflict = not matches
        else:
            verification_matched = False
            conf_intent_conflict = any(not _same_intent_and_subject(primary, c) for c in confs)

    lifecycle_conflict = (
        refused_conflict or posted_and_refused_conflict or double_post_conflict or reversal_conflict
    )
    conf_conflict = bool(confs and verification_matched is False)

    intent_binding_consistent: bool | None
    if req_conflict or post_conflict or lifecycle_conflict or conf_intent_conflict:
        intent_binding_consistent = False
    elif reversal_without_post:
        # Cannot confirm full post->reversal binding without transfer.posted evidence.
        intent_binding_consistent = None
    elif posts or refused or (confs and verification_matched is True):
        intent_binding_consistent = True
    else:
        # Request-only (or request + timing-invalid confirmation without intent mismatch) has no
        # succeeded downstream binding comparison.
        intent_binding_consistent = None

    summary = CaseTransferSummary(
        status=status,
        intent_ref=primary.intent_ref,
        intent_version=primary.intent_version,
        account_ref=primary.account_ref,
        beneficiary_ref=primary.beneficiary_ref,
        amount_minor=primary.amount_minor,
        currency=primary.currency,
        channel=primary.channel,
        new_beneficiary=primary.new_beneficiary,
        intent_binding_consistent=intent_binding_consistent,
        verification_matched=verification_matched,
        evidence_ids=_unique_ordered([e.event_id for e in transfer_events]),
    )
    return _TransferEvaluation(
        summary=summary,
        primary_request=primary,
        confirmations=confs,
        posts=posts,
        refusals=refused,
        reversals=reversed_ev,
        req_conflict=req_conflict,
        post_conflict=post_conflict,
        conf_conflict=conf_conflict,
        lifecycle_conflict=lifecycle_conflict,
        missing_request=False,
    )


def _control_spec(policy: PolicyDefinition, control_id: str) -> PolicyControlSpec:
    for spec in policy.controls:
        if spec.control_id == control_id:
            return spec
    raise ValueError(f"Control {control_id} not found in policy {policy.policy_revision}")


def _build_quality_finding_refs(
    *,
    quality_finding_rows: Sequence[Mapping[str, Any]],
    finding_aliases_by_canonical: Mapping[str, Sequence[Any]],
    as_of: datetime,
) -> tuple[CaseQualityFindingRef, ...]:
    """Build immutable point-in-time quality finding refs with temporal alias enforcement (H-01)."""
    refs: list[CaseQualityFindingRef] = []
    for row in quality_finding_rows:
        detected_at = row["detected_at"]
        if detected_at > as_of:
            raise EvidenceIntegrityError(
                f"Post-cutoff quality finding {row['finding_id']} cannot enter as_of evaluation"
            )
        canonical_id = str(row["finding_id"])
        raw_aliases = finding_aliases_by_canonical.get(canonical_id, ())
        alias_models: list[CaseQualityFindingAliasRef] = []
        for item in raw_aliases:
            if not isinstance(item, Mapping):
                raise EvidenceIntegrityError("Historical alias requires detection metadata")
            try:
                alias_ref = CaseQualityFindingAliasRef(
                    historical_finding_id=item["historical_finding_id"],
                    original_detected_at=item["original_detected_at"],
                    consolidated_at=item["consolidated_at"],
                    consolidation_migration=item["consolidation_migration"],
                )
            except (KeyError, ValueError) as exc:
                raise EvidenceIntegrityError("Invalid historical alias metadata") from exc
            if alias_ref.original_detected_at > as_of:
                raise EvidenceIntegrityError("Post-cutoff historical alias cannot enter as_of evaluation")
            alias_models.append(alias_ref)
        refs.append(
            CaseQualityFindingRef(
                finding_id=canonical_id,
                source=str(row["source"]),
                event_id=str(row["event_id"]),
                finding_type=str(row["finding_type"]),
                detected_at=detected_at,
                existing_payload_sha256=str(row["existing_payload_sha256"]),
                conflicting_payload_sha256=str(row["conflicting_payload_sha256"]),
                historical_finding_ids=tuple(a.historical_finding_id for a in alias_models),
                historical_aliases=tuple(alias_models),
            )
        )
    return tuple(refs)


def evaluate_deterministic_case(
    *,
    tenant_id: str,
    case_id: str,
    trace_id: str,
    as_of: datetime,
    queried_at: datetime,
    verified_ctx: TenantExecutionContext,
    workload_id: str,
    raw_event_rows: Sequence[Mapping[str, Any]],
    completeness_snapshots: Mapping[str, SourceCompletenessSnapshot],
    quality_finding_rows: Sequence[Mapping[str, Any]],
    finding_aliases_by_canonical: Mapping[str, Sequence[Any]],
    policy_revision: str = DEMO_PAY_V1.policy_revision,
) -> CaseResponse:
    """Evaluate persisted observable events deterministically at point-in-time ``as_of``."""
    if as_of > queried_at:
        raise ValueError("as_of cutoff cannot exceed trusted current execution clock")
    if not raw_event_rows:
        raise EvidenceIntegrityError("Cannot evaluate a case with zero visible events")

    # Pass every stored record through Phase 02 FeatureConsumerBoundary (truth, tenant & PIT)
    # and enforce H-02 trace consistency on every record.
    boundary = FeatureConsumerBoundary(tenant_id=tenant_id, decision_at=as_of)
    deserialized_pairs: list[tuple[ObservableRecord, str]] = []
    for row in raw_event_rows:
        rec = _deserialize_observable(row["payload_json"])
        admitted = boundary.admit(rec, strict_temporal=True)
        assert admitted is not None
        if admitted.trace_id != trace_id:
            raise EvidenceIntegrityError(
                f"Event {admitted.event_id} trace_id does not match case trace_id"
            )
        deserialized_pairs.append((admitted, str(row["payload_sha256"])))

    deserialized_pairs.sort(
        key=lambda pair: (pair[0].occurred_at, pair[0].available_at, pair[0].event_id, pair[0].source)
    )
    visible_events = [pair[0] for pair in deserialized_pairs]

    timeline: list[CaseTimelineEntry] = []
    evidence_pointers: list[CaseEvidenceReference] = []
    for rec, sha in deserialized_pairs:
        pointer = EvidencePointer(
            evidence_id=rec.event_id,
            tenant_id=rec.tenant_id,
            source=rec.source,
            record_kind=rec.event_type,
            occurred_at=rec.occurred_at,
            received_at=rec.received_at,
            sensitivity_class="synthetic",
            retention_class="standard_audit",
        )
        evidence_pointers.append(
            CaseEvidenceReference(
                pointer=pointer,
                trace_id=rec.trace_id,
                available_at=rec.available_at,
                payload_sha256=sha,
            )
        )
        timeline.append(
            CaseTimelineEntry(
                evidence_id=rec.event_id,
                source=rec.source,
                event_type=rec.event_type,
                occurred_at=rec.occurred_at,
                received_at=rec.received_at,
                available_at=rec.available_at,
                trace_id=rec.trace_id,
                subject_ref=rec.subject_ref,
                session_ref=getattr(rec, "session_ref", None),
                intent_ref=getattr(rec, "intent_ref", None),
                payload_sha256=sha,
                summary=_summarize_event(rec),
            )
        )

    all_evidence_ids = _unique_ordered([rec.event_id for rec in visible_events])
    period_start = min(rec.occurred_at for rec in visible_events)
    period_end = max(rec.occurred_at for rec in visible_events)
    as_of_tag = _compact_utc(as_of)

    auth_events = [e for e in visible_events if isinstance(e, AuthenticationEvent)]
    obs_events = [e for e in visible_events if isinstance(e, ObservationRecord)]
    transfer_events = [e for e in visible_events if isinstance(e, TransferIntentEvent)]

    identity_summary = _evaluate_identity(auth_events)
    observations_summary = _evaluate_observations(
        obs_events,
        expected_subject_ref=identity_summary.subject_ref,
    )
    transfer_eval = _evaluate_transfer(transfer_events)
    transfer_summary = transfer_eval.summary
    req_event = transfer_eval.primary_request
    conf_events = transfer_eval.confirmations
    post_events = transfer_eval.posts

    quality_refs = _build_quality_finding_refs(
        quality_finding_rows=quality_finding_rows,
        finding_aliases_by_canonical=finding_aliases_by_canonical,
        as_of=as_of,
    )

    policy = get_declared_policy(policy_revision)
    watermarks, effective_through, completeness_summary = build_source_watermarks(
        policy=policy,
        observed_sources=[e.source for e in visible_events],
        completeness_snapshots=completeness_snapshots,
        as_of=as_of,
    )

    missing_gaps: list[MissingEvidenceGap] = []
    next_steps: list[NextStepRecommendation] = []
    controls: list[ControlAssessmentRecord] = []

    if policy is None:
        policy_ctx = CasePolicyContext(
            policy_revision=policy_revision,
            policy_status="unmapped",
            effective_from=None,
            effective_until=None,
            scope="unmapped policy revision",
            runbook_revision=DEMO_PAY_V1.runbook_revision,
            rule_engine_version=RULE_ENGINE_VERSION,
        )
        for spec in DEMO_PAY_V1.controls:
            controls.append(
                ControlAssessmentRecord(
                    assessment_id=_deterministic_id("CA", spec.control_id, case_id, as_of_tag),
                    tenant_id=tenant_id,
                    control_id=spec.control_id,
                    policy_revision=policy_revision,
                    clause_locator="unmapped",
                    effective_from=as_of,
                    effective_until=as_of + timedelta(seconds=1),
                    scope="unmapped policy revision",
                    population_count=0,
                    period_start=period_start,
                    period_end=period_end,
                    evidence_ids=(),
                    exception_ref=None,
                    test_version=spec.test_version,
                    outcome="UNMAPPED",
                    reviewer_role=spec.owner_role,
                    assessed_at=as_of,
                )
            )
        decision = DecisionRecord(
            decision_id=_deterministic_id("DEC", case_id, as_of_tag),
            tenant_id=tenant_id,
            case_id=case_id,
            intent_ref=transfer_summary.intent_ref,
            evidence_ids=all_evidence_ids,
            features_version=RULE_ENGINE_VERSION,
            decision_at=as_of,
            score_status="unavailable",
            score_kind="rule",
            score_value=None,
            uncertainty=None,
            policy_revision=policy_revision,
            decision="unavailable",
            reason_codes=("UNMAPPED_POLICY_VERSION",),
        )
        missing_gaps.append(
            MissingEvidenceGap(
                gap_code="UNMAPPED_POLICY_VERSION",
                description=(
                    f"Policy revision {policy_revision} is not declared; controls stay unmapped."
                ),
                owner_role="compliance-reviewer",
                source=None,
            )
        )
        next_steps.append(
            NextStepRecommendation(
                runbook_revision=DEMO_PAY_V1.runbook_revision,
                step="Escalate unmapped policy revision to compliance reviewer before disposition.",
                owner_role="compliance-reviewer",
                requires_human_authorization=True,
            )
        )
    else:
        policy_ctx = CasePolicyContext(
            policy_revision=policy.policy_revision,
            policy_status=policy.status,
            effective_from=policy.effective_from,
            effective_until=policy.effective_until,
            scope=policy.scope,
            runbook_revision=policy.runbook_revision,
            rule_engine_version=policy.rule_engine_version,
        )
        in_policy_window = (
            policy.effective_from <= period_start and period_end <= policy.effective_until
        )

        # Evaluate deterministic risk and uncertainty signals.
        score = 0.0
        uncertainty = 0.0
        reasons: set[str] = set()

        if identity_summary.status == "unknown":
            score += 0.20
            uncertainty += 0.25
            reasons.add("MISSING_IDENTITY_SESSION")
            missing_gaps.append(
                MissingEvidenceGap(
                    gap_code="MISSING_IDENTITY_SESSION",
                    description=(
                        "No authentication or session event is visible at cutoff; "
                        "identity assurance remains unknown."
                    ),
                    owner_role="identity-risk-lead",
                    source="demo-idp",
                )
            )
        else:
            if identity_summary.auth_result in ("failed", "revoked"):
                score += 0.35
                reasons.add("AUTH_FAILED_OR_REVOKED")
            if identity_summary.recovery_or_revocation_observed:
                score += 0.30
                reasons.add("RECOVERY_OR_REVOCATION_OBSERVED")

        if observations_summary.network_observation_status == "unknown" and (
            observations_summary.physical_location_status == "unknown"
        ):
            uncertainty += 0.25
            reasons.add("MISSING_LOCATION_OBSERVATIONS")
            missing_gaps.append(
                MissingEvidenceGap(
                    gap_code="MISSING_LOCATION_OBSERVATIONS",
                    description=(
                        "No network or physical location observations are visible at cutoff; "
                        "location and physical travel remain unknown."
                    ),
                    owner_role="identity-risk-lead",
                    source="demo-edge",
                )
            )
        else:
            if len(observations_summary.network_endpoints) >= 2:
                score += 0.15
                reasons.add("NETWORK_ENDPOINT_CHANGE")
            if observations_summary.proxy_signal == "possible":
                score += 0.10
                uncertainty += 0.15
                reasons.add("UNCERTAIN_PROXY_ENDPOINT")
            elif observations_summary.proxy_signal == "confirmed":
                score += 0.10
                uncertainty += 0.10
                reasons.add("CONFIRMED_PROXY_ENDPOINT")
            if observations_summary.physical_location_status == "unknown":
                uncertainty += 0.20
                reasons.add("PHYSICAL_LOCATION_UNKNOWN")
                missing_gaps.append(
                    MissingEvidenceGap(
                        gap_code="PHYSICAL_LOCATION_UNKNOWN",
                        description=(
                            "No independent physical location signal observed; network "
                            "endpoints cannot establish physical travel."
                        ),
                        owner_role="identity-risk-lead",
                        source="demo-edge",
                    )
                )

        # Completeness-driven uncertainty and gaps (M-02: freshness != full cutoff coverage).
        wm_by_source = {w.source: w for w in watermarks}
        if completeness_summary == "incomplete_unknown":
            uncertainty += 0.25
            reasons.add("SOURCE_COMPLETENESS_UNKNOWN")
        elif completeness_summary == "partial_or_stale":
            uncertainty += 0.25
            reasons.add("SOURCE_COMPLETENESS_STALE")
        elif completeness_summary == "fresh_partial_coverage":
            uncertainty += 0.10
            reasons.add("SOURCE_COMPLETENESS_PARTIAL_FOR_CUTOFF")
            lagging = [
                w
                for w in watermarks
                if w.source_role != "additional"
                and not w.covers_cutoff
                and w.complete_through_at is not None
            ]
            earliest_wm = (
                min(lagging, key=lambda w: (w.complete_through_at, w.source))
                if lagging
                else None
            )
            earliest_req = (
                policy.source_requirement(earliest_wm.source) if earliest_wm is not None else None
            )
            gap_owner = earliest_req.owner_role if earliest_req is not None else "payment-operations"
            gap_source = earliest_wm.source if earliest_wm is not None else None
            through_iso = (
                effective_through.astimezone(UTC).isoformat().replace("+00:00", "Z")
                if effective_through is not None
                else "unknown"
            )
            as_of_iso = as_of.astimezone(UTC).isoformat().replace("+00:00", "Z")
            missing_gaps.append(
                MissingEvidenceGap(
                    gap_code="CUTOFF_COVERAGE_GAP_WITHIN_BUDGET",
                    description=(
                        f"Required sources are within freshness budget but confirmed only through "
                        f"{through_iso} before cutoff {as_of_iso}; absence of later events is "
                        "not confirmed."
                    ),
                    owner_role=gap_owner,
                    source=gap_source,
                )
            )

        if quality_refs:
            score += 0.30
            uncertainty += 0.20
            reasons.add("CONFLICTING_DUPLICATE_EVIDENCE")

        if transfer_eval.post_conflict:
            score += 0.40
            reasons.add("INCOMPATIBLE_TRANSFER_EXECUTION")
        if transfer_eval.req_conflict:
            score += 0.30
            reasons.add("CONFLICTING_TRANSFER_REQUEST")
        if transfer_eval.lifecycle_conflict:
            score += 0.30
            reasons.add("CONFLICTING_TRANSFER_LIFECYCLE")
        if transfer_eval.conf_conflict:
            score += 0.30
            reasons.add("CONFLICTING_VERIFICATION_PROOF")
        if transfer_eval.reversals and not post_events:
            uncertainty += 0.15
            reasons.add("MISSING_TRANSFER_POSTING")
            missing_gaps.append(
                MissingEvidenceGap(
                    gap_code="MISSING_TRANSFER_POSTING",
                    description=(
                        "Transfer reversal is visible without a corresponding transfer.posted "
                        "event at cutoff; execution binding remains unknown."
                    ),
                    owner_role="payment-operations",
                    source="demo-bank",
                )
            )

        # Evaluate C-VERIFY under DEMO-PAY@1 (M-01 hardened across all transfer lifecycle states).
        c_verify_spec = _control_spec(policy, "C-VERIFY")
        c_verify_outcome: ControlOutcome
        c_verify_ev_ids: tuple[str, ...] = ()
        c_verify_pop = 0

        if not in_policy_window:
            c_verify_outcome = "NOT_APPLICABLE"
        elif req_event is None:
            c_verify_ev_ids = transfer_summary.evidence_ids
            c_verify_pop = 1 if transfer_events else 0
            reasons.add("MISSING_TRANSFER_INTENT")
            uncertainty += 0.20
            missing_gaps.append(
                MissingEvidenceGap(
                    gap_code="MISSING_TRANSFER_INTENT",
                    description="No transfer.requested event is visible at cutoff.",
                    owner_role="payment-operations",
                    source="demo-bank",
                )
            )
            if transfer_eval.lifecycle_conflict or transfer_eval.conf_conflict:
                c_verify_outcome = "CONFLICT"
            else:
                c_verify_outcome = "INSUFFICIENT_EVIDENCE"
        elif req_event.channel != "web" or not req_event.new_beneficiary:
            c_verify_outcome = "NOT_APPLICABLE"
        else:
            c_verify_pop = 1
            score += 0.25
            reasons.add("NEW_BENEFICIARY_WEB_TRANSFER")
            c_verify_ev_ids = transfer_summary.evidence_ids
            if transfer_eval.post_conflict:
                c_verify_outcome = "FAIL"
            elif transfer_eval.req_conflict or transfer_eval.lifecycle_conflict:
                c_verify_outcome = "CONFLICT"
            elif transfer_eval.refusals and not post_events and not conf_events:
                # Refused transfer was not executed; C-VERIFY applies to executed payments.
                c_verify_outcome = "NOT_APPLICABLE"
                c_verify_pop = 0
                c_verify_ev_ids = ()
            elif not conf_events:
                c_verify_outcome = "INSUFFICIENT_EVIDENCE"
                score += 0.20
                reasons.add("MISSING_VERIFICATION_PROOF")
                verify_wm = wm_by_source.get("demo-verify")
                if verify_wm and verify_wm.completeness_status == "unknown":
                    gap_desc = (
                        "Verification proof is absent and demo-verify completeness is unknown "
                        "at cutoff; reconcile against source before concluding failure."
                    )
                elif verify_wm and (
                    verify_wm.completeness_status == "stale" or verify_wm.is_stale_for_budget
                ):
                    gap_desc = (
                        "Verification proof is absent while demo-verify completeness is stale "
                        "or behind transfer time; reconcile against source."
                    )
                else:
                    gap_desc = (
                        "No matching payment verification proof is visible at cutoff for an "
                        "in-scope new-beneficiary web transfer."
                    )
                missing_gaps.append(
                    MissingEvidenceGap(
                        gap_code="VERIFICATION_PROOF_MISSING_OR_DELAYED",
                        description=gap_desc,
                        owner_role="payment-operations",
                        source="demo-verify",
                    )
                )
            elif transfer_summary.verification_matched is True:
                c_verify_outcome = "PASS"
            else:
                c_verify_outcome = "CONFLICT"

        controls.append(
            ControlAssessmentRecord(
                assessment_id=_deterministic_id("CA", c_verify_spec.control_id, case_id, as_of_tag),
                tenant_id=tenant_id,
                control_id=c_verify_spec.control_id,
                policy_revision=policy.policy_revision,
                clause_locator=c_verify_spec.clause_locator,
                effective_from=policy.effective_from,
                effective_until=policy.effective_until,
                scope=policy.scope,
                population_count=c_verify_pop,
                period_start=period_start,
                period_end=period_end,
                evidence_ids=c_verify_ev_ids,
                exception_ref=None,
                test_version=c_verify_spec.test_version,
                outcome=c_verify_outcome,
                reviewer_role=c_verify_spec.owner_role,
                assessed_at=as_of,
            )
        )

        # Determine deterministic advisory decision.
        clamped_score = round(min(1.0, score), 4)
        clamped_uncertainty = round(min(1.0, uncertainty), 4)

        if (
            c_verify_outcome in ("FAIL", "CONFLICT")
            or quality_refs
            or transfer_eval.post_conflict
            or transfer_eval.req_conflict
            or transfer_eval.conf_conflict
            or transfer_eval.lifecycle_conflict
            or identity_summary.recovery_or_revocation_observed
            or identity_summary.auth_result in ("failed", "revoked")
        ):
            decision_action: Literal["allow", "step_up", "review", "deny", "unavailable"] = "review"
        elif c_verify_outcome == "INSUFFICIENT_EVIDENCE":
            if post_events or len(observations_summary.network_endpoints) >= 2 or (
                observations_summary.proxy_signal in ("possible", "confirmed")
            ):
                decision_action = "review"
            elif req_event is not None:
                decision_action = "step_up"
            else:
                decision_action = "review"
        elif (
            (req_event is not None and req_event.new_beneficiary)
            or (transfer_eval.reversals and not post_events)
            or len(observations_summary.network_endpoints) >= 2
            or observations_summary.proxy_signal in ("possible", "confirmed")
            or identity_summary.status == "unknown"
            or completeness_summary != "complete_for_cutoff"
        ):
            decision_action = "review"
        else:
            decision_action = "allow"
            if not reasons:
                reasons.add("DETERMINISTIC_BASELINE_CLEAR")

        # Evaluate C-REVIEW under DEMO-PAY@1.
        c_review_spec = _control_spec(policy, "C-REVIEW")
        c_review_ev_ids = transfer_summary.evidence_ids or identity_summary.evidence_ids
        if not in_policy_window:
            c_review_outcome: ControlOutcome = "NOT_APPLICABLE"
            c_review_pop = 0
            c_review_ev_ids = ()
        elif decision_action == "allow":
            c_review_outcome = "NOT_APPLICABLE"
            c_review_pop = 0
            c_review_ev_ids = ()
        else:
            c_review_outcome = "INSUFFICIENT_EVIDENCE"
            c_review_pop = 1
            missing_gaps.append(
                MissingEvidenceGap(
                    gap_code="REVIEWER_DISPOSITION_PENDING",
                    description=(
                        "No authorized reviewer disposition is recorded at cutoff; case "
                        "remains open for assigned fraud lead review."
                    ),
                    owner_role="fraud-lead",
                    source=None,
                )
            )

        controls.append(
            ControlAssessmentRecord(
                assessment_id=_deterministic_id("CA", c_review_spec.control_id, case_id, as_of_tag),
                tenant_id=tenant_id,
                control_id=c_review_spec.control_id,
                policy_revision=policy.policy_revision,
                clause_locator=c_review_spec.clause_locator,
                effective_from=policy.effective_from,
                effective_until=policy.effective_until,
                scope=policy.scope,
                population_count=c_review_pop,
                period_start=period_start,
                period_end=period_end,
                evidence_ids=c_review_ev_ids,
                exception_ref=None,
                test_version=c_review_spec.test_version,
                outcome=c_review_outcome,
                reviewer_role=c_review_spec.owner_role,
                assessed_at=as_of,
            )
        )

        # Evaluate C-GEO under DEMO-PAY@1 (H-03: verify network-only endpoints never establish travel).
        c_geo_spec = _control_spec(policy, "C-GEO")
        if not in_policy_window:
            c_geo_outcome: ControlOutcome = "NOT_APPLICABLE"
            c_geo_pop = 0
            c_geo_ev_ids: tuple[str, ...] = ()
        elif not obs_events:
            c_geo_outcome = "INSUFFICIENT_EVIDENCE"
            c_geo_pop = 0
            c_geo_ev_ids = ()
        else:
            # C-GEO PASS verifies no unsupported physical travel was inferred from network-only
            # endpoints or uncertain physical estimates; physical_travel_status stays explicitly
            # unestablished unless strict H-03 physical.estimate criteria are satisfied.
            c_geo_outcome = "PASS"
            c_geo_pop = len(obs_events)
            c_geo_ev_ids = observations_summary.evidence_ids

        controls.append(
            ControlAssessmentRecord(
                assessment_id=_deterministic_id("CA", c_geo_spec.control_id, case_id, as_of_tag),
                tenant_id=tenant_id,
                control_id=c_geo_spec.control_id,
                policy_revision=policy.policy_revision,
                clause_locator=c_geo_spec.clause_locator,
                effective_from=policy.effective_from,
                effective_until=policy.effective_until,
                scope=policy.scope,
                population_count=c_geo_pop,
                period_start=period_start,
                period_end=period_end,
                evidence_ids=c_geo_ev_ids,
                exception_ref=None,
                test_version=c_geo_spec.test_version,
                outcome=c_geo_outcome,
                reviewer_role=c_geo_spec.owner_role,
                assessed_at=as_of,
            )
        )

        decision = DecisionRecord(
            decision_id=_deterministic_id("DEC", case_id, as_of_tag),
            tenant_id=tenant_id,
            case_id=case_id,
            intent_ref=transfer_summary.intent_ref,
            evidence_ids=all_evidence_ids,
            features_version=policy.rule_engine_version,
            decision_at=as_of,
            score_status="available",
            score_kind="rule",
            score_value=clamped_score,
            uncertainty=clamped_uncertainty,
            policy_revision=policy.policy_revision,
            decision=decision_action,
            reason_codes=tuple(sorted(reasons)),
        )

        # Build advisory next steps (no action performed).
        if c_verify_outcome in ("INSUFFICIENT_EVIDENCE", "FAIL", "CONFLICT"):
            next_steps.append(
                NextStepRecommendation(
                    runbook_revision=policy.runbook_revision,
                    step=(
                        "Reconcile payment verification and transfer intent against the "
                        "authoritative payment source through approved operations processes."
                    ),
                    owner_role="payment-operations",
                    requires_human_authorization=True,
                )
            )
        if quality_refs:
            next_steps.append(
                NextStepRecommendation(
                    runbook_revision=policy.runbook_revision,
                    step=(
                        "Reconcile conflicting duplicate event findings before relying on "
                        "affected records for final disposition."
                    ),
                    owner_role="payment-operations",
                    requires_human_authorization=True,
                )
            )
        if c_review_outcome == "INSUFFICIENT_EVIDENCE":
            next_steps.append(
                NextStepRecommendation(
                    runbook_revision=policy.runbook_revision,
                    step=(
                        "Review open case timeline, location uncertainty and control evidence; "
                        "record an accountable human disposition."
                    ),
                    owner_role="fraud-lead",
                    requires_human_authorization=True,
                )
            )

    query_receipt = QueryReceiptRecord(
        receipt_id=_receipt_id(
            tenant_id=tenant_id,
            case_id=case_id,
            as_of=as_of,
            queried_at=queried_at,
            context_id=verified_ctx.context_id,
            workload_id=workload_id,
            operation="case.show",
        ),
        tenant_id=tenant_id,
        purpose=verified_ctx.purpose,
        subject_ref=verified_ctx.principal_id,
        workload_id=workload_id,
        role_scope=verified_ctx.role_scope,
        case_id=case_id,
        operation="case.show",
        returned_field_classes=(
            "synthetic_events",
            "evidence_pointers",
            "source_watermarks",
            "deterministic_decision",
            "control_results",
        ),
        queried_at=queried_at,
        as_of=as_of,
        result="allowed",
    )

    response = CaseResponse(
        tenant_id=tenant_id,
        case_id=case_id,
        trace_id=trace_id,
        as_of=as_of,
        policy=policy_ctx,
        source_watermarks=watermarks,
        effective_complete_through_at=effective_through,
        completeness_summary=completeness_summary,
        identity_summary=identity_summary,
        observations_summary=observations_summary,
        transfer_summary=transfer_summary,
        timeline=tuple(timeline),
        evidence_pointers=tuple(evidence_pointers),
        decision=decision,
        control_assessments=tuple(controls),
        quality_findings=quality_refs,
        missing_evidence=tuple(missing_gaps),
        next_steps=tuple(next_steps),
        physical_location_status=observations_summary.physical_location_status,
        physical_travel_status=observations_summary.physical_travel_status,
        fraud_determination="undetermined",
        action_status="none",
        actions_performed=(),
        query_receipt=query_receipt,
    )
    validate_case_response_evidence(response)
    return response
