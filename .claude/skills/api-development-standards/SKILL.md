---
name: api-development-standards
description: >-
  Use when creating or modifying any FastAPI route in this repo — new
  endpoint, new router, changed request/response schema, new list endpoint,
  or any change to auth, validation, or error handling on a route. Also use
  when deciding an endpoint's HTTP status code or error response, or when a
  list endpoint is missing pagination.
---

# API Development Standards

Every route in this repo is reviewed against this checklist before it's
considered done. It complements two other skills — use all three together:
`reuse-before-build` (don't duplicate filters/pagination/CRUD logic) and
`mandatory-feature-testing` (every endpoint ships with tests, including one
test per error scenario below).

## 1. Naming and Versioning

- Resource-oriented paths, never verbs: `/apprentices`, not `/getApprentices`
  or `/createApprentice`. Method (`GET`/`POST`/`PATCH`/`DELETE`) carries the
  verb.
- Every route lives under `/v1` (`src/api/v1/<domain>/routes.py`, wired in
  `src/api/v1/router.py`). Do not add unversioned routes.
- **Only cut a `v2` router when a change breaks an existing response
  contract** — a field changes type/meaning, a field is removed, or status
  codes for existing scenarios change. Additive, optional fields and new
  endpoints stay in `v1`. When `v2` is genuinely needed: new package
  `src/api/v2/<domain>/`, mounted alongside `v1_router` in
  `src/api/router.py`, old `v1` router kept and marked deprecated in its
  route `summary`/`description` rather than deleted outright — callers on
  `v1` must not break silently.
- Route module layout matches the existing pattern exactly: `routes.py`
  (handlers), `schemas.py` (request/response models), `dependencies.py`
  (DI getters). Don't inline schemas in `routes.py`.

## 2. Structured Error Response (mandatory shape)

This repo has **two** error response shapes in production right now —
`APIError` subclasses produce the structured contract below, but raw
`HTTPException(detail=...)` (still used in several routes, e.g.
`admin/results/routes.py`, `admin/profiles/routes.py`) produces a flatter
`{"success": false, "message": ...}` body with no `error.code`. **New and
modified endpoints must always raise a domain `APIError` subclass from
`src/core/exceptions/__init__.py`, never a raw `HTTPException` with a string
`detail`.** This is the one the global `rest-api-design` skill's contract
maps to; treat the flat `HTTPException` shape as legacy debt, not a pattern
to extend.

```json
{
  "success": false,
  "error": {
    "code": "PROF_7001",
    "message": "Apprentice profile not found.",
    "details": null,
    "request_id": "..."
  }
}
```

**Adding a new error case:**

1. Check `ErrorCode` in `src/core/exceptions/__init__.py` for the domain's
   existing prefix (`PROF_7xxx`, `AUTH_1xxx`, `VAL_2xxx`, …). Reuse the
   prefix; add the next number in the sequence — don't invent a new prefix
   for a domain that already has one.
2. Add a subclass next to the domain's other errors:
   ```python
   class ProfileArchiveFailedError(APIError):
       def __init__(self, message: str = "Failed to archive profile.", **kwargs):
           super().__init__(409, ErrorCode.PROF_ARCHIVE_FAILED, message, **kwargs)
   ```
3. Raise it from the service/repository layer, not the route — the route
   should not construct error messages, only propagate.
4. Never expose a raw exception, stack trace, or Mongo error string in
   `message`/`details`.

## 3. Derive Status Codes and Errors From Scenarios, Not Guesswork

Before writing the handler, write the scenario table. This is what turns
"pick a status code" from a guess into an analysis:

| Scenario | Status | Error code | Notes |
|---|---|---|---|
| Success (read) | 200 | — | |
| Success (create) | 201 | — | `response_model` + `status_code=status.HTTP_201_CREATED` |
| Success (delete/archive) | 200 or 204 | — | 204 only if body is truly empty |
| Resource doesn't exist | 404 | `<DOMAIN>_NOT_FOUND` | Never distinguish "doesn't exist" from "exists but not yours" — see ownership below |
| Exists but owned by another admin/tenant | 404 | `<DOMAIN>_NOT_FOUND` | Same code as above — a 403 here confirms the id exists, leaking existence to a caller who has no business knowing |
| Missing/invalid bearer token | 401 | `AUTH_MISSING_TOKEN` / `AUTH_INVALID_TOKEN` | |
| Valid token, action not permitted | 403 | `AUTH_UNAUTHORIZED` | Only when the resource's existence is not itself sensitive |
| Request body fails validation | 422 | (validation handler) | Pydantic-level; don't hand-roll |
| Business-rule conflict (duplicate email, already archived, in-use) | 409 | domain-specific (`PROF_DUPLICATE_EMAIL`) | |
| Downstream dependency failure (Mongo, GCS, external auth) | 502/503/500 | `INT_*` | Never surface the downstream error text |
| Unexpected server error | 500 | `INT_SERVER_ERROR` | Handled globally — don't catch-all in the route |

Fill in every row that applies to the endpoint being built *before* writing
the handler body, then write one test per row (see §7). An endpoint that
only has a happy-path test has not had its errors analyzed — it's had them
guessed.

## 4. Reusable Filters and Utilities — Don't Hand-Roll in the Route

Routes must not build Mongo queries or pagination math inline. Filtering,
sorting, and pagination belong in the repository, built with
`MongoFilterBuilder` and `BaseRepository.paginate` from `reuse-before-build`.
A route's job is to turn `Query()` params into a call:

```python
@router.get("", response_model=ApprenticeListResponse)
async def list_apprentices(
    token_info: Annotated[TokenInfo, Depends(validate_access_token)],
    service: ProfileServiceDep,
    page: int = Query(1, ge=1),
    limit: int = Query(20, ge=1, le=100),
    search: Optional[str] = None,
    department: Optional[str] = None,
):
    docs, total = await service.list_apprentices(
        admin_id=token_info.user.id,
        skip=(page - 1) * limit,
        limit=limit,
        search=search,
        department=department,
    )
    return ApprenticeListResponse(
        apprentices=docs, total=total, page=page, limit=limit,
        pages=ceil(total / limit) if total else 0,
    )
```

If two list endpoints need the same `search`/sort/filter query params,
extract them into a shared Pydantic `Query`-model or dependency in the
domain's `schemas.py`/`dependencies.py` rather than repeating the
`Query(...)` declarations.

## 5. Pagination Is Required on Every List Endpoint

`ApprenticeListResponse` (`api/v1/admin/profiles/schemas.py`) is the
reference shape — copy it, don't reinvent a different one:

```python
class <Domain>ListResponse(BaseModel):
    items: list[<Domain>Response]
    total: int
    page: int
    limit: int
    pages: int
```

`admin/results/routes.py: list_results` currently returns a bare
unpaginated list — **do not copy that pattern into a new endpoint.** If you
touch that endpoint for another reason, flag the missing pagination rather
than extending the unpaginated shape further. Bound `limit` with
`Query(..., le=100)` (or the domain's appropriate ceiling) so a caller can't
force an unbounded fetch — pair with `BaseRepository.paginate`, which always
takes a `limit`.

## 6. JWT Authorization

Every route that touches admin- or apprentice-owned data declares its auth
dependency explicitly — `Annotated[TokenInfo, Depends(validate_access_token)]`
for admin routes, `Annotated[SessionTokenInfo, Depends(validate_session_token)]`
for apprentice/session routes (`api/v1/auth/dependencies.py`). Declare it
even on an endpoint that feels internal-only; there is no "trusted by
default" route.

**Known deviation to be aware of, not to imitate:** admin auth currently
falls back to a hardcoded open-mode user (`_OPEN_USER`, id=1) when no bearer
token is present, and `validate_session_token` silently swallows apprentice
token failures (`except Exception: pass`) and also falls back to the open
user. This means auth is not currently enforced end-to-end. New code must
still declare the dependency and scope every query by the resolved
`admin_id`/`user_id` (as `ProfileRepository` does via `created_by`) so that
the day the open-mode fallback is removed, no route needs to change — only
the dependency's internals do. Never add a new bypass of this kind; if a
route is genuinely public, mark it explicitly (see the tenancy pattern for
slug-routed public endpoints in `recruitment-service`'s `CLAUDE.md` for the
shape of "deliberately public" vs "accidentally open").

- Never decode a JWT locally in a route or service — token validation goes
  through `auth_service.validate_token` / `apprentice_service.validate_apprentice_token`.
- Never trust an `admin_id`/`user_id` passed in the request body or query
  string for authorization — always take it from the validated token
  (`token_info.user.id`), and only accept a body/query id for genuinely
  public, slug/token-routed endpoints.

## 7. Validation

- Request bodies are Pydantic models in `schemas.py` — never raw `dict`
  parameters. Validation errors are handled globally
  (`RequestValidationError` → 422); don't catch and re-wrap them.
- Path/query params get FastAPI's own constraints, not manual `if` checks:
  `Query(1, ge=1)`, `Query(20, ge=1, le=100)`, not `if limit > 100: raise`.
- File uploads validate extension *and* content, mirroring
  `upload_apprentices`'s `.csv`/`.xlsx` check — reuse that check via a
  shared helper (see `reuse-before-build`) instead of re-writing the
  `filename.endswith(...)` chain per upload endpoint.
- A `response_model` is set on every route so FastAPI validates and
  documents the output shape — don't return a bare `dict` from a new
  endpoint even though some existing ones do (`admin/results/routes.py`).

## 8. Status Codes

- `200` default GET/PATCH, `201` + `response_model` + `Location`-worthy
  create endpoints (see `upload_apprentices`), `204` only for a body-less
  delete. Never `200` for a failed operation — that's what §3's table is
  for.
- Set `status_code=` explicitly on the decorator for anything other than
  the FastAPI default 200; don't rely on the default when the operation
  creates a resource.

## 9. Testing — Every CRUD/Feature Set, Every Scenario Row

This is `mandatory-feature-testing` applied to APIs specifically: once the
scenario table from §3 is filled in, each row becomes a test in
`tests/api/test_<domain>_routes.py`:

```python
@pytest.mark.integration
async def test_get_profile_not_found_returns_404(client, auth_headers):
    resp = await client.get("/v1/apprentices/000000000000000000000000",
                             headers=auth_headers)
    assert resp.status_code == 404
    body = resp.json()
    assert body["success"] is False
    assert body["error"]["code"] == "PROF_7001"

@pytest.mark.integration
async def test_get_profile_owned_by_other_admin_returns_404_not_403(client, other_admin_headers, seeded_profile):
    resp = await client.get(f"/v1/apprentices/{seeded_profile['id']}",
                             headers=other_admin_headers)
    assert resp.status_code == 404  # never 403 — existence must not leak
```

Do not report a CRUD/feature endpoint set complete without: one test for
the happy path per verb, one test per error row from the scenario table,
and one test proving list pagination bounds (`total`/`pages` correct,
`limit` capped). Run `uv run pytest -m integration` before claiming done.

## Common Mistakes

| Mistake | Fix |
|---|---|
| `raise HTTPException(status_code=404, detail="not found")` | Raise the domain's `APIError` subclass instead — keeps the structured `error.code` contract |
| Returning `403` when a resource belongs to another owner | Return `404` — don't confirm the id exists to a caller with no access |
| New list endpoint returns a bare list, no `total`/`page` | Copy `ApprenticeListResponse`'s shape |
| Building `$and`/regex filters inline in the route or service | Use `MongoFilterBuilder` (`reuse-before-build`) |
| Skipping the scenario table and writing only the happy-path test | Fill §3's table first — it's also the test list |
| Adding a `v2` router for an additive, non-breaking field | Stays in `v1` — `v2` is for breaking changes only |
