from collections.abc import Sequence
from typing import Any

import pytest
from pymongo.errors import OperationFailure

from src.database.index_registry import IndexSpec, safe_create_index


class _FakeCollection:
    def __init__(self, raise_code: int | None = None) -> None:
        self.calls: list[dict[str, Any]] = []
        self._raise_code = raise_code

    async def create_index(self, keys: Sequence[tuple[str, int]], **kwargs: Any) -> str:
        self.calls.append({"keys": keys, "kwargs": kwargs})
        if self._raise_code is not None:
            raise OperationFailure("conflict", code=self._raise_code)
        name = kwargs.get("name")
        return name or "ix"


async def test_creates_index_with_given_spec() -> None:
    collection = _FakeCollection()
    spec = IndexSpec(keys=[("candidate_id", 1)], unique=True, name="ix_candidate")

    await safe_create_index(collection, spec)

    assert collection.calls == [
        {"keys": [("candidate_id", 1)], "kwargs": {"unique": True, "name": "ix_candidate"}}
    ]


async def test_omits_partial_filter_expression_kwarg_when_absent() -> None:
    # Passing partialFilterExpression=None explicitly (rather than omitting
    # the keyword) makes PyMongo's async client send a malformed
    # createIndexes command — see safe_create_index's comment. Regression
    # test: the keyword must not appear in the call at all when unset.
    collection = _FakeCollection()

    await safe_create_index(collection, IndexSpec(keys=[("a", 1)]))

    assert "partialFilterExpression" not in collection.calls[0]["kwargs"]


async def test_passes_partial_filter_expression() -> None:
    collection = _FakeCollection()
    spec = IndexSpec(keys=[("code", 1)], unique=True, partial_filter_expression={"deleted": False})

    await safe_create_index(collection, spec)

    assert collection.calls[0]["kwargs"]["partialFilterExpression"] == {"deleted": False}


@pytest.mark.parametrize("code", [85, 86])
async def test_swallows_equivalent_index_already_exists_errors(code: int) -> None:
    collection = _FakeCollection(raise_code=code)

    await safe_create_index(collection, IndexSpec(keys=[("a", 1)]))  # does not raise


async def test_reraises_other_operation_failures() -> None:
    collection = _FakeCollection(raise_code=11000)

    with pytest.raises(OperationFailure):
        await safe_create_index(collection, IndexSpec(keys=[("a", 1)]))


async def test_safe_create_index_passes_expire_after_seconds() -> None:
    collection = _FakeCollection()
    spec = IndexSpec(keys=[("at", 1)], name="ttl_at", expire_after_seconds=31536000)

    await safe_create_index(collection, spec)

    assert collection.calls[0]["kwargs"]["expireAfterSeconds"] == 31536000
