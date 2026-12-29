"""Isolated evaluation-only persistence for simulation truth and delayed outcomes.

SECURITY BOUNDARY: Must ONLY be used with ``gft_eval_role`` and a verified
``eval`` TenantExecutionContext in offline evaluation harnesses. Never import
this module from ingestion, feature extraction, inference, or query services.
"""

from __future__ import annotations

from typing import Any

import sqlalchemy as sa
from sqlalchemy import func, select, text
from sqlalchemy.engine import Engine

from geofintrust.contracts.truth import LaterOutcomeRecord, SimulationTruthRecord
from geofintrust.storage.context import (
    CrossTenantContextError,
    TenantContextAuthority,
    TenantExecutionContext,
)
from geofintrust.storage.models import later_outcomes, simulation_truth


class EvaluationTruthRepository:
    """Role-isolated truth store strictly for ``gft_eval_role``."""

    def __init__(self, engine: Engine, authority: TenantContextAuthority) -> None:
        self._engine = engine
        self._authority = authority

    def insert_simulation_truth(
        self,
        record: SimulationTruthRecord,
        exec_ctx: TenantExecutionContext,
    ) -> None:
        verified = self._authority.verify(exec_ctx, expected_role="eval")
        if record.tenant_id != verified.tenant_id:
            raise CrossTenantContextError("Truth record tenant disagrees with execution context")
        loc = sa.cast(
            func.ST_SetSRID(func.ST_MakePoint(record.true_longitude, record.true_latitude), 4326),
            simulation_truth.c.true_location_geog.type,
        )
        with self._engine.begin() as conn:
            conn.execute(
                text("SELECT set_config('app.current_tenant', :tenant_id, true)"),
                {"tenant_id": verified.tenant_id},
            )
            conn.execute(
                simulation_truth.insert().values(
                    tenant_id=record.tenant_id,
                    truth_id=record.truth_id,
                    subject_ref=record.subject_ref,
                    simulator_clock=record.simulator_clock,
                    seed_id=record.seed_id,
                    scenario_name=record.scenario_name,
                    is_compromised_truth=record.is_compromised_truth,
                    is_fraud_truth=record.is_fraud_truth,
                    true_location_geog=loc,
                    incident_truth_id=record.incident_truth_id,
                )
            )

    def insert_later_outcome(
        self,
        record: LaterOutcomeRecord,
        exec_ctx: TenantExecutionContext,
    ) -> None:
        verified = self._authority.verify(exec_ctx, expected_role="eval")
        if record.tenant_id != verified.tenant_id:
            raise CrossTenantContextError("Later outcome tenant disagrees with execution context")
        with self._engine.begin() as conn:
            conn.execute(
                text("SELECT set_config('app.current_tenant', :tenant_id, true)"),
                {"tenant_id": verified.tenant_id},
            )
            conn.execute(
                later_outcomes.insert().values(
                    tenant_id=record.tenant_id,
                    outcome_id=record.outcome_id,
                    subject_ref=record.subject_ref,
                    intent_ref=record.intent_ref,
                    source=record.source,
                    effective_at=record.effective_at,
                    observed_at=record.observed_at,
                    label=record.label,
                    label_confidence=record.label_confidence,
                    dispute_window_days=record.dispute_window_days,
                )
            )

    def list_simulation_truth(
        self,
        exec_ctx: TenantExecutionContext,
    ) -> list[dict[str, Any]]:
        verified = self._authority.verify(exec_ctx, expected_role="eval")
        with self._engine.begin() as conn:
            conn.execute(
                text("SELECT set_config('app.current_tenant', :tenant_id, true)"),
                {"tenant_id": verified.tenant_id},
            )
            stmt = select(
                simulation_truth.c.tenant_id,
                simulation_truth.c.truth_id,
                simulation_truth.c.subject_ref,
                simulation_truth.c.scenario_name,
                simulation_truth.c.is_compromised_truth,
                simulation_truth.c.is_fraud_truth,
            ).where(simulation_truth.c.tenant_id == verified.tenant_id)
            return [dict(r) for r in conn.execute(stmt).mappings().all()]
