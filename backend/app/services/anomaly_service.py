import math
from typing import Optional

from fastapi import UploadFile
from sqlalchemy import asc, desc, func, or_, select
from sqlalchemy.orm import Session, joinedload

from app.core.exceptions import AppError
from app.db.spatial import validate_and_normalize_geojson_geometry
from app.models.entities import (
    AnalysisRun,
    Anomaly,
    Area,
    Attachment,
    DerivedRasterProduct,
    FieldVisit,
    Project,
    ReviewEvent,
    SatelliteScene,
    User,
)
from app.models.enums import AnomalyWorkflowStatus, ReviewActionType
from app.schemas.anomaly import (
    AnomalyDetailRead,
    AnomalyListItem,
    AttachmentRead,
    FieldVisitCreate,
    FieldVisitRead,
    PaginatedAnomaliesResponse,
    ReviewActionCreate,
    ReviewEventRead,
)
from app.services.audit_service import record_audit_log
from app.services.file_service import save_upload_file

VISIT_ATTACHMENT_EXTENSIONS = {"jpg", "jpeg", "png", "pdf"}

ALLOWED_ACTION_TRANSITIONS: dict[ReviewActionType, tuple[set[str], Optional[str]]] = {
    ReviewActionType.START_REVIEW: (
        {AnomalyWorkflowStatus.NEW.value},
        AnomalyWorkflowStatus.UNDER_REVIEW.value,
    ),
    ReviewActionType.REQUEST_MORE_INFO: (
        {
            AnomalyWorkflowStatus.NEW.value,
            AnomalyWorkflowStatus.UNDER_REVIEW.value,
            AnomalyWorkflowStatus.FIELD_VISIT_COMPLETED.value,
        },
        AnomalyWorkflowStatus.UNDER_REVIEW.value,
    ),
    ReviewActionType.REFER_FIELD_VISIT: (
        {
            AnomalyWorkflowStatus.NEW.value,
            AnomalyWorkflowStatus.UNDER_REVIEW.value,
            AnomalyWorkflowStatus.FIELD_VISIT_COMPLETED.value,
        },
        AnomalyWorkflowStatus.NEEDS_FIELD_VISIT.value,
    ),
    ReviewActionType.APPROVE: (
        {
            AnomalyWorkflowStatus.NEW.value,
            AnomalyWorkflowStatus.UNDER_REVIEW.value,
            AnomalyWorkflowStatus.FIELD_VISIT_COMPLETED.value,
        },
        AnomalyWorkflowStatus.APPROVED.value,
    ),
    ReviewActionType.REJECT: (
        {
            AnomalyWorkflowStatus.NEW.value,
            AnomalyWorkflowStatus.UNDER_REVIEW.value,
            AnomalyWorkflowStatus.FIELD_VISIT_COMPLETED.value,
        },
        AnomalyWorkflowStatus.REJECTED.value,
    ),
    ReviewActionType.CLOSE: (
        {
            AnomalyWorkflowStatus.APPROVED.value,
            AnomalyWorkflowStatus.REJECTED.value,
            AnomalyWorkflowStatus.FIELD_VISIT_COMPLETED.value,
        },
        AnomalyWorkflowStatus.CLOSED.value,
    ),
    ReviewActionType.REOPEN: (
        {
            AnomalyWorkflowStatus.REJECTED.value,
            AnomalyWorkflowStatus.CLOSED.value,
            AnomalyWorkflowStatus.APPROVED.value,
        },
        AnomalyWorkflowStatus.UNDER_REVIEW.value,
    ),
    ReviewActionType.ADD_NOTE: (
        {s.value for s in AnomalyWorkflowStatus},
        None,  # keeps current status
    ),
}


def list_anomalies_paginated(
    db: Session,
    *,
    project_id: Optional[int] = None,
    area_id: Optional[int] = None,
    include_demo: bool = False,
    status: Optional[str] = None,
    metric: Optional[str] = None,
    data_quality: Optional[str] = None,
    search: Optional[str] = None,
    sort_by: str = "priority_score",
    sort_order: str = "desc",
    page: int = 1,
    page_size: int = 15,
) -> PaginatedAnomaliesResponse:
    base_stmt = (
        select(Anomaly, AnalysisRun.code, Project.name, Area.name)
        .join(AnalysisRun, AnalysisRun.id == Anomaly.analysis_run_id)
        .join(Project, Project.id == Anomaly.project_id)
        .join(Area, Area.id == Anomaly.area_id)
        .where(Project.deleted_at.is_(None))
    )

    if project_id is not None:
        base_stmt = base_stmt.where(Anomaly.project_id == project_id)
    if area_id is not None:
        base_stmt = base_stmt.where(Anomaly.area_id == area_id)
    if not include_demo:
        base_stmt = base_stmt.where(Anomaly.is_demo.is_(False))
    if status:
        base_stmt = base_stmt.where(Anomaly.status == status)
    if metric:
        base_stmt = base_stmt.where(Anomaly.metric == metric.upper())
    if data_quality:
        base_stmt = base_stmt.where(Anomaly.data_quality == data_quality)
    if search:
        q = f"%{search.strip()}%"
        base_stmt = base_stmt.where(
            or_(
                Anomaly.code.ilike(q),
                Anomaly.location_title.ilike(q),
                Area.name.ilike(q),
            )
        )

    count_stmt = select(func.count()).select_from(base_stmt.subquery())
    total = int(db.scalar(count_stmt) or 0)

    sort_col_map = {
        "priority_score": Anomaly.priority_score,
        "change_value": Anomaly.change_value,
        "created_at": Anomaly.created_at,
        "area_ha": Anomaly.area_ha,
    }
    sort_col = sort_col_map.get(sort_by, Anomaly.priority_score)
    order_fn = asc if sort_order.lower() == "asc" else desc

    paged_stmt = (
        base_stmt.order_by(order_fn(sort_col), desc(Anomaly.id))
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    rows = db.execute(paged_stmt).all()

    items: list[AnomalyListItem] = []
    for anom, run_code, proj_name, area_name in rows:
        items.append(
            AnomalyListItem(
                id=anom.id,
                code=anom.code,
                analysis_run_id=anom.analysis_run_id,
                analysis_code=run_code,
                project_id=anom.project_id,
                project_name=proj_name,
                area_id=anom.area_id,
                area_name=area_name,
                location_title=anom.location_title,
                area_ha=anom.area_ha,
                metric=anom.metric,
                baseline_value=anom.baseline_value,
                comparison_value=anom.comparison_value,
                change_value=anom.change_value,
                algorithm_signal=anom.algorithm_signal,
                priority_score=anom.priority_score,
                priority_label=anom.priority_label,
                data_quality=anom.data_quality,
                method_version=anom.method_version,
                status=anom.status,
                is_demo=anom.is_demo,
                created_at=anom.created_at,
                updated_at=anom.updated_at,
            )
        )

    total_pages = max(1, math.ceil(total / page_size)) if total > 0 else 1
    return PaginatedAnomaliesResponse(
        items=items,
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
    )


def _load_visit_attachments(db: Session, visit_ids: list[int]) -> dict[int, list[AttachmentRead]]:
    if not visit_ids:
        return {}
    stmt = (
        select(Attachment)
        .options(joinedload(Attachment.data_file))
        .where(Attachment.owner_type == "field_visit", Attachment.owner_id.in_(visit_ids))
        .order_by(Attachment.created_at.asc())
    )
    atts = list(db.scalars(stmt).all())
    by_visit: dict[int, list[AttachmentRead]] = {}
    for att in atts:
        by_visit.setdefault(att.owner_id, []).append(AttachmentRead.model_validate(att))
    return by_visit


def get_anomaly_detail(db: Session, anomaly_id: int) -> AnomalyDetailRead:
    stmt = (
        select(Anomaly, AnalysisRun.code, Project.name, Area)
        .join(AnalysisRun, AnalysisRun.id == Anomaly.analysis_run_id)
        .join(Project, Project.id == Anomaly.project_id)
        .join(Area, Area.id == Anomaly.area_id)
        .where(Anomaly.id == anomaly_id, Project.deleted_at.is_(None))
    )
    row = db.execute(stmt).first()
    if not row:
        raise AppError("ناهنجاری مورد نظر یافت نشد.", status_code=404, code="ANOMALY_NOT_FOUND")

    anom, run_code, proj_name, area_obj = row
    area_name = area_obj.name

    ev_stmt = (
        select(ReviewEvent)
        .options(joinedload(ReviewEvent.actor))
        .where(ReviewEvent.anomaly_id == anom.id)
        .order_by(ReviewEvent.created_at.desc(), ReviewEvent.id.desc())
    )
    events_orm = list(db.scalars(ev_stmt).all())
    review_events = [
        ReviewEventRead(
            id=ev.id,
            anomaly_id=ev.anomaly_id,
            action=ev.action,
            from_status=ev.from_status,
            to_status=ev.to_status,
            comment=ev.comment,
            actor_id=ev.actor_id,
            actor_name=ev.actor.full_name if ev.actor else "سامانه",
            created_at=ev.created_at,
        )
        for ev in events_orm
    ]

    visits_stmt = (
        select(FieldVisit)
        .where(FieldVisit.anomaly_id == anom.id)
        .order_by(FieldVisit.visit_date.desc(), FieldVisit.id.desc())
    )
    visits_orm = list(db.scalars(visits_stmt).all())
    att_map = _load_visit_attachments(db, [v.id for v in visits_orm])

    visits_read = [
        FieldVisitRead(
            id=v.id,
            anomaly_id=v.anomaly_id,
            anomaly_code=anom.code,
            location_title=anom.location_title,
            visit_date=v.visit_date,
            observer_id=v.observer_id,
            observer_name=v.observer_name,
            result=v.result,
            canopy_condition=v.canopy_condition,
            severity=v.severity,
            notes=v.notes,
            geom=v.geom,
            crs=v.crs,
            created_at=v.created_at,
            attachments=att_map.get(v.id, []),
        )
        for v in visits_orm
    ]

    evidence_copy = dict(anom.evidence_json or {})
    vis_ev = dict(evidence_copy.get("visual_evidence") or {})
    if vis_ev:
        b_sid = vis_ev.get("baseline_scene_id")
        c_sid = vis_ev.get("comparison_scene_id")
        scene_ids_lookup = [int(sid) for sid in (b_sid, c_sid) if sid is not None]
        if scene_ids_lookup:
            sc_rows = db.execute(
                select(SatelliteScene.id, SatelliteScene.product_id).where(
                    SatelliteScene.id.in_(scene_ids_lookup)
                )
            ).all()
            sc_map = {int(r[0]): str(r[1]) for r in sc_rows}
            if b_sid is not None and int(b_sid) in sc_map:
                vis_ev["baseline_product_code"] = sc_map[int(b_sid)]
            if c_sid is not None and int(c_sid) in sc_map:
                vis_ev["comparison_product_code"] = sc_map[int(c_sid)]

        ref_pid = (
            vis_ev.get("comparison_rgb_product_id")
            or vis_ev.get("baseline_rgb_product_id")
            or vis_ev.get("temporal_change_product_id")
        )
        if ref_pid is not None:
            ref_prod = db.get(DerivedRasterProduct, int(ref_pid))
            if ref_prod and ref_prod.wgs84_bounds_json:
                vis_ev["raster_wgs84_bounds"] = ref_prod.wgs84_bounds_json
        evidence_copy["visual_evidence"] = vis_ev

    return AnomalyDetailRead(
        id=anom.id,
        code=anom.code,
        analysis_run_id=anom.analysis_run_id,
        analysis_code=run_code,
        project_id=anom.project_id,
        project_name=proj_name,
        area_id=anom.area_id,
        area_name=area_name,
        location_title=anom.location_title,
        area_ha=anom.area_ha,
        metric=anom.metric,
        baseline_value=anom.baseline_value,
        comparison_value=anom.comparison_value,
        change_value=anom.change_value,
        algorithm_signal=anom.algorithm_signal,
        priority_score=anom.priority_score,
        priority_label=anom.priority_label,
        data_quality=anom.data_quality,
        method_version=anom.method_version,
        status=anom.status,
        is_demo=anom.is_demo,
        created_at=anom.created_at,
        updated_at=anom.updated_at,
        geom=anom.geom,
        area_geom=area_obj.geom,
        area_total_ha=area_obj.area_ha,
        crs=anom.crs,
        priority_breakdown_json=anom.priority_breakdown_json or {},
        metric_values_json=anom.metric_values_json or {},
        evidence_json=evidence_copy,
        data_quality_json=anom.data_quality_json or {},
        explanation=anom.explanation,
        limitations_json=anom.limitations_json or [],
        internal_notes=anom.internal_notes,
        review_events=review_events,
        field_visits=visits_read,
    )


def apply_expert_review_action(
    db: Session,
    anomaly_id: int,
    payload: ReviewActionCreate,
    actor: User,
    client_ip: Optional[str] = None,
) -> AnomalyDetailRead:
    anom = db.get(Anomaly, anomaly_id)
    if not anom:
        raise AppError("ناهنجاری مورد نظر یافت نشد.", status_code=404, code="ANOMALY_NOT_FOUND")

    if payload.action not in ALLOWED_ACTION_TRANSITIONS:
        raise AppError("اقدام کارشناسی درخواستی معتبر نیست.", status_code=400, code="INVALID_REVIEW_ACTION")

    allowed_sources, target_status = ALLOWED_ACTION_TRANSITIONS[payload.action]
    if anom.status not in allowed_sources:
        raise AppError(
            f"تغییر وضعیت از '{anom.status}' با اقدام '{payload.action.value}' طبق قواعد گردش کار مجاز نیست.",
            status_code=400,
            code="INVALID_WORKFLOW_TRANSITION",
        )

    from_status = anom.status
    to_status = target_status if target_status is not None else from_status
    anom.status = to_status

    if payload.internal_notes is not None:
        anom.internal_notes = payload.internal_notes.strip() or None

    review_ev = ReviewEvent(
        anomaly_id=anom.id,
        action=payload.action.value,
        from_status=from_status,
        to_status=to_status,
        comment=payload.comment.strip(),
        actor_id=actor.id,
    )
    db.add(review_ev)

    record_audit_log(
        db,
        actor=actor,
        action="ANOMALY_REVIEW_RECORDED",
        entity_type="anomaly",
        entity_id=anom.id,
        details={
            "code": anom.code,
            "review_action": payload.action.value,
            "from_status": from_status,
            "to_status": to_status,
        },
        ip_address=client_ip,
    )
    db.commit()
    return get_anomaly_detail(db, anomaly_id)


def create_field_visit(
    db: Session,
    anomaly_id: int,
    payload: FieldVisitCreate,
    actor: User,
    client_ip: Optional[str] = None,
) -> FieldVisitRead:
    anom = db.get(Anomaly, anomaly_id)
    if not anom:
        raise AppError("ناهنجاری مرتبط یافت نشد.", status_code=404, code="ANOMALY_NOT_FOUND")

    norm_geom = None
    if payload.geom:
        try:
            norm_geom, _, _ = validate_and_normalize_geojson_geometry(payload.geom, source_crs=payload.crs)
        except ValueError as exc:
            raise AppError(str(exc), status_code=400, code="INVALID_VISIT_GEOMETRY") from exc

    visit = FieldVisit(
        anomaly_id=anom.id,
        visit_date=payload.visit_date,
        observer_id=actor.id,
        observer_name=payload.observer_name.strip(),
        result=payload.result.value,
        canopy_condition=payload.canopy_condition.value,
        severity=payload.severity.value if payload.severity else None,
        notes=payload.notes.strip() if payload.notes else None,
        geom=norm_geom,
        crs="EPSG:4326",
    )
    db.add(visit)
    db.flush()

    # Update workflow status cleanly while keeping algorithmic fields completely untouched (PRD 3-4)
    from_status = anom.status
    if anom.status in {
        AnomalyWorkflowStatus.NEW.value,
        AnomalyWorkflowStatus.UNDER_REVIEW.value,
        AnomalyWorkflowStatus.NEEDS_FIELD_VISIT.value,
    }:
        anom.status = AnomalyWorkflowStatus.FIELD_VISIT_COMPLETED.value

    ev = ReviewEvent(
        anomaly_id=anom.id,
        action=ReviewActionType.RECORD_VISIT.value,
        from_status=from_status,
        to_status=anom.status,
        comment=f"ثبت نتیجه بازدید میدانی توسط {visit.observer_name}: {visit.result}",
        actor_id=actor.id,
    )
    db.add(ev)

    record_audit_log(
        db,
        actor=actor,
        action="FIELD_VISIT_CREATED",
        entity_type="field_visit",
        entity_id=visit.id,
        details={
            "anomaly_id": anom.id,
            "anomaly_code": anom.code,
            "visit_date": visit.visit_date.isoformat(),
            "result": visit.result,
        },
        ip_address=client_ip,
    )
    db.commit()
    db.refresh(visit)

    return FieldVisitRead(
        id=visit.id,
        anomaly_id=visit.anomaly_id,
        anomaly_code=anom.code,
        location_title=anom.location_title,
        visit_date=visit.visit_date,
        observer_id=visit.observer_id,
        observer_name=visit.observer_name,
        result=visit.result,
        canopy_condition=visit.canopy_condition,
        severity=visit.severity,
        notes=visit.notes,
        geom=visit.geom,
        crs=visit.crs,
        created_at=visit.created_at,
        attachments=[],
    )


def upload_visit_attachment(
    db: Session,
    visit_id: int,
    upload: UploadFile,
    caption: Optional[str],
    actor: User,
    client_ip: Optional[str] = None,
) -> AttachmentRead:
    visit = db.get(FieldVisit, visit_id)
    if not visit:
        raise AppError("رکورد بازدید میدانی یافت نشد.", status_code=404, code="VISIT_NOT_FOUND")

    data_file, _, _ = save_upload_file(
        db, upload, actor, allowed_extensions_override=VISIT_ATTACHMENT_EXTENSIONS
    )
    att = Attachment(
        owner_type="field_visit",
        owner_id=visit.id,
        file_id=data_file.id,
        caption=caption.strip() if caption else None,
        uploaded_by_id=actor.id,
    )
    db.add(att)
    db.flush()

    record_audit_log(
        db,
        actor=actor,
        action="VISIT_ATTACHMENT_UPLOADED",
        entity_type="attachment",
        entity_id=att.id,
        details={"visit_id": visit.id, "file_name": data_file.original_name},
        ip_address=client_ip,
    )
    db.commit()
    stmt = select(Attachment).options(joinedload(Attachment.data_file)).where(Attachment.id == att.id)
    att_loaded = db.scalar(stmt)
    return AttachmentRead.model_validate(att_loaded)


def list_field_visits(
    db: Session,
    project_id: Optional[int] = None,
    include_demo: bool = False,
) -> list[FieldVisitRead]:
    stmt = (
        select(FieldVisit, Anomaly.code, Anomaly.location_title)
        .join(Anomaly, Anomaly.id == FieldVisit.anomaly_id)
        .join(Project, Project.id == Anomaly.project_id)
        .where(Project.deleted_at.is_(None))
        .order_by(FieldVisit.visit_date.desc(), FieldVisit.id.desc())
    )
    if not include_demo:
        stmt = stmt.where(Anomaly.is_demo.is_(False), Project.is_demo.is_(False))
    if project_id is not None:
        stmt = stmt.where(Anomaly.project_id == project_id)
    rows = db.execute(stmt).all()
    att_map = _load_visit_attachments(db, [r[0].id for r in rows])

    return [
        FieldVisitRead(
            id=v.id,
            anomaly_id=v.anomaly_id,
            anomaly_code=code,
            location_title=loc_title,
            visit_date=v.visit_date,
            observer_id=v.observer_id,
            observer_name=v.observer_name,
            result=v.result,
            canopy_condition=v.canopy_condition,
            severity=v.severity,
            notes=v.notes,
            geom=v.geom,
            crs=v.crs,
            created_at=v.created_at,
            attachments=att_map.get(v.id, []),
        )
        for v, code, loc_title in rows
    ]
