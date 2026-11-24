import pytest

from src.core.config import MongoSettings, get_settings


@pytest.fixture(autouse=True)
def _fresh_settings() -> None:
    get_settings.cache_clear()


def test_defaults_point_at_local_mongo(monkeypatch: pytest.MonkeyPatch) -> None:
    for key in ("MONGODB_URL", "MONGODB_DATABASE"):
        monkeypatch.delenv(key, raising=False)

    # Ignore the developer's local .env (which points at non-default ports)
    # so this test asserts the class's actual defaults.
    settings = MongoSettings(_env_file=None)  # type: ignore[call-arg]

    assert settings.url == "mongodb://localhost:27017"
    assert settings.database == "jobpilot"


def test_environment_overrides_mongo_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MONGODB_URL", "mongodb://example:27017")
    monkeypatch.setenv("MONGODB_DATABASE", "custom")

    settings = MongoSettings()

    assert settings.url == "mongodb://example:27017"
    assert settings.database == "custom"


def test_get_settings_exposes_mongo_section() -> None:
    assert isinstance(get_settings().mongo, MongoSettings)
