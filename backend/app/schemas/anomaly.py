from datetime import date, datetime
from typing import Any, Optional

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import CanopyCondition, FieldVisitResult, ReviewActionType, SeverityLevel
from app.schemas.dataset import DataFileRead


class AttachmentRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    owner_type: str
    owner_id: int
    file_id: int
    caption: Optional[str] = None
    created_at: datetime
    data_file: Optional[DataFileRead] = None


class ReviewActionCreate(BaseModel):
    action: ReviewActionType
    comment: str = Field(..., min_length=2, max_length=3000)
    internal_notes: Optional[str] = Field(default=None, max_length=3000)


class ReviewEventRead(BaseModel):
    id: int
    anomaly_id: int
    action: str
    from_status: str
    to_status: str
    comment: str
    actor_id: Optional[int] = None
    actor_name: Optional[str] = None
    created_at: datetime


class FieldVisitCreate(BaseModel):
    visit_date: date
    observer_name: str = Field(..., min_length=2, max_length=128)
    result: FieldVisitResult
    canopy_condition: CanopyCondition
    severity: Optional[SeverityLevel] = None
    notes: Optional[str] = Field(default=None, max_length=4000)
    geom: Optional[dict[str, Any]] = None
    crs: str = Field(default="EPSG:4326", max_length=32)


class FieldVisitRead(BaseModel):
    id: int
    anomaly_id: int
    anomaly_code: Optional[str] = None
    location_title: Optional[str] = None
    visit_date: date
    observer_id: Optional[int] = None
    observer_name: str
    result: str
    canopy_condition: str
    severity: Optional[str] = None
    notes: Optional[str] = None
    geom: Optional[dict[str, Any]] = None
    crs: str
    created_at: datetime
    attachments: list[AttachmentRead] = Field(default_factory=list)


class AnomalyListItem(BaseModel):
    id: int
    code: str
    analysis_run_id: int
    analysis_code: str
    project_id: int
    project_name: str
    area_id: int
    area_name: str
    location_title: str
    area_ha: float
    metric: str
    baseline_value: float
    comparison_value: float
    change_value: float
    algorithm_signal: str
    priority_score: float
    priority_label: str
    data_quality: str
    method_version: str
    status: str
    is_demo: bool
    created_at: datetime
    updated_at: datetime


class PaginatedAnomaliesResponse(BaseModel):
    items: list[AnomalyListItem]
    total: int
    page: int
    page_size: int
    total_pages: int


class AnomalyDetailRead(AnomalyListItem):
    geom: dict[str, Any]
    area_geom: Optional[dict[str, Any]] = None
    area_total_ha: Optional[float] = None
    crs: str
    priority_breakdown_json: dict[str, Any]
    metric_values_json: dict[str, Any]
    evidence_json: dict[str, Any]
    data_quality_json: dict[str, Any]
    explanation: str
    limitations_json: list[str]
    internal_notes: Optional[str] = None
    review_events: list[ReviewEventRead] = Field(default_factory=list)
    field_visits: list[FieldVisitRead] = Field(default_factory=list)
