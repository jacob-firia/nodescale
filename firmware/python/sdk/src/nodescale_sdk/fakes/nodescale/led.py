# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Fake of ``nodescale.led``: the board's LED. ``Node.led_state`` and ``led_pattern`` show it."""

#: The node this copy belongs to: the loader sets it once the module has run.
_node = None

OK = 0
JOINING = 1
FAULT = 2
IDENTIFY = 3
CUSTOM = 4


def indicate(state):
    if state not in (OK, JOINING, FAULT, IDENTIFY, CUSTOM):
        raise ValueError("unknown LED state %r" % (state,))
    _node.led_state = state


def pattern(ms_on, ms_off):
    if not (50 <= ms_on <= 10000 and 50 <= ms_off <= 10000):
        raise ValueError("on and off are 50 to 10000 ms")
    _node.led_pattern = (ms_on, ms_off)
