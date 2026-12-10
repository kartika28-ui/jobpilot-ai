import pytest

from src.core.config import AuthSettings, get_settings


@pytest.fixture(autouse=True)
def _fresh_settings() -> None:
    get_settings.cache_clear()


def test_defaults_point_at_no_one_allowed(monkeypatch: pytest.MonkeyPatch) -> None:
    for key in ("AUTH_ALLOWED_EMAILS", "AUTH_JWT_SECRET"):
        monkeypatch.delenv(key, raising=False)

    settings = AuthSettings(_env_file=None)  # type: ignore[call-arg]

    assert settings.allowed_email_set == frozenset()
    assert settings.access_token_ttl_minutes == 60 * 24


def test_allowed_email_set_is_normalised(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(
        "AUTH_ALLOWED_EMAILS", " Alice@Example.com ,bob@example.com, ,bob@example.com"
    )

    settings = AuthSettings()

    assert settings.allowed_email_set == {"alice@example.com", "bob@example.com"}


def test_get_settings_exposes_auth_section() -> None:
    assert isinstance(get_settings().auth, AuthSettings)
