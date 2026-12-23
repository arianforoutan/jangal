from fastapi import APIRouter

from app.api.v1.endpoints import (
    analyses,
    anomalies,
    audit_logs,
    auth,
    dashboard,
    datasets,
    files,
    jobs,
    map,
    projects,
    rasters,
    reports,
    satellite,
    timeline,
    users,
    visits,
)

api_router = APIRouter()
api_router.include_router(auth.router)
api_router.include_router(users.router)
api_router.include_router(dashboard.router)
api_router.include_router(projects.router)
api_router.include_router(datasets.router)
api_router.include_router(files.router)
api_router.include_router(analyses.router)
api_router.include_router(jobs.router)
api_router.include_router(satellite.router)
api_router.include_router(rasters.router)
api_router.include_router(timeline.router)
api_router.include_router(map.router)
api_router.include_router(anomalies.router)
api_router.include_router(visits.router)
api_router.include_router(reports.router)
api_router.include_router(audit_logs.router)
