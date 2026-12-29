"""SQLAlchemy Core table metadata across the four isolated PostgreSQL schemas."""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql
from sqlalchemy.types import UserDefinedType


class GeographyPoint(UserDefinedType):
    """Minimal PostGIS GEOGRAPHY(POINT, 4326) column type with zero extra dependencies."""

    cache_ok = True

    def get_col_spec(self, **kw: object) -> str:
        return "GEOGRAPHY(POINT, 4326)"


METADATA = sa.MetaData()

observable_events = sa.Table(
    "observable_events",
    METADATA,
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
    schema="evidence",
)

ingestion_quarantine = sa.Table(
    "ingestion_quarantine",
    METADATA,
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

quality_findings = sa.Table(
    "quality_findings",
    METADATA,
    sa.Column("id", sa.BigInteger(), sa.Identity(always=False), primary_key=True),
    sa.Column("finding_id", sa.String(64), nullable=False),
    sa.Column("tenant_id", sa.String(64), nullable=False),
    sa.Column("source", sa.String(64), nullable=False),
    sa.Column("event_id", sa.String(64), nullable=False),
    sa.Column("finding_type", sa.String(64), nullable=False),
    sa.Column("existing_payload_sha256", sa.String(64), nullable=False),
    sa.Column("conflicting_payload_sha256", sa.String(64), nullable=False),
    sa.Column("detected_at", sa.DateTime(timezone=True), nullable=False),
    sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=False),
    sa.Column("occurrence_count", sa.BigInteger(), nullable=False, server_default="1"),
    sa.Column("status", sa.String(32), nullable=False),
    sa.UniqueConstraint("tenant_id", "finding_id", name="uq_quality_finding_id"),
    sa.UniqueConstraint(
        "tenant_id",
        "source",
        "event_id",
        "conflicting_payload_sha256",
        name="uq_quality_finding_variant",
    ),
    schema="operations",
)

quality_finding_aliases = sa.Table(
    "quality_finding_aliases",
    METADATA,
    sa.Column("id", sa.BigInteger(), sa.Identity(always=False), primary_key=True),
    sa.Column("tenant_id", sa.String(64), nullable=False),
    sa.Column("historical_finding_id", sa.String(64), nullable=False),
    sa.Column("canonical_finding_id", sa.String(64), nullable=False),
    sa.Column("source", sa.String(64), nullable=False),
    sa.Column("event_id", sa.String(64), nullable=False),
    sa.Column("conflicting_payload_sha256", sa.String(64), nullable=False),
    sa.Column("original_detected_at", sa.DateTime(timezone=True), nullable=False),
    sa.Column("original_status", sa.String(32), nullable=False),
    sa.Column("consolidated_at", sa.DateTime(timezone=True), nullable=False),
    sa.Column("consolidation_migration", sa.String(64), nullable=False),
    sa.UniqueConstraint(
        "tenant_id",
        "historical_finding_id",
        name="uq_quality_finding_alias_historical",
    ),
    schema="operations",
)

quarantine_purge_audit = sa.Table(
    "quarantine_purge_audit",
    METADATA,
    sa.Column("id", sa.BigInteger(), sa.Identity(always=False), primary_key=True),
    sa.Column("purge_id", sa.String(64), nullable=False),
    sa.Column("tenant_id", sa.String(64), nullable=False),
    sa.Column("source", sa.String(64), nullable=False),
    sa.Column("purged_count", sa.Integer(), nullable=False),
    sa.Column("cutoff_at", sa.DateTime(timezone=True), nullable=False),
    sa.Column("purged_at", sa.DateTime(timezone=True), nullable=False),
    sa.Column("authorized_by_role", sa.String(64), nullable=False),
    sa.Column("authorized_principal", sa.String(128), nullable=False),
    sa.Column("context_id", sa.String(64), nullable=True),
    sa.Column("reason", sa.String(128), nullable=False),
    sa.UniqueConstraint("tenant_id", "purge_id", name="uq_quarantine_purge_id"),
    schema="operations",
)

source_completeness_history = sa.Table(
    "source_completeness_history",
    METADATA,
    sa.Column("id", sa.BigInteger(), sa.Identity(always=False), primary_key=True),
    sa.Column("confirmation_id", sa.String(64), nullable=False),
    sa.Column("tenant_id", sa.String(64), nullable=False),
    sa.Column("source", sa.String(64), nullable=False),
    sa.Column("complete_through_at", sa.DateTime(timezone=True), nullable=True),
    sa.Column("completeness_status", sa.String(32), nullable=False),
    sa.Column("manifest_ref", sa.String(128), nullable=True),
    sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=False),
    sa.Column("available_at", sa.DateTime(timezone=True), nullable=False),
    sa.Column("recorded_by_principal", sa.String(128), nullable=False),
    sa.Column("recorded_context_id", sa.String(64), nullable=True),
    sa.UniqueConstraint("tenant_id", "confirmation_id", name="uq_source_completeness_history_id"),
    schema="operations",
)

outbox_events = sa.Table(
    "outbox_events",
    METADATA,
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

source_watermarks = sa.Table(
    "source_watermarks",
    METADATA,
    sa.Column("tenant_id", sa.String(64), nullable=False),
    sa.Column("source", sa.String(64), nullable=False),
    sa.Column("latest_occurred_at", sa.DateTime(timezone=True), nullable=True),
    sa.Column("latest_received_at", sa.DateTime(timezone=True), nullable=True),
    sa.Column("complete_through_at", sa.DateTime(timezone=True), nullable=True),
    sa.Column("completeness_status", sa.String(32), nullable=False, server_default="unknown"),
    sa.Column("completeness_manifest_ref", sa.String(128), nullable=True),
    sa.Column("completeness_confirmed_at", sa.DateTime(timezone=True), nullable=True),
    sa.Column("completeness_available_at", sa.DateTime(timezone=True), nullable=True),
    sa.Column("accepted_count", sa.BigInteger(), nullable=False, server_default="0"),
    sa.Column("duplicate_count", sa.BigInteger(), nullable=False, server_default="0"),
    sa.Column("conflict_count", sa.BigInteger(), nullable=False, server_default="0"),
    sa.Column("conflict_repeat_count", sa.BigInteger(), nullable=False, server_default="0"),
    sa.Column("quarantined_count", sa.BigInteger(), nullable=False, server_default="0"),
    sa.Column("quarantined_purged_count", sa.BigInteger(), nullable=False, server_default="0"),
    sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    sa.PrimaryKeyConstraint("tenant_id", "source", name="pk_source_watermarks"),
    schema="operations",
)

runtime_settings = sa.Table(
    "runtime_settings",
    METADATA,
    sa.Column("tenant_id", sa.String(64), nullable=False),
    sa.Column("setting_key", sa.String(128), nullable=False),
    sa.Column("setting_value", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    sa.PrimaryKeyConstraint("tenant_id", "setting_key", name="pk_runtime_settings"),
    schema="private_config",
)

simulation_truth = sa.Table(
    "simulation_truth",
    METADATA,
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

later_outcomes = sa.Table(
    "later_outcomes",
    METADATA,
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
    schema="research_truth",
)
