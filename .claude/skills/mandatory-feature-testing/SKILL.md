---
name: mandatory-feature-testing
description: >-
  Use before declaring any new feature, endpoint, service method, repository
  method, or bug fix complete in this repo. Requires both unit tests and, for
  anything touching MongoDB or an HTTP route, integration tests to exist and
  pass before the change is reported as done.
---

# Mandatory Feature Testing

No feature, endpoint, or bug fix in this repo is done until it has tests
that were actually run — not tests that "should" pass. This complements
`reuse-before-build`: that skill governs how the code is structured, this
one governs how it's proven correct. For general pytest technique (fixtures,
mocking, async patterns), defer to the global `testing` skill; this file
only covers what's specific to this repo's layout and Mongo dependency.

## The Rule

```
New behavior or bug fix
        ↓
RED — write the test first, watch it fail for the right reason
        ↓
GREEN — implement the minimal code to pass it
        ↓
Unit test exists for the new logic
        ↓
Integration test exists if it touches Mongo or an HTTP route
        ↓
`uv run pytest` run and passing, output actually inspected
        ↓
Only then: report the task complete
```

Reporting a task complete without having run the tests is the same failure
as claiming a manual fix works without checking it — don't do it.

## What Kind of Test, and Where

| Change touches | Test type | Location | Notes |
|---|---|---|---|
| Pure function / helper (`services/<domain>/helpers.py`, `repositories/utils.py`, `core/filters/`) | Unit | `tests/services/` or `tests/` | No mocks needed — pure input/output |
| Service method calling a repository | Unit | `tests/services/` | Mock the repository; assert orchestration, not Mongo behavior |
| Repository method (new query, new filter, new index) | Integration | `tests/api/` or a dedicated `tests/repositories/` if the suite grows one | Needs a real Mongo — see below, do not mock `AsyncDatabase` for query-shape tests |
| New/changed API route | Integration | `tests/api/test_<domain>_routes.py` | Follow the existing `tests/api/test_interviewer_routes.py` / `test_join_routes.py` pattern |
| LiveKit agent behavior | Unit + integration as applicable | `tests/livekit_agent/` | Mirror `tests/livekit_agent/test_agent.py` structure |

A change that only adds a repository method with no route in front of it
still needs an integration test — a filter that's wrong in Mongo's query
language doesn't show up in a mocked unit test.

## Test Structure Matches Code Structure

If `reuse-before-build` extracted a `helpers.py` out of a service, that
helper file gets its own test module — pure functions are the cheapest
tests in the repo, there's no excuse to skip them:

```python
# tests/services/test_profile_helpers.py
from services.admin.helpers import extract_name_email_extra

def test_extract_name_email_extra_missing_name():
    name, email, extra = extract_name_email_extra({"email": "a@b.com"})
    assert name == ""
    assert email == "a@b.com"
```

If a new repository subclasses `BaseRepository`, exercise both the inherited
behavior *through* the subclass and the subclass-specific behavior — do not
assume the base class is "already tested elsewhere" once a concrete
collection and real queries are involved:

```python
# tests/api/test_profile_repository.py  (integration — needs Mongo)
@pytest.mark.integration
async def test_list_by_creator_filters_by_department(mongo_test_db):
    repo = ProfileRepository(mongo_test_db)
    await repo.create(name="A", email="a@x.com", created_by=1,
                       extra_fields={"Department": "Eng"})
    await repo.create(name="B", email="b@x.com", created_by=1,
                       extra_fields={"Department": "Sales"})
    docs, total = await repo.list_by_creator(created_by=1, department="Eng")
    assert total == 1
    assert docs[0]["name"] == "A"
```

## Regression Tests for Bug Fixes

Every bug fix adds a test that fails on the pre-fix code and passes after.
Name it after the bug, not the fix: `test_report_data_status_...` (see
`tests/test_report_data_status.py`) is the right shape — it documents the
scenario that broke, not the line that changed.

## Running Tests

```bash
# Full unit suite (fast, no external deps)
uv run pytest

# Integration tests — needs Mongo reachable; mark new Mongo/HTTP tests with the marker
uv run pytest -m integration

# Single file/test while iterating
uv run pytest tests/services/test_profile_helpers.py -v
```

Use the existing `integration` marker (declared in `pyproject.toml`) for
anything requiring Mongo or the FastAPI app; leave it off pure unit tests so
`uv run pytest` alone stays fast and dependency-free.

## Checklist (before reporting any feature/fix as done)

- [ ] Unit test written and run for new/changed pure logic and helpers
- [ ] Unit test written and run for service orchestration (repo mocked)
- [ ] Integration test written and run for any new/changed Mongo query or
      route, against a real test database — not asserted from a mock
- [ ] Bug fixes include a regression test named after the failure scenario
- [ ] `uv run pytest` output was actually read, not assumed
- [ ] `uv run pytest -m integration` run if Mongo/HTTP surface changed
- [ ] No test asserts implementation details (mock call counts, internal
      variable names) instead of observable behavior

## Common Mistakes

| Mistake | Fix |
|---|---|
| "The logic is simple, it doesn't need a test" | Simple logic breaks in code review, not before. Write it anyway. |
| Testing a new repository filter only with a mocked `AsyncDatabase` | Mongo query operators (`$and`, `$or`, regex) can be syntactically valid Python and still wrong — needs a real collection |
| Declaring a task done because the code "looks right" | Done means the test ran and the output was read |
| One integration test covering an entire route, skipping the service unit test | Both layers — the unit test pins the business rule, the integration test pins the wiring |
| Skipping regression test on a "one-line fix" | One-line fixes regress just as easily as ten-line ones |
