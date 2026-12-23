from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from app.api.deps import get_client_ip, get_current_user
from app.db.session import get_db
from app.models.entities import User
from app.schemas.auth import LoginRequest, TokenResponse
from app.services.audit_service import record_audit_log
from app.services.auth_service import authenticate_user

router = APIRouter(prefix="/auth", tags=["Authentication"])


@router.post("/login", response_model=TokenResponse, summary="ورود به سامانه و دریافت توکن")
def login(
    payload: LoginRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> TokenResponse:
    return authenticate_user(db, payload, client_ip=get_client_ip(request))


@router.post("/logout", summary="خروج کاربر و ثبت در سیاهه ممیزی")
def logout(
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    record_audit_log(
        db,
        actor=current_user,
        action="AUTH_LOGOUT",
        entity_type="user",
        entity_id=current_user.id,
        details={},
        ip_address=get_client_ip(request),
    )
    db.commit()
    return {"message": "خروج با موفقیت انجام شد."}
