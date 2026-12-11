"""The Celery app: queues, reliability settings (CLAUDE.md §19.5, decision
D6, technical-decisions.md R5).

``QUEUE_NAMES`` lists the four domain queues ``agent-architecture.md`` §5
names (documents, ai, discovery, integrations) plus ``default`` for
infra-only tasks that don't belong to a domain yet.
"""

import asyncio
import contextlib
from collections.abc import Coroutine
from typing import Any

from celery import Celery
from celery.signals import worker_process_init
from kombu import Queue

from src.core.config import get_settings
from src.core.logging import get_logger

logger = get_logger(__name__)

QUEUE_NAMES: tuple[str, ...] = ("default", "documents", "ai", "discovery", "integrations")

celery_app = Celery("jobpilot")

_settings = get_settings().celery
celery_app.conf.update(
    broker_url=_settings.broker_url,
    result_backend=_settings.result_backend_url,
    task_acks_late=True,
    worker_prefetch_multiplier=1,
    broker_transport_options={"visibility_timeout": _settings.broker_visibility_timeout_seconds},
    task_time_limit=_settings.task_time_limit_seconds,
    task_soft_time_limit=_settings.task_soft_time_limit_seconds,
    worker_max_memory_per_child=_settings.worker_max_memory_per_child_kb,
    task_default_queue="default",
    task_queues=tuple(Queue(name) for name in QUEUE_NAMES),
    # Celery only registers tasks from modules it has actually imported —
    # starting a worker with `-A src.tasks.celery_app` imports this module
    # alone, not its sibling task modules. Each new task module gets listed
    # here so the worker discovers it at startup.
    include=["src.tasks.sample_tasks"],
)

# One event loop per forked worker child, created in worker_process_init
# (never worker_init, which fires once in the parent before forking and
# so would be invisible to the children — recruitment-service-reference-
# analysis.md §6). Every task in that child reuses it through run_async,
# instead of paying for a new loop — and new DB connections — per task.
_worker_loop: asyncio.AbstractEventLoop | None = None


@worker_process_init.connect
def _init_worker_process(**kwargs: Any) -> None:
    global _worker_loop
    _worker_loop = asyncio.new_event_loop()


def run_async[T](coro: Coroutine[Any, Any, T]) -> T:
    if _worker_loop is None:
        return asyncio.run(coro)

    # A signal-delivered exception (SoftTimeLimitExceeded, most notably)
    # can interrupt run_until_complete while it's blocked waiting for I/O,
    # which unwinds this function without the wrapped task ever finishing.
    # Left alone, that task stays scheduled on _worker_loop and keeps
    # running during some later, unrelated run_async call on the same
    # worker child. The explicit Task + cancel-and-drain below is what
    # stops that: only reached when the task is still pending, so the
    # normal "coroutine raised its own exception" path (task.done() is
    # True either way) is untouched.
    task: asyncio.Task[T] = _worker_loop.create_task(coro)
    try:
        return _worker_loop.run_until_complete(task)
    finally:
        if not task.done():
            task.cancel()
            with contextlib.suppress(Exception, asyncio.CancelledError):
                _worker_loop.run_until_complete(task)
            logger.warning("run_async_task_cancelled", coro=repr(coro))
