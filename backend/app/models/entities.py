from datetime import date, datetime
from typing import Any, Optional

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, utc_now
from app.db.spatial import SpatialGeometry
from app.models.enums import (
    AnomalyWorkflowStatus,
    DataQualityLevel,
    JobStatus,
    ProjectStatus,
    UserRole,
    ValidationStatus,
)


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    username: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    email: Mapped[Optional[str]] = mapped_column(String(128), unique=True, nullable=True)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    full_name: Mapped[str] = mapped_column(String(128), nullable=False)
    role: Mapped[str] = mapped_column(String(32), nullable=False, default=UserRole.VIEWER.value, index=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    last_login_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )


class Project(Base):
    __tablename__ = "projects"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(32), unique=True, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(180), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    region_name: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default=ProjectStatus.ACTIVE.value, index=True)
    is_demo: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_by_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )
    deleted_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    areas: Mapped[list["Area"]] = relationship("Area", back_populates="project", cascade="all, delete-orphan")
    datasets: Mapped[list["Dataset"]] = relationship("Dataset", back_populates="project")
    sample_plots: Mapped[list["SamplePlot"]] = relationship("SamplePlot", back_populates="project")
    analysis_runs: Mapped[list["AnalysisRun"]] = relationship("AnalysisRun", back_populates="project")


class Area(Base):
    __tablename__ = "areas"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    geom: Mapped[dict[str, Any]] = mapped_column(SpatialGeometry("GEOMETRY", 4326), nullable=False)
    crs: Mapped[str] = mapped_column(String(32), nullable=False, default="EPSG:4326")
    area_ha: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    bbox_json: Mapped[Optional[list[float]]] = mapped_column(JSON, nullable=True)
    is_official_boundary: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_demo: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    monitoring_start_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True, default=lambda: date(2017, 1, 1))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)

    project: Mapped["Project"] = relationship("Project", back_populates="areas")
    satellite_scenes: Mapped[list["SatelliteScene"]] = relationship(
        "SatelliteScene", back_populates="area", cascade="all, delete-orphan"
    )


class DataFile(Base):
    __tablename__ = "data_files"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    original_name: Mapped[str] = mapped_column(String(255), nullable=False)
    storage_key: Mapped[str] = mapped_column(String(255), unique=True, nullable=False, index=True)
    mime_type: Mapped[str] = mapped_column(String(120), nullable=False)
    extension: Mapped[str] = mapped_column(String(24), nullable=False)
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    checksum_sha256: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    uploaded_by_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class Dataset(Base):
    __tablename__ = "datasets"
    __table_args__ = (Index("ix_datasets_project_status", "project_id", "validation_status"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(40), unique=True, nullable=False, index=True)
    project_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("projects.id", ondelete="SET NULL"), nullable=True, index=True
    )
    area_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("areas.id", ondelete="SET NULL"), nullable=True, index=True
    )
    name: Mapped[str] = mapped_column(String(180), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    dataset_type: Mapped[str] = mapped_column(String(32), nullable=False)  # vector | raster | tabular | field_samples
    file_format: Mapped[str] = mapped_column(String(32), nullable=False)  # geojson | csv | excel | geotiff | shapefile | geopackage
    source: Mapped[str] = mapped_column(String(160), nullable=False, default="بارگذاری کارشناس")
    acquisition_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    period_label: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    file_id: Mapped[Optional[int]] = mapped_column(ForeignKey("data_files.id", ondelete="SET NULL"), nullable=True)
    crs: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    bbox_json: Mapped[Optional[list[float]]] = mapped_column(JSON, nullable=True)
    feature_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    validation_status: Mapped[str] = mapped_column(
        String(32), nullable=False, default=ValidationStatus.PENDING.value, index=True
    )
    quality_level: Mapped[str] = mapped_column(String(32), nullable=False, default=DataQualityLevel.UNKNOWN.value)
    quality_flags_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    validation_errors_json: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    extracted_records_json: Mapped[Optional[list[dict[str, Any]]]] = mapped_column(JSON, nullable=True)
    is_demo: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_by_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    deleted_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    project: Mapped[Optional["Project"]] = relationship("Project", back_populates="datasets")
    data_file: Mapped[Optional["DataFile"]] = relationship("DataFile")


class SamplePlot(Base):
    __tablename__ = "sample_plots"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    area_id: Mapped[Optional[int]] = mapped_column(ForeignKey("areas.id", ondelete="SET NULL"), nullable=True)
    dataset_id: Mapped[Optional[int]] = mapped_column(ForeignKey("datasets.id", ondelete="SET NULL"), nullable=True)
    plot_code: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    geom: Mapped[dict[str, Any]] = mapped_column(SpatialGeometry("POINT", 4326), nullable=False)
    crs: Mapped[str] = mapped_column(String(32), nullable=False, default="EPSG:4326")
    species: Mapped[str] = mapped_column(String(120), nullable=False, default="بلوط ایرانی (Quercus brantii)")
    elevation_m: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    observed_at: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    is_demo: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)

    project: Mapped["Project"] = relationship("Project", back_populates="sample_plots")
    observations: Mapped[list["FieldObservation"]] = relationship(
        "FieldObservation", back_populates="plot", cascade="all, delete-orphan"
    )


class FieldObservation(Base):
    __tablename__ = "field_observations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    plot_id: Mapped[int] = mapped_column(ForeignKey("sample_plots.id", ondelete="CASCADE"), nullable=False, index=True)
    observed_at: Mapped[date] = mapped_column(Date, nullable=False)
    canopy_condition: Mapped[str] = mapped_column(String(64), nullable=False)
    severity: Mapped[str] = mapped_column(String(32), nullable=False, default="none")
    crown_cover_percent: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    observer_name: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)

    plot: Mapped["SamplePlot"] = relationship("SamplePlot", back_populates="observations")


class AnalysisRun(Base):
    __tablename__ = "analysis_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(40), unique=True, nullable=False, index=True)
    job_id: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    area_id: Mapped[int] = mapped_column(ForeignKey("areas.id", ondelete="RESTRICT"), nullable=False, index=True)
    metric: Mapped[str] = mapped_column(String(32), nullable=False)  # NDVI | NDMI | CANOPY_CHANGE
    baseline_period: Mapped[str] = mapped_column(String(64), nullable=False)
    comparison_period: Mapped[str] = mapped_column(String(64), nullable=False)
    method: Mapped[str] = mapped_column(String(80), nullable=False, default="baseline_threshold_rule")
    version: Mapped[str] = mapped_column(String(40), nullable=False, default="baseline-rule-v1")
    input_dataset_ids_json: Mapped[list[int]] = mapped_column(JSON, nullable=False, default=list)
    params_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default=JobStatus.QUEUED.value, index=True)
    progress_percent: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    current_stage: Mapped[str] = mapped_column(String(120), nullable=False, default="در صف پردازش")
    summary_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    is_demo: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_by_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    started_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)

    project: Mapped["Project"] = relationship("Project", back_populates="analysis_runs")
    area: Mapped["Area"] = relationship("Area")
    layers: Mapped[list["AnalysisLayer"]] = relationship(
        "AnalysisLayer", back_populates="analysis_run", cascade="all, delete-orphan"
    )
    anomalies: Mapped[list["Anomaly"]] = relationship(
        "Anomaly", back_populates="analysis_run", cascade="all, delete-orphan"
    )


class AnalysisLayer(Base):
    __tablename__ = "analysis_layers"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    analysis_run_id: Mapped[int] = mapped_column(
        ForeignKey("analysis_runs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    layer_type: Mapped[str] = mapped_column(String(48), nullable=False)  # anomaly_vector | index_summary | raster_output
    crs: Mapped[str] = mapped_column(String(32), nullable=False, default="EPSG:4326")
    file_id: Mapped[Optional[int]] = mapped_column(ForeignKey("data_files.id", ondelete="SET NULL"), nullable=True)
    geojson_json: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON, nullable=True)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)

    analysis_run: Mapped["AnalysisRun"] = relationship("AnalysisRun", back_populates="layers")


class Anomaly(Base):
    __tablename__ = "anomalies"
    __table_args__ = (Index("ix_anomalies_status_priority", "status", "priority_score"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(40), unique=True, nullable=False, index=True)
    analysis_run_id: Mapped[int] = mapped_column(
        ForeignKey("analysis_runs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    area_id: Mapped[int] = mapped_column(ForeignKey("areas.id", ondelete="RESTRICT"), nullable=False, index=True)
    location_title: Mapped[str] = mapped_column(String(180), nullable=False)
    geom: Mapped[dict[str, Any]] = mapped_column(SpatialGeometry("GEOMETRY", 4326), nullable=False)
    crs: Mapped[str] = mapped_column(String(32), nullable=False, default="EPSG:4326")
    area_ha: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    metric: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    baseline_value: Mapped[float] = mapped_column(Float, nullable=False)
    comparison_value: Mapped[float] = mapped_column(Float, nullable=False)
    change_value: Mapped[float] = mapped_column(Float, nullable=False)

    # Strictly separate algorithmic signal from expert workflow status (PRD 3-4)
    algorithm_signal: Mapped[str] = mapped_column(String(48), nullable=False, default="negative_deviation")
    priority_score: Mapped[float] = mapped_column(Float, nullable=False, index=True)
    priority_label: Mapped[str] = mapped_column(String(64), nullable=False)
    priority_breakdown_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)

    metric_values_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    evidence_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    data_quality: Mapped[str] = mapped_column(String(32), nullable=False, default=DataQualityLevel.MEDIUM.value)
    data_quality_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    method_version: Mapped[str] = mapped_column(String(40), nullable=False, default="baseline-rule-v1")
    explanation: Mapped[str] = mapped_column(Text, nullable=False)
    limitations_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)

    # Expert workflow state
    status: Mapped[str] = mapped_column(
        String(32), nullable=False, default=AnomalyWorkflowStatus.NEW.value, index=True
    )
    internal_notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    is_demo: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )

    analysis_run: Mapped["AnalysisRun"] = relationship("AnalysisRun", back_populates="anomalies")
    area: Mapped["Area"] = relationship("Area")
    project: Mapped["Project"] = relationship("Project")
    review_events: Mapped[list["ReviewEvent"]] = relationship(
        "ReviewEvent", back_populates="anomaly", cascade="all, delete-orphan", order_by="ReviewEvent.created_at.desc()"
    )
    field_visits: Mapped[list["FieldVisit"]] = relationship(
        "FieldVisit", back_populates="anomaly", cascade="all, delete-orphan", order_by="FieldVisit.visit_date.desc()"
    )


class ReviewEvent(Base):
    __tablename__ = "review_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    anomaly_id: Mapped[int] = mapped_column(
        ForeignKey("anomalies.id", ondelete="CASCADE"), nullable=False, index=True
    )
    action: Mapped[str] = mapped_column(String(48), nullable=False)
    from_status: Mapped[str] = mapped_column(String(32), nullable=False)
    to_status: Mapped[str] = mapped_column(String(32), nullable=False)
    comment: Mapped[str] = mapped_column(Text, nullable=False)
    actor_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)

    anomaly: Mapped["Anomaly"] = relationship("Anomaly", back_populates="review_events")
    actor: Mapped[Optional["User"]] = relationship("User")


class FieldVisit(Base):
    __tablename__ = "field_visits"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    anomaly_id: Mapped[int] = mapped_column(
        ForeignKey("anomalies.id", ondelete="CASCADE"), nullable=False, index=True
    )
    visit_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    observer_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    observer_name: Mapped[str] = mapped_column(String(128), nullable=False)
    result: Mapped[str] = mapped_column(String(64), nullable=False)
    canopy_condition: Mapped[str] = mapped_column(String(48), nullable=False)
    severity: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    geom: Mapped[Optional[dict[str, Any]]] = mapped_column(SpatialGeometry("GEOMETRY", 4326), nullable=True)
    crs: Mapped[str] = mapped_column(String(32), nullable=False, default="EPSG:4326")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)

    anomaly: Mapped["Anomaly"] = relationship("Anomaly", back_populates="field_visits")
    observer: Mapped[Optional["User"]] = relationship("User")


class Attachment(Base):
    __tablename__ = "attachments"
    __table_args__ = (Index("ix_attachments_owner", "owner_type", "owner_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    owner_type: Mapped[str] = mapped_column(String(32), nullable=False)  # field_visit | anomaly | dataset
    owner_id: Mapped[int] = mapped_column(Integer, nullable=False)
    file_id: Mapped[int] = mapped_column(ForeignKey("data_files.id", ondelete="CASCADE"), nullable=False)
    caption: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    uploaded_by_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)

    data_file: Mapped["DataFile"] = relationship("DataFile")


class AuditLog(Base):
    __tablename__ = "audit_logs"
    __table_args__ = (Index("ix_audit_logs_entity", "entity_type", "entity_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    actor_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    actor_username: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    action: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    entity_type: Mapped[str] = mapped_column(String(48), nullable=False)
    entity_id: Mapped[str] = mapped_column(String(64), nullable=False)
    details_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    ip_address: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False, index=True)


class SatelliteScene(Base):
    __tablename__ = "satellite_scenes"
    __table_args__ = (
        UniqueConstraint("area_id", "product_id", name="uq_satellite_scene_area_product"),
        Index("ix_sat_scenes_area_date", "area_id", "acquisition_date"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    area_id: Mapped[int] = mapped_column(ForeignKey("areas.id", ondelete="CASCADE"), nullable=False, index=True)
    product_id: Mapped[str] = mapped_column(String(180), nullable=False, index=True)
    stac_item_id: Mapped[str] = mapped_column(String(180), nullable=False)
    collection: Mapped[str] = mapped_column(String(64), nullable=False, default="sentinel-2-l2a")
    data_source: Mapped[str] = mapped_column(
        String(140), nullable=False, default="Copernicus Sentinel-2 L2A (CDSE STAC)"
    )
    platform: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    processing_level: Mapped[str] = mapped_column(String(32), nullable=False, default="Level-2A")
    processing_baseline: Mapped[Optional[str]] = mapped_column(String(24), nullable=True)
    mgrs_tile: Mapped[Optional[str]] = mapped_column(String(24), nullable=True)
    acquisition_date: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    cloud_cover: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    aoi_coverage_percent: Mapped[float] = mapped_column(Float, nullable=False, default=100.0)
    spatial_resolution_m: Mapped[int] = mapped_column(Integer, nullable=False, default=10)
    crs_epsg: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    footprint_geom: Mapped[dict[str, Any]] = mapped_column(SpatialGeometry("GEOMETRY", 4326), nullable=False)
    bbox_json: Mapped[Optional[list[float]]] = mapped_column(JSON, nullable=True)
    bands_json: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    assets_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    quality_info_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    download_status: Mapped[str] = mapped_column(String(32), nullable=False, default="discovered", index=True)
    thumbnail_url: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    is_demo: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )

    area: Mapped["Area"] = relationship("Area", back_populates="satellite_scenes")
    project: Mapped["Project"] = relationship("Project")
    derived_products: Mapped[list["DerivedRasterProduct"]] = relationship(
        "DerivedRasterProduct", back_populates="scene", cascade="all, delete-orphan"
    )


class SatelliteProcessingJob(Base):
    __tablename__ = "satellite_processing_jobs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    job_code: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    area_id: Mapped[int] = mapped_column(ForeignKey("areas.id", ondelete="CASCADE"), nullable=False, index=True)
    scene_ids_json: Mapped[list[int]] = mapped_column(JSON, nullable=False, default=list)
    indices_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    params_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    params_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    algorithm_version: Mapped[str] = mapped_column(String(40), nullable=False, default="s2-l2a-pipeline-v1")
    status: Mapped[str] = mapped_column(String(32), nullable=False, default=JobStatus.QUEUED.value, index=True)
    progress_percent: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    current_stage: Mapped[str] = mapped_column(String(180), nullable=False, default="در صف پردازش")
    result_summary_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    cancel_requested: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_by_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    started_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class DerivedRasterProduct(Base):
    __tablename__ = "derived_raster_products"
    __table_args__ = (Index("ix_raster_area_type_date", "area_id", "product_type", "acquisition_date"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    area_id: Mapped[int] = mapped_column(ForeignKey("areas.id", ondelete="CASCADE"), nullable=False, index=True)
    scene_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("satellite_scenes.id", ondelete="CASCADE"), nullable=True, index=True
    )
    processing_job_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("satellite_processing_jobs.id", ondelete="SET NULL"), nullable=True
    )
    analysis_run_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("analysis_runs.id", ondelete="CASCADE"), nullable=True, index=True
    )
    product_type: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    acquisition_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    comparison_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    crs: Mapped[str] = mapped_column(String(32), nullable=False)
    wgs84_bounds_json: Mapped[list[float]] = mapped_column(JSON, nullable=False, default=list)
    width: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    height: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    resolution_m: Mapped[float] = mapped_column(Float, nullable=False, default=10.0)
    resampling_method: Mapped[str] = mapped_column(String(32), nullable=False, default="native_10m")
    valid_pixel_percent: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    cloud_masked_percent: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    nodata_percent: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    min_value: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    max_value: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    mean_value: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    median_value: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    std_value: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    p10_value: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    p25_value: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    p75_value: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    p90_value: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    file_id: Mapped[int] = mapped_column(ForeignKey("data_files.id", ondelete="CASCADE"), nullable=False)
    data_source: Mapped[str] = mapped_column(String(160), nullable=False)
    processing_params_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    is_demo: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)

    scene: Mapped[Optional["SatelliteScene"]] = relationship("SatelliteScene", back_populates="derived_products")
    data_file: Mapped["DataFile"] = relationship("DataFile")
