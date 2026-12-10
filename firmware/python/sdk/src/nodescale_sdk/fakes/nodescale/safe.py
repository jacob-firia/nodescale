# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Fake of ``nodescale.safe``: outputs the core keeps safe, and keepalives it times.

An output's lease runs on the node's virtual clock: when it runs out unrenewed, the output
goes back to its safe value, as the core puts it there. ``Node.outputs`` lists every output.
"""

#: The node this copy belongs to: the loader sets it once the module has run.
_node = None


class SPIFrame:
    def __init__(self, cs, data, *, baudrate=1000000, polarity=0, phase=0):
        self._cs, self._data = cs, bytes(data)
        self._config = (baudrate, polarity, phase)


class I2CFrame:
    def __init__(self, addr, data, *, freq=100000):
        self._addr, self._data, self._freq = addr, bytes(data), freq


class Output:
    def __init__(self, pin, *, safe=0, freq=0, frames=()):
        self._pin, self._safe, self._freq, self._frames = pin, safe, freq, tuple(frames)
        self._value = safe
        self._timer = None
        self._stats = {"drives": 0, "expired": 0}
        _node.outputs.append(self)

    def _hold(self, value, lease_ms):
        if self._timer is not None:
            self._timer.cancel()
        self._value = value
        self._timer = _node.loop.call_later(lease_ms / 1000, self._expire)

    def _expire(self):
        self._timer = None
        self._value = self._safe
        self._stats["expired"] += 1

    def drive(self, value, lease_ms, /):
        if lease_ms <= 0:
            raise ValueError("a lease is longer than 0 ms")
        self._stats["drives"] += 1
        self._hold(value, lease_ms)

    def pulse(self, ms, value=65535, /):
        self._stats["drives"] += 1
        self._hold(value, ms)

    def ramp(self, to, over_ms, lease_ms, /):
        self._stats["drives"] += 1
        self._hold(to, over_ms + lease_ms)

    def safe(self):
        if self._timer is not None:
            self._timer.cancel()
            self._timer = None
        self._value = self._safe

    def value(self):
        return self._value

    def stats(self):
        return dict(self._stats)

    def forget(self):
        self.safe()
        if self in _node.outputs:
            _node.outputs.remove(self)


class Keepalive:
    def __init__(self, period_ms, *, pin=None, frames=(), lease_ms=1000):
        self._config = (period_ms, pin, lease_ms)
        self._frames = tuple(frames)
        self._stats = {"renewals": 0}
        self._running = True

    def renew(self):
        self._stats["renewals"] += 1

    def frames(self, *frames):
        self._frames = frames

    def reply(self):
        return b""

    def stats(self):
        return dict(self._stats)

    def stop(self):
        self._running = False


_settle = [0]


def settle_ms(ms=None, /):
    if ms is not None:
        _settle[0] = ms
    return _settle[0]


def chip_selects(*pins):
    return None


def forget(pin, /):
    for output in [o for o in _node.outputs if o._pin == pin]:
        output.forget()
