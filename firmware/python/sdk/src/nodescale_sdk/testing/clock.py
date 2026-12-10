# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""An asyncio event loop on a virtual clock.

The application's tasks run on it as they would on the node, but a wait does not take real
time: when nothing is ready, the clock jumps to the next timer. So an hour of samples runs in a
moment, and every run of a test sees the same times. The clock counts whole nanoseconds, so a
thousand 10 ms steps make exactly 10 s, not a float's approximation of it.
"""

from __future__ import annotations

import asyncio
import selectors


class _Selector(selectors.DefaultSelector):  # type: ignore[misc,valid-type]
    """Never blocks: a timeout moves the loop's clock forward instead."""

    def __init__(self) -> None:
        super().__init__()
        self.loop: VirtualClockLoop | None = None

    def select(self, timeout: float | None = None) -> list[tuple[selectors.SelectorKey, int]]:
        if timeout is None:
            raise RuntimeError("the application waits on nothing that can ever happen")
        if timeout > 0 and self.loop is not None:
            self.loop.advance(timeout)
        return super().select(0)


class VirtualClockLoop(asyncio.SelectorEventLoop):
    """A selector event loop whose ``time()`` is a virtual clock, in seconds from 0."""

    def __init__(self) -> None:
        selector = _Selector()
        super().__init__(selector)
        selector.loop = self
        self._now_ns = 0

    def time(self) -> float:
        return self._now_ns / 1e9

    def advance(self, seconds: float) -> None:
        """Move the clock forward; due timers run at the loop's next turn."""
        if seconds < 0:
            raise ValueError("the clock does not run backwards")
        # To the nanosecond the wait ends at, from the clock's own reading, so a timer set for
        # time() + delay is reached exactly.
        self._now_ns = max(self._now_ns, round((self.time() + seconds) * 1e9))
