"""Infra-proving tasks only — not part of any real workflow.

These exist solely so F-08 can prove the Celery app works end-to-end
against a real broker before anything in this system actually needs to
run in the background (Phase 1A's resume_ingestion workflow is the first
real consumer).
"""

import asyncio
from pathlib import Path

from src.tasks.celery_app import celery_app, run_async


async def _ping_async() -> str:
    return "pong"


@celery_app.task(name="tasks.ping")
def ping() -> str:
    return run_async(_ping_async())


async def _slow_async() -> None:
    await asyncio.sleep(5)


@celery_app.task(name="tasks.slow", soft_time_limit=1)
def slow() -> None:
    run_async(_slow_async())


async def _failing_async() -> None:
    raise ValueError("boom")


@celery_app.task(name="tasks.failing")
def failing() -> None:
    run_async(_failing_async())


async def _noop_async() -> str:
    return "ok"


@celery_app.task(name="tasks.noop")
def noop() -> str:
    return run_async(_noop_async())


async def _leaky_probe_async(marker_path: str) -> None:
    # Sleeps past its own soft_time_limit below. If run_async lets the
    # coroutine keep running on the worker's persistent loop after the
    # soft-kill signal unwinds run_until_complete (rather than cancelling
    # it), this write happens anyway, on whatever task runs next in this
    # child — the marker file is how the regression test observes that.
    await asyncio.sleep(3)
    await asyncio.to_thread(Path(marker_path).write_text, "resumed")


@celery_app.task(name="tasks.leaky_probe", soft_time_limit=1)
def leaky_probe(marker_path: str) -> None:
    run_async(_leaky_probe_async(marker_path))


async def _wait_seconds_async(seconds: float) -> str:
    await asyncio.sleep(seconds)
    return "done"


@celery_app.task(name="tasks.wait_seconds")
def wait_seconds(seconds: float) -> str:
    return run_async(_wait_seconds_async(seconds))


async def _loop_id_async() -> int:
    return id(asyncio.get_running_loop())


@celery_app.task(name="tasks.loop_id")
def loop_id() -> int:
    return run_async(_loop_id_async())
