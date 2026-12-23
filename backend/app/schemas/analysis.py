from datetime import datetime
from typing import Any, Optional

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import MetricType


class AnalysisRunCreate(BaseModel):
    project_id: int
    area_id: int
    input_dataset_ids: list[int] = Field(..., min_length=1)
    metric: MetricType = MetricType.NDMI
    baseline_period: str = Field(..., min_length=4, max_length=64)
    comparison_period: str = Field(..., min_length=4, max_length=64)
    change_threshold: float = Field(default=-0.10, ge=-0.95, le=0.0)
    severe_threshold: float = Field(default=-0.20, ge=-0.99, le=0.0)
    max_cloud_cover: float = Field(default=50.0, ge=5.0, le=100.0)
    description: Optional[str] = Field(default=None, max_length=2000)
    is_demo: bool = False


class AnalysisLayerRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    analysis_run_id: int
    name: str
    layer_type: str
    crs: str
    file_id: Optional[int] = None
    geojson_json: Optional[dict[str, Any]] = None
    metadata_json: dict[str, Any]
    created_at: datetime


class AnalysisRunRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    job_id: str
    project_id: int
    area_id: int
    metric: str
    baseline_period: str
    comparison_period: str
    method: str
    version: str
    input_dataset_ids_json: list[int]
    params_json: dict[str, Any]
    description: Optional[str] = None
    status: str
    progress_percent: int
    current_stage: str
    summary_json: dict[str, Any]
    error_message: Optional[str] = None
    is_demo: bool
    created_by_id: Optional[int] = None
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    created_at: datetime


class AnalysisRunDetailRead(AnalysisRunRead):
    layers: list[AnalysisLayerRead] = Field(default_factory=list)


class JobStatusRead(BaseModel):
    job_id: str
    analysis_run_id: int
    analysis_code: str
    status: str
    progress_percent: int
    current_stage: str
    method_version: str
    error_message: Optional[str] = None
    summary_json: dict[str, Any] = Field(default_factory=dict)
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    created_at: datetime
