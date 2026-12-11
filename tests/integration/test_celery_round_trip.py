import socket
import subprocess
import sys
import time
from collections.abc import Iterator
from pathlib import Path
from uuid import uuid4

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
def worker() -> Iterator[tuple[subprocess.Popen[bytes], str]]:
    """A worker on its own node name and queue, so a stray dev worker on
    the same broker can neither answer this fixture's readiness ping nor
    steal this test's tasks (both observed as real flakiness risks on a
    shared local broker).
    """
    _ping_broker_or_skip()
    test_queue = f"test-celery-round-trip-{uuid4().hex[:8]}"
    node_name = f"test-{uuid4().hex[:8]}@{socket.gethostname()}"
    proc = subprocess.Popen(  # noqa: S603 — fixed argv, no untrusted input
        [
            sys.executable,
            "-m",
            "celery",
            "-A",
            "src.tasks.celery_app",
            "worker",
            "--loglevel=info",
            "--concurrency=1",
            "-Q",
            test_queue,
            "-n",
            node_name,
        ],
        cwd=REPO_ROOT,
    )
    try:
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            pong = celery_app.control.inspect(destination=[node_name], timeout=1).ping()
            if pong and node_name in pong:
                break
            time.sleep(0.5)
        else:
            proc.terminate()
            pytest.fail("Celery worker did not become ready in time")
        yield proc, test_queue
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=10)


def test_ping_task_round_trips_through_a_real_worker(
    worker: tuple[subprocess.Popen[bytes], str],
) -> None:
    from src.tasks.sample_tasks import ping

    _, queue = worker
    result = ping.apply_async(queue=queue)
    assert result.get(timeout=10) == "pong"


def test_slow_task_is_killed_by_its_soft_time_limit(
    worker: tuple[subprocess.Popen[bytes], str],
) -> None:
    from src.tasks.sample_tasks import slow

    _, queue = worker
    result = slow.apply_async(queue=queue)
    with pytest.raises(SoftTimeLimitExceeded):
        result.get(timeout=10)


def test_failing_task_surfaces_its_real_exception(
    worker: tuple[subprocess.Popen[bytes], str],
) -> None:
    from src.tasks.sample_tasks import failing

    _, queue = worker
    result = failing.apply_async(queue=queue)
    with pytest.raises(ValueError, match="boom"):
        result.get(timeout=10)


def test_soft_timeout_does_not_leak_into_the_next_task(
    worker: tuple[subprocess.Popen[bytes], str], tmp_path: Path
) -> None:
    from src.tasks.sample_tasks import leaky_probe, wait_seconds

    _, queue = worker
    marker = tmp_path / "marker.txt"

    result = leaky_probe.apply_async(args=[str(marker)], queue=queue)
    with pytest.raises(SoftTimeLimitExceeded):
        result.get(timeout=10)

    # _leaky_probe_async's remaining sleep (it runs 3s total, killed at its
    # 1s soft limit, so ~2s of "sleep" is still pending on the shared loop)
    # only gets a chance to fire while the loop is actually running. A
    # follow-up task that returns instantly (no internal await) never
    # blocks in select() long enough for that to happen — it has to
    # actually wait, for longer than the leak's remaining time, for this
    # test to be a real proof rather than a race that happens to pass.
    wait_result = wait_seconds.apply_async(args=[3], queue=queue)
    assert wait_result.get(timeout=10) == "done"

    assert not marker.exists(), "the timed-out coroutine kept running after soft-kill"


def test_worker_reuses_the_same_event_loop_across_two_tasks(
    worker: tuple[subprocess.Popen[bytes], str],
) -> None:
    from src.tasks.sample_tasks import loop_id

    _, queue = worker
    first = loop_id.apply_async(queue=queue).get(timeout=10)
    second = loop_id.apply_async(queue=queue).get(timeout=10)
    assert first == second
