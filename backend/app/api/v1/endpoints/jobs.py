from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from app.api.deps import get_client_ip, get_current_user, require_roles
from app.db.session import get_db
from app.models.entities import User
from app.models.enums import UserRole
from app.schemas.analysis import JobStatusRead
from app.services.analysis_service import cancel_analysis_or_satellite_job, get_job_status

router = APIRouter(prefix="/jobs", tags=["Background Jobs"])


@router.get("/{job_id}", response_model=JobStatusRead, summary="پیگیری وضعیت Job پردازش پس‌زمینه")
def read_job(
    job_id: str,
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> JobStatusRead:
    return get_job_status(db, job_id)


@router.post("/{job_id}/cancel", response_model=JobStatusRead, summary="لغو Job در حال انتظار یا پردازش")
def cancel_job(
    job_id: str,
    request: Request,
    actor: User = Depends(require_roles(UserRole.ADMIN, UserRole.EXPERT, UserRole.DATA_MANAGER)),
    db: Session = Depends(get_db),
) -> JobStatusRead:
    return cancel_analysis_or_satellite_job(db, job_id, actor=actor, client_ip=get_client_ip(request))
