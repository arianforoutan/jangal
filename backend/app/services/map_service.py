from datetime import date, datetime, time, timezone
from typing import Optional

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.models.entities import AnalysisLayer, AnalysisRun, Anomaly, Area, Project, SamplePlot
from app.schemas.map import (
    MapAnalysisLayerItem,
    MapAnomalyItem,
    MapAreaItem,
    MapLayersResponse,
    MapSamplePlotItem,
)


def get_map_layers(
    db: Session,
    *,
    project_id: Optional[int] = None,
    area_id: Optional[int] = None,
    include_demo: bool = False,
    status: Optional[str] = None,
    metric: Optional[str] = None,
    date_from: Optional[date] = None,
    date_to: Optional[date] = None,
) -> MapLayersResponse:
    # 1. Areas
    area_stmt = (
        select(Area, Project.name)
        .join(Project, Project.id == Area.project_id)
        .where(Project.deleted_at.is_(None))
    )
    if project_id is not None:
        area_stmt = area_stmt.where(Area.project_id == project_id)
    if area_id is not None:
        area_stmt = area_stmt.where(Area.id == area_id)
    if not include_demo:
        area_stmt = area_stmt.where(Area.is_demo.is_(False), Project.is_demo.is_(False))
    area_rows = db.execute(area_stmt).all()

    areas: list[MapAreaItem] = []
    for area, proj_name in area_rows:
        areas.append(
            MapAreaItem(
                id=area.id,
                project_id=area.project_id,
                project_name=proj_name,
                name=area.name,
                area_ha=area.area_ha,
                crs=area.crs,
                is_official_boundary=area.is_official_boundary,
                is_demo=area.is_demo,
                geom=area.geom,
            )
        )

    # 2. Sample plots
    plot_stmt = (
        select(SamplePlot)
        .options(joinedload(SamplePlot.observations))
        .join(Project, Project.id == SamplePlot.project_id)
        .where(Project.deleted_at.is_(None))
    )
    if project_id is not None:
        plot_stmt = plot_stmt.where(SamplePlot.project_id == project_id)
    if area_id is not None:
        plot_stmt = plot_stmt.where(SamplePlot.area_id == area_id)
    if not include_demo:
        plot_stmt = plot_stmt.where(SamplePlot.is_demo.is_(False))
    plots_orm = list(db.scalars(plot_stmt).unique().all())

    sample_plots: list[MapSamplePlotItem] = []
    for pl in plots_orm:
        latest_obs = sorted(pl.observations, key=lambda o: o.observed_at, reverse=True)[0] if pl.observations else None
        sample_plots.append(
            MapSamplePlotItem(
                id=pl.id,
                project_id=pl.project_id,
                plot_code=pl.plot_code,
                species=pl.species,
                elevation_m=pl.elevation_m,
                observed_at=pl.observed_at,
                latest_canopy_condition=latest_obs.canopy_condition if latest_obs else None,
                latest_severity=latest_obs.severity if latest_obs else None,
                is_demo=pl.is_demo,
                geom=pl.geom,
            )
        )

    # 3. Anomalies
    anom_stmt = (
        select(Anomaly, Area.name)
        .join(Area, Area.id == Anomaly.area_id)
        .join(Project, Project.id == Anomaly.project_id)
        .where(Project.deleted_at.is_(None))
    )
    if project_id is not None:
        anom_stmt = anom_stmt.where(Anomaly.project_id == project_id)
    if area_id is not None:
        anom_stmt = anom_stmt.where(Anomaly.area_id == area_id)
    if not include_demo:
        anom_stmt = anom_stmt.where(Anomaly.is_demo.is_(False))
    if status:
        anom_stmt = anom_stmt.where(Anomaly.status == status)
    if metric:
        anom_stmt = anom_stmt.where(Anomaly.metric == metric.upper())
    if date_from:
        dt_from = datetime.combine(date_from, time.min, tzinfo=timezone.utc)
        anom_stmt = anom_stmt.where(Anomaly.created_at >= dt_from)
    if date_to:
        dt_to = datetime.combine(date_to, time.max, tzinfo=timezone.utc)
        anom_stmt = anom_stmt.where(Anomaly.created_at <= dt_to)

    anom_stmt = anom_stmt.order_by(Anomaly.priority_score.desc(), Anomaly.id.desc())
    anom_rows = db.execute(anom_stmt).all()

    anomalies: list[MapAnomalyItem] = []
    for anom, area_name in anom_rows:
        anomalies.append(
            MapAnomalyItem(
                id=anom.id,
                code=anom.code,
                analysis_run_id=anom.analysis_run_id,
                project_id=anom.project_id,
                area_id=anom.area_id,
                area_name=area_name,
                location_title=anom.location_title,
                area_ha=anom.area_ha,
                metric=anom.metric,
                baseline_value=anom.baseline_value,
                comparison_value=anom.comparison_value,
                change_value=anom.change_value,
                priority_score=anom.priority_score,
                priority_label=anom.priority_label,
                data_quality=anom.data_quality,
                status=anom.status,
                method_version=anom.method_version,
                explanation=anom.explanation,
                limitations=anom.limitations_json or [],
                is_demo=anom.is_demo,
                created_at=anom.created_at,
                geom=anom.geom,
            )
        )

    # 4. Output Analysis Layers
    layer_stmt = (
        select(AnalysisLayer, AnalysisRun.code)
        .join(AnalysisRun, AnalysisRun.id == AnalysisLayer.analysis_run_id)
        .join(Project, Project.id == AnalysisRun.project_id)
        .where(Project.deleted_at.is_(None))
        .order_by(AnalysisLayer.created_at.desc())
        .limit(10)
    )
    if project_id is not None:
        layer_stmt = layer_stmt.where(AnalysisRun.project_id == project_id)
    if area_id is not None:
        layer_stmt = layer_stmt.where(AnalysisRun.area_id == area_id)
    if not include_demo:
        layer_stmt = layer_stmt.where(AnalysisRun.is_demo.is_(False))
    layer_rows = db.execute(layer_stmt).all()
    analysis_layers = [
        MapAnalysisLayerItem(
            id=lyr.id,
            analysis_run_id=lyr.analysis_run_id,
            analysis_code=run_code,
            name=lyr.name,
            layer_type=lyr.layer_type,
            crs=lyr.crs,
            geojson_json=lyr.geojson_json,
        )
        for lyr, run_code in layer_rows
    ]

    has_demo = (
        any(a.is_demo for a in areas)
        or any(p.is_demo for p in sample_plots)
        or any(an.is_demo for an in anomalies)
    )

    return MapLayersResponse(
        has_demo_data=has_demo,
        areas=areas,
        sample_plots=sample_plots,
        anomalies=anomalies,
        analysis_layers=analysis_layers,
    )
