"""Phase 03A final corrective remediation: completeness history, DB monotonicity trigger & retention audit constraints.

Revision ID: 0003_phase03a_final_remediation
Revises: 0002_phase03a_remediation
Create Date: 2026-12-29
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0003_phase03a_final_remediation"
down_revision = "0002_phase03a_remediation"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Item 2: Append-only historical source completeness confirmation log with FORCE RLS
    op.create_table(
        "source_completeness_history",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), primary_key=True),
        sa.Column("confirmation_id", sa.String(64), nullable=False),
        sa.Column("tenant_id", sa.String(64), nullable=False),
        sa.Column("source", sa.String(64), nullable=False),
        sa.Column("complete_through_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completeness_status", sa.String(32), nullable=False),
        sa.Column("manifest_ref", sa.String(128), nullable=True),
        sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("recorded_by_principal", sa.String(128), nullable=False),
        sa.Column("recorded_context_id", sa.String(64), nullable=True),
        sa.UniqueConstraint(
            "tenant_id", "confirmation_id", name="uq_source_completeness_history_id"
        ),
        sa.CheckConstraint(
            "completeness_status IN ('unknown', 'confirmed', 'stale')",
            name="ck_completeness_history_status",
        ),
        sa.CheckConstraint(
            "(completeness_status <> 'confirmed') OR "
            "(complete_through_at IS NOT NULL AND manifest_ref IS NOT NULL)",
            name="ck_completeness_history_confirmed_fields",
        ),
        sa.CheckConstraint(
            "(complete_through_at IS NULL) OR (complete_through_at <= confirmed_at)",
            name="ck_completeness_history_through_le_confirmed",
        ),
        schema="operations",
    )
    op.execute(
        "CREATE INDEX ix_source_completeness_history_pit "
        "ON operations.source_completeness_history "
        "(tenant_id, source, confirmed_at DESC, id DESC)"
    )
    op.execute("ALTER TABLE operations.source_completeness_history ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE operations.source_completeness_history FORCE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY tenant_isolation_source_completeness_history "
        "ON operations.source_completeness_history "
        "USING (tenant_id = NULLIF(current_setting('app.current_tenant', true), '')) "
        "WITH CHECK (tenant_id = NULLIF(current_setting('app.current_tenant', true), ''))"
    )

    # Backfill any pre-existing confirmed/stale watermark states into history without data loss
    op.execute(
        """
        INSERT INTO operations.source_completeness_history (
            confirmation_id,
            tenant_id,
            source,
            complete_through_at,
            completeness_status,
            manifest_ref,
            confirmed_at,
            recorded_by_principal,
            recorded_context_id
        )
        SELECT
            'SCW-MIG0003-' || substr(md5(tenant_id || ':' || source), 1, 12),
            tenant_id,
            source,
            complete_through_at,
            completeness_status,
            completeness_manifest_ref,
            COALESCE(completeness_confirmed_at, updated_at),
            'alembic-migration-0003',
            NULL
        FROM operations.source_watermarks
        WHERE completeness_status <> 'unknown'
           OR complete_through_at IS NOT NULL
        """
    )

    # Item 3: Enforce monotonic source completeness atomically at the database level
    op.create_check_constraint(
        "ck_watermark_confirmed_requires_manifest",
        "source_watermarks",
        "(completeness_status <> 'confirmed') OR "
        "(complete_through_at IS NOT NULL AND completeness_manifest_ref IS NOT NULL "
        "AND completeness_confirmed_at IS NOT NULL)",
        schema="operations",
    )
    op.create_check_constraint(
        "ck_watermark_through_le_confirmed",
        "source_watermarks",
        "(complete_through_at IS NULL) OR "
        "(completeness_confirmed_at IS NOT NULL AND complete_through_at <= completeness_confirmed_at)",
        schema="operations",
    )
    op.execute(
        """
        CREATE OR REPLACE FUNCTION operations.enforce_monotonic_completeness()
        RETURNS TRIGGER
        LANGUAGE plpgsql
        AS $$
        BEGIN
            IF OLD.complete_through_at IS NOT NULL AND (
                NEW.complete_through_at IS NULL
                OR NEW.complete_through_at < OLD.complete_through_at
            ) THEN
                RAISE EXCEPTION 'Authoritative complete_through_at cannot regress backward'
                    USING ERRCODE = 'check_violation';
            END IF;
            IF OLD.completeness_confirmed_at IS NOT NULL AND (
                NEW.completeness_confirmed_at IS NULL
                OR NEW.completeness_confirmed_at < OLD.completeness_confirmed_at
            ) THEN
                RAISE EXCEPTION 'Authoritative completeness_confirmed_at cannot regress backward'
                    USING ERRCODE = 'check_violation';
            END IF;
            RETURN NEW;
        END;
        $$
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_enforce_monotonic_completeness
        BEFORE UPDATE ON operations.source_watermarks
        FOR EACH ROW
        EXECUTE FUNCTION operations.enforce_monotonic_completeness()
        """
    )

    # Item 5: Derived purge execution context provenance & controlled reason codes
    op.add_column(
        "quarantine_purge_audit",
        sa.Column("authorized_principal", sa.String(128), nullable=True),
        schema="operations",
    )
    op.add_column(
        "quarantine_purge_audit",
        sa.Column("context_id", sa.String(64), nullable=True),
        schema="operations",
    )
    op.execute(
        """
        UPDATE operations.quarantine_purge_audit
        SET authorized_principal = CASE
            WHEN authorized_by_role = 'legacy-migration-0002' THEN 'alembic-migration-0002'
            ELSE 'legacy-pre-0003'
        END
        WHERE authorized_principal IS NULL
        """
    )
    op.alter_column(
        "quarantine_purge_audit",
        "authorized_principal",
        nullable=False,
        schema="operations",
    )
    op.execute(
        """
        UPDATE operations.quarantine_purge_audit
        SET reason = 'TTL_EXPIRED'
        WHERE reason = 'ttl_expired'
        """
    )
    op.create_check_constraint(
        "ck_quarantine_purge_reason",
        "quarantine_purge_audit",
        "reason IN ("
        "'TTL_EXPIRED', "
        "'RETENTION_POLICY_PURGE', "
        "'LEGAL_ERASURE_APPROVED', "
        "'PRE_0002_UNTRACKED_PURGE_RECONCILED'"
        ")",
        schema="operations",
    )
    op.create_check_constraint(
        "ck_quarantine_purge_cutoff_le_purged",
        "quarantine_purge_audit",
        "cutoff_at <= purged_at",
        schema="operations",
    )

    # Scoped grants: append-only completeness history for ingest; read-only for reader
    op.execute(
        """
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'gft_ingest_role') THEN
                GRANT SELECT, INSERT ON operations.source_completeness_history TO gft_ingest_role;
                GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA operations TO gft_ingest_role;
            END IF;
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'gft_reader_role') THEN
                GRANT SELECT ON operations.source_completeness_history TO gft_reader_role;
            END IF;
        END $$;
        """
    )


def downgrade() -> None:
    op.drop_constraint(
        "ck_quarantine_purge_cutoff_le_purged",
        "quarantine_purge_audit",
        type_="check",
        schema="operations",
    )
    op.drop_constraint(
        "ck_quarantine_purge_reason",
        "quarantine_purge_audit",
        type_="check",
        schema="operations",
    )
    op.drop_column("quarantine_purge_audit", "context_id", schema="operations")
    op.drop_column("quarantine_purge_audit", "authorized_principal", schema="operations")

    op.execute(
        "DROP TRIGGER IF EXISTS trg_enforce_monotonic_completeness ON operations.source_watermarks"
    )
    op.execute("DROP FUNCTION IF EXISTS operations.enforce_monotonic_completeness()")
    op.drop_constraint(
        "ck_watermark_through_le_confirmed",
        "source_watermarks",
        type_="check",
        schema="operations",
    )
    op.drop_constraint(
        "ck_watermark_confirmed_requires_manifest",
        "source_watermarks",
        type_="check",
        schema="operations",
    )
    op.drop_table("source_completeness_history", schema="operations")
