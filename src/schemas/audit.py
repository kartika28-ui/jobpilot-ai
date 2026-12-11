"""The audit_logs schema (database-design.md §3.4).

Append-only and PII-free by construction: nothing here stores a value
``AuditService.record()`` would reject, and ``AuditLogRepository`` exposes
no method that could change or remove an existing entry.
"""

from datetime import datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict

__all__ = ["ActorType", "AuditActor", "AuditEntity", "AuditLogEntry"]


class ActorType(StrEnum):
    CANDIDATE = "candidate"
    SYSTEM = "system"
    ADMIN = "admin"


class AuditActor(BaseModel):
    model_config = ConfigDict(frozen=True)

    type: ActorType
    id: str | None = None


class AuditEntity(BaseModel):
    model_config = ConfigDict(frozen=True)

    kind: str
    id: str


class AuditLogEntry(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: str
    actor: AuditActor
    candidate_id: str | None
    action: str
    entity: AuditEntity | None
    metadata: dict[str, Any]
    request_id: str | None
    at: datetime
