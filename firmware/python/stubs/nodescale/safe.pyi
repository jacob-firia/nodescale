# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Outputs the core keeps safe, and keepalives it times (``API_VERSION`` 10).

Native, in ``firmware/node/mp/modnodescale_safe.c`` over the core's
``safe_out.c`` (``TheoryOfOps.md`` 5.12). An output that must not stay
energised when the application is gone (a load's enable, say) is declared
here, and from then on only the core drives its pin:

- **A safe state the core applies itself:** at boot, from the declaration it
  keeps in NV, before any task runs; at every soft restart (after
  ``sys.atexit``'s handler); when the supervisor interrupts a hung VM; before
  every reset it makes on purpose (a reboot, an OTA commit, the rejoin
  escalation, ``VM stuck``), then waiting :func:`settle_ms` for a mechanism to
  come to rest; and at a processor fault, the pin alone. The safe state is
  the pin at its safe level and up to two bus frames (:class:`SPIFrame`,
  :class:`I2CFrame`) that complete it behind an expander: a disable
  bit in an expander's output register, say.
- **A lease:** :meth:`Output.drive` energises it only until ``lease_ms`` from
  now, so a VM that stalls mid-operation stops it within the lease, not at the
  supervisor's 30 s.
- **Pulses and ramps timed by the core:** :meth:`Output.pulse` for an on-time
  of an exact length, :meth:`Output.ramp` for a soft start or stop
  stepped every 10 ms.

Python cannot drive a declared pin any other way: every ``machine`` class
refuses it (``ValueError``), a ``Pin`` made before the declaration included,
and so does a bus whose fixed pins include it. A pin a live ``machine``
object (a ``PWM``, a bus, ``UART``'s ``de``, a ``Counter``) or a capture uses
cannot be declared until that object's ``deinit()``. Once the core begins a
reset (it parks the outputs, then waits for their frames and the settle time,
with the application still running), every call that would energise an output
or kick a keepalive raises ``OSError(EBUSY)``: the outputs stay safe through
the reset. From reset until the core's boot code runs (well
under a second) the pin is the chip's, disabled: a board whose output would
float energised needs a pull to its safe level.

The core's frames share the mikroBUS buses with the application's own
``machine.SPI`` and ``machine.I2C``. A frame waits until the VM is between
transfers and every chip select the core knows of is high: its frames' own,
and those named by :func:`chip_selects`. So name every other chip select on
the bus, and keep a transfer on it shorter than the waits allow (a keepalive's
period, a safe frame's 10 ms). A safe-state frame still waiting after 10 ms
for a chip select raises it, ending the application's transaction, and goes.
The core sends its frames MSB first in its own SPI mode and restores the
application's at once.

The tick that times all of this is a 1 ms hardware timer (TIMER2), and PWM is
TIMER3, shared by every PWM output at one frequency; ``machine.PWM`` keeps
TIMER1.
"""

from typing import Sequence

class SPIFrame:
    """Bytes the core sends on the mikroBUS SPI: ``SPIFrame(cs, data, *, baudrate=1000000, polarity=0, phase=0)``.

    :param cs: the device's chip select, a :class:`machine.Pin` or
        :mod:`board` name, driven low around the frame.
    :param data: 1 to 8 bytes.
    :param baudrate: the clock, Hz.
    :param polarity: the clock's idle level, 0 or 1.
    :param phase: 0 to sample on the first edge, 1 on the second.
    :raises ValueError: for no data or more than 8 bytes.
    """

    def __init__(
        self, cs: object, data: bytes, *, baudrate: int = 1000000, polarity: int = 0, phase: int = 0
    ) -> None: ...

class I2CFrame:
    """Bytes the core writes on the mikroBUS I2C: ``I2CFrame(addr, data, *, freq=100000)``.

    Written in one transaction, bounded at 3 ms; a frame the device does not
    acknowledge is tried three times and counted in
    :meth:`Output.stats` ``frames_failed``.

    :param addr: the device's 7-bit address.
    :param data: 1 to 8 bytes: a register and its value, typically.
    :param freq: the bus clock when the application has no ``machine.I2C``;
        with one, the core writes at its frequency.
    :raises ValueError: for an address over 7 bits, no data or more than 8
        bytes.
    """

    def __init__(self, addr: int, data: bytes, *, freq: int = 100000) -> None: ...

class Output:
    """A safe output: ``Output(pin, *, safe=0, freq=0, frames=())``.

    Declares the output and puts it in its safe state. The declaration is the
    core's, kept in NV and applied at every boot; this object is a handle to
    it, released at a soft restart like any other. Constructing it again with
    the same arguments (the next start) writes nothing to NV; with different
    ones it replaces the declaration on that pin. :meth:`forget` drops it.

    Four outputs at most, three of them PWM.

    :param pin: an application pin, a :class:`machine.Pin` or :mod:`board`
        name; from now on only the core drives it.
    :param safe: its safe level, 0 or 1.
    :param freq: 0 for an output that is on or off; else the PWM frequency
        in Hz, the same for every PWM output (20000, say, for a
        drive above the audible range). Energised, a PWM output spends its
        duty away from the safe level.
    :param frames: up to two :class:`SPIFrame` or :class:`I2CFrame` the core
        sends, in order, every time it makes the output safe.
    :raises ValueError: for a pin a live ``machine`` object or a keepalive
        uses, a pin of the bus its frames go on, a chip select that is
        another output's pin (or the reverse), a second PWM frequency, or
        one TIMER3 cannot make.
    :raises OSError: when four outputs (or three PWM ones) are declared.
    """

    def __init__(self, pin: object, *, safe: int = 0, freq: int = 0, frames: Sequence[SPIFrame | I2CFrame] = ()) -> None: ...
    def drive(self, value: int, lease_ms: int, /) -> None:
        """Energise it until ``lease_ms`` from now, unless driven again first.

        ``value`` is the duty, 0 to 65535 (clamped); a level output takes
        anything above 0 as on. 0 makes it safe now. Call it again before
        the lease runs out to keep it energised: a lease that runs out makes
        the output safe, its frames sent, counted in :meth:`stats`
        ``expired`` and logged. Energising cancels a safe-state frame still
        waiting for the bus.

        :param lease_ms: 1 to 60000.
        :raises ValueError: for a lease out of range.
        :raises OSError: ``EBUSY`` once a reset is under way (as do
            :meth:`pulse` and :meth:`ramp`).
        """
    def pulse(self, ms: int, value: int = 65535, /) -> None:
        """Energise it at ``value`` for exactly ``ms`` (1 to 60000), then make it safe.

        Timed by the core's 1 ms tick, so within a millisecond however busy
        the VM is.
        """
    def ramp(self, to: int, over_ms: int, lease_ms: int, /) -> None:
        """Move a PWM output's duty from where it is to ``to`` over ``over_ms``, a step every 10 ms.

        Energised for ``lease_ms`` from now (at least ``over_ms``): once the
        ramp has arrived it holds ``to`` for what is left of the lease. A
        ramp to 0 makes the output safe when it gets there, its frames sent.

        :raises ValueError: for a level output, or a lease shorter than the
            ramp.
        """
    def safe(self) -> None:
        """Make it safe now: the safe level, then its frames."""
    def value(self) -> int:
        """The duty it is energised at: 0 when safe, 65535 for a level output that is on."""
    def stats(self) -> dict:
        """``state`` (``"safe"``, ``"on"``, ``"pulse"``, ``"ramp"``), ``left_ms`` (of the lease or pulse),
        and since boot ``expired`` (leases that ran out), ``frames_sent``, ``frames_failed``, and
        ``frames_pending`` (one waits for the bus)."""
    def forget(self) -> None:
        """Make it safe, send its frames (waiting up to 200 ms for the bus), and drop the declaration,
        here and in NV; the pin goes back to disabled.

        The object raises ``OSError(EPERM)`` after, as it does after
        ``safe clear`` at the console.
        """

class Keepalive:
    """An external watchdog's kick, timed by the core: ``Keepalive(period_ms, *, pin=None, frames=(), lease_ms=1000)``.

    Every ``period_ms`` the core toggles ``pin``, or sends the next of
    ``frames`` (one :class:`SPIFrame`, or two it alternates), from its tick,
    so a 30 ms watchdog is kicked on time whatever the VM is doing. It kicks
    only while the application renews it: a keepalive not renewed within
    ``lease_ms`` stops (logged), and the device it feeds drops to its own
    safe state, as it would if the application were gone. It stops at a
    soft restart, when the supervisor interrupts a hung VM, and before a
    reset. Two keepalives at most.

    A kick that finds the bus busy goes at the next tick and counts as
    ``late``; a whole period with none counts as ``missed``.

    :param period_ms: 2 to 10000.
    :param pin: an application pin to toggle; the core holds it while the
        keepalive runs.
    :param frames: SPI frames instead of a pin, for a device whose watchdog
        is a bit toggled in a register written over SPI.
    :param lease_ms: at least ``period_ms``, at most 60000.
    :raises ValueError: for neither or both of ``pin`` and ``frames``, or a
        period or lease out of range.
    :raises OSError: when two keepalives run already; ``EBUSY`` once a
        reset is under way.
    """

    def __init__(
        self, period_ms: int, *, pin: object = None, frames: Sequence[SPIFrame] = (), lease_ms: int = 1000
    ) -> None: ...
    def renew(self) -> None:
        """Keep it kicking for another ``lease_ms``; after a lapse, it kicks again at once."""
    def frames(self, *frames: SPIFrame) -> None:
        """Send these from the next kick on: a register image that changed, such as the enabled
        channels a device's watchdog frame carries. The alternation carries on where it was."""
    def reply(self) -> bytes:
        """What the device clocked back during the last frame sent (its status, typically)."""
    def stats(self) -> dict:
        """``active`` (kicking: renewed within the lease), and since it started ``sent``, ``late``
        and ``missed``."""
    def stop(self) -> None:
        """Stop kicking and release its pin; the object raises ``OSError(EPERM)`` after."""

def settle_ms(ms: int = ..., /) -> int:
    """The time the core waits, after making every output safe, before a reset it makes on purpose.

    ``settle_ms(ms)`` sets it, 0 to 5000, kept in NV with the declarations so a
    reboot from the console waits as long while the VM is gone. Returns it.
    For a load that takes time to stop: a reboot waits this long for it to
    come to rest. 0 by default.
    """

def chip_selects(*pins: object) -> None:
    """Name the other chip selects on the SPI bus, for devices the core sends nothing to.

    The core's frames wait while any of these, or its frames' own, is driven
    low: so it never clocks into a device the application has selected.
    Replaces the previous call's; a soft restart clears it.
    """

def forget(pin: object, /) -> None:
    """Make the safe output on ``pin`` safe and drop its declaration (as :meth:`Output.forget`)."""
