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
    AUTHENTICATION_FAILED = "AUTHENTICATION_FAILED"
    FORBIDDEN = "FORBIDDEN"
    RATE_LIMITED = "RATE_LIMITED"
    FILE_TOO_LARGE = "FILE_TOO_LARGE"
    UNSUPPORTED_FILE_TYPE = "UNSUPPORTED_FILE_TYPE"


class UploadRejectionReason(StrEnum):
    """The specific reason a resume upload was rejected (resume-processing.md
    §2). Always carried in ``details.reason``, even for the two reasons
    (``FILE_TOO_LARGE``, ``UNSUPPORTED_FILE_TYPE``) that also get their own
    top-level ``ErrorCode`` and HTTP status."""

    FILE_EMPTY = "FILE_EMPTY"
    FILE_TOO_LARGE = "FILE_TOO_LARGE"
    UNSUPPORTED_FILE_TYPE = "UNSUPPORTED_FILE_TYPE"
    FILE_ENCRYPTED = "FILE_ENCRYPTED"
    FILE_CORRUPT = "FILE_CORRUPT"
    FILE_SUSPICIOUS = "FILE_SUSPICIOUS"
    FILE_CONTAINS_ACTIVE_CONTENT = "FILE_CONTAINS_ACTIVE_CONTENT"
    FILE_EXTERNAL_REFERENCE = "FILE_EXTERNAL_REFERENCE"
    FILE_NO_TEXT = "FILE_NO_TEXT"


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


class AuthenticationError(DomainError):
    """Credentials are missing, wrong, or the bearer token is invalid/expired.

    One message for every cause (unknown email, wrong password, bad token),
    so a response never confirms which part was wrong.
    """

    def __init__(
        self,
        message: str = "Invalid email or password.",
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(
            code=ErrorCode.AUTHENTICATION_FAILED, message=message, status_code=401, details=details
        )


class ForbiddenError(DomainError):
    """The caller is authenticated but not allowed to do this."""

    def __init__(
        self,
        message: str = "You are not allowed to do this.",
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(
            code=ErrorCode.FORBIDDEN, message=message, status_code=403, details=details
        )


class RateLimitedError(DomainError):
    """Too many requests; the caller should retry after ``retry_after_seconds``."""

    def __init__(
        self,
        message: str = "Too many requests. Please try again later.",
        *,
        retry_after_seconds: int,
    ) -> None:
        super().__init__(
            code=ErrorCode.RATE_LIMITED,
            message=message,
            status_code=429,
            details={"retry_after_seconds": retry_after_seconds},
        )
        self.retry_after_seconds = retry_after_seconds


_UPLOAD_REJECTION_MESSAGES: dict[UploadRejectionReason, str] = {
    UploadRejectionReason.FILE_EMPTY: "The uploaded file is empty.",
    UploadRejectionReason.FILE_TOO_LARGE: "The uploaded file is too large.",
    UploadRejectionReason.UNSUPPORTED_FILE_TYPE: "Please upload your resume as a .docx file.",
    UploadRejectionReason.FILE_ENCRYPTED: "The uploaded file is password-protected or encrypted.",
    UploadRejectionReason.FILE_CORRUPT: "The uploaded file could not be read.",
    UploadRejectionReason.FILE_SUSPICIOUS: "The uploaded file failed a safety check.",
    UploadRejectionReason.FILE_CONTAINS_ACTIVE_CONTENT: (
        "The uploaded file contains macros or active content, which is not allowed."
    ),
    UploadRejectionReason.FILE_EXTERNAL_REFERENCE: (
        "The uploaded file references external content, which is not allowed."
    ),
    UploadRejectionReason.FILE_NO_TEXT: "No readable text was found in the uploaded file.",
}

_UPLOAD_REJECTION_STATUS_CODES: dict[UploadRejectionReason, int] = {
    UploadRejectionReason.FILE_TOO_LARGE: 413,
    UploadRejectionReason.UNSUPPORTED_FILE_TYPE: 415,
}

_UPLOAD_REJECTION_ERROR_CODES: dict[UploadRejectionReason, ErrorCode] = {
    UploadRejectionReason.FILE_TOO_LARGE: ErrorCode.FILE_TOO_LARGE,
    UploadRejectionReason.UNSUPPORTED_FILE_TYPE: ErrorCode.UNSUPPORTED_FILE_TYPE,
}


class UploadValidationError(DomainError):
    """A resume upload failed a deterministic safety or format check
    (resume-processing.md §2). Every reason carries a distinct,
    candidate-facing message and ``details.reason``; only ``FILE_TOO_LARGE``
    and ``UNSUPPORTED_FILE_TYPE`` get their own top-level ``ErrorCode`` and
    HTTP status (413/415) — every other reason is a generic 400
    ``VALIDATION_FAILED`` with the specific reason in ``details``.
    """

    def __init__(self, reason: UploadRejectionReason) -> None:
        super().__init__(
            code=_UPLOAD_REJECTION_ERROR_CODES.get(reason, ErrorCode.VALIDATION_FAILED),
            message=_UPLOAD_REJECTION_MESSAGES[reason],
            status_code=_UPLOAD_REJECTION_STATUS_CODES.get(reason, 400),
            details={"reason": reason.value},
        )
        self.reason = reason


__all__ = [
    "AuthenticationError",
    "ConflictError",
    "DomainError",
    "ErrorCode",
    "ForbiddenError",
    "NotFoundError",
    "RateLimitedError",
    "ServiceUnavailableError",
    "UploadRejectionReason",
    "UploadValidationError",
    "ValidationFailedError",
]
