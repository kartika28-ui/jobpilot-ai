"""Session JWTs (CLAUDE.md §19.3).

One self-contained access token per session — no refresh token, no
server-side session record, because §19.3 deliberately drops rotation and
revocation for the initial implementation. A token is valid until it
expires; there is nothing to revoke early yet.
"""

from datetime import UTC, datetime, timedelta
from enum import StrEnum

import jwt
from pydantic import BaseModel, ConfigDict

from src.core.config import AuthSettings

_ISSUER = "jobpilot-ai"
_AUDIENCE = "jobpilot-ai-api"


class Role(StrEnum):
    CANDIDATE = "candidate"
    ADMIN = "admin"


class TokenPayload(BaseModel):
    model_config = ConfigDict(frozen=True)

    candidate_id: str
    email: str
    role: Role


class InvalidTokenError(Exception):
    """A bearer token is missing, malformed, expired or wrong-audience."""


def create_access_token(payload: TokenPayload, settings: AuthSettings) -> str:
    now = datetime.now(UTC)
    claims = {
        "sub": payload.candidate_id,
        "email": payload.email,
        "role": payload.role.value,
        "iss": _ISSUER,
        "aud": _AUDIENCE,
        "iat": now,
        "exp": now + timedelta(minutes=settings.access_token_ttl_minutes),
    }
    return jwt.encode(claims, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def decode_access_token(token: str, settings: AuthSettings) -> TokenPayload:
    try:
        claims = jwt.decode(
            token,
            settings.jwt_secret,
            algorithms=[settings.jwt_algorithm],
            issuer=_ISSUER,
            audience=_AUDIENCE,
        )
    except jwt.InvalidTokenError as exc:
        raise InvalidTokenError(str(exc)) from exc

    try:
        return TokenPayload(candidate_id=claims["sub"], email=claims["email"], role=claims["role"])
    except KeyError as exc:
        raise InvalidTokenError(f"Missing claim: {exc}") from exc
