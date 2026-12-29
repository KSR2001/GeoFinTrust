"""Phase 03A remediation: quarantine purge audit, authoritative completeness watermarks, conflict deduplication.

Revision ID: 0002_phase03a_remediation
Revises: 0001_initial_storage
Create Date: 2026-12-29
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0002_phase03a_remediation"
down_revision = "0001_initial_storage"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Finding 12: Separate latest observation/receipt timestamps from authoritative completeness
    op.alter_column(
        "source_watermarks",
        "last_occurred_at",
        new_column_name="latest_occurred_at",
        schema="operations",
    )
    op.alter_column(
        "source_watermarks",
        "last_received_at",
        new_column_name="latest_received_at",
        schema="operations",
    )
    op.add_column(
        "source_watermarks",
        sa.Column("complete_through_at", sa.DateTime(timezone=True), nullable=True),
        schema="operations",
    )
    op.add_column(
        "source_watermarks",
        sa.Column("completeness_status", sa.String(32), nullable=False, server_default="unknown"),
        schema="operations",
    )
    op.add_column(
        "source_watermarks",
        sa.Column("completeness_manifest_ref", sa.String(128), nullable=True),
        schema="operations",
    )
    op.add_column(
        "source_watermarks",
        sa.Column("completeness_confirmed_at", sa.DateTime(timezone=True), nullable=True),
        schema="operations",
    )
    op.create_check_constraint(
        "ck_watermark_completeness_status",
        "source_watermarks",
        "completeness_status IN ('unknown', 'confirmed', 'stale')",
        schema="operations",
    )

    # Finding 11 & 16: Cumulative quarantine purge & repeated conflict delivery counters
    op.add_column(
        "source_watermarks",
        sa.Column("conflict_repeat_count", sa.BigInteger(), nullable=False, server_default="0"),
        schema="operations",
    )
    op.add_column(
        "source_watermarks",
        sa.Column("quarantined_purged_count", sa.BigInteger(), nullable=False, server_default="0"),
        schema="operations",
    )

    # Finding 11: Privacy-safe quarantine purge audit table with FORCE RLS
    op.create_table(
        "quarantine_purge_audit",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), primary_key=True),
        sa.Column("purge_id", sa.String(64), nullable=False),
        sa.Column("tenant_id", sa.String(64), nullable=False),
        sa.Column("source", sa.String(64), nullable=False),
        sa.Column("purged_count", sa.Integer(), nullable=False),
        sa.Column("cutoff_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("purged_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("authorized_by_role", sa.String(64), nullable=False),
        sa.Column("reason", sa.String(128), nullable=False),
        sa.UniqueConstraint("tenant_id", "purge_id", name="uq_quarantine_purge_id"),
        sa.CheckConstraint("purged_count >= 0", name="ck_quarantine_purge_nonneg"),
        schema="operations",
    )
    op.execute("ALTER TABLE operations.quarantine_purge_audit ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE operations.quarantine_purge_audit FORCE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY tenant_isolation_quarantine_purge_audit ON operations.quarantine_purge_audit "
        "USING (tenant_id = NULLIF(current_setting('app.current_tenant', true), '')) "
        "WITH CHECK (tenant_id = NULLIF(current_setting('app.current_tenant', true), ''))"
    )

    # Finding 11: Reconcile any pre-0002 legacy quarantine purges explicitly without hiding history
    op.execute(
        """
        WITH active_q AS (
            SELECT
                tenant_id,
                authenticated_source AS source,
                COUNT(*)::BIGINT AS active_count
            FROM operations.ingestion_quarantine
            GROUP BY tenant_id, authenticated_source
        ),
        legacy_deltas AS (
            SELECT
                sw.tenant_id,
                sw.source,
                (sw.quarantined_count - COALESCE(aq.active_count, 0))::BIGINT AS purged_delta,
                sw.updated_at
            FROM operations.source_watermarks AS sw
            LEFT JOIN active_q AS aq
                ON aq.tenant_id = sw.tenant_id AND aq.source = sw.source
            WHERE sw.quarantined_count > COALESCE(aq.active_count, 0)
        ),
        updated_sw AS (
            UPDATE operations.source_watermarks AS sw
            SET quarantined_purged_count = ld.purged_delta
            FROM legacy_deltas AS ld
            WHERE sw.tenant_id = ld.tenant_id
              AND sw.source = ld.source
            RETURNING sw.tenant_id, sw.source, ld.purged_delta, ld.updated_at
        )
        INSERT INTO operations.quarantine_purge_audit (
            purge_id,
            tenant_id,
            source,
            purged_count,
            cutoff_at,
            purged_at,
            authorized_by_role,
            reason
        )
        SELECT
            'QPG-MIG0002-' || substr(md5(tenant_id || ':' || source), 1, 12),
            tenant_id,
            source,
            purged_delta::INTEGER,
            updated_at,
            GREATEST(CURRENT_TIMESTAMP, updated_at),
            'legacy-migration-0002',
            'PRE_0002_UNTRACKED_PURGE_RECONCILED'
        FROM updated_sw
        """
    )

    # M-01: Append-only historical conflict finding alias table preserving consolidated IDs
    op.create_table(
        "quality_finding_aliases",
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
        sa.ForeignKeyConstraint(
            ["tenant_id", "canonical_finding_id"],
            ["operations.quality_findings.tenant_id", "operations.quality_findings.finding_id"],
            name="fk_quality_finding_alias_canonical",
        ),
        sa.CheckConstraint(
            "historical_finding_id <> canonical_finding_id",
            name="ck_quality_finding_alias_distinct",
        ),
        schema="operations",
    )
    op.create_index(
        "ix_quality_finding_aliases_canonical",
        "quality_finding_aliases",
        ["tenant_id", "canonical_finding_id"],
        schema="operations",
    )
    op.execute("ALTER TABLE operations.quality_finding_aliases ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE operations.quality_finding_aliases FORCE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY tenant_isolation_quality_finding_aliases "
        "ON operations.quality_finding_aliases "
        "USING (tenant_id = NULLIF(current_setting('app.current_tenant', true), '')) "
        "WITH CHECK (tenant_id = NULLIF(current_setting('app.current_tenant', true), ''))"
    )

    # Finding 16 & M-01: Deduplicate pre-existing repeated conflicting-duplicate variants losslessly
    op.add_column(
        "quality_findings",
        sa.Column("occurrence_count", sa.BigInteger(), nullable=False, server_default="1"),
        schema="operations",
    )
    op.add_column(
        "quality_findings",
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=True),
        schema="operations",
    )
    op.execute(
        "UPDATE operations.quality_findings SET last_seen_at = detected_at WHERE last_seen_at IS NULL"
    )
    # Record every consolidated historical finding_id before deleting redundant rows
    op.execute(
        """
        WITH keepers AS (
            SELECT
                tenant_id,
                source,
                event_id,
                conflicting_payload_sha256,
                MIN(id) AS keep_id
            FROM operations.quality_findings
            GROUP BY tenant_id, source, event_id, conflicting_payload_sha256
            HAVING COUNT(*) > 1
        ),
        canonical AS (
            SELECT
                k.tenant_id,
                k.source,
                k.event_id,
                k.conflicting_payload_sha256,
                k.keep_id,
                qf.finding_id AS canonical_finding_id
            FROM keepers AS k
            JOIN operations.quality_findings AS qf ON qf.id = k.keep_id
        )
        INSERT INTO operations.quality_finding_aliases (
            tenant_id,
            historical_finding_id,
            canonical_finding_id,
            source,
            event_id,
            conflicting_payload_sha256,
            original_detected_at,
            original_status,
            consolidated_at,
            consolidation_migration
        )
        SELECT
            qf.tenant_id,
            qf.finding_id,
            c.canonical_finding_id,
            qf.source,
            qf.event_id,
            qf.conflicting_payload_sha256,
            qf.detected_at,
            qf.status,
            CURRENT_TIMESTAMP,
            '0002_phase03a_remediation'
        FROM operations.quality_findings AS qf
        JOIN canonical AS c
          ON qf.tenant_id = c.tenant_id
         AND qf.source = c.source
         AND qf.event_id = c.event_id
         AND qf.conflicting_payload_sha256 = c.conflicting_payload_sha256
        WHERE qf.id <> c.keep_id
        """
    )
    op.execute(
        """
        WITH grouped AS (
            SELECT
                tenant_id,
                source,
                event_id,
                conflicting_payload_sha256,
                MIN(id) AS keep_id,
                COUNT(*)::BIGINT AS total_occurrences,
                MIN(detected_at) AS first_detected_at,
                MAX(detected_at) AS latest_seen_at,
                CASE
                    WHEN BOOL_OR(status = 'open') THEN 'open'
                    ELSE MIN(status)
                END AS merged_status
            FROM operations.quality_findings
            GROUP BY tenant_id, source, event_id, conflicting_payload_sha256
            HAVING COUNT(*) > 1
        )
        UPDATE operations.quality_findings AS qf
        SET
            occurrence_count = g.total_occurrences,
            detected_at = g.first_detected_at,
            last_seen_at = g.latest_seen_at,
            status = g.merged_status
        FROM grouped AS g
        WHERE qf.id = g.keep_id
        """
    )
    op.execute(
        """
        WITH collapsed AS (
            SELECT
                tenant_id,
                source,
                SUM(dup_repeats)::BIGINT AS repeat_total
            FROM (
                SELECT
                    tenant_id,
                    source,
                    (COUNT(*) - 1)::BIGINT AS dup_repeats
                FROM operations.quality_findings
                GROUP BY tenant_id, source, event_id, conflicting_payload_sha256
                HAVING COUNT(*) > 1
            ) AS per_variant
            GROUP BY tenant_id, source
        )
        UPDATE operations.source_watermarks AS sw
        SET
            conflict_repeat_count = sw.conflict_repeat_count + c.repeat_total,
            conflict_count = GREATEST(0, sw.conflict_count - c.repeat_total)
        FROM collapsed AS c
        WHERE sw.tenant_id = c.tenant_id
          AND sw.source = c.source
        """
    )
    op.execute(
        """
        WITH keepers AS (
            SELECT MIN(id) AS keep_id
            FROM operations.quality_findings
            GROUP BY tenant_id, source, event_id, conflicting_payload_sha256
        )
        DELETE FROM operations.quality_findings
        WHERE id NOT IN (SELECT keep_id FROM keepers)
        """
    )
    op.alter_column("quality_findings", "last_seen_at", nullable=False, schema="operations")
    op.create_check_constraint(
        "ck_quality_finding_occurrence_pos",
        "quality_findings",
        "occurrence_count >= 1",
        schema="operations",
    )
    op.create_unique_constraint(
        "uq_quality_finding_variant",
        "quality_findings",
        ["tenant_id", "source", "event_id", "conflicting_payload_sha256"],
        schema="operations",
    )

    # Re-apply scoped grants for new table/columns
    op.execute(
        """
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'gft_ingest_role') THEN
                GRANT SELECT, INSERT, UPDATE ON operations.quality_findings TO gft_ingest_role;
                GRANT SELECT ON operations.quality_finding_aliases TO gft_ingest_role;
                GRANT SELECT, INSERT ON operations.quarantine_purge_audit TO gft_ingest_role;
                GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA operations TO gft_ingest_role;
            END IF;
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'gft_reader_role') THEN
                GRANT SELECT ON operations.quarantine_purge_audit TO gft_reader_role;
                GRANT SELECT ON operations.quality_finding_aliases TO gft_reader_role;
            END IF;
        END $$;
        """
    )


def downgrade() -> None:
    op.drop_table("quality_finding_aliases", schema="operations")
    op.drop_constraint("uq_quality_finding_variant", "quality_findings", type_="unique", schema="operations")
    op.drop_constraint("ck_quality_finding_occurrence_pos", "quality_findings", type_="check", schema="operations")
    op.drop_column("quality_findings", "last_seen_at", schema="operations")
    op.drop_column("quality_findings", "occurrence_count", schema="operations")

    op.drop_table("quarantine_purge_audit", schema="operations")

    op.drop_column("source_watermarks", "quarantined_purged_count", schema="operations")
    op.drop_column("source_watermarks", "conflict_repeat_count", schema="operations")
    op.drop_constraint("ck_watermark_completeness_status", "source_watermarks", type_="check", schema="operations")
    op.drop_column("source_watermarks", "completeness_confirmed_at", schema="operations")
    op.drop_column("source_watermarks", "completeness_manifest_ref", schema="operations")
    op.drop_column("source_watermarks", "completeness_status", schema="operations")
    op.drop_column("source_watermarks", "complete_through_at", schema="operations")
    op.alter_column(
        "source_watermarks",
        "latest_received_at",
        new_column_name="last_received_at",
        schema="operations",
    )
    op.alter_column(
        "source_watermarks",
        "latest_occurred_at",
        new_column_name="last_occurred_at",
        schema="operations",
    )
