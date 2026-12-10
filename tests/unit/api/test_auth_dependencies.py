from types import SimpleNamespace

import pytest
from fastapi.security import HTTPAuthorizationCredentials

from src.api.shared.auth import allow_public, get_admin_principal, get_current_candidate
from src.core.config import AuthSettings
from src.core.exceptions import AuthenticationError, ForbiddenError
from src.core.security.tokens import Role, TokenPayload, create_access_token


def _fake_request(settings: AuthSettings) -> SimpleNamespace:
    container = SimpleNamespace(settings=SimpleNamespace(auth=settings))
    return SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(container=container)))


@pytest.fixture
def settings() -> AuthSettings:
    return AuthSettings(_env_file=None, jwt_secret="a-sufficiently-long-test-secret-value")  # type: ignore[call-arg]


def _credentials(token: str) -> HTTPAuthorizationCredentials:
    return HTTPAuthorizationCredentials(scheme="Bearer", credentials=token)


async def test_get_current_candidate_accepts_a_valid_token(settings: AuthSettings) -> None:
    payload = TokenPayload(candidate_id="c1", email="a@example.com", role=Role.CANDIDATE)
    token = create_access_token(payload, settings)

    principal = await get_current_candidate(_fake_request(settings), _credentials(token))

    assert principal.candidate_id == "c1"
    assert principal.role is Role.CANDIDATE


async def test_get_current_candidate_rejects_a_missing_token(settings: AuthSettings) -> None:
    with pytest.raises(AuthenticationError):
        await get_current_candidate(_fake_request(settings), None)


async def test_get_current_candidate_rejects_an_invalid_token(settings: AuthSettings) -> None:
    with pytest.raises(AuthenticationError):
        await get_current_candidate(_fake_request(settings), _credentials("not-a-real-token"))


async def test_get_admin_principal_accepts_an_admin_token(settings: AuthSettings) -> None:
    payload = TokenPayload(candidate_id="c1", email="admin@example.com", role=Role.ADMIN)
    token = create_access_token(payload, settings)
    candidate_principal = await get_current_candidate(_fake_request(settings), _credentials(token))

    admin_principal = await get_admin_principal(candidate_principal)

    assert admin_principal.role is Role.ADMIN


async def test_get_admin_principal_rejects_a_non_admin_token(settings: AuthSettings) -> None:
    payload = TokenPayload(candidate_id="c1", email="a@example.com", role=Role.CANDIDATE)
    token = create_access_token(payload, settings)
    candidate_principal = await get_current_candidate(_fake_request(settings), _credentials(token))

    with pytest.raises(ForbiddenError):
        await get_admin_principal(candidate_principal)


async def test_allow_public_does_nothing() -> None:
    assert allow_public() is None
