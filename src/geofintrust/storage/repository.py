"""Scoped repositories with trusted auth clock, historical completeness & atomic monotonicity."""

from __future__ import annotations

import uuid
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Literal

import sqlalchemy as sa
from sqlalchemy import func, select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.engine import Connection, Engine
from sqlalchemy.exc import IntegrityError

from geofintrust.contracts.events import ObservationRecord
from geofintrust.contracts.ingestion import (
    HistoricalReplayContext,
    IngestionContext,
    IngestionResult,
    ingest_historical_replay,
    ingest_record,
)
from geofintrust.storage.context import (
    CrossTenantContextError,
    TenantContextAuthority,
    TenantExecutionContext,
    _require_utc,
)
from geofintrust.storage.fingerprint import canonical_payload_sha256
from geofintrust.storage.models import (
    ingestion_quarantine,
    observable_events,
    outbox_events,
    quality_finding_aliases,
    quality_findings,
    quarantine_purge_audit,
    runtime_settings,
    source_completeness_history,
    source_watermarks,
)

PurgeReasonCode = Literal[
    "TTL_EXPIRED",
    "RETENTION_POLICY_PURGE",
    "LEGAL_ERASURE_APPROVED",
]

ALLOWED_PURGE_REASONS: frozenset[str] = frozenset(
    {
        "TTL_EXPIRED",
        "RETENTION_POLICY_PURGE",
        "LEGAL_ERASURE_APPROVED",
    }
)


@dataclass(frozen=True)
class StoreOutcome:
    """Atomic storage outcome for an ingested or replayed payload."""

    status: Literal["accepted", "duplicate", "conflict", "conflict_duplicate", "quarantined"]
    tenant_id: str
    source: str
    event_id: str | None = None
    event_row_id: int | None = None
    payload_sha256: str | None = None
    finding_id: str | None = None
    conflict_occurrences: int = 0
    is_repeat_conflict: bool = False
    quarantine_id: str | None = None
    outbox_id: str | None = None
    reason_code: str | None = None


@dataclass(frozen=True)
class SourceCompletenessSnapshot:
    """Point-in-time authoritative source completeness view as known by the platform at ``as_of``.

    Separates source confirmation/observation time (``confirmed_at``) from trusted platform
    knowledge/availability time (``available_at``). Only records where both
    ``confirmed_at <= as_of`` and ``available_at <= as_of`` are visible.
    """

    tenant_id: str
    source: str
    as_of: datetime
    completeness_status: Literal["unknown", "confirmed", "stale"]
    complete_through_at: datetime | None
    confirmed_at: datetime | None
    available_at: datetime | None
    manifest_ref: str | None
    is_stale_for_budget: bool = False


@dataclass(frozen=True)
class ReconciliationReport:
    """Reconciled operational accounting and completeness state.

    Field scoping contract (H-01):
    - **Current operational accounting fields** (scoped by ``counts_scope == "current"`` at
      ``reconciled_at``): ``watermark_*``, ``cumulative_quarantined``, ``purged_quarantined``,
      ``audited_purged_quarantined``, ``live_events``, ``live_conflicts``,
      ``live_conflict_occurrences``, ``active_quarantined``, ``expired_unpurged_quarantined``,
      ``live_outbox_total``, ``latest_occurred_at``, and ``latest_received_at``.
    - **Completeness fields** (scoped by ``completeness_scope`` at ``completeness_as_of``):
      ``complete_through_at``, ``completeness_status``, ``completeness_manifest_ref``,
      ``completeness_confirmed_at``, and ``completeness_available_at``. When ``as_of`` is
      requested, ``completeness_scope == "historical_as_of"`` and completeness is resolved
      strictly from ``source_completeness_history`` where ``confirmed_at <= completeness_as_of``
      and ``available_at <= completeness_as_of``.
    """

    tenant_id: str
    source: str
    reconciled_at: datetime
    counts_scope: Literal["current"]
    completeness_scope: Literal["current", "historical_as_of"]
    completeness_as_of: datetime
    watermark_accepted: int
    watermark_duplicate: int
    watermark_conflict: int
    watermark_conflict_repeat: int
    cumulative_quarantined: int
    purged_quarantined: int
    audited_purged_quarantined: int
    live_events: int
    live_conflicts: int
    live_conflict_occurrences: int
    active_quarantined: int
    expired_unpurged_quarantined: int
    live_outbox_total: int
    latest_occurred_at: datetime | None
    latest_received_at: datetime | None
    complete_through_at: datetime | None
    completeness_status: str
    completeness_manifest_ref: str | None
    completeness_confirmed_at: datetime | None = None
    completeness_available_at: datetime | None = None

    @property
    def is_reconciled(self) -> bool:
        return (
            self.watermark_accepted == self.live_events
            and self.watermark_conflict == self.live_conflicts
            and (self.watermark_conflict + self.watermark_conflict_repeat)
            == self.live_conflict_occurrences
            and self.cumulative_quarantined == (self.active_quarantined + self.purged_quarantined)
            and self.purged_quarantined == self.audited_purged_quarantined
        )


def _activate_tenant_rls(conn: Connection, tenant_id: str) -> None:
    conn.execute(
        text("SELECT set_config('app.current_tenant', :tenant_id, true)"),
        {"tenant_id": tenant_id},
    )


def _upsert_source_counters(
    conn: Connection,
    *,
    tenant_id: str,
    source: str,
    recorded_at: datetime,
    latest_occurred_at: datetime | None = None,
    latest_received_at: datetime | None = None,
    accepted_delta: int = 0,
    duplicate_delta: int = 0,
    conflict_delta: int = 0,
    conflict_repeat_delta: int = 0,
    quarantined_delta: int = 0,
    quarantined_purged_delta: int = 0,
) -> None:
    """Update delivery counters and latest seen times without claiming completeness."""
    stmt = pg_insert(source_watermarks).values(
        tenant_id=tenant_id,
        source=source,
        latest_occurred_at=latest_occurred_at,
        latest_received_at=latest_received_at,
        complete_through_at=None,
        completeness_status="unknown",
        completeness_manifest_ref=None,
        completeness_confirmed_at=None,
        completeness_available_at=None,
        accepted_count=accepted_delta,
        duplicate_count=duplicate_delta,
        conflict_count=conflict_delta,
        conflict_repeat_count=conflict_repeat_delta,
        quarantined_count=quarantined_delta,
        quarantined_purged_count=quarantined_purged_delta,
        updated_at=recorded_at,
    )
    stmt = stmt.on_conflict_do_update(
        index_elements=["tenant_id", "source"],
        set_={
            "latest_occurred_at": (
                func.greatest(
                    source_watermarks.c.latest_occurred_at, stmt.excluded.latest_occurred_at
                )
                if latest_occurred_at is not None
                else source_watermarks.c.latest_occurred_at
            ),
            "latest_received_at": (
                func.greatest(
                    source_watermarks.c.latest_received_at, stmt.excluded.latest_received_at
                )
                if latest_received_at is not None
                else source_watermarks.c.latest_received_at
            ),
            "accepted_count": source_watermarks.c.accepted_count + accepted_delta,
            "duplicate_count": source_watermarks.c.duplicate_count + duplicate_delta,
            "conflict_count": source_watermarks.c.conflict_count + conflict_delta,
            "conflict_repeat_count": (
                source_watermarks.c.conflict_repeat_count + conflict_repeat_delta
            ),
            "quarantined_count": source_watermarks.c.quarantined_count + quarantined_delta,
            "quarantined_purged_count": (
                source_watermarks.c.quarantined_purged_count + quarantined_purged_delta
            ),
            "updated_at": recorded_at,
        },
    )
    conn.execute(stmt)


def _write_outbox(
    conn: Connection,
    *,
    tenant_id: str,
    aggregate_type: str,
    aggregate_id: str,
    topic: str,
    payload: dict[str, Any],
    created_at: datetime,
) -> str:
    outbox_id = "OBX-" + uuid.uuid4().hex[:12].upper()
    conn.execute(
        outbox_events.insert().values(
            outbox_id=outbox_id,
            tenant_id=tenant_id,
            aggregate_type=aggregate_type,
            aggregate_id=aggregate_id,
            topic=topic,
            payload_json=payload,
            created_at=created_at,
            published_at=None,
            status="pending",
        )
    )
    return outbox_id


class StorageRepository:
    """Write repository for ``gft_ingest_role`` requiring a verified ingest execution context."""

    def __init__(
        self,
        engine: Engine,
        authority: TenantContextAuthority,
        *,
        quarantine_ttl_days: int = 30,
    ) -> None:
        self._engine = engine
        self._authority = authority
        self._quarantine_ttl_days = quarantine_ttl_days

    def _persist_ingestion_result(
        self,
        res: IngestionResult,
        *,
        tenant_id: str,
        recorded_at: datetime,
        _fail_before_outbox: bool = False,
    ) -> StoreOutcome:
        if res.status == "quarantined":
            assert res.quarantine is not None
            q = res.quarantine
            with self._engine.begin() as conn:
                _activate_tenant_rls(conn, tenant_id)
                conn.execute(
                    ingestion_quarantine.insert().values(
                        quarantine_id=q.quarantine_id,
                        tenant_id=q.tenant_id,
                        authenticated_source=q.authenticated_source,
                        received_at=q.received_at,
                        event_id_hint=q.event_id_hint,
                        reason_code=q.reason_code,
                        error_summary=q.error_summary,
                        disposition=q.disposition,
                        expires_at=q.received_at + timedelta(days=self._quarantine_ttl_days),
                    )
                )
                outbox_id = _write_outbox(
                    conn,
                    tenant_id=q.tenant_id,
                    aggregate_type="quarantine",
                    aggregate_id=q.quarantine_id,
                    topic="ingestion.quarantined",
                    payload={
                        "quarantine_id": q.quarantine_id,
                        "source": q.authenticated_source,
                        "reason_code": q.reason_code,
                    },
                    created_at=recorded_at,
                )
                _upsert_source_counters(
                    conn,
                    tenant_id=q.tenant_id,
                    source=q.authenticated_source,
                    recorded_at=recorded_at,
                    quarantined_delta=1,
                )
            return StoreOutcome(
                status="quarantined",
                tenant_id=q.tenant_id,
                source=q.authenticated_source,
                event_id=q.event_id_hint,
                quarantine_id=q.quarantine_id,
                outbox_id=outbox_id,
                reason_code=q.reason_code,
            )

        assert res.record is not None
        record = res.record
        digest = canonical_payload_sha256(record)
        location_expr: Any = None
        if (
            isinstance(record, ObservationRecord)
            and record.longitude is not None
            and record.latitude is not None
        ):
            location_expr = sa.cast(
                func.ST_SetSRID(func.ST_MakePoint(record.longitude, record.latitude), 4326),
                observable_events.c.location_geog.type,
            )

        with self._engine.begin() as conn:
            _activate_tenant_rls(conn, tenant_id)
            ins = (
                pg_insert(observable_events)
                .values(
                    tenant_id=record.tenant_id,
                    source=record.source,
                    event_id=record.event_id,
                    event_type=record.event_type,
                    schema_version=record.schema_version,
                    occurred_at=record.occurred_at,
                    received_at=record.received_at,
                    available_at=record.available_at,
                    trace_id=record.trace_id,
                    subject_ref=record.subject_ref,
                    session_ref=getattr(record, "session_ref", None),
                    intent_ref=getattr(record, "intent_ref", None),
                    payload_sha256=digest,
                    payload_json=record.model_dump(mode="json"),
                    location_geog=location_expr,
                    retention_until=None,
                )
                .on_conflict_do_nothing(index_elements=["tenant_id", "source", "event_id"])
                .returning(observable_events.c.id)
            )
            inserted_id = conn.execute(ins).scalar_one_or_none()

            if inserted_id is not None:
                if _fail_before_outbox:
                    raise RuntimeError("Simulated mid-transaction failure for atomicity verification")
                outbox_id = _write_outbox(
                    conn,
                    tenant_id=record.tenant_id,
                    aggregate_type="observable_event",
                    aggregate_id=record.event_id,
                    topic="event.accepted",
                    payload={
                        "tenant_id": record.tenant_id,
                        "source": record.source,
                        "event_id": record.event_id,
                        "event_type": record.event_type,
                        "payload_sha256": digest,
                    },
                    created_at=recorded_at,
                )
                _upsert_source_counters(
                    conn,
                    tenant_id=record.tenant_id,
                    source=record.source,
                    recorded_at=recorded_at,
                    latest_occurred_at=record.occurred_at,
                    latest_received_at=record.received_at,
                    accepted_delta=1,
                )
                return StoreOutcome(
                    status="accepted",
                    tenant_id=record.tenant_id,
                    source=record.source,
                    event_id=record.event_id,
                    event_row_id=int(inserted_id),
                    payload_sha256=digest,
                    outbox_id=outbox_id,
                )

            existing = conn.execute(
                select(observable_events.c.id, observable_events.c.payload_sha256).where(
                    observable_events.c.tenant_id == record.tenant_id,
                    observable_events.c.source == record.source,
                    observable_events.c.event_id == record.event_id,
                )
            ).one()

            if existing.payload_sha256 == digest:
                _upsert_source_counters(
                    conn,
                    tenant_id=record.tenant_id,
                    source=record.source,
                    recorded_at=recorded_at,
                    duplicate_delta=1,
                )
                return StoreOutcome(
                    status="duplicate",
                    tenant_id=record.tenant_id,
                    source=record.source,
                    event_id=record.event_id,
                    event_row_id=int(existing.id),
                    payload_sha256=digest,
                )

            # Deduplicate identical repeated conflicting-duplicate variants while preserving counts.
            candidate_finding_id = "QF-" + uuid.uuid4().hex[:12].upper()
            conflict_stmt = (
                pg_insert(quality_findings)
                .values(
                    finding_id=candidate_finding_id,
                    tenant_id=record.tenant_id,
                    source=record.source,
                    event_id=record.event_id,
                    finding_type="CONFLICTING_DUPLICATE",
                    existing_payload_sha256=existing.payload_sha256,
                    conflicting_payload_sha256=digest,
                    detected_at=recorded_at,
                    last_seen_at=recorded_at,
                    occurrence_count=1,
                    status="open",
                )
                .on_conflict_do_update(
                    index_elements=[
                        "tenant_id",
                        "source",
                        "event_id",
                        "conflicting_payload_sha256",
                    ],
                    set_={
                        "occurrence_count": quality_findings.c.occurrence_count + 1,
                        "last_seen_at": func.greatest(quality_findings.c.last_seen_at, recorded_at),
                    },
                )
                .returning(quality_findings.c.finding_id, quality_findings.c.occurrence_count)
            )
            finding_row = conn.execute(conflict_stmt).one()
            finding_id = str(finding_row.finding_id)
            occurrences = int(finding_row.occurrence_count)

            if occurrences == 1:
                outbox_id = _write_outbox(
                    conn,
                    tenant_id=record.tenant_id,
                    aggregate_type="quality_finding",
                    aggregate_id=finding_id,
                    topic="quality.conflict_detected",
                    payload={
                        "finding_id": finding_id,
                        "source": record.source,
                        "event_id": record.event_id,
                        "existing_payload_sha256": existing.payload_sha256,
                        "conflicting_payload_sha256": digest,
                    },
                    created_at=recorded_at,
                )
                _upsert_source_counters(
                    conn,
                    tenant_id=record.tenant_id,
                    source=record.source,
                    recorded_at=recorded_at,
                    conflict_delta=1,
                )
                return StoreOutcome(
                    status="conflict",
                    tenant_id=record.tenant_id,
                    source=record.source,
                    event_id=record.event_id,
                    event_row_id=int(existing.id),
                    payload_sha256=digest,
                    finding_id=finding_id,
                    conflict_occurrences=1,
                    is_repeat_conflict=False,
                    outbox_id=outbox_id,
                    reason_code="CONFLICTING_DUPLICATE",
                )

            _upsert_source_counters(
                conn,
                tenant_id=record.tenant_id,
                source=record.source,
                recorded_at=recorded_at,
                conflict_repeat_delta=1,
            )
            return StoreOutcome(
                status="conflict_duplicate",
                tenant_id=record.tenant_id,
                source=record.source,
                event_id=record.event_id,
                event_row_id=int(existing.id),
                payload_sha256=digest,
                finding_id=finding_id,
                conflict_occurrences=occurrences,
                is_repeat_conflict=True,
                outbox_id=None,
                reason_code="CONFLICTING_DUPLICATE",
            )

    def ingest_and_store(
        self,
        raw_payload: Any,
        context: IngestionContext,
        exec_ctx: TenantExecutionContext,
        *,
        _fail_before_outbox: bool = False,
    ) -> StoreOutcome:
        """Validate live payload with gateway-authoritative timestamps and store atomically."""
        verified = self._authority.verify(exec_ctx, expected_role="ingest")
        if context.tenant_id != verified.tenant_id:
            raise CrossTenantContextError(
                "IngestionContext tenant_id disagrees with verified TenantExecutionContext"
            )
        res = ingest_record(raw_payload, context)
        return self._persist_ingestion_result(
            res,
            tenant_id=verified.tenant_id,
            recorded_at=context.received_at,
            _fail_before_outbox=_fail_before_outbox,
        )

    def replay_and_store(
        self,
        raw_payload: Any,
        replay_context: HistoricalReplayContext,
        exec_ctx: TenantExecutionContext,
    ) -> StoreOutcome:
        """Validate trusted historical replay record and store atomically."""
        verified = self._authority.verify(exec_ctx, expected_role="ingest")
        if replay_context.tenant_id != verified.tenant_id:
            raise CrossTenantContextError(
                "HistoricalReplayContext tenant_id disagrees with verified TenantExecutionContext"
            )
        res = ingest_historical_replay(raw_payload, replay_context)
        return self._persist_ingestion_result(
            res,
            tenant_id=verified.tenant_id,
            recorded_at=replay_context.replayed_at,
        )

    def confirm_source_completeness(
        self,
        exec_ctx: TenantExecutionContext,
        *,
        source: str,
        complete_through_at: datetime,
        manifest_ref: str,
        confirmed_at: datetime,
    ) -> str:
        """Atomically advance source completeness (DB-enforced monotonic) and append history.

        ``confirmed_at`` is the source/producer confirmation timestamp while ``available_at`` is
        stamped unconditionally from the server's trusted execution clock so late-arriving
        confirmations cannot retrospectively alter earlier ``as_of`` investigations.
        """
        verified = self._authority.verify(exec_ctx, expected_role="ingest")
        auth_now = self._authority.current_time()
        ct_utc = _require_utc(complete_through_at, "complete_through_at")
        conf_utc = _require_utc(confirmed_at, "confirmed_at")
        if ct_utc > conf_utc:
            raise ValueError("complete_through_at cannot exceed confirmed_at")
        if conf_utc > auth_now:
            raise ValueError("confirmed_at cannot exceed trusted current execution clock")
        if not manifest_ref.strip():
            raise ValueError("manifest_ref is required to confirm completeness")

        confirmation_id = "SCW-" + uuid.uuid4().hex[:12].upper()
        try:
            with self._engine.begin() as conn:
                _activate_tenant_rls(conn, verified.tenant_id)
                stmt = pg_insert(source_watermarks).values(
                    tenant_id=verified.tenant_id,
                    source=source,
                    complete_through_at=ct_utc,
                    completeness_status="confirmed",
                    completeness_manifest_ref=manifest_ref,
                    completeness_confirmed_at=conf_utc,
                    completeness_available_at=auth_now,
                    accepted_count=0,
                    duplicate_count=0,
                    conflict_count=0,
                    conflict_repeat_count=0,
                    quarantined_count=0,
                    quarantined_purged_count=0,
                    updated_at=auth_now,
                )
                stmt = stmt.on_conflict_do_update(
                    index_elements=["tenant_id", "source"],
                    set_={
                        "complete_through_at": ct_utc,
                        "completeness_status": "confirmed",
                        "completeness_manifest_ref": manifest_ref,
                        "completeness_confirmed_at": conf_utc,
                        "completeness_available_at": auth_now,
                        "updated_at": auth_now,
                    },
                )
                conn.execute(stmt)
                conn.execute(
                    source_completeness_history.insert().values(
                        confirmation_id=confirmation_id,
                        tenant_id=verified.tenant_id,
                        source=source,
                        complete_through_at=ct_utc,
                        completeness_status="confirmed",
                        manifest_ref=manifest_ref,
                        confirmed_at=conf_utc,
                        available_at=auth_now,
                        recorded_by_principal=verified.principal_id,
                        recorded_context_id=verified.context_id,
                    )
                )
                _write_outbox(
                    conn,
                    tenant_id=verified.tenant_id,
                    aggregate_type="source_watermark",
                    aggregate_id=source,
                    topic="watermark.completeness_confirmed",
                    payload={
                        "confirmation_id": confirmation_id,
                        "source": source,
                        "complete_through_at": ct_utc.isoformat(),
                        "confirmed_at": conf_utc.isoformat(),
                        "available_at": auth_now.isoformat(),
                        "manifest_ref": manifest_ref,
                    },
                    created_at=auth_now,
                )
        except IntegrityError as exc:
            orig_msg = str(getattr(exc, "orig", exc))
            if "cannot regress backward" in orig_msg:
                raise ValueError(orig_msg.splitlines()[0]) from exc
            raise
        return confirmation_id

    def record_source_completeness_status(
        self,
        exec_ctx: TenantExecutionContext,
        *,
        source: str,
        status: Literal["unknown", "stale"],
        observed_at: datetime | None = None,
        manifest_ref: str | None = None,
    ) -> str:
        """Record an explicit 'unknown' or 'stale' status preserving prior watermarks.

        ``observed_at`` records when the status condition was observed (defaulting to the trusted
        execution clock), while platform ``available_at`` is always stamped unconditionally from
        the trusted current execution clock so late-arriving status changes never alter earlier
        ``as_of`` investigations.
        """
        if status not in ("unknown", "stale"):
            raise ValueError("status must be 'unknown' or 'stale'")
        verified = self._authority.verify(exec_ctx, expected_role="ingest")
        auth_now = self._authority.current_time()
        obs_utc = auth_now if observed_at is None else _require_utc(observed_at, "observed_at")
        if obs_utc > auth_now:
            raise ValueError("observed_at cannot exceed trusted current execution clock")

        confirmation_id = "SCW-" + uuid.uuid4().hex[:12].upper()
        try:
            with self._engine.begin() as conn:
                _activate_tenant_rls(conn, verified.tenant_id)
                stmt = (
                    pg_insert(source_watermarks)
                    .values(
                        tenant_id=verified.tenant_id,
                        source=source,
                        complete_through_at=None,
                        completeness_status=status,
                        completeness_manifest_ref=manifest_ref,
                        completeness_confirmed_at=obs_utc,
                        completeness_available_at=auth_now,
                        accepted_count=0,
                        duplicate_count=0,
                        conflict_count=0,
                        conflict_repeat_count=0,
                        quarantined_count=0,
                        quarantined_purged_count=0,
                        updated_at=auth_now,
                    )
                    .on_conflict_do_update(
                        index_elements=["tenant_id", "source"],
                        set_={
                            "completeness_status": status,
                            "completeness_manifest_ref": (
                                manifest_ref
                                if manifest_ref is not None
                                else source_watermarks.c.completeness_manifest_ref
                            ),
                            "completeness_confirmed_at": obs_utc,
                            "completeness_available_at": auth_now,
                            "updated_at": auth_now,
                        },
                    )
                    .returning(
                        source_watermarks.c.complete_through_at,
                        source_watermarks.c.completeness_manifest_ref,
                    )
                )
                row = conn.execute(stmt).one()
                conn.execute(
                    source_completeness_history.insert().values(
                        confirmation_id=confirmation_id,
                        tenant_id=verified.tenant_id,
                        source=source,
                        complete_through_at=row.complete_through_at,
                        completeness_status=status,
                        manifest_ref=row.completeness_manifest_ref,
                        confirmed_at=obs_utc,
                        available_at=auth_now,
                        recorded_by_principal=verified.principal_id,
                        recorded_context_id=verified.context_id,
                    )
                )
                _write_outbox(
                    conn,
                    tenant_id=verified.tenant_id,
                    aggregate_type="source_watermark",
                    aggregate_id=source,
                    topic="watermark.completeness_status_changed",
                    payload={
                        "confirmation_id": confirmation_id,
                        "source": source,
                        "completeness_status": status,
                        "observed_at": obs_utc.isoformat(),
                        "available_at": auth_now.isoformat(),
                    },
                    created_at=auth_now,
                )
        except IntegrityError as exc:
            orig_msg = str(getattr(exc, "orig", exc))
            if "cannot regress backward" in orig_msg:
                raise ValueError(orig_msg.splitlines()[0]) from exc
            if "through_le_confirmed" in orig_msg:
                raise ValueError(
                    "observed_at cannot precede already-confirmed complete_through_at"
                ) from exc
            raise
        return confirmation_id

    def mark_outbox_published(
        self,
        exec_ctx: TenantExecutionContext,
        outbox_id: str,
        *,
        published_at: datetime | None = None,
    ) -> bool:
        """Mark a pending outbox row published within the verified tenant execution scope."""
        verified = self._authority.verify(exec_ctx, expected_role="ingest")
        ts = (
            self._authority.current_time()
            if published_at is None
            else _require_utc(published_at, "published_at")
        )
        with self._engine.begin() as conn:
            _activate_tenant_rls(conn, verified.tenant_id)
            res = conn.execute(
                outbox_events.update()
                .where(
                    outbox_events.c.tenant_id == verified.tenant_id,
                    outbox_events.c.outbox_id == outbox_id,
                    outbox_events.c.status == "pending",
                )
                .values(status="published", published_at=ts)
            )
            return res.rowcount == 1

    def purge_expired_quarantine(
        self,
        exec_ctx: TenantExecutionContext,
        *,
        cutoff_at: datetime | None = None,
        reason: PurgeReasonCode = "TTL_EXPIRED",
    ) -> int:
        """Atomically purge expired quarantine rows with verified context authority and safe cutoff.

        Audit identity (role scope, principal ID, context ID and purge timestamp) is derived
        strictly from the verified execution context and trusted server clock. A caller-supplied
        ``cutoff_at`` may only be equal to or earlier than the trusted current clock, preventing
        premature retention deletion.
        """
        verified = self._authority.verify(exec_ctx, expected_role="ingest")
        auth_now = self._authority.current_time()
        if reason not in ALLOWED_PURGE_REASONS:
            raise ValueError(f"Unsupported quarantine purge reason code: {reason!r}")
        effective_cutoff = (
            auth_now if cutoff_at is None else _require_utc(cutoff_at, "cutoff_at")
        )
        if effective_cutoff > auth_now:
            raise ValueError(
                "Retention purge cutoff_at cannot exceed trusted current execution clock"
            )

        with self._engine.begin() as conn:
            _activate_tenant_rls(conn, verified.tenant_id)
            deleted_sources = conn.execute(
                ingestion_quarantine.delete()
                .where(
                    ingestion_quarantine.c.tenant_id == verified.tenant_id,
                    ingestion_quarantine.c.expires_at <= effective_cutoff,
                )
                .returning(ingestion_quarantine.c.authenticated_source)
            ).scalars().all()
            if not deleted_sources:
                return 0

            counts_by_source = Counter(str(s) for s in deleted_sources)
            for src, count in sorted(counts_by_source.items()):
                purge_id = "QPG-" + uuid.uuid4().hex[:12].upper()
                conn.execute(
                    quarantine_purge_audit.insert().values(
                        purge_id=purge_id,
                        tenant_id=verified.tenant_id,
                        source=src,
                        purged_count=count,
                        cutoff_at=effective_cutoff,
                        purged_at=auth_now,
                        authorized_by_role=verified.role_scope,
                        authorized_principal=verified.principal_id,
                        context_id=verified.context_id,
                        reason=reason,
                    )
                )
                _upsert_source_counters(
                    conn,
                    tenant_id=verified.tenant_id,
                    source=src,
                    recorded_at=auth_now,
                    quarantined_purged_delta=count,
                )
                _write_outbox(
                    conn,
                    tenant_id=verified.tenant_id,
                    aggregate_type="quarantine_purge",
                    aggregate_id=purge_id,
                    topic="quarantine.purged",
                    payload={
                        "purge_id": purge_id,
                        "source": src,
                        "purged_count": count,
                        "authorized_by_role": verified.role_scope,
                        "authorized_principal": verified.principal_id,
                        "context_id": verified.context_id,
                        "reason": reason,
                    },
                    created_at=auth_now,
                )
            return len(deleted_sources)


class ReaderRepository:
    """Read-only tenant-scoped repository for ``gft_reader_role`` with sealed context verification."""

    def __init__(self, engine: Engine, authority: TenantContextAuthority) -> None:
        self._engine = engine
        self._authority = authority

    def get_event(
        self,
        exec_ctx: TenantExecutionContext,
        source: str,
        event_id: str,
    ) -> dict[str, Any] | None:
        verified = self._authority.verify(exec_ctx, expected_role="reader")
        with self._engine.begin() as conn:
            _activate_tenant_rls(conn, verified.tenant_id)
            row = conn.execute(
                select(observable_events).where(
                    observable_events.c.tenant_id == verified.tenant_id,
                    observable_events.c.source == source,
                    observable_events.c.event_id == event_id,
                )
            ).mappings().one_or_none()
            return dict(row) if row is not None else None

    def list_events(
        self,
        exec_ctx: TenantExecutionContext,
        *,
        subject_ref: str | None = None,
        trace_id: str | None = None,
        intent_ref: str | None = None,
        source: str | None = None,
        cutoff_at: datetime | None = None,
    ) -> list[dict[str, Any]]:
        verified = self._authority.verify(exec_ctx, expected_role="reader")
        cutoff_utc = _require_utc(cutoff_at, "cutoff_at") if cutoff_at is not None else None
        with self._engine.begin() as conn:
            _activate_tenant_rls(conn, verified.tenant_id)
            stmt = select(observable_events).where(
                observable_events.c.tenant_id == verified.tenant_id
            )
            if subject_ref is not None:
                stmt = stmt.where(observable_events.c.subject_ref == subject_ref)
            if trace_id is not None:
                stmt = stmt.where(observable_events.c.trace_id == trace_id)
            if intent_ref is not None:
                stmt = stmt.where(observable_events.c.intent_ref == intent_ref)
            if source is not None:
                stmt = stmt.where(observable_events.c.source == source)
            if cutoff_utc is not None:
                stmt = stmt.where(
                    observable_events.c.occurred_at <= cutoff_utc,
                    observable_events.c.available_at <= cutoff_utc,
                )
            stmt = stmt.order_by(
                observable_events.c.occurred_at.asc(),
                observable_events.c.available_at.asc(),
                observable_events.c.event_id.asc(),
            )
            return [dict(r) for r in conn.execute(stmt).mappings().all()]

    def list_quality_findings(
        self,
        exec_ctx: TenantExecutionContext,
        *,
        event_ids: Sequence[str] | None = None,
        cutoff_at: datetime | None = None,
    ) -> list[dict[str, Any]]:
        verified = self._authority.verify(exec_ctx, expected_role="reader")
        cutoff_utc = _require_utc(cutoff_at, "cutoff_at") if cutoff_at is not None else None
        if event_ids is not None and len(event_ids) == 0:
            return []
        with self._engine.begin() as conn:
            _activate_tenant_rls(conn, verified.tenant_id)
            stmt = select(quality_findings).where(
                quality_findings.c.tenant_id == verified.tenant_id
            )
            if event_ids is not None:
                stmt = stmt.where(quality_findings.c.event_id.in_(tuple(event_ids)))
            if cutoff_utc is not None:
                stmt = stmt.where(quality_findings.c.detected_at <= cutoff_utc)
            stmt = stmt.order_by(quality_findings.c.detected_at.asc(), quality_findings.c.id.asc())
            return [dict(r) for r in conn.execute(stmt).mappings().all()]

    def list_quality_finding_aliases(
        self,
        exec_ctx: TenantExecutionContext,
        *,
        canonical_finding_id: str | None = None,
        cutoff_at: datetime | None = None,
        consolidated_as_of: datetime | None = None,
    ) -> list[dict[str, Any]]:
        """List historical consolidated finding aliases within verified tenant and temporal scope.

        ``cutoff_at`` filters strictly on ``original_detected_at <= cutoff_at`` so future
        pre-consolidation findings never leak into earlier historical case investigations.
        ``consolidated_as_of`` optionally filters on ``consolidated_at <= consolidated_as_of``
        to distinguish original detection time from migration consolidation time.
        """
        verified = self._authority.verify(exec_ctx, expected_role="reader")
        cutoff_utc = _require_utc(cutoff_at, "cutoff_at") if cutoff_at is not None else None
        consolidated_utc = (
            _require_utc(consolidated_as_of, "consolidated_as_of")
            if consolidated_as_of is not None
            else None
        )
        with self._engine.begin() as conn:
            _activate_tenant_rls(conn, verified.tenant_id)
            stmt = select(quality_finding_aliases).where(
                quality_finding_aliases.c.tenant_id == verified.tenant_id
            )
            if canonical_finding_id is not None:
                stmt = stmt.where(
                    quality_finding_aliases.c.canonical_finding_id == canonical_finding_id
                )
            if cutoff_utc is not None:
                stmt = stmt.where(quality_finding_aliases.c.original_detected_at <= cutoff_utc)
            if consolidated_utc is not None:
                stmt = stmt.where(quality_finding_aliases.c.consolidated_at <= consolidated_utc)
            stmt = stmt.order_by(
                quality_finding_aliases.c.original_detected_at.asc(),
                quality_finding_aliases.c.id.asc(),
            )
            return [dict(r) for r in conn.execute(stmt).mappings().all()]

    def resolve_quality_finding(
        self,
        exec_ctx: TenantExecutionContext,
        finding_id: str,
    ) -> dict[str, Any] | None:
        """Resolve either a canonical finding ID or a consolidated historical finding alias."""
        verified = self._authority.verify(exec_ctx, expected_role="reader")
        with self._engine.begin() as conn:
            _activate_tenant_rls(conn, verified.tenant_id)
            direct = conn.execute(
                select(quality_findings).where(
                    quality_findings.c.tenant_id == verified.tenant_id,
                    quality_findings.c.finding_id == finding_id,
                )
            ).mappings().one_or_none()
            alias_row = None
            if direct is None:
                alias_row = conn.execute(
                    select(quality_finding_aliases).where(
                        quality_finding_aliases.c.tenant_id == verified.tenant_id,
                        quality_finding_aliases.c.historical_finding_id == finding_id,
                    )
                ).mappings().one_or_none()
                if alias_row is None:
                    return None
                direct = conn.execute(
                    select(quality_findings).where(
                        quality_findings.c.tenant_id == verified.tenant_id,
                        quality_findings.c.finding_id == alias_row["canonical_finding_id"],
                    )
                ).mappings().one()

            canonical_id = str(direct["finding_id"])
            hist_ids = [
                str(r)
                for r in conn.execute(
                    select(quality_finding_aliases.c.historical_finding_id)
                    .where(
                        quality_finding_aliases.c.tenant_id == verified.tenant_id,
                        quality_finding_aliases.c.canonical_finding_id == canonical_id,
                    )
                    .order_by(
                        quality_finding_aliases.c.original_detected_at.asc(),
                        quality_finding_aliases.c.id.asc(),
                    )
                ).scalars().all()
            ]
            result = dict(direct)
            result["queried_finding_id"] = finding_id
            result["canonical_finding_id"] = canonical_id
            result["resolved_via_alias"] = alias_row is not None
            result["historical_finding_ids"] = hist_ids
            if alias_row is not None:
                result["alias_original_detected_at"] = alias_row["original_detected_at"]
                result["alias_original_status"] = alias_row["original_status"]
                result["alias_consolidated_at"] = alias_row["consolidated_at"]
                result["alias_consolidation_migration"] = alias_row["consolidation_migration"]
            return result

    def list_outbox_events(
        self,
        exec_ctx: TenantExecutionContext,
        *,
        status: str | None = None,
    ) -> list[dict[str, Any]]:
        verified = self._authority.verify(exec_ctx, expected_role="reader")
        with self._engine.begin() as conn:
            _activate_tenant_rls(conn, verified.tenant_id)
            stmt = select(outbox_events).where(outbox_events.c.tenant_id == verified.tenant_id)
            if status is not None:
                stmt = stmt.where(outbox_events.c.status == status)
            stmt = stmt.order_by(outbox_events.c.created_at.asc(), outbox_events.c.id.asc())
            return [dict(r) for r in conn.execute(stmt).mappings().all()]

    def list_quarantine(
        self,
        exec_ctx: TenantExecutionContext,
    ) -> list[dict[str, Any]]:
        verified = self._authority.verify(exec_ctx, expected_role="reader")
        with self._engine.begin() as conn:
            _activate_tenant_rls(conn, verified.tenant_id)
            stmt = (
                select(ingestion_quarantine)
                .where(ingestion_quarantine.c.tenant_id == verified.tenant_id)
                .order_by(ingestion_quarantine.c.received_at.asc())
            )
            return [dict(r) for r in conn.execute(stmt).mappings().all()]

    def list_quarantine_purge_audit(
        self,
        exec_ctx: TenantExecutionContext,
    ) -> list[dict[str, Any]]:
        verified = self._authority.verify(exec_ctx, expected_role="reader")
        with self._engine.begin() as conn:
            _activate_tenant_rls(conn, verified.tenant_id)
            stmt = (
                select(quarantine_purge_audit)
                .where(quarantine_purge_audit.c.tenant_id == verified.tenant_id)
                .order_by(quarantine_purge_audit.c.purged_at.asc(), quarantine_purge_audit.c.id.asc())
            )
            return [dict(r) for r in conn.execute(stmt).mappings().all()]

    def list_source_completeness_history(
        self,
        exec_ctx: TenantExecutionContext,
        source: str,
        *,
        as_of: datetime | None = None,
    ) -> list[dict[str, Any]]:
        """List append-only completeness history confirmed AND available by ``as_of``."""
        verified = self._authority.verify(exec_ctx, expected_role="reader")
        as_of_utc = _require_utc(as_of, "as_of") if as_of is not None else None
        with self._engine.begin() as conn:
            _activate_tenant_rls(conn, verified.tenant_id)
            stmt = select(source_completeness_history).where(
                source_completeness_history.c.tenant_id == verified.tenant_id,
                source_completeness_history.c.source == source,
            )
            if as_of_utc is not None:
                stmt = stmt.where(
                    source_completeness_history.c.confirmed_at <= as_of_utc,
                    source_completeness_history.c.available_at <= as_of_utc,
                )
            stmt = stmt.order_by(
                source_completeness_history.c.available_at.asc(),
                source_completeness_history.c.confirmed_at.asc(),
                source_completeness_history.c.id.asc(),
            )
            return [dict(r) for r in conn.execute(stmt).mappings().all()]

    def get_source_completeness_as_of(
        self,
        exec_ctx: TenantExecutionContext,
        source: str,
        *,
        as_of: datetime | None = None,
        freshness_budget: timedelta | None = None,
    ) -> SourceCompletenessSnapshot:
        """Resolve authoritative completeness strictly from history known by the platform at ``as_of``.

        Requires both ``confirmed_at <= as_of`` AND ``available_at <= as_of`` so late-arriving
        confirmations or delayed status changes can never retrospectively alter earlier cutoffs.
        """
        verified = self._authority.verify(exec_ctx, expected_role="reader")
        effective_as_of = (
            self._authority.current_time() if as_of is None else _require_utc(as_of, "as_of")
        )
        if freshness_budget is not None and freshness_budget < timedelta(0):
            raise ValueError("freshness_budget cannot be negative")

        with self._engine.begin() as conn:
            _activate_tenant_rls(conn, verified.tenant_id)
            row = conn.execute(
                select(source_completeness_history)
                .where(
                    source_completeness_history.c.tenant_id == verified.tenant_id,
                    source_completeness_history.c.source == source,
                    source_completeness_history.c.confirmed_at <= effective_as_of,
                    source_completeness_history.c.available_at <= effective_as_of,
                )
                .order_by(
                    source_completeness_history.c.available_at.desc(),
                    source_completeness_history.c.confirmed_at.desc(),
                    source_completeness_history.c.id.desc(),
                )
                .limit(1)
            ).mappings().one_or_none()

        if row is None:
            return SourceCompletenessSnapshot(
                tenant_id=verified.tenant_id,
                source=source,
                as_of=effective_as_of,
                completeness_status="unknown",
                complete_through_at=None,
                confirmed_at=None,
                available_at=None,
                manifest_ref=None,
                is_stale_for_budget=False,
            )

        status_raw = str(row["completeness_status"])
        ct = row["complete_through_at"]
        stale_by_budget = (
            freshness_budget is not None
            and ct is not None
            and (effective_as_of - ct) > freshness_budget
        )
        effective_status: Literal["unknown", "confirmed", "stale"]
        if status_raw == "confirmed" and stale_by_budget:
            effective_status = "stale"
        elif status_raw in ("unknown", "confirmed", "stale"):
            effective_status = status_raw  # type: ignore[assignment]
        else:
            effective_status = "unknown"

        return SourceCompletenessSnapshot(
            tenant_id=verified.tenant_id,
            source=source,
            as_of=effective_as_of,
            completeness_status=effective_status,
            complete_through_at=ct,
            confirmed_at=row["confirmed_at"],
            available_at=row["available_at"],
            manifest_ref=row["manifest_ref"],
            is_stale_for_budget=stale_by_budget,
        )

    def get_reconciliation(
        self,
        exec_ctx: TenantExecutionContext,
        source: str,
        *,
        as_of: datetime | None = None,
    ) -> ReconciliationReport:
        """Reconcile current storage accounting with current or historical ``as_of`` completeness.

        All delivery, conflict, quarantine, and outbox counters reflect current persisted state at
        ``reconciled_at`` (``counts_scope == "current"``). When ``as_of`` is supplied,
        ``completeness_scope == "historical_as_of"`` and completeness fields are resolved strictly
        from ``source_completeness_history`` where ``confirmed_at <= as_of`` AND
        ``available_at <= as_of``.
        """
        verified = self._authority.verify(exec_ctx, expected_role="reader")
        reconciled_at = self._authority.current_time()
        completeness_scope: Literal["current", "historical_as_of"] = (
            "historical_as_of" if as_of is not None else "current"
        )
        completeness_as_of = (
            _require_utc(as_of, "as_of") if as_of is not None else reconciled_at
        )
        tid = verified.tenant_id

        with self._engine.begin() as conn:
            _activate_tenant_rls(conn, tid)
            wm = conn.execute(
                select(source_watermarks).where(
                    source_watermarks.c.tenant_id == tid,
                    source_watermarks.c.source == source,
                )
            ).mappings().one_or_none()
            live_events = int(
                conn.execute(
                    select(func.count())
                    .select_from(observable_events)
                    .where(
                        observable_events.c.tenant_id == tid,
                        observable_events.c.source == source,
                    )
                ).scalar_one()
            )
            live_conflicts = int(
                conn.execute(
                    select(func.count())
                    .select_from(quality_findings)
                    .where(
                        quality_findings.c.tenant_id == tid,
                        quality_findings.c.source == source,
                    )
                ).scalar_one()
            )
            live_conflict_occ = int(
                conn.execute(
                    select(func.coalesce(func.sum(quality_findings.c.occurrence_count), 0))
                    .where(
                        quality_findings.c.tenant_id == tid,
                        quality_findings.c.source == source,
                    )
                ).scalar_one()
            )
            active_quarantined = int(
                conn.execute(
                    select(func.count())
                    .select_from(ingestion_quarantine)
                    .where(
                        ingestion_quarantine.c.tenant_id == tid,
                        ingestion_quarantine.c.authenticated_source == source,
                    )
                ).scalar_one()
            )
            expired_unpurged = int(
                conn.execute(
                    select(func.count())
                    .select_from(ingestion_quarantine)
                    .where(
                        ingestion_quarantine.c.tenant_id == tid,
                        ingestion_quarantine.c.authenticated_source == source,
                        ingestion_quarantine.c.expires_at <= reconciled_at,
                    )
                ).scalar_one()
            )
            audited_purged = int(
                conn.execute(
                    select(func.coalesce(func.sum(quarantine_purge_audit.c.purged_count), 0))
                    .where(
                        quarantine_purge_audit.c.tenant_id == tid,
                        quarantine_purge_audit.c.source == source,
                    )
                ).scalar_one()
            )
            live_outbox_total = int(
                conn.execute(
                    select(func.count())
                    .select_from(outbox_events)
                    .where(outbox_events.c.tenant_id == tid)
                ).scalar_one()
            )
            if as_of is not None:
                hist_row = conn.execute(
                    select(source_completeness_history)
                    .where(
                        source_completeness_history.c.tenant_id == tid,
                        source_completeness_history.c.source == source,
                        source_completeness_history.c.confirmed_at <= completeness_as_of,
                        source_completeness_history.c.available_at <= completeness_as_of,
                    )
                    .order_by(
                        source_completeness_history.c.available_at.desc(),
                        source_completeness_history.c.confirmed_at.desc(),
                        source_completeness_history.c.id.desc(),
                    )
                    .limit(1)
                ).mappings().one_or_none()
                complete_through = hist_row["complete_through_at"] if hist_row else None
                completeness_status = (
                    str(hist_row["completeness_status"]) if hist_row else "unknown"
                )
                completeness_manifest = hist_row["manifest_ref"] if hist_row else None
                completeness_confirmed = hist_row["confirmed_at"] if hist_row else None
                completeness_available = hist_row["available_at"] if hist_row else None
            else:
                complete_through = wm["complete_through_at"] if wm else None
                completeness_status = str(wm["completeness_status"]) if wm else "unknown"
                completeness_manifest = wm["completeness_manifest_ref"] if wm else None
                completeness_confirmed = wm["completeness_confirmed_at"] if wm else None
                completeness_available = wm["completeness_available_at"] if wm else None

            return ReconciliationReport(
                tenant_id=tid,
                source=source,
                reconciled_at=reconciled_at,
                counts_scope="current",
                completeness_scope=completeness_scope,
                completeness_as_of=completeness_as_of,
                watermark_accepted=int(wm["accepted_count"]) if wm else 0,
                watermark_duplicate=int(wm["duplicate_count"]) if wm else 0,
                watermark_conflict=int(wm["conflict_count"]) if wm else 0,
                watermark_conflict_repeat=int(wm["conflict_repeat_count"]) if wm else 0,
                cumulative_quarantined=int(wm["quarantined_count"]) if wm else 0,
                purged_quarantined=int(wm["quarantined_purged_count"]) if wm else 0,
                audited_purged_quarantined=audited_purged,
                live_events=live_events,
                live_conflicts=live_conflicts,
                live_conflict_occurrences=live_conflict_occ,
                active_quarantined=active_quarantined,
                expired_unpurged_quarantined=expired_unpurged,
                live_outbox_total=live_outbox_total,
                latest_occurred_at=wm["latest_occurred_at"] if wm else None,
                latest_received_at=wm["latest_received_at"] if wm else None,
                complete_through_at=complete_through,
                completeness_status=completeness_status,
                completeness_manifest_ref=completeness_manifest,
                completeness_confirmed_at=completeness_confirmed,
                completeness_available_at=completeness_available,
            )


class ConfigRepository:
    """Tenant-scoped private configuration repository for ``gft_config_role``."""

    def __init__(self, engine: Engine, authority: TenantContextAuthority) -> None:
        self._engine = engine
        self._authority = authority

    def upsert_setting(
        self,
        exec_ctx: TenantExecutionContext,
        setting_key: str,
        setting_value: dict[str, Any],
    ) -> None:
        verified = self._authority.verify(exec_ctx, expected_role="config")
        auth_now = self._authority.current_time()
        with self._engine.begin() as conn:
            _activate_tenant_rls(conn, verified.tenant_id)
            stmt = pg_insert(runtime_settings).values(
                tenant_id=verified.tenant_id,
                setting_key=setting_key,
                setting_value=setting_value,
                updated_at=auth_now,
            )
            stmt = stmt.on_conflict_do_update(
                index_elements=["tenant_id", "setting_key"],
                set_={"setting_value": setting_value, "updated_at": auth_now},
            )
            conn.execute(stmt)

    def get_setting(
        self,
        exec_ctx: TenantExecutionContext,
        setting_key: str,
    ) -> dict[str, Any] | None:
        verified = self._authority.verify(exec_ctx, expected_role="config")
        with self._engine.begin() as conn:
            _activate_tenant_rls(conn, verified.tenant_id)
            return conn.execute(
                select(runtime_settings.c.setting_value).where(
                    runtime_settings.c.tenant_id == verified.tenant_id,
                    runtime_settings.c.setting_key == setting_key,
                )
            ).scalar_one_or_none()
