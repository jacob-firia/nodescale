# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The board's LED.

Native, in ``firmware/node/mp/modnodescale.c``. The board has one LED,
which the core blinks as its heartbeat and its network state. An application
may show its own state on it; every state blinks, so the LED still shows the
core is alive.

A soft restart, and the network's next change of state, put the network's
indication back.
"""

OK: int
"""The plain heartbeat: 100 ms on, 900 ms off."""

JOINING: int
"""500 ms on, 500 ms off."""

FAULT: int
"""100 ms on, 100 ms off."""

IDENTIFY: int
"""250 ms on, 250 ms off."""

CUSTOM: int
"""The timing :func:`pattern` set; 500 ms on, 500 ms off until then."""

def indicate(state: int) -> None:
    """Show ``state`` on the LED.

    :param state: :data:`OK`, :data:`JOINING`, :data:`FAULT`, :data:`IDENTIFY`
        or :data:`CUSTOM`.
    :raises ValueError: for another value.
    """

def pattern(ms_on: int, ms_off: int) -> None:
    """Set :data:`CUSTOM`'s timing.

    Takes effect at the next ``indicate(CUSTOM)``.

    :param ms_on: milliseconds on, 50 to 10000.
    :param ms_off: milliseconds off, 50 to 10000.
    :raises ValueError: when either is outside 50 to 10000 ms.
    """
