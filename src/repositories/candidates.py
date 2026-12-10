"""Persistence for the `candidates` collection (database-design.md §3.1).

Email is the natural key for login. The unique index on `email_login` is
what actually prevents a duplicate registration under concurrency; the
service layer's pre-check is just a fast path for the common case.
"""

from datetime import UTC, datetime
from typing import Any

from pymongo.asynchronous.database import AsyncDatabase
from pymongo.errors import DuplicateKeyError

from src.core.exceptions import ConflictError
from src.database.index_registry import IndexRegistry, IndexSpec
from src.repositories.base import BaseRepository
from src.schemas.candidate import Candidate, CandidateStatus, Role

COLLECTION_NAME = "candidates"

CANDIDATE_INDEXES: IndexRegistry = {
    COLLECTION_NAME: [IndexSpec(keys=[("email_login", 1)], unique=True, name="uniq_email_login")],
}


class CandidateRepository(BaseRepository[Candidate]):
    def __init__(self, database: AsyncDatabase[dict[str, Any]]) -> None:
        super().__init__(database, COLLECTION_NAME, Candidate)

    async def find_by_email(self, email: str) -> Candidate | None:
        document = await self._collection.find_one({"email_login": email.lower()})
        return self._parse(document) if document else None

    async def create(self, *, email: str, password_hash: str, role: Role) -> Candidate:
        now = datetime.now(UTC)
        document = {
            "email_login": email.lower(),
            "password_hash": password_hash,
            "role": role.value,
            "status": CandidateStatus.ACTIVE.value,
            "created_at": now,
            "updated_at": now,
        }
        try:
            result = await self._collection.insert_one(document)
        except DuplicateKeyError as exc:
            raise ConflictError("An account with this email already exists.") from exc
        return self._parse({**document, "_id": result.inserted_id})
