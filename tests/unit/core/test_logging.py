import io
import json
import logging

import pytest
import structlog

from src.core.config import LogFormat, LogSettings
from src.core.logging import REDACTED, configure_logging, is_sensitive_key, redact_sensitive_values


def _redact(event: dict[str, object]) -> dict[str, object]:
    return dict(redact_sensitive_values(None, "info", dict(event)))


@pytest.mark.parametrize(
    "key",
    [
        "email",
        "phone",
        "name",
        "password",
        "authorization",
        "body",
        "text",
        "content",
        "answer",
        "description",
        "api_key",
        "access_token",
        "refresh_token",
        "token",
        "secret",
    ],
)
def test_sensitive_keys_are_redacted(key: str) -> None:
    assert _redact({key: "value"})[key] == REDACTED


@pytest.mark.parametrize("key", ["candidate_email", "contact_phone", "db_password", "id_token"])
def test_sensitive_key_suffixes_are_redacted(key: str) -> None:
    assert _redact({key: "value"})[key] == REDACTED


def test_key_matching_ignores_case() -> None:
    out = _redact({"Email": "a@b.c", "X_API_KEY": "k"})
    assert out == {"Email": REDACTED, "X_API_KEY": REDACTED}


@pytest.mark.parametrize("key", ["event", "worker_name", "filename", "input_tokens", "document_id"])
def test_operational_keys_are_kept(key: str) -> None:
    assert _redact({key: "value"})[key] == "value"


def test_nested_structures_are_redacted() -> None:
    event = {"payload": {"user": {"email": "a@b.c", "id": 7}, "items": [{"phone": "1"}, 3]}}

    assert _redact(event) == {
        "payload": {"user": {"email": REDACTED, "id": 7}, "items": [{"phone": REDACTED}, 3]}
    }


def _capture(settings: LogSettings) -> io.StringIO:
    stream = io.StringIO()
    configure_logging(settings, stream=stream)
    return stream


def test_json_output_is_redacted_and_parseable() -> None:
    stream = _capture(LogSettings(level="INFO", format=LogFormat.JSON))

    structlog.get_logger("test").info("candidate_loaded", candidate_id="c1", email="a@b.c")

    record = json.loads(stream.getvalue().strip().splitlines()[-1])
    assert record["event"] == "candidate_loaded"
    assert record["candidate_id"] == "c1"
    assert record["email"] == REDACTED
    assert record["level"] == "info"
    assert "timestamp" in record
    assert "a@b.c" not in stream.getvalue()


def test_stdlib_loggers_share_the_pipeline() -> None:
    stream = _capture(LogSettings(level="INFO", format=LogFormat.JSON))

    logging.getLogger("uvicorn.error").info("server started")

    record = json.loads(stream.getvalue().strip().splitlines()[-1])
    assert record["event"] == "server started"
    assert record["logger"] == "uvicorn.error"


def test_level_filters_lower_records() -> None:
    stream = _capture(LogSettings(level="WARNING", format=LogFormat.JSON))

    structlog.get_logger("test").info("hidden")
    structlog.get_logger("test").warning("shown")

    output = stream.getvalue()
    assert "hidden" not in output
    assert "shown" in output


def test_configure_logging_is_idempotent() -> None:
    _capture(LogSettings())
    _capture(LogSettings())

    assert len(logging.getLogger().handlers) == 1


def test_is_sensitive_key_flags_known_pii_keys() -> None:
    assert is_sensitive_key("email") is True
    assert is_sensitive_key("candidate_email") is True
    assert is_sensitive_key("job_title") is False
