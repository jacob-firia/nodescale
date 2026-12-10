# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The started services: what shutdown stops, and what startup reports.

The lifespan registers each service it starts with its stop function, marks
the ones that failed or were skipped, and on shutdown stops them all in
reverse order, each under a bound, so one that ignores its stop request
cannot hang the rest. ``GET /api/health`` reads the failed ones.
"""

from __future__ import annotations

import asyncio
import io
import logging
from contextlib import suppress
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

__all__ = ["DEFAULT_SERVICE_STOP_TIMEOUT_S", "ServiceRegistry"]

log = logging.getLogger(__name__)

# How long a single service gets to stop before shutdown declares it stuck.
DEFAULT_SERVICE_STOP_TIMEOUT_S = 5.0
# After the budget is blown: how many cancels to send, and how long to wait
# between them. A task that suppresses CancelledError eats one request per
# cancel, so a lone retry proves nothing.
_STOP_CANCEL_ATTEMPTS = 50
_STOP_CANCEL_TICK_S = 0.05
# Cap the CRITICAL log so a stuck shutdown produces a readable message.
_STUCK_STACK_TASK_LIMIT = 10
_STUCK_STACK_FRAME_LIMIT = 12


def _format_task_stacks(stop_task: asyncio.Task[None], before: set[asyncio.Task[Any]]) -> str:
    """Render the stop task's stack plus any task it spawned that is still alive.

    This is the payload of the CRITICAL log when a service overruns its stop
    budget: without it the reader sees a name and has to guess. `before` is the
    task set captured just before stop_fn ran, so the diff isolates what the
    stop attempt itself left behind.
    """
    interesting: list[asyncio.Task[Any]] = [stop_task]
    interesting += [t for t in asyncio.all_tasks() if t not in before and t is not stop_task and not t.done()]

    chunks: list[str] = []
    for t in interesting[:_STUCK_STACK_TASK_LIMIT]:
        buf = io.StringIO()
        buf.write(f"--- task {t.get_name()} (done={t.done()}) ---\n")
        with suppress(Exception):
            t.print_stack(limit=_STUCK_STACK_FRAME_LIMIT, file=buf)
        chunks.append(buf.getvalue())
    if len(interesting) > _STUCK_STACK_TASK_LIMIT:
        chunks.append(f"... and {len(interesting) - _STUCK_STACK_TASK_LIMIT} more live task(s)\n")
    return "".join(chunks)


class ServiceRegistry:
    """Tracks started services for clean shutdown and startup reporting."""

    def __init__(self, *, stop_timeout_s: float = DEFAULT_SERVICE_STOP_TIMEOUT_S) -> None:
        self._services: list[tuple[str, Callable[[], Awaitable[None]]]] = []
        self._started: list[str] = []
        self._failed: list[str] = []
        self._skipped: list[str] = []
        self._failure_reasons: dict[str, str] = {}
        self._stop_timeout_s = stop_timeout_s
        self._stuck: list[str] = []

    def register(self, name: str, stop: Callable[[], Awaitable[None]]) -> None:
        self._services.append((name, stop))
        self._started.append(name)

    def mark_failed(self, name: str, reason: str = "") -> None:
        self._failed.append(name)
        self._failure_reasons[name] = reason

    def mark_skipped(self, name: str) -> None:
        self._skipped.append(name)

    @property
    def started(self) -> list[str]:
        return list(self._started)

    @property
    def failed(self) -> list[str]:
        return list(self._failed)

    @property
    def failure_reasons(self) -> dict[str, str]:
        return dict(self._failure_reasons)

    @property
    def skipped(self) -> list[str]:
        return list(self._skipped)

    @property
    def stuck(self) -> list[str]:
        """Services that did not stop within their budget during shutdown_all.

        Empty on a healthy shutdown. A non-empty list after the lifespan has
        closed means the process is holding live tasks it was asked to stop;
        tests treat that as a failure, production has already logged CRITICAL
        and carried on.
        """
        return list(self._stuck)

    async def shutdown_all(self) -> None:
        """Stop every service in reverse registration order, each under a bound.

        A service that ignores its stop request must not be able to hang the
        whole shutdown. Each stop_fn gets `stop_timeout_s`; if it overruns we
        log CRITICAL with the service name and the stacks of the tasks still
        alive, try a bounded sequence of cancels, record the name in `stuck`,
        and move on to the next service so the database and mesh still get
        closed.

        The bound is `asyncio.wait(timeout=...)` and not `asyncio.wait_for`
        on purpose: on timeout `wait_for` cancels the inner task and then
        awaits it, so a task that swallows its CancelledError deadlocks the
        bound itself. `asyncio.wait` never cancels — it returns (done, pending)
        and leaves the decision here.
        """
        for name, stop_fn in reversed(self._services):
            try:
                await self._stop_one(name, stop_fn)
            except Exception:
                log.exception("Error stopping %s", name)

    async def _stop_one(self, name: str, stop_fn: Callable[[], Awaitable[None]]) -> None:
        before = asyncio.all_tasks()
        task = asyncio.ensure_future(stop_fn())
        _, pending = await asyncio.wait({task}, timeout=self._stop_timeout_s)
        if not pending:
            task.result()  # re-raise whatever the stop function raised
            log.info("Stopped %s", name)
            return

        log.critical(
            "Service %s did not stop within %.1fs — shutdown is blocked on it.\n%s",
            name,
            self._stop_timeout_s,
            _format_task_stacks(task, before),
        )
        # Each cancel a task swallows consumes one cancellation request, so a
        # single retry is not enough to be conclusive. Try a bounded sequence.
        for _ in range(_STOP_CANCEL_ATTEMPTS):
            if task.done():
                break
            task.cancel()
            await asyncio.wait({task}, timeout=_STOP_CANCEL_TICK_S)

        self._stuck.append(name)
        if task.done():
            log.warning("Service %s stopped only after being force-cancelled", name)
        else:
            log.critical("Service %s ignored %d cancels; abandoning it", name, _STOP_CANCEL_ATTEMPTS)
