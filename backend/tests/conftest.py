from collections.abc import Generator
from pathlib import Path
import tempfile

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.config import get_settings
from app.core.security import hash_password, login_rate_limiter
from app.db.base import Base
from app.db.session import get_db
from app.main import app
from app.models.entities import User
from app.models.enums import UserRole


@pytest.fixture()
def temp_storage_dir() -> Generator[Path, None, None]:
    with tempfile.TemporaryDirectory() as tmpdir:
        settings = get_settings()
        old_dir = settings.STORAGE_DIR
        old_mode = settings.JOB_EXECUTION_MODE
        settings.STORAGE_DIR = tmpdir
        settings.JOB_EXECUTION_MODE = "inline"
        try:
            yield Path(tmpdir)
        finally:
            settings.STORAGE_DIR = old_dir
            settings.JOB_EXECUTION_MODE = old_mode


@pytest.fixture()
def db_session(temp_storage_dir: Path) -> Generator[Session, None, None]:
    login_rate_limiter._attempts.clear()
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

    session = TestingSessionLocal()
    # Create standard test users for all 4 roles
    users = [
        User(
            username="admin_test",
            full_name="مدیر سامانه تست",
            email="admin@test.zagros.local",
            password_hash=hash_password("AdminPass123!"),
            role=UserRole.ADMIN.value,
            is_active=True,
        ),
        User(
            username="expert_test",
            full_name="کارشناس جنگل تست",
            email="expert@test.zagros.local",
            password_hash=hash_password("ExpertPass123!"),
            role=UserRole.EXPERT.value,
            is_active=True,
        ),
        User(
            username="data_test",
            full_name="مدیر داده مکانی تست",
            email="data@test.zagros.local",
            password_hash=hash_password("DataPass123!"),
            role=UserRole.DATA_MANAGER.value,
            is_active=True,
        ),
        User(
            username="viewer_test",
            full_name="ناظر مدیریتی تست",
            email="viewer@test.zagros.local",
            password_hash=hash_password("ViewerPass123!"),
            role=UserRole.VIEWER.value,
            is_active=True,
        ),
        User(
            username="disabled_test",
            full_name="کاربر غیرفعال",
            email="disabled@zagros.local",
            password_hash=hash_password("Disabled123!"),
            role=UserRole.EXPERT.value,
            is_active=False,
        ),
    ]
    session.add_all(users)
    session.commit()

    try:
        yield session
    finally:
        session.close()
        Base.metadata.drop_all(bind=engine)


@pytest.fixture()
def client(db_session: Session) -> Generator[TestClient, None, None]:
    def _override_get_db():
        try:
            yield db_session
        finally:
            pass

    app.dependency_overrides[get_db] = _override_get_db
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


def auth_headers(client: TestClient, username: str, password: str) -> dict[str, str]:
    resp = client.post("/api/v1/auth/login", json={"username": username, "password": password})
    assert resp.status_code == 200, resp.text
    token = resp.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}
