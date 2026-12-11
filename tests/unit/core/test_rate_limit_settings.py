import pytest

from src.core.config import RateLimitSettings, get_settings


@pytest.fixture(autouse=True)
def _fresh_settings() -> None:
    get_settings.cache_clear()


def test_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    for key in ("RATE_LIMIT_REDIS_URL", "RATE_LIMIT_REQUESTS_PER_WINDOW"):
        monkeypatch.delenv(key, raising=False)
    settings = RateLimitSettings(_env_file=None)  # type: ignore[call-arg]
    assert settings.redis_url == "redis://localhost:6380/2"
    assert settings.requests_per_window == 300
    assert settings.window_seconds == 60
    assert settings.enabled is True


def test_get_settings_exposes_rate_limit_section() -> None:
    assert isinstance(get_settings().rate_limit, RateLimitSettings)
