# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for AlarmEventTelemetryEmitter.

Drives a real AlarmRegistry + emitter so the whole domain→listener→emitter path
is exercised: one telemetry.alarm_event envelope per transition, pre-derived
severity + label + subsystem, plus the boot snapshot and the registration guard.
The emitter listens to the alarm registry directly.
"""

from __future__ import annotations

import logging
from datetime import datetime
from types import SimpleNamespace
from typing import TYPE_CHECKING, Any

import pytest

from src.core.alarms.use_cases.alarm_manager import AlarmEvent, AlarmRegistry
from src.core.shared import clock as gateway_clock
from src.infrastructure.tasks.telemetry_emitters import AlarmEventTelemetryEmitter

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator

pytestmark = pytest.mark.unit

_LOGGER = "telemetry.alarm_event"


def _wire(
    config_cache: Any = None, in_scope: Callable[[str], bool] | None = None
) -> tuple[AlarmRegistry, AlarmEventTelemetryEmitter]:
    registry = AlarmRegistry(history_duration_hours=24, config_cache=config_cache)
    emitter = AlarmEventTelemetryEmitter(registry, in_scope=in_scope)
    emitter.register()
    return registry, emitter


def _events(caplog: pytest.LogCaptureFixture) -> list[dict[str, Any]]:
    return [r.msg["data"] for r in caplog.records if r.name == _LOGGER]  # type: ignore[index]


def _active(node_id: str, feature_set: str, alarm_id: int, **kw: Any) -> AlarmEvent:
    return AlarmEvent(
        node_id=node_id,
        alarm_id=alarm_id,
        is_active=True,
        causality=kw.pop("causality", "binary"),
        event_type="alarm_active",
        feature_set=feature_set,
        message=kw.pop("message", f"{feature_set} alarm {alarm_id}"),
        **kw,
    )


def _rtn(node_id: str, feature_set: str, alarm_id: int, **kw: Any) -> AlarmEvent:
    return AlarmEvent(
        node_id=node_id,
        alarm_id=alarm_id,
        is_active=False,
        causality="binary",
        event_type="alarm_rtn",
        feature_set=feature_set,
        **kw,
    )


class TestRegistration:
    def test_register_puts_the_listener_on_the_registry(self) -> None:
        registry, emitter = _wire()
        assert registry.transition_listeners() == (emitter.on_transition,)

    def test_register_returns_true(self) -> None:
        registry = AlarmRegistry(history_duration_hours=24)
        assert AlarmEventTelemetryEmitter(registry).register() is True

    def test_a_registry_that_drops_the_listener_fails_the_check(self) -> None:
        """The composition root logs an error on False: no alarm lines would go out."""

        class _DeafRegistry:
            def add_transition_listener(self, _listener: Any) -> None:
                pass

            def transition_listeners(self) -> tuple[Any, ...]:
                return ()

            def all_managers(self) -> dict[str, Any]:
                return {}

        assert AlarmEventTelemetryEmitter(_DeafRegistry()).register() is False


class TestTransitions:
    def test_trip_names_the_device(self, caplog: pytest.LogCaptureFixture) -> None:
        """The cloud has no roster of its own; the envelope carries the name."""
        caplog.set_level(logging.INFO, logger=_LOGGER)
        registry = AlarmRegistry(history_duration_hours=24, config_cache=None)
        AlarmEventTelemetryEmitter(registry, identity=lambda wid: (wid, "B-07")).register()
        registry.get_or_create("node-1").process_alarm_events([_active("node-1", "envsns", 2)])

        (e,) = _events(caplog)
        assert e["device_name"] == "B-07"

    def test_trip_without_a_lookup_ships_no_name(self, caplog: pytest.LogCaptureFixture) -> None:
        caplog.set_level(logging.INFO, logger=_LOGGER)
        registry, _emitter = _wire()
        registry.get_or_create("node-1").process_alarm_events([_active("node-1", "envsns", 2)])

        (e,) = _events(caplog)
        assert e["device_name"] is None

    def test_a_line_that_cannot_be_built_is_logged_as_an_error(self, caplog: pytest.LogCaptureFixture) -> None:
        """A lost alarm line is a lost cloud notification: it is reported with its
        traceback, never dropped quietly, and the alarm itself still records."""

        def identity(_node_id: str) -> tuple[str | None, str | None]:
            raise RuntimeError("identity lookup failed")

        registry = AlarmRegistry(history_duration_hours=24)
        AlarmEventTelemetryEmitter(registry, identity=identity).register()
        with caplog.at_level(logging.ERROR, logger="src.core.alarms.use_cases.alarm_manager"):
            registry.get_or_create("node-1").process_alarm_events([_active("node-1", "envsns", 2)])

        errors = [r for r in caplog.records if r.levelno == logging.ERROR]
        assert len(errors) == 1
        assert errors[0].exc_info is not None
        assert ("node-1", "envsns", 2) in registry.get_or_create("node-1").active_alarms

    def test_rtn_emits_rtn_transition(self, caplog: pytest.LogCaptureFixture) -> None:
        registry, _emitter = _wire()
        mgr = registry.get_or_create("node-1")
        mgr.process_alarm_events([_active("node-1", "envsns", 2)])
        caplog.clear()
        caplog.set_level(logging.INFO, logger=_LOGGER)
        mgr.process_alarm_events([_rtn("node-1", "envsns", 2)])

        events = _events(caplog)
        assert len(events) == 1
        assert events[0]["transition"] == "rtn"

    def test_retrip_after_clear(self, caplog: pytest.LogCaptureFixture) -> None:
        registry, _emitter = _wire()
        mgr = registry.get_or_create("node-1")
        mgr.process_alarm_events([_active("node-1", "envsns", 2)])
        mgr.process_alarm_events([_rtn("node-1", "envsns", 2)])
        caplog.clear()
        caplog.set_level(logging.INFO, logger=_LOGGER)
        mgr.process_alarm_events([_active("node-1", "envsns", 2)])

        events = _events(caplog)
        assert len(events) == 1
        assert events[0]["transition"] == "retrip"
        assert events[0]["occurrence_count"] == 2

    def test_recovered_then_retrigger_first_signal_is_trip(self, caplog: pytest.LogCaptureFixture) -> None:
        """An alarm born as *recovered* (RTN with no prior ACTIVE) reaches the cloud
        only as an ``rtn`` — the fault came and went inside one poll gap, and that
        cleared state is the first and only thing the gateway knows. An rtn does not
        seed the severity cache, so when the alarm later re-triggers the cloud is
        seeing this key active for the first time: the emitter reports `trip`, not
        a `retrip` that dangles with no antecedent. occurrence_count is still
        surfaced truthfully."""
        registry, _emitter = _wire()
        mgr = registry.get_or_create("node-1")
        caplog.set_level(logging.INFO, logger=_LOGGER)
        # RTN with no prior ACTIVE → recovered alarm, published as alarm_cleared.
        mgr.process_alarm_events([_rtn("node-1", "envsns", 2)])
        # Re-trigger the recovered alarm: occurrence_count 1→2, but no prior trip for this key.
        mgr.process_alarm_events([_active("node-1", "envsns", 2, message="Sensor board not responding")])

        events = _events(caplog)
        assert [e["transition"] for e in events] == ["rtn", "trip"]
        assert events[0]["occurrence_count"] == 1
        assert events[1]["occurrence_count"] == 2

    def test_escalation_derived_when_severity_rises(self) -> None:
        """Escalation = a re-trigger whose live severity exceeds the last emitted
        severity for that key. Tested here at the derivation level in isolation
        (a hand-built alarm with a risen current_value); the end-to-end pipeline
        proof that the AlarmManager now surfaces the risen magnitude ON the
        re-trip is `test_escalation_emitted_through_full_pipeline` below."""
        _registry, emitter = _wire()
        key = ("node-1", "envsns", 0)
        emitter._severity_by_key[key] = "warning"  # prior emitted severity
        risen = SimpleNamespace(
            node_id="node-1",
            feature_set="envsns",
            alarm_id=0,
            alarm_type="high_temperature",
            threshold_trip=80.0,
            current_value=95.0,
            trip_value=95.0,
            occurrence_count=2,
        )
        assert emitter._classify_trigger(risen) == "escalation"
        assert emitter._severity_by_key[key] == "critical"

    def test_retrip_not_escalation_when_severity_unchanged(self) -> None:
        _registry, emitter = _wire()
        key = ("node-1", "envsns", 0)
        emitter._severity_by_key[key] = "warning"
        same = SimpleNamespace(
            node_id="node-1",
            feature_set="envsns",
            alarm_id=0,
            alarm_type="high_temperature",
            threshold_trip=80.0,
            current_value=87.0,
            trip_value=87.0,
            occurrence_count=2,
        )
        assert emitter._classify_trigger(same) == "retrip"

    def test_first_trip_is_not_escalation(self) -> None:
        _registry, emitter = _wire()
        fresh = SimpleNamespace(
            node_id="node-1",
            feature_set="envsns",
            alarm_id=4,
            alarm_type="sensor_failure",
            threshold_trip=None,
            current_value=None,
            trip_value=None,
            occurrence_count=1,
        )
        assert emitter._classify_trigger(fresh) == "trip"

    def test_ack_emits_ack_transition(self, caplog: pytest.LogCaptureFixture) -> None:
        registry, _emitter = _wire()
        mgr = registry.get_or_create("node-1")
        mgr.process_alarm_events([_active("node-1", "envsns", 2)])
        mgr.process_alarm_events([_rtn("node-1", "envsns", 2)])
        alarm = mgr.active_alarms[("node-1", "envsns", 2)]
        caplog.clear()
        caplog.set_level(logging.INFO, logger=_LOGGER)
        mgr.acknowledge_alarm_by_id("node-1", alarm.id, "admin")

        events = _events(caplog)
        assert len(events) == 1
        assert events[0]["transition"] == "ack"

    def test_sensor_error_flag_set(self, caplog: pytest.LogCaptureFixture) -> None:
        caplog.set_level(logging.INFO, logger=_LOGGER)
        registry, _emitter = _wire()
        mgr = registry.get_or_create("node-1")
        mgr.process_alarm_events(
            [_active("node-1", "envsns", 3, causality="sensor_error", message="Sensor error: temperature probe")]
        )
        events = _events(caplog)
        assert len(events) == 1
        assert events[0]["sensor_error"] is True
        assert events[0]["transition"] == "trip"


class TestBootSnapshot:
    def test_rtn_alarm_not_snapshotted(self, caplog: pytest.LogCaptureFixture) -> None:
        registry = AlarmRegistry(history_duration_hours=24)
        mgr = registry.get_or_create("node-1")
        mgr.process_alarm_events([_active("node-1", "envsns", 2)])
        mgr.process_alarm_events([_rtn("node-1", "envsns", 2)])  # now RTN, awaiting ack

        caplog.set_level(logging.INFO, logger=_LOGGER)
        AlarmEventTelemetryEmitter(registry).register()

        assert _events(caplog) == []


class TestEmitState:
    """``emit_state`` restates the open alarms; a resend tags every line with its id.

    The boot snapshot and a resend are one method, so they send the same alarms
    by the same rule. A resend's id lets a reader tell its lines from a boot's
    and find where it ends; a boot line carries no id key at all.
    """

    def _registry_with_three_alarms(self) -> AlarmRegistry:
        registry = AlarmRegistry(history_duration_hours=24)
        registry.get_or_create("node-1").process_alarm_events([_active("node-1", "envsns", 2)])
        registry.get_or_create("node-2").process_alarm_events([_active("node-2", "envsns", 1)])
        cleared = registry.get_or_create("node-3")
        cleared.process_alarm_events([_active("node-3", "envsns", 2)])
        cleared.process_alarm_events([_rtn("node-3", "envsns", 2)])  # awaiting ack
        return registry

    def test_a_resend_sends_one_tagged_snapshot_per_open_alarm(self, caplog: pytest.LogCaptureFixture) -> None:
        registry = self._registry_with_three_alarms()
        emitter = AlarmEventTelemetryEmitter(registry)
        emitter.register()
        caplog.clear()
        caplog.set_level(logging.INFO, logger=_LOGGER)

        sent = emitter.emit_state("r1")

        events = _events(caplog)
        assert sent == 2
        assert sorted(e["node_id"] for e in events) == ["node-1", "node-2"]
        assert {e["transition"] for e in events} == {"snapshot"}
        assert {e["resync_id"] for e in events} == {"r1"}

    def test_one_failing_alarm_does_not_drop_the_rest(
        self, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        registry = self._registry_with_three_alarms()
        emitter = AlarmEventTelemetryEmitter(registry)
        emitter.register()
        real_identity = emitter._identity

        def identity(node_id: str) -> Any:
            if node_id == "node-1":
                raise RuntimeError("identity lookup failed")
            return real_identity(node_id)

        monkeypatch.setattr(emitter, "_identity", identity)
        caplog.clear()
        caplog.set_level(logging.INFO, logger=_LOGGER)

        sent = emitter.emit_state("r1")

        assert sent == 1
        assert [e["node_id"] for e in _events(caplog)] == ["node-2"]

    def test_an_alarm_awaiting_acknowledgement_gets_no_line(self, caplog: pytest.LogCaptureFixture) -> None:
        registry = self._registry_with_three_alarms()
        emitter = AlarmEventTelemetryEmitter(registry)
        emitter.register()
        caplog.clear()
        caplog.set_level(logging.INFO, logger=_LOGGER)

        emitter.emit_state("r1")

        assert "node-3" not in {e["node_id"] for e in _events(caplog)}

    def test_an_uncounted_alarm_is_sent_and_says_so(self, caplog: pytest.LogCaptureFixture) -> None:
        registry = self._registry_with_three_alarms()
        emitter = AlarmEventTelemetryEmitter(registry, in_scope=lambda wid: wid == "node-1")
        emitter.register()
        caplog.clear()
        caplog.set_level(logging.INFO, logger=_LOGGER)

        emitter.emit_state("r1")

        assert {e["node_id"]: e["counted"] for e in _events(caplog)} == {"node-1": True, "node-2": False}

    def test_boot_lines_carry_no_resync_id_key(self, caplog: pytest.LogCaptureFixture) -> None:
        registry = self._registry_with_three_alarms()
        caplog.set_level(logging.INFO, logger=_LOGGER)

        AlarmEventTelemetryEmitter(registry).register()

        events = _events(caplog)
        assert len(events) == 2
        assert all("resync_id" not in e for e in events)

    def test_live_transitions_carry_no_resync_id_key(self, caplog: pytest.LogCaptureFixture) -> None:
        caplog.set_level(logging.INFO, logger=_LOGGER)
        registry, _emitter = _wire()
        registry.get_or_create("node-1").process_alarm_events([_active("node-1", "envsns", 2)])

        (e,) = _events(caplog)
        assert "resync_id" not in e


class TestCounted:
    """Each line says whether its device counts toward the site when it is sent.

    The cloud lists and notifies only for alarms the gateway counts, and must
    never re-derive that rule itself. ``counted`` is a fact about the device at
    emit time, not about whether this alarm is open: an ``rtn`` on an in-service
    device says ``counted: true`` so the clear still shows in Recent activity.
    """

    def test_trip_on_an_in_scope_device_is_counted(self, caplog: pytest.LogCaptureFixture) -> None:
        caplog.set_level(logging.INFO, logger=_LOGGER)
        registry, _emitter = _wire(in_scope=lambda _wid: True)
        registry.get_or_create("node-1").process_alarm_events([_active("node-1", "envsns", 2)])

        (e,) = _events(caplog)
        assert e["counted"] is True

    def test_trip_on_a_parked_device_is_not_counted(self, caplog: pytest.LogCaptureFixture) -> None:
        caplog.set_level(logging.INFO, logger=_LOGGER)
        registry, _emitter = _wire(in_scope=lambda wid: wid != "wp-parked")
        registry.get_or_create("wp-parked").process_alarm_events([_active("wp-parked", "envsns", 2)])

        (e,) = _events(caplog)
        assert e["counted"] is False

    def test_rtn_carries_the_scope_at_the_time_it_is_sent(self, caplog: pytest.LogCaptureFixture) -> None:
        """A device parked mid-alarm closes it with ``counted: false``."""
        caplog.set_level(logging.INFO, logger=_LOGGER)
        parked: set[str] = set()
        registry, _emitter = _wire(in_scope=lambda wid: wid not in parked)
        mgr = registry.get_or_create("node-1")
        mgr.process_alarm_events([_active("node-1", "envsns", 2)])
        parked.add("node-1")
        mgr.process_alarm_events([_rtn("node-1", "envsns", 2)])

        assert [(e["transition"], e["counted"]) for e in _events(caplog)] == [("trip", True), ("rtn", False)]

    def test_boot_snapshot_carries_counted(self, caplog: pytest.LogCaptureFixture) -> None:
        registry = AlarmRegistry(history_duration_hours=24)
        registry.get_or_create("node-1").process_alarm_events([_active("node-1", "envsns", 2)])
        registry.get_or_create("node-2").process_alarm_events([_active("node-2", "envsns", 2)])

        caplog.set_level(logging.INFO, logger=_LOGGER)
        AlarmEventTelemetryEmitter(registry, in_scope=lambda wid: wid == "node-1").register()

        by_node = {e["node_id"]: (e["transition"], e["counted"]) for e in _events(caplog)}
        assert by_node == {"node-1": ("snapshot", True), "node-2": ("snapshot", False)}

    def test_without_a_scope_lookup_the_field_is_omitted(self, caplog: pytest.LogCaptureFixture) -> None:
        """The cloud reads a missing ``counted`` as counted, so omitting it is safe."""
        caplog.set_level(logging.INFO, logger=_LOGGER)
        registry, _emitter = _wire()
        registry.get_or_create("node-1").process_alarm_events([_active("node-1", "envsns", 2)])

        (e,) = _events(caplog)
        assert "counted" not in e

    def test_a_failing_scope_lookup_costs_the_field_not_the_line(self, caplog: pytest.LogCaptureFixture) -> None:
        def broken(_wid: str) -> bool:
            raise RuntimeError("store unavailable")

        caplog.set_level(logging.INFO, logger=_LOGGER)
        registry, _emitter = _wire(in_scope=broken)
        registry.get_or_create("node-1").process_alarm_events([_active("node-1", "envsns", 2)])

        (e,) = _events(caplog)
        assert e["transition"] == "trip"
        assert "counted" not in e


_TIME_FIELDS = ("started_at", "tripped_at", "rtn_at", "acknowledged_at")


@pytest.fixture
def clock() -> Iterator[gateway_clock.TestClock]:
    """Every alarm time comes from the gateway clock, so the test drives it."""
    test_clock = gateway_clock.TestClock()
    gateway_clock.set_clock(test_clock)
    yield test_clock
    gateway_clock.reset_clock()


def _times(e: dict[str, Any]) -> tuple[Any, ...]:
    return (
        e["started_at"],
        e["tripped_at"],
        e["returned_to_normal"],
        e["rtn_at"],
        e["acknowledged"],
        e["acknowledged_at"],
    )


class TestAlarmTimes:
    """Each line carries the alarm's state and times, so it stands alone.

    The cloud can say "since when" without having seen the line that opened
    the alarm. ``tripped_at`` is the start of the current occurrence and is the
    same on every line of that occurrence (trip, rtn, ack); ``started_at`` is
    the first occurrence this gateway process saw and a retrip does not move it.
    Alarms live in memory only, so after a gateway restart both restart at the
    first poll that sees the alarm.
    """

    def test_trip_carries_the_alarm_state_times(
        self, caplog: pytest.LogCaptureFixture, clock: gateway_clock.TestClock
    ) -> None:
        caplog.set_level(logging.INFO, logger=_LOGGER)
        registry, _emitter = _wire()
        mgr = registry.get_or_create("node-1")
        tripped = clock.now()
        mgr.process_alarm_events([_active("node-1", "envsns", 0)])

        (e,) = _events(caplog)
        alarm = mgr.active_alarms[("node-1", "envsns", 0)]
        assert _times(e) == (tripped.isoformat(), tripped.isoformat(), False, None, False, None)
        assert e["started_at"] == alarm.started_at.isoformat()
        assert e["tripped_at"] == alarm.trip_at.isoformat()

    def test_rtn_says_returned_and_when(self, caplog: pytest.LogCaptureFixture, clock: gateway_clock.TestClock) -> None:
        caplog.set_level(logging.INFO, logger=_LOGGER)
        registry, _emitter = _wire()
        mgr = registry.get_or_create("node-1")
        tripped = clock.now()
        mgr.process_alarm_events([_active("node-1", "envsns", 0)])
        clock.advance(90)
        cleared = clock.now()
        mgr.process_alarm_events([_rtn("node-1", "envsns", 0)])

        _trip, rtn = _events(caplog)
        assert rtn["transition"] == "rtn"
        assert _times(rtn) == (tripped.isoformat(), tripped.isoformat(), True, cleared.isoformat(), False, None)

    def test_operator_ack_says_acknowledged_and_when(
        self, caplog: pytest.LogCaptureFixture, clock: gateway_clock.TestClock
    ) -> None:
        caplog.set_level(logging.INFO, logger=_LOGGER)
        registry, _emitter = _wire()
        mgr = registry.get_or_create("node-1")
        tripped = clock.now()
        mgr.process_alarm_events([_active("node-1", "envsns", 0)])
        clock.advance(90)
        cleared = clock.now()
        mgr.process_alarm_events([_rtn("node-1", "envsns", 0)])
        clock.advance(30)
        acked = clock.now()
        alarm = mgr.active_alarms[("node-1", "envsns", 0)]
        mgr.acknowledge_alarm_by_id("node-1", alarm.id, "admin")

        ack = _events(caplog)[-1]
        assert ack["transition"] == "ack"
        assert _times(ack) == (
            tripped.isoformat(),
            tripped.isoformat(),
            True,
            cleared.isoformat(),
            True,
            acked.isoformat(),
        )

    def test_the_acknowledging_user_stays_off_the_line(
        self, caplog: pytest.LogCaptureFixture, clock: gateway_clock.TestClock
    ) -> None:
        """A user id is personal data; the telemetry rail does not carry it."""
        caplog.set_level(logging.INFO, logger=_LOGGER)
        registry, _emitter = _wire()
        mgr = registry.get_or_create("node-1")
        mgr.process_alarm_events([_active("node-1", "envsns", 0)])
        mgr.process_alarm_events([_rtn("node-1", "envsns", 0)])
        alarm = mgr.active_alarms[("node-1", "envsns", 0)]
        mgr.acknowledge_alarm_by_id("node-1", alarm.id, "user-42")

        assert all("acknowledged_by" not in e for e in _events(caplog))
        assert all("user-42" not in repr(e) for e in _events(caplog))

    def test_reconciliation_clear_is_an_acknowledged_rtn(
        self, caplog: pytest.LogCaptureFixture, clock: gateway_clock.TestClock
    ) -> None:
        """A system clear acknowledges before it publishes, then removes the alarm."""
        caplog.set_level(logging.INFO, logger=_LOGGER)
        registry, _emitter = _wire()
        mgr = registry.get_or_create("node-1")
        tripped = clock.now()
        mgr.process_alarm_events([_active("node-1", "envsns", 0)])
        clock.advance(300)
        reconciled = clock.now()
        mgr.reconcile_with_firmware("node-1", {"envsns": 0})

        _trip, rtn = _events(caplog)
        assert rtn["transition"] == "rtn"
        assert _times(rtn) == (
            tripped.isoformat(),
            tripped.isoformat(),
            True,
            reconciled.isoformat(),
            True,
            reconciled.isoformat(),
        )

    def test_retrip_moves_tripped_at_and_keeps_started_at(
        self, caplog: pytest.LogCaptureFixture, clock: gateway_clock.TestClock
    ) -> None:
        """Every line of the second occurrence names that occurrence's trip."""
        caplog.set_level(logging.INFO, logger=_LOGGER)
        registry, _emitter = _wire()
        mgr = registry.get_or_create("node-1")
        first = clock.now()
        mgr.process_alarm_events([_active("node-1", "envsns", 0)])
        clock.advance(60)
        mgr.process_alarm_events([_rtn("node-1", "envsns", 0)])
        clock.advance(3600)
        second = clock.now()
        mgr.process_alarm_events([_active("node-1", "envsns", 0)])
        clock.advance(60)
        cleared = clock.now()
        mgr.process_alarm_events([_rtn("node-1", "envsns", 0)])
        clock.advance(60)
        acked = clock.now()
        alarm = mgr.active_alarms[("node-1", "envsns", 0)]
        mgr.acknowledge_alarm_by_id("node-1", alarm.id, "admin")

        retrip, rtn, ack = _events(caplog)[2:]
        assert retrip["transition"] == "retrip"
        assert _times(retrip) == (first.isoformat(), second.isoformat(), False, None, False, None)
        assert _times(rtn) == (first.isoformat(), second.isoformat(), True, cleared.isoformat(), False, None)
        assert _times(ack) == (
            first.isoformat(),
            second.isoformat(),
            True,
            cleared.isoformat(),
            True,
            acked.isoformat(),
        )

    def test_recovered_alarm_starts_when_it_returned(
        self, caplog: pytest.LogCaptureFixture, clock: gateway_clock.TestClock
    ) -> None:
        """An alarm first seen already returned has no real start: ``started_at == rtn_at``."""
        caplog.set_level(logging.INFO, logger=_LOGGER)
        registry, _emitter = _wire()
        seen = clock.now()
        registry.get_or_create("node-1").process_alarm_events([_rtn("node-1", "envsns", 0)])

        (e,) = _events(caplog)
        assert e["transition"] == "rtn"
        assert _times(e) == (seen.isoformat(), seen.isoformat(), True, seen.isoformat(), False, None)

    def test_boot_snapshot_carries_the_times(
        self, caplog: pytest.LogCaptureFixture, clock: gateway_clock.TestClock
    ) -> None:
        registry = AlarmRegistry(history_duration_hours=24)
        mgr = registry.get_or_create("node-1")
        first = clock.now()
        mgr.process_alarm_events([_active("node-1", "envsns", 0)])
        clock.advance(60)
        mgr.process_alarm_events([_rtn("node-1", "envsns", 0)])
        clock.advance(60)
        second = clock.now()
        mgr.process_alarm_events([_active("node-1", "envsns", 0)])

        caplog.set_level(logging.INFO, logger=_LOGGER)
        AlarmEventTelemetryEmitter(registry).register()

        (e,) = _events(caplog)
        assert e["transition"] == "snapshot"
        assert _times(e) == (first.isoformat(), second.isoformat(), False, None, False, None)

    def test_every_time_is_iso_8601_with_an_offset(
        self, caplog: pytest.LogCaptureFixture, clock: gateway_clock.TestClock
    ) -> None:
        caplog.set_level(logging.INFO, logger=_LOGGER)
        registry, _emitter = _wire()
        mgr = registry.get_or_create("node-1")
        mgr.process_alarm_events([_active("node-1", "envsns", 0)])
        clock.advance(5)
        mgr.process_alarm_events([_rtn("node-1", "envsns", 0)])
        clock.advance(5)
        alarm = mgr.active_alarms[("node-1", "envsns", 0)]
        mgr.acknowledge_alarm_by_id("node-1", alarm.id, "admin")

        values = [e[f] for e in _events(caplog) for f in _TIME_FIELDS if e[f] is not None]
        assert len(values) == 1 + 1 + 3 + 4  # trip: 2 times, rtn: 3, ack: 4
        for value in values:
            assert isinstance(value, str)
            assert datetime.fromisoformat(value).utcoffset() is not None, value

    def test_a_time_without_a_zone_is_sent_as_utc(self, caplog: pytest.LogCaptureFixture) -> None:
        """Gateway times are UTC. One that lost its zone still goes out with an
        offset, so a reader can never take it for local time."""
        caplog.set_level(logging.INFO, logger=_LOGGER)
        registry, _emitter = _wire()
        naive = datetime(2026, 9, 28, 12, 0, 0)  # noqa: DTZ001 — the case under test
        registry.get_or_create("node-1").process_alarm_events([_active("node-1", "envsns", 0, timestamp=naive)])

        (e,) = _events(caplog)
        assert e["tripped_at"] == "2026-09-28T12:00:00+00:00"
        assert e["started_at"] == "2026-09-28T12:00:00+00:00"


class TestSiteAlarms:
    """A pack's site alarms reach the cloud as alarm_event lines, typed by the pack's catalog.

    The cloud notifies on these lines: a critical one reaches every subscriber
    whatever their alarm-type filter, and an opening line it is told does not
    count is dropped, so the site alarm must count. The fixture pack declares
    a site feature set whose alarm 0 is critical (a core critical type) and
    whose others are its own warning type.
    """

    _FEATURE_SET = "acme_site"

    def _site(self) -> tuple[AlarmRegistry, Any]:
        from src.core.alarms.catalog import AlarmCatalogEntry, register_alarm_catalogs
        from src.core.alarms.use_cases.queries.alarm_scope import is_node_in_alarm_scope
        from src.core.alarms.use_cases.site_alarms import SiteAlarms

        register_alarm_catalogs(
            [
                AlarmCatalogEntry(
                    feature_set=self._FEATURE_SET,
                    type_map={0: "safety_switch", 1: "acme_hold"},
                    messages={0: "Site held: no inputs", 1: "Site held: acme"},
                    default_type="acme_hold",
                    count=2,
                )
            ]
        )
        registry, _ = _wire(in_scope=lambda node_id: is_node_in_alarm_scope(None, None, node_id))
        return registry, SiteAlarms(registry)

    def test_a_critical_site_alarm_trips_critical_and_counted(self, caplog: pytest.LogCaptureFixture) -> None:
        caplog.set_level(logging.INFO, logger=_LOGGER)
        _, site = self._site()

        site.hold(self._FEATURE_SET, {0: "Site held: no inputs"})

        (e,) = _events(caplog)
        assert e["node_id"] == "site"
        assert e["feature_set"] == self._FEATURE_SET
        assert e["alarm_id"] == 0
        assert e["transition"] == "trip"
        assert e["severity"] == "critical"
        assert e["alarm_type"] == "safety_switch"
        assert e["label"] == "Site held: no inputs"
        assert e["counted"] is True

    def test_a_warning_site_alarm_and_its_release_an_rtn(self, caplog: pytest.LogCaptureFixture) -> None:
        caplog.set_level(logging.INFO, logger=_LOGGER)
        _, site = self._site()

        site.hold(self._FEATURE_SET, {1: "Site held: acme"})
        site.hold(self._FEATURE_SET, {})

        trip, rtn = _events(caplog)
        assert (trip["transition"], trip["severity"], trip["alarm_type"]) == ("trip", "warning", "acme_hold")
        assert rtn["transition"] == "rtn"
        assert rtn["alarm_uuid"] == trip["alarm_uuid"]
        assert rtn["counted"] is True
