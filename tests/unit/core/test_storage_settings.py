import pytest

from src.core.config import StorageBackendName, StorageSettings, get_settings


@pytest.fixture(autouse=True)
def _fresh_settings() -> None:
    get_settings.cache_clear()


def test_defaults_use_gridfs(monkeypatch: pytest.MonkeyPatch) -> None:
    for key in ("STORAGE_BACKEND", "STORAGE_LOCAL_ROOT"):
        monkeypatch.delenv(key, raising=False)
    settings = StorageSettings(_env_file=None)  # type: ignore[call-arg]
    assert settings.backend is StorageBackendName.GRIDFS


def test_backend_can_be_overridden_to_local(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("STORAGE_BACKEND", "local")
    assert StorageSettings().backend is StorageBackendName.LOCAL


def test_get_settings_exposes_storage_section() -> None:
    assert isinstance(get_settings().storage, StorageSettings)
