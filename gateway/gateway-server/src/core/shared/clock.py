# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Shared clock module for deterministic time control.

Provides a unified time source for both mesh/ (epoch floats) and src/
(UTC datetime objects). In production, delegates to the system clock.
In tests, swap in TestClock via set_clock() for deterministic control.

Usage:
    from clock import now, epoch, sleep

    timestamp = now()      # datetime (UTC) — replaces datetime.now(UTC)
    ts = epoch()           # float (epoch seconds) — replaces time.time()
    await sleep(5.0)       # awaitable — replaces asyncio.sleep()
"""

from __future__ import annotations

import asyncio
import time as _time
from datetime import UTC, datetime, timedelta
from typing import Protocol, runtime_checkable


@runtime_checkable
class Clock(Protocol):
    """Protocol for time sources."""

    def now(self) -> datetime:
        """Current UTC time as timezone-aware datetime."""
        ...

    def epoch(self) -> float:
        """Current time as Unix epoch seconds (float)."""
        ...

    def monotonic(self) -> float:
        """Monotonic time in seconds (arbitrary base; compare differences only)."""
        ...

    async def sleep(self, seconds: float) -> None:
        """Async sleep for the given duration."""
        ...


class SystemClock:
    """Production clock — delegates to stdlib."""

    __slots__ = ()

    def now(self) -> datetime:
        return datetime.now(UTC)

    def epoch(self) -> float:
        return _time.time()

    def monotonic(self) -> float:
        return _time.monotonic()

    async def sleep(self, seconds: float) -> None:
        await asyncio.sleep(seconds)


class TestClock:
    """Controllable clock for testing.

    Args:
        start: Initial epoch time (default: 1_700_000_000).
        auto_advance_sleep: If True, sleep() advances the internal clock
            by the sleep duration. If False (default), sleep() is a no-op
            and the test must call advance() explicitly.
    """

    __slots__ = ("_auto_advance_sleep", "_epoch", "_wall_offset")

    def __init__(
        self,
        start: float = 1_700_000_000.0,
        *,
        auto_advance_sleep: bool = False,
    ):
        self._epoch = start
        self._auto_advance_sleep = auto_advance_sleep
        # What step_wall() has added to the wall clock and not to monotonic time.
        self._wall_offset = 0.0

    def now(self) -> datetime:
        return datetime.fromtimestamp(self._epoch + self._wall_offset, tz=UTC)

    def epoch(self) -> float:
        return self._epoch + self._wall_offset

    def monotonic(self) -> float:
        # Same counter as epoch: advance() moves wall-clock and monotonic
        # time together, so elapsed-time code (duration_since_monotonic)
        # sees the same deterministic timeline as datetime-based code.
        # Consumers only ever compare monotonic differences, so sharing
        # the epoch base is safe. Only step_wall() parts the two.
        return self._epoch

    async def sleep(self, seconds: float) -> None:
        if self._auto_advance_sleep:
            self._epoch += seconds
        # Yield to the event loop so background tasks awaiting sleep()
        # don't dominate the loop. Without this, `while True: await sleep()`
        # in production code becomes a tight CPU spin under TestClock,
        # because an `async def` body with no inner await never yields.
        await asyncio.sleep(0)

    def advance(self, seconds: float) -> None:
        """Advance the clock by the given number of seconds."""
        self._epoch += seconds

    def advance_by(self, delta: timedelta) -> None:
        """Advance the clock by a timedelta."""
        self._epoch += delta.total_seconds()

    def set_time(self, dt: datetime) -> None:
        """Set the clock to a specific datetime."""
        self._epoch = dt.timestamp() - self._wall_offset

    def step_wall(self, seconds: float) -> None:
        """Step the wall clock alone, as NTP correcting a host clock does.

        ``now()`` and ``epoch()`` jump by ``seconds``; ``monotonic()`` does
        not, so no time has passed.
        """
        self._wall_offset += seconds


# ---------------------------------------------------------------------------
# Module-level singleton
# ---------------------------------------------------------------------------

_clock: Clock = SystemClock()


def get_clock() -> Clock:
    """Get the active clock instance."""
    return _clock


def set_clock(clock: Clock) -> None:
    """Replace the active clock (for testing)."""
    global _clock
    _clock = clock


def reset_clock() -> None:
    """Restore the default SystemClock."""
    global _clock
    _clock = SystemClock()


# ---------------------------------------------------------------------------
# Convenience functions — import these in application code
# ---------------------------------------------------------------------------


def now() -> datetime:
    """Current UTC time as timezone-aware datetime."""
    return _clock.now()


def epoch() -> float:
    """Current time as Unix epoch seconds."""
    return _clock.epoch()


async def sleep(seconds: float) -> None:
    """Async sleep (skippable in tests via TestClock)."""
    await _clock.sleep(seconds)


def monotonic() -> float:
    """Monotonic time in seconds (via the active clock; TestClock-controllable)."""
    return _clock.monotonic()


def duration_since_monotonic(t0: float) -> float:
    """Seconds elapsed since a prior monotonic() reading. Always non-negative."""
    delta = _clock.monotonic() - t0
    return max(0.0, delta)
