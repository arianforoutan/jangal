"""
Idempotent bootstrap utility to populate a 100% REAL Copernicus Sentinel-2 L2A
case study (is_demo=False) in the active database so the system immediately showcases
real multi-year satellite monitoring, RGB/FalseColor/NDVI/NDMI/NDRE tiles, Timeline,
Before/After comparison, and real raster anomaly detection alongside (and strictly
separated from) any demo records.
"""
from datetime import date
import logging

from sqlalchemy import select, text

from app.core.config import get_settings
from app.db.base import Base
from app.db.seed import seed_database
from app.db.session import SessionLocal, engine
import app.models  # noqa: F401
from app.models.entities import Anomaly, Area, Project, SatelliteScene, User
from app.schemas.project import AreaCreate, ProjectCreate
from app.schemas.satellite import (
    RasterAnomalyAnalysisCreate,
    SatelliteProcessJobCreate,
    SatelliteSearchRequest,
)
from app.services.analysis_service import create_and_dispatch_satellite_raster_analysis
from app.services.project_service import create_project, create_project_area
from app.services.satellite_service import (
    create_and_dispatch_satellite_processing_job,
    search_and_save_satellite_scenes,
)

logger = logging.getLogger("zagros.bootstrap_real")

REAL_PROJECT_CODE = "PRJ-MANESHT-S2-REAL"


def bootstrap_real_satellite_case_study() -> None:
    settings = get_settings()
    Base.metadata.create_all(bind=engine)
    if settings.DATABASE_URL.startswith("sqlite"):
        with engine.begin() as conn:
            cols = {row[1] for row in conn.execute(text("PRAGMA table_info(areas)")).fetchall()}
            if "monitoring_start_date" not in cols:
                conn.execute(text("ALTER TABLE areas ADD COLUMN monitoring_start_date DATE"))

    old_mode = settings.JOB_EXECUTION_MODE
    settings.JOB_EXECUTION_MODE = "inline"
    try:
        with SessionLocal() as db:
            seed_database(db)

            actor = db.scalar(select(User).where(User.username == "expert")) or db.scalar(select(User))
            if not actor:
                raise RuntimeError("No user account available for bootstrapping.")

            existing = db.scalar(
                select(Project).where(Project.code == REAL_PROJECT_CODE, Project.deleted_at.is_(None))
            )
            if existing:
                area_existing = db.scalar(select(Area).where(Area.project_id == existing.id))
                anom_existing = db.scalar(select(Anomaly).where(Anomaly.project_id == existing.id))
                if area_existing and anom_existing:
                    logger.info("Real satellite project %s is already fully bootstrapped.", REAL_PROJECT_CODE)
                    return
                proj_id = existing.id
                area = area_existing
            else:
                proj = create_project(
                    db,
                    ProjectCreate(
                        code=REAL_PROJECT_CODE,
                        name="پایش ماهواره‌ای واقعی جنگل بلوط مانشت و قلارنگ — ایلام",
                        region_name="زاگرس میانی — استان ایلام (منطقه حفاظت‌شده مانشت و قلارنگ)",
                        description=(
                            "پروژه عملیاتی متصل به داده واقعی Copernicus Sentinel-2 Level-2A جهت پایش سری زمانی "
                            "شاخص‌های NDVI، NDMI و NDRE، ماسک ابر SCL و شناسایی پهنه‌های مشکوک به تغییر پوشش گیاهی."
                        ),
                        is_demo=False,
                    ),
                    actor=actor,
                )
                proj_id = proj.id
                area = None

            if not area:
                area = create_project_area(
                    db,
                    proj_id,
                    AreaCreate(
                        name="محدوده مطالعاتی ذخیره‌گاه بلوط قلارنگ جنوبی",
                        description="محدوده واقعی پایش Sentinel-2 L2A با تفکیک ۱۰ و ۲۰ متر (بدون داده نمایشی)",
                        monitoring_start_date=date(2018, 1, 1),
                        is_official_boundary=True,
                        is_demo=False,
                        geom={
                            "type": "Polygon",
                            "coordinates": [
                                [
                                    [46.335, 33.672],
                                    [46.356, 33.672],
                                    [46.356, 33.688],
                                    [46.335, 33.688],
                                    [46.335, 33.672],
                                ]
                            ],
                        },
                    ),
                    actor=actor,
                )

            logger.info("Searching live Copernicus Sentinel-2 L2A catalog for area_id=%s ...", area.id)
            search_res = search_and_save_satellite_scenes(
                db,
                SatelliteSearchRequest(
                    area_id=area.id,
                    date_from=date(2019, 1, 1),
                    date_to=date(2025, 12, 31),
                    months=[7, 8],
                    max_cloud_cover=15.0,
                    min_aoi_coverage=95.0,
                    sampling_mode="multi_year_balanced",
                    limit=18,
                    persist_results=True,
                ),
                actor=actor,
            )

            # Select 1 clean late-summer scene per year across 2019, 2020, 2021, 2024, 2025
            picked_by_year: dict[int, int] = {}
            for sc in search_res.scenes:
                yr = sc.acquisition_date.year
                if yr in {2019, 2020, 2021, 2024, 2025} and yr not in picked_by_year:
                    picked_by_year[yr] = sc.id

            scene_ids = [picked_by_year[y] for y in sorted(picked_by_year.keys())]
            logger.info("Downloading & processing real Sentinel-2 scenes: %s", picked_by_year)

            job = create_and_dispatch_satellite_processing_job(
                db,
                SatelliteProcessJobCreate(
                    area_id=area.id,
                    scene_ids=scene_ids,
                    indices=["RGB", "FALSE_COLOR", "NDVI", "NDMI", "NDRE"],
                    cloud_mask_enabled=True,
                    resampling_method="bilinear",
                ),
                actor=actor,
            )
            logger.info("Satellite processing job %s finished with status=%s", job.job_code, job.status)

            run = create_and_dispatch_satellite_raster_analysis(
                db,
                RasterAnomalyAnalysisCreate(
                    project_id=proj_id,
                    area_id=area.id,
                    indices=["NDVI", "NDMI", "NDRE"],
                    baseline_date_from=date(2019, 1, 1),
                    baseline_date_to=date(2021, 12, 31),
                    comparison_date_from=date(2024, 1, 1),
                    comparison_date_to=date(2025, 12, 31),
                    same_season_only=True,
                    ndvi_drop_threshold=-0.04,
                    ndmi_drop_threshold=-0.04,
                    ndre_drop_threshold=-0.03,
                    min_patch_area_ha=0.10,
                    description="تحلیل واقعی سری زمانی هم‌فصل تابستان (خط مبنای ۲۰۱۹-۲۰۲۱ در برابر ۲۰۲۴-۲۰۲۵) از تصاویر Sentinel-2 L2A",
                ),
                actor=actor,
            )
            logger.info(
                "Real satellite analysis %s completed: %s",
                run.code,
                run.summary_json,
            )
    finally:
        settings.JOB_EXECUTION_MODE = old_mode


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    bootstrap_real_satellite_case_study()
