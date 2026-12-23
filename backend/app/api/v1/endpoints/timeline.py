from datetime import date
from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models.entities import User
from app.schemas.satellite import AreaTimelineResponse
from app.services.timeline_service import build_area_timeline

router = APIRouter(prefix="/timeline", tags=["Area Time-Series Timeline"])


@router.get(
    "/areas/{area_id}",
    response_model=AreaTimelineResponse,
    summary="تایم‌لاین واقعی سری زمانی شاخص‌ها و مقایسه هم‌فصل با خط مبنا برای یک محدوده مطالعاتی",
)
def read_area_timeline(
    area_id: int,
    date_from: Optional[date] = Query(default=None),
    date_to: Optional[date] = Query(default=None),
    season_filter: str = Query(default="all", description="all | spring | summer | autumn | winter"),
    baseline_years: Optional[str] = Query(
        default=None, description="سال‌های خط مبنا با کاما، مثلاً 2019,2020,2021"
    ),
    min_valid_pixel_percent: float = Query(default=25.0, ge=5.0, le=95.0),
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AreaTimelineResponse:
    parsed_years: Optional[list[int]] = None
    if baseline_years and baseline_years.strip():
        yrs: list[int] = []
        for tok in baseline_years.split(","):
            t = tok.strip()
            if t.isdigit():
                yrs.append(int(t))
        if yrs:
            parsed_years = yrs

    return build_area_timeline(
        db,
        area_id=area_id,
        date_from=date_from,
        date_to=date_to,
        season_filter=season_filter,
        baseline_years=parsed_years,
        min_valid_pixel_percent=min_valid_pixel_percent,
    )
