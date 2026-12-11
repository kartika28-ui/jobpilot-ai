"""Infra-proving tasks only — not part of any real workflow.

These exist solely so F-08 can prove the Celery app works end-to-end
against a real broker before anything in this system actually needs to
run in the background (Phase 1A's resume_ingestion workflow is the first
real consumer).
"""

import asyncio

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
