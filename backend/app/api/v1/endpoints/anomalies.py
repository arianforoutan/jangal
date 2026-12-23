from typing import Optional

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy.orm import Session

from app.api.deps import get_client_ip, get_current_user, require_roles
from app.db.session import get_db
from app.models.entities import User
from app.models.enums import UserRole
from app.schemas.anomaly import (
    AnomalyDetailRead,
    FieldVisitCreate,
    FieldVisitRead,
    PaginatedAnomaliesResponse,
    ReviewActionCreate,
)
from app.services.anomaly_service import (
    apply_expert_review_action,
    create_field_visit,
    get_anomaly_detail,
    list_anomalies_paginated,
)

router = APIRouter(prefix="/anomalies", tags=["Anomalies & Expert Workflow"])


@router.get("", response_model=PaginatedAnomaliesResponse, summary="فهرست ناهنجاری‌ها با فیلتر، مرتب‌سازی و صفحه‌بندی")
def read_anomalies(
    project_id: Optional[int] = Query(default=None),
    area_id: Optional[int] = Query(default=None),
    include_demo: bool = Query(default=False),
    status: Optional[str] = Query(default=None),
    metric: Optional[str] = Query(default=None),
    data_quality: Optional[str] = Query(default=None),
    search: Optional[str] = Query(default=None),
    sort_by: str = Query(default="priority_score"),
    sort_order: str = Query(default="desc"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=15, ge=1, le=100),
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> PaginatedAnomaliesResponse:
    return list_anomalies_paginated(
        db,
        project_id=project_id,
        area_id=area_id,
        include_demo=include_demo,
        status=status,
        metric=metric,
        data_quality=data_quality,
        search=search,
        sort_by=sort_by,
        sort_order=sort_order,
        page=page,
        page_size=page_size,
    )


@router.get("/{anomaly_id}", response_model=AnomalyDetailRead, summary="جزئیات کامل ناهنجاری، شواهد، تاریخچه بررسی و بازدیدها")
def read_anomaly(
    anomaly_id: int,
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AnomalyDetailRead:
    return get_anomaly_detail(db, anomaly_id)


@router.post("/{anomaly_id}/reviews", response_model=AnomalyDetailRead, summary="ثبت تصمیم کارشناسی و تغییر وضعیت گردش کار")
def submit_review_action(
    anomaly_id: int,
    payload: ReviewActionCreate,
    request: Request,
    actor: User = Depends(require_roles(UserRole.ADMIN, UserRole.EXPERT)),
    db: Session = Depends(get_db),
) -> AnomalyDetailRead:
    return apply_expert_review_action(
        db,
        anomaly_id=anomaly_id,
        payload=payload,
        actor=actor,
        client_ip=get_client_ip(request),
    )


@router.post(
    "/{anomaly_id}/visits",
    response_model=FieldVisitRead,
    status_code=status.HTTP_201_CREATED,
    summary="ثبت نتیجه بازدید میدانی برای یک ناهنجاری",
)
def record_anomaly_field_visit(
    anomaly_id: int,
    payload: FieldVisitCreate,
    request: Request,
    actor: User = Depends(require_roles(UserRole.ADMIN, UserRole.EXPERT)),
    db: Session = Depends(get_db),
) -> FieldVisitRead:
    return create_field_visit(
        db,
        anomaly_id=anomaly_id,
        payload=payload,
        actor=actor,
        client_ip=get_client_ip(request),
    )
