# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

# What the actuator follows, and which gateway writes it takes
# (firmware/python/docs/Actuator.md 4). Plain Python, so the host tests run it as is.
#
# The gateway owns intent: the setpoint, and the rules for start-up and for a lost
# gateway. The node applies them; it never invents a setpoint of its own.

import motion as m

# override: what it follows instead of the setpoint.
FOLLOW = 0
BOOT = 1
LOST = 2

# boot_do
BOOT_STAY = 0
BOOT_TO_0 = 1
BOOT_TO_100 = 2
BOOT_FOLLOW = 3

# silence_do
LOST_KEEP = 0
LOST_TO_0 = 1
LOST_TO_100 = 2

# The application's refusal codes for a gateway write (dm.validate), as app.wrRefused
# reports them.
REFUSED_LATCHED = 1        # a setpoint while a fault holds it off
REFUSED_RANGE = 2          # a setpoint outside 0 to 100
REFUSED_SPRING = 3         # a positioner on a spring-return drive, which cannot stop part way
REFUSED_TIMEOUT = 4        # a move timeout no longer than a stroke and its overrun
REFUSED_VALUE = 5          # a setting outside what it can take


class Intent:
    """The target each tick: the setpoint, or what a rule puts in its place.

    The start-up rule covers a node that starts with no gateway to follow: it holds from
    the start until the gateway is back in touch (``heard``: it has the node's registration,
    or it wrote anything). The setpoint the node kept is then the gateway's again. The
    lost-gateway rule holds while the gateway is unheard for longer than ``silence_s``.
    """

    def __init__(self, boot_do):
        self.boot_do = boot_do
        self.boot = boot_do != BOOT_FOLLOW
        self.override = BOOT if self.boot else FOLLOW

    def heard(self):
        """The gateway is in touch: the start-up rule ends, for good."""
        self.boot = False

    def target(self, setpoint, silence_do, lost):
        """The wanted position, 0 to 100, or None to stay; sets ``override``."""
        if lost and silence_do != LOST_KEEP:
            self.override = LOST
            return 0.0 if silence_do == LOST_TO_0 else 100.0
        if self.boot:
            self.override = BOOT
            if self.boot_do == BOOT_TO_0:
                return 0.0
            if self.boot_do == BOOT_TO_100:
                return 100.0
            return None
        self.override = FOLLOW
        return setpoint


def lost(silent_ms, silence_s):
    """Whether the gateway counts as lost: unheard on both paths for longer than ``silence_s``."""
    return silence_s > 0 and silent_ms > silence_s * 1000


def check_setpoint(setpoint, latched):
    """None to take a setpoint, else the refusal code."""
    if latched:
        return REFUSED_LATCHED
    if not 0.0 <= setpoint <= 100.0:        # NaN fails too
        return REFUSED_RANGE
    return None


def check_config(profile, drive, limits, travel_s, move_limit_s, deadband):
    """None to take this configuration as a whole, else the refusal code."""
    if profile not in (m.ON_OFF, m.POSITIONER) or not m.DRIVE_NONE <= drive <= m.DRIVE_HBRIDGE:
        return REFUSED_VALUE
    if not 0 <= limits <= 2 or not 0.5 <= travel_s <= 600.0 or not 0.5 <= deadband <= 25.0:
        return REFUSED_VALUE
    if profile == m.POSITIONER and drive == m.DRIVE_SINGLE:
        return REFUSED_SPRING
    if move_limit_s <= travel_s * (100 + m.OVERRUN_PCT) / 100:
        return REFUSED_TIMEOUT
    return None
