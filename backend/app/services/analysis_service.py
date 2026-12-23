from datetime import date
from typing import Optional
import uuid

from fastapi import BackgroundTasks
from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from app.core.exceptions import AppError
from app.db.base import utc_now
from app.models.entities import AnalysisRun, Area, Dataset, Project, SatelliteProcessingJob, SatelliteScene, User
from app.models.enums import JobStatus, ValidationStatus
from app.schemas.analysis import AnalysisRunCreate, JobStatusRead
from app.schemas.satellite import RasterAnomalyAnalysisCreate
from app.services.audit_service import record_audit_log
from app.workers.queue import dispatch_analysis_job


def _generate_unique_run_code(db: Session) -> str:
    max_id = int(db.scalar(select(func.max(AnalysisRun.id))) or 0)
    seq = max_id + 1
    while True:
        candidate = f"run_{seq:06d}_{uuid.uuid4().hex[:4]}"
        exists = db.scalar(select(AnalysisRun.id).where(AnalysisRun.code == candidate))
        if not exists:
            return candidate
        seq += 1


def list_analysis_runs(
    db: Session,
    project_id: Optional[int] = None,
    area_id: Optional[int] = None,
    include_demo: bool = False,
) -> list[AnalysisRun]:
    stmt = select(AnalysisRun).order_by(AnalysisRun.created_at.desc(), AnalysisRun.id.desc())
    if project_id is not None:
        stmt = stmt.where(AnalysisRun.project_id == project_id)
    if area_id is not None:
        stmt = stmt.where(AnalysisRun.area_id == area_id)
    if not include_demo:
        stmt = stmt.where(AnalysisRun.is_demo.is_(False))
    return list(db.scalars(stmt).all())


def get_analysis_run_detail(db: Session, run_id: int) -> AnalysisRun:
    stmt = select(AnalysisRun).options(joinedload(AnalysisRun.layers)).where(AnalysisRun.id == run_id)
    run = db.scalar(stmt)
    if not run:
        raise AppError("تحلیل مورد نظر یافت نشد.", status_code=404, code="ANALYSIS_NOT_FOUND")
    return run


def get_job_status(db: Session, job_id: str) -> JobStatusRead:
    run = db.scalar(select(AnalysisRun).where(AnalysisRun.job_id == job_id))
    if run:
        return JobStatusRead(
            job_id=run.job_id,
            analysis_run_id=run.id,
            analysis_code=run.code,
            status=run.status,
            progress_percent=run.progress_percent,
            current_stage=run.current_stage,
            method_version=run.version,
            error_message=run.error_message,
            summary_json=run.summary_json or {},
            started_at=run.started_at,
            completed_at=run.completed_at,
            created_at=run.created_at,
        )

    sat_job = db.scalar(select(SatelliteProcessingJob).where(SatelliteProcessingJob.job_code == job_id))
    if sat_job:
        return JobStatusRead(
            job_id=sat_job.job_code,
            analysis_run_id=sat_job.id,
            analysis_code=sat_job.job_code,
            status=sat_job.status,
            progress_percent=sat_job.progress_percent,
            current_stage=sat_job.current_stage,
            method_version=sat_job.algorithm_version,
            error_message=sat_job.error_message,
            summary_json=sat_job.result_summary_json or {},
            started_at=sat_job.started_at,
            completed_at=sat_job.completed_at,
            created_at=sat_job.created_at,
        )

    raise AppError("شناسه Job پردازش یافت نشد.", status_code=404, code="JOB_NOT_FOUND")


def cancel_analysis_or_satellite_job(
    db: Session,
    job_id: str,
    actor: User,
    client_ip: Optional[str] = None,
) -> JobStatusRead:
    run = db.scalar(select(AnalysisRun).where(AnalysisRun.job_id == job_id))
    if run:
        if run.status in {JobStatus.QUEUED.value, JobStatus.RUNNING.value, JobStatus.PROCESSING.value, JobStatus.DOWNLOADING.value}:
            run.status = JobStatus.CANCELLED.value
            run.current_stage = "لغوشده توسط کاربر"
            run.completed_at = utc_now()
            record_audit_log(
                db,
                actor=actor,
                action="JOB_CANCELLED",
                entity_type="analysis_run",
                entity_id=run.id,
                details={"job_id": run.job_id},
                ip_address=client_ip,
            )
            db.commit()
        return get_job_status(db, job_id)

    sat_job = db.scalar(select(SatelliteProcessingJob).where(SatelliteProcessingJob.job_code == job_id))
    if sat_job:
        from app.services.satellite_service import cancel_satellite_processing_job

        cancel_satellite_processing_job(db, job_id, actor=actor, client_ip=client_ip)
        return get_job_status(db, job_id)

    raise AppError("شناسه Job پردازش یافت نشد.", status_code=404, code="JOB_NOT_FOUND")


def create_and_dispatch_analysis(
    db: Session,
    payload: AnalysisRunCreate,
    actor: User,
    background_tasks: Optional[BackgroundTasks] = None,
    client_ip: Optional[str] = None,
) -> AnalysisRun:
    project = db.scalar(select(Project).where(Project.id == payload.project_id, Project.deleted_at.is_(None)))
    if not project:
        raise AppError("پروژه انتخاب‌شده یافت نشد.", status_code=404, code="PROJECT_NOT_FOUND")

    area = db.get(Area, payload.area_id)
    if not area or area.project_id != project.id:
        raise AppError("محدوده مکانی انتخاب‌شده متعلق به این پروژه نیست.", status_code=400, code="INVALID_AREA")

    datasets = list(
        db.scalars(
            select(Dataset).where(Dataset.id.in_(payload.input_dataset_ids), Dataset.deleted_at.is_(None))
        ).all()
    )
    if len(datasets) != len(set(payload.input_dataset_ids)):
        raise AppError("یک یا چند مجموعه داده انتخاب‌شده یافت نشدند.", status_code=404, code="DATASET_NOT_FOUND")

    non_valid = [d.code for d in datasets if d.validation_status != ValidationStatus.VALID.value]
    if non_valid:
        raise AppError(
            f"مجموعه داده‌های در قرنطینه یا نامعتبر مجاز به ورود به تحلیل نیستند: {', '.join(non_valid)}",
            status_code=400,
            code="QUARANTINED_DATASET_REJECTED",
        )

    code = _generate_unique_run_code(db)
    job_id = f"job_{uuid.uuid4().hex[:16]}"
    is_demo = payload.is_demo or project.is_demo or any(d.is_demo for d in datasets)

    params = {
        "change_threshold": payload.change_threshold,
        "severe_threshold": payload.severe_threshold,
        "max_cloud_cover": payload.max_cloud_cover,
    }

    run = AnalysisRun(
        code=code,
        job_id=job_id,
        project_id=project.id,
        area_id=area.id,
        metric=payload.metric.value,
        baseline_period=payload.baseline_period.strip(),
        comparison_period=payload.comparison_period.strip(),
        method="baseline_threshold_rule",
        version="baseline-rule-v1",
        input_dataset_ids_json=[int(i) for i in payload.input_dataset_ids],
        params_json=params,
        description=payload.description.strip() if payload.description else None,
        status=JobStatus.QUEUED.value,
        progress_percent=0,
        current_stage="در صف پردازش",
        summary_json={},
        is_demo=is_demo,
        created_by_id=actor.id,
    )
    db.add(run)
    db.flush()

    record_audit_log(
        db,
        actor=actor,
        action="ANALYSIS_CREATED",
        entity_type="analysis_run",
        entity_id=run.id,
        details={
            "code": run.code,
            "job_id": run.job_id,
            "metric": run.metric,
            "baseline_period": run.baseline_period,
            "comparison_period": run.comparison_period,
            "input_dataset_ids": run.input_dataset_ids_json,
        },
        ip_address=client_ip,
    )
    db.commit()
    db.refresh(run)

    dispatch_analysis_job(run.id, run.job_id, db, background_tasks=background_tasks)
    db.refresh(run)
    return run


def create_and_dispatch_satellite_raster_analysis(
    db: Session,
    payload: RasterAnomalyAnalysisCreate,
    actor: User,
    background_tasks: Optional[BackgroundTasks] = None,
    client_ip: Optional[str] = None,
) -> AnalysisRun:
    project = db.scalar(select(Project).where(Project.id == payload.project_id, Project.deleted_at.is_(None)))
    if not project:
        raise AppError("پروژه انتخاب‌شده یافت نشد.", status_code=404, code="PROJECT_NOT_FOUND")

    area = db.get(Area, payload.area_id)
    if not area or area.project_id != project.id:
        raise AppError("محدوده مطالعاتی انتخاب‌شده متعلق به این پروژه نیست.", status_code=400, code="INVALID_AREA")

    processed_scenes = list(
        db.scalars(
            select(SatelliteScene).where(
                SatelliteScene.area_id == area.id,
                SatelliteScene.download_status == "processed",
            )
        ).all()
    )
    if len(processed_scenes) < 2:
        raise AppError(
            "برای اجرای تحلیل سری زمانی ماهواره‌ای، حداقل ۲ تصویر واقعی Sentinel-2 باید برای این محدوده پردازش شده باشد.",
            status_code=400,
            code="INSUFFICIENT_PROCESSED_SCENES",
        )

    baseline_str = f"{payload.baseline_date_from.isoformat()}/{payload.baseline_date_to.isoformat()}"
    comparison_str = f"{payload.comparison_date_from.isoformat()}/{payload.comparison_date_to.isoformat()}"
    primary_metric = payload.indices[0] if payload.indices else "NDVI"

    # Avoid duplicate active job with same parameters
    active_same = db.scalar(
        select(AnalysisRun).where(
            AnalysisRun.area_id == area.id,
            AnalysisRun.method == "satellite_raster_timeseries",
            AnalysisRun.baseline_period == baseline_str,
            AnalysisRun.comparison_period == comparison_str,
            AnalysisRun.status.in_([JobStatus.QUEUED.value, JobStatus.PROCESSING.value, JobStatus.RUNNING.value]),
        )
    )
    if active_same:
        return active_same

    code = _generate_unique_run_code(db)
    job_id = f"job_{uuid.uuid4().hex[:16]}"

    params = {
        "indices": list(payload.indices),
        "same_season_only": payload.same_season_only,
        "ndvi_drop_threshold": payload.ndvi_drop_threshold,
        "ndmi_drop_threshold": payload.ndmi_drop_threshold,
        "ndre_drop_threshold": payload.ndre_drop_threshold,
        "min_valid_pixel_percent": payload.min_valid_pixel_percent,
        "min_patch_area_ha": payload.min_patch_area_ha,
    }

    run = AnalysisRun(
        code=code,
        job_id=job_id,
        project_id=project.id,
        area_id=area.id,
        metric=primary_metric,
        baseline_period=baseline_str,
        comparison_period=comparison_str,
        method="satellite_raster_timeseries",
        version="s2-timeseries-anomaly-v1",
        input_dataset_ids_json=[s.id for s in processed_scenes],
        params_json=params,
        description=(
            payload.description.strip()
            if payload.description
            else f"تحلیل واقعی تغییرات ماهواره‌ای ({'، '.join(payload.indices)}) روی {area.name}"
        ),
        status=JobStatus.QUEUED.value,
        progress_percent=0,
        current_stage="در صف پردازش سری زمانی رسترهای Sentinel-2",
        summary_json={},
        is_demo=False,
        created_by_id=actor.id,
    )
    db.add(run)
    db.flush()

    record_audit_log(
        db,
        actor=actor,
        action="SATELLITE_ANALYSIS_CREATED",
        entity_type="analysis_run",
        entity_id=run.id,
        details={
            "code": run.code,
            "job_id": run.job_id,
            "area_id": area.id,
            "indices": list(payload.indices),
            "baseline_period": baseline_str,
            "comparison_period": comparison_str,
        },
        ip_address=client_ip,
    )
    db.commit()
    db.refresh(run)

    dispatch_analysis_job(run.id, run.job_id, db, background_tasks=background_tasks)
    db.refresh(run)
    return run


def resolve_auto_anomaly_periods_for_area(
    processed_scenes: list[SatelliteScene],
) -> tuple[date, date, date, date, bool]:
    """
    Automatically determines phenologically matched Baseline and Comparison date windows
    from an area's actual processed Sentinel-2 scenes without hardcoded year assumptions.
    """
    ordered = sorted(processed_scenes, key=lambda s: s.acquisition_date)
    season_buckets = [
        {6, 7, 8, 9},   # Peak green oak canopy (Summer)
        {3, 4, 5},      # Spring
        {10, 11},       # Autumn
        {12, 1, 2},     # Winter
    ]
    for bucket in season_buckets:
        yrs = sorted({s.acquisition_date.year for s in ordered if s.acquisition_date.month in bucket})
        if len(yrs) >= 2:
            mid_yr = max(1, len(yrs) // 2)
            base_yrs = yrs[:mid_yr]
            comp_yrs = yrs[mid_yr:]
            return (
                date(base_yrs[0], 1, 1),
                date(base_yrs[-1], 12, 31),
                date(comp_yrs[0], 1, 1),
                date(comp_yrs[-1], 12, 31),
                True,
            )

    unique_dates = sorted({s.acquisition_date.date() for s in ordered})
    if len(unique_dates) < 2:
        raise AppError(
            "برای شناسایی تغییرات پوشش گیاهی، حداقل دو تاریخ متفاوت از تصاویر ماهواره‌ای باید برای این محدوده پردازش شده باشد.",
            status_code=400,
            code="NEED_TWO_DISTINCT_DATES",
        )
    mid = max(1, len(unique_dates) // 2)
    return (
        unique_dates[0],
        unique_dates[mid - 1],
        unique_dates[mid],
        unique_dates[-1],
        True,
    )


def run_auto_satellite_anomaly_detection_for_area(
    db: Session,
    *,
    area_id: int,
    actor: Optional[User] = None,
    actor_id: Optional[int] = None,
    background_tasks: Optional[BackgroundTasks] = None,
    client_ip: Optional[str] = None,
    execute_inline: bool = True,
) -> AnalysisRun:
    """
    One-click / automatic post-download multi-index (NDVI, NDMI, NDRE) anomaly detection
    for any study area with >= 2 processed Sentinel-2 scenes.
    """
    from app.workers.tasks import execute_analysis_run_in_session

    area = db.get(Area, area_id)
    if not area:
        raise AppError("محدوده جنگلی مورد نظر یافت نشد.", status_code=404, code="AREA_NOT_FOUND")
    project = db.scalar(select(Project).where(Project.id == area.project_id, Project.deleted_at.is_(None)))
    if not project:
        raise AppError("برنامه پایش مرتبط با محدوده یافت نشد.", status_code=404, code="PROJECT_NOT_FOUND")

    processed_scenes = list(
        db.scalars(
            select(SatelliteScene)
            .where(
                SatelliteScene.area_id == area.id,
                SatelliteScene.download_status == "processed",
            )
            .order_by(SatelliteScene.acquisition_date.asc())
        ).all()
    )
    if len(processed_scenes) < 2:
        raise AppError(
            "برای شناسایی پهنه‌های مشکوک، ابتدا حداقل ۲ تصویر ماهواره‌ای Sentinel-2 برای این محدوده دریافت و پردازش کنید.",
            status_code=400,
            code="INSUFFICIENT_PROCESSED_SCENES",
        )

    b_from, b_to, c_from, c_to, same_season = resolve_auto_anomaly_periods_for_area(processed_scenes)
    resolved_actor = actor or (db.get(User, actor_id) if actor_id else None)
    eff_actor_id = resolved_actor.id if resolved_actor else actor_id

    baseline_str = f"{b_from.isoformat()}/{b_to.isoformat()}"
    comparison_str = f"{c_from.isoformat()}/{c_to.isoformat()}"
    indices_list = ["NDVI", "NDMI", "NDRE"]

    code = _generate_unique_run_code(db)
    job_id = f"job_{uuid.uuid4().hex[:16]}"

    params = {
        "indices": indices_list,
        "same_season_only": same_season,
        "ndvi_drop_threshold": -0.05,
        "ndmi_drop_threshold": -0.045,
        "ndre_drop_threshold": -0.035,
        "min_valid_pixel_percent": 25.0,
        "min_patch_area_ha": 0.10,
    }

    run = AnalysisRun(
        code=code,
        job_id=job_id,
        project_id=project.id,
        area_id=area.id,
        metric="NDVI",
        baseline_period=baseline_str,
        comparison_period=comparison_str,
        method="satellite_raster_timeseries",
        version="s2-timeseries-anomaly-v1",
        input_dataset_ids_json=[s.id for s in processed_scenes],
        params_json=params,
        description=f"شناسایی خودکار چندشاخصی پهنه‌های مشکوک (NDVI، NDMI، NDRE) روی {area.name}",
        status=JobStatus.QUEUED.value,
        progress_percent=0,
        current_stage="در حال تحلیل تغییرات شاخص‌های ماهواره‌ای و استخراج پهنه‌های مشکوک",
        summary_json={},
        is_demo=False,
        created_by_id=eff_actor_id,
    )
    db.add(run)
    db.flush()

    if resolved_actor is not None:
        record_audit_log(
            db,
            actor=resolved_actor,
            action="SATELLITE_ANALYSIS_CREATED",
            entity_type="analysis_run",
            entity_id=run.id,
            details={
                "code": run.code,
                "job_id": run.job_id,
                "area_id": area.id,
                "mode": "auto_detect",
                "baseline_period": baseline_str,
                "comparison_period": comparison_str,
            },
            ip_address=client_ip,
        )
    db.commit()
    db.refresh(run)

    if execute_inline:
        execute_analysis_run_in_session(db, run.id)
    else:
        dispatch_analysis_job(run.id, run.job_id, db, background_tasks=background_tasks)

    db.refresh(run)
    return run


def rerun_existing_analysis(
    db: Session,
    run_id: int,
    actor: User,
    background_tasks: Optional[BackgroundTasks] = None,
    client_ip: Optional[str] = None,
) -> AnalysisRun:
    """Reproducibility (FR-023 / AT-11): re-executes an analysis with identical recorded inputs & parameters."""
    orig = get_analysis_run_detail(db, run_id)
    params = orig.params_json or {}

    if orig.method == "satellite_raster_timeseries":
        b_parts = orig.baseline_period.split("/", 1)
        c_parts = orig.comparison_period.split("/", 1)
        sat_payload = RasterAnomalyAnalysisCreate(
            project_id=orig.project_id,
            area_id=orig.area_id,
            indices=params.get("indices") or [orig.metric],
            baseline_date_from=date.fromisoformat(b_parts[0][:10]),
            baseline_date_to=date.fromisoformat((b_parts[1] if len(b_parts) > 1 else b_parts[0])[:10]),
            comparison_date_from=date.fromisoformat(c_parts[0][:10]),
            comparison_date_to=date.fromisoformat((c_parts[1] if len(c_parts) > 1 else c_parts[0])[:10]),
            same_season_only=bool(params.get("same_season_only", True)),
            ndvi_drop_threshold=float(params.get("ndvi_drop_threshold", -0.08)),
            ndmi_drop_threshold=float(params.get("ndmi_drop_threshold", -0.07)),
            ndre_drop_threshold=float(params.get("ndre_drop_threshold", -0.06)),
            min_valid_pixel_percent=float(params.get("min_valid_pixel_percent", 25.0)),
            min_patch_area_ha=float(params.get("min_patch_area_ha", 0.15)),
            description=f"بازاجرای تحلیل ماهواره‌ای {orig.code}",
        )
        return create_and_dispatch_satellite_raster_analysis(
            db, sat_payload, actor=actor, background_tasks=background_tasks, client_ip=client_ip
        )

    payload = AnalysisRunCreate(
        project_id=orig.project_id,
        area_id=orig.area_id,
        input_dataset_ids=orig.input_dataset_ids_json,
        metric=orig.metric,
        baseline_period=orig.baseline_period,
        comparison_period=orig.comparison_period,
        change_threshold=float(params.get("change_threshold", -0.10)),
        severe_threshold=float(params.get("severe_threshold", -0.20)),
        max_cloud_cover=float(params.get("max_cloud_cover", 50.0)),
        description=f"بازاجرای تحلیل {orig.code}",
        is_demo=orig.is_demo,
    )
    return create_and_dispatch_analysis(db, payload, actor=actor, background_tasks=background_tasks, client_ip=client_ip)
