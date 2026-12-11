import subprocess
import sys
import time
from collections.abc import Iterator
from pathlib import Path

import pytest
import redis
from celery.exceptions import SoftTimeLimitExceeded

from src.core.config import get_settings
from src.tasks.celery_app import celery_app

REPO_ROOT = Path(__file__).resolve().parents[2]


def _ping_broker_or_skip() -> None:
    settings = get_settings().celery
    try:
        redis.Redis.from_url(settings.broker_url, socket_connect_timeout=1).ping()
    except redis.RedisError as exc:
        pytest.skip(f"Celery broker not reachable at {settings.broker_url}: {exc}")


@pytest.fixture
def worker_process() -> Iterator[subprocess.Popen[bytes]]:
    _ping_broker_or_skip()
    proc = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "celery",
            "-A",
            "src.tasks.celery_app",
            "worker",
            "--loglevel=info",
            "--concurrency=1",
        ],
        cwd=REPO_ROOT,
    )
    try:
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            if celery_app.control.inspect(timeout=1).ping():
                break
            time.sleep(0.5)
        else:
            proc.terminate()
            pytest.fail("Celery worker did not become ready in time")
        yield proc
    finally:
        proc.terminate()
        proc.wait(timeout=10)


def test_ping_task_round_trips_through_a_real_worker(
    worker_process: subprocess.Popen[bytes],
) -> None:
    from src.tasks.sample_tasks import ping

    result = ping.delay()
    assert result.get(timeout=10) == "pong"


def test_slow_task_is_killed_by_its_soft_time_limit(
    worker_process: subprocess.Popen[bytes],
) -> None:
    from src.tasks.sample_tasks import slow

    result = slow.delay()
    with pytest.raises(SoftTimeLimitExceeded):
        result.get(timeout=10)


def test_failing_task_surfaces_its_real_exception(
    worker_process: subprocess.Popen[bytes],
) -> None:
    from src.tasks.sample_tasks import failing

    result = failing.delay()
    with pytest.raises(ValueError, match="boom"):
        result.get(timeout=10)
