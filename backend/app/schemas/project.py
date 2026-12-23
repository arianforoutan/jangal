from datetime import date, datetime
from typing import Any, Optional

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import ProjectStatus


class AreaCreate(BaseModel):
    name: str = Field(..., min_length=2, max_length=160)
    description: Optional[str] = Field(default=None, max_length=2000)
    geom: dict[str, Any]
    crs: str = Field(default="EPSG:4326", max_length=32)
    is_official_boundary: bool = False
    is_demo: bool = False
    monitoring_start_date: Optional[date] = Field(default=date(2017, 1, 1))


class AreaUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=2, max_length=160)
    description: Optional[str] = Field(default=None, max_length=2000)
    geom: Optional[dict[str, Any]] = None
    crs: str = Field(default="EPSG:4326", max_length=32)
    is_official_boundary: Optional[bool] = None
    monitoring_start_date: Optional[date] = None


class AreaRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    project_id: int
    project_name: Optional[str] = None
    name: str
    description: Optional[str] = None
    geom: dict[str, Any]
    crs: str
    area_ha: float
    bbox_json: Optional[list[float]] = None
    is_official_boundary: bool
    is_demo: bool
    monitoring_start_date: Optional[date] = None
    scenes_count: int = 0
    processed_scenes_count: int = 0
    created_at: datetime


class ProjectCreate(BaseModel):
    name: str = Field(..., min_length=2, max_length=180)
    code: Optional[str] = Field(default=None, max_length=32)
    region_name: Optional[str] = Field(default=None, max_length=120)
    description: Optional[str] = Field(default=None, max_length=4000)
    status: ProjectStatus = ProjectStatus.ACTIVE
    is_demo: bool = False


class ProjectUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=2, max_length=180)
    region_name: Optional[str] = Field(default=None, max_length=120)
    description: Optional[str] = Field(default=None, max_length=4000)
    status: Optional[ProjectStatus] = None


class ProjectRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    name: str
    description: Optional[str] = None
    region_name: Optional[str] = None
    status: str
    is_demo: bool
    created_by_id: Optional[int] = None
    created_at: datetime
    updated_at: datetime
    areas_count: int = 0
    datasets_count: int = 0
    anomalies_count: int = 0


class ProjectDetailRead(ProjectRead):
    areas: list[AreaRead] = Field(default_factory=list)
