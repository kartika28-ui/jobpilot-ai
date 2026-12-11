"""Idempotent index creation.

Each repository declares the indexes it needs; ``ensure_indexes`` creates
them at startup or as a deploy step. ``safe_create_index`` swallows "an
equivalent index already exists under another name" (Mongo error codes 85
``IndexOptionsConflict`` and 86 ``IndexKeySpecsConflict``) so re-running is
a no-op, following the pattern documented for Recruitment Service's
``safe_create_index`` (reference analysis §2).
"""

from collections.abc import Sequence
from typing import Any, Protocol

from pydantic import BaseModel, ConfigDict
from pymongo.errors import OperationFailure

from src.core.logging import get_logger

logger = get_logger(__name__)

_ALREADY_EXISTS_CODES = frozenset({85, 86})


class IndexSpec(BaseModel):
    model_config = ConfigDict(frozen=True)

    keys: Sequence[tuple[str, int]]
    unique: bool = False
    name: str | None = None
    partial_filter_expression: dict[str, Any] | None = None
    expire_after_seconds: int | None = None


class _IndexableCollection(Protocol):
    async def create_index(
        self,
        keys: Sequence[tuple[str, int]],
        **kwargs: Any,
    ) -> str: ...


async def safe_create_index(collection: _IndexableCollection, spec: IndexSpec) -> None:
    # Passing partialFilterExpression=None explicitly (rather than omitting
    # the keyword) makes PyMongo's async client (4.20) send a malformed
    # createIndexes command that the server rejects with a confusing,
    # unrelated-looking "requires authentication" error. Omit it entirely
    # when there is no partial filter.
    kwargs: dict[str, Any] = {"unique": spec.unique, "name": spec.name}
    if spec.partial_filter_expression is not None:
        kwargs["partialFilterExpression"] = spec.partial_filter_expression
    if spec.expire_after_seconds is not None:
        kwargs["expireAfterSeconds"] = spec.expire_after_seconds

    try:
        await collection.create_index(spec.keys, **kwargs)
    except OperationFailure as exc:
        if exc.code in _ALREADY_EXISTS_CODES:
            logger.info("index_already_exists", name=spec.name, code=exc.code)
            return
        raise


IndexRegistry = dict[str, Sequence[IndexSpec]]


class _Database(Protocol):
    def __getitem__(self, name: str) -> _IndexableCollection: ...


async def ensure_indexes(database: _Database, registry: IndexRegistry) -> None:
    """Create every index in ``registry`` (``{collection_name: specs}``), idempotently."""
    for collection_name, specs in registry.items():
        collection = database[collection_name]
        for spec in specs:
            await safe_create_index(collection, spec)
