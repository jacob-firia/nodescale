# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""MicroPython's ``time``, on this core's clocks.

Built from ``firmware/micropython/extmod/modtime.c`` with the port's
``firmware/node/mp/modtime_port.c`` and ``mphalport.c``.

Two clocks:

- **Since boot**, for intervals: ``ticks_ms()``, ``ticks_us()``,
  ``ticks_cpu()``, with ``ticks_diff()`` and ``ticks_add()``. Also
  ``nodescale.sys.uptime_ms()``, as a growing integer.
- **The gateway's clock**, UTC since 1970, synced from its advertisements
  (``nodescale.sys.utc()`` has the rules): ``time()``, ``time_ns()``,
  ``gmtime()``, ``localtime()``, ``mktime()``. Until it is synced it counts
  from boot, so a value under 1,000,000,000 means the clock is not set;
  ``nodescale.sys.utc()`` (``None`` when not set) is the direct test.

The node has no clock of its own across a reboot: after one, the time is
unknown until advertisements have synced it again. ``API_VERSION`` 4 for the gateway's
clock.
"""

from typing import Any

def time() -> int:
    """Seconds since 1970 UTC on the gateway's clock (since boot until it is set)."""

def time_ns() -> int:
    """:func:`time` in nanoseconds, at millisecond resolution."""

def gmtime(secs: int | None = None, /) -> tuple[int, int, int, int, int, int, int, int]:
    """``(year, month, mday, hour, minute, second, weekday, yearday)`` for ``secs``, or now, in UTC."""

def localtime(secs: int | None = None, /) -> tuple[int, int, int, int, int, int, int, int]:
    """As :func:`gmtime`: local time is UTC on the node."""

def mktime(t: tuple[Any, ...], /) -> int:
    """The inverse of :func:`localtime`: seconds since 1970."""

def sleep(seconds: float, /) -> None:
    """Wait; the VM keeps its heartbeat and runs scheduled callbacks meanwhile."""

def sleep_ms(ms: int, /) -> None:
    """Wait ``ms`` milliseconds; callbacks run meanwhile."""

def sleep_us(us: int, /) -> None:
    """Wait ``us`` microseconds, busy-waiting: nothing else runs in the VM meanwhile."""

def ticks_ms() -> int:
    """Milliseconds since boot, wrapping; for intervals with :func:`ticks_diff`."""

def ticks_us() -> int:
    """Microseconds since boot from a 1 MHz hardware timer, wrapping."""

def ticks_cpu() -> int:
    """The same 1 MHz timer as :func:`ticks_us`."""

def ticks_add(ticks: int, delta: int, /) -> int:
    """``ticks`` moved by ``delta``, wrapping as the tick counters do."""

def ticks_diff(ticks1: int, ticks2: int, /) -> int:
    """The signed interval ``ticks1 - ticks2``, allowing for wrap."""
