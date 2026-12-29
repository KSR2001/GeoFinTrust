"""Read-only case query service, server-owned case/trace registry and traced pipeline."""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal

from geofintrust.cases.models import (
    CaseResponse,
    CaseTraceBinding,
    FeedHealthResponse,
    LayerTraceStep,
    ResolvedQualityFindingResponse,
    VerticalSliceTraceReceipt,
)
from geofintrust.cases.rules import build_source_watermarks, evaluate_deterministic_case
from geofintrust.contracts.common import _parse_utc_instant
from geofintrust.contracts.ingestion import HistoricalReplayContext, IngestionContext
from geofintrust.policies.demo_pay import (
    DEMO_PAY_V1,
    get_declared_policy,
    validate_policy_revision_format,
)
from geofintrust.storage.context import (
    CrossTenantContextError,
    TenantContextAuthority,
    TenantExecutionContext,
    _require_utc,
)
from geofintrust.storage.repository import (
    ReaderRepository,
    SourceCompletenessSnapshot,
    StorageRepository,
    StoreOutcome,
)

_EVIDENCE_ID_RE = re.compile(r"^[A-Z0-9][A-Z0-9_-]{1,63}$")
_TRACE_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{1,127}$")
_SOURCE_ID_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{1,63}$")
_WORKLOAD_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$")


class CaseNotFoundError(LookupError):
    """Non-disclosing error raised when a case is missing or outside authorized scope."""


class FindingNotFoundError(LookupError):
    """Non-disclosing error raised when a quality finding is missing or outside scope."""


def _validate_identifier(value: str, pattern: re.Pattern[str], label: str) -> str:
    if not isinstance(value, str) or not pattern.fullmatch(value):
        raise ValueError(f"Invalid {label} format")
    return value


def parse_optional_utc(value: datetime | str | None, label: str) -> datetime | None:
    """Parse an optional strict UTC instant from a datetime or ISO-8601 UTC string."""
    if value is None:
        return None
    if isinstance(value, datetime):
        return _require_utc(value, label)
    if isinstance(value, str):
        return _parse_utc_instant(value)
    raise ValueError(f"{label} must be a UTC datetime or ISO-8601 UTC string")


class CaseTraceRegistry:
    """Immutable server-owned tenant-scoped registry binding case IDs to trace IDs (H-02).

    Enforces a strict per-tenant 1-to-1 bijection so callers can never relabel one case's
    evidence, decisions, control assessments or query receipts under another case ID.
    - When ``(tenant_id, case_id)`` has an explicit server-owned binding, that exact
      ``trace_id`` is authoritative.
    - Otherwise, ``case_id`` defaults strictly to ``trace_id == case_id`` UNLESS ``case_id``
      is already owned as a bound ``trace_id`` by another case in the same tenant.
    - Any caller-supplied ``requested_trace_id`` can only verify (never override) the
      authoritative trace ID; mismatches fail with a non-disclosing ``CaseNotFoundError``.
    """

    def __init__(self, bindings: Sequence[CaseTraceBinding] = ()) -> None:
        by_case: dict[tuple[str, str], str] = {}
        by_trace: dict[tuple[str, str], str] = {}
        for item in bindings:
            binding = (
                item
                if isinstance(item, CaseTraceBinding)
                else CaseTraceBinding.model_validate(item)
            )
            case_key = (binding.tenant_id, binding.case_id)
            trace_key = (binding.tenant_id, binding.trace_id)
            if case_key in by_case:
                raise ValueError(
                    f"Duplicate case-to-trace binding for ({binding.tenant_id}, {binding.case_id})"
                )
            if trace_key in by_trace:
                raise ValueError(
                    f"Duplicate trace-to-case binding for ({binding.tenant_id}, {binding.trace_id})"
                )
            by_case[case_key] = binding.trace_id
            by_trace[trace_key] = binding.case_id
        self._by_case = by_case
        self._by_trace = by_trace

    def resolve_trace_id(
        self,
        tenant_id: str,
        case_id: str,
        *,
        requested_trace_id: str | None = None,
    ) -> str:
        """Resolve the authoritative trace_id for ``(tenant_id, case_id)`` fail-closed."""
        case_key = (tenant_id, case_id)
        if case_key in self._by_case:
            expected_trace = self._by_case[case_key]
        else:
            # Prevent bypassing an explicit binding by passing a bound trace_id as case_id.
            owner_case = self._by_trace.get((tenant_id, case_id))
            if owner_case is not None and owner_case != case_id:
                raise CaseNotFoundError("Case not found or not accessible in authorized scope")
            expected_trace = case_id

        if requested_trace_id is not None and requested_trace_id != expected_trace:
            raise CaseNotFoundError("Case not found or not accessible in authorized scope")
        return expected_trace


@dataclass(frozen=True)
class CompletenessConfirmationInput:
    """Authoritative source completeness confirmation to record during a traced slice."""

    source: str
    complete_through_at: datetime
    manifest_ref: str
    confirmed_at: datetime


@dataclass(frozen=True)
class CompletenessStatusInput:
    """Explicit source completeness status ('unknown' or 'stale') to record during a slice."""

    source: str
    status: Literal["unknown", "stale"]
    observed_at: datetime | None = None
    manifest_ref: str | None = None


class CaseReadService:
    """Strictly read-only case and feed query service backed by ``gft_reader_role``.

    Enforces sealed ``TenantExecutionContext`` verification against the authority's
    trusted current execution clock on every call and never exposes write operations.
    """

    def __init__(
        self,
        reader: ReaderRepository,
        authority: TenantContextAuthority,
        *,
        case_trace_registry: CaseTraceRegistry | None = None,
    ) -> None:
        self._reader = reader
        self._authority = authority
        self._case_trace_registry = (
            case_trace_registry if case_trace_registry is not None else CaseTraceRegistry()
        )

    def resolve_expected_trace_id(
        self,
        tenant_id: str,
        case_id: str,
        *,
        requested_trace_id: str | None = None,
    ) -> str:
        """Resolve the server-owned trace binding for a validated tenant and case ID."""
        validated_case_id = _validate_identifier(case_id, _EVIDENCE_ID_RE, "case_id")
        validated_requested = (
            None
            if requested_trace_id is None
            else _validate_identifier(requested_trace_id, _TRACE_ID_RE, "trace_id")
        )
        return self._case_trace_registry.resolve_trace_id(
            tenant_id,
            validated_case_id,
            requested_trace_id=validated_requested,
        )

    def get_case(
        self,
        exec_ctx: TenantExecutionContext,
        *,
        case_id: str,
        as_of: datetime | str | None = None,
        policy_revision: str = DEMO_PAY_V1.policy_revision,
        trace_id: str | None = None,
        workload_id: str = "WL-READ-SERVICE",
    ) -> CaseResponse:
        """Assemble a deterministic, evidence-verified read-only case response at ``as_of``."""
        validated_case_id = _validate_identifier(case_id, _EVIDENCE_ID_RE, "case_id")
        validated_requested_trace = (
            None
            if trace_id is None
            else _validate_identifier(trace_id, _TRACE_ID_RE, "trace_id")
        )
        validated_policy = validate_policy_revision_format(policy_revision)
        validated_workload = _validate_identifier(workload_id, _WORKLOAD_ID_RE, "workload_id")

        verified = self._authority.verify(exec_ctx, expected_role="reader")
        queried_at = self._authority.current_time()
        parsed_as_of = parse_optional_utc(as_of, "as_of")
        effective_as_of = queried_at if parsed_as_of is None else parsed_as_of
        if effective_as_of > queried_at:
            raise ValueError("as_of cutoff cannot exceed trusted current execution clock")

        # H-02: Authoritative server-owned case-to-trace resolution (never caller-overridable).
        authoritative_trace_id = self._case_trace_registry.resolve_trace_id(
            verified.tenant_id,
            validated_case_id,
            requested_trace_id=validated_requested_trace,
        )

        rows = self._reader.list_events(
            verified,
            trace_id=authoritative_trace_id,
            cutoff_at=effective_as_of,
        )
        if not rows:
            raise CaseNotFoundError("Case not found or not accessible in authorized scope")

        policy = get_declared_policy(validated_policy)
        sources_to_query: list[str] = []
        seen_sources: set[str] = set()
        if policy is not None:
            for req in policy.required_sources:
                seen_sources.add(req.source)
                sources_to_query.append(req.source)
        for row in rows:
            src = str(row["source"])
            if src not in seen_sources:
                seen_sources.add(src)
                sources_to_query.append(src)

        completeness_snapshots: dict[str, SourceCompletenessSnapshot] = {}
        for src in sources_to_query:
            budget = None
            if policy is not None:
                req = policy.source_requirement(src)
                if req is not None:
                    budget = req.freshness_budget
            completeness_snapshots[src] = self._reader.get_source_completeness_as_of(
                verified,
                src,
                as_of=effective_as_of,
                freshness_budget=budget,
            )

        event_ids = tuple(dict.fromkeys(str(r["event_id"]) for r in rows))
        visible_source_event_pairs = {(str(r["source"]), str(r["event_id"])) for r in rows}
        raw_findings = self._reader.list_quality_findings(
            verified,
            event_ids=event_ids,
            cutoff_at=effective_as_of,
        )
        findings = [
            f_row
            for f_row in raw_findings
            if (str(f_row["source"]), str(f_row["event_id"])) in visible_source_event_pairs
        ]
        # H-01: Filter historical aliases strictly on original_detected_at <= effective_as_of.
        aliases_by_canonical: dict[str, list[dict[str, Any]]] = {}
        for f_row in findings:
            canonical_id = str(f_row["finding_id"])
            aliases_by_canonical[canonical_id] = self._reader.list_quality_finding_aliases(
                verified,
                canonical_finding_id=canonical_id,
                cutoff_at=effective_as_of,
            )

        return evaluate_deterministic_case(
            tenant_id=verified.tenant_id,
            case_id=validated_case_id,
            trace_id=authoritative_trace_id,
            as_of=effective_as_of,
            queried_at=queried_at,
            verified_ctx=verified,
            workload_id=validated_workload,
            raw_event_rows=rows,
            completeness_snapshots=completeness_snapshots,
            quality_finding_rows=findings,
            finding_aliases_by_canonical=aliases_by_canonical,
            policy_revision=validated_policy,
        )

    def get_feed_health(
        self,
        exec_ctx: TenantExecutionContext,
        *,
        sources: Sequence[str] | None = None,
        as_of: datetime | str | None = None,
        policy_revision: str = DEMO_PAY_V1.policy_revision,
    ) -> FeedHealthResponse:
        """Return historical per-source completeness health strictly within tenant scope."""
        validated_policy = validate_policy_revision_format(policy_revision)
        verified = self._authority.verify(exec_ctx, expected_role="reader")
        queried_at = self._authority.current_time()
        parsed_as_of = parse_optional_utc(as_of, "as_of")
        effective_as_of = queried_at if parsed_as_of is None else parsed_as_of
        if effective_as_of > queried_at:
            raise ValueError("as_of cutoff cannot exceed trusted current execution clock")

        policy = get_declared_policy(validated_policy)
        if sources is not None and len(sources) > 0:
            requested = [
                _validate_identifier(src, _SOURCE_ID_RE, "source")
                for src in dict.fromkeys(sources)
            ]
        elif policy is not None:
            requested = [req.source for req in policy.required_sources]
        else:
            requested = [req.source for req in DEMO_PAY_V1.required_sources]

        snapshots: dict[str, SourceCompletenessSnapshot] = {}
        for src in requested:
            budget = None
            if policy is not None:
                req = policy.source_requirement(src)
                if req is not None:
                    budget = req.freshness_budget
            snapshots[src] = self._reader.get_source_completeness_as_of(
                verified,
                src,
                as_of=effective_as_of,
                freshness_budget=budget,
            )

        if sources is not None and len(sources) > 0:
            watermarks, effective_through, summary = build_source_watermarks(
                policy=None,
                observed_sources=requested,
                completeness_snapshots=snapshots,
                as_of=effective_as_of,
            )
            if policy is not None:
                enriched = []
                for wm in watermarks:
                    req = policy.source_requirement(wm.source)
                    if req is not None:
                        enriched.append(
                            wm.model_copy(
                                update={
                                    "source_role": req.role,
                                    "freshness_budget_seconds": req.freshness_budget_seconds,
                                }
                            )
                        )
                    else:
                        enriched.append(wm)
                watermarks = tuple(enriched)
        else:
            watermarks, effective_through, summary = build_source_watermarks(
                policy=policy,
                observed_sources=requested,
                completeness_snapshots=snapshots,
                as_of=effective_as_of,
            )

        return FeedHealthResponse(
            tenant_id=verified.tenant_id,
            as_of=effective_as_of,
            queried_at=queried_at,
            effective_complete_through_at=effective_through,
            completeness_summary=summary,
            covers_cutoff=(summary == "complete_for_cutoff"),
            feeds=watermarks,
        )

    def resolve_quality_finding(
        self,
        exec_ctx: TenantExecutionContext,
        *,
        finding_id: str,
    ) -> ResolvedQualityFindingResponse:
        """Resolve a canonical or consolidated historical quality finding ID under RLS."""
        validated_id = _validate_identifier(finding_id, _EVIDENCE_ID_RE, "finding_id")
        verified = self._authority.verify(exec_ctx, expected_role="reader")
        row = self._reader.resolve_quality_finding(verified, validated_id)
        if row is None:
            raise FindingNotFoundError(
                "Quality finding not found or not accessible in authorized scope"
            )
        return ResolvedQualityFindingResponse(
            tenant_id=str(row["tenant_id"]),
            queried_finding_id=str(row["queried_finding_id"]),
            canonical_finding_id=str(row["canonical_finding_id"]),
            resolved_via_alias=bool(row["resolved_via_alias"]),
            source=str(row["source"]),
            event_id=str(row["event_id"]),
            finding_type=str(row["finding_type"]),
            detected_at=row["detected_at"],
            last_seen_at=row["last_seen_at"],
            occurrence_count=int(row["occurrence_count"]),
            status=str(row["status"]),
            existing_payload_sha256=str(row["existing_payload_sha256"]),
            conflicting_payload_sha256=str(row["conflicting_payload_sha256"]),
            historical_finding_ids=tuple(row.get("historical_finding_ids", ())),
            alias_original_detected_at=row.get("alias_original_detected_at"),
            alias_original_status=row.get("alias_original_status"),
            alias_consolidated_at=row.get("alias_consolidated_at"),
            alias_consolidation_migration=row.get("alias_consolidation_migration"),
        )


class VerticalSlicePipeline:
    """End-to-end Phase 04 vertical slice tracing one synthetic request across all layers.

    Strictly separates write operations (``StorageRepository`` + ``ingest`` context)
    from read-only case assembly (``CaseReadService`` + ``reader`` context).
    """

    def __init__(
        self,
        storage: StorageRepository,
        case_service: CaseReadService,
        authority: TenantContextAuthority,
    ) -> None:
        self._storage = storage
        self._case_service = case_service
        self._authority = authority

    def run_traced_slice(
        self,
        *,
        ingest_ctx: TenantExecutionContext,
        reader_ctx: TenantExecutionContext,
        case_id: str,
        events: Sequence[tuple[Any, IngestionContext | HistoricalReplayContext]],
        completeness_confirmations: Sequence[CompletenessConfirmationInput] = (),
        completeness_statuses: Sequence[CompletenessStatusInput] = (),
        as_of: datetime | str | None = None,
        policy_revision: str = DEMO_PAY_V1.policy_revision,
        trace_id: str | None = None,
        workload_id: str = "WL-READ-SERVICE",
    ) -> tuple[CaseResponse, VerticalSliceTraceReceipt, tuple[StoreOutcome, ...]]:
        """Execute validation, storage, completeness recording and read-only case evaluation."""
        verified_ingest = self._authority.verify(ingest_ctx, expected_role="ingest")
        verified_reader = self._authority.verify(reader_ctx, expected_role="reader")
        if verified_ingest.tenant_id != verified_reader.tenant_id:
            raise CrossTenantContextError(
                "Ingest and reader execution contexts must belong to the same tenant"
            )
        # Validate server-owned case-to-trace association before writing or reading.
        expected_trace_id = self._case_service.resolve_expected_trace_id(
            verified_ingest.tenant_id,
            case_id,
            requested_trace_id=trace_id,
        )

        # Check the whole batch before the first independently committed write.
        # Store the same top-level fields we checked, including during replay.
        checked_events: list[tuple[dict[str, Any], IngestionContext | HistoricalReplayContext]] = []
        for payload, context in events:
            if not isinstance(context, (IngestionContext, HistoricalReplayContext)):
                raise TypeError("Event context must be IngestionContext or HistoricalReplayContext")
            if not isinstance(payload, dict):
                raise CaseNotFoundError("Case not found or not accessible in authorized scope")
            snapshot = dict(payload)
            if snapshot.get("trace_id") != expected_trace_id:
                raise CaseNotFoundError("Case not found or not accessible in authorized scope")
            checked_events.append((snapshot, context))

        outcomes: list[StoreOutcome] = []
        accepted_ids: list[str] = []
        quarantined_count = 0
        conflict_count = 0
        duplicate_count = 0

        for raw_payload, item_ctx in checked_events:
            if isinstance(item_ctx, IngestionContext):
                outcome = self._storage.ingest_and_store(raw_payload, item_ctx, verified_ingest)
            else:
                outcome = self._storage.replay_and_store(raw_payload, item_ctx, verified_ingest)
            outcomes.append(outcome)
            if outcome.status == "accepted" and outcome.event_id:
                accepted_ids.append(outcome.event_id)
            elif outcome.status == "duplicate":
                duplicate_count += 1
            elif outcome.status == "quarantined":
                quarantined_count += 1
            elif outcome.status in ("conflict", "conflict_duplicate"):
                conflict_count += 1

        for conf in completeness_confirmations:
            self._storage.confirm_source_completeness(
                verified_ingest,
                source=conf.source,
                complete_through_at=conf.complete_through_at,
                manifest_ref=conf.manifest_ref,
                confirmed_at=conf.confirmed_at,
            )
        for st in completeness_statuses:
            self._storage.record_source_completeness_status(
                verified_ingest,
                source=st.source,
                status=st.status,
                observed_at=st.observed_at,
                manifest_ref=st.manifest_ref,
            )

        response = self._case_service.get_case(
            verified_reader,
            case_id=case_id,
            as_of=as_of,
            policy_revision=policy_revision,
            trace_id=expected_trace_id,
            workload_id=workload_id,
        )

        visible_ids = tuple(ref.pointer.evidence_id for ref in response.evidence_pointers)
        val_status: Literal["ok", "quarantined", "conflict"] = (
            "quarantined" if quarantined_count else "ok"
        )
        store_status: Literal["ok", "quarantined", "conflict"] = (
            "conflict" if conflict_count else ("quarantined" if quarantined_count else "ok")
        )
        layers = (
            LayerTraceStep(
                layer="validation",
                status=val_status,
                detail=(
                    f"Validated {len(outcomes)} payload(s): "
                    f"{len(outcomes) - quarantined_count} passed v1 schema, "
                    f"{quarantined_count} quarantined."
                ),
                evidence_ids=tuple(dict.fromkeys(accepted_ids)),
            ),
            LayerTraceStep(
                layer="storage",
                status=store_status,
                detail=(
                    f"Persisted {len(accepted_ids)} new, {duplicate_count} duplicate, "
                    f"{conflict_count} conflict, {quarantined_count} quarantined; "
                    f"{len(completeness_confirmations)} completeness confirmation(s)."
                ),
                evidence_ids=tuple(dict.fromkeys(accepted_ids)),
            ),
            LayerTraceStep(
                layer="point_in_time_read",
                status="ok",
                detail=(
                    f"Loaded {len(visible_ids)} visible event(s) and "
                    f"{len(response.source_watermarks)} historical source watermark(s) at cutoff."
                ),
                evidence_ids=visible_ids,
            ),
            LayerTraceStep(
                layer="deterministic_rules",
                status="ok",
                detail=(
                    f"Evaluated {response.policy.policy_revision} deterministically: "
                    f"decision={response.decision.decision}, "
                    f"controls={len(response.control_assessments)}."
                ),
                evidence_ids=response.decision.evidence_ids,
            ),
            LayerTraceStep(
                layer="read_only_case_response",
                status="ok",
                detail=(
                    f"Verified evidence pointers and emitted read-only CaseResponse "
                    f"(action_status={response.action_status}, receipt={response.query_receipt.receipt_id})."
                ),
                evidence_ids=visible_ids,
            ),
        )

        receipt = VerticalSliceTraceReceipt(
            tenant_id=response.tenant_id,
            case_id=response.case_id,
            trace_id=response.trace_id,
            as_of=response.as_of,
            policy_revision=response.policy.policy_revision,
            ingested_statuses=tuple(o.status for o in outcomes),
            visible_evidence_ids=visible_ids,
            decision_id=response.decision.decision_id,
            query_receipt_id=response.query_receipt.receipt_id,
            layers=layers,
        )
        return response, receipt, tuple(outcomes)
