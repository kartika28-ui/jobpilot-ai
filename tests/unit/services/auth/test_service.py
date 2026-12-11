from datetime import UTC, datetime
from typing import Any

import pytest

from src.core.config import AuthSettings
from src.core.exceptions import (
    AuthenticationError,
    ConflictError,
    ForbiddenError,
    RateLimitedError,
)
from src.core.security.rate_limit import FixedWindowRateLimiter
from src.core.security.tokens import decode_access_token
from src.schemas.candidate import Candidate, CandidateStatus, Role
from src.services.auth.service import AuthService


class _FakeCandidateRepository:
    """An in-memory stand-in, not a mock — the service's actual business
    rules (allowlist, duplicate check, password check) must run for real.
    """

    def __init__(self) -> None:
        self._by_email: dict[str, Candidate] = {}
        self._next_id = 1

    async def find_by_email(self, email: str) -> Candidate | None:
        return self._by_email.get(email.lower())

    async def create(self, *, email: str, password_hash: str, role: Role) -> Candidate:
        normalized = email.lower()
        if normalized in self._by_email:
            raise ConflictError("An account with this email already exists.")
        now = datetime.now(UTC)
        candidate = Candidate(
            id=str(self._next_id),
            email_login=normalized,
            password_hash=password_hash,
            role=role,
            status=CandidateStatus.ACTIVE,
            created_at=now,
            updated_at=now,
        )
        self._next_id += 1
        self._by_email[normalized] = candidate
        return candidate


class _FakeAuditService:
    def __init__(self) -> None:
        self.recorded: list[dict[str, Any]] = []

    async def record(self, **kwargs: Any) -> None:
        self.recorded.append(kwargs)


@pytest.fixture
def settings() -> AuthSettings:
    return AuthSettings(  # type: ignore[call-arg]
        _env_file=None,
        allowed_emails="allowed@example.com",
        jwt_secret="test-secret-that-is-long-enough-for-hs256",
    )


@pytest.fixture
def service(settings: AuthSettings) -> AuthService:
    return AuthService(
        _FakeCandidateRepository(), settings, FixedWindowRateLimiter(limit=5), _FakeAuditService()
    )


async def test_register_issues_a_token_for_an_allowlisted_email(
    service: AuthService, settings: AuthSettings
) -> None:
    token = await service.register(email="allowed@example.com", password="correct horse battery")

    decoded = decode_access_token(token, settings)
    assert decoded.email == "allowed@example.com"
    assert decoded.role is Role.CANDIDATE


async def test_register_rejects_an_email_not_on_the_allowlist(service: AuthService) -> None:
    with pytest.raises(ForbiddenError):
        await service.register(email="stranger@example.com", password="whatever-password")


async def test_register_rejects_a_duplicate_email(service: AuthService) -> None:
    await service.register(email="allowed@example.com", password="first-password-here")

    with pytest.raises(ConflictError):
        await service.register(email="allowed@example.com", password="second-password-here")


async def test_register_is_case_insensitive_on_email(service: AuthService) -> None:
    await service.register(email="Allowed@Example.com", password="first-password-here")

    with pytest.raises(ConflictError):
        await service.register(email="allowed@example.com", password="second-password-here")


async def test_login_succeeds_with_the_correct_password(service: AuthService) -> None:
    await service.register(email="allowed@example.com", password="correct horse battery")

    token = await service.login(email="allowed@example.com", password="correct horse battery")

    assert token


async def test_login_fails_with_the_wrong_password(service: AuthService) -> None:
    await service.register(email="allowed@example.com", password="correct horse battery")

    with pytest.raises(AuthenticationError):
        await service.login(email="allowed@example.com", password="wrong password")


async def test_register_records_an_audit_entry(service: AuthService) -> None:
    await service.register(
        email="allowed@example.com", password="correct horse battery", request_id="req-42"
    )

    audit_service: _FakeAuditService = service._audit_service  # type: ignore[attr-defined]
    assert audit_service.recorded[0]["action"] == "candidate.registered"
    assert audit_service.recorded[0]["request_id"] == "req-42"
    assert "email" not in audit_service.recorded[0].get("metadata", {})


async def test_login_fails_for_an_unknown_email_with_the_same_error_as_a_wrong_password(
    service: AuthService,
) -> None:
    # Same exception/message either way, so a response never confirms
    # whether the email exists (security-design §2).
    with pytest.raises(AuthenticationError):
        await service.login(email="nobody@example.com", password="anything")


async def test_login_is_rate_limited_per_email(settings: AuthSettings) -> None:
    service = AuthService(
        _FakeCandidateRepository(), settings, FixedWindowRateLimiter(limit=2), _FakeAuditService()
    )
    await service.register(email="allowed@example.com", password="correct horse battery")

    for _ in range(2):
        with pytest.raises(AuthenticationError):
            await service.login(email="allowed@example.com", password="wrong")

    with pytest.raises(RateLimitedError):
        await service.login(email="allowed@example.com", password="wrong")
