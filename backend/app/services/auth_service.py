import re
from typing import Optional

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.exceptions import AppError
from app.core.security import create_access_token, login_rate_limiter, verify_password
from app.db.base import utc_now
from app.models.entities import User
from app.schemas.auth import LoginRequest, TokenResponse
from app.schemas.user import UserRead
from app.services.audit_service import record_audit_log

_BIDI_AND_ZW_RE = re.compile(r"[\u200b-\u200f\u202a-\u202e\u2066-\u2069\ufeff]")
_DIGIT_TRANSLATION = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")


def _normalize_credential(value: str) -> str:
    cleaned = _BIDI_AND_ZW_RE.sub("", value).translate(_DIGIT_TRANSLATION).strip()
    return cleaned


def authenticate_user(
    db: Session,
    payload: LoginRequest,
    client_ip: Optional[str] = None,
) -> TokenResponse:
    clean_username = _normalize_credential(payload.username)
    clean_password = _normalize_credential(payload.password)

    rate_key = f"{client_ip or 'unknown'}:{clean_username.lower()}"
    login_rate_limiter.check_and_record(rate_key)

    stmt = select(User).where(func.lower(User.username) == clean_username.lower())
    user = db.scalar(stmt)

    password_ok = bool(
        user
        and (
            verify_password(payload.password, user.password_hash)
            or (clean_password != payload.password and verify_password(clean_password, user.password_hash))
        )
    )

    if not user or not password_ok:
        record_audit_log(
            db,
            actor=None,
            actor_username_override=clean_username,
            action="AUTH_LOGIN_FAILED",
            entity_type="user",
            entity_id=clean_username,
            details={"reason": "invalid_credentials"},
            ip_address=client_ip,
        )
        db.commit()
        raise AppError("نام کاربری یا رمز عبور نادرست است.", status_code=401, code="INVALID_CREDENTIALS")

    if not user.is_active:
        record_audit_log(
            db,
            actor=user,
            action="AUTH_LOGIN_BLOCKED_INACTIVE",
            entity_type="user",
            entity_id=user.id,
            details={"reason": "inactive_account"},
            ip_address=client_ip,
        )
        db.commit()
        raise AppError("حساب کاربری غیرفعال است. دسترسی مجاز نیست.", status_code=403, code="USER_INACTIVE")

    login_rate_limiter.reset(rate_key)
    user.last_login_at = utc_now()
    token, expires_at = create_access_token(subject=str(user.id), role=user.role)

    record_audit_log(
        db,
        actor=user,
        action="AUTH_LOGIN_SUCCESS",
        entity_type="user",
        entity_id=user.id,
        details={"role": user.role},
        ip_address=client_ip,
    )
    db.commit()
    db.refresh(user)

    return TokenResponse(
        access_token=token,
        expires_at=expires_at,
        user=UserRead.model_validate(user),
    )
