"""Phase 05 real geographical context schema, PostGIS spatial tables and read-only role grants.

Revision ID: 0005_phase05_geography
Revises: 0004_phase03a_availability
Create Date: 2026-12-30

ISOLATION & SECURITY BOUNDARY:
- Dedicated ``geography`` schema holds strictly shared, licensed public geographical reference
  data (administrative boundaries, curated public places, separate international network
  endpoint references, and bounded regional road graph).
- Contains ZERO tenant identifiers, customer records, residential addresses, or financial events.
- Application roles (``gft_reader_role``, ``gft_ingest_role``, ``gft_eval_role``) receive
  strictly read-only ``SELECT`` privileges; ``gft_config_role`` and ``PUBLIC`` receive none.
- Write and version-activation privileges remain exclusively with the migration/admin role.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql
from sqlalchemy.types import UserDefinedType

revision = "0005_phase05_geography"
down_revision = "0004_phase03a_availability"
branch_labels = None
depends_on = None


class _GeographyPoint(UserDefinedType):
    cache_ok = True

    def get_col_spec(self, **kw: object) -> str:
        return "GEOGRAPHY(POINT, 4326)"


class _GeometryMultiPolygon(UserDefinedType):
    cache_ok = True

    def get_col_spec(self, **kw: object) -> str:
        return "GEOMETRY(MULTIPOLYGON, 4326)"


class _GeometryLineString(UserDefinedType):
    cache_ok = True

    def get_col_spec(self, **kw: object) -> str:
        return "GEOMETRY(LINESTRING, 4326)"


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS postgis")
    op.execute("CREATE SCHEMA IF NOT EXISTS geography")
    op.execute("REVOKE ALL ON SCHEMA geography FROM PUBLIC")

    op.create_table(
        "dataset_versions",
        sa.Column("dataset_version_id", sa.String(64), primary_key=True),
        sa.Column("dataset_id", sa.String(64), nullable=False),
        sa.Column("dataset_version", sa.String(64), nullable=False),
        sa.Column("schema_version", sa.String(16), nullable=False),
        sa.Column("data_classification", sa.String(32), nullable=False),
        sa.Column("manifest_sha256", sa.String(64), nullable=False),
        sa.Column("derived_bundle_sha256", sa.String(64), nullable=False),
        sa.Column("original_crs_summary", sa.String(128), nullable=False),
        sa.Column("destination_crs", sa.String(32), nullable=False),
        sa.Column("axis_order_convention", sa.String(128), nullable=False),
        sa.Column("source_published_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("acquired_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("available_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("effective_from", sa.DateTime(timezone=True), nullable=False),
        sa.Column("effective_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("manifest_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("imported_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("activated_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("dataset_id", "dataset_version", name="uq_geo_dataset_id_version"),
        sa.CheckConstraint("schema_version = '1.0'", name="ck_geo_dv_schema_v1"),
        sa.CheckConstraint("destination_crs = 'EPSG:4326'", name="ck_geo_dv_dest_4326"),
        sa.CheckConstraint("source_published_at <= acquired_at", name="ck_geo_dv_pub_le_acq"),
        sa.CheckConstraint("acquired_at <= available_at", name="ck_geo_dv_acq_le_avail"),
        sa.CheckConstraint(
            "effective_until IS NULL OR effective_until > effective_from",
            name="ck_geo_dv_effective_window",
        ),
        sa.CheckConstraint(
            "status IN ('staging', 'active', 'superseded', 'rolled_back')",
            name="ck_geo_dv_status",
        ),
        sa.CheckConstraint(
            "(NOT is_active) OR (status = 'active')",
            name="ck_geo_dv_active_implies_status",
        ),
        schema="geography",
    )
    op.execute(
        "CREATE UNIQUE INDEX uq_geo_single_active_dataset "
        "ON geography.dataset_versions (is_active) WHERE is_active = true"
    )
    op.create_index(
        "ix_geo_dataset_versions_pit",
        "dataset_versions",
        ["available_at", "effective_from"],
        schema="geography",
    )

    op.create_table(
        "administrative_boundaries",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), primary_key=True),
        sa.Column(
            "dataset_version_id",
            sa.String(64),
            sa.ForeignKey("geography.dataset_versions.dataset_version_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("boundary_code", sa.String(64), nullable=False),
        sa.Column("name", sa.String(128), nullable=False),
        sa.Column("admin_level", sa.String(32), nullable=False),
        sa.Column("region_role", sa.String(32), nullable=False),
        sa.Column("country_code", sa.String(2), nullable=False),
        sa.Column("source_dataset", sa.String(64), nullable=False),
        sa.Column("source_feature_id", sa.String(128), nullable=False),
        sa.Column("licence_id", sa.String(64), nullable=False),
        sa.Column("attribution", sa.Text(), nullable=False),
        sa.Column("centroid_longitude", sa.Float(), nullable=False),
        sa.Column("centroid_latitude", sa.Float(), nullable=False),
        sa.Column("centroid_geog", _GeographyPoint(), nullable=False),
        sa.Column("area_sq_km", sa.Float(), nullable=False),
        sa.Column("geom", _GeometryMultiPolygon(), nullable=False),
        sa.UniqueConstraint(
            "dataset_version_id", "boundary_code", name="uq_geo_admin_boundary_code"
        ),
        sa.CheckConstraint(
            "centroid_longitude BETWEEN -180.0 AND 180.0 "
            "AND centroid_latitude BETWEEN -90.0 AND 90.0",
            name="ck_geo_admin_centroid_range",
        ),
        sa.CheckConstraint("area_sq_km > 0.0", name="ck_geo_admin_area_pos"),
        sa.CheckConstraint("ST_SRID(geom) = 4326 AND ST_IsValid(geom)", name="ck_geo_admin_valid"),
        schema="geography",
    )
    op.execute(
        "CREATE INDEX ix_geo_admin_boundaries_geom_gist "
        "ON geography.administrative_boundaries USING GIST (geom)"
    )

    op.create_table(
        "public_places",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), primary_key=True),
        sa.Column(
            "dataset_version_id",
            sa.String(64),
            sa.ForeignKey("geography.dataset_versions.dataset_version_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("place_id", sa.String(64), nullable=False),
        sa.Column("name", sa.String(256), nullable=False),
        sa.Column("category", sa.String(32), nullable=False),
        sa.Column("municipality", sa.String(64), nullable=False),
        sa.Column("country_code", sa.String(2), nullable=False),
        sa.Column("source_dataset", sa.String(64), nullable=False),
        sa.Column("source_feature_id", sa.String(128), nullable=False),
        sa.Column("licence_id", sa.String(64), nullable=False),
        sa.Column("attribution", sa.Text(), nullable=False),
        sa.Column("longitude", sa.Float(), nullable=False),
        sa.Column("latitude", sa.Float(), nullable=False),
        sa.Column("location_geog", _GeographyPoint(), nullable=False),
        sa.Column("iata_code", sa.String(3), nullable=True),
        sa.UniqueConstraint("dataset_version_id", "place_id", name="uq_geo_public_place_id"),
        sa.CheckConstraint(
            "longitude BETWEEN -180.0 AND 180.0 AND latitude BETWEEN -90.0 AND 90.0",
            name="ck_geo_place_coord_range",
        ),
        sa.CheckConstraint(
            "category IN ('railway_station', 'university', 'public_square', 'airport', "
            "'municipal_facility', 'transit_hub', 'public_landmark')",
            name="ck_geo_place_category",
        ),
        schema="geography",
    )
    op.execute(
        "CREATE INDEX ix_geo_public_places_geog_gist "
        "ON geography.public_places USING GIST (location_geog)"
    )

    op.create_table(
        "network_endpoint_references",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), primary_key=True),
        sa.Column(
            "dataset_version_id",
            sa.String(64),
            sa.ForeignKey("geography.dataset_versions.dataset_version_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("endpoint_ref_id", sa.String(64), nullable=False),
        sa.Column("label", sa.String(128), nullable=False),
        sa.Column("country_code", sa.String(2), nullable=False),
        sa.Column("region_type", sa.String(32), nullable=False),
        sa.Column("timezone_name", sa.String(64), nullable=False),
        sa.Column("source_dataset", sa.String(64), nullable=False),
        sa.Column("source_feature_id", sa.String(128), nullable=False),
        sa.Column("licence_id", sa.String(64), nullable=False),
        sa.Column("attribution", sa.Text(), nullable=False),
        sa.Column("longitude", sa.Float(), nullable=False),
        sa.Column("latitude", sa.Float(), nullable=False),
        sa.Column("location_geog", _GeographyPoint(), nullable=False),
        sa.Column("representative_uncertainty_meters", sa.Float(), nullable=False),
        sa.UniqueConstraint("dataset_version_id", "endpoint_ref_id", name="uq_geo_net_ref_id"),
        sa.UniqueConstraint("dataset_version_id", "label", name="uq_geo_net_ref_label"),
        sa.CheckConstraint(
            "region_type = 'network_endpoint_reference'",
            name="ck_geo_net_ref_type",
        ),
        sa.CheckConstraint(
            "longitude BETWEEN -180.0 AND 180.0 AND latitude BETWEEN -90.0 AND 90.0",
            name="ck_geo_net_ref_coord_range",
        ),
        sa.CheckConstraint(
            "representative_uncertainty_meters > 0.0",
            name="ck_geo_net_ref_uncertainty_pos",
        ),
        schema="geography",
    )
    op.execute(
        "CREATE INDEX ix_geo_network_endpoints_geog_gist "
        "ON geography.network_endpoint_references USING GIST (location_geog)"
    )

    op.create_table(
        "road_nodes",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), primary_key=True),
        sa.Column(
            "dataset_version_id",
            sa.String(64),
            sa.ForeignKey("geography.dataset_versions.dataset_version_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("node_id", sa.String(64), nullable=False),
        sa.Column("source_node_id", sa.String(64), nullable=False),
        sa.Column("longitude", sa.Float(), nullable=False),
        sa.Column("latitude", sa.Float(), nullable=False),
        sa.Column("location_geog", _GeographyPoint(), nullable=False),
        sa.UniqueConstraint("dataset_version_id", "node_id", name="uq_geo_road_node_id"),
        sa.CheckConstraint(
            "longitude BETWEEN -180.0 AND 180.0 AND latitude BETWEEN -90.0 AND 90.0",
            name="ck_geo_road_node_coord_range",
        ),
        schema="geography",
    )
    op.execute(
        "CREATE INDEX ix_geo_road_nodes_geog_gist "
        "ON geography.road_nodes USING GIST (location_geog)"
    )

    op.create_table(
        "road_edges",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), primary_key=True),
        sa.Column(
            "dataset_version_id",
            sa.String(64),
            sa.ForeignKey("geography.dataset_versions.dataset_version_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("edge_id", sa.String(96), nullable=False),
        sa.Column("source_way_ids", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("from_node_id", sa.String(64), nullable=False),
        sa.Column("to_node_id", sa.String(64), nullable=False),
        sa.Column("road_class", sa.String(32), nullable=False),
        sa.Column("is_oneway", sa.Boolean(), nullable=False),
        sa.Column("access_restriction", sa.String(32), nullable=False),
        sa.Column("transport_mode", sa.String(32), nullable=False),
        sa.Column("maxspeed_kph", sa.Float(), nullable=False),
        sa.Column("length_meters", sa.Float(), nullable=False),
        sa.Column("estimated_duration_seconds", sa.Float(), nullable=False),
        sa.Column("road_ref", sa.String(64), nullable=True),
        sa.Column("road_name", sa.String(128), nullable=True),
        sa.Column("geom", _GeometryLineString(), nullable=False),
        sa.UniqueConstraint("dataset_version_id", "edge_id", name="uq_geo_road_edge_id"),
        sa.ForeignKeyConstraint(
            ["dataset_version_id", "from_node_id"],
            ["geography.road_nodes.dataset_version_id", "geography.road_nodes.node_id"],
            name="fk_geo_road_edge_from_node",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["dataset_version_id", "to_node_id"],
            ["geography.road_nodes.dataset_version_id", "geography.road_nodes.node_id"],
            name="fk_geo_road_edge_to_node",
            ondelete="CASCADE",
        ),
        sa.CheckConstraint("length_meters > 0.0", name="ck_geo_road_edge_len_pos"),
        sa.CheckConstraint("estimated_duration_seconds > 0.0", name="ck_geo_road_edge_dur_pos"),
        sa.CheckConstraint("maxspeed_kph > 0.0 AND maxspeed_kph <= 150.0", name="ck_geo_road_edge_speed"),
        sa.CheckConstraint("ST_SRID(geom) = 4326 AND ST_IsValid(geom)", name="ck_geo_road_edge_valid"),
        schema="geography",
    )
    op.create_index(
        "ix_geo_road_edges_from_node",
        "road_edges",
        ["dataset_version_id", "from_node_id"],
        schema="geography",
    )
    op.create_index(
        "ix_geo_road_edges_to_node",
        "road_edges",
        ["dataset_version_id", "to_node_id"],
        schema="geography",
    )
    op.execute(
        "CREATE INDEX ix_geo_road_edges_geom_gist "
        "ON geography.road_edges USING GIST (geom)"
    )

    op.execute(
        """
        DO $$
        BEGIN
            REVOKE ALL ON SCHEMA geography FROM PUBLIC;
            REVOKE ALL ON ALL TABLES IN SCHEMA geography FROM PUBLIC;

            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'gft_reader_role') THEN
                REVOKE ALL ON SCHEMA geography FROM gft_reader_role;
                GRANT USAGE ON SCHEMA geography TO gft_reader_role;
                GRANT SELECT ON ALL TABLES IN SCHEMA geography TO gft_reader_role;
            END IF;

            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'gft_ingest_role') THEN
                REVOKE ALL ON SCHEMA geography FROM gft_ingest_role;
                GRANT USAGE ON SCHEMA geography TO gft_ingest_role;
                GRANT SELECT ON ALL TABLES IN SCHEMA geography TO gft_ingest_role;
            END IF;

            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'gft_eval_role') THEN
                REVOKE ALL ON SCHEMA geography FROM gft_eval_role;
                GRANT USAGE ON SCHEMA geography TO gft_eval_role;
                GRANT SELECT ON ALL TABLES IN SCHEMA geography TO gft_eval_role;
            END IF;

            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'gft_config_role') THEN
                REVOKE ALL ON SCHEMA geography FROM gft_config_role;
            END IF;
        END $$;
        """
    )


def downgrade() -> None:
    for table in (
        "road_edges",
        "road_nodes",
        "network_endpoint_references",
        "public_places",
        "administrative_boundaries",
        "dataset_versions",
    ):
        op.drop_table(table, schema="geography")
    op.execute("DROP SCHEMA IF EXISTS geography")
