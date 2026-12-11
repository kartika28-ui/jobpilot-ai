"""Records sensitive-action audit events (CLAUDE.md §11, security-design.md §9).

The PII check runs here, not in the repository, so every caller gets it
for free rather than having to remember to scrub metadata themselves.
"""

from typing import Any

from src.core.exceptions import ValidationFailedError
from src.core.logging import is_sensitive_key
from src.repositories.audit_logs import AuditLogRepository
from src.schemas.audit import ActorType, AuditActor, AuditEntity, AuditLogEntry


class AuditService:
    def __init__(self, repository: AuditLogRepository) -> None:
        self._repository = repository

    async def record(
        self,
        *,
        actor_type: ActorType,
        actor_id: str | None,
        candidate_id: str | None,
        action: str,
        entity: AuditEntity | None = None,
        metadata: dict[str, Any] | None = None,
        request_id: str | None = None,
    ) -> AuditLogEntry:
        resolved_metadata = metadata or {}
        for key in resolved_metadata:
            if is_sensitive_key(key):
                raise ValidationFailedError(
                    f"Audit metadata key {key!r} may contain PII and is not allowed."
                )

        return await self._repository.append(
            actor=AuditActor(type=actor_type, id=actor_id),
            candidate_id=candidate_id,
            action=action,
            entity=entity,
            metadata=resolved_metadata,
            request_id=request_id,
        )
