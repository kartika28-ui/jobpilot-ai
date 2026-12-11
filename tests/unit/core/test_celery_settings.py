import pytest

from src.core.config import CelerySettings, get_settings


@pytest.fixture(autouse=True)
def _fresh_settings() -> None:
    get_settings.cache_clear()


def test_defaults_point_at_local_valkey(monkeypatch: pytest.MonkeyPatch) -> None:
    for key in ("CELERY_BROKER_URL", "CELERY_RESULT_BACKEND_URL"):
        monkeypatch.delenv(key, raising=False)
    settings = CelerySettings(_env_file=None)  # type: ignore[call-arg]
    assert settings.broker_url == "redis://localhost:6379/0"
    assert settings.result_backend_url == "redis://localhost:6379/1"
    assert settings.task_time_limit_seconds == 300
    assert settings.task_soft_time_limit_seconds == 240
    assert settings.worker_max_memory_per_child_kb == 200_000


def test_get_settings_exposes_celery_section() -> None:
    assert isinstance(get_settings().celery, CelerySettings)
