"""Typed MongoDB repository base classes.

``BaseRepository`` gives every domain repository ObjectId handling and
cursor pagination, returning validated Pydantic models instead of raw
dicts. ``OwnedRepository`` adds the candidate-ownership boundary: every
public method requires a ``candidate_id`` and folds it into the filter, so
a repository method simply cannot be called without it (security-design
§3's object-level isolation).
"""

from datetime import datetime
from typing import Any, Generic, TypeVar

from bson import ObjectId
from bson.errors import InvalidId
from pydantic import BaseModel
from pymongo.asynchronous.collection import AsyncCollection
from pymongo.asynchronous.database import AsyncDatabase

from src.core.exceptions import ValidationFailedError
from src.repositories.cursor import decode_cursor, encode_cursor
from src.schemas.common import Page

ModelT = TypeVar("ModelT", bound=BaseModel)

DEFAULT_PAGE_SIZE = 20
MAX_PAGE_SIZE = 100

_SORT = [("created_at", -1), ("_id", -1)]


class BaseRepository(Generic[ModelT]):  # noqa: UP046 — keep pydantic's documented generic style
    """Common access patterns for a MongoDB collection.

    ``model`` must have an ``id: str`` field; documents are expected to
    carry a ``created_at`` field for pagination ordering.
    """

    def __init__(
        self, database: AsyncDatabase[dict[str, Any]], collection_name: str, model: type[ModelT]
    ) -> None:
        self._collection: AsyncCollection[dict[str, Any]] = database[collection_name]
        self._model = model

    @staticmethod
    def to_object_id(raw_id: str) -> ObjectId | None:
        try:
            return ObjectId(raw_id)
        except (InvalidId, TypeError):
            return None

    def _parse(self, document: dict[str, Any]) -> ModelT:
        return self._model.model_validate({**document, "id": str(document["_id"])})

    async def find_by_id(self, doc_id: str) -> ModelT | None:
        object_id = self.to_object_id(doc_id)
        if object_id is None:
            return None
        document = await self._collection.find_one({"_id": object_id})
        return self._parse(document) if document else None

    async def list_page(
        self,
        query: dict[str, Any],
        *,
        limit: int = DEFAULT_PAGE_SIZE,
        cursor: str | None = None,
    ) -> Page[ModelT]:
        if not 0 < limit <= MAX_PAGE_SIZE:
            raise ValidationFailedError(f"limit must be between 1 and {MAX_PAGE_SIZE}.")

        effective_query = dict(query)
        if cursor is not None:
            effective_query = {"$and": [query, self._after_clause(decode_cursor(cursor))]}

        raw_docs = await (
            self._collection.find(effective_query).sort(_SORT).limit(limit + 1).to_list(limit + 1)
        )
        has_more = len(raw_docs) > limit
        page_docs = raw_docs[:limit]

        next_cursor = None
        if has_more and page_docs:
            next_cursor = self._cursor_for(page_docs[-1])

        items = [self._parse(d) for d in page_docs]
        return Page(items=items, next_cursor=next_cursor, has_more=has_more)

    @staticmethod
    def _after_clause(after: dict[str, Any]) -> dict[str, Any]:
        created_at = datetime.fromisoformat(after["created_at"])
        return {
            "$or": [
                {"created_at": {"$lt": created_at}},
                {"created_at": created_at, "_id": {"$lt": ObjectId(after["id"])}},
            ]
        }

    @staticmethod
    def _cursor_for(document: dict[str, Any]) -> str:
        created_at = document["created_at"]
        # created_at round-trips through the cursor as JSON, so it must be a
        # JSON-serialisable value — stored as an ISO string, not a datetime.
        serialised = created_at.isoformat() if hasattr(created_at, "isoformat") else created_at
        return encode_cursor({"created_at": serialised, "id": str(document["_id"])})


class OwnedRepository(BaseRepository[ModelT]):
    """A repository whose every document belongs to exactly one candidate.

    There is no method that can read or page through this collection
    without a ``candidate_id`` — it is always the first argument and is
    always folded into the filter.
    """

    owner_field = "candidate_id"

    async def find_by_id(self, candidate_id: str, doc_id: str) -> ModelT | None:  # type: ignore[override]
        object_id = self.to_object_id(doc_id)
        if object_id is None:
            return None
        document = await self._collection.find_one(
            {"_id": object_id, self.owner_field: candidate_id}
        )
        return self._parse(document) if document else None

    async def list_page(  # type: ignore[override]
        self,
        candidate_id: str,
        query: dict[str, Any] | None = None,
        *,
        limit: int = DEFAULT_PAGE_SIZE,
        cursor: str | None = None,
    ) -> Page[ModelT]:
        owned_query = {self.owner_field: candidate_id, **(query or {})}
        return await super().list_page(owned_query, limit=limit, cursor=cursor)
