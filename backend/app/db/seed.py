"""
Operational database user bootstrap.
Ensures initial organizational role accounts exist when initializing a new environment.
Strictly does NOT insert any demo projects, synthetic satellite observations, fake areas,
placeholder anomalies, or sample field visits into the operational database.
"""
import logging

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import hash_password
from app.db.session import SessionLocal
from app.models.entities import User
from app.models.enums import UserRole

logger = logging.getLogger("zagros.seed")


def seed_database(db: Session) -> None:
    settings = get_settings()

    default_users = [
        (
            settings.INITIAL_ADMIN_USERNAME,
            "مدیر سامانه",
            "admin@rifr.local",
            settings.INITIAL_ADMIN_PASSWORD,
            UserRole.ADMIN,
        ),
        (
            "expert",
            "کارشناس پایش جنگل",
            "expert@rifr.local",
            "Expert@Zagros1405",
            UserRole.EXPERT,
        ),
        (
            "gis_manager",
            "کارشناس داده و GIS",
            "gis@rifr.local",
            "Data@Zagros1405",
            UserRole.DATA_MANAGER,
        ),
        (
            "supervisor",
            "ناظر سازمانی",
            "supervisor@rifr.local",
            "Viewer@Zagros1405",
            UserRole.VIEWER,
        ),
    ]

    for uname, fname, email, pwd, role in default_users:
        existing = db.scalar(select(User).where(or_(User.username == uname, User.email == email)))
        if not existing:
            db.add(
                User(
                    username=uname,
                    full_name=fname,
                    email=email,
                    password_hash=hash_password(pwd),
                    role=role.value,
                    is_active=True,
                )
            )
    db.commit()
    logger.info("Operational role accounts verified (no demo data seeded).")


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    with SessionLocal() as db:
        seed_database(db)


if __name__ == "__main__":
    main()
