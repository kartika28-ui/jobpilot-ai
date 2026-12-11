import asyncio

import pytest

from src.core.config import get_settings
from src.tasks.celery_app import celery_app


@pytest.fixture(autouse=True)
def _fresh_settings() -> None:
    get_settings.cache_clear()


def test_broker_and_backend_come_from_settings() -> None:
    settings = get_settings().celery
    assert celery_app.conf.broker_url == settings.broker_url
    assert celery_app.conf.result_backend == settings.result_backend_url


def test_reliability_settings_are_applied() -> None:
    settings = get_settings().celery
    assert celery_app.conf.task_acks_late is True
    assert celery_app.conf.worker_prefetch_multiplier == 1
    assert celery_app.conf.broker_transport_options["visibility_timeout"] == (
        settings.broker_visibility_timeout_seconds
    )
    assert celery_app.conf.task_time_limit == settings.task_time_limit_seconds
    assert celery_app.conf.task_soft_time_limit == settings.task_soft_time_limit_seconds
    assert celery_app.conf.worker_max_memory_per_child == settings.worker_max_memory_per_child_kb


def test_default_queue_and_known_queues_are_configured() -> None:
    queue_names = {q.name for q in celery_app.conf.task_queues}
    assert queue_names == {"default", "documents", "ai", "discovery", "integrations"}
    assert celery_app.conf.task_default_queue == "default"


async def _return_42() -> int:
    return 42


def test_run_async_falls_back_to_asyncio_run_outside_a_worker_process() -> None:
    from src.tasks.celery_app import run_async

    assert run_async(_return_42()) == 42


def test_run_async_reuses_the_same_worker_loop_across_calls() -> None:
    from src.tasks import celery_app as celery_app_module

    celery_app_module._worker_loop = asyncio.new_event_loop()
    try:
        first_loop_id = id(celery_app_module._worker_loop)
        celery_app_module.run_async(_return_42())
        second_loop_id = id(celery_app_module._worker_loop)
        assert first_loop_id == second_loop_id  # run_async never replaces it
    finally:
        celery_app_module._worker_loop.close()
        celery_app_module._worker_loop = None
