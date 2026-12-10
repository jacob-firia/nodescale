# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

# A simulated SHT4x, for a board with no sensor on it (a development
# kit, dk_fg25_app): sht4x.py's interface with made-up readings. Installed in its
# place, as /lib/sht4x.py, by `install_app.py envsensor --apps packs/demo/apps
# --substitute sht4x.py=sht4x_sim.py`, so the application runs unchanged and reports as
# a real envsensor node does.
#
# The readings drift slowly and smoothly around a room's (a 20-minute cycle,
# about 22 C and 45 %RH), so the gateway's trend shows a moving line and the
# threshold alarms can be crossed by moving a threshold. The heater warms the
# next few readings, as the real one does.
import asyncio
import math
import time

ADDR = 0x44

_PERIOD_MS = 20 * 60 * 1000
_HEAT_C = 1.5          # the heater's warming, decaying over about a minute
_HEAT_TAU_MS = 60_000


class SHT4x:
    def __init__(self, i2c=None, addr=ADDR):
        self._t0 = time.ticks_ms()
        self._heated = None
        self.last = (float("nan"), float("nan"))

    def reset(self):
        pass

    def serial(self):
        return 0x51A1A700

    async def read(self):
        """(degrees C, %RH), as the real sensor's read() returns them."""
        await asyncio.sleep_ms(10)
        now = time.ticks_ms()
        phase = 2 * math.pi * (time.ticks_diff(now, self._t0) % _PERIOD_MS) / _PERIOD_MS
        t = 22.0 + 2.0 * math.sin(phase)
        rh = 45.0 - 8.0 * math.sin(phase)
        if self._heated is not None:
            t += _HEAT_C * math.exp(-time.ticks_diff(now, self._heated) / _HEAT_TAU_MS)
        self.last = (round(t, 2), round(rh, 2))
        return self.last

    async def heat(self):
        await asyncio.sleep_ms(110)
        self._heated = time.ticks_ms()
