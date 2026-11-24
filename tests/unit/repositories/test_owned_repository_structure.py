"""Structural guard: every public OwnedRepository method must take
candidate_id as its first parameter, so a subclass cannot accidentally add
an unscoped query method."""

import inspect

from src.repositories.base import BaseRepository, OwnedRepository


def _own_public_async_methods(cls: type) -> list[str]:
    base_names = {name for name, _ in inspect.getmembers(BaseRepository, inspect.isfunction)}
    return [
        name
        for name, func in inspect.getmembers(cls, inspect.isfunction)
        if not name.startswith("_") and (name not in base_names or name in vars(cls))
    ]


def test_every_public_method_requires_candidate_id_first() -> None:
    method_names = _own_public_async_methods(OwnedRepository)
    assert method_names, "expected at least one overridden method to check"

    for name in method_names:
        func = getattr(OwnedRepository, name)
        params = list(inspect.signature(func).parameters)
        assert params[0] == "self", f"{name}: expected 'self' first"
        assert params[1] == "candidate_id", f"{name} does not take candidate_id first"
