"""Zero-new-dependency deterministic discrete-event simulation scheduler.

Implements a bounded, strict-UTC priority-queue discrete-event engine using only
Python standard-library ``heapq``. Events execute in deterministic total order
``(scheduled_at_utc, priority, sequence_no)`` with zero wall-clock dependency.
"""

from __future__ import annotations

import heapq
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from geofintrust.simulation.config import SimulationBudgetExceededError


def _require_utc(ts: datetime, label: str) -> datetime:
    if ts.tzinfo is None or ts.utcoffset() != timedelta(0):
        raise ValueError(f"{label} must be timezone-aware UTC")
    return ts.astimezone(UTC)


@dataclass(frozen=True)
class ScheduledTask:
    """Single queued simulation callback with total deterministic ordering."""

    scheduled_at_utc: datetime
    priority: int
    sequence_no: int
    process_name: str
    callback: Callable[[DiscreteEventScheduler, datetime], Any]


class DiscreteEventScheduler:
    """Bounded deterministic discrete-event scheduler over UTC instants."""

    def __init__(
        self,
        *,
        start_utc: datetime,
        max_tasks: int = 250_000,
    ) -> None:
        self._clock: datetime = _require_utc(start_utc, "start_utc")
        if max_tasks <= 0:
            raise ValueError("max_tasks must be positive")
        self._max_tasks = max_tasks
        self._heap: list[tuple[datetime, int, int, ScheduledTask]] = []
        self._next_seq = 0
        self._executed_count = 0

    @property
    def now_utc(self) -> datetime:
        return self._clock

    @property
    def executed_count(self) -> int:
        return self._executed_count

    @property
    def pending_count(self) -> int:
        return len(self._heap)

    def schedule(
        self,
        *,
        at_utc: datetime,
        process_name: str,
        callback: Callable[[DiscreteEventScheduler, datetime], Any],
        priority: int = 50,
    ) -> int:
        """Queue ``callback`` to execute at ``at_utc`` (strictly UTC, never before current clock)."""
        target = _require_utc(at_utc, "at_utc")
        if target < self._clock:
            raise ValueError(
                f"Cannot schedule task '{process_name}' in the past: "
                f"{target.isoformat()} < {self._clock.isoformat()}"
            )
        if self._next_seq >= self._max_tasks:
            raise SimulationBudgetExceededError(
                f"DiscreteEventScheduler exceeded max_tasks budget ({self._max_tasks})"
            )
        seq = self._next_seq
        self._next_seq += 1
        task = ScheduledTask(
            scheduled_at_utc=target,
            priority=priority,
            sequence_no=seq,
            process_name=process_name,
            callback=callback,
        )
        heapq.heappush(self._heap, (target, priority, seq, task))
        return seq

    def run(self, *, until_utc: datetime | None = None) -> int:
        """Execute all queued tasks in deterministic order up to ``until_utc`` (inclusive)."""
        stop = _require_utc(until_utc, "until_utc") if until_utc is not None else None
        while self._heap:
            next_time = self._heap[0][0]
            if stop is not None and next_time > stop:
                break
            _, _, _, task = heapq.heappop(self._heap)
            self._clock = task.scheduled_at_utc
            self._executed_count += 1
            task.callback(self, self._clock)
        return self._executed_count
