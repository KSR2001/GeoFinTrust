"""Point-in-time feature consumer boundary enforcing tenant and truth isolation."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime
from typing import Any

from geofintrust.contracts.common import (
    ContractModel,
    TenantId,
    UtcInstant,
    is_visible_at_cutoff,
)
from geofintrust.contracts.events import (
    AuthenticationEvent,
    ObservationRecord,
    TransferIntentEvent,
)

ObservableRecord = AuthenticationEvent | ObservationRecord | TransferIntentEvent

TRUTH_ONLY_FIELDS: frozenset[str] = frozenset(
    {
        "dispute_window_days",
        "generator_flag",
        "ground_truth",
        "incident_truth_id",
        "is_compromised_truth",
        "is_fraud_truth",
        "label",
        "label_confidence",
        "later_outcome",
        "observed_at",
        "scenario_name",
        "seed_id",
        "simulator_clock",
        "true_latitude",
        "true_longitude",
        "truth_id",
    }
)


class TruthLeakageError(PermissionError):
    """Raised when evaluation-only truth or retrospective labels enter a feature boundary."""


class CrossTenantBoundaryError(PermissionError):
    """Raised when a record from another tenant reaches a tenant-scoped consumer."""


class TemporalLeakageError(ValueError):
    """Raised when a future or not-yet-available event is supplied past the decision cutoff."""


class FeatureConsumerBoundary(ContractModel):
    """Strict read boundary for point-in-time feature extraction.

    Guarantees:
    1. Zero evaluation-only truth records or truth fields can be read.
    2. Zero cross-tenant records can cross the boundary.
    3. Only events that occurred AND were available at or before ``decision_at`` pass.
    """

    tenant_id: TenantId
    decision_at: UtcInstant

    def _assert_not_truth(self, item: Any) -> None:
        cls = type(item)
        if getattr(cls, "_evaluation_only", False) or cls.__module__.endswith(".truth"):
            raise TruthLeakageError("Feature consumers are prohibited from reading truth records")
        if isinstance(item, dict):
            forbidden = TRUTH_ONLY_FIELDS.intersection(str(k) for k in item)
            if forbidden:
                raise TruthLeakageError(
                    "Truth-only fields rejected by feature boundary: "
                    + ", ".join(sorted(forbidden))
                )
        if not isinstance(item, (AuthenticationEvent, ObservationRecord, TransferIntentEvent)):
            raise TruthLeakageError(
                "Feature boundary accepts only validated observable v1 event contracts"
            )

    def admit(self, record: Any, *, strict_temporal: bool = True) -> ObservableRecord | None:
        """Validate a single record against truth, tenant and point-in-time boundaries.

        When ``strict_temporal`` is True, future or late-arriving records raise
        ``TemporalLeakageError``. When False, they are filtered out (returning None).
        """
        self._assert_not_truth(record)
        if record.tenant_id != self.tenant_id:
            raise CrossTenantBoundaryError(
                "Cross-tenant record rejected at feature consumer boundary"
            )
        if not is_visible_at_cutoff(record.occurred_at, record.available_at, self.decision_at):
            if strict_temporal:
                raise TemporalLeakageError(
                    "Event is not both occurred and available at or before decision_at"
                )
            return None
        return record

    def filter_visible(
        self,
        records: Iterable[Any],
        *,
        strict_temporal: bool = False,
    ) -> list[ObservableRecord]:
        """Return strictly ordered point-in-time observable records for feature computation."""
        admitted: list[ObservableRecord] = []
        for item in records:
            res = self.admit(item, strict_temporal=strict_temporal)
            if res is not None:
                admitted.append(res)
        admitted.sort(key=lambda r: (r.occurred_at, r.available_at, r.event_id))
        return admitted


def assert_cutoff_timestamp(ts: datetime) -> None:
    """Helper confirming cutoff instants remain timezone-aware UTC."""
    if ts.tzinfo is None or ts.utcoffset() is None or ts.utcoffset().total_seconds() != 0:
        raise ValueError("Cutoff must be timezone-aware UTC")
