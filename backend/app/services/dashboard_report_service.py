from typing import Any, Optional

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.exceptions import AppError
from app.db.base import utc_now
from app.models.entities import (
    AnalysisRun,
    Anomaly,
    Area,
    AuditLog,
    Dataset,
    FieldVisit,
    Project,
    ReviewEvent,
    User,
)
from app.models.enums import AnomalyWorkflowStatus
from app.processing.exports import (
    DISCLAIMER_HEADER,
    generate_anomalies_geojson_bytes,
    generate_csv_bytes,
    generate_excel_bytes,
)
from app.schemas.analysis import AnalysisRunRead
from app.schemas.dashboard_report import (
    DashboardSummaryResponse,
    ExportFormat,
    RecentActivityItem,
    ReportExportRequest,
    ReportsOverviewResponse,
    ReportType,
)
from app.services.audit_service import record_audit_log
from app.services.map_service import get_map_layers

STATUS_FA_LABELS = {
    "new": "جدید",
    "under_review": "در حال بررسی",
    "needs_field_visit": "نیازمند بازدید میدانی",
    "field_visit_completed": "بازدید انجام‌شده",
    "approved": "تأییدشده",
    "rejected": "ردشده",
    "closed": "بسته‌شده",
}


def get_dashboard_summary(
    db: Session,
    project_id: Optional[int] = None,
    include_demo: bool = False,
) -> DashboardSummaryResponse:
    proj_filter = [Project.deleted_at.is_(None)]
    if not include_demo:
        proj_filter.append(Project.is_demo.is_(False))
    if project_id is not None:
        proj_filter.append(Project.id == project_id)

    projects_count = int(db.scalar(select(func.count(Project.id)).where(*proj_filter)) or 0)

    area_where = list(proj_filter)
    if not include_demo:
        area_where.append(Area.is_demo.is_(False))
    area_stmt = select(func.count(Area.id)).join(Project, Project.id == Area.project_id).where(*area_where)
    areas_count = int(db.scalar(area_stmt) or 0)

    ds_stmt = select(func.count(Dataset.id)).where(Dataset.deleted_at.is_(None))
    if not include_demo:
        ds_stmt = ds_stmt.where(Dataset.is_demo.is_(False))
    if project_id is not None:
        ds_stmt = ds_stmt.where(Dataset.project_id == project_id)
    datasets_count = int(db.scalar(ds_stmt) or 0)

    anom_where = list(proj_filter)
    if not include_demo:
        anom_where.append(Anomaly.is_demo.is_(False))
    anom_base = select(Anomaly).join(Project, Project.id == Anomaly.project_id).where(*anom_where)
    anomalies_count = int(db.scalar(select(func.count()).select_from(anom_base.subquery())) or 0)

    pending_statuses = {
        AnomalyWorkflowStatus.NEW.value,
        AnomalyWorkflowStatus.UNDER_REVIEW.value,
        AnomalyWorkflowStatus.NEEDS_FIELD_VISIT.value,
    }
    pending_stmt = (
        select(func.count(Anomaly.id))
        .join(Project, Project.id == Anomaly.project_id)
        .where(*anom_where, Anomaly.status.in_(pending_statuses))
    )
    pending_review_count = int(db.scalar(pending_stmt) or 0)

    visit_stmt = (
        select(func.count(FieldVisit.id))
        .join(Anomaly, Anomaly.id == FieldVisit.anomaly_id)
        .join(Project, Project.id == Anomaly.project_id)
        .where(*anom_where)
    )
    field_visits_count = int(db.scalar(visit_stmt) or 0)

    status_rows = db.execute(
        select(Anomaly.status, func.count(Anomaly.id))
        .join(Project, Project.id == Anomaly.project_id)
        .where(*anom_where)
        .group_by(Anomaly.status)
    ).all()
    status_breakdown = {s.value: 0 for s in AnomalyWorkflowStatus}
    for st, cnt in status_rows:
        status_breakdown[st] = int(cnt)

    logs = list(
        db.scalars(select(AuditLog).order_by(AuditLog.timestamp.desc(), AuditLog.id.desc()).limit(10)).all()
    )
    recent_activities = [
        RecentActivityItem(
            id=lg.id,
            actor_username=lg.actor_username,
            action=lg.action,
            entity_type=lg.entity_type,
            entity_id=lg.entity_id,
            timestamp=lg.timestamp,
            details_json=lg.details_json or {},
        )
        for lg in logs
    ]

    runs_where = list(proj_filter)
    if not include_demo:
        runs_where.append(AnalysisRun.is_demo.is_(False))
    runs_stmt = (
        select(AnalysisRun)
        .join(Project, Project.id == AnalysisRun.project_id)
        .where(*runs_where)
        .order_by(AnalysisRun.created_at.desc(), AnalysisRun.id.desc())
        .limit(6)
    )
    recent_runs = [AnalysisRunRead.model_validate(r) for r in db.scalars(runs_stmt).all()]

    map_summary = get_map_layers(db, project_id=project_id, include_demo=include_demo)

    return DashboardSummaryResponse(
        projects_count=projects_count,
        areas_count=areas_count,
        datasets_count=datasets_count,
        anomalies_count=anomalies_count,
        pending_review_count=pending_review_count,
        field_visits_count=field_visits_count,
        has_demo_data=map_summary.has_demo_data,
        status_breakdown=status_breakdown,
        recent_activities=recent_activities,
        recent_analyses=recent_runs,
        summary_areas=map_summary.areas,
        summary_anomalies=map_summary.anomalies[:25],
    )


def _build_reports_data(
    db: Session,
    project_id: Optional[int] = None,
    include_demo: bool = False,
) -> dict[str, list[dict[str, Any]]]:
    proj_where = [Project.deleted_at.is_(None)]
    if not include_demo:
        proj_where.append(Project.is_demo.is_(False))
    if project_id is not None:
        proj_where.append(Project.id == project_id)

    # 1. Project Summary
    projects = list(db.scalars(select(Project).where(*proj_where).order_by(Project.id.asc())).all())
    project_summary_rows: list[dict[str, Any]] = []
    for p in projects:
        a_cnt = db.scalar(select(func.count(Area.id)).where(Area.project_id == p.id)) or 0
        total_ha = db.scalar(select(func.sum(Area.area_ha)).where(Area.project_id == p.id)) or 0.0
        ds_cnt = (
            db.scalar(select(func.count(Dataset.id)).where(Dataset.project_id == p.id, Dataset.deleted_at.is_(None)))
            or 0
        )
        run_cnt = db.scalar(select(func.count(AnalysisRun.id)).where(AnalysisRun.project_id == p.id)) or 0
        anom_cnt = db.scalar(select(func.count(Anomaly.id)).where(Anomaly.project_id == p.id)) or 0
        vis_cnt = (
            db.scalar(
                select(func.count(FieldVisit.id))
                .join(Anomaly, Anomaly.id == FieldVisit.anomaly_id)
                .where(Anomaly.project_id == p.id)
            )
            or 0
        )
        project_summary_rows.append(
            {
                "project_code": p.code,
                "project_name": p.name,
                "region_name": p.region_name or "-",
                "status": p.status,
                "data_mode": "داده نمایشی (Demo)" if p.is_demo else "عملیاتی",
                "areas_count": int(a_cnt),
                "total_area_ha": round(float(total_ha), 2),
                "datasets_count": int(ds_cnt),
                "analyses_count": int(run_cnt),
                "anomalies_count": int(anom_cnt),
                "field_visits_count": int(vis_cnt),
            }
        )

    # 2. Anomalies Report (includes source, period, method & limitations per AT-10)
    anom_where = list(proj_where)
    if not include_demo:
        anom_where.append(Anomaly.is_demo.is_(False))
    anom_stmt = (
        select(Anomaly, Project.name, Area.name, AnalysisRun.code, AnalysisRun.baseline_period, AnalysisRun.comparison_period)
        .join(Project, Project.id == Anomaly.project_id)
        .join(Area, Area.id == Anomaly.area_id)
        .join(AnalysisRun, AnalysisRun.id == Anomaly.analysis_run_id)
        .where(*anom_where)
        .order_by(Anomaly.priority_score.desc(), Anomaly.id.desc())
    )
    anomalies_rows: list[dict[str, Any]] = []
    for anom, p_name, a_name, r_code, b_per, c_per in db.execute(anom_stmt).all():
        ev = anom.evidence_json or {}
        sources = ", ".join(ev.get("source_datasets") or []) or "-"
        limitations = " | ".join(anom.limitations_json or [])
        anomalies_rows.append(
            {
                "anomaly_code": anom.code,
                "project_name": p_name,
                "area_name": a_name,
                "location_title": anom.location_title,
                "area_ha": anom.area_ha,
                "metric": anom.metric,
                "baseline_period": b_per,
                "comparison_period": c_per,
                "baseline_value": anom.baseline_value,
                "comparison_value": anom.comparison_value,
                "change_value": anom.change_value,
                "priority_score": anom.priority_score,
                "priority_label": anom.priority_label,
                "data_quality": anom.data_quality,
                "workflow_status": STATUS_FA_LABELS.get(anom.status, anom.status),
                "analysis_code": r_code,
                "method_version": anom.method_version,
                "source_datasets": sources,
                "data_mode": "نمایشی (Demo)" if anom.is_demo else "عملیاتی",
                "limitations": limitations,
                "_geom": anom.geom,
            }
        )

    # 3. Review Status Report
    review_status_rows: list[dict[str, Any]] = []
    for st_key, st_fa in STATUS_FA_LABELS.items():
        cnt = sum(1 for r in anomalies_rows if r["workflow_status"] == st_fa)
        review_status_rows.append(
            {
                "status_code": st_key,
                "status_label": st_fa,
                "count": cnt,
                "percentage": round((cnt / len(anomalies_rows)) * 100.0, 1) if anomalies_rows else 0.0,
            }
        )

    # 4. Field Visits Report
    vis_stmt = (
        select(FieldVisit, Anomaly.code, Anomaly.location_title, Anomaly.change_value, Anomaly.metric, Project.name)
        .join(Anomaly, Anomaly.id == FieldVisit.anomaly_id)
        .join(Project, Project.id == Anomaly.project_id)
        .where(*anom_where)
        .order_by(FieldVisit.visit_date.desc())
    )
    field_visits_rows: list[dict[str, Any]] = []
    for vis, a_code, loc, chg, met, p_name in db.execute(vis_stmt).all():
        field_visits_rows.append(
            {
                "visit_id": vis.id,
                "visit_date": vis.visit_date.isoformat(),
                "project_name": p_name,
                "anomaly_code": a_code,
                "location_title": loc,
                "observer_name": vis.observer_name,
                "field_result": vis.result,
                "canopy_condition": vis.canopy_condition,
                "observed_severity": vis.severity or "-",
                "algorithm_metric_change": f"{met}: {chg:+.3f}",
                "notes": vis.notes or "-",
            }
        )

    return {
        ReportType.PROJECT_SUMMARY.value: project_summary_rows,
        ReportType.ANOMALIES.value: anomalies_rows,
        ReportType.REVIEW_STATUS.value: review_status_rows,
        ReportType.FIELD_VISITS.value: field_visits_rows,
    }


def get_reports_overview(db: Session, project_id: Optional[int] = None) -> ReportsOverviewResponse:
    data = _build_reports_data(db, project_id=project_id)
    clean_anoms = [{k: v for k, v in r.items() if not k.startswith("_")} for r in data[ReportType.ANOMALIES.value]]
    return ReportsOverviewResponse(
        generated_at=utc_now(),
        disclaimer=DISCLAIMER_HEADER,
        project_summary=data[ReportType.PROJECT_SUMMARY.value],
        anomalies_report=clean_anoms,
        review_status_report=data[ReportType.REVIEW_STATUS.value],
        field_visits_report=data[ReportType.FIELD_VISITS.value],
    )


REPORT_HEADERS: dict[ReportType, tuple[str, list[tuple[str, str]]]] = {
    ReportType.PROJECT_SUMMARY: (
        "گزارش خلاصه پروژه‌های پایش بلوط زاگرس",
        [
            ("project_code", "کد پروژه"),
            ("project_name", "نام پروژه"),
            ("region_name", "منطقه"),
            ("data_mode", "نوع داده"),
            ("areas_count", "تعداد محدوده"),
            ("total_area_ha", "مساحت کل (هکتار)"),
            ("datasets_count", "تعداد Dataset"),
            ("analyses_count", "تعداد تحلیل"),
            ("anomalies_count", "تعداد ناهنجاری"),
            ("field_visits_count", "تعداد بازدید میدانی"),
        ],
    ),
    ReportType.ANOMALIES: (
        "گزارش جامع ناهنجاری‌ها و اولویت بازدید میدانی",
        [
            ("anomaly_code", "شناسه ناهنجاری"),
            ("project_name", "پروژه"),
            ("area_name", "محدوده"),
            ("location_title", "موقعیت"),
            ("area_ha", "مساحت (هکتار)"),
            ("metric", "شاخص"),
            ("baseline_period", "دوره مرجع"),
            ("comparison_period", "دوره بررسی"),
            ("baseline_value", "مقدار مرجع"),
            ("comparison_value", "مقدار دوره بررسی"),
            ("change_value", "میزان تغییر"),
            ("priority_score", "امتیاز اولویت"),
            ("priority_label", "طبقه اولویت"),
            ("data_quality", "کیفیت داده"),
            ("workflow_status", "وضعیت کارشناسی"),
            ("source_datasets", "منبع داده"),
            ("method_version", "نسخه روش"),
            ("data_mode", "نوع داده"),
            ("limitations", "محدودیت‌های تفسیر"),
        ],
    ),
    ReportType.REVIEW_STATUS: (
        "گزارش وضعیت چرخه بررسی کارشناسی ناهنجاری‌ها",
        [
            ("status_label", "وضعیت گردش کار"),
            ("status_code", "کد وضعیت"),
            ("count", "تعداد موارد"),
            ("percentage", "درصد سهم"),
        ],
    ),
    ReportType.FIELD_VISITS: (
        "گزارش نتایج بازدیدهای میدانی (مستقل از خروجی الگوریتم)",
        [
            ("visit_id", "شناسه بازدید"),
            ("visit_date", "تاریخ بازدید"),
            ("project_name", "پروژه"),
            ("anomaly_code", "ناهنجاری مرتبط"),
            ("location_title", "موقعیت"),
            ("observer_name", "کارشناس بازدیدکننده"),
            ("field_result", "نتیجه بررسی میدانی"),
            ("canopy_condition", "وضعیت پوشش تاج"),
            ("observed_severity", "شدت مشاهده‌شده"),
            ("algorithm_metric_change", "تغییر شاخص الگوریتمی"),
            ("notes", "توضیحات"),
        ],
    ),
}


def export_report_file(
    db: Session,
    payload: ReportExportRequest,
    actor: User,
    client_ip: Optional[str] = None,
) -> tuple[bytes, str, str]:
    data = _build_reports_data(db, project_id=payload.project_id)
    rows = data[payload.report_type.value]
    title, headers = REPORT_HEADERS[payload.report_type]

    if payload.export_format == ExportFormat.GEOJSON:
        if payload.report_type != ReportType.ANOMALIES:
            raise AppError("خروجی مکانی GeoJSON ویژه گزارش ناهنجاری‌ها است.", status_code=400, code="INVALID_EXPORT_FORMAT")
        content = generate_anomalies_geojson_bytes(rows)
        media_type = "application/geo+json"
        filename = f"zagros_{payload.report_type.value}.geojson"
    elif payload.export_format == ExportFormat.EXCEL:
        content = generate_excel_bytes(headers, rows, title)
        media_type = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        filename = f"zagros_{payload.report_type.value}.xlsx"
    else:
        content = generate_csv_bytes(headers, rows, title)
        media_type = "text/csv; charset=utf-8"
        filename = f"zagros_{payload.report_type.value}.csv"

    record_audit_log(
        db,
        actor=actor,
        action="REPORT_EXPORTED",
        entity_type="report",
        entity_id=payload.report_type.value,
        details={"format": payload.export_format.value, "project_id": payload.project_id, "rows_count": len(rows)},
        ip_address=client_ip,
    )
    db.commit()
    return content, media_type, filename
