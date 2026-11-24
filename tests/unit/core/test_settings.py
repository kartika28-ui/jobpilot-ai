import pytest
from pydantic import ValidationError

from src.core.config import Environment, LogFormat, get_settings


@pytest.fixture(autouse=True)
def _fresh_settings() -> None:
    get_settings.cache_clear()


def test_defaults_are_safe_for_local_development(monkeypatch: pytest.MonkeyPatch) -> None:
    for key in ("APP_ENVIRONMENT", "LOG_LEVEL", "LOG_FORMAT"):
        monkeypatch.delenv(key, raising=False)

    settings = get_settings()

    assert settings.app.environment is Environment.DEVELOPMENT
    assert settings.log.level == "INFO"
    assert settings.log.format is LogFormat.JSON


def test_environment_variables_override_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_ENVIRONMENT", "production")
    monkeypatch.setenv("LOG_LEVEL", "warning")
    monkeypatch.setenv("LOG_FORMAT", "console")

    settings = get_settings()

    assert settings.app.environment is Environment.PRODUCTION
    assert settings.log.level == "WARNING"
    assert settings.log.format is LogFormat.CONSOLE


def test_invalid_log_level_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LOG_LEVEL", "LOUD")

    with pytest.raises(ValidationError):
        get_settings()


def test_get_settings_is_cached() -> None:
    assert get_settings() is get_settings()
