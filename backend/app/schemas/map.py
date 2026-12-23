from datetime import date, datetime
from typing import Any, Optional

from pydantic import BaseModel, Field


class MapAreaItem(BaseModel):
    id: int
    project_id: int
    project_name: str
    name: str
    area_ha: float
    crs: str
    is_official_boundary: bool
    is_demo: bool
    geom: dict[str, Any]


class MapSamplePlotItem(BaseModel):
    id: int
    project_id: int
    plot_code: str
    species: str
    elevation_m: Optional[float] = None
    observed_at: Optional[date] = None
    latest_canopy_condition: Optional[str] = None
    latest_severity: Optional[str] = None
    is_demo: bool
    geom: dict[str, Any]


class MapAnomalyItem(BaseModel):
    id: int
    code: str
    analysis_run_id: int
    project_id: int
    area_id: int
    area_name: str
    location_title: str
    area_ha: float
    metric: str
    baseline_value: float
    comparison_value: float
    change_value: float
    priority_score: float
    priority_label: str
    data_quality: str
    status: str
    method_version: str
    explanation: str
    limitations: list[str]
    is_demo: bool
    created_at: datetime
    geom: dict[str, Any]


class MapAnalysisLayerItem(BaseModel):
    id: int
    analysis_run_id: int
    analysis_code: str
    name: str
    layer_type: str
    crs: str
    geojson_json: Optional[dict[str, Any]] = None


class MapLayersResponse(BaseModel):
    has_demo_data: bool = False
    areas: list[MapAreaItem] = Field(default_factory=list)
    sample_plots: list[MapSamplePlotItem] = Field(default_factory=list)
    anomalies: list[MapAnomalyItem] = Field(default_factory=list)
    analysis_layers: list[MapAnalysisLayerItem] = Field(default_factory=list)
