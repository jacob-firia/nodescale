# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The actuator application's main.py, unchanged, on the laptop fakes: the gateway's side of it.

A plant stands in for the actuator: it moves at 100 % per stroke while a line drives it, and
makes the limit inputs at the ends, so the application's own wiring of outputs and inputs runs.
Its motion logic is tested on its own in firmware/python/tests/test_actuator.py.
"""

import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "src"))

from nodescale_sdk.fakes import board  # noqa: E402
from nodescale_sdk.testing import Node  # noqa: E402

ACTUATOR = os.path.join(os.path.dirname(os.path.dirname(HERE)), "..", "..", "packs", "actuator", "apps", "actuator")
SET = "actuator"
PAIR, HBRIDGE = 2, 3                # drive
TO_GROUND = 1                       # limits
NOT_ARRIVED, LIMITS, LOST, STOPPED = 0, 1, 2, 3     # alarm bits
REFUSED_LATCHED, REFUSED_SPRING = 1, 3


class Plant:
    def __init__(self, node, pos=0.0, full_stroke=10.0):
        self.node, self.pos, self.full_stroke = node, pos, full_stroke

    def line(self, pin):
        held = [o for o in self.node.outputs if o._pin == pin]
        return held[-1].value() if held else 0

    def run(self, seconds, hbridge=False):
        for _ in range(round(seconds * 10)):
            self.node.run_for(0.1)
            if hbridge:
                on = self.line(board.MB1_PWM)
                way = 1 if self.node.pins[board.MB1_RST]["value"] else -1
                ran = way if on else 0
            else:
                ran = (1 if self.line(board.MB1_PWM) else 0) - (1 if self.line(board.MB1_RST) else 0)
            self.pos = min(100.0, max(0.0, self.pos + ran * 10.0 / self.full_stroke))
            self.node.set_pin(board.MB1_INT, 0 if self.pos <= 0.0 else 1)    # switches to ground
            self.node.set_pin(board.MB1_CS, 0 if self.pos >= 100.0 else 1)


@pytest.fixture
def make_node():
    made = []

    def make():
        made.append(Node(ACTUATOR))
        return made[-1]

    yield make
    for n in made:
        n.close()


@pytest.fixture
def node(make_node):
    return make_node()


def commission(node, drive=PAIR, limits=TO_GROUND, **settings):
    node.start()
    node.write(SET, "wiring", drive)
    node.write(SET, "limits", limits)
    node.write(SET, "travel_s", 10.0)
    node.write(SET, "move_limit_s", 30)
    for name, value in settings.items():
        node.write(SET, name, value)
    plant = Plant(node)
    plant.run(0.3)
    return plant


def test_it_starts_still_with_its_position_unknown(node):
    node.net_registered = False                 # a node just started: no gateway yet
    node.start()
    node.run_for(2)
    assert node.read(SET, "activity") == 0 and node.read(SET, "pos_src") == 0
    assert node.read(SET, "pos") != node.read(SET, "pos"), "NaN: unknown, not closed"
    assert node.read(SET, "override") == 1, "the start-up rule (stay) holds until the gateway is heard"
    assert node.outputs == [], "no drive set up: no line declared"
    node.net_up()
    node.run_for(0.3)
    assert node.read(SET, "override") == 0


def test_the_start_up_rule_ends_on_any_gateway_write(node):
    node.net_registered = False
    node.start()
    node.run_for(1)
    node.write(SET, "deadband", 3.0)
    node.run_for(0.3)
    assert node.read(SET, "override") == 0


def test_a_change_to_spring_return_mid_move_waits_the_dead_time(node):
    plant = commission(node)
    node.write(SET, "setpoint", 100.0)
    plant.run(3)
    assert plant.line(board.MB1_PWM)
    node.write(SET, "wiring", 1)
    node.run_for(0.1)
    assert plant.line(board.MB1_PWM) == 0 and plant.line(board.MB1_RST) == 0
    node.run_for(0.1)
    assert plant.line(board.MB1_PWM) == 0, "still within the dead time"
    node.run_for(0.2)
    assert plant.line(board.MB1_PWM), "energised again, after it"


def test_a_setpoint_opens_it_to_the_open_limit(node):
    plant = commission(node)
    assert node.read(SET, "at_min") is True and node.read(SET, "pos") == 0.0
    node.write(SET, "setpoint", 100.0)
    plant.run(3)
    assert node.read(SET, "activity") == 1 and node.read(SET, "override") == 0
    plant.run(9)
    assert plant.pos == 100.0 and node.read(SET, "at_max") is True
    assert node.read(SET, "pos") == 100.0 and node.read(SET, "pos_src") == 1
    assert node.read(SET, "activity") == 0 and node.read(SET, "move_count") == 1
    assert plant.line(board.MB1_PWM) == 0 and plant.line(board.MB1_RST) == 0


def test_stop_latches_refuses_setpoints_and_fault_clear_lets_it_go(node):
    plant = commission(node)
    node.write(SET, "setpoint", 100.0)
    plant.run(3)
    node.write(SET, "stop", True)
    plant.run(0.5)
    assert node.read(SET, "stop") is False, "the command is reset once acted on"
    assert node.read(SET, "latched") is True and node.read(SET, "latch_cause") == 3
    assert node.alarms(SET)[0] == {STOPPED}
    held = plant.pos
    node.write(SET, "setpoint", 0.0)
    plant.run(2)
    assert node.read(SET, "setpoint") == 100.0 and plant.pos == held
    refusals = node.dm.by_name(SET).refusals
    assert refusals[-1][0] == REFUSED_LATCHED

    node.write(SET, "fault_clear", True)
    plant.run(0.5)
    assert node.read(SET, "latched") is False and node.read(SET, "fault_clear") is False
    assert node.alarms(SET)[:2] == (set(), {STOPPED})
    node.ack(SET, STOPPED)
    node.write(SET, "setpoint", 0.0)            # the same value, refused before: asked again
    plant.run(12)
    assert node.read(SET, "setpoint") == 0.0 and plant.pos == 0.0


def test_a_move_that_never_arrives_latches_and_alarms(node):
    plant = commission(node, move_limit_s=12)
    node.write(SET, "setpoint", 100.0)
    plant.full_stroke = 1e9                        # stuck
    plant.run(13)
    assert node.read(SET, "latched") is True and node.read(SET, "latch_cause") == 1
    assert node.alarms(SET)[0] == {NOT_ARRIVED}
    assert plant.line(board.MB1_PWM) == 0


def test_a_spring_return_positioner_is_refused_whole(node):
    commission(node)
    node.write(SET, "wiring", 1)
    node.write(SET, "profile", 1)
    node.run_for(0.2)
    assert node.read(SET, "profile") == 0
    assert node.dm.by_name(SET).refusals[-1][0] == REFUSED_SPRING


def test_a_lost_gateway_goes_to_its_rule_and_back_to_the_setpoint(node):
    plant = commission(node, silence_s=5, silence_do=1)
    node.write(SET, "setpoint", 100.0)
    plant.run(12)
    assert plant.pos == 100.0
    node.gateway_silent()
    plant.run(5)
    assert node.read(SET, "override") == 0
    plant.run(1)
    assert node.read(SET, "override") == 2 and node.read(SET, "activity") == 2
    assert LOST in node.alarms(SET)[0]
    plant.run(11)
    assert plant.pos == 0.0
    node.net_up()
    plant.run(12)
    assert node.read(SET, "override") == 0 and plant.pos == 100.0
    assert node.alarms(SET)[:2] == (set(), {LOST})


def test_an_hbridge_sets_its_direction_with_the_enable_off(node):
    plant = commission(node, drive=HBRIDGE)
    node.write(SET, "setpoint", 100.0)
    plant.run(12, hbridge=True)
    assert plant.pos == 100.0 and node.pins[board.MB1_RST]["value"] == 1
    node.write(SET, "setpoint", 0.0)
    plant.run(12, hbridge=True)
    assert plant.pos == 0.0 and node.pins[board.MB1_RST]["value"] == 0
    assert node.read(SET, "move_count") == 2


def test_a_latch_outlives_a_reboot_and_fault_clear_ends_it(make_node):
    first = make_node()
    plant = commission(first, move_limit_s=12)
    first.write(SET, "setpoint", 100.0)
    plant.full_stroke = 1e9                        # stuck
    plant.run(13)
    assert first.read(SET, "latched") is True
    assert first.nv == {0: bytes((1,))}         # the cause, did not arrive, in the store

    again = make_node()                         # a reboot: the data model starts afresh
    again.nv = dict(first.nv)
    again.start()
    again.run_for(0.5)
    assert again.read(SET, "latched") is True and again.read(SET, "latch_cause") == 1
    again.write(SET, "fault_clear", True)
    again.run_for(0.5)
    assert again.read(SET, "latched") is False and again.nv == {}


def test_a_limit_input_that_glitches_for_one_tick_does_not_trip(node):
    plant = commission(node)
    node.set_pin(board.MB1_CS, 0)               # the open limit reads made, with the closed one
    node.run_for(0.1)
    node.set_pin(board.MB1_CS, 1)
    plant.run(1)
    assert node.read(SET, "latched") is False
    node.set_pin(board.MB1_CS, 0)
    node.run_for(0.3)
    assert node.read(SET, "latched") is True and node.read(SET, "latch_cause") == 2


def test_leaving_the_hbridge_releases_its_direction_line(node):
    commission(node, wiring=HBRIDGE)
    assert node.pins[board.MB1_RST]["mode"] == 1
    node.write(SET, "wiring", 1)
    node.run_for(0.3)
    assert node.pins[board.MB1_RST]["mode"] == 0


def test_its_console_command(node):
    commission(node)
    assert node.cli("act").startswith("pos=0.0 src=1 activity=0 latch_cause=0 latched=False")
