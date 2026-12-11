"""Structured logging with personal-data redaction.

structlog and the standard library (uvicorn, celery, third-party libraries)
share one processor pipeline, so every record is rendered the same way and
passes through ``redact_sensitive_values`` before it leaves the process.
"""

import logging
import sys
from collections.abc import Mapping
from typing import IO, Any

import structlog
from structlog.typing import EventDict, Processor, WrappedLogger

from src.core.config import LogFormat, LogSettings

REDACTED = "[REDACTED]"

# Keys whose values are never logged. Matching is case-insensitive.
_SENSITIVE_KEYS = frozenset(
    {
        "email",
        "phone",
        "name",
        "password",
        "authorization",
        "cookie",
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
        "prompt",
        "completion",
    }
)
# Any key ending with one of these is also sensitive (``candidate_email``, ``db_password``).
_SENSITIVE_SUFFIXES = ("_email", "_phone", "_password", "_secret", "_token", "_api_key")


def is_sensitive_key(key: str) -> bool:
    lowered = key.lower()
    return lowered in _SENSITIVE_KEYS or lowered.endswith(_SENSITIVE_SUFFIXES)


def _redact(value: Any) -> Any:
    if isinstance(value, Mapping):
        return {k: REDACTED if is_sensitive_key(str(k)) else _redact(v) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [_redact(item) for item in value]
    return value


def redact_sensitive_values(
    _logger: WrappedLogger, _method: str, event_dict: EventDict
) -> EventDict:
    """structlog processor replacing values of sensitive keys, at any depth."""
    for key in list(event_dict):
        if key == "event":
            continue
        event_dict[key] = REDACTED if is_sensitive_key(key) else _redact(event_dict[key])
    return event_dict


def _shared_processors() -> list[Processor]:
    return [
        structlog.contextvars.merge_contextvars,
        structlog.stdlib.add_log_level,
        structlog.stdlib.add_logger_name,
        structlog.processors.TimeStamper(fmt="iso", utc=True),
        redact_sensitive_values,
        structlog.processors.format_exc_info,
    ]


def configure_logging(settings: LogSettings, stream: IO[str] | None = None) -> None:
    """Configure structlog and the root stdlib logger. Safe to call repeatedly."""
    renderer: Processor = (
        structlog.processors.JSONRenderer()
        if settings.format is LogFormat.JSON
        else structlog.dev.ConsoleRenderer()
    )
    handler = logging.StreamHandler(stream or sys.stdout)
    handler.setFormatter(
        structlog.stdlib.ProcessorFormatter(
            foreign_pre_chain=_shared_processors(),
            processors=[structlog.stdlib.ProcessorFormatter.remove_processors_meta, renderer],
        )
    )
    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(settings.level)
    for name in ("uvicorn", "uvicorn.error", "uvicorn.access"):
        logging.getLogger(name).handlers = []
        logging.getLogger(name).propagate = True

    structlog.configure(
        processors=[
            structlog.stdlib.filter_by_level,
            *_shared_processors(),
            structlog.stdlib.ProcessorFormatter.wrap_for_formatter,
        ],
        logger_factory=structlog.stdlib.LoggerFactory(),
        wrapper_class=structlog.stdlib.BoundLogger,
        cache_logger_on_first_use=False,
    )


def get_logger(name: str) -> structlog.stdlib.BoundLogger:
    logger: structlog.stdlib.BoundLogger = structlog.stdlib.get_logger(name)
    return logger


__all__ = [
    "REDACTED",
    "configure_logging",
    "get_logger",
    "is_sensitive_key",
    "redact_sensitive_values",
]
