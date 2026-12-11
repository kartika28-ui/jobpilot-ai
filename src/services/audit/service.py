"""Records sensitive-action audit events (CLAUDE.md §11, security-design.md §9).

The PII check runs here, not in the repository, so every caller gets it
for free rather than having to remember to scrub metadata themselves.
"""

from collections.abc import Mapping
from typing import Any

from src.core.exceptions import ValidationFailedError
from src.core.logging import is_sensitive_key
from src.repositories.audit_logs import AuditLogRepository
from src.schemas.audit import ActorType, AuditActor, AuditEntity, AuditLogEntry


def _find_sensitive_key(value: Any) -> str | None:
    """Recurse into dicts and lists the same way the logger's redactor
    does, so a worker that nests metadata one level deeper than the
    first caller did can't bypass this check by accident.
    """
    if isinstance(value, Mapping):
        for key, nested in value.items():
            if is_sensitive_key(str(key)):
                return str(key)
            found = _find_sensitive_key(nested)
            if found is not None:
                return found
    elif isinstance(value, list | tuple):
        for item in value:
            found = _find_sensitive_key(item)
            if found is not None:
                return found
    return None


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
        offending_key = _find_sensitive_key(resolved_metadata)
        if offending_key is not None:
            raise ValidationFailedError(
                f"Audit metadata key {offending_key!r} may contain PII and is not allowed."
            )

        return await self._repository.append(
            actor=AuditActor(type=actor_type, id=actor_id),
            candidate_id=candidate_id,
            action=action,
            entity=entity,
            metadata=resolved_metadata,
            request_id=request_id,
        )
