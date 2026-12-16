# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The actuator application's logic (firmware/python/docs/Actuator.md), on the host:

    python3 -m pytest firmware/python/tests/test_actuator.py

motion.py, drives.py and intent.py import nothing from the node, so they run here as they are.
A small plant stands in for the actuator: it moves at 100 % per stroke while a drive runs it,
and makes its limit inputs at the ends.
"""

import math
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "..", "packs", "actuator", "apps", "actuator"))

import drives  # noqa: E402
import intent as it  # noqa: E402
import motion as m  # noqa: E402

TICK = 100


class Line:
    """A safe output: on only while its lease runs."""

    def __init__(self):
        self.duty = 0
        self.left = 0
        self.drives = 0

    def drive(self, value, lease_ms):
        self.duty, self.left = value, lease_ms
        self.drives += 1

    def safe(self):
        self.duty, self.left = 0, 0

    def tick(self, ms):
        self.left -= ms
        if self.left <= 0:
            self.duty = 0


class Pin:
    def __init__(self):
        self.level = 0
        self.changes = []

    def value(self, v):
        self.level = v
        self.changes.append(v)


class Plant:
    """The actuator itself: where it really is, and its limit inputs."""

    def __init__(self, pos=0.0, stroke_ms=10000, spring=False):
        self.pos, self.stroke_ms, self.spring = pos, stroke_ms, spring
        self.stuck = False

    def move(self, ran, ms):
        if self.spring and not ran:
            ran = -1
        if self.stuck or not ran:
            return
        self.pos = min(100.0, max(0.0, self.pos + ran * 100.0 * ms / self.stroke_ms))

    def at_min(self):
        return self.pos <= 0.0

    def at_max(self):
        return self.pos >= 100.0


def rig(drive=m.DRIVE_PAIR, profile=m.ON_OFF, limits=False, travel_ms=10000, timeout_ms=30000,
        deadband=2.0, plant=None):
    mot = m.Motion()
    mot.configure(profile, drive, limits, travel_ms, timeout_ms, deadband)
    return mot, plant or Plant(stroke_ms=travel_ms, spring=drive == m.DRIVE_SINGLE)


def run(mot, plant, target, seconds, limits=None):
    """Run the loop as main.py does, the drive's output reaching the plant each tick."""
    ran = 0
    for _ in range(int(seconds * 1000 / TICK)):
        plant.move(ran, TICK)
        wired = mot.limits if limits is None else limits
        out = mot.step(TICK, ran, target, wired and plant.at_min(), wired and plant.at_max())
        ran = out if mot.drive != m.DRIVE_SINGLE else (1 if out > 0 else 0)
    return ran


# ------------------------------------------------------------ on/off


def test_on_off_without_limits_runs_a_stroke_and_a_tenth_from_unknown_then_knows_the_end():
    mot, plant = rig()
    assert math.isnan(mot.pos) and mot.src == m.SRC_NONE
    run(mot, plant, 100.0, 10.5)
    assert mot.motion == m.OPENING and mot.out == 1
    run(mot, plant, 100.0, 1.0)
    assert mot.out == 0 and mot.motion == m.STOPPED
    assert mot.pos == 100.0 and mot.src == m.SRC_TIMED and mot.moves == 1
    assert plant.pos == 100.0


def test_on_off_takes_50_and_over_as_open():
    mot, plant = rig()
    run(mot, plant, 49.9, 12)
    assert mot.pos == 0.0
    run(mot, plant, 50.0, 12)
    assert mot.pos == 100.0 and mot.moves == 2


def test_on_off_with_limits_stops_on_the_limit():
    mot, plant = rig(limits=True)
    run(mot, plant, 100.0, 10.3)
    assert mot.out == 0 and mot.pos == 100.0 and mot.src == m.SRC_LIMIT and mot.moves == 1


def test_a_move_whose_limit_never_makes_trips_the_latch_at_the_timeout():
    mot, plant = rig(limits=True, timeout_ms=15000)
    plant.stuck = True
    run(mot, plant, 100.0, 15.0)
    assert not mot.latched
    run(mot, plant, 100.0, 0.3)
    assert mot.latched and mot.fault == m.FAULT_NOT_ARRIVED and mot.out == 0
    assert mot.alarms() == 1 << m.ALM_NOT_ARRIVED
    run(mot, plant, 0.0, 5)
    assert mot.out == 0, "latched: it stays off whatever the target"


def test_both_limits_made_trips_at_once():
    mot, _ = rig(limits=True)
    assert mot.step(TICK, 0, 100.0, True, True) == 0
    assert mot.latched and mot.fault == m.FAULT_LIMITS and mot.alarms() == 1 << m.ALM_LIMITS


def test_a_stop_latches_until_cleared_and_then_it_carries_on():
    mot, plant = rig()
    run(mot, plant, 100.0, 3)
    mot.trip(m.FAULT_STOPPED)
    held = plant.pos
    run(mot, plant, 100.0, 5)
    assert plant.pos == held and mot.motion == m.STOPPED
    assert mot.alarms() == 1 << m.ALM_STOPPED
    mot.clear()
    assert mot.alarms() == 0
    run(mot, plant, 100.0, 12)
    assert plant.pos == 100.0 and mot.pos == 100.0


def test_no_target_stays_where_it_is():
    mot, plant = rig()
    run(mot, plant, None, 5)
    assert plant.pos == 0.0 and mot.out == 0 and mot.motion == m.STOPPED


def test_no_drive_drives_nothing():
    mot, plant = rig(drive=m.DRIVE_NONE)
    assert run(mot, plant, 100.0, 3) == 0 and mot.out == 0


# ------------------------------------------------------------ positioner


def test_a_positioner_with_no_known_position_finds_the_closed_end_first():
    mot, plant = rig(profile=m.POSITIONER, plant=Plant(pos=60.0))
    run(mot, plant, 40.0, 1)
    assert mot.motion == m.CLOSING
    run(mot, plant, 40.0, 20)
    assert mot.src == m.SRC_TIMED and abs(mot.pos - 40.0) <= 1.0
    assert abs(plant.pos - 40.0) <= 1.0
    assert mot.moves == 2          # to the end, then to 40


def test_a_positioner_stops_at_the_setpoint_and_keeps_the_deadband():
    mot, plant = rig(profile=m.POSITIONER, limits=True)
    run(mot, plant, 0.0, 1)
    assert mot.src == m.SRC_LIMIT
    run(mot, plant, 30.0, 5)
    assert abs(mot.pos - 30.0) <= 1.0 and mot.out == 0
    moves = mot.moves
    run(mot, plant, 31.5, 2)       # inside the 2 % deadband: no move
    assert mot.moves == moves and mot.out == 0
    run(mot, plant, 20.0, 3)       # back down
    assert abs(plant.pos - 20.0) <= 1.0 and mot.moves == moves + 1


def test_a_positioner_turned_round_mid_move_goes_to_its_new_setpoint():
    mot, plant = rig(profile=m.POSITIONER, limits=True)
    run(mot, plant, 0.0, 1)
    ran = run(mot, plant, 80.0, 4)
    assert mot.out == 1 and 30.0 < plant.pos < 50.0
    for _ in range(80):
        plant.move(ran, TICK)
        ran = mot.step(TICK, ran, 30.0, plant.at_min(), plant.at_max())
    assert abs(plant.pos - 30.0) <= 1.0 and abs(mot.pos - 30.0) <= 1.0 and mot.out == 0


def test_a_positioner_to_an_end_seats_on_the_limit():
    mot, plant = rig(profile=m.POSITIONER, limits=True)
    run(mot, plant, 100.0, 11)
    assert mot.pos == 100.0 and mot.src == m.SRC_LIMIT and plant.pos == 100.0


# ------------------------------------------------------------ spring return


def test_spring_return_is_held_energised_open_with_no_timeout():
    mot, plant = rig(drive=m.DRIVE_SINGLE, limits=True, timeout_ms=15000)
    run(mot, plant, 100.0, 60)
    assert mot.out == 1 and not mot.latched and mot.pos == 100.0 and mot.motion == m.STOPPED
    assert mot.moves == 1


def test_spring_return_closes_with_the_line_off():
    mot, plant = rig(drive=m.DRIVE_SINGLE, limits=True, plant=Plant(pos=100.0, spring=True))
    run(mot, plant, 0.0, 11)
    assert mot.out == 0 and plant.pos == 0.0 and mot.pos == 0.0
    run(mot, plant, None, 3)
    assert mot.out == 0, "it cannot stay part way: no target is off, closed"


def test_spring_return_that_never_closes_trips():
    mot, plant = rig(drive=m.DRIVE_SINGLE, limits=True, timeout_ms=12000, plant=Plant(pos=100.0, spring=True))
    plant.stuck = True
    run(mot, plant, 0.0, 13)
    assert mot.latched and mot.fault == m.FAULT_NOT_ARRIVED


# ------------------------------------------------------------ calibration


def test_calibration_with_limits_times_the_stroke():
    mot, plant = rig(limits=True, travel_ms=20000, timeout_ms=60000, plant=Plant(pos=50.0, stroke_ms=12000))
    assert mot.calibrate()
    run(mot, plant, None, 1)
    assert mot.motion == m.CALIBRATING and mot.out == -1
    run(mot, plant, None, 6)       # at the closed end by now; on to the open one
    assert mot.motion == m.CALIBRATING and mot.out == 1
    run(mot, plant, None, 13)
    assert not mot.calibrating() and mot.out == 0
    assert abs(mot.travel_meas_ms - 12000) <= 2 * TICK
    assert mot.stroke_ms() == mot.travel_meas_ms


def test_calibration_without_limits_runs_to_the_closed_end_only():
    mot, plant = rig(plant=Plant(pos=70.0))
    mot.calibrate()
    run(mot, plant, None, 12)
    assert not mot.calibrating() and plant.pos == 0.0 and mot.pos == 0.0
    assert mot.travel_meas_ms == 0


def test_calibration_is_refused_while_latched():
    mot, _ = rig()
    mot.trip(m.FAULT_STOPPED)
    assert not mot.calibrate()


def test_a_short_stroke_positioner_does_not_hunt():
    mot, plant = rig(profile=m.POSITIONER, limits=True, travel_ms=1000, timeout_ms=5000, deadband=0.5)
    run(mot, plant, 0.0, 2)
    reversals, last = 0, 0
    for _ in range(600):           # a minute
        plant.move(mot.out, TICK)
        out = mot.step(TICK, mot.out, 45.0, plant.at_min(), plant.at_max())   # between two ticks' steps
        if out and last and out != last:
            reversals += 1
        last = out or last
    assert reversals == 0 and mot.out == 0 and abs(plant.pos - 45.0) <= 10.0


def test_a_change_of_direction_stops_the_move_and_forgets_the_position():
    mot, plant = rig()
    run(mot, plant, 100.0, 3)
    assert mot.out == 1
    mot.configure(m.ON_OFF, m.DRIVE_PAIR, False, 10000, 30000, 2.0, invert=True)
    assert mot.out == 0 and mot.src == m.SRC_NONE


def test_a_change_of_stroke_or_wiring_forgets_the_measured_stroke():
    mot, plant = rig(limits=True, travel_ms=20000, timeout_ms=60000, plant=Plant(stroke_ms=12000))
    mot.calibrate()
    run(mot, plant, None, 15)
    assert mot.travel_meas_ms
    mot.configure(m.ON_OFF, m.DRIVE_PAIR, True, 20000, 60000, 2.0)
    assert mot.travel_meas_ms, "the same settings keep it"
    mot.configure(m.ON_OFF, m.DRIVE_PAIR, True, 15000, 60000, 2.0)
    assert mot.travel_meas_ms == 0 and mot.stroke_ms() == 15000


def test_a_change_of_drive_forgets_the_position():
    mot, plant = rig()
    run(mot, plant, 100.0, 12)
    mot.configure(m.ON_OFF, m.DRIVE_HBRIDGE, False, 10000, 30000, 2.0)
    assert mot.src == m.SRC_NONE


# ------------------------------------------------------------ drives


def settled(d):
    """A new drive, once its first dead time has run."""
    for _ in range(drives.DEAD_MS // TICK + 1):     # its first tick counts from itself
        d.apply(0, TICK)
    return d


def test_a_new_drive_waits_the_dead_time_before_it_energises():
    a, b = Line(), Line()
    d = drives.Pair(a, b)
    # The first tick's time passed before the drive was made: the dead time starts there.
    assert [d.apply(1, TICK) for _ in range(4)] == [0, 0, 1, 1]


def test_a_new_spring_return_drive_waits_the_dead_time_too():
    line = Line()
    d = drives.Single(line)
    assert [d.apply(1, TICK) for _ in range(4)] == [0, 0, 1, 1] and line.duty
    d.apply(0, TICK)
    assert line.duty == 0
    assert d.apply(1, TICK) == 0, "off, then on again: the dead time again"


def test_a_pair_never_energises_both_and_waits_the_dead_time_to_reverse():
    a, b = Line(), Line()
    d = settled(drives.Pair(a, b))
    assert d.apply(1, TICK) == 1 and a.duty and not b.duty
    assert d.apply(-1, TICK) == 0 and not a.duty and not b.duty
    ran = [d.apply(-1, TICK) for _ in range(3)]
    assert ran == [0, -1, -1] and b.duty and not a.duty
    assert d.apply(0, TICK) == 0 and not a.duty and not b.duty


def test_a_pair_inverted_swaps_its_lines():
    a, b = Line(), Line()
    settled(drives.Pair(a, b, invert=True)).apply(1, TICK)
    assert b.duty and not a.duty


def test_an_hbridge_changes_direction_only_with_the_enable_off():
    en, direction = Line(), Pin()
    d = settled(drives.HBridge(en, direction))
    d.apply(1, TICK)
    assert direction.level == 1 and en.duty
    for _ in range(3):
        d.apply(-1, TICK)
        if direction.changes[-1] == 0:
            break
    assert direction.changes == [1, 0]
    assert en.duty, "energised again only after the dead time"
    inverted = settled(drives.HBridge(Line(), Pin(), invert=True))
    inverted.apply(1, TICK)
    assert inverted.dir_line.level == 0


def test_every_tick_renews_the_lease_so_a_stalled_loop_lets_go():
    line = Line()
    d = settled(drives.Single(line))
    for _ in range(5):
        d.apply(1, TICK)
        line.tick(TICK)
    assert line.duty and line.drives == 5
    for _ in range(drives.LEASE_MS // TICK):
        line.tick(TICK)            # the loop has stopped: nothing renews it
    assert line.duty == 0


# ------------------------------------------------------------ intent


def test_at_start_up_stay_holds_until_the_gateway_is_heard():
    aim = it.Intent(it.BOOT_STAY)
    assert aim.target(40.0, it.LOST_KEEP, False) is None and aim.override == it.BOOT
    aim.heard()
    assert aim.target(40.0, it.LOST_KEEP, False) == 40.0 and aim.override == it.FOLLOW
    assert aim.target(40.0, it.LOST_KEEP, True) == 40.0, "the rule does not come back"


@pytest.mark.parametrize(("rule", "want"), [(it.BOOT_TO_0, 0.0), (it.BOOT_TO_100, 100.0), (it.BOOT_FOLLOW, 40.0)])
def test_the_other_start_up_rules(rule, want):
    assert it.Intent(rule).target(40.0, it.LOST_KEEP, False) == want


def test_a_lost_gateway_rule_wins_while_lost_then_the_setpoint_again():
    aim = it.Intent(it.BOOT_FOLLOW)
    assert aim.target(40.0, it.LOST_TO_0, True) == 0.0 and aim.override == it.LOST
    assert aim.target(40.0, it.LOST_TO_0, False) == 40.0 and aim.override == it.FOLLOW
    assert aim.target(40.0, it.LOST_KEEP, True) == 40.0


def test_lost_needs_a_limit_and_both_paths_silent_past_it():
    assert not it.lost(10 ** 6, 0)
    assert not it.lost(30000, 30)
    assert it.lost(30001, 30)


def test_a_setpoint_is_refused_while_latched_or_out_of_range():
    assert it.check_setpoint(50.0, False) is None
    assert it.check_setpoint(50.0, True) == it.REFUSED_LATCHED
    assert it.check_setpoint(100.5, False) == it.REFUSED_RANGE
    assert it.check_setpoint(float("nan"), False) == it.REFUSED_RANGE


def test_a_configuration_is_taken_only_whole_and_sound():
    ok = (m.POSITIONER, m.DRIVE_PAIR, 1, 30.0, 60, 2.0)
    assert it.check_config(*ok) is None
    assert it.check_config(m.POSITIONER, m.DRIVE_SINGLE, 1, 30.0, 60, 2.0) == it.REFUSED_SPRING
    assert it.check_config(m.ON_OFF, m.DRIVE_PAIR, 0, 30.0, 33, 2.0) == it.REFUSED_TIMEOUT
    assert it.check_config(m.ON_OFF, 9, 0, 30.0, 60, 2.0) == it.REFUSED_VALUE
    assert it.check_config(m.ON_OFF, m.DRIVE_PAIR, 0, 0.0, 60, 2.0) == it.REFUSED_VALUE
