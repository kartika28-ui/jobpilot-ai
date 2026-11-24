"""Request/correlation ID handling and structlog context binding.

Every request gets a request ID (generated, or taken from the caller if it
looks safe) and binds it, the correlation ID, method and path into
structlog's contextvars for the duration of the request, clearing them
afterwards so one request's context never leaks into another's logs.
"""

import re
import uuid

import structlog
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import Response

REQUEST_ID_HEADER = "X-Request-ID"
CORRELATION_ID_HEADER = "X-Correlation-ID"

_MAX_ID_LENGTH = 128
_SAFE_ID = re.compile(r"^[A-Za-z0-9._-]+$")


def _sanitised_id(raw: str | None) -> str:
    if raw and 0 < len(raw) <= _MAX_ID_LENGTH and _SAFE_ID.match(raw):
        return raw
    return uuid.uuid4().hex


class RequestContextMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        request_id = _sanitised_id(request.headers.get(REQUEST_ID_HEADER))
        correlation_id = _sanitised_id(request.headers.get(CORRELATION_ID_HEADER) or request_id)
        request.state.request_id = request_id
        request.state.correlation_id = correlation_id

        structlog.contextvars.clear_contextvars()
        structlog.contextvars.bind_contextvars(
            request_id=request_id,
            correlation_id=correlation_id,
            method=request.method,
            path=request.url.path,
        )
        try:
            response = await call_next(request)
        finally:
            structlog.contextvars.clear_contextvars()

        response.headers[REQUEST_ID_HEADER] = request_id
        response.headers[CORRELATION_ID_HEADER] = correlation_id
        return response
