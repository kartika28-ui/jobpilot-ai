"""Shared test fixtures.

Loads ``.env`` into ``os.environ`` before anything else imports ``src``.
Settings themselves don't need this (``pydantic-settings`` reads ``.env``
directly), but integration tests that read ``MONGODB_TEST_URL`` via plain
``os.environ.get`` do — without this, a developer's shell that hasn't
``export``ed it falls back to the hardcoded default port, which may belong
to a MongoDB from a completely different project.
"""

import hashlib
from collections.abc import AsyncIterator, Iterator
from pathlib import Path

import pytest
from dotenv import load_dotenv
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

load_dotenv()

from src.main import create_app  # noqa: E402 — must follow load_dotenv()

_TEMPLATE_PATH = "assets/templates/jobpilot-resume-template.docx"
_TEMPLATE_SHA256 = "c2414c7f343db71e153ae04187221bdcb444f018ba7af0e1604b26d4dcaf9fcb"


def _template_checksum() -> str:
    with Path(_TEMPLATE_PATH).open("rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


@pytest.fixture(scope="session", autouse=True)
def _template_file_is_never_modified() -> Iterator[None]:
    """The approved template is a canonical asset (CLAUDE.md §18.1): no test
    anywhere in the suite may write to it, directly or indirectly."""
    assert _template_checksum() == _TEMPLATE_SHA256
    yield
    assert _template_checksum() == _TEMPLATE_SHA256


@pytest.fixture
def app() -> FastAPI:
    return create_app()


@pytest.fixture
async def client(app: FastAPI) -> AsyncIterator[AsyncClient]:
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as http:
        yield http
