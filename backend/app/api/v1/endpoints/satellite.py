from datetime import date
from typing import Optional

from fastapi import APIRouter, BackgroundTasks, Depends, Query, Request, status
from sqlalchemy.orm import Session

from app.api.deps import get_client_ip, get_current_user, require_roles
from app.db.session import get_db
from app.models.entities import User
from app.models.enums import UserRole
from app.schemas.satellite import (
    DerivedRasterProductRead,
    ProviderStatusRead,
    SatelliteProcessJobCreate,
    SatelliteProcessJobRead,
    SatelliteSceneRead,
    SatelliteSearchRequest,
    SatelliteSearchResponse,
)
from app.services.satellite_provider import get_provider_status
from app.services.satellite_service import (
    cancel_satellite_processing_job,
    create_and_dispatch_satellite_processing_job,
    get_satellite_processing_job,
    list_derived_raster_products,
    list_satellite_processing_jobs,
    list_saved_satellite_scenes,
    search_and_save_satellite_scenes,
)

router = APIRouter(prefix="/satellite", tags=["Satellite Catalog & Processing"])


@router.get("/provider-status", response_model=ProviderStatusRead, summary="وضعیت اتصال به کاتالوگ و منبع داده Copernicus")
def read_provider_status(
    refresh: bool = Query(default=False, description="اجرای بررسی زنده بدون استفاده از کش کوتاه‌مدت"),
    _user: User = Depends(get_current_user),
) -> ProviderStatusRead:
    return get_provider_status(force_refresh=refresh)


@router.post("/search", response_model=SatelliteSearchResponse, summary="جست‌وجوی واقعی تصاویر Sentinel-2 L2A در کاتالوگ STAC")
def search_satellite_catalog(
    payload: SatelliteSearchRequest,
    request: Request,
    actor: User = Depends(require_roles(UserRole.ADMIN, UserRole.EXPERT, UserRole.DATA_MANAGER)),
    db: Session = Depends(get_db),
) -> SatelliteSearchResponse:
    return search_and_save_satellite_scenes(db, payload, actor=actor, client_ip=get_client_ip(request))


@router.get("/scenes", response_model=list[SatelliteSceneRead], summary="فهرست تصاویر ماهواره‌ای یافت‌شده و ذخیره‌شده")
def read_saved_scenes(
    area_id: Optional[int] = Query(default=None),
    project_id: Optional[int] = Query(default=None),
    download_status: Optional[str] = Query(default=None),
    max_cloud_cover: Optional[float] = Query(default=None, ge=0.0, le=100.0),
    date_from: Optional[date] = Query(default=None),
    date_to: Optional[date] = Query(default=None),
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[SatelliteSceneRead]:
    return list_saved_satellite_scenes(
        db,
        area_id=area_id,
        project_id=project_id,
        download_status=download_status,
        max_cloud_cover=max_cloud_cover,
        date_from=date_from,
        date_to=date_to,
    )


@router.get("/products", response_model=list[DerivedRasterProductRead], summary="فهرست محصولات رستری پردازش‌شده (RGB, NDVI, NDMI, NDRE)")
def read_derived_products(
    area_id: Optional[int] = Query(default=None),
    project_id: Optional[int] = Query(default=None),
    scene_id: Optional[int] = Query(default=None),
    product_type: Optional[str] = Query(default=None),
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[DerivedRasterProductRead]:
    return list_derived_raster_products(
        db,
        area_id=area_id,
        project_id=project_id,
        scene_id=scene_id,
        product_type=product_type,
    )


@router.post(
    "/jobs",
    response_model=SatelliteProcessJobRead,
    status_code=status.HTTP_201_CREATED,
    summary="ایجاد Job غیرهمگام دریافت و پردازش تصاویر Sentinel-2",
)
def create_satellite_job(
    payload: SatelliteProcessJobCreate,
    background_tasks: BackgroundTasks,
    request: Request,
    actor: User = Depends(require_roles(UserRole.ADMIN, UserRole.EXPERT, UserRole.DATA_MANAGER)),
    db: Session = Depends(get_db),
) -> SatelliteProcessJobRead:
    return create_and_dispatch_satellite_processing_job(
        db,
        payload,
        actor=actor,
        background_tasks=background_tasks,
        client_ip=get_client_ip(request),
    )


@router.get("/jobs", response_model=list[SatelliteProcessJobRead], summary="فهرست Jobهای دریافت و پردازش ماهواره‌ای")
def read_satellite_jobs(
    area_id: Optional[int] = Query(default=None),
    project_id: Optional[int] = Query(default=None),
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[SatelliteProcessJobRead]:
    return list_satellite_processing_jobs(db, area_id=area_id, project_id=project_id)


@router.get("/jobs/{job_code_or_id}", response_model=SatelliteProcessJobRead, summary="مشاهده وضعیت Job پردازش ماهواره‌ای")
def read_satellite_job_status(
    job_code_or_id: str,
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> SatelliteProcessJobRead:
    return get_satellite_processing_job(db, job_code_or_id)


@router.post("/jobs/{job_code_or_id}/cancel", response_model=SatelliteProcessJobRead, summary="لغو Job پردازش ماهواره‌ای")
def cancel_satellite_job(
    job_code_or_id: str,
    request: Request,
    actor: User = Depends(require_roles(UserRole.ADMIN, UserRole.EXPERT, UserRole.DATA_MANAGER)),
    db: Session = Depends(get_db),
) -> SatelliteProcessJobRead:
    return cancel_satellite_processing_job(db, job_code_or_id, actor=actor, client_ip=get_client_ip(request))
