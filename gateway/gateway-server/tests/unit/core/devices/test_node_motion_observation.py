# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The Node remembers how far its kind's motion value moved between polls.

A device kind names the reported property whose change shows movement
(``DeviceKind.motion_source``). Firmware may report it only past a deadband,
so the motion signal is the change in the accumulated value from one applied
poll to the next, refreshed once per applied poll by the aggregate:

- the first report has no baseline and no delta,
- a poll that carries no new value reads as a delta of 0.0, not as "unknown",
- a node reporting no kind's motion source has no motion.
"""

from __future__ import annotations

import pytest

from src.core.devices.node_domain import MotionObservation, Node
from src.core.devices.rules import device_classification as dc
from src.core.devices.rules.device_classification import CORE_DEVICE_KINDS, DeviceKind

pytestmark = pytest.mark.unit

#: A kind a pack might register whose devices report a dial position as they turn.
VALVE = DeviceKind("dial_valve", "valve", 10, motion_source=("valvedrv", "position"))


@pytest.fixture(autouse=True)
def valve_kind(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(dc, "_device_kinds", {k.kind: k for k in (*CORE_DEVICE_KINDS, VALVE)})


def _node_with_position(position: float, *, observed_at: float) -> Node:
    node = Node("aa:bb:cc:00:00:99")
    node.merge_feature_data("valvedrv", {"position": position})
    node.observe_motion(observed_at=observed_at)
    return node


def test_a_fresh_node_has_no_observation() -> None:
    assert Node("aa:bb:cc:00:00:98").motion == MotionObservation(
        prev_cur_ang=None, cur_ang=None, delta_deg=None, observed_at=None
    )


def test_the_second_report_yields_the_change_since_the_previous_poll() -> None:
    node = _node_with_position(10.0, observed_at=100.0)
    assert (node.motion.cur_ang, node.motion.delta_deg) == (10.0, None)

    node.merge_feature_data("valvedrv", {"position": 22.3})
    node.observe_motion(observed_at=160.0)

    assert node.motion.prev_cur_ang == 10.0
    assert node.motion.delta_deg == pytest.approx(12.3)
    assert node.motion.observed_at == 160.0


def test_a_poll_without_a_new_value_reads_as_unmoved() -> None:
    node = _node_with_position(10.0, observed_at=100.0)

    node.observe_motion(observed_at=160.0)

    assert node.motion.delta_deg == 0.0


def test_a_node_reporting_no_motion_source_stays_unobserved() -> None:
    node = Node("aa:bb:cc:00:00:97")
    node.merge_feature_data("envsns", {"temp": 21.0})

    node.observe_motion(observed_at=100.0)

    assert (node.motion.cur_ang, node.motion.delta_deg, node.motion.observed_at) == (None, None, 100.0)
