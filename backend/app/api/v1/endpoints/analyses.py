from typing import Optional

from fastapi import APIRouter, BackgroundTasks, Depends, Query, Request, status
from sqlalchemy.orm import Session

from app.api.deps import get_client_ip, get_current_user, require_roles
from app.db.session import get_db
from app.models.entities import AnalysisRun, User
from app.models.enums import UserRole
from app.schemas.analysis import AnalysisRunCreate, AnalysisRunDetailRead, AnalysisRunRead
from app.schemas.satellite import RasterAnomalyAnalysisCreate
from app.services.analysis_service import (
    create_and_dispatch_analysis,
    create_and_dispatch_satellite_raster_analysis,
    get_analysis_run_detail,
    list_analysis_runs,
    rerun_existing_analysis,
    run_auto_satellite_anomaly_detection_for_area,
)

router = APIRouter(prefix="/analyses", tags=["Analyses & GIS Runs"])


@router.get("", response_model=list[AnalysisRunRead], summary="فهرست تحلیل‌های ثبت‌شده")
def read_analyses(
    project_id: Optional[int] = Query(default=None),
    area_id: Optional[int] = Query(default=None),
    include_demo: bool = Query(default=False),
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[AnalysisRun]:
    return list_analysis_runs(db, project_id=project_id, area_id=area_id, include_demo=include_demo)


@router.post(
    "/areas/{area_id}/auto-detect",
    response_model=AnalysisRunRead,
    status_code=status.HTTP_201_CREATED,
    summary="شناسایی خودکار پهنه‌های مشکوک برای یک محدوده جنگلی از روی تصاویر پردازش‌شده Sentinel-2",
)
def auto_detect_area_anomalies(
    area_id: int,
    request: Request,
    actor: User = Depends(require_roles(UserRole.ADMIN, UserRole.EXPERT, UserRole.DATA_MANAGER)),
    db: Session = Depends(get_db),
) -> AnalysisRun:
    return run_auto_satellite_anomaly_detection_for_area(
        db,
        area_id=area_id,
        actor=actor,
        client_ip=get_client_ip(request),
        execute_inline=True,
    )


@router.post(
    "/satellite",
    response_model=AnalysisRunRead,
    status_code=status.HTTP_201_CREATED,
    summary="اجرای تحلیل سری زمانی واقعی تصاویر Sentinel-2 و تشخیص پهنه‌های مشکوک به تغییر پوشش گیاهی",
)
def create_satellite_analysis(
    payload: RasterAnomalyAnalysisCreate,
    background_tasks: BackgroundTasks,
    request: Request,
    actor: User = Depends(require_roles(UserRole.ADMIN, UserRole.EXPERT, UserRole.DATA_MANAGER)),
    db: Session = Depends(get_db),
) -> AnalysisRun:
    return create_and_dispatch_satellite_raster_analysis(
        db,
        payload,
        actor=actor,
        background_tasks=background_tasks,
        client_ip=get_client_ip(request),
    )


@router.post("", response_model=AnalysisRunRead, status_code=status.HTTP_201_CREATED, summary="ایجاد تحلیل جدید و ثبت Job")
def create_analysis(
    payload: AnalysisRunCreate,
    background_tasks: BackgroundTasks,
    request: Request,
    actor: User = Depends(require_roles(UserRole.ADMIN, UserRole.EXPERT, UserRole.DATA_MANAGER)),
    db: Session = Depends(get_db),
) -> AnalysisRun:
    return create_and_dispatch_analysis(
        db,
        payload,
        actor=actor,
        background_tasks=background_tasks,
        client_ip=get_client_ip(request),
    )


@router.get("/{run_id}", response_model=AnalysisRunDetailRead, summary="جزئیات تحلیل و لایه‌های خروجی")
def read_analysis_detail(
    run_id: int,
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AnalysisRun:
    return get_analysis_run_detail(db, run_id)


@router.post("/{run_id}/rerun", response_model=AnalysisRunRead, status_code=status.HTTP_201_CREATED, summary="بازاجرای تحلیل با پارامترهای ثبت‌شده")
def rerun_analysis(
    run_id: int,
    background_tasks: BackgroundTasks,
    request: Request,
    actor: User = Depends(require_roles(UserRole.ADMIN, UserRole.EXPERT, UserRole.DATA_MANAGER)),
    db: Session = Depends(get_db),
) -> AnalysisRun:
    return rerun_existing_analysis(
        db,
        run_id=run_id,
        actor=actor,
        background_tasks=background_tasks,
        client_ip=get_client_ip(request),
    )
