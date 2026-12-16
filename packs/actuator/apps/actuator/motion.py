# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

# Where the actuator is and which way to drive it (firmware/python/docs/Actuator.md 3).
# Plain Python, so the host tests run it as is: main.py feeds it the time, the limit
# inputs and the target, and applies the output it returns through drives.py.
#
# Position is 0 to 100 percent, 0 the closed (retracted, off) end. With no position
# feedback it is estimated from how long the drive ran, at 100 % per full stroke, from
# the last end it reached: by a limit input, or by running a whole stroke and a little
# more into the stop.
#
# Each tick turns the target into a goal: nothing (stay), an end (0 or 100), or a
# position between them. A goal that differs from the last starts a new move; a move
# ends when it arrives, and one that drives longer than the timeout trips the latch.

# pos_src: what the position rests on.
SRC_NONE = 0          # unknown: no end reached since start
SRC_LIMIT = 1         # at an end, its limit input made
SRC_TIMED = 2         # estimated from run time since an end
SRC_MEASURED = 3      # a feedback input (not in this version)

# motion
STOPPED = 0
OPENING = 1
CLOSING = 2
CALIBRATING = 3

# fault: why the drive is latched off.
FAULT_NONE = 0
FAULT_NOT_ARRIVED = 1   # a move drove for longer than the timeout
FAULT_LIMITS = 2        # both limit inputs made at once
FAULT_STOPPED = 3       # the stop command

# profile
ON_OFF = 0
POSITIONER = 1

# drive: how the actuator is wired (drives.py).
DRIVE_NONE = 0          # not set up: nothing is driven
DRIVE_SINGLE = 1        # one line energises it toward 100; a spring returns it to 0
DRIVE_PAIR = 2          # an open line and a close line
DRIVE_HBRIDGE = 3       # an enable and a direction line

# Alarm bits, as spec.json labels them.
ALM_NOT_ARRIVED = 0
ALM_LIMITS = 1
ALM_LOST_GATEWAY = 2
ALM_STOPPED = 3

# A move to an end with no limit input runs this much of a stroke past where the
# estimate puts the end, so the actuator is seated against its stop.
OVERRUN_PCT = 10

# Goals other than a position: no move at all.
_STAY = -1.0

_NAN = float("nan")


def _fault_alarm(fault):
    if fault == FAULT_NOT_ARRIVED:
        return 1 << ALM_NOT_ARRIVED
    if fault == FAULT_LIMITS:
        return 1 << ALM_LIMITS
    if fault == FAULT_STOPPED:
        return 1 << ALM_STOPPED
    return 0


def _sign(x):
    return 1 if x > 0 else -1 if x < 0 else 0


class Motion:
    """One actuator's position estimate, its move, and its fault latch.

    Configure with :meth:`configure`, then call :meth:`step` once a tick. What it knows
    is in attributes: ``pos``, ``src``, ``activity``, ``latch_cause``, ``latched``, ``move_count``,
    ``travel_meas_ms`` (0 until a calibration timed a stroke) and ``out``, the output to
    apply now: -1 drives toward 0, +1 toward 100, 0 drives nothing. A spring-return drive
    only ever gets 0 or +1.
    """

    def __init__(self):
        self.profile = ON_OFF
        self.drive = DRIVE_NONE
        self.invert = False
        self.limits = False
        self.travel_ms = 30000
        self.timeout_ms = 60000
        self.deadband = 2.0
        self.pos = _NAN
        self.src = SRC_NONE
        self.motion = STOPPED
        self.fault = FAULT_NONE
        self.latched = False
        self.moves = 0
        self.travel_meas_ms = 0
        self.out = 0
        self._goal = _STAY       # the goal of the move under way
        self._arrived = True
        self._drove = False      # it has driven since the move started
        self._out_ms = 0         # time with an output on, this move: what the timeout counts
        self._ran_ms = 0         # time the drive actually ran, this move
        self._seek_ms = 0        # how long a move to an end with no limit input runs
        self._cal = 0            # calibration: 0 none, 1 running to 0, 2 timing the run to 100

    def configure(self, profile, drive, limits, travel_ms, timeout_ms, deadband, invert=False):
        """Take the gateway's settings. A change of wiring or direction stops the move and
        forgets the position; one of wiring, limit inputs or stroke forgets the measured stroke."""
        limits = bool(limits)
        travel_ms = max(1, int(travel_ms))
        if drive != self.drive or invert != self.invert:
            self.forget_position()
            self._cal = 0
            self._goal = _STAY
            self._arrived = True
            self.out = 0
        if drive != self.drive or limits != self.limits or travel_ms != self.travel_ms:
            self.travel_meas_ms = 0
        self.profile = profile
        self.drive = drive
        self.invert = invert
        self.limits = limits
        self.travel_ms = travel_ms
        self.timeout_ms = max(1, int(timeout_ms))
        self.deadband = deadband

    def stroke_ms(self):
        """The full stroke the estimate uses: the one a calibration timed, else the configured one."""
        return self.travel_meas_ms or self.travel_ms

    def alarms(self):
        """The alarm bits the latch holds active."""
        return _fault_alarm(self.fault) if self.latched else 0

    def calibrating(self):
        return self._cal != 0

    # ------------------------------------------------------------ commands

    def trip(self, fault):
        """Stop now and latch off with ``latch_cause``; only :meth:`clear` lets it move again."""
        self.fault = fault
        self.latched = True
        self.out = 0
        self.motion = STOPPED
        self._cal = 0
        self._goal = _STAY
        self._arrived = True

    def clear(self):
        """Clear the latch. The position estimate stays as it was."""
        self.fault = FAULT_NONE
        self.latched = False

    def calibrate(self):
        """Run end to end once: to 0, then, with limit inputs wired, to 100, timing the stroke.

        The position is forgotten first: the run to 0 is a whole stroke and a little
        more, or until the closed limit makes. Refused (False) while latched or with no drive.
        """
        if self.latched or self.drive == DRIVE_NONE:
            return False
        self.forget_position()
        self._cal = 1
        self._goal = _STAY
        return True

    def forget_position(self):
        """The position is no longer known."""
        self.pos = _NAN
        self.src = SRC_NONE

    # ------------------------------------------------------------ one tick

    def step(self, dt_ms, ran, target, at_min, at_max):
        """Advance by ``dt_ms``, in which the drive ran ``ran`` (-1, 0, +1; a spring-return
        drive's +1 or 0), and return the output for the next tick.

        ``target`` is the wanted position, 0 to 100, or None to stay where it is.
        """
        self._advance(dt_ms, ran)
        if self.limits and at_min and at_max:
            if not (self.latched and self.fault == FAULT_LIMITS):
                self.trip(FAULT_LIMITS)
            return 0
        if self.limits and at_min:
            self.pos, self.src = 0.0, SRC_LIMIT
        elif self.limits and at_max:
            self.pos, self.src = 100.0, SRC_LIMIT
        if self.latched or self.drive == DRIVE_NONE:
            self.out = 0
            self.motion = STOPPED
            return 0
        goal = self._goal_now(target)
        if goal != self._goal:
            self._start(goal)
        out = self._drive(at_min, at_max)
        if self._cal and self._arrived:
            out = self._next_phase()
        self.out = out
        travel = (1 if out else -1) if self.drive == DRIVE_SINGLE else out
        if self._cal:
            self.motion = CALIBRATING
        elif self._arrived or travel == 0:
            self.motion = STOPPED
        else:
            self.motion = OPENING if travel > 0 else CLOSING
        if not self._arrived and self._out_ms > self.timeout_ms:
            self.trip(FAULT_NOT_ARRIVED)
            return 0
        return out

    def _advance(self, dt_ms, ran):
        travel = ran
        if self.drive == DRIVE_SINGLE:
            travel = 1 if ran else -1       # the spring returns it while the line is off
        if not self._arrived:
            if self.out or (self.drive == DRIVE_SINGLE and travel < 0):
                self._out_ms += dt_ms
            if travel:
                self._ran_ms += dt_ms
                self._drove = True
        if travel == 0 or self.src == SRC_NONE:
            return
        pos = self.pos + travel * 100.0 * dt_ms / self.stroke_ms()
        self.pos = 0.0 if pos < 0.0 else 100.0 if pos > 100.0 else pos
        self.src = SRC_TIMED

    def _goal_now(self, target):
        if self._cal == 1:
            return 0.0
        if self._cal == 2:
            return 100.0
        if self.drive == DRIVE_SINGLE:
            # a spring-return actuator cannot stay part way: off is closed
            return 100.0 if target is not None and target >= 50.0 else 0.0
        if target is None:
            return _STAY
        if self.profile == ON_OFF:
            return 100.0 if target >= 50.0 else 0.0
        if target <= 0.0 or self.src == SRC_NONE and target < 100.0:
            return 0.0                      # a position part way needs an end to count from
        return 100.0 if target >= 100.0 else target

    def _start(self, goal):
        self._goal = goal
        self.out = 0                        # each move chooses its own direction
        self._arrived = goal == _STAY
        self._drove = False
        self._out_ms = 0
        self._ran_ms = 0
        self._seek_ms = 0
        if goal == 0.0 or goal == 100.0:
            stroke = self.stroke_ms()
            if self.src == SRC_NONE:
                left = 100.0
            else:
                left = 100.0 - self.pos if goal else self.pos
            self._seek_ms = int(stroke * left / 100.0) + stroke * OVERRUN_PCT // 100

    def _arrive(self):
        if not self._arrived and self._drove:
            self.moves += 1
        self._arrived = True

    def _drive(self, at_min, at_max):
        goal = self._goal
        if goal == _STAY:
            return 0
        if goal == 0.0 or goal == 100.0:
            return self._to_end(goal > 0.0, at_min, at_max)
        return self._to_position(goal)

    def _to_end(self, up, at_min, at_max):
        toward = 1 if up else -1
        if not self._arrived:
            if self.limits:
                if at_max if up else at_min:
                    self._arrive()
            elif self._ran_ms >= self._seek_ms:
                self.pos, self.src = (100.0 if up else 0.0), SRC_TIMED
                self._arrive()
        if self.drive == DRIVE_SINGLE:
            return 1 if up else 0           # held energised to stay open
        return 0 if self._arrived else toward

    def _to_position(self, goal):
        if self.src == SRC_NONE:
            self._arrived = False           # waits for a calibration or an end
            self._out_ms = 0
            return 0
        err = goal - self.pos
        if self._arrived:
            # The estimate moves only while the drive runs, so an arrived move stays arrived:
            # a new target starts a new move. Restarting from the estimate's own overshoot
            # would hunt back and forth on a short stroke.
            return 0
        if self.out == 0:
            if -self.deadband <= err <= self.deadband:
                self._arrive()
                return 0
            return _sign(err)
        if err * self.out <= 0.0:           # reached or passed it
            self._arrive()
            return 0
        return self.out

    def _next_phase(self):
        if self._cal == 1 and self.limits:
            self._cal = 2
            self._start(100.0)
            return 1
        if self._cal == 2:
            self.travel_meas_ms = self._ran_ms
        self._cal = 0
        self._goal = _STAY
        return 0
