import logging
from typing import Any
import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.base import utc_now
from app.db.session import SessionLocal
from app.models.entities import (
    AnalysisLayer,
    AnalysisRun,
    Anomaly,
    Area,
    Dataset,
    FieldVisit,
    ReviewEvent,
    SamplePlot,
    SatelliteProcessingJob,
    SatelliteScene,
)
from app.models.enums import AnomalyWorkflowStatus, JobStatus, SceneDownloadStatus, ValidationStatus
from app.processing.anomaly_detector import run_baseline_anomaly_detection
from app.processing.raster_anomaly_detector import run_satellite_raster_anomaly_detection
from app.processing.satellite_pipeline import process_single_satellite_scene

logger = logging.getLogger("zagros.worker")


def execute_analysis_run_in_session(db: Session, run_id: int) -> None:
    """Executes the GIS baseline anomaly analysis for AnalysisRun(id=run_id)."""
    run = db.get(AnalysisRun, run_id)
    if not run:
        logger.error("AnalysisRun %s not found", run_id)
        return

    if run.status == JobStatus.CANCELLED.value:
        return

    run.status = (
        JobStatus.PROCESSING.value if run.method == "satellite_raster_timeseries" else JobStatus.RUNNING.value
    )
    run.started_at = utc_now()
    run.progress_percent = 15
    run.current_stage = "بارگیری و کنترل کیفیت داده‌های ورودی"
    db.commit()

    try:
        plots = list(db.scalars(select(SamplePlot).where(SamplePlot.project_id == run.project_id)).all())
        plot_geoms = [p.geom for p in plots if p.geom]
        change_raster_prod = None

        if run.method == "satellite_raster_timeseries":
            area = db.get(Area, run.area_id)
            if not area:
                raise ValueError("محدوده مطالعاتی تحلیل یافت نشد.")
            run.progress_percent = 45
            run.current_stage = "مقایسه پیکسل‌به‌پیکسل رسترهای Sentinel-2 با خط مبنای هم‌فصل و استخراج پهنه‌ها"
            db.commit()

            indices_req = (run.params_json or {}).get("indices") or [run.metric]
            candidates, summary, change_raster_prod = run_satellite_raster_anomaly_detection(
                db,
                area=area,
                indices=list(indices_req),
                baseline_period=run.baseline_period,
                comparison_period=run.comparison_period,
                sample_plot_geoms=plot_geoms,
                params=run.params_json or {},
                actor_id=run.created_by_id,
                analysis_run_id=run.id,
                method_version=run.version,
            )
        else:
            ds_ids = [int(i) for i in (run.input_dataset_ids_json or [])]
            datasets = list(
                db.scalars(select(Dataset).where(Dataset.id.in_(ds_ids), Dataset.deleted_at.is_(None))).all()
            )
            # Preserve input ordering from ds_ids
            ds_by_id = {d.id: d for d in datasets}
            ordered_datasets = [ds_by_id[i] for i in ds_ids if i in ds_by_id]

            if not ordered_datasets:
                raise ValueError("QUALITY_STOP: هیچ مجموعه داده معتبری برای اجرای تحلیل یافت نشد.")

            quarantined = [d.code for d in ordered_datasets if d.validation_status != ValidationStatus.VALID.value]
            if quarantined:
                raise ValueError(
                    f"QUALITY_STOP: مجموعه داده‌های غیرمعتبر یا در قرنطینه مجاز به ورود به تحلیل نیستند: {', '.join(quarantined)}"
                )

            run.progress_percent = 45
            run.current_stage = f"محاسبه شاخص {run.metric} و مقایسه با دوره مرجع ({run.baseline_period})"
            db.commit()

            bundles: list[dict[str, Any]] = []
            for ds in ordered_datasets:
                bundles.append(
                    {
                        "id": ds.id,
                        "code": ds.code,
                        "name": ds.name,
                        "period_label": ds.period_label or (ds.acquisition_date.isoformat() if ds.acquisition_date else None),
                        "is_demo": ds.is_demo or run.is_demo,
                        "records": ds.extracted_records_json or [],
                    }
                )

            candidates, summary = run_baseline_anomaly_detection(
                metric=run.metric,
                baseline_period=run.baseline_period,
                comparison_period=run.comparison_period,
                dataset_Bundles=bundles,
                sample_plot_geoms=plot_geoms,
                params=run.params_json or {},
                method_version=run.version,
            )

        db.refresh(run)
        if run.status == JobStatus.CANCELLED.value:
            return

        run.progress_percent = 80
        run.current_stage = "ثبت لایه مکانی خروجی و پهنه‌های مشکوک به تغییر پوشش گیاهی"
        db.commit()

        # Replace untouched ('new', zero reviews, zero visits) anomalies from earlier raster runs on this area
        # so re-running detection after downloading new imagery updates the map cleanly without stacking duplicates,
        # while 100% preserving every anomaly that has expert review events or field visits.
        if run.method == "satellite_raster_timeseries" and not run.is_demo:
            reviewed_ids = select(ReviewEvent.anomaly_id)
            visited_ids = select(FieldVisit.anomaly_id)
            stale_new_anoms = list(
                db.scalars(
                    select(Anomaly).where(
                        Anomaly.area_id == run.area_id,
                        Anomaly.is_demo.is_(False),
                        Anomaly.status == AnomalyWorkflowStatus.NEW.value,
                        Anomaly.id.not_in(reviewed_ids),
                        Anomaly.id.not_in(visited_ids),
                    )
                ).all()
            )
            for old_a in stale_new_anoms:
                db.delete(old_a)
            db.flush()

        max_anom_id = int(db.scalar(select(func.max(Anomaly.id))) or 0)
        geojson_features: list[dict[str, Any]] = []

        for idx, cand in enumerate(candidates):
            anom_seq = max_anom_id + idx + 1
            anom_code = f"anom_{anom_seq:06d}_{uuid.uuid4().hex[:4]}"
            anomaly = Anomaly(
                code=anom_code,
                analysis_run_id=run.id,
                project_id=run.project_id,
                area_id=run.area_id,
                location_title=cand.location_title,
                geom=cand.geom,
                crs="EPSG:4326",
                area_ha=cand.area_ha,
                metric=cand.metric,
                baseline_value=cand.baseline_value,
                comparison_value=cand.comparison_value,
                change_value=cand.change_value,
                algorithm_signal=cand.algorithm_signal,
                priority_score=cand.priority_score,
                priority_label=cand.priority_label,
                priority_breakdown_json=cand.priority_breakdown,
                metric_values_json=cand.metric_values,
                evidence_json=cand.evidence,
                data_quality=cand.data_quality,
                data_quality_json=cand.data_quality_detail,
                method_version=run.version,
                explanation=cand.explanation,
                limitations_json=cand.limitations,
                status=AnomalyWorkflowStatus.NEW.value,
                is_demo=cand.is_demo or run.is_demo,
            )
            db.add(anomaly)
            geojson_features.append(
                {
                    "type": "Feature",
                    "properties": {
                        "code": anom_code,
                        "location_title": cand.location_title,
                        "metric": cand.metric,
                        "change_value": cand.change_value,
                        "priority_score": cand.priority_score,
                        "priority_label": cand.priority_label,
                        "data_quality": cand.data_quality,
                        "is_demo": cand.is_demo or run.is_demo,
                    },
                    "geometry": cand.geom,
                }
            )

        if change_raster_prod is not None:
            db.add(
                AnalysisLayer(
                    analysis_run_id=run.id,
                    name=f"رستر تغییرات زمانی {run.metric} ({run.comparison_period} نسبت به {run.baseline_period})",
                    layer_type="temporal_change_raster",
                    crs=change_raster_prod.crs,
                    file_id=change_raster_prod.file_id,
                    geojson_json=None,
                    metadata_json={
                        "derived_raster_product_id": change_raster_prod.id,
                        "tile_url_template": f"/api/v1/rasters/{change_raster_prod.id}/tiles/{{z}}/{{x}}/{{y}}.png",
                        "wgs84_bounds": change_raster_prod.wgs84_bounds_json,
                    },
                )
            )

        out_layer = AnalysisLayer(
            analysis_run_id=run.id,
            name=f"لایه ناهنجاری {run.metric} ({run.comparison_period} نسبت به {run.baseline_period})",
            layer_type="anomaly_vector",
            crs="EPSG:4326",
            geojson_json={"type": "FeatureCollection", "features": geojson_features},
            metadata_json=summary,
        )
        db.add(out_layer)

        run.status = JobStatus.COMPLETED.value
        run.progress_percent = 100
        run.current_stage = "تحلیل با موفقیت تکمیل شد"
        run.summary_json = summary
        run.is_demo = bool(summary.get("is_demo") or run.is_demo)
        run.completed_at = utc_now()
        db.commit()

    except ValueError as exc:
        msg = str(exc)
        if msg.startswith("QUALITY_STOP:"):
            clean_msg = msg.replace("QUALITY_STOP:", "").strip()
            run.status = JobStatus.STOPPED_QUALITY.value
            run.current_stage = "متوقف‌شده به علت محدودیت کیفیت یا کفایت داده"
            run.error_message = clean_msg
        else:
            run.status = JobStatus.FAILED.value
            run.current_stage = "خطا در پردازش تحلیل"
            run.error_message = msg
        run.progress_percent = 100
        run.completed_at = utc_now()
        db.commit()

    except Exception as exc:
        logger.exception("AnalysisRun %s failed unexpectedly", run_id)
        run.status = JobStatus.FAILED.value
        run.progress_percent = 100
        run.current_stage = "خطای سیستمی در اجرای پردازش"
        run.error_message = f"خطا در اجرای پردازش مکانی: {type(exc).__name__}"
        run.completed_at = utc_now()
        db.commit()


def execute_analysis_job(run_id: int) -> None:
    """Entrypoint executed by RQ worker or background thread with its own DB session."""
    with SessionLocal() as db:
        execute_analysis_run_in_session(db, run_id)


def execute_satellite_job_in_session(db: Session, job_id: int) -> None:
    """Executes asynchronous Sentinel-2 band download, masking, resampling, and index GeoTIFF generation."""
    job = db.get(SatelliteProcessingJob, job_id)
    if not job:
        logger.error("SatelliteProcessingJob %s not found", job_id)
        return

    if job.cancel_requested or job.status == JobStatus.CANCELLED.value:
        job.status = JobStatus.CANCELLED.value
        job.current_stage = "لغوشده توسط کاربر"
        job.completed_at = utc_now()
        db.commit()
        return

    job.started_at = utc_now()
    job.status = JobStatus.DOWNLOADING.value
    job.progress_percent = 5
    job.current_stage = "آماده‌سازی ارتباط با سرویس ماهواره‌ای و بررسی محدوده AOI"
    db.commit()

    try:
        area = db.get(Area, job.area_id)
        if not area:
            raise ValueError("محدوده مطالعاتی (AOI) یافت نشد.")

        scene_ids = [int(i) for i in (job.scene_ids_json or [])]
        scenes = list(
            db.scalars(
                select(SatelliteScene)
                .where(SatelliteScene.id.in_(scene_ids), SatelliteScene.area_id == area.id)
                .order_by(SatelliteScene.acquisition_date.asc())
            ).all()
        )
        if not scenes:
            raise ValueError("هیچ تصویر ماهواره‌ای معتبری برای پردازش یافت نشد.")

        total = len(scenes)
        processed_summary: list[dict[str, Any]] = []

        for idx, sc in enumerate(scenes):
            db.refresh(job)
            if job.cancel_requested:
                job.status = JobStatus.CANCELLED.value
                job.current_stage = f"پردازش پس از {idx} تصویر به درخواست کاربر لغو شد"
                job.completed_at = utc_now()
                db.commit()
                return

            base_pct = int(5 + (idx / total) * 90)

            def _on_stage(phase: str, msg: str, _base: int = base_pct, _tot: int = total) -> None:
                job.status = JobStatus.DOWNLOADING.value if phase == "downloading" else JobStatus.PROCESSING.value
                offset = 2 if phase == "downloading" else max(4, int(45 / _tot))
                job.progress_percent = min(95, _base + offset)
                job.current_stage = f"({idx + 1}/{_tot}) {msg}"
                db.commit()

            products = process_single_satellite_scene(
                db,
                scene=sc,
                area=area,
                requested_products=list(job.indices_json or ["RGB", "FALSE_COLOR", "NDVI", "NDMI", "NDRE"]),
                params=job.params_json or {},
                processing_job_id=job.id,
                actor_id=job.created_by_id,
                stage_callback=_on_stage,
            )

            ndvi_prod = next((p for p in products if p.product_type == "NDVI"), None)
            ndmi_prod = next((p for p in products if p.product_type == "NDMI"), None)
            ndre_prod = next((p for p in products if p.product_type == "NDRE"), None)
            ref_prod = ndvi_prod or ndmi_prod or (products[0] if products else None)

            processed_summary.append(
                {
                    "scene_id": sc.id,
                    "product_id": sc.product_id,
                    "acquisition_date": sc.acquisition_date.date().isoformat(),
                    "products": [p.product_type for p in products],
                    "valid_pixel_percent": ref_prod.valid_pixel_percent if ref_prod else None,
                    "cloud_masked_percent": ref_prod.cloud_masked_percent if ref_prod else None,
                    "ndvi_median": ndvi_prod.median_value if ndvi_prod else None,
                    "ndmi_median": ndmi_prod.median_value if ndmi_prod else None,
                    "ndre_median": ndre_prod.median_value if ndre_prod else None,
                }
            )

        job.status = JobStatus.COMPLETED.value
        job.progress_percent = 100
        job.current_stage = f"دریافت و پردازش واقعی {len(processed_summary)} تصویر ماهواره‌ای با موفقیت تکمیل شد"
        summary_payload: dict[str, Any] = {
            "processed_scenes_count": len(processed_summary),
            "indices": job.indices_json,
            "algorithm_version": job.algorithm_version,
            "scenes": processed_summary,
        }
        job.result_summary_json = summary_payload
        job.error_message = None
        job.completed_at = utc_now()
        db.commit()

        # Automatically extract/update suspected vegetation change patches whenever the area has >= 2 processed scenes
        total_area_processed = int(
            db.scalar(
                select(func.count(SatelliteScene.id)).where(
                    SatelliteScene.area_id == area.id,
                    SatelliteScene.download_status == SceneDownloadStatus.PROCESSED.value,
                )
            )
            or 0
        )
        if total_area_processed >= 2:
            try:
                from app.services.analysis_service import run_auto_satellite_anomaly_detection_for_area

                auto_run = run_auto_satellite_anomaly_detection_for_area(
                    db,
                    area_id=area.id,
                    actor_id=job.created_by_id,
                    execute_inline=True,
                )
                detected_cnt = int((auto_run.summary_json or {}).get("detected_anomalies_count", 0))
                summary_payload["auto_analysis_run_id"] = auto_run.id
                summary_payload["auto_detected_anomalies_count"] = detected_cnt
                job.result_summary_json = dict(summary_payload)
                job.current_stage = (
                    f"پردازش {len(processed_summary)} تصویر تکمیل شد و {detected_cnt} پهنه مشکوک در محدوده شناسایی گردید"
                )
                db.commit()
            except Exception as auto_exc:
                logger.warning("Auto anomaly detection skipped/failed for area %s: %s", area.id, auto_exc)

    except Exception as exc:
        logger.exception("SatelliteProcessingJob %s failed", job_id)
        job.status = JobStatus.FAILED.value
        job.progress_percent = 100
        job.current_stage = "خطا در دریافت یا پردازش تصویر ماهواره‌ای"
        job.error_message = str(exc)
        job.completed_at = utc_now()
        # Mark any stuck downloading/queued scenes as failed
        for sid in (job.scene_ids_json or []):
            sc = db.get(SatelliteScene, int(sid))
            if sc and sc.download_status in {SceneDownloadStatus.QUEUED.value, SceneDownloadStatus.DOWNLOADING.value}:
                sc.download_status = SceneDownloadStatus.FAILED.value
        db.commit()


def execute_satellite_processing_job(job_id: int) -> None:
    """Entrypoint executed by RQ worker or background task with its own DB session."""
    with SessionLocal() as db:
        execute_satellite_job_in_session(db, job_id)
