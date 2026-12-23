"""
Isolated test-only fixture helper for verifying demo flag isolation, dashboard metrics,
and report exports inside in-memory unit/integration tests.
Strictly located under tests/fixtures/ and never imported or executed by the operational application.
"""
from datetime import date
import io
from pathlib import Path

from fastapi import UploadFile
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.seed import seed_database
from app.models.entities import Anomaly, Project, User
from app.models.enums import (
    CanopyCondition,
    FieldVisitResult,
    MetricType,
    ProjectStatus,
    ReviewActionType,
    SeverityLevel,
)
from app.schemas.analysis import AnalysisRunCreate
from app.schemas.anomaly import FieldVisitCreate, ReviewActionCreate
from app.schemas.project import AreaCreate, ProjectCreate
from app.services.analysis_service import create_and_dispatch_analysis
from app.services.anomaly_service import apply_expert_review_action, create_field_visit
from app.services.dataset_service import upload_and_validate_dataset
from app.services.project_service import create_project, create_project_area
from app.workers.tasks import execute_analysis_run_in_session

FIXTURES_DATA_DIR = Path(__file__).resolve().parent / "sample_data"


def seed_demo_fixtures_for_tests(db: Session) -> None:
    seed_database(db)

    existing_demo = db.scalar(select(Project).where(Project.code == "PRJ-ZAGROS-DEMO"))
    if existing_demo:
        return

    admin_user = db.scalar(select(User).where(User.role == "admin"))
    expert_user = db.scalar(select(User).where(User.role == "expert"))
    data_user = db.scalar(select(User).where(User.role == "data_manager"))
    assert admin_user and expert_user and data_user

    proj_read = create_project(
        db,
        ProjectCreate(
            code="PRJ-ZAGROS-DEMO",
            name="پایلوت آزمایشی تست واحد",
            region_name="ایلام (فیکسچر تست)",
            description="پروژه آزمایشی مجزا مخصوص تست خودکار",
            status=ProjectStatus.ACTIVE,
            is_demo=True,
        ),
        actor=admin_user,
    )

    area1 = create_project_area(
        db,
        proj_read.id,
        AreaCreate(
            name="زون ۱ تست",
            geom={
                "type": "Polygon",
                "coordinates": [
                    [
                        [46.315, 33.655],
                        [46.395, 33.655],
                        [46.405, 33.715],
                        [46.325, 33.720],
                        [46.315, 33.655],
                    ]
                ],
            },
            crs="EPSG:4326",
            is_official_boundary=False,
            is_demo=True,
        ),
        actor=data_user,
    )

    create_project_area(
        db,
        proj_read.id,
        AreaCreate(
            name="زون ۲ تست",
            geom={
                "type": "Polygon",
                "coordinates": [
                    [
                        [46.275, 33.625],
                        [46.318, 33.625],
                        [46.318, 33.662],
                        [46.275, 33.662],
                        [46.275, 33.625],
                    ]
                ],
            },
            crs="EPSG:4326",
            is_official_boundary=False,
            is_demo=True,
        ),
        actor=data_user,
    )

    plots_file = FIXTURES_DATA_DIR / "zagros_sample_plots.geojson"
    spectral_file = FIXTURES_DATA_DIR / "zagros_multitemporal_spectral_observations.csv"

    ds_ids_for_analysis: list[int] = []
    if plots_file.exists():
        up_plots = UploadFile(filename="zagros_sample_plots.geojson", file=io.BytesIO(plots_file.read_bytes()))
        upload_and_validate_dataset(
            db,
            upload=up_plots,
            name="قطعات نمونه فیکسچر تست",
            source="فیکسچر تست",
            actor=data_user,
            project_id=proj_read.id,
            area_id=area1.id,
            dataset_type="field_samples",
            acquisition_date=date(2025, 7, 11),
            period_label="2025-07",
            is_demo=True,
        )

    if spectral_file.exists():
        up_spec = UploadFile(
            filename="zagros_multitemporal_spectral_observations.csv",
            file=io.BytesIO(spectral_file.read_bytes()),
        )
        ds_spec = upload_and_validate_dataset(
            db,
            upload=up_spec,
            name="مشاهدات طیفی فیکسچر تست",
            source="فیکسچر تست",
            actor=data_user,
            project_id=proj_read.id,
            area_id=area1.id,
            acquisition_date=date(2025, 8, 17),
            period_label="2024-2025",
            is_demo=True,
        )
        ds_ids_for_analysis.append(ds_spec.id)

    settings = get_settings()
    if ds_ids_for_analysis:
        old_mode = settings.JOB_EXECUTION_MODE
        settings.JOB_EXECUTION_MODE = "inline"
        try:
            run_ndmi = create_and_dispatch_analysis(
                db,
                AnalysisRunCreate(
                    project_id=proj_read.id,
                    area_id=area1.id,
                    input_dataset_ids=ds_ids_for_analysis,
                    metric=MetricType.NDMI,
                    baseline_period="2024",
                    comparison_period="2025",
                    change_threshold=-0.10,
                    severe_threshold=-0.22,
                    max_cloud_cover=45.0,
                    is_demo=True,
                ),
                actor=expert_user,
            )
            if run_ndmi.status != "completed":
                execute_analysis_run_in_session(db, run_ndmi.id)
        finally:
            settings.JOB_EXECUTION_MODE = old_mode

        anoms = list(db.scalars(select(Anomaly).order_by(Anomaly.priority_score.desc())).all())
        if len(anoms) >= 1:
            apply_expert_review_action(
                db,
                anoms[0].id,
                ReviewActionCreate(
                    action=ReviewActionType.REFER_FIELD_VISIT,
                    comment="ارجاع تست به بازدید میدانی.",
                ),
                actor=expert_user,
            )
        if len(anoms) >= 2:
            apply_expert_review_action(
                db,
                anoms[1].id,
                ReviewActionCreate(
                    action=ReviewActionType.START_REVIEW,
                    comment="آغاز بررسی تست.",
                ),
                actor=expert_user,
            )
            create_field_visit(
                db,
                anoms[1].id,
                FieldVisitCreate(
                    visit_date=date(2025, 9, 5),
                    observer_name="کارشناس تست",
                    result=FieldVisitResult.DROUGHT_STRESS_OBSERVED,
                    canopy_condition=CanopyCondition.MODERATE_DIEBACK,
                    severity=SeverityLevel.MODERATE,
                    notes="یادداشت بازدید فیکسچر تست",
                    geom={"type": "Point", "coordinates": [46.3382, 33.6784]},
                    crs="EPSG:4326",
                ),
                actor=expert_user,
            )
