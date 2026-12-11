import pytest

from src.core.config import CelerySettings, get_settings


@pytest.fixture(autouse=True)
def _fresh_settings() -> None:
    get_settings.cache_clear()


def test_defaults_point_at_local_valkey(monkeypatch: pytest.MonkeyPatch) -> None:
    for key in ("CELERY_BROKER_URL", "CELERY_RESULT_BACKEND_URL"):
        monkeypatch.delenv(key, raising=False)
    settings = CelerySettings(_env_file=None)  # type: ignore[call-arg]
    assert settings.broker_url == "redis://localhost:6380/0"
    assert settings.result_backend_url == "redis://localhost:6380/1"
    assert settings.task_time_limit_seconds == 300
    assert settings.task_soft_time_limit_seconds == 240
    assert settings.worker_max_memory_per_child_kb == 200_000


def test_get_settings_exposes_celery_section() -> None:
    assert isinstance(get_settings().celery, CelerySettings)


@pytest.mark.parametrize(
    "field",
    [
        "task_time_limit_seconds",
        "task_soft_time_limit_seconds",
        "broker_visibility_timeout_seconds",
        "worker_max_memory_per_child_kb",
    ],
)
def test_non_positive_values_are_rejected(field: str) -> None:
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        CelerySettings(_env_file=None, **{field: 0})  # type: ignore[call-arg, arg-type]


def test_soft_limit_must_be_below_the_hard_limit() -> None:
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        CelerySettings(  # type: ignore[call-arg]
            _env_file=None, task_soft_time_limit_seconds=300, task_time_limit_seconds=300
        )


def test_hard_limit_must_be_below_the_visibility_timeout() -> None:
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        CelerySettings(  # type: ignore[call-arg]
            _env_file=None, task_time_limit_seconds=3600, broker_visibility_timeout_seconds=3600
        )
