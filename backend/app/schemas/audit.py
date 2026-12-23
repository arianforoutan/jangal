from datetime import datetime
from typing import Any, Optional

from pydantic import BaseModel, ConfigDict


class AuditLogRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    actor_id: Optional[int] = None
    actor_username: Optional[str] = None
    action: str
    entity_type: str
    entity_id: str
    details_json: dict[str, Any]
    ip_address: Optional[str] = None
    timestamp: datetime
