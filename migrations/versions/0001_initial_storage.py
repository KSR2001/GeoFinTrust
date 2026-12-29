"""Initial Phase 03 PostgreSQL/PostGIS storage, RLS and scoped role boundaries.

Revision ID: 0001_initial_storage
Revises:
Create Date: 2026-12-29
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from geofintrust.storage.models import GeographyPoint

revision = "0001_initial_storage"
down_revision = None
branch_labels = None
depends_on = None

RLS_TABLES = (
    ("evidence", "observable_events"),
    ("operations", "ingestion_quarantine"),
    ("operations", "quality_findings"),
    ("operations", "outbox_events"),
    ("operations", "source_watermarks"),
    ("private_config", "runtime_settings"),
    ("research_truth", "simulation_truth"),
    ("research_truth", "later_outcomes"),
)


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS postgis")
    for schema in ("evidence", "operations", "private_config", "research_truth"):
        op.execute(f"CREATE SCHEMA IF NOT EXISTS {schema}")
        op.execute(f"REVOKE ALL ON SCHEMA {schema} FROM PUBLIC")

    op.create_table(
        "observable_events",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), primary_key=True),
        sa.Column("tenant_id", sa.String(64), nullable=False),
        sa.Column("source", sa.String(64), nullable=False),
        sa.Column("event_id", sa.String(64), nullable=False),
        sa.Column("event_type", sa.String(64), nullable=False),
        sa.Column("schema_version", sa.String(16), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("available_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("trace_id", sa.String(128), nullable=False),
        sa.Column("subject_ref", sa.String(128), nullable=False),
        sa.Column("session_ref", sa.String(128), nullable=True),
        sa.Column("intent_ref", sa.String(128), nullable=True),
        sa.Column("payload_sha256", sa.String(64), nullable=False),
        sa.Column("payload_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("location_geog", GeographyPoint(), nullable=True),
        sa.Column("retention_until", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("tenant_id", "source", "event_id", name="uq_observable_event_key"),
        sa.CheckConstraint("occurred_at <= received_at", name="ck_event_occurred_le_received"),
        sa.CheckConstraint("available_at >= received_at", name="ck_event_available_ge_received"),
        schema="evidence",
    )
    op.create_index(
        "ix_observable_events_pit",
        "observable_events",
        ["tenant_id", "subject_ref", "occurred_at", "available_at"],
        schema="evidence",
    )

    op.create_table(
        "ingestion_quarantine",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), primary_key=True),
        sa.Column("quarantine_id", sa.String(64), nullable=False),
        sa.Column("tenant_id", sa.String(64), nullable=False),
        sa.Column("authenticated_source", sa.String(64), nullable=False),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("event_id_hint", sa.String(64), nullable=True),
        sa.Column("reason_code", sa.String(64), nullable=False),
        sa.Column("error_summary", sa.String(256), nullable=False),
        sa.Column("disposition", sa.String(32), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("tenant_id", "quarantine_id", name="uq_quarantine_tenant_id"),
        schema="operations",
    )

    op.create_table(
        "quality_findings",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), primary_key=True),
        sa.Column("finding_id", sa.String(64), nullable=False),
        sa.Column("tenant_id", sa.String(64), nullable=False),
        sa.Column("source", sa.String(64), nullable=False),
        sa.Column("event_id", sa.String(64), nullable=False),
        sa.Column("finding_type", sa.String(64), nullable=False),
        sa.Column("existing_payload_sha256", sa.String(64), nullable=False),
        sa.Column("conflicting_payload_sha256", sa.String(64), nullable=False),
        sa.Column("detected_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.UniqueConstraint("tenant_id", "finding_id", name="uq_quality_finding_id"),
        schema="operations",
    )
    op.create_index(
        "ix_quality_findings_key",
        "quality_findings",
        ["tenant_id", "source", "event_id"],
        schema="operations",
    )

    op.create_table(
        "outbox_events",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), primary_key=True),
        sa.Column("outbox_id", sa.String(64), nullable=False),
        sa.Column("tenant_id", sa.String(64), nullable=False),
        sa.Column("aggregate_type", sa.String(64), nullable=False),
        sa.Column("aggregate_id", sa.String(64), nullable=False),
        sa.Column("topic", sa.String(64), nullable=False),
        sa.Column("payload_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("status", sa.String(32), nullable=False),
        sa.UniqueConstraint("tenant_id", "outbox_id", name="uq_outbox_tenant_id"),
        schema="operations",
    )
    op.create_index(
        "ix_outbox_pending",
        "outbox_events",
        ["tenant_id", "status", "created_at"],
        schema="operations",
    )

    op.create_table(
        "source_watermarks",
        sa.Column("tenant_id", sa.String(64), nullable=False),
        sa.Column("source", sa.String(64), nullable=False),
        sa.Column("last_occurred_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_received_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("accepted_count", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("duplicate_count", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("conflict_count", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("quarantined_count", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("tenant_id", "source", name="pk_source_watermarks"),
        schema="operations",
    )

    op.create_table(
        "runtime_settings",
        sa.Column("tenant_id", sa.String(64), nullable=False),
        sa.Column("setting_key", sa.String(128), nullable=False),
        sa.Column("setting_value", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("tenant_id", "setting_key", name="pk_runtime_settings"),
        schema="private_config",
    )

    op.create_table(
        "simulation_truth",
        sa.Column("tenant_id", sa.String(64), nullable=False),
        sa.Column("truth_id", sa.String(64), nullable=False),
        sa.Column("subject_ref", sa.String(128), nullable=False),
        sa.Column("simulator_clock", sa.DateTime(timezone=True), nullable=False),
        sa.Column("seed_id", sa.String(64), nullable=False),
        sa.Column("scenario_name", sa.String(64), nullable=False),
        sa.Column("is_compromised_truth", sa.Boolean(), nullable=False),
        sa.Column("is_fraud_truth", sa.Boolean(), nullable=False),
        sa.Column("true_location_geog", GeographyPoint(), nullable=False),
        sa.Column("incident_truth_id", sa.String(64), nullable=True),
        sa.PrimaryKeyConstraint("tenant_id", "truth_id", name="pk_simulation_truth"),
        schema="research_truth",
    )

    op.create_table(
        "later_outcomes",
        sa.Column("tenant_id", sa.String(64), nullable=False),
        sa.Column("outcome_id", sa.String(64), nullable=False),
        sa.Column("subject_ref", sa.String(128), nullable=False),
        sa.Column("intent_ref", sa.String(128), nullable=False),
        sa.Column("source", sa.String(64), nullable=False),
        sa.Column("effective_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("observed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("label", sa.String(32), nullable=False),
        sa.Column("label_confidence", sa.Float(), nullable=False),
        sa.Column("dispute_window_days", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("tenant_id", "outcome_id", name="pk_later_outcomes"),
        sa.CheckConstraint("observed_at >= effective_at", name="ck_outcome_observed_ge_effective"),
        schema="research_truth",
    )

    for schema, table in RLS_TABLES:
        fqn = f"{schema}.{table}"
        op.execute(f"ALTER TABLE {fqn} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {fqn} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY tenant_isolation_{table} ON {fqn} "
            "USING (tenant_id = NULLIF(current_setting('app.current_tenant', true), '')) "
            "WITH CHECK (tenant_id = NULLIF(current_setting('app.current_tenant', true), ''))"
        )

    op.execute(
        """
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'gft_ingest_role') THEN
                GRANT USAGE ON SCHEMA evidence, operations TO gft_ingest_role;
                GRANT SELECT, INSERT ON evidence.observable_events TO gft_ingest_role;
                GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA evidence TO gft_ingest_role;
                GRANT SELECT, INSERT, UPDATE, DELETE ON operations.ingestion_quarantine TO gft_ingest_role;
                GRANT SELECT, INSERT ON operations.quality_findings TO gft_ingest_role;
                GRANT SELECT, INSERT, UPDATE ON operations.outbox_events TO gft_ingest_role;
                GRANT SELECT, INSERT, UPDATE ON operations.source_watermarks TO gft_ingest_role;
                GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA operations TO gft_ingest_role;
            END IF;

            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'gft_reader_role') THEN
                GRANT USAGE ON SCHEMA evidence, operations TO gft_reader_role;
                GRANT SELECT ON ALL TABLES IN SCHEMA evidence TO gft_reader_role;
                GRANT SELECT ON ALL TABLES IN SCHEMA operations TO gft_reader_role;
            END IF;

            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'gft_config_role') THEN
                GRANT USAGE ON SCHEMA private_config TO gft_config_role;
                GRANT SELECT, INSERT, UPDATE ON ALL TABLES IN SCHEMA private_config TO gft_config_role;
            END IF;

            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'gft_eval_role') THEN
                GRANT USAGE ON SCHEMA research_truth, evidence TO gft_eval_role;
                GRANT SELECT, INSERT ON ALL TABLES IN SCHEMA research_truth TO gft_eval_role;
                GRANT SELECT ON evidence.observable_events TO gft_eval_role;
            END IF;
        END $$;
        """
    )


def downgrade() -> None:
    for schema, table in reversed(RLS_TABLES):
        op.drop_table(table, schema=schema)
    for schema in ("research_truth", "private_config", "operations", "evidence"):
        op.execute(f"DROP SCHEMA IF EXISTS {schema}")
