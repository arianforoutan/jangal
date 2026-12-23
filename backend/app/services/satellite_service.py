from datetime import date, datetime, time, timezone
import hashlib
import json
from typing import Any, Optional
import uuid

from fastapi import BackgroundTasks
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.core.exceptions import AppError
from app.db.base import utc_now
from app.models.entities import (
    Area,
    DerivedRasterProduct,
    Project,
    SatelliteProcessingJob,
    SatelliteScene,
    User,
)
from app.models.enums import JobStatus, SceneDownloadStatus
from app.schemas.satellite import (
    DerivedRasterProductRead,
    SatelliteProcessJobCreate,
    SatelliteProcessJobRead,
    SatelliteSceneRead,
    SatelliteSearchRequest,
    SatelliteSearchResponse,
)
from app.services.audit_service import record_audit_log
from app.services.satellite_provider import search_copernicus_sentinel2_catalog


def _scene_to_read(scene: SatelliteScene, processed_types: Optional[list[str]] = None) -> SatelliteSceneRead:
    data = SatelliteSceneRead.model_validate(scene)
    if processed_types is not None:
        data.processed_products = sorted(set(processed_types))
    else:
        data.processed_products = sorted({p.product_type for p in (scene.derived_products or [])})
    return data


def search_and_save_satellite_scenes(
    db: Session,
    payload: SatelliteSearchRequest,
    actor: User,
    client_ip: Optional[str] = None,
) -> SatelliteSearchResponse:
    area = db.get(Area, payload.area_id)
    if not area:
        raise AppError("محدوده مطالعاتی (AOI) یافت نشد.", status_code=404, code="AREA_NOT_FOUND")
    project = db.scalar(select(Project).where(Project.id == area.project_id, Project.deleted_at.is_(None)))
    if not project:
        raise AppError("پروژه مرتبط با محدوده یافت نشد.", status_code=404, code="PROJECT_NOT_FOUND")

    if payload.specific_date:
        d_from = payload.specific_date
        d_to = payload.specific_date
    else:
        d_from = payload.date_from or area.monitoring_start_date or date(2017, 1, 1)
        d_to = payload.date_to or datetime.now(timezone.utc).date()

    if d_from > d_to:
        raise AppError("تاریخ شروع جست‌وجو نمی‌تواند بعد از تاریخ پایان باشد.", status_code=400, code="INVALID_DATE_RANGE")

    items, meta = search_copernicus_sentinel2_catalog(
        aoi_geom=area.geom,
        date_from=d_from,
        date_to=d_to,
        max_cloud_cover=payload.max_cloud_cover,
        min_aoi_coverage=payload.min_aoi_coverage,
        months=payload.months,
        product_id_query=payload.product_id_query,
        resolution_m=payload.resolution_m,
        sampling_mode=payload.sampling_mode,
        limit=payload.limit,
    )

    saved_scenes: list[SatelliteScene] = []
    if payload.persist_results and items:
        existing_rows = list(
            db.scalars(
                select(SatelliteScene)
                .options(joinedload(SatelliteScene.derived_products))
                .where(
                    SatelliteScene.area_id == area.id,
                    SatelliteScene.product_id.in_([it["product_id"] for it in items]),
                )
            ).unique().all()
        )
        by_pid = {s.product_id: s for s in existing_rows}

        for it in items:
            pid = it["product_id"]
            existing = by_pid.get(pid)
            if existing:
                existing.cloud_cover = it["cloud_cover"]
                existing.aoi_coverage_percent = it["aoi_coverage_percent"]
                existing.bands_json = it["bands_json"]
                existing.assets_json = it["assets_json"]
                existing.quality_info_json = it["quality_info_json"]
                existing.crs_epsg = it["crs_epsg"] or existing.crs_epsg
                existing.thumbnail_url = it["thumbnail_url"] or existing.thumbnail_url
                saved_scenes.append(existing)
            else:
                new_scene = SatelliteScene(
                    project_id=project.id,
                    area_id=area.id,
                    product_id=pid,
                    stac_item_id=it["stac_item_id"],
                    collection=it["collection"],
                    data_source=it["data_source"],
                    platform=it["platform"],
                    processing_level=it["processing_level"],
                    processing_baseline=it["processing_baseline"],
                    mgrs_tile=it["mgrs_tile"],
                    acquisition_date=it["acquisition_date"],
                    cloud_cover=it["cloud_cover"],
                    aoi_coverage_percent=it["aoi_coverage_percent"],
                    spatial_resolution_m=it["spatial_resolution_m"],
                    crs_epsg=it["crs_epsg"],
                    footprint_geom=it["footprint_geom"],
                    bbox_json=it["bbox_json"],
                    bands_json=it["bands_json"],
                    assets_json=it["assets_json"],
                    quality_info_json=it["quality_info_json"],
                    download_status=SceneDownloadStatus.DISCOVERED.value,
                    thumbnail_url=it["thumbnail_url"],
                    is_demo=False,
                )
                db.add(new_scene)
                saved_scenes.append(new_scene)

        db.flush()

        record_audit_log(
            db,
            actor=actor,
            action="SATELLITE_CATALOG_SEARCHED",
            entity_type="area",
            entity_id=area.id,
            details={
                "area_name": area.name,
                "date_from": d_from.isoformat(),
                "date_to": d_to.isoformat(),
                "max_cloud_cover": payload.max_cloud_cover,
                "saved_scenes": len(saved_scenes),
                "catalog": meta["catalog_source"],
            },
            ip_address=client_ip,
        )
        db.commit()
        for sc in saved_scenes:
            db.refresh(sc)

    saved_scenes.sort(key=lambda s: s.acquisition_date, reverse=True)
    # Load processed product types cleanly
    prod_types_by_scene: dict[int, list[str]] = {}
    if saved_scenes:
        prods = list(
            db.scalars(
                select(DerivedRasterProduct).where(
                    DerivedRasterProduct.scene_id.in_([s.id for s in saved_scenes])
                )
            ).all()
        )
        for p in prods:
            if p.scene_id is not None:
                prod_types_by_scene.setdefault(p.scene_id, []).append(p.product_type)

    return SatelliteSearchResponse(
        area_id=area.id,
        area_name=area.name,
        catalog_source=meta["catalog_source"],
        query_summary=meta,
        total_found_raw=meta["total_found_raw"],
        deduplicated_count=meta["deduplicated_count"],
        low_coverage_filtered_count=meta["low_coverage_filtered_count"],
        saved_scenes_count=len(saved_scenes),
        scenes=[_scene_to_read(s, prod_types_by_scene.get(s.id, [])) for s in saved_scenes],
    )


def list_saved_satellite_scenes(
    db: Session,
    *,
    area_id: Optional[int] = None,
    project_id: Optional[int] = None,
    download_status: Optional[str] = None,
    max_cloud_cover: Optional[float] = None,
    date_from: Optional[date] = None,
    date_to: Optional[date] = None,
) -> list[SatelliteSceneRead]:
    stmt = (
        select(SatelliteScene)
        .options(joinedload(SatelliteScene.derived_products))
        .order_by(SatelliteScene.acquisition_date.desc(), SatelliteScene.id.desc())
    )
    if area_id is not None:
        stmt = stmt.where(SatelliteScene.area_id == area_id)
    if project_id is not None:
        stmt = stmt.where(SatelliteScene.project_id == project_id)
    if download_status:
        stmt = stmt.where(SatelliteScene.download_status == download_status)
    if max_cloud_cover is not None:
        stmt = stmt.where(SatelliteScene.cloud_cover <= max_cloud_cover)
    if date_from is not None:
        dt_from = datetime.combine(date_from, time.min, tzinfo=timezone.utc)
        stmt = stmt.where(SatelliteScene.acquisition_date >= dt_from)
    if date_to is not None:
        dt_to = datetime.combine(date_to, time.max, tzinfo=timezone.utc)
        stmt = stmt.where(SatelliteScene.acquisition_date <= dt_to)

    scenes = list(db.scalars(stmt).unique().all())
    return [_scene_to_read(s) for s in scenes]


def list_derived_raster_products(
    db: Session,
    *,
    area_id: Optional[int] = None,
    project_id: Optional[int] = None,
    scene_id: Optional[int] = None,
    product_type: Optional[str] = None,
) -> list[DerivedRasterProductRead]:
    stmt = (
        select(DerivedRasterProduct, SatelliteScene.product_id)
        .outerjoin(SatelliteScene, SatelliteScene.id == DerivedRasterProduct.scene_id)
        .order_by(DerivedRasterProduct.acquisition_date.desc(), DerivedRasterProduct.id.desc())
    )
    if area_id is not None:
        stmt = stmt.where(DerivedRasterProduct.area_id == area_id)
    if project_id is not None:
        stmt = stmt.where(DerivedRasterProduct.project_id == project_id)
    if scene_id is not None:
        stmt = stmt.where(DerivedRasterProduct.scene_id == scene_id)
    if product_type:
        stmt = stmt.where(DerivedRasterProduct.product_type == product_type.upper())

    rows = db.execute(stmt).all()
    results: list[DerivedRasterProductRead] = []
    for prod, s_pid in rows:
        item = DerivedRasterProductRead.model_validate(prod)
        item.scene_product_id = s_pid
        item.tile_url_template = f"/api/v1/rasters/{prod.id}/tiles/{{z}}/{{x}}/{{y}}.png"
        results.append(item)
    return results


def _compute_job_params_hash(area_id: int, scene_ids: list[int], indices: list[str], params: dict[str, Any]) -> str:
    canonical = json.dumps(
        {
            "area_id": area_id,
            "scene_ids": sorted(set(scene_ids)),
            "indices": sorted(set(indices)),
            "params": params,
            "version": "s2-l2a-pipeline-v1",
        },
        sort_keys=True,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def create_and_dispatch_satellite_processing_job(
    db: Session,
    payload: SatelliteProcessJobCreate,
    actor: User,
    background_tasks: Optional[BackgroundTasks] = None,
    client_ip: Optional[str] = None,
) -> SatelliteProcessJobRead:
    from app.workers.queue import dispatch_satellite_processing_job

    area = db.get(Area, payload.area_id)
    if not area:
        raise AppError("محدوده مطالعاتی یافت نشد.", status_code=404, code="AREA_NOT_FOUND")

    scenes = list(
        db.scalars(
            select(SatelliteScene).where(
                SatelliteScene.id.in_(payload.scene_ids),
                SatelliteScene.area_id == area.id,
            )
        ).all()
    )
    if len(scenes) != len(set(payload.scene_ids)):
        raise AppError(
            "یک یا چند تصویر انتخاب‌شده یافت نشدند یا متعلق به این محدوده مطالعاتی نیستند.",
            status_code=400,
            code="INVALID_SATELLITE_SCENES",
        )

    params = {
        "cloud_mask_enabled": payload.cloud_mask_enabled,
        "cloud_probability_threshold": payload.cloud_probability_threshold,
        "resampling_method": payload.resampling_method,
        "force_reprocess": payload.force_reprocess,
    }
    p_hash = _compute_job_params_hash(area.id, payload.scene_ids, list(payload.indices), params)

    # Prevent duplicate active job or unnecessary duplicate run when force_reprocess=False
    if not payload.force_reprocess:
        existing_job = db.scalar(
            select(SatelliteProcessingJob)
            .where(
                SatelliteProcessingJob.params_hash == p_hash,
                SatelliteProcessingJob.status.in_(
                    [
                        JobStatus.QUEUED.value,
                        JobStatus.DOWNLOADING.value,
                        JobStatus.PROCESSING.value,
                        JobStatus.COMPLETED.value,
                    ]
                ),
            )
            .order_by(SatelliteProcessingJob.created_at.desc())
        )
        if existing_job:
            return SatelliteProcessJobRead.model_validate(existing_job)

    job_code = f"satjob_{uuid.uuid4().hex[:14]}"
    job = SatelliteProcessingJob(
        job_code=job_code,
        project_id=area.project_id,
        area_id=area.id,
        scene_ids_json=sorted({int(i) for i in payload.scene_ids}),
        indices_json=list(dict.fromkeys(payload.indices)),
        params_json=params,
        params_hash=p_hash,
        algorithm_version="s2-l2a-pipeline-v1",
        status=JobStatus.QUEUED.value,
        progress_percent=0,
        current_stage="در صف انتظار برای دریافت و پردازش تصاویر ماهواره‌ای",
        result_summary_json={},
        created_by_id=actor.id,
    )
    db.add(job)

    for sc in scenes:
        if sc.download_status != SceneDownloadStatus.PROCESSED.value or payload.force_reprocess:
            sc.download_status = SceneDownloadStatus.QUEUED.value

    db.flush()

    record_audit_log(
        db,
        actor=actor,
        action="SATELLITE_PROCESSING_JOB_CREATED",
        entity_type="satellite_processing_job",
        entity_id=job.id,
        details={
            "job_code": job.job_code,
            "area_id": area.id,
            "scene_ids": job.scene_ids_json,
            "indices": job.indices_json,
        },
        ip_address=client_ip,
    )
    db.commit()
    db.refresh(job)

    dispatch_satellite_processing_job(job.id, job.job_code, db, background_tasks=background_tasks)
    db.refresh(job)
    return SatelliteProcessJobRead.model_validate(job)


def list_satellite_processing_jobs(
    db: Session,
    *,
    area_id: Optional[int] = None,
    project_id: Optional[int] = None,
) -> list[SatelliteProcessJobRead]:
    stmt = select(SatelliteProcessingJob).order_by(
        SatelliteProcessingJob.created_at.desc(), SatelliteProcessingJob.id.desc()
    )
    if area_id is not None:
        stmt = stmt.where(SatelliteProcessingJob.area_id == area_id)
    if project_id is not None:
        stmt = stmt.where(SatelliteProcessingJob.project_id == project_id)
    jobs = list(db.scalars(stmt).all())
    return [SatelliteProcessJobRead.model_validate(j) for j in jobs]


def get_satellite_processing_job(db: Session, job_code_or_id: str) -> SatelliteProcessJobRead:
    if job_code_or_id.isdigit():
        job = db.get(SatelliteProcessingJob, int(job_code_or_id))
    else:
        job = db.scalar(select(SatelliteProcessingJob).where(SatelliteProcessingJob.job_code == job_code_or_id))
    if not job:
        raise AppError("Job پردازش تصاویر ماهواره‌ای یافت نشد.", status_code=404, code="SAT_JOB_NOT_FOUND")
    return SatelliteProcessJobRead.model_validate(job)


def cancel_satellite_processing_job(
    db: Session,
    job_code_or_id: str,
    actor: User,
    client_ip: Optional[str] = None,
) -> SatelliteProcessJobRead:
    if job_code_or_id.isdigit():
        job = db.get(SatelliteProcessingJob, int(job_code_or_id))
    else:
        job = db.scalar(select(SatelliteProcessingJob).where(SatelliteProcessingJob.job_code == job_code_or_id))
    if not job:
        raise AppError("Job پردازش تصاویر ماهواره‌ای یافت نشد.", status_code=404, code="SAT_JOB_NOT_FOUND")

    if job.status in {JobStatus.COMPLETED.value, JobStatus.FAILED.value, JobStatus.CANCELLED.value}:
        return SatelliteProcessJobRead.model_validate(job)

    job.cancel_requested = True
    if job.status == JobStatus.QUEUED.value:
        job.status = JobStatus.CANCELLED.value
        job.current_stage = "لغوشده توسط کاربر پیش از شروع پردازش"
        job.completed_at = utc_now()

    record_audit_log(
        db,
        actor=actor,
        action="SATELLITE_PROCESSING_JOB_CANCELLED",
        entity_type="satellite_processing_job",
        entity_id=job.id,
        details={"job_code": job.job_code},
        ip_address=client_ip,
    )
    db.commit()
    db.refresh(job)
    return SatelliteProcessJobRead.model_validate(job)
