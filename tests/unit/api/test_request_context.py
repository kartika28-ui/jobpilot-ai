import re
from collections.abc import AsyncIterator

import pytest
import structlog
from fastapi import FastAPI, Request
from httpx import ASGITransport, AsyncClient

from src.api.middleware.request_context import (
    CORRELATION_ID_HEADER,
    REQUEST_ID_HEADER,
    RequestContextMiddleware,
)

_GENERATED_ID = re.compile(r"^[0-9a-f]{32}$")


@pytest.fixture
async def ctx_client() -> AsyncIterator[AsyncClient]:
    app = FastAPI()
    app.add_middleware(RequestContextMiddleware)

    @app.get("/probe")
    async def probe(request: Request) -> dict[str, object]:
        return {
            "state_request_id": request.state.request_id,
            "bound": structlog.contextvars.get_contextvars(),
        }

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as http:
        yield http


async def test_generates_request_id_when_absent(ctx_client: AsyncClient) -> None:
    response = await ctx_client.get("/probe")

    request_id = response.headers[REQUEST_ID_HEADER]
    assert _GENERATED_ID.match(request_id)
    assert response.json()["state_request_id"] == request_id
    assert response.headers[CORRELATION_ID_HEADER] == request_id


async def test_echoes_valid_incoming_ids(ctx_client: AsyncClient) -> None:
    response = await ctx_client.get(
        "/probe", headers={REQUEST_ID_HEADER: "req-123_abc.9", CORRELATION_ID_HEADER: "corr-1"}
    )

    assert response.headers[REQUEST_ID_HEADER] == "req-123_abc.9"
    assert response.headers[CORRELATION_ID_HEADER] == "corr-1"


@pytest.mark.parametrize("bad", ["x" * 129, "has space", "new\nline", 'quote"s', ""])
async def test_replaces_unsafe_incoming_request_id(ctx_client: AsyncClient, bad: str) -> None:
    response = await ctx_client.get("/probe", headers={REQUEST_ID_HEADER: bad})

    assert _GENERATED_ID.match(response.headers[REQUEST_ID_HEADER])


async def test_binds_and_clears_log_context(ctx_client: AsyncClient) -> None:
    response = await ctx_client.get("/probe", headers={REQUEST_ID_HEADER: "abc"})

    bound = response.json()["bound"]
    assert bound["request_id"] == "abc"
    assert bound["method"] == "GET"
    assert bound["path"] == "/probe"
    assert structlog.contextvars.get_contextvars() == {}
