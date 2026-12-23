from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from app.core.config import get_settings
from app.core.exceptions import register_exception_handlers
from app.db.session import SessionLocal

settings = get_settings()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    # Ensure local dev SQLite schema & demo seed are initialized even if launched directly via uvicorn
    if settings.DATABASE_URL.startswith("sqlite"):
        from app.db.base import Base
        from app.db.seed import seed_database
        from app.db.session import engine
        import app.models  # noqa: F401

        Base.metadata.create_all(bind=engine)
        # Ensure newly added nullable columns exist on pre-existing local SQLite databases
        with engine.begin() as conn:
            cols = {row[1] for row in conn.execute(text("PRAGMA table_info(areas)")).fetchall()}
            if "monitoring_start_date" not in cols:
                conn.execute(text("ALTER TABLE areas ADD COLUMN monitoring_start_date DATE"))
        with SessionLocal() as db:
            seed_database(db)
    yield


def create_application() -> FastAPI:
    app = FastAPI(
        title=settings.APP_NAME,
        version=settings.APP_VERSION,
        description=(
            "ماژول تصمیم‌یار پایش تغییرات و اولویت‌بندی بازدید در جنگل‌های بلوط زاگرس. "
            "توجه: خروجی‌های این سامانه پشتیبان تصمیم کارشناسی هستند و تشخیص قطعی بیماری یا علت زوال محسوب نمی‌شوند."
        ),
        openapi_url="/openapi.json",
        docs_url="/docs",
        redoc_url="/redoc",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["Content-Disposition"],
    )

    register_exception_handlers(app)

    @app.get(f"{settings.API_V1_PREFIX}/health", tags=["System"])
    def health_check():
        db_ok = False
        try:
            with SessionLocal() as db:
                db.execute(text("SELECT 1"))
                db_ok = True
        except Exception:
            db_ok = False
        return {
            "status": "ok" if db_ok else "degraded",
            "service": settings.APP_NAME,
            "version": settings.APP_VERSION,
            "database": "connected" if db_ok else "disconnected",
            "decision_support_disclaimer": "ابزار پشتیبان تصمیم کارشناسی — جایگزین تشخیص میدانی نیست.",
        }

    # Mount v1 router when available
    try:
        from app.api.v1.router import api_router

        app.include_router(api_router, prefix=settings.API_V1_PREFIX)
    except ImportError:
        pass

    return app


app = create_application()
