# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

# The three ways an actuator is wired, each turning Motion's output (-1, 0, +1) into
# its lines (firmware/python/docs/Actuator.md 2). Plain Python: main.py hands each
# drive its outputs, so the host tests hand it fakes.
#
# Every line that energises the actuator is an output the core keeps safe
# (nodescale.safe.Output): it is driven on a lease the control loop renews each tick,
# so a VM that stalls, crashes or restarts lets it go within the lease. Only a
# direction line, which moves nothing while its enable is off, is a plain pin.
#
# A drive never energises two directions at once, and after any change of direction
# waits a dead time with everything off before energising again, so a relay pair
# never shorts a motor and an H-bridge's direction never changes under load.

#: Every line off this long between one direction and the other.
DEAD_MS = 200
#: The lease on an energised line: how long it stays on if the loop stops renewing it.
LEASE_MS = 1500
#: The duty of an energised line: full on.
FULL = 65535


class Drive:
    """No drive: nothing is wired, so nothing moves.

    A drive is set up anew at start and after any change of wiring, maybe a moment after
    another drive ran on the same lines. So a new drive waits DEAD_MS before it energises
    anything, counted from its first tick: the time before that passed under the old one.
    """

    def __init__(self):
        self.quiet_ms = None           # off this long; None until its first tick

    def _quiet(self, dt_ms):
        """Count ``dt_ms`` more off; True once off for DEAD_MS."""
        self.quiet_ms = 0 if self.quiet_ms is None else self.quiet_ms + dt_ms
        return self.quiet_ms >= DEAD_MS

    def apply(self, out, dt_ms):
        """Apply Motion's output for the next tick; returns what runs now (-1, 0, +1)."""
        return 0

    def safe(self):
        """Everything off, now."""


class Single(Drive):
    """One line energises it toward 100, and a spring returns it to 0 when the line is off."""

    def __init__(self, line):
        Drive.__init__(self)
        self.line = line
        self.on = False

    def apply(self, out, dt_ms):
        if out > 0 and (self.on or self._quiet(dt_ms)):
            self.line.drive(FULL, LEASE_MS)
            self.on = True
            return 1
        if self.on:
            self.line.safe()
            self.on = False
            self.quiet_ms = 0
        elif out <= 0:
            self._quiet(dt_ms)
        return 0

    def safe(self):
        self.line.safe()
        self.on = False
        self.quiet_ms = 0


class _Reversing(Drive):
    """What a pair and an H-bridge share: the direction now, and the dead time."""

    def __init__(self):
        Drive.__init__(self)
        self.running = 0
        self.last = 0                  # the direction it last ran

    def apply(self, out, dt_ms):
        if out == self.running and out:
            self._energise(out)
            return out
        if self.running:
            self._off()
            self.running = 0
            self.quiet_ms = 0
            quiet = False
        else:
            quiet = self._quiet(dt_ms)
        if out and (quiet or out == self.last):
            if out != self.last:
                self._direction(out)
            self._energise(out)
            self.running = out
            self.last = out
            return out
        return 0

    def safe(self):
        self._off()
        self.running = 0
        self.quiet_ms = 0

    def _direction(self, out):
        """Set up for ``out``; called only with everything off."""

    def _energise(self, out):
        raise NotImplementedError

    def _off(self):
        raise NotImplementedError


class Pair(_Reversing):
    """An open line and a close line: one relay or switch each, never both on."""

    def __init__(self, open_line, close_line, invert=False):
        _Reversing.__init__(self)
        if invert:
            open_line, close_line = close_line, open_line
        self.open_line = open_line
        self.close_line = close_line

    def _energise(self, out):
        if out > 0:
            self.open_line.drive(FULL, LEASE_MS)
        else:
            self.close_line.drive(FULL, LEASE_MS)

    def _off(self):
        self.open_line.safe()
        self.close_line.safe()


class HBridge(_Reversing):
    """An enable line, which energises the motor, and a direction line, which says which way.

    The direction line is a plain output: it changes only while the enable is off.
    """

    def __init__(self, enable, direction, invert=False):
        _Reversing.__init__(self)
        self.enable = enable
        self.dir_line = direction
        self.open_level = 0 if invert else 1

    def _direction(self, out):
        self.dir_line.value(self.open_level if out > 0 else 1 - self.open_level)

    def _energise(self, out):
        self.enable.drive(FULL, LEASE_MS)

    def _off(self):
        self.enable.safe()
