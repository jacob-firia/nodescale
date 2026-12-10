# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Fake of ``machine``: the node's pins and buses, with the world on the test's side.

- A pin's level is the node's (``Node.pins``); ``Node.set_pin()`` drives an input and runs a
  matching ``irq`` handler.
- An I2C bus has the devices ``Node.attach_i2c(bus, address, device)`` put on it; a device has
  ``write(data)`` and ``read(n)``. An address with no device raises ``OSError(EIO)``, as a
  device that does not answer does on the node.
- A UART receives what ``Node.uart_feed()`` sends it; what it writes is in ``Node.uart_tx``.
- An ADC reads ``Node.adc[pin]`` (default 0); a Counter counts ``Node.counters[id]``.
- SPI and PWM keep what they are given; an SPI read returns the byte it writes.
"""


import errno as _errno

#: The node this copy belongs to: the loader sets it once the module has run.
_node = None

_UNSET = object()


def idle():
    return None


def soft_reset():
    _node.exit()


def time_pulse_us(pin, pulse_level, timeout_us=1000000, /):
    return -2


def _pin_name(pin):
    return pin._name if isinstance(pin, Pin) else str(pin)


class Pin:
    IN = 0
    OUT = 1
    OPEN_DRAIN = 2
    PULL_UP = 1
    PULL_DOWN = 2
    IRQ_RISING = 1
    IRQ_FALLING = 2

    def __init__(self, id, mode=-1, pull=None, *, value=None):  # noqa: A002
        self._name = _pin_name(id)
        self._state = _node.pins.setdefault(
            self._name, {"value": 0, "mode": -1, "irq": None, "trigger": 3, "obj": None})
        self._state["obj"] = self
        self.init(mode, pull, value=value)

    def init(self, mode=-1, pull=None, *, value=None):
        if mode != -1:
            self._state["mode"] = mode
        if pull is not None:
            self._state["pull"] = pull
            if self._state["mode"] == self.IN:
                self._state["value"] = 1 if pull == self.PULL_UP else 0
        if value is not None:
            self._state["value"] = 1 if value else 0

    def value(self, x=_UNSET, /):
        if x is _UNSET:
            return self._state["value"]
        self._state["value"] = 1 if x else 0
        return None

    def __call__(self, x=_UNSET, /):
        return self.value(x)

    def on(self):
        self.value(1)

    def off(self):
        self.value(0)

    def high(self):
        self.value(1)

    def low(self):
        self.value(0)

    def toggle(self):
        self.value(0 if self._state["value"] else 1)

    def irq(self, handler=None, trigger=3, hard=False):
        if handler is not None and not callable(handler):
            raise TypeError("the handler must be callable or None")
        self._state["irq"] = handler
        self._state["trigger"] = trigger


class I2C:
    def __init__(self, id, *, freq=100000):  # noqa: A002
        self._bus = id
        self._freq = freq
        self._stats = {"transfers": 0, "errors": 0}

    def init(self, *args, **kwargs):
        return None

    def deinit(self):
        return None

    def _device(self, addr):
        try:
            device = _node.i2c_device(self._bus, addr)
        except OSError:
            self._stats["errors"] += 1
            raise
        self._stats["transfers"] += 1
        return device

    def scan(self):
        return sorted(_node.i2c.get(self._bus, {}))

    def recover(self):
        return True

    def stats(self):
        return dict(self._stats)

    def start(self):
        return None

    def stop(self):
        return None

    def readinto(self, buf, nack=True, /):
        raise OSError(_errno.EIO, "primitive I2C transfers are not faked")

    def write(self, buf, /):
        raise OSError(_errno.EIO, "primitive I2C transfers are not faked")

    def readfrom(self, addr, nbytes, stop=True, /):
        return bytes(self._device(addr).read(nbytes))

    def readfrom_into(self, addr, buf, stop=True, /):
        data = self.readfrom(addr, len(buf))
        buf[: len(data)] = data

    def writeto(self, addr, buf, stop=True, /):
        self._device(addr).write(bytes(buf))
        return len(buf)

    def writevto(self, addr, vector, stop=True, /):
        data = b"".join(bytes(b) for b in vector)
        self._device(addr).write(data)
        return len(data)

    def readfrom_mem(self, addr, memaddr, nbytes, *, addrsize=8):
        self.writeto(addr, memaddr.to_bytes(addrsize // 8, "big"))
        return self.readfrom(addr, nbytes)

    def readfrom_mem_into(self, addr, memaddr, buf, *, addrsize=8):
        data = self.readfrom_mem(addr, memaddr, len(buf), addrsize=addrsize)
        buf[: len(data)] = data

    def writeto_mem(self, addr, memaddr, buf, *, addrsize=8):
        self.writeto(addr, memaddr.to_bytes(addrsize // 8, "big") + bytes(buf))


class SoftI2C(I2C):
    def __init__(self, scl, sda, *, freq=400000, timeout=50000):
        super().__init__(("soft", _pin_name(scl), _pin_name(sda)), freq=freq)

    def init(self, scl, sda, *, freq=400000, timeout=50000):
        self._freq = freq


class SPI:
    MSB = 0
    LSB = 1

    def __init__(self, id, baudrate=1000000, *, polarity=0, phase=0, bits=8, firstbit=0):  # noqa: A002
        self._id = id
        self.init(baudrate, polarity=polarity, phase=phase, bits=bits, firstbit=firstbit)
        self._written = bytearray()

    def init(self, baudrate=1000000, *, polarity=0, phase=0, bits=8, firstbit=0):
        if firstbit not in (self.MSB, self.LSB):
            raise ValueError("firstbit is MSB or LSB")
        self._config = (baudrate, polarity, phase, bits, firstbit)

    def deinit(self):
        return None

    def read(self, nbytes, write=0, /):
        return bytes([write & 0xFF]) * nbytes

    def readinto(self, buf, write=0, /):
        buf[:] = self.read(len(buf), write)

    def write(self, buf, /):
        self._written.extend(buf)

    def write_readinto(self, write_buf, read_buf, /):
        self._written.extend(write_buf)
        read_buf[: len(write_buf)] = write_buf


class UART:
    def __init__(self, id, baudrate=115200, bits=8, parity=None, stop=1, *, timeout=0, timeout_char=1, de=None):  # noqa: A002
        self._id = id
        self.init(baudrate, bits, parity, stop, timeout=timeout, timeout_char=timeout_char, de=de)

    def init(self, baudrate=115200, bits=8, parity=None, stop=1, *, timeout=0, timeout_char=1, de=None):
        self._config = (baudrate, bits, parity, stop)

    def deinit(self):
        return None

    def _rx(self):
        return _node.uart_rx.setdefault(self._id, bytearray())

    def any(self):
        return len(self._rx())

    def txdone(self):
        return True

    def flush(self):
        return None

    def read(self, nbytes=-1, /):
        rx = self._rx()
        if not rx:
            return None
        n = len(rx) if nbytes is None or nbytes < 0 else nbytes
        data = bytes(rx[:n])
        del rx[:n]
        return data

    def readinto(self, buf, nbytes=-1, /):
        data = self.read(len(buf) if nbytes is None or nbytes < 0 else min(nbytes, len(buf)))
        if data is None:
            return None
        buf[: len(data)] = data
        return len(data)

    def readline(self):
        rx = self._rx()
        if not rx:
            return None
        end = rx.find(b"\n")
        return self.read(len(rx) if end < 0 else end + 1)

    def write(self, buf, /):
        _node.uart_tx.setdefault(self._id, bytearray()).extend(buf)
        return len(buf)

    def readchar(self):
        data = self.read(1)
        return -1 if data is None else data[0]

    def writechar(self, char, /):
        self.write(bytes([char & 0xFF]))


class ADC:
    def __init__(self, pin, /):
        self._pin = _pin_name(pin)

    def read_u16(self):
        return _node.adc.get(self._pin, 0)

    def read_uv(self):
        return self.read_u16() * 3_300_000 // 65535


class PWM:
    def __init__(self, pin, freq=_UNSET, *, duty_u16=_UNSET, duty_ns=_UNSET):
        self._pin = _pin_name(pin)
        self._freq, self._duty = 0, 0
        self.init(freq, duty_u16=duty_u16, duty_ns=duty_ns)

    def init(self, freq=_UNSET, *, duty_u16=_UNSET, duty_ns=_UNSET):
        if freq is not _UNSET:
            self._freq = freq
        if duty_u16 is not _UNSET:
            self._duty = duty_u16
        if duty_ns is not _UNSET:
            self.duty_ns(duty_ns)

    def deinit(self):
        self._duty = 0

    def freq(self, value=_UNSET, /):
        if value is _UNSET:
            return self._freq
        self._freq = value
        return None

    def duty_u16(self, value=_UNSET, /):
        if value is _UNSET:
            return self._duty
        if not 0 <= value <= 65535:
            raise ValueError("duty_u16 is 0 to 65535")
        self._duty = value
        return None

    def duty_ns(self, value=_UNSET, /):
        period_ns = 1_000_000_000 // self._freq if self._freq else 0
        if value is _UNSET:
            return self._duty * period_ns // 65535 if period_ns else 0
        self._duty = min(65535, value * 65535 // period_ns) if period_ns else 0
        return None


class Counter:
    RISING = 1
    FALLING = 2

    def __init__(self, id, src, *, edge=1, filter_ns=0):  # noqa: A002
        self._id = id
        self.init(src, edge=edge, filter_ns=filter_ns)

    def init(self, src=None, *, edge=1, filter_ns=0):
        self._config = (edge, filter_ns)
        _node.counters.setdefault(self._id, 0)

    def deinit(self):
        return None

    def value(self, value=_UNSET, /):
        current = _node.counters.get(self._id, 0)
        if value is not _UNSET:
            _node.counters[self._id] = value
        return current
