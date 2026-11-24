"""Signed, opaque pagination cursors.

A cursor encodes the sort-key values of the last item on the page as JSON,
HMAC-signed so a client can't construct one to skip the owner filter or
jump to an arbitrary offset. The payload itself is still visible to anyone
who base64-decodes it (this is signing, not encryption) — it must never
carry anything sensitive, only sort-key values.
"""

import base64
import hashlib
import hmac
import json
from typing import Any

from src.core.config import get_settings
from src.core.exceptions import ValidationFailedError

_DIGEST_SIZE = hashlib.sha256().digest_size
_INVALID_CURSOR_MESSAGE = "Invalid pagination cursor."


def _sign(payload: bytes) -> bytes:
    key = get_settings().security.cursor_signing_key.encode()
    return hmac.new(key, payload, hashlib.sha256).digest()


def encode_cursor(values: dict[str, Any]) -> str:
    payload = json.dumps(values, separators=(",", ":"), sort_keys=True).encode()
    return base64.urlsafe_b64encode(payload + _sign(payload)).decode()


def decode_cursor(cursor: str) -> dict[str, Any]:
    try:
        raw = base64.urlsafe_b64decode(cursor.encode())
    except ValueError:  # includes binascii.Error, a ValueError subclass
        raise ValidationFailedError(_INVALID_CURSOR_MESSAGE) from None

    if len(raw) <= _DIGEST_SIZE:
        raise ValidationFailedError(_INVALID_CURSOR_MESSAGE)

    payload, signature = raw[:-_DIGEST_SIZE], raw[-_DIGEST_SIZE:]
    if not hmac.compare_digest(_sign(payload), signature):
        raise ValidationFailedError(_INVALID_CURSOR_MESSAGE)

    try:
        decoded: dict[str, Any] = json.loads(payload)
    except json.JSONDecodeError:
        raise ValidationFailedError(_INVALID_CURSOR_MESSAGE) from None
    return decoded
