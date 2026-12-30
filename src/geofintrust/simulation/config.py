"""Phase 06 simulation configuration, bounded CPU limits and DST-safe local-to-UTC clock helpers."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import Field, field_validator, model_validator

from geofintrust.contracts.common import (
    ContractModel,
    SourceId,
    TenantId,
)
from geofintrust.simulation.seeds import SimulationSeeds

SIMULATION_CONTRACT_VERSION = "sim-1.0"
DEFAULT_LOCAL_TIMEZONE = "Europe/Berlin"
DEFAULT_START_LOCAL_DATE = date(2026, 11, 2)  # Monday in CET (synthetic Phase 06 baseline week)
DEFAULT_NUM_CUSTOMERS = 100
DEFAULT_NUM_DAYS = 7


class SimulationBudgetExceededError(ValueError):
    """Raised when a simulation configuration or run exceeds explicit CPU/memory limits."""


class SimulationLimits(ContractModel):
    """Explicit bounded resource ceilings for CPU-first synthetic simulation."""

    max_customers: int = Field(default=1_000, ge=1, le=10_000)
    max_days: int = Field(default=90, ge=1, le=366)
    max_events: int = Field(default=250_000, ge=100, le=2_000_000)
    max_scheduled_tasks: int = Field(default=250_000, ge=100, le=2_000_000)
    max_route_cache_entries: int = Field(default=4_096, ge=64, le=65_536)


class SimulationConfig(ContractModel):
    """Validated Phase 06 synthetic population, device and movement configuration."""

    contract_version: Literal["sim-1.0"] = SIMULATION_CONTRACT_VERSION
    config_id: str = Field(
        default="PHASE06-SYNTH-100C-7D-V1",
        min_length=3,
        max_length=64,
        pattern=r"^[A-Z0-9][A-Z0-9._-]*$",
    )
    tenant_id: TenantId = "SIM-BANK-01"
    source_auth: SourceId = "sim-idp"
    source_obs: SourceId = "sim-telemetry"
    issuer: str = Field(default="https://idp.synthetic.geofintrust.invalid", min_length=3, max_length=128)
    local_timezone: str = Field(default=DEFAULT_LOCAL_TIMEZONE, min_length=3, max_length=64)
    start_local_date: date = DEFAULT_START_LOCAL_DATE
    num_days: int = Field(default=DEFAULT_NUM_DAYS, ge=1, le=366)
    num_customers: int = Field(default=DEFAULT_NUM_CUSTOMERS, ge=1, le=10_000)
    seeds: SimulationSeeds = Field(default_factory=SimulationSeeds)
    dataset_version_id: str | None = Field(default=None, min_length=3, max_length=64)
    ensure_required_cohorts: bool = True
    limits: SimulationLimits = Field(default_factory=SimulationLimits)

    @field_validator("local_timezone")
    @classmethod
    def _validate_timezone(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except ZoneInfoNotFoundError as exc:
            raise ValueError(f"Unknown IANA timezone: {value!r}") from exc
        return value

    @model_validator(mode="after")
    def _check_limits_and_cohorts(self) -> SimulationConfig:
        if self.num_customers > self.limits.max_customers:
            raise SimulationBudgetExceededError(
                f"num_customers ({self.num_customers}) exceeds max_customers ({self.limits.max_customers})"
            )
        if self.num_days > self.limits.max_days:
            raise SimulationBudgetExceededError(
                f"num_days ({self.num_days}) exceeds max_days ({self.limits.max_days})"
            )
        if self.ensure_required_cohorts and self.num_customers < 3:
            raise ValueError(
                "ensure_required_cohorts=True requires at least 3 customers "
                "(normal travel, repeat VPN user, low-history customer)"
            )
        return self

    def zoneinfo(self) -> ZoneInfo:
        return ZoneInfo(self.local_timezone)


def local_wall_to_utc(
    local_day: date,
    minute_of_day: int,
    second: int = 0,
    *,
    tz: ZoneInfo,
    fold: int = 0,
) -> tuple[datetime, bool]:
    """Convert a local wall-clock instant to strict timezone-aware UTC safely across DST.

    Handles both DST edge cases deterministically:
    - **Spring-forward gap (nonexistent wall time, e.g. 02:30 CET->CEST):** detected via
      round-trip ``utc -> local`` comparison and shifted forward by the gap duration so the
      resulting UTC instant corresponds to the first valid post-transition local wall time.
      Returns ``(utc_dt, True)`` indicating a DST gap adjustment occurred.
    - **Fall-back overlap (ambiguous wall time, e.g. 02:30 CEST->CET):** resolved
      deterministically using explicit ``fold`` (``0`` = earlier offset, ``1`` = later offset).
    """
    if not (0 <= second < 60):
        raise ValueError(f"second must be in [0, 59], got {second}")
    if fold not in (0, 1):
        raise ValueError(f"fold must be 0 or 1, got {fold}")

    extra_days, rem_minutes = divmod(minute_of_day, 1440)
    target_day = local_day + timedelta(days=extra_days)
    hour, minute = divmod(rem_minutes, 60)

    naive = datetime(target_day.year, target_day.month, target_day.day, hour, minute, second)
    localized = naive.replace(tzinfo=tz, fold=fold)
    utc_dt = localized.astimezone(UTC)

    # Detect nonexistent spring-forward wall times: converting back to local changes wall clock
    roundtrip_local = utc_dt.astimezone(tz)
    if (
        roundtrip_local.year,
        roundtrip_local.month,
        roundtrip_local.day,
        roundtrip_local.hour,
        roundtrip_local.minute,
        roundtrip_local.second,
    ) != (
        naive.year,
        naive.month,
        naive.day,
        naive.hour,
        naive.minute,
        naive.second,
    ):
        # Compute exact transition jump using offset before vs after the gap
        probe_before = (naive - timedelta(hours=2)).replace(tzinfo=tz, fold=0).utcoffset()
        probe_after = (naive + timedelta(hours=2)).replace(tzinfo=tz, fold=1).utcoffset()
        if probe_before is not None and probe_after is not None and probe_after > probe_before:
            gap = probe_after - probe_before
            shifted_naive = naive + gap
            shifted_local = shifted_naive.replace(tzinfo=tz, fold=1)
            return shifted_local.astimezone(UTC), True
        return roundtrip_local.astimezone(UTC), True

    return utc_dt, False
