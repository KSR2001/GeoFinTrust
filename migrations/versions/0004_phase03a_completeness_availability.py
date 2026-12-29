"""Phase 03A H-01 correction: separate source confirmation time from trusted platform availability time.

Revision ID: 0004_phase03a_availability
Revises: 0003_phase03a_final_remediation
Create Date: 2026-12-29
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0004_phase03a_availability"
down_revision = "0003_phase03a_final_remediation"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # H-01: Add platform knowledge / availability timestamp to source_completeness_history
    op.add_column(
        "source_completeness_history",
        sa.Column("available_at", sa.DateTime(timezone=True), nullable=True),
        schema="operations",
    )
    op.execute(
        "UPDATE operations.source_completeness_history "
        "SET available_at = confirmed_at WHERE available_at IS NULL"
    )
    op.alter_column(
        "source_completeness_history",
        "available_at",
        nullable=False,
        schema="operations",
    )
    op.create_check_constraint(
        "ck_completeness_history_confirmed_le_available",
        "source_completeness_history",
        "confirmed_at <= available_at",
        schema="operations",
    )
    op.execute("DROP INDEX IF EXISTS operations.ix_source_completeness_history_pit")
    op.execute(
        "CREATE INDEX ix_source_completeness_history_pit "
        "ON operations.source_completeness_history "
        "(tenant_id, source, available_at DESC, confirmed_at DESC, id DESC)"
    )

    # H-01: Track platform availability timestamp on current source_watermarks row
    op.add_column(
        "source_watermarks",
        sa.Column("completeness_available_at", sa.DateTime(timezone=True), nullable=True),
        schema="operations",
    )
    op.execute(
        "UPDATE operations.source_watermarks "
        "SET completeness_available_at = completeness_confirmed_at "
        "WHERE completeness_confirmed_at IS NOT NULL AND completeness_available_at IS NULL"
    )
    op.drop_constraint(
        "ck_watermark_confirmed_requires_manifest",
        "source_watermarks",
        type_="check",
        schema="operations",
    )
    op.create_check_constraint(
        "ck_watermark_confirmed_requires_manifest",
        "source_watermarks",
        "(completeness_status <> 'confirmed') OR "
        "(complete_through_at IS NOT NULL AND completeness_manifest_ref IS NOT NULL "
        "AND completeness_confirmed_at IS NOT NULL AND completeness_available_at IS NOT NULL)",
        schema="operations",
    )
    op.create_check_constraint(
        "ck_watermark_confirmed_le_available",
        "source_watermarks",
        "(completeness_confirmed_at IS NULL) OR "
        "(completeness_available_at IS NOT NULL "
        "AND completeness_confirmed_at <= completeness_available_at)",
        schema="operations",
    )

    # Enforce monotonic complete_through_at AND platform completeness_available_at atomically;
    # allows legitimate late-arriving producer confirmations (earlier confirmed_at) without
    # regressing either complete_through_at or trusted platform availability time.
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
            IF OLD.completeness_available_at IS NOT NULL AND (
                NEW.completeness_available_at IS NULL
                OR NEW.completeness_available_at < OLD.completeness_available_at
            ) THEN
                RAISE EXCEPTION 'Authoritative completeness_available_at cannot regress backward'
                    USING ERRCODE = 'check_violation';
            END IF;
            RETURN NEW;
        END;
        $$
        """
    )


def downgrade() -> None:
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
    op.drop_constraint(
        "ck_watermark_confirmed_le_available",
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
    op.create_check_constraint(
        "ck_watermark_confirmed_requires_manifest",
        "source_watermarks",
        "(completeness_status <> 'confirmed') OR "
        "(complete_through_at IS NOT NULL AND completeness_manifest_ref IS NOT NULL "
        "AND completeness_confirmed_at IS NOT NULL)",
        schema="operations",
    )
    op.drop_column("source_watermarks", "completeness_available_at", schema="operations")

    op.execute("DROP INDEX IF EXISTS operations.ix_source_completeness_history_pit")
    op.execute(
        "CREATE INDEX ix_source_completeness_history_pit "
        "ON operations.source_completeness_history "
        "(tenant_id, source, confirmed_at DESC, id DESC)"
    )
    op.drop_constraint(
        "ck_completeness_history_confirmed_le_available",
        "source_completeness_history",
        type_="check",
        schema="operations",
    )
    op.drop_column("source_completeness_history", "available_at", schema="operations")
