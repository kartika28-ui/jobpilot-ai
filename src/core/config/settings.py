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

from pydantic import BaseModel, ConfigDict, field_validator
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


class Settings(BaseModel):
    model_config = ConfigDict(frozen=True)

    app: AppSettings
    log: LogSettings
    mongo: MongoSettings
    security: SecuritySettings


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings(
        app=AppSettings(), log=LogSettings(), mongo=MongoSettings(), security=SecuritySettings()
    )
