from datetime import date
from typing import Any, Optional
import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.exceptions import AppError
from app.db.base import utc_now
from app.db.spatial import validate_and_normalize_geojson_geometry
from app.models.entities import Anomaly, Area, Dataset, Project, SatelliteScene, User
from app.schemas.project import (
    AreaCreate,
    AreaRead,
    AreaUpdate,
    ProjectCreate,
    ProjectDetailRead,
    ProjectRead,
    ProjectUpdate,
)
from app.services.audit_service import record_audit_log


def _enrich_area_read(db: Session, area: Area, project_name: Optional[str] = None) -> AreaRead:
    scenes_count = db.scalar(select(func.count(SatelliteScene.id)).where(SatelliteScene.area_id == area.id)) or 0
    processed_count = (
        db.scalar(
            select(func.count(SatelliteScene.id)).where(
                SatelliteScene.area_id == area.id, SatelliteScene.download_status == "processed"
            )
        )
        or 0
    )
    data = AreaRead.model_validate(area)
    if project_name:
        data.project_name = project_name
    data.scenes_count = int(scenes_count)
    data.processed_scenes_count = int(processed_count)
    return data


def _extract_raw_geometry(geom_input: dict[str, Any]) -> dict[str, Any]:
    if geom_input.get("type") == "Feature" and isinstance(geom_input.get("geometry"), dict):
        return geom_input["geometry"]
    if geom_input.get("type") == "FeatureCollection" and geom_input.get("features"):
        first_feat = geom_input["features"][0]
        if isinstance(first_feat, dict) and isinstance(first_feat.get("geometry"), dict):
            return first_feat["geometry"]
    return geom_input


def _enrich_project_read(db: Session, project: Project) -> ProjectRead:
    areas_count = db.scalar(select(func.count(Area.id)).where(Area.project_id == project.id)) or 0
    datasets_count = (
        db.scalar(
            select(func.count(Dataset.id)).where(Dataset.project_id == project.id, Dataset.deleted_at.is_(None))
        )
        or 0
    )
    anomalies_count = db.scalar(select(func.count(Anomaly.id)).where(Anomaly.project_id == project.id)) or 0

    data = ProjectRead.model_validate(project)
    data.areas_count = int(areas_count)
    data.datasets_count = int(datasets_count)
    data.anomalies_count = int(anomalies_count)
    return data


def list_projects(db: Session, include_demo: bool = False) -> list[ProjectRead]:
    stmt = select(Project).where(Project.deleted_at.is_(None)).order_by(Project.created_at.desc())
    if not include_demo:
        stmt = stmt.where(Project.is_demo.is_(False))
    projects = list(db.scalars(stmt).all())
    return [_enrich_project_read(db, p) for p in projects]


def get_project_detail(db: Session, project_id: int) -> ProjectDetailRead:
    project = db.scalar(select(Project).where(Project.id == project_id, Project.deleted_at.is_(None)))
    if not project:
        raise AppError("پروژه مورد نظر یافت نشد.", status_code=404, code="PROJECT_NOT_FOUND")
    base = _enrich_project_read(db, project)
    areas_orm = list(db.scalars(select(Area).where(Area.project_id == project.id).order_by(Area.id.asc())).all())
    areas_read = [_enrich_area_read(db, a, project.name) for a in areas_orm]
    return ProjectDetailRead(**base.model_dump(), areas=areas_read)


def create_project(
    db: Session,
    payload: ProjectCreate,
    actor: User,
    client_ip: Optional[str] = None,
) -> ProjectRead:
    code = (payload.code or f"PRJ-{uuid.uuid4().hex[:6].upper()}").strip().upper()
    existing = db.scalar(select(Project).where(Project.code == code))
    if existing:
        raise AppError("کد پروژه تکراری است.", status_code=409, code="PROJECT_CODE_EXISTS")

    project = Project(
        code=code,
        name=payload.name.strip(),
        region_name=payload.region_name.strip() if payload.region_name else None,
        description=payload.description.strip() if payload.description else None,
        status=payload.status.value,
        is_demo=payload.is_demo,
        created_by_id=actor.id,
    )
    db.add(project)
    db.flush()

    record_audit_log(
        db,
        actor=actor,
        action="PROJECT_CREATED",
        entity_type="project",
        entity_id=project.id,
        details={"code": project.code, "name": project.name},
        ip_address=client_ip,
    )
    db.commit()
    db.refresh(project)
    return _enrich_project_read(db, project)


def update_project(
    db: Session,
    project_id: int,
    payload: ProjectUpdate,
    actor: User,
    client_ip: Optional[str] = None,
) -> ProjectRead:
    project = db.scalar(select(Project).where(Project.id == project_id, Project.deleted_at.is_(None)))
    if not project:
        raise AppError("پروژه مورد نظر یافت نشد.", status_code=404, code="PROJECT_NOT_FOUND")

    changes: dict[str, object] = {}
    if payload.name is not None:
        project.name = payload.name.strip()
        changes["name"] = project.name
    if payload.region_name is not None:
        project.region_name = payload.region_name.strip() or None
        changes["region_name"] = project.region_name
    if payload.description is not None:
        project.description = payload.description.strip() or None
        changes["description"] = "updated"
    if payload.status is not None:
        project.status = payload.status.value
        changes["status"] = project.status

    record_audit_log(
        db,
        actor=actor,
        action="PROJECT_UPDATED",
        entity_type="project",
        entity_id=project.id,
        details=changes,
        ip_address=client_ip,
    )
    db.commit()
    db.refresh(project)
    return _enrich_project_read(db, project)


def delete_project_soft(
    db: Session,
    project_id: int,
    actor: User,
    client_ip: Optional[str] = None,
) -> None:
    project = db.scalar(select(Project).where(Project.id == project_id, Project.deleted_at.is_(None)))
    if not project:
        raise AppError("پروژه مورد نظر یافت نشد.", status_code=404, code="PROJECT_NOT_FOUND")
    project.deleted_at = utc_now()
    project.status = "archived"
    record_audit_log(
        db,
        actor=actor,
        action="PROJECT_SOFT_DELETED",
        entity_type="project",
        entity_id=project.id,
        details={"code": project.code},
        ip_address=client_ip,
    )
    db.commit()


def list_project_areas(db: Session, project_id: int) -> list[AreaRead]:
    project = db.scalar(select(Project).where(Project.id == project_id, Project.deleted_at.is_(None)))
    if not project:
        raise AppError("پروژه مورد نظر یافت نشد.", status_code=404, code="PROJECT_NOT_FOUND")
    areas = list(db.scalars(select(Area).where(Area.project_id == project_id).order_by(Area.id.asc())).all())
    return [_enrich_area_read(db, a, project.name) for a in areas]


def list_all_areas(db: Session, include_demo: bool = False) -> list[AreaRead]:
    stmt = (
        select(Area, Project.name)
        .join(Project, Project.id == Area.project_id)
        .where(Project.deleted_at.is_(None))
        .order_by(Area.is_demo.asc(), Area.created_at.desc(), Area.id.desc())
    )
    if not include_demo:
        stmt = stmt.where(Area.is_demo.is_(False), Project.is_demo.is_(False))
    rows = db.execute(stmt).all()
    return [_enrich_area_read(db, area, proj_name) for area, proj_name in rows]


def create_project_area(
    db: Session,
    project_id: int,
    payload: AreaCreate,
    actor: User,
    client_ip: Optional[str] = None,
) -> AreaRead:
    project = db.scalar(select(Project).where(Project.id == project_id, Project.deleted_at.is_(None)))
    if not project:
        raise AppError("پروژه مورد نظر یافت نشد.", status_code=404, code="PROJECT_NOT_FOUND")

    geom_input = _extract_raw_geometry(payload.geom)

    try:
        normalized_geom, bbox, area_ha = validate_and_normalize_geojson_geometry(
            geom_input,
            expected_types={"Polygon", "MultiPolygon"},
            source_crs=payload.crs,
        )
    except ValueError as exc:
        raise AppError(str(exc), status_code=400, code="INVALID_AREA_GEOMETRY") from exc

    area = Area(
        project_id=project.id,
        name=payload.name.strip(),
        description=payload.description.strip() if payload.description else None,
        geom=normalized_geom,
        crs="EPSG:4326",
        area_ha=area_ha,
        bbox_json=bbox,
        is_official_boundary=payload.is_official_boundary,
        is_demo=payload.is_demo,
        monitoring_start_date=payload.monitoring_start_date or date(2017, 1, 1),
    )
    db.add(area)
    db.flush()

    record_audit_log(
        db,
        actor=actor,
        action="AREA_CREATED",
        entity_type="area",
        entity_id=area.id,
        details={
            "project_id": project.id,
            "name": area.name,
            "area_ha": area.area_ha,
            "monitoring_start_date": area.monitoring_start_date.isoformat() if area.monitoring_start_date else None,
        },
        ip_address=client_ip,
    )
    db.commit()
    db.refresh(area)
    return _enrich_area_read(db, area, project.name)


def update_project_area(
    db: Session,
    project_id: int,
    area_id: int,
    payload: AreaUpdate,
    actor: User,
    client_ip: Optional[str] = None,
) -> AreaRead:
    project = db.scalar(select(Project).where(Project.id == project_id, Project.deleted_at.is_(None)))
    if not project:
        raise AppError("پروژه مورد نظر یافت نشد.", status_code=404, code="PROJECT_NOT_FOUND")
    area = db.get(Area, area_id)
    if not area or area.project_id != project.id:
        raise AppError("محدوده مطالعاتی مورد نظر یافت نشد.", status_code=404, code="AREA_NOT_FOUND")

    changes: dict[str, Any] = {}
    if payload.name is not None:
        area.name = payload.name.strip()
        changes["name"] = area.name
    if payload.description is not None:
        area.description = payload.description.strip() or None
        changes["description"] = "updated"
    if payload.is_official_boundary is not None:
        area.is_official_boundary = payload.is_official_boundary
        changes["is_official_boundary"] = area.is_official_boundary
    if payload.monitoring_start_date is not None:
        area.monitoring_start_date = payload.monitoring_start_date
        changes["monitoring_start_date"] = area.monitoring_start_date.isoformat()
    if payload.geom is not None:
        geom_input = _extract_raw_geometry(payload.geom)
        try:
            normalized_geom, bbox, area_ha = validate_and_normalize_geojson_geometry(
                geom_input,
                expected_types={"Polygon", "MultiPolygon"},
                source_crs=payload.crs,
            )
        except ValueError as exc:
            raise AppError(str(exc), status_code=400, code="INVALID_AREA_GEOMETRY") from exc
        area.geom = normalized_geom
        area.bbox_json = bbox
        area.area_ha = area_ha
        changes["area_ha"] = area_ha

    record_audit_log(
        db,
        actor=actor,
        action="AREA_UPDATED",
        entity_type="area",
        entity_id=area.id,
        details=changes,
        ip_address=client_ip,
    )
    db.commit()
    db.refresh(area)
    return _enrich_area_read(db, area, project.name)
