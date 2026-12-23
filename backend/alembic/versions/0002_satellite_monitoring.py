"""Add satellite scenes, processing jobs, derived raster products, and area monitoring_start_date

Revision ID: 0002_satellite_monitoring
Revises: 0001_initial_schema
Create Date: 2026-12-12 09:30:00

"""
from typing import Sequence, Union

from alembic import context, op
import sqlalchemy as sa

from app.db.spatial import SpatialGeometry

revision: str = "0002_satellite_monitoring"
down_revision: Union[str, None] = "0001_initial_schema"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    is_postgres = bind.dialect.name == "postgresql"
    if context.is_offline_mode():
        area_cols: set[str] = set()
        existing_tables: set[str] = set()
    else:
        inspector = sa.inspect(bind)
        area_cols = {c["name"] for c in inspector.get_columns("areas")}
        existing_tables = set(inspector.get_table_names())

    if "monitoring_start_date" not in area_cols:
        op.add_column("areas", sa.Column("monitoring_start_date", sa.Date(), nullable=True))

    if "satellite_scenes" not in existing_tables:
        op.create_table(
            "satellite_scenes",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("project_id", sa.Integer(), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
            sa.Column("area_id", sa.Integer(), sa.ForeignKey("areas.id", ondelete="CASCADE"), nullable=False),
            sa.Column("product_id", sa.String(length=180), nullable=False),
            sa.Column("stac_item_id", sa.String(length=180), nullable=False),
            sa.Column("collection", sa.String(length=64), nullable=False, server_default="sentinel-2-l2a"),
            sa.Column(
                "data_source",
                sa.String(length=140),
                nullable=False,
                server_default="Copernicus Sentinel-2 L2A (CDSE STAC)",
            ),
            sa.Column("platform", sa.String(length=64), nullable=True),
            sa.Column("processing_level", sa.String(length=32), nullable=False, server_default="Level-2A"),
            sa.Column("processing_baseline", sa.String(length=24), nullable=True),
            sa.Column("mgrs_tile", sa.String(length=24), nullable=True),
            sa.Column("acquisition_date", sa.DateTime(timezone=True), nullable=False),
            sa.Column("cloud_cover", sa.Float(), nullable=False, server_default="0"),
            sa.Column("aoi_coverage_percent", sa.Float(), nullable=False, server_default="100"),
            sa.Column("spatial_resolution_m", sa.Integer(), nullable=False, server_default="10"),
            sa.Column("crs_epsg", sa.String(length=32), nullable=True),
            sa.Column("footprint_geom", SpatialGeometry("GEOMETRY", 4326), nullable=False),
            sa.Column("bbox_json", sa.JSON(), nullable=True),
            sa.Column("bands_json", sa.JSON(), nullable=False),
            sa.Column("assets_json", sa.JSON(), nullable=False),
            sa.Column("quality_info_json", sa.JSON(), nullable=False),
            sa.Column("download_status", sa.String(length=32), nullable=False, server_default="discovered"),
            sa.Column("thumbnail_url", sa.Text(), nullable=True),
            sa.Column("is_demo", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.UniqueConstraint("area_id", "product_id", name="uq_satellite_scene_area_product"),
        )
        op.create_index("ix_satellite_scenes_project_id", "satellite_scenes", ["project_id"])
        op.create_index("ix_satellite_scenes_area_id", "satellite_scenes", ["area_id"])
        op.create_index("ix_satellite_scenes_product_id", "satellite_scenes", ["product_id"])
        op.create_index("ix_satellite_scenes_acquisition_date", "satellite_scenes", ["acquisition_date"])
        op.create_index("ix_satellite_scenes_download_status", "satellite_scenes", ["download_status"])
        op.create_index("ix_sat_scenes_area_date", "satellite_scenes", ["area_id", "acquisition_date"])
        if is_postgres:
            op.create_index(
                "ix_satellite_scenes_footprint_gist", "satellite_scenes", ["footprint_geom"], postgresql_using="gist"
            )

    if "satellite_processing_jobs" not in existing_tables:
        op.create_table(
            "satellite_processing_jobs",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("job_code", sa.String(length=64), nullable=False),
            sa.Column("project_id", sa.Integer(), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
            sa.Column("area_id", sa.Integer(), sa.ForeignKey("areas.id", ondelete="CASCADE"), nullable=False),
            sa.Column("scene_ids_json", sa.JSON(), nullable=False),
            sa.Column("indices_json", sa.JSON(), nullable=False),
            sa.Column("params_json", sa.JSON(), nullable=False),
            sa.Column("params_hash", sa.String(length=64), nullable=False),
            sa.Column("algorithm_version", sa.String(length=40), nullable=False, server_default="s2-l2a-pipeline-v1"),
            sa.Column("status", sa.String(length=32), nullable=False, server_default="queued"),
            sa.Column("progress_percent", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("current_stage", sa.String(length=180), nullable=False),
            sa.Column("result_summary_json", sa.JSON(), nullable=False),
            sa.Column("error_message", sa.Text(), nullable=True),
            sa.Column("cancel_requested", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("created_by_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.UniqueConstraint("job_code", name="uq_satellite_processing_jobs_job_code"),
        )
        op.create_index("ix_satellite_processing_jobs_job_code", "satellite_processing_jobs", ["job_code"])
        op.create_index("ix_satellite_processing_jobs_project_id", "satellite_processing_jobs", ["project_id"])
        op.create_index("ix_satellite_processing_jobs_area_id", "satellite_processing_jobs", ["area_id"])
        op.create_index("ix_satellite_processing_jobs_params_hash", "satellite_processing_jobs", ["params_hash"])
        op.create_index("ix_satellite_processing_jobs_status", "satellite_processing_jobs", ["status"])

    if "derived_raster_products" not in existing_tables:
        op.create_table(
            "derived_raster_products",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("project_id", sa.Integer(), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
            sa.Column("area_id", sa.Integer(), sa.ForeignKey("areas.id", ondelete="CASCADE"), nullable=False),
            sa.Column(
                "scene_id", sa.Integer(), sa.ForeignKey("satellite_scenes.id", ondelete="CASCADE"), nullable=True
            ),
            sa.Column(
                "processing_job_id",
                sa.Integer(),
                sa.ForeignKey("satellite_processing_jobs.id", ondelete="SET NULL"),
                nullable=True,
            ),
            sa.Column(
                "analysis_run_id", sa.Integer(), sa.ForeignKey("analysis_runs.id", ondelete="CASCADE"), nullable=True
            ),
            sa.Column("product_type", sa.String(length=32), nullable=False),
            sa.Column("acquisition_date", sa.Date(), nullable=False),
            sa.Column("comparison_date", sa.Date(), nullable=True),
            sa.Column("crs", sa.String(length=32), nullable=False),
            sa.Column("wgs84_bounds_json", sa.JSON(), nullable=False),
            sa.Column("width", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("height", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("resolution_m", sa.Float(), nullable=False, server_default="10"),
            sa.Column("resampling_method", sa.String(length=32), nullable=False, server_default="native_10m"),
            sa.Column("valid_pixel_percent", sa.Float(), nullable=False, server_default="0"),
            sa.Column("cloud_masked_percent", sa.Float(), nullable=False, server_default="0"),
            sa.Column("nodata_percent", sa.Float(), nullable=False, server_default="0"),
            sa.Column("min_value", sa.Float(), nullable=True),
            sa.Column("max_value", sa.Float(), nullable=True),
            sa.Column("mean_value", sa.Float(), nullable=True),
            sa.Column("median_value", sa.Float(), nullable=True),
            sa.Column("std_value", sa.Float(), nullable=True),
            sa.Column("p10_value", sa.Float(), nullable=True),
            sa.Column("p25_value", sa.Float(), nullable=True),
            sa.Column("p75_value", sa.Float(), nullable=True),
            sa.Column("p90_value", sa.Float(), nullable=True),
            sa.Column("file_id", sa.Integer(), sa.ForeignKey("data_files.id", ondelete="CASCADE"), nullable=False),
            sa.Column("data_source", sa.String(length=160), nullable=False),
            sa.Column("processing_params_json", sa.JSON(), nullable=False),
            sa.Column("is_demo", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index("ix_derived_raster_products_project_id", "derived_raster_products", ["project_id"])
        op.create_index("ix_derived_raster_products_area_id", "derived_raster_products", ["area_id"])
        op.create_index("ix_derived_raster_products_scene_id", "derived_raster_products", ["scene_id"])
        op.create_index("ix_derived_raster_products_analysis_run_id", "derived_raster_products", ["analysis_run_id"])
        op.create_index("ix_derived_raster_products_product_type", "derived_raster_products", ["product_type"])
        op.create_index("ix_derived_raster_products_acquisition_date", "derived_raster_products", ["acquisition_date"])
        op.create_index(
            "ix_raster_area_type_date", "derived_raster_products", ["area_id", "product_type", "acquisition_date"]
        )


def downgrade() -> None:
    op.drop_table("derived_raster_products")
    op.drop_table("satellite_processing_jobs")
    op.drop_table("satellite_scenes")
    op.drop_column("areas", "monitoring_start_date")
