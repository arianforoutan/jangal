from typing import Optional

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.api.deps import get_client_ip, get_current_user
from app.db.session import get_db
from app.models.entities import User
from app.schemas.dashboard_report import ReportExportRequest, ReportsOverviewResponse
from app.services.dashboard_report_service import export_report_file, get_reports_overview

router = APIRouter(prefix="/reports", tags=["Reports & Exports"])


@router.get("/summary", response_model=ReportsOverviewResponse, summary="پیش‌نمایش داده‌های ۴ گزارش اصلی سامانه")
def read_reports_summary(
    project_id: Optional[int] = Query(default=None),
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ReportsOverviewResponse:
    return get_reports_overview(db, project_id=project_id)


@router.post("/exports", summary="تولید و دانلود خروجی گزارش در قالب Excel، CSV یا GeoJSON")
def create_report_export(
    payload: ReportExportRequest,
    request: Request,
    actor: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    content, media_type, filename = export_report_file(
        db,
        payload=payload,
        actor=actor,
        client_ip=get_client_ip(request),
    )
    return Response(
        content=content,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
