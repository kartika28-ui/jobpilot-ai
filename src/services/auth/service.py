"""Registration and login (CLAUDE.md §19.3).

Deliberately two steps, not an upsert-on-login: email/password needs a
password to exist before anyone can log in with it, so "first login
creates the account" (the natural shape for OAuth, where Google has
already verified identity) doesn't fit here. Register is allowlist-gated
and idempotent under concurrency through the repository's unique index;
login never reveals which part of the credential pair was wrong.
"""

from src.core.config import AuthSettings
from src.core.exceptions import AuthenticationError, ConflictError, ForbiddenError, RateLimitedError
from src.core.security.passwords import hash_password, verify_password
from src.core.security.rate_limit import FixedWindowRateLimiter
from src.core.security.tokens import TokenPayload, create_access_token
from src.repositories.candidates import CandidateRepository
from src.schemas.audit import ActorType
from src.schemas.candidate import Candidate, Role
from src.services.audit.service import AuditService


class AuthService:
    def __init__(
        self,
        repository: CandidateRepository,
        settings: AuthSettings,
        login_rate_limiter: FixedWindowRateLimiter,
        audit_service: AuditService,
    ) -> None:
        self._repository = repository
        self._settings = settings
        self._login_rate_limiter = login_rate_limiter
        self._audit_service = audit_service

    async def register(self, *, email: str, password: str, request_id: str | None = None) -> str:
        normalized_email = email.lower()
        if normalized_email not in self._settings.allowed_email_set:
            raise ForbiddenError("This email is not allowed to register.")

        existing = await self._repository.find_by_email(normalized_email)
        if existing is not None:
            raise ConflictError("An account with this email already exists.")

        candidate = await self._repository.create(
            email=normalized_email, password_hash=hash_password(password), role=Role.CANDIDATE
        )
        await self._audit_service.record(
            actor_type=ActorType.CANDIDATE,
            actor_id=candidate.id,
            candidate_id=candidate.id,
            action="candidate.registered",
            request_id=request_id,
        )
        return self._issue_token(candidate)

    async def login(self, *, email: str, password: str, request_id: str | None = None) -> str:
        normalized_email = email.lower()
        if not self._login_rate_limiter.allow(normalized_email):
            raise RateLimitedError(retry_after_seconds=60)

        candidate = await self._repository.find_by_email(normalized_email)
        if candidate is None or not verify_password(password, candidate.password_hash):
            raise AuthenticationError()

        await self._audit_service.record(
            actor_type=ActorType.CANDIDATE,
            actor_id=candidate.id,
            candidate_id=candidate.id,
            action="candidate.login",
            request_id=request_id,
        )
        return self._issue_token(candidate)

    def _issue_token(self, candidate: Candidate) -> str:
        payload = TokenPayload(
            candidate_id=candidate.id, email=candidate.email_login, role=candidate.role
        )
        return create_access_token(payload, self._settings)
