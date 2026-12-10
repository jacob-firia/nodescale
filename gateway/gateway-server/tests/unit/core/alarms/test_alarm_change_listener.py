# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests: an alarm transition invalidates the affected device's summary row.

An alarm firing, clearing or being acknowledged changes the device's alarm count
and the ``nodeStatus`` derived from it — with no poll involved, so the
poll-ingest trigger never sees it. A missing invalidation hands the next read
the pre-transition row, showing "3 alarms" beside "Normal".

The listener is bound to the one transition chokepoint rather than to each
transition site, so no transition can skip it.
"""

from __future__ import annotations

import pytest

from src.core.alarms.entities.alarm_state import AlarmState

pytestmark = pytest.mark.unit


def _make_alarm(
    node_id: str = "WP-TEST-1",
    alarm_id: int = 0,
    device_id: str | None = "AA:BB:CC:DD:EE:01",
) -> AlarmState:
    return AlarmState(
        node_id=node_id,
        alarm_id=alarm_id,
        causality="threshold",
        feature_set="envsns",
        device_id=device_id,
    )


class _Recorder:
    def __init__(self) -> None:
        self.calls: list[tuple[str, str | None]] = []

    def __call__(self, node_id: str, device_id: str | None) -> None:
        self.calls.append((node_id, device_id))


def _manager(**kwargs: object):  # type: ignore[no-untyped-def]
    from src.core.alarms.use_cases.alarm_manager import AlarmManager

    return AlarmManager(history_duration_hours=1, **kwargs)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    "event_type",
    ["alarm_triggered", "alarm_cleared", "alarm_acknowledged"],
)
def test_every_published_transition_notifies_the_listener(event_type: str) -> None:
    mgr = _manager()
    seen = _Recorder()
    mgr.set_change_listener(seen)

    mgr._publish_alarm_event(event_type, _make_alarm())

    assert seen.calls == [("WP-TEST-1", "AA:BB:CC:DD:EE:01")]


def test_an_alarm_without_a_mac_still_identifies_its_node() -> None:
    """The composition root falls back to a node lookup on a None device_id,
    so the listener must be told rather than skipped."""
    mgr = _manager()
    seen = _Recorder()
    mgr.set_change_listener(seen)

    mgr._publish_alarm_event("alarm_cleared", _make_alarm(device_id=None))

    assert seen.calls == [("WP-TEST-1", None)]


def test_a_listener_that_raises_does_not_take_out_the_alarm_path() -> None:
    """Invalidating a read model is bookkeeping; recording the alarm is not."""
    mgr = _manager()
    heard: list[str] = []
    mgr.add_transition_listener(lambda event_type, _alarm: heard.append(event_type))

    def _explode(_node_id: str, _device_id: str | None) -> None:
        raise RuntimeError("read model is down")

    mgr.set_change_listener(_explode)

    mgr._publish_alarm_event("alarm_triggered", _make_alarm())

    assert heard == ["alarm_triggered"], "the transition listeners must still hear it"


def test_a_registry_with_no_listener_behaves_as_before() -> None:
    mgr = _manager()
    mgr._publish_alarm_event("alarm_triggered", _make_alarm())  # must not raise


# ---------------------------------------------------------------------------
# The registry is what the composition root holds — it must propagate
# ---------------------------------------------------------------------------


def _registry(**kwargs: object):  # type: ignore[no-untyped-def]
    from src.core.alarms.use_cases.alarm_manager import AlarmRegistry

    return AlarmRegistry(history_duration_hours=1, **kwargs)  # type: ignore[arg-type]


def test_the_registry_accepts_a_listener() -> None:
    """The composition root holds an AlarmRegistry, not an AlarmManager. Wiring
    the listener to the manager alone crashed startup with AttributeError."""
    reg = _registry()
    reg.set_change_listener(_Recorder())  # must not raise


def test_a_manager_created_after_the_listener_still_gets_it() -> None:
    """Managers are per-node and created on first use, so almost every one
    is created *after* startup wiring. A listener applied only to the managers
    that existed at wiring time would reach none of them."""
    reg = _registry()
    seen = _Recorder()
    reg.set_change_listener(seen)

    mgr = reg.get_or_create("WP-LATE-1")
    mgr._publish_alarm_event("alarm_triggered", _make_alarm(node_id="WP-LATE-1"))

    assert seen.calls == [("WP-LATE-1", "AA:BB:CC:DD:EE:01")]


def test_a_manager_created_before_the_listener_gets_it_too() -> None:
    reg = _registry()
    mgr = reg.get_or_create("WP-EARLY-1")
    seen = _Recorder()

    reg.set_change_listener(seen)
    mgr._publish_alarm_event("alarm_cleared", _make_alarm(node_id="WP-EARLY-1"))

    assert seen.calls == [("WP-EARLY-1", "AA:BB:CC:DD:EE:01")]


def test_a_hydrated_manager_gets_the_listener() -> None:
    """register() is the transitional-hydration path; a manager arriving that
    way is as real as one the registry built itself."""
    reg = _registry()
    seen = _Recorder()
    reg.set_change_listener(seen)

    mgr = _manager()
    reg.register("WP-HYDRATED-1", mgr)
    mgr._publish_alarm_event("alarm_acknowledged", _make_alarm(node_id="WP-HYDRATED-1"))

    assert seen.calls == [("WP-HYDRATED-1", "AA:BB:CC:DD:EE:01")]
