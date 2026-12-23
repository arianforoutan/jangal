from datetime import date
from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models.entities import User
from app.schemas.map import MapLayersResponse
from app.services.map_service import get_map_layers

router = APIRouter(prefix="/map", tags=["Monitoring Map"])


@router.get("/layers", response_model=MapLayersResponse, summary="دریافت لایه‌های مکانی، قطعات نمونه و ناهنجاری‌ها برای نقشه")
def read_map_layers(
    project_id: Optional[int] = Query(default=None),
    area_id: Optional[int] = Query(default=None),
    include_demo: bool = Query(default=False),
    status: Optional[str] = Query(default=None),
    metric: Optional[str] = Query(default=None),
    date_from: Optional[date] = Query(default=None),
    date_to: Optional[date] = Query(default=None),
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> MapLayersResponse:
    return get_map_layers(
        db,
        project_id=project_id,
        area_id=area_id,
        include_demo=include_demo,
        status=status,
        metric=metric,
        date_from=date_from,
        date_to=date_to,
    )
