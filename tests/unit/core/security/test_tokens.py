from datetime import UTC, datetime, timedelta

import jwt
import pytest

from src.core.config import AuthSettings
from src.core.security.tokens import (
    InvalidTokenError,
    Role,
    TokenPayload,
    create_access_token,
    decode_access_token,
)


@pytest.fixture
def settings() -> AuthSettings:
    return AuthSettings(  # type: ignore[call-arg]
        _env_file=None,
        jwt_secret="test-secret-that-is-long-enough-32b",
        access_token_ttl_minutes=60,
    )


@pytest.fixture
def payload() -> TokenPayload:
    return TokenPayload(candidate_id="candidate-1", email="a@example.com", role=Role.CANDIDATE)


def test_round_trip(settings: AuthSettings, payload: TokenPayload) -> None:
    token = create_access_token(payload, settings)

    decoded = decode_access_token(token, settings)

    assert decoded == payload


def test_wrong_signing_key_is_rejected(settings: AuthSettings, payload: TokenPayload) -> None:
    token = create_access_token(payload, settings)
    other_settings = AuthSettings(  # type: ignore[call-arg]
        _env_file=None, jwt_secret="a-different-secret-also-long-enough"
    )

    with pytest.raises(InvalidTokenError):
        decode_access_token(token, other_settings)


def test_expired_token_is_rejected(settings: AuthSettings, payload: TokenPayload) -> None:
    now = datetime.now(UTC)
    claims = {
        "sub": payload.candidate_id,
        "email": payload.email,
        "role": payload.role.value,
        "iss": "jobpilot-ai",
        "aud": "jobpilot-ai-api",
        "iat": now - timedelta(hours=2),
        "exp": now - timedelta(hours=1),
    }
    expired_token = jwt.encode(claims, settings.jwt_secret, algorithm=settings.jwt_algorithm)

    with pytest.raises(InvalidTokenError):
        decode_access_token(expired_token, settings)


def test_wrong_audience_is_rejected(settings: AuthSettings, payload: TokenPayload) -> None:
    now = datetime.now(UTC)
    claims = {
        "sub": payload.candidate_id,
        "email": payload.email,
        "role": payload.role.value,
        "iss": "jobpilot-ai",
        "aud": "someone-elses-api",
        "iat": now,
        "exp": now + timedelta(hours=1),
    }
    token = jwt.encode(claims, settings.jwt_secret, algorithm=settings.jwt_algorithm)

    with pytest.raises(InvalidTokenError):
        decode_access_token(token, settings)


def test_unsigned_alg_none_token_is_rejected(settings: AuthSettings) -> None:
    # A classic JWT attack: re-encode the token with alg=none so no
    # signature is checked. PyJWT's algorithms allow-list must block it.
    forged = jwt.encode(
        {
            "sub": "attacker",
            "email": "attacker@example.com",
            "role": "admin",
            "iss": "jobpilot-ai",
            "aud": "jobpilot-ai-api",
        },
        key=None,
        algorithm="none",
    )

    with pytest.raises(InvalidTokenError):
        decode_access_token(forged, settings)


def test_missing_claim_is_rejected(settings: AuthSettings) -> None:
    now = datetime.now(UTC)
    claims = {
        "sub": "candidate-1",
        "iss": "jobpilot-ai",
        "aud": "jobpilot-ai-api",
        "iat": now,
        "exp": now + timedelta(hours=1),
    }
    token = jwt.encode(claims, settings.jwt_secret, algorithm=settings.jwt_algorithm)

    with pytest.raises(InvalidTokenError):
        decode_access_token(token, settings)
