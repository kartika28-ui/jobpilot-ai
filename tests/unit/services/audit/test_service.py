from datetime import UTC, datetime
from typing import Any

import pytest

from src.core.exceptions import ValidationFailedError
from src.schemas.audit import ActorType, AuditActor, AuditEntity, AuditLogEntry
from src.services.audit.service import AuditService


class _FakeAuditLogRepository:
    def __init__(self) -> None:
        self.appended: list[dict[str, Any]] = []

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
        self.appended.append(
            {
                "actor": actor,
                "candidate_id": candidate_id,
                "action": action,
                "entity": entity,
                "metadata": metadata,
                "request_id": request_id,
            }
        )
        return AuditLogEntry(
            id="entry-1",
            actor=actor,
            candidate_id=candidate_id,
            action=action,
            entity=entity,
            metadata=metadata,
            request_id=request_id,
            at=datetime.now(UTC),
        )


async def test_record_appends_with_the_given_fields() -> None:
    repository = _FakeAuditLogRepository()
    service = AuditService(repository)

    entry = await service.record(
        actor_type=ActorType.CANDIDATE,
        actor_id="candidate-1",
        candidate_id="candidate-1",
        action="candidate.registered",
        request_id="req-1",
    )

    assert entry.action == "candidate.registered"
    assert repository.appended[0]["candidate_id"] == "candidate-1"
    assert repository.appended[0]["actor"] == AuditActor(type=ActorType.CANDIDATE, id="candidate-1")


async def test_record_rejects_a_sensitive_metadata_key() -> None:
    repository = _FakeAuditLogRepository()
    service = AuditService(repository)

    with pytest.raises(ValidationFailedError):
        await service.record(
            actor_type=ActorType.CANDIDATE,
            actor_id="candidate-1",
            candidate_id="candidate-1",
            action="candidate.login",
            metadata={"email": "someone@example.com"},
        )


async def test_record_rejects_a_sensitive_key_nested_inside_a_dict() -> None:
    repository = _FakeAuditLogRepository()
    service = AuditService(repository)

    with pytest.raises(ValidationFailedError):
        await service.record(
            actor_type=ActorType.CANDIDATE,
            actor_id="candidate-1",
            candidate_id="candidate-1",
            action="candidate.login",
            metadata={"details": {"email": "someone@example.com"}},
        )


async def test_record_rejects_a_sensitive_key_nested_inside_a_list() -> None:
    repository = _FakeAuditLogRepository()
    service = AuditService(repository)

    with pytest.raises(ValidationFailedError):
        await service.record(
            actor_type=ActorType.CANDIDATE,
            actor_id="candidate-1",
            candidate_id="candidate-1",
            action="candidate.login",
            metadata={"items": [{"ok": 1}, {"phone": "555-1234"}]},
        )


async def test_two_record_calls_each_produce_their_own_entry() -> None:
    repository = _FakeAuditLogRepository()
    service = AuditService(repository)

    await service.record(
        actor_type=ActorType.CANDIDATE, actor_id="c1", candidate_id="c1", action="candidate.login"
    )
    await service.record(
        actor_type=ActorType.CANDIDATE, actor_id="c1", candidate_id="c1", action="candidate.login"
    )

    assert len(repository.appended) == 2
