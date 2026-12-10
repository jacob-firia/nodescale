# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The 1-Wire bus's bit timing, in C.

Stock MicroPython (``firmware/micropython/extmod/modonewire.c``), present from
``API_VERSION`` 4. It is the C half of micropython-lib's ``onewire.py`` and
``ds18x20.py``, which an application carries in its bundle; an application
calls those rather than this module.

Set the pin up first: ``machine.Pin(pin, machine.Pin.OPEN_DRAIN,
machine.Pin.PULL_UP)``. The bit slots mask interrupts for up to 70 us, and
each call runs in the VM to its end.

Every ``pin`` is a ``machine.Pin`` or a :mod:`board` pin name.
"""

from typing import Any

def reset(pin: Any, /) -> bool:
    """Send a reset pulse; whether a device answered with a presence pulse."""

def readbit(pin: Any, /) -> int:
    """Read one bit: 0 or 1."""

def readbyte(pin: Any, /) -> int:
    """Read one byte, least significant bit first."""

def writebit(pin: Any, value: int, /) -> None:
    """Write one bit."""

def writebyte(pin: Any, value: int, /) -> None:
    """Write one byte, least significant bit first."""

def crc8(data: bytes, /) -> int:
    """The Dallas/Maxim CRC-8 of ``data``."""
