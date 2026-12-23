from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy.orm import Session

from app.api.deps import get_client_ip, get_current_user, require_roles
from app.db.session import get_db
from app.models.entities import User
from app.models.enums import UserRole
from app.schemas.project import (
    AreaCreate,
    AreaRead,
    AreaUpdate,
    ProjectCreate,
    ProjectDetailRead,
    ProjectRead,
    ProjectUpdate,
)
from app.services.project_service import (
    create_project,
    create_project_area,
    delete_project_soft,
    get_project_detail,
    list_all_areas,
    list_project_areas,
    list_projects,
    update_project,
    update_project_area,
)

router = APIRouter(prefix="/projects", tags=["Projects & Areas"])


@router.get("/areas/all", response_model=list[AreaRead], summary="فهرست تمام محدوده‌های مطالعاتی ذخیره‌شده")
def read_all_saved_areas(
    include_demo: bool = Query(default=False),
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[AreaRead]:
    return list_all_areas(db, include_demo=include_demo)


@router.get("", response_model=list[ProjectRead], summary="فهرست پروژه‌های پایش")
def read_projects(
    include_demo: bool = Query(default=False),
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[ProjectRead]:
    return list_projects(db, include_demo=include_demo)


@router.post("", response_model=ProjectRead, status_code=status.HTTP_201_CREATED, summary="ایجاد پروژه جدید")
def create_new_project(
    payload: ProjectCreate,
    request: Request,
    actor: User = Depends(require_roles(UserRole.ADMIN, UserRole.EXPERT, UserRole.DATA_MANAGER)),
    db: Session = Depends(get_db),
) -> ProjectRead:
    return create_project(db, payload, actor=actor, client_ip=get_client_ip(request))


@router.get("/{project_id}", response_model=ProjectDetailRead, summary="جزئیات پروژه و محدوده‌های آن")
def read_project_detail(
    project_id: int,
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ProjectDetailRead:
    return get_project_detail(db, project_id)


@router.patch("/{project_id}", response_model=ProjectRead, summary="ویرایش پروژه")
def modify_project(
    project_id: int,
    payload: ProjectUpdate,
    request: Request,
    actor: User = Depends(require_roles(UserRole.ADMIN, UserRole.EXPERT, UserRole.DATA_MANAGER)),
    db: Session = Depends(get_db),
) -> ProjectRead:
    return update_project(db, project_id, payload, actor=actor, client_ip=get_client_ip(request))


@router.delete("/{project_id}", status_code=status.HTTP_204_NO_CONTENT, summary="حذف منطقی پروژه")
def remove_project(
    project_id: int,
    request: Request,
    actor: User = Depends(require_roles(UserRole.ADMIN)),
    db: Session = Depends(get_db),
) -> None:
    delete_project_soft(db, project_id, actor=actor, client_ip=get_client_ip(request))


@router.get("/{project_id}/areas", response_model=list[AreaRead], summary="فهرست محدوده‌های مکانی پروژه")
def read_areas(
    project_id: int,
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[AreaRead]:
    return list_project_areas(db, project_id)


@router.post(
    "/{project_id}/areas",
    response_model=AreaRead,
    status_code=status.HTTP_201_CREATED,
    summary="تعریف محدوده پایش جدید برای پروژه",
)
def add_project_area(
    project_id: int,
    payload: AreaCreate,
    request: Request,
    actor: User = Depends(require_roles(UserRole.ADMIN, UserRole.EXPERT, UserRole.DATA_MANAGER)),
    db: Session = Depends(get_db),
) -> AreaRead:
    return create_project_area(db, project_id, payload, actor=actor, client_ip=get_client_ip(request))


@router.patch(
    "/{project_id}/areas/{area_id}",
    response_model=AreaRead,
    summary="ویرایش محدوده مطالعاتی (نام، توضیحات، تاریخ شروع پایش یا هندسه)",
)
def modify_project_area(
    project_id: int,
    area_id: int,
    payload: AreaUpdate,
    request: Request,
    actor: User = Depends(require_roles(UserRole.ADMIN, UserRole.EXPERT, UserRole.DATA_MANAGER)),
    db: Session = Depends(get_db),
) -> AreaRead:
    return update_project_area(db, project_id, area_id, payload, actor=actor, client_ip=get_client_ip(request))
