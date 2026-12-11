"""Maps domain and framework errors onto the one response envelope.

Envelope: ``{"success": false, "error": {"code", "message", "details"}, "request_id"}``.
A 500 response never includes exception text (security-design §5) — only the
log gets ``exc_info``.
"""

from typing import Any

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from src.core.exceptions import DomainError, ErrorCode, RateLimitedError
from src.core.logging import get_logger

logger = get_logger(__name__)


def _request_id(request: Request) -> str | None:
    return getattr(request.state, "request_id", None)


def _envelope(
    code: ErrorCode, message: str, details: dict[str, Any] | None, request_id: str | None
) -> dict[str, Any]:
    return {
        "success": False,
        "error": {"code": code.value, "message": message, "details": details},
        "request_id": request_id,
    }


def domain_error_response(request: Request, exc: DomainError) -> JSONResponse:
    """Build the envelope response for a `DomainError`.

    Exposed (not private) because middleware can't rely on raising a
    `DomainError` and letting FastAPI's registered exception handlers
    catch it — Starlette only runs those handlers for exceptions raised
    from a route/endpoint, not from another middleware's `dispatch`
    (`RateLimitMiddleware` hits exactly this). Middleware that needs this
    envelope calls this function directly instead.
    """
    logger.warning("domain_error", code=exc.code.value, status_code=exc.status_code)
    headers = None
    if isinstance(exc, RateLimitedError):
        headers = {"Retry-After": str(exc.retry_after_seconds)}
    return JSONResponse(
        status_code=exc.status_code,
        content=_envelope(exc.code, exc.message, exc.details or None, _request_id(request)),
        headers=headers,
    )


async def _handle_domain_error(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, DomainError)  # noqa: S101 — registered only for DomainError
    return domain_error_response(request, exc)


async def _handle_request_validation_error(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, RequestValidationError)  # noqa: S101
    errors = [
        {"field": ".".join(str(part) for part in error["loc"][1:]), "message": error["msg"]}
        for error in exc.errors()
    ]
    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        content=_envelope(
            ErrorCode.VALIDATION_FAILED,
            "Request validation failed.",
            {"errors": errors},
            _request_id(request),
        ),
    )


# Starlette HTTP status -> stable application error code, for errors that
# never pass through a DomainError (routing 404s, raw HTTPException).
_STATUS_TO_CODE: dict[int, ErrorCode] = {
    404: ErrorCode.RESOURCE_NOT_FOUND,
    409: ErrorCode.CONFLICT,
    422: ErrorCode.VALIDATION_FAILED,
}


async def _handle_http_exception(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, StarletteHTTPException)  # noqa: S101
    code = _STATUS_TO_CODE.get(exc.status_code, ErrorCode.INTERNAL_ERROR)
    message = exc.detail if isinstance(exc.detail, str) else "Request could not be processed."
    return JSONResponse(
        status_code=exc.status_code,
        content=_envelope(code, message, None, _request_id(request)),
    )


async def _handle_unexpected_exception(request: Request, exc: Exception) -> JSONResponse:
    logger.error("unhandled_exception", exc_info=exc)
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content=_envelope(
            ErrorCode.INTERNAL_ERROR,
            "An unexpected error occurred.",
            None,
            _request_id(request),
        ),
    )


def register_exception_handlers(app: FastAPI) -> None:
    app.add_exception_handler(DomainError, _handle_domain_error)
    app.add_exception_handler(RequestValidationError, _handle_request_validation_error)
    app.add_exception_handler(StarletteHTTPException, _handle_http_exception)
    app.add_exception_handler(Exception, _handle_unexpected_exception)
