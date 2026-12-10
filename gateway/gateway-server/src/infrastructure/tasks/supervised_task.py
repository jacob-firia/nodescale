# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Supervised asyncio task creation with error recording.

Wraps asyncio.create_task() to automatically record unhandled exceptions
from background tasks to the centralized ErrorStore.
"""

import asyncio
import logging
from collections.abc import Awaitable
from typing import Any

from src.core.observability.severity import Severity
from src.infrastructure.errors.error_store import get_error_store

log = logging.getLogger(__name__)

# Strong references prevent tasks from being garbage collected before completion
_background_tasks: set[asyncio.Task[Any]] = set()


def create_supervised_task(
    coro: Awaitable[Any],
    *,
    component: str,
    name: str | None = None,
) -> asyncio.Task[Any]:
    """Create an asyncio task with automatic error recording on failure.

    The task is held in a strong reference set until completion. If the task
    raises an unhandled exception, it is logged and recorded to the ErrorStore.

    Accepts ``Awaitable[Any]`` (rather than the narrower ``Coroutine``) so this
    function can satisfy the ``TaskSpawnerPort`` protocol via
    ``SupervisedTaskSpawner``. Runtime callers always pass coroutines.
    """
    task: asyncio.Task[Any] = asyncio.create_task(coro, name=name)  # type: ignore[arg-type]
    _background_tasks.add(task)
    task.add_done_callback(lambda t: _on_task_done(t, component))
    return task


class SupervisedTaskSpawner:
    """TaskSpawnerPort adapter backed by create_supervised_task.

    Wraps the free function so a core service receives it as a
    TaskSpawnerPort constructor argument rather than importing the function.
    """

    def __init__(self, component: str) -> None:
        self._component = component

    def spawn(self, coro: Awaitable[Any], *, name: str) -> asyncio.Task[Any]:
        return create_supervised_task(coro, component=self._component, name=name)


def _on_task_done(task: asyncio.Task[Any], component: str) -> None:
    """Done callback: record exceptions and release the strong reference."""
    _background_tasks.discard(task)

    if task.cancelled():
        return

    exc = task.exception()
    if exc is None:
        return

    task_name = task.get_name()
    log.error("Background task %r (%s) failed: %s", task_name, component, exc)

    store = get_error_store()
    if store is not None:
        store.record_exception(
            exc,
            component=component,
            severity=Severity.HIGH,
            error_code="task_failure",
            context={"task_name": task_name},
        )
