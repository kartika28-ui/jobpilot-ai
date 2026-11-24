from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from src.api.exception_handlers import register_exception_handlers
from src.api.middleware.request_context import RequestContextMiddleware
from src.core.exceptions import ConflictError, DomainError, ErrorCode, NotFoundError


async def _client(app: FastAPI, *, raise_app_exceptions: bool = True) -> AsyncClient:
    transport = ASGITransport(app=app, raise_app_exceptions=raise_app_exceptions)
    return AsyncClient(transport=transport, base_url="http://test")


def _app_with_route(exc: Exception) -> FastAPI:
    app = FastAPI()
    app.add_middleware(RequestContextMiddleware)
    register_exception_handlers(app)

    @app.get("/boom")
    async def boom() -> None:
        raise exc

    return app


async def test_domain_error_maps_to_envelope_with_its_status_code() -> None:
    app = _app_with_route(NotFoundError(message="candidate not found"))

    async with await _client(app) as client:
        response = await client.get("/boom")

    assert response.status_code == 404
    body = response.json()
    assert body["success"] is False
    assert body["error"] == {
        "code": "RESOURCE_NOT_FOUND",
        "message": "candidate not found",
        "details": None,
    }
    assert body["request_id"] == response.headers["X-Request-ID"]


async def test_domain_error_includes_details_and_request_id_when_present() -> None:
    details = {"expected": 1, "got": 2}
    app = _app_with_route(ConflictError(message="stale revision", details=details))

    async with await _client(app) as client:
        response = await client.get("/boom", headers={"X-Request-ID": "abc123"})

    body = response.json()
    assert response.status_code == 409
    assert body["error"]["details"] == {"expected": 1, "got": 2}
    assert body["request_id"] == "abc123"


async def test_validation_error_returns_422_with_field_details() -> None:
    app = FastAPI()
    register_exception_handlers(app)

    @app.get("/items/{item_id}")
    async def item(item_id: int) -> dict[str, int]:
        return {"item_id": item_id}

    async with await _client(app) as client:
        response = await client.get("/items/not-a-number")

    body = response.json()
    assert response.status_code == 422
    assert body["success"] is False
    assert body["error"]["code"] == "VALIDATION_FAILED"
    assert isinstance(body["error"]["details"]["errors"], list)
    assert body["error"]["details"]["errors"][0]["field"] == "item_id"


async def test_unmatched_route_returns_generic_not_found() -> None:
    app = FastAPI()
    register_exception_handlers(app)

    async with await _client(app) as client:
        response = await client.get("/nowhere")

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "RESOURCE_NOT_FOUND"


async def test_unexpected_exception_returns_500_without_leaking_details() -> None:
    app = _app_with_route(RuntimeError("db connection string: secret"))

    async with await _client(app, raise_app_exceptions=False) as client:
        response = await client.get("/boom")

    body = response.json()
    assert response.status_code == 500
    assert body["error"]["code"] == "INTERNAL_ERROR"
    assert "secret" not in response.text
    assert "RuntimeError" not in response.text


async def test_domain_error_subclass_without_explicit_handler_still_maps() -> None:
    class CustomDomainError(DomainError):
        def __init__(self) -> None:
            super().__init__(code=ErrorCode.CONFLICT, message="custom", status_code=409)

    app = _app_with_route(CustomDomainError())

    async with await _client(app) as client:
        response = await client.get("/boom")

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "CONFLICT"
