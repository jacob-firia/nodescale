# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""How long the event loop went without running while a test ran something on it.

The gateway serves every request, poll and timer from one event loop, so slow work (a lock
wait, a password hash, an fsync, a large read or write) belongs in a worker thread. A test
proves an operation keeps the loop free by making its slow part slower on purpose and timing
the loop meanwhile:

- ``Slowed(fn)`` is *fn* that first sleeps ``SLOW_S``, blocking whichever thread calls it, and
  records whether that thread was running the event loop;
- ``watch_loop()`` runs a ticker beside the operation and keeps the longest gap between its
  ticks, beyond the tick itself, in ``max_stall``.

Work done on the loop stalls it for the whole sleep; work handed to a thread does not. The
limit sits well under the sleep and well over a busy test machine's scheduling noise.
"""

from __future__ import annotations

import asyncio
import contextlib
import time
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Generic, TypeVar

if TYPE_CHECKING:
    from collections.abc import AsyncIterator, Callable

T = TypeVar("T")

#: How long each slowed call blocks its thread.
SLOW_S = 0.6
#: The longest the loop may go without running for an operation to count as keeping it free.
STALL_LIMIT_S = 0.3
_TICK_S = 0.005


@dataclass
class LoopWatch:
    """The longest the loop went without running, in seconds, beyond one tick."""

    max_stall: float = 0.0
    _last: float = field(default=0.0, repr=False)

    def _tick(self, at: float) -> None:
        self.max_stall = max(self.max_stall, at - self._last - _TICK_S)
        self._last = at


@contextlib.asynccontextmanager
async def watch_loop() -> AsyncIterator[LoopWatch]:
    """Time the running loop while the body runs; the stall since the last tick counts too."""
    loop = asyncio.get_running_loop()
    watch = LoopWatch(_last=loop.time())

    async def ticker() -> None:
        while True:
            await asyncio.sleep(_TICK_S)
            watch._tick(loop.time())

    task = asyncio.create_task(ticker())
    try:
        yield watch
    finally:
        # A body that blocked the loop to its very end leaves the ticker no turn to see it.
        watch._tick(max(loop.time(), watch._last + _TICK_S))
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task


def _on_loop() -> bool:
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return False
    return True


class Slowed(Generic[T]):
    """*fn*, but each call first blocks its thread for ``SLOW_S``; ``on_loop`` says, per call, if it ran on the loop."""

    def __init__(self, fn: Callable[..., T]) -> None:
        self._fn = fn
        self.on_loop: list[bool] = []

    def __call__(self, *args: Any, **kwargs: Any) -> T:
        self.on_loop.append(_on_loop())
        time.sleep(SLOW_S)
        return self._fn(*args, **kwargs)
