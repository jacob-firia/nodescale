# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""MicroPython's ``machine``, as this core provides it.

Stock MicroPython classes, built from ``firmware/micropython/extmod/`` with
the port's parts in ``firmware/node/mp/`` (``machine_*.c``,
``modmachine_port.c``; configuration in ``mpconfigport.h``;
``TheoryOfOps.md`` 5.10). Each is restricted to the mikroBUS socket's
twelve pins, which :mod:`board` names, with one fixed instance where the
hardware has one.

A pin stays disabled until the application uses it. Everything an
application constructs is released at a soft restart: controllers reset,
pins back to disabled, interrupts off. An ``I2C``, ``SPI``, ``UART`` or
``PWM`` or ``Counter`` object used after that (or after its ``deinit()``) raises
``OSError(EPERM)``. A ``Pin`` raises nothing but is back to disabled until
its ``init()``; an ``ADC`` takes its pin and the converter back at its next
read. Nothing stops a ``Pin`` on a pin a bus holds: that is the
application's choice.

**Present:** :class:`Pin`, :class:`I2C`, :class:`SoftI2C`, :class:`SPI`,
:class:`UART`, :class:`ADC`, :class:`PWM`, :class:`Counter`,
:func:`time_pulse_us`, :func:`idle`, :func:`soft_reset`.

**Absent:** ``Timer``, ``WDT``, ``RTC``, ``reset()``, ``reset_cause()``,
``bootloader()``, ``freq()``, ``unique_id()``, ``lightsleep()``,
``deepsleep()``, ``mem8``, ``mem16``, ``mem32``, ``SoftSPI``, ``Signal``, ``Encoder``,
``disable_irq()``, ``enable_irq()``. The core owns the chip: use
``nodescale.sys.reset_cause()`` and ``nodescale.sys.unique_id()`` instead.
"""

from typing import Any, Callable, NoReturn, Sequence, overload

def idle() -> None:
    """Let the VM task sleep until something wakes it (an interrupt, a callback to run), 1 ms at most."""

def soft_reset() -> NoReturn:
    """Raise ``SystemExit``, as ``sys.exit()`` does.

    Out of ``main.py`` (or typed at the REPL) it soft-restarts the VM, as on
    MicroPython's other ports: ``boot.py`` and ``main.py`` run again, and it is
    not counted as a failure. Caught on the way out, it restarts nothing;
    ``nodescale.sys.restart_app()`` restarts from anywhere.
    """

def time_pulse_us(pin: "Pin | str", pulse_level: int, timeout_us: int = 1000000, /) -> int:
    """Time a pulse on ``pin``, in microseconds, on a 1 MHz hardware timer.

    Waits for the pin to reach ``pulse_level`` (0 or 1), then times how long it
    stays there. The wait is a busy loop in the VM: it blocks the VM for up
    to ``timeout_us`` at each of the two edges.

    :param pin: a :class:`Pin`, or a :mod:`board` pin name.
    :returns: the pulse's length; ``-2`` when the pulse did not start within
        ``timeout_us``, ``-1`` when it did not end within it.
    """

class Pin:
    """One of the twelve application pins.

    ``Pin(id, mode=-1, pull=None, *, value=None)``. ``Pin(id)`` alone returns
    the pin as it is. With ``pull`` or ``value`` but no ``mode``, the pin keeps
    its mode (an input if it had none).

    An output has no pull; an open-drain pin pulls up or not at all. An output
    reads back what it drives; any other mode reads the pad.

    A ``Pin`` object is callable: ``pin()`` reads it and ``pin(v)`` writes it,
    as :meth:`value` does.

    :param id: a :mod:`board` name, such as ``board.MB1_INT`` (``"PC06"``), or
        a ``Pin``.
    :raises ValueError: for a pin that is not an application pin, or a bad
        mode, pull or combination.
    :raises TypeError: for an ``id`` that is neither a string nor a ``Pin``.
    """

    IN: int
    """Mode: input."""
    OUT: int
    """Mode: push-pull output."""
    OPEN_DRAIN: int
    """Mode: open drain (wired AND)."""
    PULL_UP: int
    """Pull: up."""
    PULL_DOWN: int
    """Pull: down (inputs only)."""
    IRQ_RISING: int
    """Trigger: rising edge."""
    IRQ_FALLING: int
    """Trigger: falling edge."""

    def __init__(self, id: "Pin | str", mode: int = -1, pull: int | None = None, *, value: Any = None) -> None: ...
    def init(self, mode: int = -1, pull: int | None = None, *, value: Any = None) -> None:
        """Reconfigure the pin, with the constructor's arguments."""
    @overload
    def value(self) -> int: ...
    @overload
    def value(self, x: Any, /) -> None:
        """``value()`` reads the pin, 0 or 1; ``value(x)`` drives it to ``x``'s truth."""
    @overload
    def __call__(self) -> int: ...
    @overload
    def __call__(self, x: Any, /) -> None:
        """As :meth:`value`: ``pin()`` reads, ``pin(x)`` writes."""
    def on(self) -> None:
        """Drive high."""
    def off(self) -> None:
        """Drive low."""
    def high(self) -> None:
        """Drive high (as :meth:`on`)."""
    def low(self) -> None:
        """Drive low (as :meth:`off`)."""
    def toggle(self) -> None:
        """Invert the output."""
    def irq(
        self,
        handler: Callable[["Pin"], Any] | None = None,
        trigger: int = 3,
        hard: bool = False,
    ) -> None:
        """Call ``handler(pin)`` on an edge, or stop (``handler=None``).

        The handler runs in the VM soon after the edge, never in the
        interrupt. Edges that come while the VM is busy coalesce into one
        call. A pin with no mode becomes an input. Returns ``None`` (stock
        MicroPython returns an irq object).

        At most four pins may have an interrupt among PB00 to PB03, PC00 and
        PC01, and four among PC05 to PC10.

        :param trigger: ``Pin.IRQ_RISING``, ``Pin.IRQ_FALLING``, or both OR-ed
            (the default).
        :param hard: must be false: handlers run in the VM.
        :raises ValueError: for ``hard=True`` or another ``trigger``.
        :raises TypeError: for a handler that is not callable.
        :raises OSError: when no interrupt is free in the pin's group.
        """

class I2C:
    """The hardware I2C bus: ``I2C(0, *, freq=100000)``.

    I2C0 on :data:`board.MB1_SCL` and :data:`board.MB1_SDA`
    (``board.QWIIC_I2C``), open drain with the board's 10 kOhm pull-ups.

    Each transfer runs in the VM with a 100 ms timeout. Before it starts, SCL
    and SDA are read: a line held low fails the transfer with ``EIO`` rather
    than let it run, since the controller would read SDA held low as an ACK
    on every byte and zeros as data. After that, a timeout or a bus error,
    the bus clears itself before the error is raised: SCL clocked
    nine times, a STOP, the controller reset, so a device left holding SDA
    (by a glitch, or a reset of the node mid-transfer) lets go, and the next
    transfer can succeed with no restart. The error still reaches the caller:
    nothing is retried or hidden, because the device may have lost its state.
    A clear ends whatever *every* device on the bus was doing, so a driver
    keeps ``stats()["clears"]`` from its own init and sets its device up
    again when it moves::

        clears = i2c.stats()["clears"]
        ...
        if i2c.stats()["clears"] != clears:
            sensor.init()          # its configuration may be gone
            clears = i2c.stats()["clears"]

    The bus also clears once when it is constructed, uncounted.

    The controller ends
    every transaction with a STOP, so ``stop=False`` is honoured only when a
    read follows in the same call, as :meth:`readfrom_mem` does (a write and
    a read with a repeated start). A transfer takes one or two buffers:
    :meth:`writevto` with more raises ``OSError(EINVAL)``.

    The bus keeps its pins until the VM restarts: :meth:`deinit` does nothing.
    The primitive operations (:meth:`start`, :meth:`stop`, :meth:`readinto`,
    :meth:`write`) and :meth:`init` are :class:`SoftI2C`'s only; here they
    raise ``OSError("I2C operation not supported")``.

    :param id: 0, the one bus.
    :param freq: up to 400000 Hz. Fast mode tops out a little lower with this
        part's dividers (the SHT40 runs at 392 kHz when asked for 400 kHz).
    :raises ValueError: for another ``id``, or ``freq`` not in 1 to 400000.
    :raises OSError: from a transfer: ``ENODEV`` when the device does not
        acknowledge (the bus is fine: nothing is cleared), ``ETIMEDOUT`` past
        the timeout, ``EIO`` for another bus error (both after a clear),
        ``EPERM`` after the VM restarted under the object.
    """

    def __init__(self, id: int, *, freq: int = 100000) -> None: ...
    def init(self, *args: Any, **kwargs: Any) -> None:
        """Not supported on the hardware bus (``OSError``)."""
    def deinit(self) -> None:
        """Does nothing on the hardware bus."""
    def scan(self) -> list[int]:
        """The 7-bit addresses, 0x08 to 0x77, that acknowledge."""
    def recover(self) -> bool:
        """Clear the bus now, as a timeout does; counted in :meth:`stats`.

        :class:`I2C` only: :class:`SoftI2C` has no ``recover()``.

        :returns: whether SCL and SDA are both high afterwards. ``False`` means
            something still holds a line low (a device holding SCL, or a
            short), which no clear can free.
        :raises OSError: ``EPERM`` after the VM restarted under the object.
        """
    def stats(self) -> dict[str, int]:
        """The bus's counts since the node booted, across soft restarts.

        ``{"nack": n, "timeout": n, "buserr": n, "clears": n}``: transfers a
        device did not acknowledge, transfers past the timeout, other bus
        errors (a line found held low at the start included), and clears (each timeout and bus error, and each
        :meth:`recover`). A :meth:`scan` counts a NACK for each address
        that does not answer. :class:`I2C` only: :class:`SoftI2C` has no
        ``stats()``. ``API_VERSION`` 9, as is the clearing itself.
        """
    def start(self) -> None:
        """A START condition (:class:`SoftI2C` only)."""
    def stop(self) -> None:
        """A STOP condition (:class:`SoftI2C` only)."""
    def readinto(self, buf: bytearray, nack: bool = True, /) -> None:
        """Read into ``buf``, NACKing the last byte if ``nack`` (:class:`SoftI2C` only)."""
    def write(self, buf: bytes, /) -> int:
        """Write ``buf``; returns the number of ACKs (:class:`SoftI2C` only)."""
    def readfrom(self, addr: int, nbytes: int, stop: bool = True, /) -> bytes:
        """Read ``nbytes`` from the device at ``addr``."""
    def readfrom_into(self, addr: int, buf: bytearray, stop: bool = True, /) -> None:
        """Read into ``buf`` from the device at ``addr``."""
    def writeto(self, addr: int, buf: bytes, stop: bool = True, /) -> int:
        """Write ``buf`` to the device at ``addr``; returns the bytes written."""
    def writevto(self, addr: int, vector: Sequence[bytes], stop: bool = True, /) -> int:
        """Write the buffers of ``vector`` in one transaction; returns the bytes written."""
    def readfrom_mem(self, addr: int, memaddr: int, nbytes: int, *, addrsize: int = 8) -> bytes:
        """Write ``memaddr`` (``addrsize`` bits), then read ``nbytes``, with a repeated start."""
    def readfrom_mem_into(self, addr: int, memaddr: int, buf: bytearray, *, addrsize: int = 8) -> None:
        """Write ``memaddr``, then read into ``buf``, with a repeated start."""
    def writeto_mem(self, addr: int, memaddr: int, buf: bytes, *, addrsize: int = 8) -> None:
        """Write ``memaddr`` and then ``buf``."""

class SoftI2C(I2C):
    """A bit-banged I2C bus: ``SoftI2C(scl, sda, *, freq=400000, timeout=50000)``.

    On any two application pins, open drain with the pins' own weak pull-ups
    (about 40 kOhm) beside any on the board or module. Not on
    :data:`board.MB1_SCL` and :data:`board.MB1_SDA` once ``I2C(0)`` holds
    them: the hardware bus keeps its pins until the VM restarts. Every
    method of :class:`I2C` works, the primitive ones too.

    :param scl: a :class:`Pin` or :mod:`board` pin name.
    :param sda: a :class:`Pin` or :mod:`board` pin name.
    :param freq: the clock, in Hz.
    :param timeout: how long a device may stretch the clock, in microseconds.
    """

    def __init__(self, scl: "Pin | str", sda: "Pin | str", *, freq: int = 400000, timeout: int = 50000) -> None: ...
    def init(self, scl: "Pin | str", sda: "Pin | str", *, freq: int = 400000, timeout: int = 50000) -> None:
        """Reconfigure the bus, with the constructor's arguments."""

class SPI:
    """The SPI bus: ``SPI(0, baudrate=1000000, *, polarity=0, phase=0, bits=8, firstbit=SPI.MSB)``.

    EUSART3, controller only, 8 bits, on :data:`board.MB1_SCK`,
    :data:`board.MB1_MOSI` and :data:`board.MB1_MISO`. Chip select is a
    :class:`Pin` (``board.MB1_CS``). Transfers are polled in the VM, a byte at
    a time.

    :param id: 0, the one bus (``board.MB1_SPI``).
    :param baudrate: from about 153 kHz (an 8-bit divider of 39 MHz) up to
        half the EUSART's clock.
    :param polarity: the clock's idle level, 0 or 1.
    :param phase: 0 samples on the first clock edge, 1 on the second.
    :param bits: 8; another value raises ``ValueError``.
    :param firstbit: :data:`SPI.MSB` or :data:`SPI.LSB`.
    :raises ValueError: for another ``id``, ``bits`` other than 8, a
        ``baudrate`` under 1, or another ``firstbit``.
    :raises OSError: ``EPERM`` from a transfer after :meth:`deinit` or after
        the VM restarted under the object.
    """

    MSB: int
    """``firstbit``: most significant bit first."""
    LSB: int
    """``firstbit``: least significant bit first."""

    def __init__(
        self, id: int, baudrate: int = 1000000, *, polarity: int = 0, phase: int = 0, bits: int = 8, firstbit: int = 0
    ) -> None: ...
    def init(self, baudrate: int = ..., *, polarity: int = ..., phase: int = ..., bits: int = 8, firstbit: int = ...) -> None:
        """Reconfigure the bus; an argument left out keeps its value."""
    def deinit(self) -> None:
        """Release the bus and its pins."""
    def read(self, nbytes: int, write: int = 0x00, /) -> bytes:
        """Read ``nbytes``, sending ``write`` for each."""
    def readinto(self, buf: bytearray, write: int = 0x00, /) -> None:
        """Read into ``buf``, sending ``write`` for each byte."""
    def write(self, buf: bytes, /) -> None:
        """Send ``buf``."""
    def write_readinto(self, write_buf: bytes, read_buf: bytearray, /) -> None:
        """Send ``write_buf`` while reading into ``read_buf`` (the same length)."""

class UART:
    """The UART: ``UART(0, baudrate=115200, bits=8, parity=None, stop=1, *, timeout=0, timeout_char=1, de=None)``.

    EUSART2: the node sends on :data:`board.MB1_TX` and receives on
    :data:`board.MB1_RX`. No flow control: the socket has no RTS/CTS.

    Reception fills a 1 KB ring from its interrupt and wakes the VM, so
    :meth:`read`, ``select`` and ``asyncio`` streams wait without polling.
    1 KB is about 90 ms at 115200 baud; bytes that arrive to a full ring are
    dropped and counted (``print(uart)`` shows ``dropped``). Transmission goes
    through a 256-byte ring that its interrupt empties: :meth:`write` returns
    once its bytes are queued (waiting while the ring is full), and they leave
    the wire without a gap however long the VM is preempted.

    **RS-485** (``API_VERSION`` 10): ``de=`` names the transceiver's driver
    enable, any application pin (``board.MB1_RST``, say), driven low until a
    write. The core raises it before the first byte and drops it from the
    transmit-complete interrupt, microseconds after the last stop bit, so a
    device that answers 1.8 ms after a request is heard. What arrives while
    DE is up is discarded: the node's own echo. Tie the transceiver's ``/RE``
    to DE, or to ground. Framing, parity per transaction (:meth:`init` with
    ``parity=`` between transactions) and the glitch byte some transceivers
    make as the bus turns around are the application's; the pin goes back
    to disabled when the port is released, so a board whose DE floats high
    needs a pull-down.

    A read waits up to ``timeout`` ms for its first byte, then up to
    ``timeout_char`` ms for each next one, and returns what arrived; with
    nothing, ``read()``, ``readinto()`` and ``readline()`` return ``None``.

    :param id: 0, the one port (``board.MB1_UART``).
    :param baudrate: 300 to 3000000.
    :param bits: 7 or 8.
    :param parity: ``None``, 0 (even) or 1 (odd).
    :param stop: 1 or 2.
    :param timeout: ms to wait for the first byte of a read.
    :param timeout_char: ms to wait between bytes.
    :param de: the RS-485 driver enable pin, or ``None`` for none.
    :raises ValueError: for another ``id``, an argument out of range, or
        ``de`` on the UART's own TX or RX.
    :raises OSError: ``EPERM`` after :meth:`deinit` or after the VM restarted
        under the object; ``ETIMEDOUT`` when the transmitter stays full for
        100 ms.
    """

    def __init__(
        self,
        id: int,
        baudrate: int = 115200,
        bits: int = 8,
        parity: int | None = None,
        stop: int = 1,
        *,
        timeout: int = 0,
        timeout_char: int = 1,
        de: "Pin | str | None" = None,
    ) -> None: ...
    def init(
        self,
        baudrate: int = ...,
        bits: int = ...,
        parity: int | None = ...,
        stop: int = ...,
        *,
        timeout: int = ...,
        timeout_char: int = ...,
        de: "Pin | str | None" = ...,
    ) -> None:
        """Reconfigure the port; an argument left out keeps its value."""
    def deinit(self) -> None:
        """Release the port and its pins."""
    def any(self) -> int:
        """The bytes waiting in the receive ring."""
    def txdone(self) -> bool:
        """Whether everything written has left the transmitter (and DE, if any, is down)."""
    def flush(self) -> None:
        """Wait, up to 1 s, until everything written has been sent (``OSError(ETIMEDOUT)`` after)."""
    def read(self, nbytes: int = ..., /) -> bytes | None:
        """Read up to ``nbytes`` (all that arrives, if left out); ``None`` when nothing came."""
    def readinto(self, buf: bytearray, nbytes: int = ..., /) -> int | None:
        """Read into ``buf``; the number of bytes, or ``None`` when nothing came."""
    def readline(self) -> bytes | None:
        """Read up to and including a newline, within the timeouts."""
    def write(self, buf: bytes, /) -> int:
        """Queue ``buf`` to send; returns the bytes queued (fewer when the ring stays full for 100 ms)."""
    def readchar(self) -> int:
        """One byte, or ``-1`` when none came within ``timeout``."""
    def writechar(self, char: int, /) -> None:
        """Send one byte."""

class ADC:
    """An analog input: ``ADC(pin)``.

    On any application pin (``board.MB1_AN`` is the socket's analog pin):
    IADC0, 12 bits, single ended. The pin is put in its analog mode. A source
    above about 1 kOhm reads low, the sampling capacitor loading it (a
    10 kOhm pull-up reads 2 to 3 % under its rail): buffer it, or put 100 nF
    on the pin. After a soft restart the object takes its pin and the
    converter back at its next read.

    :param pin: a :class:`Pin` or :mod:`board` pin name.
    :raises OSError: ``ETIMEDOUT`` when a conversion does not finish.
    """

    def __init__(self, pin: "Pin | str", /) -> None: ...
    def read_u16(self) -> int:
        """The voltage, 0 to 65535 spanning 0 to the pins' 3.3 V supply (VDDIO)."""
    def read_uv(self) -> int:
        """The voltage, in microvolts."""

class PWM:
    """A PWM output: ``PWM(pin, freq=1000, *, duty_u16=..., duty_ns=...)``.

    On any application pin (``board.MB1_PWM`` is the socket's). TIMER1 has
    three channels, so three pins at once, all sharing one frequency: a new
    ``freq`` applies to all, each keeping its duty. 1 Hz to a few MHz, the
    resolution falling as the frequency rises. Changes take effect at the next
    period; adding a channel can stretch one period of the others. Give one
    of ``duty_u16`` and ``duty_ns``.

    :param pin: a :class:`Pin` or :mod:`board` pin name.
    :param freq: Hz; the timer's current frequency (1000 Hz when it is
        stopped) if left out.
    :param duty_u16: the duty, 0 to 65535 (clamped).
    :param duty_ns: the high time, in nanoseconds.
    :raises ValueError: for a fourth pin, ``freq`` under 1 or too high.
    :raises OSError: ``EPERM`` after :meth:`deinit` or after the VM restarted
        under the object.
    """

    def __init__(self, pin: "Pin | str", freq: int = ..., *, duty_u16: int = ..., duty_ns: int = ...) -> None: ...
    def init(self, freq: int = ..., *, duty_u16: int = ..., duty_ns: int = ...) -> None:
        """Reconfigure, with the constructor's arguments."""
    def deinit(self) -> None:
        """Stop this pin's channel (and the timer, with the last channel)."""
    @overload
    def freq(self) -> int: ...
    @overload
    def freq(self, value: int, /) -> None:
        """``freq()`` is the frequency in Hz; ``freq(value)`` sets every channel's (``ValueError`` under 1 or too high)."""
    @overload
    def duty_u16(self) -> int: ...
    @overload
    def duty_u16(self, value: int, /) -> None:
        """``duty_u16()`` is the duty, 0 to 65535; ``duty_u16(value)`` sets it (clamped to 0 to 65535)."""
    @overload
    def duty_ns(self) -> int: ...
    @overload
    def duty_ns(self, value: int, /) -> None:
        """``duty_ns()`` is the high time in nanoseconds; ``duty_ns(value)`` sets it."""

class Counter:
    """A hardware edge counter: ``Counter(0, src, *, edge=Counter.RISING, filter_ns=0)``.

    ``API_VERSION`` 10. PCNT0 counts the edges of one application pin in
    hardware, so nothing is lost however long the VM is busy: a cup
    anemometer, a rain gauge's tipping bucket, a flow meter. :meth:`Pin.irq`
    cannot count, since edges that come before its handler runs are one
    interrupt.

    The counter samples the pin on the 32,768 Hz low-frequency clock: an edge
    is seen when the level holds for one of its cycles (31 us), so a square
    wave counts exactly up to 16 kHz (measured) and undercounts above (20 kHz
    counts 64% of its edges); a shorter pulse can be missed. ``filter_ns`` turns on its digital filter, which counts a level
    only once it has held for that long, 153 us to 7.9 ms (rounded up to a
    whole number of clock cycles, 5 at least): a reed switch's bounce is a few
    ms. The pin is made an input if the application has not configured it
    (configure it first, as ``Pin(board.MB1_INT, Pin.IN, Pin.PULL_UP)``, for
    a pull), and it takes one of the GPIO's interrupt lines, as
    :meth:`Pin.irq` does, and one PRS channel. The count is 64 bits.

    One counter. ``Counter`` is MicroPython's own class; ``direction``, the
    ``UP`` and ``DOWN`` constants, ``irq()`` and ``Encoder`` are not
    implemented.

    :param id: 0.
    :param src: the pin to count, a :class:`Pin` or :mod:`board` pin name.
    :param edge: :attr:`RISING` or :attr:`FALLING`.
    :param filter_ns: 0 for no filter, else the shortest level that counts.
    :raises ValueError: for another ``id``, an ``edge`` that is not one of the
        two, or a ``filter_ns`` over 7.9 ms.
    :raises OSError: when no interrupt line or PRS channel is free for the
        pin; ``EPERM`` after :meth:`deinit` or after the VM restarted under
        the object.
    """

    RISING: int
    """Count rising edges."""
    FALLING: int
    """Count falling edges."""

    def __init__(self, id: int, src: "Pin | str", *, edge: int = ..., filter_ns: int = 0) -> None: ...
    def init(self, src: "Pin | str" = ..., *, edge: int = ..., filter_ns: int = 0) -> None:
        """Reconfigure (``src`` left out keeps the pin); the count starts again at 0."""
    def deinit(self) -> None:
        """Stop counting and release the pin's interrupt line and the PRS channel."""
    def value(self, value: int = ..., /) -> int:
        """The count; ``value(v)`` sets it to ``v`` and returns the count before, in one step."""
