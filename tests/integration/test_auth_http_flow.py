import asyncio
import os
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from pymongo import AsyncMongoClient
from pymongo.errors import PyMongoError

from src.core.config import get_settings
from src.main import create_app

TEST_MONGO_URL = os.environ.get("MONGODB_TEST_URL", "mongodb://localhost:27018")


async def _ping_or_skip() -> None:
    probe: AsyncMongoClient = AsyncMongoClient(TEST_MONGO_URL, serverSelectionTimeoutMS=1000)
    try:
        await probe.admin.command("ping")
    except PyMongoError as exc:
        pytest.skip(f"MongoDB test server not reachable at {TEST_MONGO_URL}: {exc}")
    finally:
        await probe.close()


@asynccontextmanager
async def _running_app(
    db_name: str, allowed_emails: str, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[FastAPI]:
    monkeypatch.setenv("MONGODB_URL", TEST_MONGO_URL)
    monkeypatch.setenv("MONGODB_DATABASE", db_name)
    monkeypatch.setenv("AUTH_ALLOWED_EMAILS", allowed_emails)
    monkeypatch.setenv("AUTH_JWT_SECRET", "integration-test-secret-that-is-long-enough")
    get_settings.cache_clear()
    try:
        app = create_app()
        async with app.router.lifespan_context(app):
            yield app
    finally:
        get_settings.cache_clear()


def test_register_then_login_then_wrong_password(monkeypatch: pytest.MonkeyPatch) -> None:
    async def body() -> None:
        await _ping_or_skip()
        db_name = f"auth_http_{uuid.uuid4().hex[:12]}"
        client: AsyncMongoClient = AsyncMongoClient(TEST_MONGO_URL, serverSelectionTimeoutMS=1000)
        try:
            async with (
                _running_app(db_name, "candidate@example.com", monkeypatch) as app,
                AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as http,
            ):
                register_response = await http.post(
                    "/v1/auth/register",
                    json={"email": "candidate@example.com", "password": "correct-horse-battery"},
                )
                assert register_response.status_code == 201
                assert register_response.json()["access_token"]

                audit_count = await client[db_name]["audit_logs"].count_documents(
                    {"action": "candidate.registered", "candidate_id": {"$exists": True}}
                )
                assert audit_count == 1
                recorded = await client[db_name]["audit_logs"].find_one(
                    {"action": "candidate.registered"}
                )
                assert recorded["request_id"] == register_response.headers["X-Request-ID"]

                not_allowed = await http.post(
                    "/v1/auth/register",
                    json={"email": "stranger@example.com", "password": "correct-horse-battery"},
                )
                assert not_allowed.status_code == 403

                login_response = await http.post(
                    "/v1/auth/login",
                    json={"email": "candidate@example.com", "password": "correct-horse-battery"},
                )
                assert login_response.status_code == 200
                assert login_response.json()["access_token"]

                wrong_password = await http.post(
                    "/v1/auth/login",
                    json={"email": "candidate@example.com", "password": "not-the-password"},
                )
                assert wrong_password.status_code == 401
                assert wrong_password.json()["error"]["code"] == "AUTHENTICATION_FAILED"
        finally:
            await client.drop_database(db_name)
            await client.close()

    asyncio.run(body())


def test_repeated_wrong_logins_are_rate_limited_with_a_retry_after_header(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def body() -> None:
        await _ping_or_skip()
        db_name = f"auth_http_{uuid.uuid4().hex[:12]}"
        client: AsyncMongoClient = AsyncMongoClient(TEST_MONGO_URL, serverSelectionTimeoutMS=1000)
        monkeypatch.setenv("AUTH_LOGIN_RATE_LIMIT_PER_MINUTE", "2")
        try:
            async with (
                _running_app(db_name, "limited@example.com", monkeypatch) as app,
                AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as http,
            ):
                await http.post(
                    "/v1/auth/register",
                    json={"email": "limited@example.com", "password": "correct-horse-battery"},
                )

                login_body = {"email": "limited@example.com", "password": "wrong-password"}
                for _ in range(2):
                    response = await http.post("/v1/auth/login", json=login_body)
                    assert response.status_code == 401

                limited_response = await http.post("/v1/auth/login", json=login_body)
                assert limited_response.status_code == 429
                assert limited_response.json()["error"]["code"] == "RATE_LIMITED"
                assert "Retry-After" in limited_response.headers
        finally:
            await client.drop_database(db_name)
            await client.close()

    asyncio.run(body())


def test_concurrent_registration_with_the_same_email_creates_exactly_one_account(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def body() -> None:
        await _ping_or_skip()
        db_name = f"auth_http_{uuid.uuid4().hex[:12]}"
        client: AsyncMongoClient = AsyncMongoClient(TEST_MONGO_URL, serverSelectionTimeoutMS=1000)
        try:
            async with (
                _running_app(db_name, "race@example.com", monkeypatch) as app,
                AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as http,
            ):
                responses = await asyncio.gather(
                    *(
                        http.post(
                            "/v1/auth/register",
                            json={"email": "race@example.com", "password": f"password-number-{i}"},
                        )
                        for i in range(5)
                    )
                )

                statuses = sorted(r.status_code for r in responses)
                assert statuses == [201, 409, 409, 409, 409]

                remaining = await client[db_name]["candidates"].count_documents(
                    {"email_login": "race@example.com"}
                )
                assert remaining == 1
        finally:
            await client.drop_database(db_name)
            await client.close()

    asyncio.run(body())
