"""Persistence for the `audit_logs` collection (database-design.md §3.4).

Insert-only by construction: this class defines `append` and nothing that
updates or removes an existing entry. Retention is a TTL index, not
application code, so an entry expires even if no cleanup job ever runs.
"""

from datetime import UTC, datetime
from typing import Any

from pymongo.asynchronous.database import AsyncDatabase

from src.database.index_registry import IndexRegistry, IndexSpec
from src.repositories.base import BaseRepository
from src.schemas.audit import AuditActor, AuditEntity, AuditLogEntry

COLLECTION_NAME = "audit_logs"

# CLAUDE.md §19.11: audit logs are retained 1 year.
RETENTION_SECONDS = 365 * 24 * 60 * 60

AUDIT_LOG_INDEXES: IndexRegistry = {
    COLLECTION_NAME: [
        IndexSpec(keys=[("candidate_id", 1), ("at", -1)], name="by_candidate_at"),
        IndexSpec(keys=[("action", 1), ("at", -1)], name="by_action_at"),
        IndexSpec(keys=[("at", 1)], name="ttl_at", expire_after_seconds=RETENTION_SECONDS),
    ],
}


class AuditLogRepository(BaseRepository[AuditLogEntry]):
    def __init__(self, database: AsyncDatabase[dict[str, Any]]) -> None:
        super().__init__(database, COLLECTION_NAME, AuditLogEntry)

    async def append(
        self,
        *,
        actor: AuditActor,
        candidate_id: str | None,
        action: str,
        entity: AuditEntity | None,
        metadata: dict[str, Any],
        request_id: str | None,
    ) -> AuditLogEntry:
        document = {
            "actor": actor.model_dump(),
            "candidate_id": candidate_id,
            "action": action,
            "entity": entity.model_dump() if entity is not None else None,
            "metadata": metadata,
            "request_id": request_id,
            "at": datetime.now(UTC),
        }
        result = await self._collection.insert_one(document)
        return self._parse({**document, "_id": result.inserted_id})
