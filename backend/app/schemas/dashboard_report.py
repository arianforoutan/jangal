from datetime import datetime
from enum import Enum
from typing import Any, Optional

from pydantic import BaseModel, Field

from app.schemas.analysis import AnalysisRunRead
from app.schemas.map import MapAnomalyItem, MapAreaItem


class RecentActivityItem(BaseModel):
    id: int
    actor_username: Optional[str] = None
    action: str
    entity_type: str
    entity_id: str
    timestamp: datetime
    details_json: dict[str, Any] = Field(default_factory=dict)


class DashboardSummaryResponse(BaseModel):
    projects_count: int
    areas_count: int
    datasets_count: int
    anomalies_count: int
    pending_review_count: int
    field_visits_count: int
    has_demo_data: bool = False
    status_breakdown: dict[str, int] = Field(default_factory=dict)
    recent_activities: list[RecentActivityItem] = Field(default_factory=list)
    recent_analyses: list[AnalysisRunRead] = Field(default_factory=list)
    summary_areas: list[MapAreaItem] = Field(default_factory=list)
    summary_anomalies: list[MapAnomalyItem] = Field(default_factory=list)


class ReportType(str, Enum):
    PROJECT_SUMMARY = "project_summary"
    ANOMALIES = "anomalies"
    REVIEW_STATUS = "review_status"
    FIELD_VISITS = "field_visits"


class ExportFormat(str, Enum):
    CSV = "csv"
    EXCEL = "xlsx"
    GEOJSON = "geojson"


class ReportExportRequest(BaseModel):
    report_type: ReportType = ReportType.ANOMALIES
    export_format: ExportFormat = ExportFormat.EXCEL
    project_id: Optional[int] = None


class ReportsOverviewResponse(BaseModel):
    generated_at: datetime
    disclaimer: str
    project_summary: list[dict[str, Any]]
    anomalies_report: list[dict[str, Any]]
    review_status_report: list[dict[str, Any]]
    field_visits_report: list[dict[str, Any]]
