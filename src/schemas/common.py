"""Models shared across layers."""

from typing import Generic, TypeVar

from pydantic import BaseModel, ConfigDict

ItemT = TypeVar("ItemT", bound=BaseModel)


class Page(BaseModel, Generic[ItemT]):  # noqa: UP046 — keep pydantic's documented generic style
    """A page of cursor-paginated results."""

    model_config = ConfigDict(frozen=True)

    items: list[ItemT]
    next_cursor: str | None = None
    has_more: bool = False
