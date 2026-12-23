import logging
from typing import Optional

from fastapi import BackgroundTasks
from redis import Redis
from rq import Queue
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.workers.tasks import (
    execute_analysis_job,
    execute_analysis_run_in_session,
    execute_satellite_job_in_session,
    execute_satellite_processing_job,
)

logger = logging.getLogger("zagros.queue")
QUEUE_NAME = "zagros_analysis_jobs"


def dispatch_analysis_job(
    run_id: int,
    job_id: str,
    db: Session,
    background_tasks: Optional[BackgroundTasks] = None,
) -> str:
    """
    Adapter that dispatches an AnalysisRun job according to JOB_EXECUTION_MODE:
    - 'rq': Enqueues into Redis/RQ worker queue (falls back to background_tasks if Redis unavailable in local dev)
    - 'background': Schedules via FastAPI BackgroundTasks
    - 'inline': Executes synchronously in the active DB session (ideal for deterministic automated tests)
    """
    settings = get_settings()
    mode = settings.JOB_EXECUTION_MODE

    if mode == "inline":
        execute_analysis_run_in_session(db, run_id)
        return "inline"

    if mode == "rq":
        try:
            redis_conn = Redis.from_url(settings.REDIS_URL, socket_connect_timeout=2)
            redis_conn.ping()
            q = Queue(QUEUE_NAME, connection=redis_conn)
            q.enqueue(execute_analysis_job, run_id, job_id=job_id, job_timeout=600)
            return "rq"
        except Exception as exc:
            logger.warning("Redis unavailable (%s); falling back to FastAPI background execution", exc)

    if background_tasks is not None:
        background_tasks.add_task(execute_analysis_job, run_id)
        return "background"

    execute_analysis_run_in_session(db, run_id)
    return "inline_fallback"


def dispatch_satellite_processing_job(
    job_db_id: int,
    job_code: str,
    db: Session,
    background_tasks: Optional[BackgroundTasks] = None,
) -> str:
    """Dispatches asynchronous satellite download & raster processing job via RQ, BackgroundTasks, or inline."""
    settings = get_settings()
    mode = settings.JOB_EXECUTION_MODE

    if mode == "inline":
        execute_satellite_job_in_session(db, job_db_id)
        return "inline"

    if mode == "rq":
        try:
            redis_conn = Redis.from_url(settings.REDIS_URL, socket_connect_timeout=2)
            redis_conn.ping()
            q = Queue(QUEUE_NAME, connection=redis_conn)
            q.enqueue(execute_satellite_processing_job, job_db_id, job_id=job_code, job_timeout=1800)
            return "rq"
        except Exception as exc:
            logger.warning("Redis unavailable (%s); falling back to FastAPI background execution", exc)

    if background_tasks is not None:
        background_tasks.add_task(execute_satellite_processing_job, job_db_id)
        return "background"

    execute_satellite_job_in_session(db, job_db_id)
    return "inline_fallback"
