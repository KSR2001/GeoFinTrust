"""Phase 05A H-03 correction: append-only geographical dataset activation history.

Revision ID: 0006_phase05a_activation
Revises: 0005_phase05_geography
Create Date: 2026-12-30

PURPOSE:
- Preserves migrations 0001-0005 historically intact.
- Adds ``geography.dataset_activation_history`` so explicit dataset activations,
  rollbacks, and deactivations are recorded append-only with platform timestamps,
  preventing staged, inactive, superseded, or backdated late-imported datasets from
  silently overriding active or historical geographical queries.
- Application roles (``gft_reader_role``, ``gft_ingest_role``, ``gft_eval_role``)
  receive strictly read-only ``SELECT`` access; ``gft_config_role`` and ``PUBLIC``
  receive none.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0006_phase05a_activation"
down_revision = "0005_phase05_geography"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "dataset_activation_history",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), primary_key=True),
        sa.Column(
            "dataset_version_id",
            sa.String(64),
            sa.ForeignKey("geography.dataset_versions.dataset_version_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("action", sa.String(32), nullable=False),
        sa.Column("activated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("previous_dataset_version_id", sa.String(64), nullable=True),
        sa.Column("reason", sa.String(128), nullable=False),
        sa.CheckConstraint(
            "action IN ('activated', 'rolled_back', 'deactivated')",
            name="ck_geo_act_hist_action",
        ),
        sa.CheckConstraint(
            "activated_at <= recorded_at",
            name="ck_geo_act_hist_act_le_rec",
        ),
        schema="geography",
    )
    op.execute(
        "CREATE INDEX ix_geo_dataset_activation_history_pit "
        "ON geography.dataset_activation_history (activated_at DESC, recorded_at DESC, id DESC)"
    )

    # Backfill pre-existing activated versions from 0005 cleanly without altering rows
    op.execute(
        """
        INSERT INTO geography.dataset_activation_history (
            dataset_version_id, action, activated_at, recorded_at,
            previous_dataset_version_id, reason
        )
        SELECT
            dataset_version_id,
            'activated',
            COALESCE(activated_at, imported_at),
            GREATEST(COALESCE(activated_at, imported_at), imported_at),
            NULL,
            'migration_0006_backfill'
        FROM geography.dataset_versions
        WHERE is_active = true OR activated_at IS NOT NULL
        ORDER BY COALESCE(activated_at, imported_at) ASC, dataset_version_id ASC
        """
    )

    op.execute(
        """
        DO $$
        BEGIN
            REVOKE ALL ON TABLE geography.dataset_activation_history FROM PUBLIC;
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'gft_reader_role') THEN
                GRANT SELECT ON TABLE geography.dataset_activation_history TO gft_reader_role;
            END IF;
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'gft_ingest_role') THEN
                GRANT SELECT ON TABLE geography.dataset_activation_history TO gft_ingest_role;
            END IF;
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'gft_eval_role') THEN
                GRANT SELECT ON TABLE geography.dataset_activation_history TO gft_eval_role;
            END IF;
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'gft_config_role') THEN
                REVOKE ALL ON TABLE geography.dataset_activation_history FROM gft_config_role;
            END IF;
        END $$;
        """
    )


def downgrade() -> None:
    op.drop_table("dataset_activation_history", schema="geography")
