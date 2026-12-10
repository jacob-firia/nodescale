# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Fake of MicroPython's ``time``, on the node's virtual clock.

Since boot: ``ticks_*`` and the sleeps. The gateway's clock: ``time()`` and friends, which count
from boot until the node has heard the gateway (``Node(utc_ms=None)``).
"""


import time as _t

#: The node this copy belongs to: the loader sets it once the module has run.
_node = None

_PERIOD = 1 << 30
_HALF = _PERIOD // 2


def _ms():
    return int(_node.clock * 1000)


def _utc_s():
    utc = _node.utc_ms()
    return (utc if utc is not None else _ms()) // 1000


def time():
    return _utc_s()


def time_ns():
    utc = _node.utc_ms()
    return (utc if utc is not None else _ms()) * 1_000_000


def gmtime(secs=None, /):
    t = _t.gmtime(_utc_s() if secs is None else secs)
    return (t.tm_year, t.tm_mon, t.tm_mday, t.tm_hour, t.tm_min, t.tm_sec, t.tm_wday, t.tm_yday)


def localtime(secs=None, /):
    return gmtime(secs)


def mktime(t, /):
    import calendar

    return calendar.timegm(tuple(t[:6]) + (0, 0, 0))


def sleep(seconds, /):
    _node.sleep(seconds)


def sleep_ms(ms, /):
    _node.sleep(ms / 1000)


def sleep_us(us, /):
    _node.sleep(us / 1_000_000)


def ticks_ms():
    return _ms() % _PERIOD


def ticks_us():
    return int(_node.clock * 1_000_000) % _PERIOD


def ticks_cpu():
    return ticks_us()


def ticks_add(ticks, delta, /):
    return (ticks + delta) % _PERIOD


def ticks_diff(ticks1, ticks2, /):
    return ((ticks1 - ticks2 + _HALF) % _PERIOD) - _HALF
