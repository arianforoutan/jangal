from typing import Optional

from fastapi import APIRouter, Depends, File, Form, Query, Request, UploadFile, status
from sqlalchemy.orm import Session

from app.api.deps import get_client_ip, get_current_user, require_roles
from app.db.session import get_db
from app.models.entities import User
from app.models.enums import UserRole
from app.schemas.anomaly import AttachmentRead, FieldVisitRead
from app.services.anomaly_service import list_field_visits, upload_visit_attachment

router = APIRouter(prefix="/visits", tags=["Field Visits"])


@router.get("", response_model=list[FieldVisitRead], summary="فهرست بازدیدهای میدانی ثبت‌شده")
def read_visits(
    project_id: Optional[int] = Query(default=None),
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[FieldVisitRead]:
    return list_field_visits(db, project_id=project_id)


@router.post(
    "/{visit_id}/attachments",
    response_model=AttachmentRead,
    status_code=status.HTTP_201_CREATED,
    summary="بارگذاری تصویر یا سند پیوست برای بازدید میدانی",
)
def add_visit_attachment(
    visit_id: int,
    request: Request,
    file: UploadFile = File(...),
    caption: Optional[str] = Form(default=None),
    actor: User = Depends(require_roles(UserRole.ADMIN, UserRole.EXPERT)),
    db: Session = Depends(get_db),
) -> AttachmentRead:
    return upload_visit_attachment(
        db,
        visit_id=visit_id,
        upload=file,
        caption=caption,
        actor=actor,
        client_ip=get_client_ip(request),
    )
