"""Initial schema for Zagros Oak Decline Monitoring Decision-Support MVP

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-12-11 10:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

from app.db.spatial import SpatialGeometry

revision: str = "0001_initial_schema"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    is_postgres = bind.dialect.name == "postgresql"

    if is_postgres:
        op.execute("CREATE EXTENSION IF NOT EXISTS postgis")

    op.create_table(
        "users",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("username", sa.String(length=64), nullable=False),
        sa.Column("email", sa.String(length=128), nullable=True),
        sa.Column("password_hash", sa.String(length=255), nullable=False),
        sa.Column("full_name", sa.String(length=128), nullable=False),
        sa.Column("role", sa.String(length=32), nullable=False, server_default="viewer"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("last_login_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("username", name="uq_users_username"),
        sa.UniqueConstraint("email", name="uq_users_email"),
    )
    op.create_index("ix_users_username", "users", ["username"])
    op.create_index("ix_users_role", "users", ["role"])

    op.create_table(
        "projects",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("code", sa.String(length=32), nullable=False),
        sa.Column("name", sa.String(length=180), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("region_name", sa.String(length=120), nullable=True),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="active"),
        sa.Column("is_demo", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_by_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("code", name="uq_projects_code"),
    )
    op.create_index("ix_projects_code", "projects", ["code"])
    op.create_index("ix_projects_status", "projects", ["status"])

    op.create_table(
        "areas",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("project_id", sa.Integer(), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("geom", SpatialGeometry("GEOMETRY", 4326), nullable=False),
        sa.Column("crs", sa.String(length=32), nullable=False, server_default="EPSG:4326"),
        sa.Column("area_ha", sa.Float(), nullable=False, server_default="0"),
        sa.Column("bbox_json", sa.JSON(), nullable=True),
        sa.Column("is_official_boundary", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("is_demo", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_areas_project_id", "areas", ["project_id"])
    if is_postgres:
        op.create_index("ix_areas_geom_gist", "areas", ["geom"], postgresql_using="gist")

    op.create_table(
        "data_files",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("original_name", sa.String(length=255), nullable=False),
        sa.Column("storage_key", sa.String(length=255), nullable=False),
        sa.Column("mime_type", sa.String(length=120), nullable=False),
        sa.Column("extension", sa.String(length=24), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("checksum_sha256", sa.String(length=64), nullable=False),
        sa.Column("uploaded_by_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("storage_key", name="uq_data_files_storage_key"),
    )
    op.create_index("ix_data_files_storage_key", "data_files", ["storage_key"])
    op.create_index("ix_data_files_checksum_sha256", "data_files", ["checksum_sha256"])

    op.create_table(
        "datasets",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("code", sa.String(length=40), nullable=False),
        sa.Column("project_id", sa.Integer(), sa.ForeignKey("projects.id", ondelete="SET NULL"), nullable=True),
        sa.Column("area_id", sa.Integer(), sa.ForeignKey("areas.id", ondelete="SET NULL"), nullable=True),
        sa.Column("name", sa.String(length=180), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("dataset_type", sa.String(length=32), nullable=False),
        sa.Column("file_format", sa.String(length=32), nullable=False),
        sa.Column("source", sa.String(length=160), nullable=False),
        sa.Column("acquisition_date", sa.Date(), nullable=True),
        sa.Column("period_label", sa.String(length=64), nullable=True),
        sa.Column("file_id", sa.Integer(), sa.ForeignKey("data_files.id", ondelete="SET NULL"), nullable=True),
        sa.Column("crs", sa.String(length=64), nullable=True),
        sa.Column("bbox_json", sa.JSON(), nullable=True),
        sa.Column("feature_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("validation_status", sa.String(length=32), nullable=False, server_default="pending"),
        sa.Column("quality_level", sa.String(length=32), nullable=False, server_default="unknown"),
        sa.Column("quality_flags_json", sa.JSON(), nullable=False),
        sa.Column("validation_errors_json", sa.JSON(), nullable=False),
        sa.Column("metadata_json", sa.JSON(), nullable=False),
        sa.Column("extracted_records_json", sa.JSON(), nullable=True),
        sa.Column("is_demo", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_by_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("code", name="uq_datasets_code"),
    )
    op.create_index("ix_datasets_code", "datasets", ["code"])
    op.create_index("ix_datasets_project_id", "datasets", ["project_id"])
    op.create_index("ix_datasets_area_id", "datasets", ["area_id"])
    op.create_index("ix_datasets_validation_status", "datasets", ["validation_status"])
    op.create_index("ix_datasets_project_status", "datasets", ["project_id", "validation_status"])

    op.create_table(
        "sample_plots",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("project_id", sa.Integer(), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("area_id", sa.Integer(), sa.ForeignKey("areas.id", ondelete="SET NULL"), nullable=True),
        sa.Column("dataset_id", sa.Integer(), sa.ForeignKey("datasets.id", ondelete="SET NULL"), nullable=True),
        sa.Column("plot_code", sa.String(length=64), nullable=False),
        sa.Column("geom", SpatialGeometry("POINT", 4326), nullable=False),
        sa.Column("crs", sa.String(length=32), nullable=False, server_default="EPSG:4326"),
        sa.Column("species", sa.String(length=120), nullable=False),
        sa.Column("elevation_m", sa.Float(), nullable=True),
        sa.Column("observed_at", sa.Date(), nullable=True),
        sa.Column("is_demo", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_sample_plots_project_id", "sample_plots", ["project_id"])
    op.create_index("ix_sample_plots_plot_code", "sample_plots", ["plot_code"])
    if is_postgres:
        op.create_index("ix_sample_plots_geom_gist", "sample_plots", ["geom"], postgresql_using="gist")

    op.create_table(
        "field_observations",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("plot_id", sa.Integer(), sa.ForeignKey("sample_plots.id", ondelete="CASCADE"), nullable=False),
        sa.Column("observed_at", sa.Date(), nullable=False),
        sa.Column("canopy_condition", sa.String(length=64), nullable=False),
        sa.Column("severity", sa.String(length=32), nullable=False, server_default="none"),
        sa.Column("crown_cover_percent", sa.Float(), nullable=True),
        sa.Column("observer_name", sa.String(length=120), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_field_observations_plot_id", "field_observations", ["plot_id"])

    op.create_table(
        "analysis_runs",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("code", sa.String(length=40), nullable=False),
        sa.Column("job_id", sa.String(length=64), nullable=False),
        sa.Column("project_id", sa.Integer(), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("area_id", sa.Integer(), sa.ForeignKey("areas.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("metric", sa.String(length=32), nullable=False),
        sa.Column("baseline_period", sa.String(length=64), nullable=False),
        sa.Column("comparison_period", sa.String(length=64), nullable=False),
        sa.Column("method", sa.String(length=80), nullable=False),
        sa.Column("version", sa.String(length=40), nullable=False),
        sa.Column("input_dataset_ids_json", sa.JSON(), nullable=False),
        sa.Column("params_json", sa.JSON(), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="queued"),
        sa.Column("progress_percent", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("current_stage", sa.String(length=120), nullable=False),
        sa.Column("summary_json", sa.JSON(), nullable=False),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("is_demo", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_by_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("code", name="uq_analysis_runs_code"),
        sa.UniqueConstraint("job_id", name="uq_analysis_runs_job_id"),
    )
    op.create_index("ix_analysis_runs_code", "analysis_runs", ["code"])
    op.create_index("ix_analysis_runs_job_id", "analysis_runs", ["job_id"])
    op.create_index("ix_analysis_runs_project_id", "analysis_runs", ["project_id"])
    op.create_index("ix_analysis_runs_area_id", "analysis_runs", ["area_id"])
    op.create_index("ix_analysis_runs_status", "analysis_runs", ["status"])

    op.create_table(
        "analysis_layers",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column(
            "analysis_run_id", sa.Integer(), sa.ForeignKey("analysis_runs.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("layer_type", sa.String(length=48), nullable=False),
        sa.Column("crs", sa.String(length=32), nullable=False, server_default="EPSG:4326"),
        sa.Column("file_id", sa.Integer(), sa.ForeignKey("data_files.id", ondelete="SET NULL"), nullable=True),
        sa.Column("geojson_json", sa.JSON(), nullable=True),
        sa.Column("metadata_json", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_analysis_layers_analysis_run_id", "analysis_layers", ["analysis_run_id"])

    op.create_table(
        "anomalies",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("code", sa.String(length=40), nullable=False),
        sa.Column(
            "analysis_run_id", sa.Integer(), sa.ForeignKey("analysis_runs.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("project_id", sa.Integer(), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("area_id", sa.Integer(), sa.ForeignKey("areas.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("location_title", sa.String(length=180), nullable=False),
        sa.Column("geom", SpatialGeometry("GEOMETRY", 4326), nullable=False),
        sa.Column("crs", sa.String(length=32), nullable=False, server_default="EPSG:4326"),
        sa.Column("area_ha", sa.Float(), nullable=False, server_default="0"),
        sa.Column("metric", sa.String(length=32), nullable=False),
        sa.Column("baseline_value", sa.Float(), nullable=False),
        sa.Column("comparison_value", sa.Float(), nullable=False),
        sa.Column("change_value", sa.Float(), nullable=False),
        sa.Column("algorithm_signal", sa.String(length=48), nullable=False),
        sa.Column("priority_score", sa.Float(), nullable=False),
        sa.Column("priority_label", sa.String(length=64), nullable=False),
        sa.Column("priority_breakdown_json", sa.JSON(), nullable=False),
        sa.Column("metric_values_json", sa.JSON(), nullable=False),
        sa.Column("evidence_json", sa.JSON(), nullable=False),
        sa.Column("data_quality", sa.String(length=32), nullable=False),
        sa.Column("data_quality_json", sa.JSON(), nullable=False),
        sa.Column("method_version", sa.String(length=40), nullable=False),
        sa.Column("explanation", sa.Text(), nullable=False),
        sa.Column("limitations_json", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="new"),
        sa.Column("internal_notes", sa.Text(), nullable=True),
        sa.Column("is_demo", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("code", name="uq_anomalies_code"),
    )
    op.create_index("ix_anomalies_code", "anomalies", ["code"])
    op.create_index("ix_anomalies_analysis_run_id", "anomalies", ["analysis_run_id"])
    op.create_index("ix_anomalies_project_id", "anomalies", ["project_id"])
    op.create_index("ix_anomalies_area_id", "anomalies", ["area_id"])
    op.create_index("ix_anomalies_metric", "anomalies", ["metric"])
    op.create_index("ix_anomalies_priority_score", "anomalies", ["priority_score"])
    op.create_index("ix_anomalies_status", "anomalies", ["status"])
    op.create_index("ix_anomalies_status_priority", "anomalies", ["status", "priority_score"])
    if is_postgres:
        op.create_index("ix_anomalies_geom_gist", "anomalies", ["geom"], postgresql_using="gist")

    op.create_table(
        "review_events",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("anomaly_id", sa.Integer(), sa.ForeignKey("anomalies.id", ondelete="CASCADE"), nullable=False),
        sa.Column("action", sa.String(length=48), nullable=False),
        sa.Column("from_status", sa.String(length=32), nullable=False),
        sa.Column("to_status", sa.String(length=32), nullable=False),
        sa.Column("comment", sa.Text(), nullable=False),
        sa.Column("actor_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_review_events_anomaly_id", "review_events", ["anomaly_id"])

    op.create_table(
        "field_visits",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("anomaly_id", sa.Integer(), sa.ForeignKey("anomalies.id", ondelete="CASCADE"), nullable=False),
        sa.Column("visit_date", sa.Date(), nullable=False),
        sa.Column("observer_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("observer_name", sa.String(length=128), nullable=False),
        sa.Column("result", sa.String(length=64), nullable=False),
        sa.Column("canopy_condition", sa.String(length=48), nullable=False),
        sa.Column("severity", sa.String(length=32), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("geom", SpatialGeometry("GEOMETRY", 4326), nullable=True),
        sa.Column("crs", sa.String(length=32), nullable=False, server_default="EPSG:4326"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_field_visits_anomaly_id", "field_visits", ["anomaly_id"])
    op.create_index("ix_field_visits_visit_date", "field_visits", ["visit_date"])
    if is_postgres:
        op.create_index("ix_field_visits_geom_gist", "field_visits", ["geom"], postgresql_using="gist")

    op.create_table(
        "attachments",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("owner_type", sa.String(length=32), nullable=False),
        sa.Column("owner_id", sa.Integer(), nullable=False),
        sa.Column("file_id", sa.Integer(), sa.ForeignKey("data_files.id", ondelete="CASCADE"), nullable=False),
        sa.Column("caption", sa.String(length=255), nullable=True),
        sa.Column("uploaded_by_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_attachments_owner", "attachments", ["owner_type", "owner_id"])

    op.create_table(
        "audit_logs",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("actor_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("actor_username", sa.String(length=64), nullable=True),
        sa.Column("action", sa.String(length=64), nullable=False),
        sa.Column("entity_type", sa.String(length=48), nullable=False),
        sa.Column("entity_id", sa.String(length=64), nullable=False),
        sa.Column("details_json", sa.JSON(), nullable=False),
        sa.Column("ip_address", sa.String(length=64), nullable=True),
        sa.Column("timestamp", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_audit_logs_actor_id", "audit_logs", ["actor_id"])
    op.create_index("ix_audit_logs_action", "audit_logs", ["action"])
    op.create_index("ix_audit_logs_timestamp", "audit_logs", ["timestamp"])
    op.create_index("ix_audit_logs_entity", "audit_logs", ["entity_type", "entity_id"])


def downgrade() -> None:
    op.drop_table("audit_logs")
    op.drop_table("attachments")
    op.drop_table("field_visits")
    op.drop_table("review_events")
    op.drop_table("anomalies")
    op.drop_table("analysis_layers")
    op.drop_table("analysis_runs")
    op.drop_table("field_observations")
    op.drop_table("sample_plots")
    op.drop_table("datasets")
    op.drop_table("data_files")
    op.drop_table("areas")
    op.drop_table("projects")
    op.drop_table("users")
