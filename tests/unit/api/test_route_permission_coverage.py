"""Every route must declare exactly one of CurrentCandidate / AdminPrincipal
/ Public (security-design §3). This walks the real route tree so a route
added without a gate fails the build immediately, rather than silently
defaulting to open.
"""

from collections.abc import Iterable

from fastapi import FastAPI
from fastapi.routing import APIRoute, _IncludedRouter  # type: ignore[attr-defined]

from src.api.shared.auth import allow_public, get_admin_principal, get_current_candidate

_GATE_NAMES = frozenset(
    {get_current_candidate.__name__, get_admin_principal.__name__, allow_public.__name__}
)


def _iter_api_routes(routes: Iterable[object]) -> Iterable[APIRoute]:
    for route in routes:
        if isinstance(route, _IncludedRouter):
            yield from _iter_api_routes(route.original_router.routes)
        elif isinstance(route, APIRoute):
            yield route


def test_every_route_has_exactly_one_gate(app: FastAPI) -> None:
    ungated: list[str] = []
    overgated: list[str] = []

    for route in _iter_api_routes(app.routes):
        top_level_gate_names = [
            dependency.call.__name__
            for dependency in route.dependant.dependencies
            if dependency.call.__name__ in _GATE_NAMES
        ]
        if len(top_level_gate_names) == 0:
            ungated.append(route.path)
        elif len(top_level_gate_names) > 1:
            overgated.append(route.path)

    assert not ungated, f"Routes with no auth gate: {ungated}"
    assert not overgated, f"Routes with more than one auth gate: {overgated}"
