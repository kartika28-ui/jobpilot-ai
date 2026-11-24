from pydantic import BaseModel

from src.schemas.common import Page


class _Item(BaseModel):
    id: str
    name: str


def test_page_holds_items_and_pagination_fields() -> None:
    page: Page[_Item] = Page(items=[_Item(id="1", name="a")], next_cursor="abc", has_more=True)

    assert page.items == [_Item(id="1", name="a")]
    assert page.next_cursor == "abc"
    assert page.has_more is True


def test_page_defaults_to_no_next_cursor_and_not_more() -> None:
    page: Page[_Item] = Page(items=[])

    assert page.next_cursor is None
    assert page.has_more is False
