from datetime import date
from typing import Optional

from fastapi import APIRouter, Depends, File, Form, Query, Request, UploadFile, status
from sqlalchemy.orm import Session

from app.api.deps import get_client_ip, get_current_user, require_roles
from app.db.session import get_db
from app.models.entities import Dataset, User
from app.models.enums import UserRole
from app.schemas.dataset import DatasetDetailRead, DatasetRead, DatasetUpdate
from app.services.dataset_service import (
    get_dataset_detail,
    list_datasets,
    revalidate_dataset,
    update_dataset_metadata,
    upload_and_validate_dataset,
)

router = APIRouter(prefix="/datasets", tags=["Datasets & Validation"])


@router.get("", response_model=list[DatasetRead], summary="فهرست مجموعه داده‌های بارگذاری‌شده")
def read_datasets(
    project_id: Optional[int] = Query(default=None),
    validation_status: Optional[str] = Query(default=None),
    dataset_type: Optional[str] = Query(default=None),
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[Dataset]:
    return list_datasets(db, project_id=project_id, validation_status=validation_status, dataset_type=dataset_type)


@router.post("", response_model=DatasetRead, status_code=status.HTTP_201_CREATED, summary="بارگذاری و اعتبارسنجی Dataset")
def create_dataset(
    request: Request,
    file: UploadFile = File(...),
    name: str = Form(...),
    source: str = Form(default="بارگذاری کارشناس"),
    project_id: Optional[int] = Form(default=None),
    area_id: Optional[int] = Form(default=None),
    dataset_type: Optional[str] = Form(default=None),
    acquisition_date: Optional[date] = Form(default=None),
    period_label: Optional[str] = Form(default=None),
    declared_crs: Optional[str] = Form(default=None),
    description: Optional[str] = Form(default=None),
    is_demo: bool = Form(default=False),
    actor: User = Depends(require_roles(UserRole.ADMIN, UserRole.DATA_MANAGER, UserRole.EXPERT)),
    db: Session = Depends(get_db),
) -> Dataset:
    return upload_and_validate_dataset(
        db,
        upload=file,
        name=name,
        source=source,
        actor=actor,
        project_id=project_id,
        area_id=area_id,
        dataset_type=dataset_type,
        acquisition_date=acquisition_date,
        period_label=period_label,
        declared_crs=declared_crs,
        description=description,
        is_demo=is_demo,
        client_ip=get_client_ip(request),
    )


@router.get("/{dataset_id}", response_model=DatasetDetailRead, summary="جزئیات Dataset، پوشش مکانی و خطاهای اعتبارسنجی")
def read_dataset(
    dataset_id: int,
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> DatasetDetailRead:
    return get_dataset_detail(db, dataset_id)


@router.post("/{dataset_id}/validate", response_model=DatasetRead, summary="اجرای مجدد اعتبارسنجی Dataset")
def trigger_dataset_validation(
    dataset_id: int,
    request: Request,
    declared_crs: Optional[str] = Query(default=None),
    actor: User = Depends(require_roles(UserRole.ADMIN, UserRole.DATA_MANAGER, UserRole.EXPERT)),
    db: Session = Depends(get_db),
) -> Dataset:
    return revalidate_dataset(
        db,
        dataset_id=dataset_id,
        declared_crs=declared_crs,
        actor=actor,
        client_ip=get_client_ip(request),
    )


@router.patch("/{dataset_id}", response_model=DatasetRead, summary="به‌روزرسانی فراداده و اتصال Dataset به پروژه")
def modify_dataset(
    dataset_id: int,
    payload: DatasetUpdate,
    request: Request,
    actor: User = Depends(require_roles(UserRole.ADMIN, UserRole.DATA_MANAGER, UserRole.EXPERT)),
    db: Session = Depends(get_db),
) -> Dataset:
    return update_dataset_metadata(db, dataset_id, payload, actor=actor, client_ip=get_client_ip(request))
