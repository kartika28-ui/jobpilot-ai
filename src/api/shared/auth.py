"""Route-gating dependencies (security-design.md §3).

Every route must depend on exactly one of ``CurrentCandidate``,
``AdminPrincipal`` or ``Public`` — enforced by
``tests/unit/api/test_route_permission_coverage.py``. ``Public`` is a
no-op; its only purpose is to make "this route is intentionally open" an
explicit, reviewable choice instead of an accidental omission.
"""

from typing import TYPE_CHECKING, Annotated

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from src.core.exceptions import AuthenticationError, ForbiddenError
from src.core.security.principal import Principal
from src.core.security.tokens import InvalidTokenError, Role, decode_access_token

if TYPE_CHECKING:
    from src.core.container import AppContainer

_bearer_scheme = HTTPBearer(auto_error=False)


def _container(request: Request) -> "AppContainer":
    container: AppContainer = request.app.state.container
    return container


async def get_current_candidate(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer_scheme)],
) -> Principal:
    if credentials is None:
        raise AuthenticationError("Missing bearer token.")

    settings = _container(request).settings.auth
    try:
        payload = decode_access_token(credentials.credentials, settings)
    except InvalidTokenError as exc:
        raise AuthenticationError("Invalid or expired token.") from exc

    return Principal(candidate_id=payload.candidate_id, email=payload.email, role=payload.role)


CurrentCandidate = Annotated[Principal, Depends(get_current_candidate)]


async def get_admin_principal(
    current: Annotated[Principal, Depends(get_current_candidate)],
) -> Principal:
    if current.role is not Role.ADMIN:
        raise ForbiddenError("This action requires an administrator.")
    return current


AdminPrincipal = Annotated[Principal, Depends(get_admin_principal)]


def allow_public() -> None:
    """A no-op dependency. Marks a route as intentionally open to the world."""
    return


Public = Annotated[None, Depends(allow_public)]
