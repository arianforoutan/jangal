from datetime import date
from typing import Optional
import uuid

from fastapi import UploadFile
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.core.exceptions import AppError
from app.models.entities import Area, DataFile, Dataset, FieldObservation, Project, SamplePlot, User
from app.models.enums import DatasetType, ValidationStatus
from app.processing.validation import profile_and_validate_dataset_file
from app.schemas.dataset import DatasetDetailRead, DatasetUpdate
from app.services.audit_service import record_audit_log
from app.services.file_service import resolve_storage_path, save_upload_file

DATASET_UPLOAD_EXTENSIONS = {"geojson", "json", "csv", "xlsx", "tif", "tiff", "zip", "gpkg"}


def list_datasets(
    db: Session,
    project_id: Optional[int] = None,
    validation_status: Optional[str] = None,
    dataset_type: Optional[str] = None,
    include_demo: bool = False,
) -> list[Dataset]:
    stmt = (
        select(Dataset)
        .options(joinedload(Dataset.data_file))
        .where(Dataset.deleted_at.is_(None))
        .order_by(Dataset.created_at.desc())
    )
    if not include_demo:
        stmt = stmt.where(Dataset.is_demo.is_(False))
    if project_id is not None:
        stmt = stmt.where(Dataset.project_id == project_id)
    if validation_status:
        stmt = stmt.where(Dataset.validation_status == validation_status)
    if dataset_type:
        stmt = stmt.where(Dataset.dataset_type == dataset_type)
    return list(db.scalars(stmt).all())


def get_dataset_detail(db: Session, dataset_id: int) -> DatasetDetailRead:
    stmt = (
        select(Dataset)
        .options(joinedload(Dataset.data_file))
        .where(Dataset.id == dataset_id, Dataset.deleted_at.is_(None))
    )
    dataset = db.scalar(stmt)
    if not dataset:
        raise AppError("مجموعه داده مورد نظر یافت نشد.", status_code=404, code="DATASET_NOT_FOUND")

    detail = DatasetDetailRead.model_validate(dataset)
    records = dataset.extracted_records_json or []
    detail.sample_records = records[:25]
    return detail


def _ingest_sample_plots_from_valid_dataset(db: Session, dataset: Dataset) -> int:
    """If dataset_type == field_samples and valid, populates SamplePlot & FieldObservation entities."""
    if (
        dataset.dataset_type != DatasetType.FIELD_SAMPLES.value
        or dataset.validation_status != ValidationStatus.VALID.value
        or not dataset.project_id
    ):
        return 0

    created_count = 0
    for rec in dataset.extracted_records_json or []:
        geom = rec.get("geometry")
        if not geom or geom.get("type") != "Point":
            continue
        obs_date_val = None
        if rec.get("date"):
            try:
                obs_date_val = date.fromisoformat(str(rec["date"])[:10])
            except ValueError:
                obs_date_val = dataset.acquisition_date

        plot = SamplePlot(
            project_id=dataset.project_id,
            area_id=dataset.area_id,
            dataset_id=dataset.id,
            plot_code=str(rec.get("zone_id") or f"PLT-{created_count + 1}"),
            geom=geom,
            crs="EPSG:4326",
            species=str(rec.get("species") or "بلوط ایرانی (Quercus brantii)"),
            elevation_m=rec.get("elevation_m"),
            observed_at=obs_date_val,
            is_demo=dataset.is_demo,
        )
        db.add(plot)
        db.flush()

        if obs_date_val:
            obs = FieldObservation(
                plot_id=plot.id,
                observed_at=obs_date_val,
                canopy_condition=str(rec.get("canopy_condition") or "healthy"),
                severity=str(rec.get("severity") or "none"),
                crown_cover_percent=rec.get("canopy_cover"),
                notes="ثبت خودکار از مجموعه داده قطعات نمونه میدانی",
            )
            db.add(obs)
        created_count += 1
    return created_count


def upload_and_validate_dataset(
    db: Session,
    *,
    upload: UploadFile,
    name: str,
    source: str,
    actor: User,
    project_id: Optional[int] = None,
    area_id: Optional[int] = None,
    dataset_type: Optional[str] = None,
    acquisition_date: Optional[date] = None,
    period_label: Optional[str] = None,
    declared_crs: Optional[str] = None,
    description: Optional[str] = None,
    is_demo: bool = False,
    client_ip: Optional[str] = None,
) -> Dataset:
    if project_id is not None:
        proj = db.scalar(select(Project).where(Project.id == project_id, Project.deleted_at.is_(None)))
        if not proj:
            raise AppError("پروژه انتخاب‌شده معتبر نیست.", status_code=404, code="PROJECT_NOT_FOUND")
    if area_id is not None:
        area = db.get(Area, area_id)
        if not area or (project_id and area.project_id != project_id):
            raise AppError("محدوده مکانی انتخاب‌شده با پروژه همخوانی ندارد.", status_code=400, code="INVALID_AREA")

    data_file, disk_path, is_duplicate = save_upload_file(
        db, upload, actor, allowed_extensions_override=DATASET_UPLOAD_EXTENSIONS
    )

    outcome = profile_and_validate_dataset_file(
        file_path=disk_path,
        extension=data_file.extension,
        declared_crs=declared_crs,
        requested_dataset_type=dataset_type,
    )

    if is_duplicate and "duplicate_file_checksum" not in outcome.quality_flags:
        outcome.quality_flags.append("duplicate_file_checksum")
        outcome.metadata["duplicate_warning"] = "فایلی با هش SHA-256 یکسان قبلاً در سامانه بارگذاری شده است."

    code = f"DS-{uuid.uuid4().hex[:8].upper()}"
    dataset = Dataset(
        code=code,
        project_id=project_id,
        area_id=area_id,
        name=name.strip(),
        description=description.strip() if description else None,
        dataset_type=outcome.dataset_type,
        file_format=outcome.file_format,
        source=source.strip() or "بارگذاری کارشناس",
        acquisition_date=acquisition_date,
        period_label=period_label.strip() if period_label else None,
        file_id=data_file.id,
        crs=outcome.crs,
        bbox_json=outcome.bbox,
        feature_count=outcome.feature_count,
        validation_status=outcome.validation_status,
        quality_level=outcome.quality_level,
        quality_flags_json=outcome.quality_flags,
        validation_errors_json=outcome.errors,
        metadata_json=outcome.metadata,
        extracted_records_json=outcome.extracted_records,
        is_demo=is_demo,
        created_by_id=actor.id,
    )
    db.add(dataset)
    db.flush()

    plots_ingested = _ingest_sample_plots_from_valid_dataset(db, dataset)
    if plots_ingested > 0:
        dataset.metadata_json = {**dataset.metadata_json, "ingested_sample_plots": plots_ingested}

    record_audit_log(
        db,
        actor=actor,
        action="DATASET_UPLOADED",
        entity_type="dataset",
        entity_id=dataset.id,
        details={
            "code": dataset.code,
            "format": dataset.file_format,
            "validation_status": dataset.validation_status,
            "size_bytes": data_file.size_bytes,
            "is_duplicate": is_duplicate,
        },
        ip_address=client_ip,
    )
    db.commit()
    db.refresh(dataset)
    return dataset


def revalidate_dataset(
    db: Session,
    dataset_id: int,
    declared_crs: Optional[str],
    actor: User,
    client_ip: Optional[str] = None,
) -> Dataset:
    stmt = (
        select(Dataset)
        .options(joinedload(Dataset.data_file))
        .where(Dataset.id == dataset_id, Dataset.deleted_at.is_(None))
    )
    dataset = db.scalar(stmt)
    if not dataset or not dataset.data_file:
        raise AppError("مجموعه داده یا فایل فیزیکی آن یافت نشد.", status_code=404, code="DATASET_NOT_FOUND")

    disk_path = resolve_storage_path(dataset.data_file.storage_key)
    if not disk_path.exists():
        raise AppError("فایل فیزیکی روی دیسک یافت نشد.", status_code=404, code="STORAGE_FILE_MISSING")

    outcome = profile_and_validate_dataset_file(
        file_path=disk_path,
        extension=dataset.data_file.extension,
        declared_crs=declared_crs or dataset.crs,
        requested_dataset_type=dataset.dataset_type,
    )
    dataset.crs = outcome.crs
    dataset.bbox_json = outcome.bbox
    dataset.feature_count = outcome.feature_count
    dataset.validation_status = outcome.validation_status
    dataset.quality_level = outcome.quality_level
    dataset.quality_flags_json = outcome.quality_flags
    dataset.validation_errors_json = outcome.errors
    dataset.metadata_json = outcome.metadata
    dataset.extracted_records_json = outcome.extracted_records

    record_audit_log(
        db,
        actor=actor,
        action="DATASET_REVALIDATED",
        entity_type="dataset",
        entity_id=dataset.id,
        details={"validation_status": dataset.validation_status, "crs": dataset.crs},
        ip_address=client_ip,
    )
    db.commit()
    db.refresh(dataset)
    return dataset


def update_dataset_metadata(
    db: Session,
    dataset_id: int,
    payload: DatasetUpdate,
    actor: User,
    client_ip: Optional[str] = None,
) -> Dataset:
    dataset = db.scalar(
        select(Dataset).options(joinedload(Dataset.data_file)).where(Dataset.id == dataset_id, Dataset.deleted_at.is_(None))
    )
    if not dataset:
        raise AppError("مجموعه داده یافت نشد.", status_code=404, code="DATASET_NOT_FOUND")

    if payload.project_id is not None:
        proj = db.scalar(select(Project).where(Project.id == payload.project_id, Project.deleted_at.is_(None)))
        if not proj:
            raise AppError("پروژه یافت نشد.", status_code=404, code="PROJECT_NOT_FOUND")
        dataset.project_id = payload.project_id
    if payload.area_id is not None:
        area = db.get(Area, payload.area_id)
        if not area:
            raise AppError("محدوده مکانی یافت نشد.", status_code=404, code="AREA_NOT_FOUND")
        dataset.area_id = payload.area_id
    if payload.name is not None:
        dataset.name = payload.name.strip()
    if payload.description is not None:
        dataset.description = payload.description.strip() or None
    if payload.source is not None:
        dataset.source = payload.source.strip()
    if payload.period_label is not None:
        dataset.period_label = payload.period_label.strip() or None

    record_audit_log(
        db,
        actor=actor,
        action="DATASET_UPDATED",
        entity_type="dataset",
        entity_id=dataset.id,
        details={"project_id": dataset.project_id, "area_id": dataset.area_id},
        ip_address=client_ip,
    )
    db.commit()
    db.refresh(dataset)
    return dataset
