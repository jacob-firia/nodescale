# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests: RTN edge detection in AlarmManager._handle_rtn_alarm.

Firmware re-reports its rtn bitmask on every poll (~5s), so `alarm_rtn`
events repeat for as long as the bit stays set. Only the ACTIVE→RTN *edge*
is a transition: without the guard, every repeat would re-announce
`alarm_cleared` (spamming the alarm_event emitter → one rtn
envelope per poll on the cloud rail) and refresh `rtn_at`
(inflating history's duration_seconds).
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from src.core.alarms.use_cases.alarm_manager import AlarmEvent, AlarmManager

if TYPE_CHECKING:
    from src.core.alarms.entities.alarm_state import AlarmState

pytestmark = pytest.mark.unit


class _Transitions:
    """A transition listener that records every announced transition."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, AlarmState]] = []

    def __call__(self, event_type: str, alarm: AlarmState) -> None:
        self.calls.append((event_type, alarm))

    def cleared_count(self) -> int:
        return sum(1 for event_type, _ in self.calls if event_type == "alarm_cleared")


def _trip(node_id: str = "node-1", feature_set: str = "envsns", alarm_id: int = 10) -> AlarmEvent:
    return AlarmEvent(
        node_id=node_id,
        alarm_id=alarm_id,
        is_active=True,
        causality="binary",
        event_type="alarm_active",
        feature_set=feature_set,
        message="Open loop: actuator driven but no position change",
    )


def _rtn(node_id: str = "node-1", feature_set: str = "envsns", alarm_id: int = 10) -> AlarmEvent:
    return AlarmEvent(
        node_id=node_id,
        alarm_id=alarm_id,
        is_active=False,
        causality="binary",
        event_type="alarm_rtn",
        feature_set=feature_set,
    )


def _manager(bus: _Transitions) -> AlarmManager:
    mgr = AlarmManager(history_duration_hours=24)
    mgr.add_transition_listener(bus)
    return mgr


def test_first_rtn_publishes_alarm_cleared_once() -> None:
    bus = _Transitions()
    mgr = _manager(bus)
    mgr.process_alarm_events([_trip()])
    mgr.process_alarm_events([_rtn()])
    assert bus.cleared_count() == 1


def test_repeated_rtn_reports_do_not_republish() -> None:
    """The poll-cycle re-report storm: N rtn events for one edge = ONE publish."""
    bus = _Transitions()
    mgr = _manager(bus)
    mgr.process_alarm_events([_trip()])
    for _ in range(10):
        mgr.process_alarm_events([_rtn()])
    assert bus.cleared_count() == 1


def test_repeated_rtn_does_not_refresh_rtn_at() -> None:
    """rtn_at is the moment of the ACTIVE→RTN edge, not the latest re-report."""
    bus = _Transitions()
    mgr = _manager(bus)
    mgr.process_alarm_events([_trip()])
    mgr.process_alarm_events([_rtn()])
    key = ("node-1", "envsns", 10)
    first_rtn_at = mgr.active_alarms[key].rtn_at
    assert first_rtn_at is not None
    mgr.process_alarm_events([_rtn()])
    assert mgr.active_alarms[key].rtn_at == first_rtn_at


def test_retrip_after_rtn_re_arms_the_edge() -> None:
    """trip → rtn → re-trip → rtn is two genuine edges → two publishes."""
    bus = _Transitions()
    mgr = _manager(bus)
    mgr.process_alarm_events([_trip()])
    mgr.process_alarm_events([_rtn()])
    mgr.process_alarm_events([_trip()])  # re-trigger clears returned_to_normal
    mgr.process_alarm_events([_rtn()])
    assert bus.cleared_count() == 2


def test_repeat_rtn_still_archives_acked_alarm() -> None:
    """Defensive janitor: an acked+RTN alarm lingering in active_alarms is
    archived by a repeat rtn report (ack normally archives immediately, so
    this state only arises if that path was bypassed)."""
    bus = _Transitions()
    mgr = _manager(bus)
    mgr.process_alarm_events([_trip()])
    mgr.process_alarm_events([_rtn()])
    key = ("node-1", "envsns", 10)
    mgr.active_alarms[key].acknowledge("test:direct")  # bypass the archiving ack path
    mgr.process_alarm_events([_rtn()])
    assert key not in mgr.active_alarms
    assert bus.cleared_count() == 1  # janitor archives without re-announcing
