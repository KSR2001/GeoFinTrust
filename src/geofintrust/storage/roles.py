"""Parameterized provisioning and least-privilege grants for scoped database roles."""

from __future__ import annotations

from collections.abc import Mapping

from psycopg import sql
from sqlalchemy import text
from sqlalchemy.engine import Engine

SCOPED_ROLES = (
    "gft_ingest_role",
    "gft_reader_role",
    "gft_config_role",
    "gft_eval_role",
)


def provision_scoped_roles(admin_engine: Engine, passwords: Mapping[str, str]) -> None:
    """Create or update the four non-superuser application roles safely."""
    missing = [role for role in SCOPED_ROLES if role not in passwords]
    if missing:
        raise ValueError("Missing runtime passwords for roles: " + ", ".join(missing))

    with admin_engine.begin() as conn:
        conn.execute(text("REVOKE CREATE ON SCHEMA public FROM PUBLIC"))
        raw_conn = conn.connection.driver_connection
        assert raw_conn is not None
        with raw_conn.cursor() as cur:
            for role in SCOPED_ROLES:
                cur.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (role,))
                if cur.fetchone() is None:
                    cur.execute(
                        sql.SQL(
                            "CREATE ROLE {} LOGIN NOSUPERUSER NOCREATEDB "
                            "NOCREATEROLE NOINHERIT PASSWORD {}"
                        ).format(sql.Identifier(role), sql.Literal(passwords[role]))
                    )
                else:
                    cur.execute(
                        sql.SQL("ALTER ROLE {} WITH PASSWORD {}").format(
                            sql.Identifier(role), sql.Literal(passwords[role])
                        )
                    )


def apply_role_grants(admin_engine: Engine) -> None:
    """Re-apply exact least-privilege grants across the four separated schemas."""
    statements = (
        "REVOKE ALL ON SCHEMA evidence, operations, private_config, research_truth FROM PUBLIC",
        "REVOKE ALL ON ALL TABLES IN SCHEMA evidence, operations, private_config, research_truth FROM PUBLIC",
        # gft_ingest_role: append-only evidence + operational ingestion tables only
        "REVOKE ALL ON SCHEMA evidence, operations, private_config, research_truth FROM gft_ingest_role",
        "GRANT USAGE ON SCHEMA evidence, operations TO gft_ingest_role",
        "GRANT SELECT, INSERT ON evidence.observable_events TO gft_ingest_role",
        "GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA evidence TO gft_ingest_role",
        "GRANT SELECT, INSERT, UPDATE, DELETE ON operations.ingestion_quarantine TO gft_ingest_role",
        "GRANT SELECT, INSERT, UPDATE ON operations.quality_findings TO gft_ingest_role",
        "GRANT SELECT ON operations.quality_finding_aliases TO gft_ingest_role",
        "GRANT SELECT, INSERT ON operations.quarantine_purge_audit TO gft_ingest_role",
        "GRANT SELECT, INSERT ON operations.source_completeness_history TO gft_ingest_role",
        "GRANT SELECT, INSERT, UPDATE ON operations.outbox_events TO gft_ingest_role",
        "GRANT SELECT, INSERT, UPDATE ON operations.source_watermarks TO gft_ingest_role",
        "GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA operations TO gft_ingest_role",
        # gft_reader_role: read-only evidence + operations; denied private_config & research_truth
        "REVOKE ALL ON SCHEMA evidence, operations, private_config, research_truth FROM gft_reader_role",
        "GRANT USAGE ON SCHEMA evidence, operations TO gft_reader_role",
        "GRANT SELECT ON ALL TABLES IN SCHEMA evidence TO gft_reader_role",
        "GRANT SELECT ON ALL TABLES IN SCHEMA operations TO gft_reader_role",
        # gft_config_role: private_config only
        "REVOKE ALL ON SCHEMA evidence, operations, private_config, research_truth FROM gft_config_role",
        "GRANT USAGE ON SCHEMA private_config TO gft_config_role",
        "GRANT SELECT, INSERT, UPDATE ON ALL TABLES IN SCHEMA private_config TO gft_config_role",
        # gft_eval_role: isolated research_truth + read-only evidence
        "REVOKE ALL ON SCHEMA evidence, operations, private_config, research_truth FROM gft_eval_role",
        "GRANT USAGE ON SCHEMA research_truth, evidence TO gft_eval_role",
        "GRANT SELECT, INSERT ON ALL TABLES IN SCHEMA research_truth TO gft_eval_role",
        "GRANT SELECT ON evidence.observable_events TO gft_eval_role",
        # Phase 05 geography schema (shared public reference data; strictly read-only for app roles)
        """
        DO $$
        BEGIN
            IF EXISTS (
                SELECT 1 FROM information_schema.schemata WHERE schema_name = 'geography'
            ) THEN
                REVOKE ALL ON SCHEMA geography FROM PUBLIC;
                REVOKE ALL ON ALL TABLES IN SCHEMA geography FROM PUBLIC;
                REVOKE ALL ON SCHEMA geography FROM gft_reader_role;
                REVOKE ALL ON SCHEMA geography FROM gft_ingest_role;
                REVOKE ALL ON SCHEMA geography FROM gft_eval_role;
                REVOKE ALL ON SCHEMA geography FROM gft_config_role;

                GRANT USAGE ON SCHEMA geography TO gft_reader_role;
                GRANT SELECT ON ALL TABLES IN SCHEMA geography TO gft_reader_role;

                GRANT USAGE ON SCHEMA geography TO gft_ingest_role;
                GRANT SELECT ON ALL TABLES IN SCHEMA geography TO gft_ingest_role;

                GRANT USAGE ON SCHEMA geography TO gft_eval_role;
                GRANT SELECT ON ALL TABLES IN SCHEMA geography TO gft_eval_role;
            END IF;
        END $$;
        """,
    )
    with admin_engine.begin() as conn:
        for stmt in statements:
            conn.execute(text(stmt))
