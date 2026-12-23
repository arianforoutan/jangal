from fastapi import APIRouter, Depends, Request, status
from sqlalchemy.orm import Session

from app.api.deps import get_client_ip, get_current_user, require_roles
from app.db.session import get_db
from app.models.entities import User
from app.models.enums import UserRole
from app.schemas.user import UserCreate, UserRead, UserUpdate
from app.services.user_service import create_user, list_users, update_user

router = APIRouter(prefix="/users", tags=["Users & Roles"])


@router.get("/me", response_model=UserRead, summary="مشاهده اطلاعات کاربر جاری")
def read_current_user(current_user: User = Depends(get_current_user)) -> User:
    return current_user


@router.get("", response_model=list[UserRead], summary="فهرست کاربران (ویژه مدیر سامانه)")
def read_users(
    _admin: User = Depends(require_roles(UserRole.ADMIN)),
    db: Session = Depends(get_db),
) -> list[User]:
    return list_users(db)


@router.post("", response_model=UserRead, status_code=status.HTTP_201_CREATED, summary="ایجاد کاربر جدید")
def create_new_user(
    payload: UserCreate,
    request: Request,
    admin: User = Depends(require_roles(UserRole.ADMIN)),
    db: Session = Depends(get_db),
) -> User:
    return create_user(db, payload, actor=admin, client_ip=get_client_ip(request))


@router.patch("/{user_id}", response_model=UserRead, summary="ویرایش اطلاعات، نقش یا وضعیت کاربر")
def modify_user(
    user_id: int,
    payload: UserUpdate,
    request: Request,
    admin: User = Depends(require_roles(UserRole.ADMIN)),
    db: Session = Depends(get_db),
) -> User:
    return update_user(db, user_id, payload, actor=admin, client_ip=get_client_ip(request))
