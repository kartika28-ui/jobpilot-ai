"""Domain error hierarchy.

Services and repositories raise these. They carry no HTTP knowledge; the API
layer (``src/api/exception_handlers.py``) maps them to the response envelope.
Keeping domain errors here, not under ``src/api``, is what stops the layer
inversion the reference project has (services importing its API exceptions).
"""

from enum import StrEnum
from typing import Any


class ErrorCode(StrEnum):
    RESOURCE_NOT_FOUND = "RESOURCE_NOT_FOUND"
    CONFLICT = "CONFLICT"
    VALIDATION_FAILED = "VALIDATION_FAILED"
    SERVICE_UNAVAILABLE = "SERVICE_UNAVAILABLE"
    INTERNAL_ERROR = "INTERNAL_ERROR"


class DomainError(Exception):
    """Base class for every error a service or repository may raise."""

    def __init__(
        self,
        *,
        code: ErrorCode,
        message: str,
        status_code: int,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code
        self.details: dict[str, Any] = details or {}


class NotFoundError(DomainError):
    """A requested resource does not exist, or the caller may not see it.

    Used for both "truly absent" and "belongs to someone else" — the two
    cases must be indistinguishable to the caller (security-design §3).
    """

    def __init__(
        self, message: str = "Resource was not found.", details: dict[str, Any] | None = None
    ) -> None:
        super().__init__(
            code=ErrorCode.RESOURCE_NOT_FOUND, message=message, status_code=404, details=details
        )


class ConflictError(DomainError):
    """The request conflicts with the current state (e.g. a stale revision)."""

    def __init__(
        self,
        message: str = "Request conflicts with current state.",
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(code=ErrorCode.CONFLICT, message=message, status_code=409, details=details)


class ValidationFailedError(DomainError):
    """A business-rule validation failed (distinct from request schema validation)."""

    def __init__(
        self, message: str = "Validation failed.", details: dict[str, Any] | None = None
    ) -> None:
        super().__init__(
            code=ErrorCode.VALIDATION_FAILED, message=message, status_code=422, details=details
        )


class ServiceUnavailableError(DomainError):
    """A dependency (database, provider, queue) is unavailable; safe to retry."""

    def __init__(
        self,
        message: str = "Service temporarily unavailable.",
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(
            code=ErrorCode.SERVICE_UNAVAILABLE, message=message, status_code=503, details=details
        )


__all__ = [
    "ConflictError",
    "DomainError",
    "ErrorCode",
    "NotFoundError",
    "ServiceUnavailableError",
    "ValidationFailedError",
]
