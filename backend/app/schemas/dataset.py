from datetime import date, datetime
from typing import Any, Optional

from pydantic import BaseModel, ConfigDict, Field


class DataFileRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    original_name: str
    mime_type: str
    extension: str
    size_bytes: int
    checksum_sha256: str
    created_at: datetime


class DatasetUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=2, max_length=180)
    description: Optional[str] = Field(default=None, max_length=3000)
    project_id: Optional[int] = None
    area_id: Optional[int] = None
    source: Optional[str] = Field(default=None, max_length=160)
    period_label: Optional[str] = Field(default=None, max_length=64)


class DatasetRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    project_id: Optional[int] = None
    area_id: Optional[int] = None
    name: str
    description: Optional[str] = None
    dataset_type: str
    file_format: str
    source: str
    acquisition_date: Optional[date] = None
    period_label: Optional[str] = None
    file_id: Optional[int] = None
    crs: Optional[str] = None
    bbox_json: Optional[list[float]] = None
    feature_count: int
    validation_status: str
    quality_level: str
    quality_flags_json: list[str]
    validation_errors_json: list[dict[str, Any]]
    metadata_json: dict[str, Any]
    is_demo: bool
    created_by_id: Optional[int] = None
    created_at: datetime
    data_file: Optional[DataFileRead] = None


class DatasetDetailRead(DatasetRead):
    sample_records: list[dict[str, Any]] = Field(default_factory=list)
