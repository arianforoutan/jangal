from collections.abc import Callable
from typing import Optional

from fastapi import Depends, Query, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.exceptions import AppError
from app.core.security import decode_access_token
from app.db.session import get_db
from app.models.entities import User
from app.models.enums import UserRole

bearer_scheme = HTTPBearer(auto_error=False)


def get_client_ip(request: Request) -> Optional[str]:
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    if request.client:
        return request.client.host
    return None


def get_current_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    if not credentials or not credentials.credentials:
        raise AppError("برای دسترسی به این بخش باید وارد سامانه شوید.", status_code=401, code="UNAUTHORIZED")

    payload = decode_access_token(credentials.credentials)
    user_id_raw = payload.get("sub")
    if not user_id_raw:
        raise AppError("اطلاعات نشست نامعتبر است.", status_code=401, code="INVALID_TOKEN")

    user = db.get(User, int(user_id_raw))
    if not user:
        raise AppError("کاربر یافت نشد.", status_code=401, code="USER_NOT_FOUND")

    if not user.is_active:
        raise AppError("حساب کاربری شما غیرفعال شده است. با مدیر سامانه تماس بگیرید.", status_code=403, code="USER_INACTIVE")

    return user


def get_current_user_or_query_token(
    token: Optional[str] = Query(default=None, description="JWT token for image/tile requests"),
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    raw_tok = (credentials.credentials if credentials and credentials.credentials else None) or token
    if not raw_tok:
        raise AppError("برای دسترسی به لایه‌های تصویری باید وارد سامانه شوید.", status_code=401, code="UNAUTHORIZED")
    payload = decode_access_token(raw_tok)
    user_id_raw = payload.get("sub")
    if not user_id_raw:
        raise AppError("اطلاعات نشست نامعتبر است.", status_code=401, code="INVALID_TOKEN")
    user = db.get(User, int(user_id_raw))
    if not user or not user.is_active:
        raise AppError("نشست کاربری معتبر نیست.", status_code=401, code="USER_NOT_FOUND")
    return user


def require_roles(*allowed_roles: UserRole) -> Callable[[User], User]:
    allowed_values = {r.value for r in allowed_roles}

    def dependency(current_user: User = Depends(get_current_user)) -> User:
        if current_user.role not in allowed_values:
            raise AppError(
                "شما مجوز کافی برای انجام این عملیات را ندارید.",
                status_code=403,
                code="FORBIDDEN",
            )
        return current_user

    return dependency
