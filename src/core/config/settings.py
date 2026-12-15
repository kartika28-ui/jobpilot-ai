"""Typed application settings.

Every environment-dependent value is read here and nowhere else. Settings are
built lazily through ``get_settings()`` so tests can override the environment
and call ``get_settings.cache_clear()`` instead of depending on import order.

Sections are added by the task that first needs them (database, storage,
auth, LLM providers, ...); there are no speculative settings here.
"""

from enum import StrEnum
from functools import lru_cache
from typing import Literal

from pydantic import BaseModel, ConfigDict, PositiveInt, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]


class Environment(StrEnum):
    DEVELOPMENT = "development"
    TEST = "test"
    PRODUCTION = "production"


class LogFormat(StrEnum):
    JSON = "json"
    CONSOLE = "console"


class _Section(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", frozen=True)


class AppSettings(_Section):
    model_config = SettingsConfigDict(env_prefix="APP_")

    name: str = "jobpilot-ai"
    environment: Environment = Environment.DEVELOPMENT


class LogSettings(_Section):
    model_config = SettingsConfigDict(env_prefix="LOG_")

    level: LogLevel = "INFO"
    format: LogFormat = LogFormat.JSON

    @field_validator("level", mode="before")
    @classmethod
    def _normalise_level(cls, value: object) -> object:
        return value.upper() if isinstance(value, str) else value


class MongoSettings(_Section):
    model_config = SettingsConfigDict(env_prefix="MONGODB_")

    url: str = "mongodb://localhost:27017"
    database: str = "jobpilot"


class SecuritySettings(_Section):
    model_config = SettingsConfigDict(env_prefix="SECURITY_")

    # Signs pagination cursors so a client can't forge one to see past the
    # page boundary. Not used for anything secret; still must be overridden
    # in production so cursors minted by one deployment aren't valid on
    # another.
    cursor_signing_key: str = "dev-insecure-change-me"


class AuthSettings(_Section):
    """Allowlisted email/password auth (CLAUDE.md §19.3). No refresh-token
    rotation or session revocation by design, so there is one setting for
    token lifetime and nothing for a sessions store.
    """

    model_config = SettingsConfigDict(env_prefix="AUTH_")

    jwt_secret: str = "dev-insecure-change-me"  # noqa: S105 — dev-only default, not a real secret
    jwt_algorithm: str = "HS256"
    access_token_ttl_minutes: int = 60 * 24
    # Comma-separated list of emails allowed to register. Empty means no one
    # can register yet — intentional: an empty allowlist must not silently
    # mean "everyone", for a tool meant for 2-4 named people.
    allowed_emails: str = ""
    login_rate_limit_per_minute: int = 5

    @property
    def allowed_email_set(self) -> frozenset[str]:
        return frozenset(
            email.strip().lower() for email in self.allowed_emails.split(",") if email.strip()
        )


class StorageBackendName(StrEnum):
    LOCAL = "local"
    GRIDFS = "gridfs"


class StorageSettings(_Section):
    """Object storage (CLAUDE.md §19.4). GridFS by default, since it needs
    no infrastructure beyond the MongoDB already running; local filesystem
    is available for fast, infra-free tests.
    """

    model_config = SettingsConfigDict(env_prefix="STORAGE_")

    backend: StorageBackendName = StorageBackendName.GRIDFS
    local_root: str = "./.data/storage"


class CelerySettings(_Section):
    """Background task execution (CLAUDE.md §19.5, decision D6). Valkey is
    the broker and result backend — open-source, Redis-protocol-compatible,
    so the connection URLs below still use the ``redis://`` scheme.

    The ordering invariant (soft < hard < visibility timeout) matters
    operationally, not just cosmetically: with ``task_acks_late=True``, a
    hard limit at or past the visibility timeout lets the broker redeliver
    a still-running task to another worker, so it executes twice.
    """

    model_config = SettingsConfigDict(env_prefix="CELERY_")

    broker_url: str = "redis://localhost:6380/0"
    result_backend_url: str = "redis://localhost:6380/1"
    task_time_limit_seconds: PositiveInt = 300
    task_soft_time_limit_seconds: PositiveInt = 240
    broker_visibility_timeout_seconds: PositiveInt = 3600
    worker_max_memory_per_child_kb: PositiveInt = 200_000

    @model_validator(mode="after")
    def _check_limit_ordering(self) -> "CelerySettings":
        if self.task_soft_time_limit_seconds >= self.task_time_limit_seconds:
            raise ValueError(
                "task_soft_time_limit_seconds must be less than task_time_limit_seconds"
            )
        if self.task_time_limit_seconds >= self.broker_visibility_timeout_seconds:
            raise ValueError(
                "task_time_limit_seconds must be less than broker_visibility_timeout_seconds, "
                "or acks_late can cause the broker to redeliver a still-running task"
            )
        return self


class RateLimitSettings(_Section):
    """Abuse protection (CLAUDE.md §19.5, security-design.md §10), backed
    by the Valkey instance F-08 already stood up — per decision D6, a
    second counter mechanism (e.g. MongoDB) isn't needed once a broker
    already exists.
    """

    model_config = SettingsConfigDict(env_prefix="RATE_LIMIT_")

    redis_url: str = "redis://localhost:6380/2"
    requests_per_window: PositiveInt = 300
    window_seconds: PositiveInt = 60
    enabled: bool = True


class ResumeSettings(_Section):
    """Resume upload limits (resume-processing.md §2)."""

    model_config = SettingsConfigDict(env_prefix="RESUME_")

    max_upload_bytes: PositiveInt = 5_242_880  # 5 MiB


class TemplateSettings(_Section):
    """The approved resume template asset (CLAUDE.md §18.1). The checksum
    here is a settings value, not a hardcoded literal in business logic, but
    it must only change alongside a product-owner-approved new template
    version (CLAUDE.md §18.1 item 7) — never to make a drifted file pass.
    """

    model_config = SettingsConfigDict(env_prefix="TEMPLATE_")

    path: str = "assets/templates/jobpilot-resume-template.docx"
    sha256: str = "c2414c7f343db71e153ae04187221bdcb444f018ba7af0e1604b26d4dcaf9fcb"


class Settings(BaseModel):
    model_config = ConfigDict(frozen=True)

    app: AppSettings
    log: LogSettings
    mongo: MongoSettings
    security: SecuritySettings
    auth: AuthSettings
    storage: StorageSettings
    celery: CelerySettings
    rate_limit: RateLimitSettings
    template: TemplateSettings
    resume: ResumeSettings


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings(
        app=AppSettings(),
        log=LogSettings(),
        mongo=MongoSettings(),
        security=SecuritySettings(),
        auth=AuthSettings(),
        storage=StorageSettings(),
        celery=CelerySettings(),
        rate_limit=RateLimitSettings(),
        template=TemplateSettings(),
        resume=ResumeSettings(),
    )
