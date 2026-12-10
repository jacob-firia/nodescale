# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests: server-side consumers hear every alarm transition.

Cloud alarm telemetry and the counted-set telemetry subscribe to the
alarm manager directly. A consumer that stops hearing transitions stops telling
the cloud about alarms, so a listener that fails is logged at ERROR and costs
neither the alarm nor the listeners after it.
"""

from __future__ import annotations

import logging
from typing import Any

import pytest

from src.core.alarms.use_cases.alarm_manager import AlarmEvent, AlarmManager, AlarmRegistry

pytestmark = pytest.mark.unit


def _active(node_id: str = "node-1", alarm_id: int = 2) -> AlarmEvent:
    return AlarmEvent(
        node_id=node_id,
        alarm_id=alarm_id,
        is_active=True,
        causality="binary",
        event_type="alarm_active",
        feature_set="envsns",
        message=f"envsns alarm {alarm_id}",
    )


def _rtn(node_id: str = "node-1", alarm_id: int = 2) -> AlarmEvent:
    return AlarmEvent(
        node_id=node_id,
        alarm_id=alarm_id,
        is_active=False,
        causality="binary",
        event_type="alarm_rtn",
        feature_set="envsns",
    )


class _Recorder:
    """Records each call along with whether the alarm was still live then."""

    def __init__(self, manager_for: Any = None) -> None:
        self.calls: list[tuple[str, Any]] = []
        self.live: list[bool] = []
        self._manager_for = manager_for

    def __call__(self, event_type: str, alarm: Any) -> None:
        self.calls.append((event_type, alarm))
        if self._manager_for is not None:
            self.live.append(alarm.id in self._manager_for().alarms_by_id)


def _manager() -> AlarmManager:
    return AlarmManager(history_duration_hours=1)


def test_trip_clear_and_ack_each_reach_the_listener_with_the_live_alarm() -> None:
    mgr = _manager()
    seen = _Recorder(lambda: mgr)
    mgr.add_transition_listener(seen)

    mgr.process_alarm_events([_active()])
    alarm = mgr.active_alarms[("node-1", "envsns", 2)]
    mgr.process_alarm_events([_rtn()])
    mgr.acknowledge_alarm_by_id("node-1", alarm.id, "admin")

    assert [event_type for event_type, _ in seen.calls] == [
        "alarm_triggered",
        "alarm_cleared",
        "alarm_acknowledged",
    ]
    assert all(a is alarm for _, a in seen.calls)
    # The acknowledgement archives the alarm; its listeners run first.
    assert seen.live == [True, True, True]
    assert alarm.id not in mgr.alarms_by_id


def test_a_failing_listener_is_logged_loudly_and_costs_nothing_else(caplog: pytest.LogCaptureFixture) -> None:
    mgr = _manager()

    def _explode(_event_type: str, _alarm: Any) -> None:
        raise RuntimeError("emitter is broken")

    after = _Recorder()
    mgr.add_transition_listener(_explode)
    mgr.add_transition_listener(after)

    with caplog.at_level(logging.ERROR, logger="src.core.alarms.use_cases.alarm_manager"):
        mgr.process_alarm_events([_active()])

    assert ("node-1", "envsns", 2) in mgr.active_alarms, "the alarm itself must still be recorded"
    assert [event_type for event_type, _ in after.calls] == ["alarm_triggered"], "later listeners still run"
    failures = [r for r in caplog.records if r.levelno == logging.ERROR and "transition listener" in r.getMessage()]
    assert len(failures) == 1
    assert failures[0].exc_info is not None, "the traceback must be logged, not swallowed"


def test_adding_a_listener_twice_calls_it_once() -> None:
    mgr = _manager()
    seen = _Recorder()
    mgr.add_transition_listener(seen)
    mgr.add_transition_listener(seen)

    mgr.process_alarm_events([_active()])

    assert len(seen.calls) == 1


# ---------------------------------------------------------------------------
# The registry is what the composition root holds -- it must propagate
# ---------------------------------------------------------------------------


def test_the_registry_reaches_managers_created_before_and_after_the_listener() -> None:
    """Managers are per-node and made on first use, so nearly all of them
    are created after startup wiring."""
    registry = AlarmRegistry(history_duration_hours=1)
    early = registry.get_or_create("wp-early")
    seen = _Recorder()
    registry.add_transition_listener(seen)
    late = registry.get_or_create("wp-late")

    early.process_alarm_events([_active("wp-early")])
    late.process_alarm_events([_active("wp-late")])

    assert [alarm.node_id for _, alarm in seen.calls] == ["wp-early", "wp-late"]


def test_a_hydrated_manager_gets_the_registry_listeners() -> None:
    registry = AlarmRegistry(history_duration_hours=1)
    seen = _Recorder()
    registry.add_transition_listener(seen)

    hydrated = _manager()
    registry.register("wp-hydrated", hydrated)
    hydrated.process_alarm_events([_active("wp-hydrated")])

    assert [alarm.node_id for _, alarm in seen.calls] == ["wp-hydrated"]


def test_the_registry_lists_its_listeners_in_order() -> None:
    """The composition root checks this at startup to prove each consumer is wired."""
    registry = AlarmRegistry(history_duration_hours=1)
    first, second = _Recorder(), _Recorder()
    registry.add_transition_listener(first)
    registry.add_transition_listener(second)
    registry.add_transition_listener(first)

    assert registry.transition_listeners() == (first, second)
