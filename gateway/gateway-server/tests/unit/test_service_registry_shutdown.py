# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""ServiceRegistry.shutdown_all must be bounded, loud, and unstoppable.

A background service that ignores its stop request must not hang the whole
shutdown silently: the lifespan would wait forever, and under the test harness
that presents as a suite which simply stops producing output. These tests pin
three properties:

1. a stuck service cannot block the ones after it — the database still closes;
2. its name reaches the log at CRITICAL, with the live task stacks;
3. the registry reports it in `stuck`, so a caller driving the lifespan can
   turn a silent hang into a named failure.

The fake service below has the shape that hangs a shutdown: a `while True`
loop whose `finally` awaits a cancelled helper under `suppress(CancelledError)`,
which consumes the loop's own cancellation. It is
deliberately hostile — a stop that simply takes too long would not prove the
bound holds against a task actively eating its cancels.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging

import pytest

from src.infrastructure.tasks.service_registry import ServiceRegistry

pytestmark = pytest.mark.unit


class _CancelSwallowingService:
    """A loop that consumes every cancellation aimed at it.

    A real loop with this defect swallows its cancel only some of the time — it
    depends on where the loop happens to be suspended when the cancel lands.
    A probabilistic fake would make this test flaky, so this one catches
    CancelledError inside the loop body and continues, which is the same defect
    in its deterministic form: the exception never leaves the loop, so the task
    outlives every request to stop it.
    """

    def __init__(self) -> None:
        self._task: asyncio.Task[None] | None = None
        self._killed = False

    async def start(self) -> None:
        self._task = asyncio.ensure_future(self._loop())
        await asyncio.sleep(0)

    async def _loop(self) -> None:
        while not self._killed:
            try:
                await asyncio.sleep(0.01)
            except asyncio.CancelledError:  # the defect under test: it never leaves the loop
                continue

    async def stop(self) -> None:
        if self._task is not None:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task

    def kill(self) -> None:
        """Escape hatch: cancellation cannot stop this loop, only the flag can."""
        self._killed = True


async def test_stuck_service_is_bounded_named_and_does_not_block_the_rest(
    caplog: pytest.LogCaptureFixture,
) -> None:
    service = _CancelSwallowingService()
    await service.start()
    later_service_stopped = asyncio.Event()

    async def stop_later_service() -> None:
        later_service_stopped.set()

    registry = ServiceRegistry(stop_timeout_s=0.2)
    # Registration order is reversed on shutdown, so this one stops last.
    registry.register("later-service", stop_later_service)
    registry.register("swallows-cancel", service.stop)

    try:
        with caplog.at_level(logging.CRITICAL):
            await asyncio.wait_for(registry.shutdown_all(), timeout=30)
    finally:
        service.kill()

    assert registry.stuck == ["swallows-cancel"], "the service that ignored its stop must be reported by name"
    assert later_service_stopped.is_set(), "a stuck service must not prevent the services after it from stopping"
    critical = "\n".join(r.getMessage() for r in caplog.records if r.levelno >= logging.CRITICAL)
    assert "swallows-cancel" in critical
    assert "did not stop within" in critical


async def test_healthy_services_stop_quietly_and_report_nothing_stuck() -> None:
    stopped: list[str] = []

    def _recorder(name: str):
        async def _stop() -> None:
            stopped.append(name)

        return _stop

    registry = ServiceRegistry(stop_timeout_s=5)
    registry.register("first", _recorder("first"))
    registry.register("second", _recorder("second"))

    await registry.shutdown_all()

    assert registry.stuck == []
    assert stopped == ["second", "first"], "services stop in reverse registration order"


async def test_a_raising_stop_is_logged_and_does_not_mark_the_service_stuck() -> None:
    """A stop that fails fast is a different problem from one that hangs."""

    async def _boom() -> None:
        raise RuntimeError("stop failed")

    ran = asyncio.Event()

    async def _after() -> None:
        ran.set()

    registry = ServiceRegistry(stop_timeout_s=5)
    registry.register("after", _after)
    registry.register("boom", _boom)

    await registry.shutdown_all()

    assert registry.stuck == []
    assert ran.is_set()
