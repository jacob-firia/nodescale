# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

# Sensirion SHT4x (SHT40, SHT41, SHT45) temperature and humidity sensor on I2C.
# The MIKROE-4496 Temp&Hum 15 click carries an SHT40 at 0x44.
#
#     i2c = machine.I2C(board.QWIIC_I2C, freq=400_000)
#     sensor = SHT4x(i2c)
#     t, rh = await sensor.read()
#
# Every transfer goes through two preallocated buffers, so sampling allocates
# nothing on the GC heap. A failed transfer or CRC raises OSError.
import asyncio
from micropython import const

ADDR = const(0x44)

_MEASURE_HIGH = const(0xFD)         # high repeatability, at most 8.3 ms
_MEASURE_MS = const(10)
_READ_SERIAL = const(0x89)
_SOFT_RESET = const(0x94)
_HEATER_20MW_100MS = const(0x15)    # the lowest heater setting, then a measurement
_HEATER_MS = const(110)
_EIO = const(5)


def _crc8(buf, start):
    crc = 0xFF
    for i in range(start, start + 2):
        crc ^= buf[i]
        for _ in range(8):
            crc = ((crc << 1) ^ 0x31) & 0xFF if crc & 0x80 else (crc << 1) & 0xFF
    return crc


class SHT4x:
    def __init__(self, i2c, addr=ADDR):
        self._i2c = i2c
        self._addr = addr
        self._cmd = bytearray(1)
        self._buf = bytearray(6)
        self.last = (float("nan"), float("nan"))

    def _send(self, cmd):
        self._cmd[0] = cmd
        self._i2c.writeto(self._addr, self._cmd)

    def _fetch(self):
        """Read two CRC-checked words."""
        buf = self._buf
        self._i2c.readfrom_into(self._addr, buf)
        if _crc8(buf, 0) != buf[2] or _crc8(buf, 3) != buf[5]:
            raise OSError(_EIO)
        return (buf[0] << 8) | buf[1], (buf[3] << 8) | buf[4]

    def reset(self):
        self._send(_SOFT_RESET)

    def serial(self):
        """The sensor's 32-bit serial number. Blocks for about 1 ms."""
        import time
        self._send(_READ_SERIAL)
        time.sleep_ms(1)
        hi, lo = self._fetch()
        return (hi << 16) | lo

    async def read(self):
        """One high-repeatability measurement: (degrees C, %RH)."""
        self._send(_MEASURE_HIGH)
        await asyncio.sleep_ms(_MEASURE_MS)
        st, srh = self._fetch()
        t = -45 + 175 * st / 65535
        # The sensor can report slightly outside 0..100 %RH; the datasheet
        # says to clamp.
        rh = min(100.0, max(0.0, -6 + 125 * srh / 65535))
        self.last = (t, rh)
        return self.last

    async def heat(self):
        """The heater's lowest pulse, 20 mW for 0.1 s, to drive off condensation.
        The measurement it ends with is taken hot and is discarded."""
        self._send(_HEATER_20MW_100MS)
        await asyncio.sleep_ms(_HEATER_MS)
        self._fetch()
