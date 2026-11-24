import pytest

from src.core.exceptions import ValidationFailedError
from src.repositories.cursor import decode_cursor, encode_cursor


def test_round_trips_a_simple_payload() -> None:
    cursor = encode_cursor({"created_at": "2026-01-01T00:00:00+00:00", "id": "abc123"})

    assert decode_cursor(cursor) == {"created_at": "2026-01-01T00:00:00+00:00", "id": "abc123"}


def test_tampered_cursor_is_rejected() -> None:
    cursor = encode_cursor({"id": "abc123"})
    tampered = cursor[:-4] + ("A" if cursor[-4] != "A" else "B") + cursor[-3:]

    with pytest.raises(ValidationFailedError):
        decode_cursor(tampered)


def test_garbage_cursor_is_rejected() -> None:
    with pytest.raises(ValidationFailedError):
        decode_cursor("not-a-real-cursor")


def test_empty_cursor_is_rejected() -> None:
    with pytest.raises(ValidationFailedError):
        decode_cursor("")


def test_cursors_for_different_payloads_differ() -> None:
    assert encode_cursor({"id": "a"}) != encode_cursor({"id": "b"})
