# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The application's lifecycle, clock and identity.

Native, in ``firmware/node/mp/modnodescale.c``. Not MicroPython's own
``sys``, which an application also has.
"""

from typing import NoReturn

DEBUG: int
"""The core's DEBUG log level (``4`` on the device: the SDK numbers levels downward)."""

INFO: int
"""The core's INFO log level (``3`` on the device)."""

WARNING: int
"""The core's WARNING log level (``2`` on the device)."""

ERROR: int
"""The core's ERROR log level (``1`` on the device)."""

CRITICAL: int
"""The core's CRITICAL log level (``0`` on the device)."""

def ready() -> None:
    """Say the application is up.

    After an install it starts the trial's quiet window: the new application
    passes, and its directory becomes the active one, once it has run the
    bundle's trial seconds again after this call with no failure. Only the
    first call in a VM start does anything; at a start that is not a trial it
    costs nothing.
    """

def uptime_ms() -> int:
    """Milliseconds since the chip booted (not since the VM started), as a growing integer.

    A small int for the first 2**30 ms (12.4 days), a long int after, which
    each call allocates on the heap: a loop that runs all the time times its
    intervals with ``time.ticks_ms()`` and ``time.ticks_diff()`` instead.
    """

def utc() -> int | None:
    """The gateway's clock, in milliseconds since 1970 UTC.

    Taken from the gateway's advertisements, which carry its clock, and
    filtered: ``None`` until three consistent ones have synced it (about
    30 s after the first). Once synced, an advertisement more than 0.5 s off
    is ignored, and the clock follows a jump of the gateway's own (more than
    5 s) only once three advertisements in a row agree on it, so a schedule or a startup gate that waits for a time
    never runs on one advertisement that sat in a queue. ``None`` is the
    direct test of whether the clock is set (``time.time()`` reads the same
    clock in seconds). ``API_VERSION`` 4.

    A long int, which each call allocates: a loop that runs all the time reads
    ``utc_s()``.
    """

def utc_s() -> int | None:
    """The same clock as ``utc()``, in whole seconds since 2026-01-01 00:00
    UTC (Unix time 1767225600): a small int until 2060, so reading it
    allocates nothing; a long int after (never a wrap). ``None`` until
    synced, as ``utc()``. ``API_VERSION`` 16.
    """

def reset_cause() -> str:
    """Why the chip last reset, as the core names it.

    For example ``SYSREQ (fault: BusFault PRECISERR@0xf0000000 in VM at
    0x20025c88)``. Use this, not ``machine.reset_cause()``, which this core
    does not have.
    """

def versions() -> dict[str, str]:
    """The core's and MicroPython's versions.

    ``{"core": "NodeScale core <commit>, built <date> <time>", "micropython":
    "MicroPython v1.29.0 on <date>"}``.
    """

def unique_id() -> bytes:
    """The main SoC's factory EUI-64: 8 bytes, most significant byte first.

    On Wi-SUN it is also the node's identity to the gateway; on Thread the
    identity is the coprocessor's. Use this, not ``machine.unique_id()``, which this
    core does not have. ``API_VERSION`` 3.
    """

def restart_app() -> NoReturn:
    """Soft-restart the application, now.

    The VM unwinds whatever it is doing and starts ``boot.py`` and ``main.py``
    again. Everything the application set up is released (see :mod:`nodescale`).
    ``sys.exit()`` and ``machine.soft_reset()`` do the same once ``main.py``
    lets their ``SystemExit`` out; this call does it from anywhere, a callback
    included. None of them counts as a failure.
    """

def log(level: int, fmt: str, *args: object) -> None:
    """Write ``py: `` and ``fmt % args`` to the core's log at ``level``.

    With no ``args`` the line is ``fmt`` as it is, so a ``%`` in it needs no
    escaping. ``level`` is one of :data:`DEBUG`, :data:`INFO`,
    :data:`WARNING`, :data:`ERROR`, :data:`CRITICAL`. The core is built to
    print INFO and above, so a :data:`DEBUG` line is dropped. The line goes to
    the USB console, as ``print()`` does, with the level's prefix (``[I]`` and
    so on).

    At :data:`WARNING` and above the line is also a record in the node's
    tokenized log, which the gateway reads: the hash of ``fmt`` and the
    arguments, not the text. The gateway learns ``fmt`` from the bundle, so
    pass a literal format and the values as ``args``; an f-string is a new
    format at every call, which the gateway cannot name. ``bundle.py`` warns
    at a call whose format is not a literal, and applications can be held to
    it by a test. A string argument keeps its first 32 bytes.

    On a core whose ``API_VERSION`` is 4 or below every call raises
    ``ValueError``; an application that logs declares ``api`` 5, and one that
    passes ``args`` declares 11.

    :raises TypeError: if ``args`` do not fit ``fmt``, as ``fmt % args``.
    :raises ValueError: if ``level`` is not one of the five.
    """
