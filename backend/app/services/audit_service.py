from typing import Any, Optional

from sqlalchemy.orm import Session

from app.models.entities import AuditLog, User

SENSITIVE_KEYS = {"password", "password_hash", "token", "access_token", "secret", "authorization"}


def _sanitize_details(details: Optional[dict[str, Any]]) -> dict[str, Any]:
    if not details:
        return {}
    clean: dict[str, Any] = {}
    for k, v in details.items():
        if k.lower() in SENSITIVE_KEYS:
            continue
        clean[k] = v
    return clean


def record_audit_log(
    db: Session,
    *,
    actor: Optional[User],
    action: str,
    entity_type: str,
    entity_id: str | int,
    details: Optional[dict[str, Any]] = None,
    ip_address: Optional[str] = None,
    actor_username_override: Optional[str] = None,
) -> AuditLog:
    entry = AuditLog(
        actor_id=actor.id if actor else None,
        actor_username=actor.username if actor else actor_username_override,
        action=action,
        entity_type=entity_type,
        entity_id=str(entity_id),
        details_json=_sanitize_details(details),
        ip_address=ip_address,
    )
    db.add(entry)
    db.flush()
    return entry
