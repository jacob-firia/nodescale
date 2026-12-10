# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

# Bus transactions as data, for chip drivers whose bus may be far away.
#
# A driver built on this does not call I2C or SPI itself: it hands a list of
# ops to a bus object's run(ops), which returns one result per op. So a
# driver's register sequence (a write, a wait, a read) costs one round trip
# when the bus is reached through another chip, as a socket a header board's
# coprocessor owns is (a request carrying these ops runs them all), and runs
# the same on a socket the node drives itself.
#
#   (I2C, addr, wbytes, rlen)   write wbytes then read rlen bytes; the result
#                               is the bytes read (b"" for a write)
#   (SPI, cs, wbytes, mode)     a full-duplex transfer on chip select cs in
#                               SPI mode 0 to 3; the result is the bytes in
#   (DELAY, us)                 wait; the result is 0
#
# A failed op's result is a negative int: NACK (nothing answered), _BUS (a bus
# error), REFUSED (the bus's owner keeps that address), _ARGS. The ops after
# a failed one still run. check() turns a result into bytes or an OSError.
from micropython import const

I2C = const(0)
SPI = const(1)
DELAY = const(2)

NACK = const(-1)
_BUS = const(-2)
REFUSED = const(-3)
_ARGS = const(-4)

_ENODEV = const(19)
_EIO = const(5)
_EACCES = const(13)
_EINVAL = const(22)


def check(result):
    """The bytes of an op's result, or OSError: ENODEV for no answer, EACCES
    for a refused address, EIO for a bus error, EINVAL for bad arguments."""
    if isinstance(result, int):
        if result == NACK:
            raise OSError(_ENODEV)
        if result == REFUSED:
            raise OSError(_EACCES)
        if result == _ARGS:
            raise OSError(_EINVAL)
        if result < 0:
            raise OSError(_EIO)
    return result


def run1(bus, op):
    """Run one op and return its checked result."""
    return check(bus.run([op])[0])
