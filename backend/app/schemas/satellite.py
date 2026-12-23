from datetime import date, datetime
from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field


class ProviderStatusRead(BaseModel):
    primary_catalog: str
    stac_url: str
    collection: str
    connected: bool = False
    connection_status_fa: str = "نامشخص"
    checked_at: Optional[datetime] = None
    latency_ms: Optional[int] = None
    cdse_oidc_configured: bool
    cdse_s3_configured: bool
    open_cog_fallback_enabled: bool
    open_cog_stac_url: str
    active_download_mode: str
    notes_fa: str


class SatelliteSearchRequest(BaseModel):
    area_id: int
    date_from: Optional[date] = Field(default=date(2017, 1, 1))
    date_to: Optional[date] = None
    specific_date: Optional[date] = None
    months: Optional[list[int]] = Field(default=None, description="فیلتر ماه‌های سال (۱ تا ۱۲) برای پایش هم‌فصل")
    max_cloud_cover: float = Field(default=35.0, ge=0.0, le=100.0)
    min_aoi_coverage: float = Field(default=50.0, ge=1.0, le=100.0)
    product_id_query: Optional[str] = Field(default=None, max_length=180)
    processing_level: str = Field(default="Level-2A")
    resolution_m: Optional[int] = Field(default=None, description="۱۰ یا ۲۰ متر")
    sampling_mode: Literal["latest", "multi_year_balanced"] = "multi_year_balanced"
    limit: int = Field(default=60, ge=1, le=250)
    persist_results: bool = True


class SatelliteSceneRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    project_id: int
    area_id: int
    product_id: str
    stac_item_id: str
    collection: str
    data_source: str
    platform: Optional[str] = None
    processing_level: str
    processing_baseline: Optional[str] = None
    mgrs_tile: Optional[str] = None
    acquisition_date: datetime
    cloud_cover: float
    aoi_coverage_percent: float
    spatial_resolution_m: int
    crs_epsg: Optional[str] = None
    footprint_geom: dict[str, Any]
    bbox_json: Optional[list[float]] = None
    bands_json: list[dict[str, Any]] = Field(default_factory=list)
    quality_info_json: dict[str, Any] = Field(default_factory=dict)
    download_status: str
    thumbnail_url: Optional[str] = None
    processed_products: list[str] = Field(default_factory=list)
    is_demo: bool = False
    created_at: datetime


class SatelliteSearchResponse(BaseModel):
    area_id: int
    area_name: str
    catalog_source: str
    query_summary: dict[str, Any]
    total_found_raw: int
    deduplicated_count: int
    low_coverage_filtered_count: int
    saved_scenes_count: int
    scenes: list[SatelliteSceneRead]


class SatelliteProcessJobCreate(BaseModel):
    area_id: int
    scene_ids: list[int] = Field(..., min_length=1, max_length=50)
    indices: list[Literal["RGB", "FALSE_COLOR", "NDVI", "NDMI", "NDRE"]] = Field(
        default_factory=lambda: ["RGB", "FALSE_COLOR", "NDVI", "NDMI", "NDRE"]
    )
    cloud_mask_enabled: bool = True
    cloud_probability_threshold: int = Field(default=40, ge=10, le=95)
    resampling_method: Literal["bilinear", "nearest", "cubic"] = "bilinear"
    force_reprocess: bool = False


class SatelliteProcessJobRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    job_code: str
    project_id: int
    area_id: int
    scene_ids_json: list[int]
    indices_json: list[str]
    params_json: dict[str, Any]
    algorithm_version: str
    status: str
    progress_percent: int
    current_stage: str
    result_summary_json: dict[str, Any]
    error_message: Optional[str] = None
    cancel_requested: bool
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    created_at: datetime


class DerivedRasterProductRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    project_id: int
    area_id: int
    scene_id: Optional[int] = None
    scene_product_id: Optional[str] = None
    processing_job_id: Optional[int] = None
    analysis_run_id: Optional[int] = None
    product_type: str
    acquisition_date: date
    comparison_date: Optional[date] = None
    crs: str
    wgs84_bounds_json: list[float]
    width: int
    height: int
    resolution_m: float
    resampling_method: str
    valid_pixel_percent: float
    cloud_masked_percent: float
    nodata_percent: float
    min_value: Optional[float] = None
    max_value: Optional[float] = None
    mean_value: Optional[float] = None
    median_value: Optional[float] = None
    std_value: Optional[float] = None
    p10_value: Optional[float] = None
    p25_value: Optional[float] = None
    p75_value: Optional[float] = None
    p90_value: Optional[float] = None
    file_id: int
    tile_url_template: str = ""
    data_source: str
    processing_params_json: dict[str, Any]
    is_demo: bool = False
    created_at: datetime


class PixelInspectResponse(BaseModel):
    lon: float
    lat: float
    inside_aoi: bool
    scene_id: Optional[int] = None
    product_id: Optional[str] = None
    acquisition_date: Optional[date] = None
    pixel_status: str  # valid | cloud_masked | nodata | outside_aoi | no_raster
    scl_class: Optional[int] = None
    scl_label_fa: Optional[str] = None
    values: dict[str, Optional[float]] = Field(default_factory=dict)
    comparison: Optional[dict[str, Any]] = None


class TimelineObservationPoint(BaseModel):
    scene_id: int
    product_id: str
    acquisition_date: date
    cloud_cover_scene: float
    aoi_coverage_percent: float
    download_status: str
    is_processed: bool
    valid_pixel_percent: Optional[float] = None
    cloud_masked_percent: Optional[float] = None
    ndvi_median: Optional[float] = None
    ndvi_p25: Optional[float] = None
    ndvi_p75: Optional[float] = None
    ndmi_median: Optional[float] = None
    ndmi_p25: Optional[float] = None
    ndmi_p75: Optional[float] = None
    ndre_median: Optional[float] = None
    ndre_p25: Optional[float] = None
    ndre_p75: Optional[float] = None
    rgb_product_id: Optional[int] = None
    false_color_product_id: Optional[int] = None
    ndvi_product_id: Optional[int] = None
    ndmi_product_id: Optional[int] = None
    ndre_product_id: Optional[int] = None


class TimelineAggregatedPeriod(BaseModel):
    period_key: str
    period_label_fa: str
    year: int
    season: str
    status: Literal["valid", "low_quality", "insufficient_data", "missing"]
    valid_observations_count: int
    total_discovered_scenes: int
    mean_cloud_cover: Optional[float] = None
    mean_valid_pixel_percent: Optional[float] = None
    ndvi_median: Optional[float] = None
    ndmi_median: Optional[float] = None
    ndre_median: Optional[float] = None
    baseline_ndvi: Optional[float] = None
    baseline_ndmi: Optional[float] = None
    baseline_ndre: Optional[float] = None
    delta_ndvi: Optional[float] = None
    delta_ndmi: Optional[float] = None
    delta_ndre: Optional[float] = None
    value_type_fa: str = "میانه پیکسل‌های معتبر محدوده"
    representative_scene_id: Optional[int] = None
    observation_dates: list[date] = Field(default_factory=list)
    scene_product_ids: list[str] = Field(default_factory=list)
    quality_note_fa: str


class AreaTimelineResponse(BaseModel):
    area_id: int
    area_name: str
    project_id: int
    project_name: str
    area_ha: float
    is_demo: bool
    monitoring_start_date: Optional[date] = None
    date_from: date
    date_to: date
    season_filter: str
    baseline_years: list[int]
    baseline_summary: dict[str, Optional[float]]
    has_ndre_data: bool
    total_discovered_scenes: int
    total_processed_scenes: int
    observations: list[TimelineObservationPoint]
    aggregated_periods: list[TimelineAggregatedPeriod]
    data_availability_message: Optional[str] = None


class RasterAnomalyAnalysisCreate(BaseModel):
    project_id: int
    area_id: int
    indices: list[Literal["NDVI", "NDMI", "NDRE"]] = Field(default_factory=lambda: ["NDVI", "NDMI", "NDRE"])
    baseline_date_from: date
    baseline_date_to: date
    comparison_date_from: date
    comparison_date_to: date
    same_season_only: bool = True
    ndvi_drop_threshold: float = Field(default=-0.08, ge=-0.8, le=-0.02)
    ndmi_drop_threshold: float = Field(default=-0.07, ge=-0.8, le=-0.02)
    ndre_drop_threshold: float = Field(default=-0.06, ge=-0.8, le=-0.02)
    min_valid_pixel_percent: float = Field(default=25.0, ge=5.0, le=95.0)
    min_patch_area_ha: float = Field(default=0.15, ge=0.04, le=50.0)
    description: Optional[str] = Field(default=None, max_length=2000)
