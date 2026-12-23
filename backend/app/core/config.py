from functools import lru_cache
from pathlib import Path
from typing import List

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


BACKEND_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(
            str(BACKEND_ROOT / ".env"),
            str(BACKEND_ROOT.parent / ".env"),
            ".env",
        ),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    APP_NAME: str = "سامانه تصمیم‌یار پایش زوال بلوط زاگرس"
    APP_VERSION: str = "0.1.0-mvp"
    APP_ENV: str = "development"
    APP_DEBUG: bool = False
    API_V1_PREFIX: str = "/api/v1"

    # Security
    SECRET_KEY: str = "zagros-local-dev-only-key-override-in-production-32bytes"
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 480
    LOGIN_RATE_LIMIT_PER_MINUTE: int = 15

    # Database (Defaults to deterministic backend/zagros_dev.sqlite3 if DATABASE_URL not set; Docker sets PostgreSQL+PostGIS)
    DATABASE_URL: str = f"sqlite:///{(BACKEND_ROOT / 'zagros_dev.sqlite3').as_posix()}"

    # Redis & Background Jobs
    REDIS_URL: str = "redis://localhost:6379/0"
    JOB_EXECUTION_MODE: str = "background"  # rq | background | inline

    # Storage & Uploads
    STORAGE_DIR: str = str(Path(__file__).resolve().parents[2] / "storage")
    MAX_UPLOAD_SIZE_MB: int = 50
    ALLOWED_UPLOAD_EXTENSIONS: str = "geojson,json,csv,xlsx,tif,tiff,zip,gpkg,jpg,jpeg,png,pdf"

    # Initial Admin & Operational Setup (Demo data strictly disabled in operational runtime)
    SEED_DEMO_DATA: bool = False
    INITIAL_ADMIN_USERNAME: str = "admin"
    INITIAL_ADMIN_PASSWORD: str = "Admin@Zagros1405"

    # CORS
    CORS_ORIGINS: str = "http://localhost:3000,http://localhost:5173,http://127.0.0.1:3000,http://127.0.0.1:5173"

    # Copernicus Data Space Ecosystem (CDSE) & Sentinel-2 L2A Configuration (Strictly via Env Vars)
    CDSE_STAC_URL: str = "https://stac.dataspace.copernicus.eu/v1"
    CDSE_ODATA_URL: str = "https://catalogue.dataspace.copernicus.eu/odata/v1"
    CDSE_DOWNLOAD_URL: str = "https://download.dataspace.copernicus.eu/odata/v1"
    CDSE_TOKEN_URL: str = (
        "https://identity.dataspace.copernicus.eu/auth/realms/CDSE/protocol/openid-connect/token"
    )
    CDSE_CLIENT_ID: str = "cdse-public"
    CDSE_CLIENT_SECRET: str = ""
    CDSE_USERNAME: str = ""
    CDSE_PASSWORD: str = ""
    CDSE_S3_ENDPOINT: str = "https://eodata.dataspace.copernicus.eu"
    CDSE_S3_ACCESS_KEY: str = ""
    CDSE_S3_SECRET_KEY: str = ""

    # Free Public Open-Data COG Mirror for Copernicus Sentinel-2 L2A (AWS Open Data / EarthSearch STAC v1)
    OPEN_S2_COG_STAC_URL: str = "https://earth-search.aws.element84.com/v1"
    ALLOW_OPEN_COG_FALLBACK: bool = True
    SATELLITE_HTTP_TIMEOUT_SECONDS: float = 45.0

    @property
    def has_cdse_oidc_credentials(self) -> bool:
        return bool((self.CDSE_USERNAME.strip() and self.CDSE_PASSWORD.strip()) or self.CDSE_CLIENT_SECRET.strip())

    @property
    def has_cdse_s3_credentials(self) -> bool:
        return bool(self.CDSE_S3_ACCESS_KEY.strip() and self.CDSE_S3_SECRET_KEY.strip())

    @property
    def cors_origins_list(self) -> List[str]:
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]

    @property
    def allowed_extensions_set(self) -> set[str]:
        return {e.strip().lower().lstrip(".") for e in self.ALLOWED_UPLOAD_EXTENSIONS.split(",") if e.strip()}

    @property
    def max_upload_bytes(self) -> int:
        return self.MAX_UPLOAD_SIZE_MB * 1024 * 1024

    @field_validator("JOB_EXECUTION_MODE")
    @classmethod
    def validate_job_mode(cls, v: str) -> str:
        allowed = {"rq", "background", "inline"}
        mode = v.strip().lower()
        if mode not in allowed:
            raise ValueError(f"JOB_EXECUTION_MODE must be one of {allowed}")
        return mode


@lru_cache
def get_settings() -> Settings:
    return Settings()
