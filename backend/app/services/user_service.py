from typing import Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.exceptions import AppError
from app.core.security import hash_password
from app.models.entities import User
from app.schemas.user import UserCreate, UserUpdate
from app.services.audit_service import record_audit_log


def list_users(db: Session) -> list[User]:
    stmt = select(User).order_by(User.id.asc())
    return list(db.scalars(stmt).all())


def create_user(
    db: Session,
    payload: UserCreate,
    actor: User,
    client_ip: Optional[str] = None,
) -> User:
    existing = db.scalar(select(User).where(User.username == payload.username.strip()))
    if existing:
        raise AppError("این نام کاربری قبلاً ثبت شده است.", status_code=409, code="USERNAME_EXISTS")

    if payload.email:
        existing_email = db.scalar(select(User).where(User.email == payload.email.strip()))
        if existing_email:
            raise AppError("این نشانی ایمیل قبلاً ثبت شده است.", status_code=409, code="EMAIL_EXISTS")

    user = User(
        username=payload.username.strip(),
        full_name=payload.full_name.strip(),
        email=payload.email.strip() if payload.email else None,
        password_hash=hash_password(payload.password),
        role=payload.role.value,
        is_active=payload.is_active,
    )
    db.add(user)
    db.flush()

    record_audit_log(
        db,
        actor=actor,
        action="USER_CREATED",
        entity_type="user",
        entity_id=user.id,
        details={"username": user.username, "role": user.role, "is_active": user.is_active},
        ip_address=client_ip,
    )
    db.commit()
    db.refresh(user)
    return user


def update_user(
    db: Session,
    user_id: int,
    payload: UserUpdate,
    actor: User,
    client_ip: Optional[str] = None,
) -> User:
    user = db.get(User, user_id)
    if not user:
        raise AppError("کاربر مورد نظر یافت نشد.", status_code=404, code="USER_NOT_FOUND")

    if user.id == actor.id and payload.is_active is False:
        raise AppError("مدیر سامانه نمی‌تواند حساب فعال خود را غیرفعال کند.", status_code=400, code="SELF_DEACTIVATION")

    changes: dict[str, object] = {}
    if payload.full_name is not None:
        user.full_name = payload.full_name.strip()
        changes["full_name"] = user.full_name
    if payload.email is not None:
        clean_email = payload.email.strip() or None
        if clean_email and clean_email != user.email:
            dup = db.scalar(select(User).where(User.email == clean_email, User.id != user.id))
            if dup:
                raise AppError("این نشانی ایمیل متعلق به کاربر دیگری است.", status_code=409, code="EMAIL_EXISTS")
        user.email = clean_email
        changes["email"] = clean_email
    if payload.role is not None and payload.role.value != user.role:
        changes["old_role"] = user.role
        user.role = payload.role.value
        changes["new_role"] = user.role
    if payload.is_active is not None and payload.is_active != user.is_active:
        user.is_active = payload.is_active
        changes["is_active"] = user.is_active
    if payload.password:
        user.password_hash = hash_password(payload.password)
        changes["password_changed"] = True

    record_audit_log(
        db,
        actor=actor,
        action="USER_UPDATED",
        entity_type="user",
        entity_id=user.id,
        details=changes,
        ip_address=client_ip,
    )
    db.commit()
    db.refresh(user)
    return user
