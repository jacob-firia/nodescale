# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for AlarmCountedSetTelemetryEmitter.

The cloud's alarm list must show exactly the alarms the gateway counts. Alarm
lines say what changed; this channel restates the whole counted set, so the
cloud also learns about changes that send no alarm line (a node taken out of
service or put back, a device commissioned or removed) and recovers from anything it
missed. These tests hold the cadence (within a second of a change, at least
every minute, nothing when nothing changed), the split into parts, and the
ordering against the alarm line that changed the set.
"""

from __future__ import annotations

import asyncio
import logging
import uuid as uuid_mod
from dataclasses import dataclass, field
from typing import Any

import pytest

from src.composition.contract import PackRegistration
from src.composition.pack_registries import reset_to
from src.core.alarms.use_cases.alarm_manager import AlarmEvent, AlarmRegistry
from src.core.alarms.use_cases.queries.alarm_scope import counted_alarm_uuids
from src.core.devices.records import NodeConfig
from src.infrastructure.tasks.telemetry_emitters import (
    AlarmCountedSetTelemetryEmitter,
    AlarmEventTelemetryEmitter,
)

pytestmark = pytest.mark.unit

_LOGGER = "telemetry.alarm_counted_set"


class _Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


class _Collect:
    """A settable counted set that records how often it was asked."""

    def __init__(self, uuids: list[str] | None = None) -> None:
        self.uuids = list(uuids or [])
        self.calls = 0
        self.error: Exception | None = None

    def __call__(self) -> list[str]:
        self.calls += 1
        if self.error is not None:
            raise self.error
        return sorted(self.uuids)


def _emitter(collect: _Collect, clock: _Clock) -> AlarmCountedSetTelemetryEmitter:
    return AlarmCountedSetTelemetryEmitter(collect, clock=clock)


def _envelopes(caplog: pytest.LogCaptureFixture, name: str = _LOGGER) -> list[dict[str, Any]]:
    return [r.msg for r in caplog.records if r.name == name]  # type: ignore[misc]


def _snapshots(caplog: pytest.LogCaptureFixture) -> list[list[dict[str, Any]]]:
    """The emitted parts, grouped by snapshot_id in emission order."""
    grouped: dict[str, list[dict[str, Any]]] = {}
    for env in _envelopes(caplog):
        grouped.setdefault(env["data"]["snapshot_id"], []).append(env["data"])
    return list(grouped.values())


@pytest.fixture
def capture(caplog: pytest.LogCaptureFixture) -> pytest.LogCaptureFixture:
    caplog.set_level(logging.INFO, logger=_LOGGER)
    caplog.set_level(logging.INFO, logger="telemetry.alarm_event")
    return caplog


class TestCadence:
    def test_first_tick_states_an_empty_set(self, capture: pytest.LogCaptureFixture) -> None:
        """No alarms is said out loud, not implied by silence."""
        emitter = _emitter(_Collect(), _Clock())
        emitter.tick()

        (snapshot,) = _snapshots(capture)
        assert snapshot == [{"snapshot_id": snapshot[0]["snapshot_id"], "part": 1, "parts": 1, "alarm_uuids": []}]

    def test_quiet_set_is_restated_every_minute_and_not_before(self, capture: pytest.LogCaptureFixture) -> None:
        clock = _Clock()
        emitter = _emitter(_Collect(["a"]), clock)
        emitter.tick()

        for _ in range(59):
            clock.now += 1
            emitter.tick()
        assert len(_snapshots(capture)) == 1

        clock.now += 1
        emitter.tick()
        snapshots = _snapshots(capture)
        assert len(snapshots) == 2
        assert snapshots[1][0]["alarm_uuids"] == ["a"]

    def test_a_change_is_sent_on_the_next_tick(self, capture: pytest.LogCaptureFixture) -> None:
        clock = _Clock()
        collect = _Collect()
        emitter = _emitter(collect, clock)
        emitter.tick()

        collect.uuids = ["b", "a"]
        emitter.mark_dirty()
        clock.now += 1
        emitter.tick()

        snapshots = _snapshots(capture)
        assert len(snapshots) == 2
        assert snapshots[1][0]["alarm_uuids"] == ["a", "b"]

    def test_dirty_with_an_unchanged_set_sends_nothing(self, capture: pytest.LogCaptureFixture) -> None:
        clock = _Clock()
        emitter = _emitter(_Collect(["a"]), clock)
        emitter.tick()

        emitter.mark_dirty()
        clock.now += 1
        emitter.tick()

        assert len(_snapshots(capture)) == 1

    def test_a_clean_tick_does_not_even_recompute(self) -> None:
        """Between the minute marks a tick with nothing dirty costs nothing."""
        clock = _Clock()
        collect = _Collect(["a"])
        emitter = _emitter(collect, clock)
        emitter.tick()
        clock.now += 1
        emitter.tick()

        assert collect.calls == 1

    def test_a_burst_of_changes_sends_one_snapshot(self, capture: pytest.LogCaptureFixture) -> None:
        """A sweep can move hundreds of alarms at once; one line follows, not hundreds."""
        clock = _Clock()
        collect = _Collect()
        emitter = _emitter(collect, clock)
        emitter.tick()

        for i in range(50):
            collect.uuids.append(f"u{i:02d}")
            emitter.mark_dirty({"alarm": {"id": f"u{i:02d}"}})
        clock.now += 1
        emitter.tick()

        snapshots = _snapshots(capture)
        assert len(snapshots) == 2
        assert len(snapshots[1][0]["alarm_uuids"]) == 50

    def test_a_change_resets_the_minute(self, capture: pytest.LogCaptureFixture) -> None:
        """The full set goes out at least every minute, counted from the last one sent."""
        clock = _Clock()
        collect = _Collect()
        emitter = _emitter(collect, clock)
        emitter.tick()

        clock.now += 30
        collect.uuids = ["a"]
        emitter.mark_dirty()
        emitter.tick()
        clock.now += 59
        emitter.tick()
        assert len(_snapshots(capture)) == 2

        clock.now += 1
        emitter.tick()
        assert len(_snapshots(capture)) == 3


class TestParts:
    def test_a_large_set_is_split_into_numbered_consecutive_parts(self, capture: pytest.LogCaptureFixture) -> None:
        uuids = sorted(str(uuid_mod.uuid4()) for _ in range(450))
        emitter = _emitter(_Collect(uuids), _Clock())
        emitter.tick()

        envelopes = _envelopes(capture)
        assert len(envelopes) == 3
        parts = [e["data"] for e in envelopes]
        assert len({p["snapshot_id"] for p in parts}) == 1
        assert [p["part"] for p in parts] == [1, 2, 3]
        assert {p["parts"] for p in parts} == {3}
        assert [len(p["alarm_uuids"]) for p in parts] == [200, 200, 50]
        assert [u for p in parts for u in p["alarm_uuids"]] == uuids
        seqs = [e["seq"] for e in envelopes]
        assert seqs == list(range(seqs[0], seqs[0] + 3))

    def test_exactly_one_full_part(self, capture: pytest.LogCaptureFixture) -> None:
        uuids = sorted(str(uuid_mod.uuid4()) for _ in range(200))
        _emitter(_Collect(uuids), _Clock()).tick()

        (snapshot,) = _snapshots(capture)
        assert [(p["part"], p["parts"], len(p["alarm_uuids"])) for p in snapshot] == [(1, 1, 200)]

    def test_each_snapshot_has_its_own_id(self, capture: pytest.LogCaptureFixture) -> None:
        clock = _Clock()
        emitter = _emitter(_Collect(), clock)
        emitter.tick()
        clock.now += 60
        emitter.tick()

        first, second = _snapshots(capture)
        assert first[0]["snapshot_id"] != second[0]["snapshot_id"]


#: A pack made up here: its ``widget.service`` puts a device out of service or back.
_SCOPED_PACK = PackRegistration(id="scoped", alarm_scope_properties=frozenset({("widget", "service")}))


class TestScopeTrigger:
    @pytest.fixture(autouse=True)
    def _composed(self) -> None:
        reset_to([_SCOPED_PACK])

    def test_a_poll_carrying_a_scope_property_marks_the_set_dirty(self, capture: pytest.LogCaptureFixture) -> None:
        """Being in service is read from what the device reports; the diff says it moved."""
        clock = _Clock()
        collect = _Collect(["a"])
        emitter = _emitter(collect, clock)
        emitter.tick()

        collect.uuids = []
        emitter.on_node_update(object(), {"widget": {"service": 0}})
        clock.now += 1
        emitter.tick()

        assert [s[0]["alarm_uuids"] for s in _snapshots(capture)] == [["a"], []]

    def test_a_poll_without_one_does_not(self) -> None:
        clock = _Clock()
        collect = _Collect(["a"])
        emitter = _emitter(collect, clock)
        emitter.tick()

        emitter.on_node_update(object(), {"widget": {"level": 4, "name": "w"}, "pwr": {"vBat": 13.1}})
        emitter.on_node_update(object(), {})
        clock.now += 1
        emitter.tick()

        assert collect.calls == 1

    def test_no_composed_pack_names_a_scope_property(self) -> None:
        reset_to([])
        clock = _Clock()
        collect = _Collect(["a"])
        emitter = _emitter(collect, clock)
        emitter.tick()

        emitter.on_node_update(object(), {"widget": {"service": 0}})
        clock.now += 1
        emitter.tick()

        assert collect.calls == 1

    @pytest.mark.parametrize("update_data", [None, "garbage", {"widget": None}, {"widget": ["service"]}, 7])
    def test_a_malformed_diff_is_ignored(self, update_data: Any) -> None:
        emitter = _emitter(_Collect(), _Clock())
        emitter.on_node_update(object(), update_data)


class TestFailure:
    def test_a_failing_collect_sends_nothing_and_stays_dirty(self, capture: pytest.LogCaptureFixture) -> None:
        clock = _Clock()
        collect = _Collect(["a"])
        emitter = _emitter(collect, clock)
        emitter.tick()

        collect.error = RuntimeError("store unavailable")
        collect.uuids = []
        emitter.mark_dirty()
        clock.now += 1
        emitter.tick()  # must not raise
        assert len(_snapshots(capture)) == 1

        collect.error = None
        clock.now += 1
        emitter.tick()
        assert [s[0]["alarm_uuids"] for s in _snapshots(capture)] == [["a"], []]

    def test_a_failing_first_collect_is_retried_on_the_next_tick(self, capture: pytest.LogCaptureFixture) -> None:
        clock = _Clock()
        collect = _Collect(["a"])
        collect.error = RuntimeError("not ready")
        emitter = _emitter(collect, clock)
        emitter.tick()
        assert _snapshots(capture) == []

        collect.error = None
        clock.now += 1
        emitter.tick()
        assert [s[0]["alarm_uuids"] for s in _snapshots(capture)] == [["a"]]


class TestSendNow:
    """A resend states the counted set at once, tagged with the resend's id.

    The set follows the resent alarm lines straight away so the cloud can
    close what the resend did not mention, without waiting for the minute.
    """

    def test_sends_at_once_when_neither_due_nor_dirty(self, capture: pytest.LogCaptureFixture) -> None:
        clock = _Clock()
        emitter = _emitter(_Collect(["b", "a"]), clock)
        emitter.tick()
        clock.now += 1

        parts = emitter.send_now("r1")

        snapshots = _snapshots(capture)
        assert parts == 1
        assert len(snapshots) == 2
        assert snapshots[1] == [
            {
                "snapshot_id": snapshots[1][0]["snapshot_id"],
                "part": 1,
                "parts": 1,
                "alarm_uuids": ["a", "b"],
                "resync_id": "r1",
            }
        ]

    def test_every_part_carries_the_resync_id(self, capture: pytest.LogCaptureFixture) -> None:
        uuids = sorted(str(uuid_mod.uuid4()) for _ in range(450))
        emitter = _emitter(_Collect(uuids), _Clock())

        assert emitter.send_now("r1") == 3

        (snapshot,) = _snapshots(capture)
        assert [p["resync_id"] for p in snapshot] == ["r1", "r1", "r1"]

    def test_a_tick_set_carries_no_resync_id_key(self, capture: pytest.LogCaptureFixture) -> None:
        _emitter(_Collect(["a"]), _Clock()).tick()

        ((part,),) = _snapshots(capture)
        assert "resync_id" not in part

    def test_the_next_minute_set_is_counted_from_the_send(self, capture: pytest.LogCaptureFixture) -> None:
        """No duplicate set a second later: the minute restarts at the send."""
        clock = _Clock()
        emitter = _emitter(_Collect(["a"]), clock)
        emitter.tick()
        clock.now += 30
        emitter.send_now("r1")

        clock.now += 59
        emitter.tick()
        assert len(_snapshots(capture)) == 2

        clock.now += 1
        emitter.tick()
        assert len(_snapshots(capture)) == 3

    def test_a_send_clears_a_pending_change(self, capture: pytest.LogCaptureFixture) -> None:
        clock = _Clock()
        collect = _Collect(["a"])
        emitter = _emitter(collect, clock)
        emitter.tick()
        collect.uuids = ["a", "b"]
        emitter.mark_dirty()

        emitter.send_now("r1")
        clock.now += 1
        emitter.tick()

        assert [s[0]["alarm_uuids"] for s in _snapshots(capture)] == [["a"], ["a", "b"]]

    def test_a_collect_failure_raises_and_leaves_the_set_dirty(self, capture: pytest.LogCaptureFixture) -> None:
        clock = _Clock()
        collect = _Collect(["a"])
        emitter = _emitter(collect, clock)
        emitter.tick()

        collect.error = RuntimeError("store unavailable")
        with pytest.raises(RuntimeError):
            emitter.send_now("r1")
        assert len(_snapshots(capture)) == 1

        collect.error = None
        collect.uuids = ["a", "b"]
        clock.now += 1
        emitter.tick()
        assert [s[0]["alarm_uuids"] for s in _snapshots(capture)] == [["a"], ["a", "b"]]


class TestRunLoop:
    async def test_run_loop_ticks_and_is_cancellable(
        self, capture: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        ticks = 0
        real_sleep = asyncio.sleep

        async def fast_sleep(_seconds: float) -> None:
            await real_sleep(0)

        emitter = _emitter(_Collect(), _Clock())
        original_tick = emitter.tick

        def counting_tick() -> None:
            nonlocal ticks
            ticks += 1
            original_tick()

        monkeypatch.setattr(emitter, "tick", counting_tick)
        monkeypatch.setattr("src.infrastructure.tasks.telemetry_emitters.asyncio.sleep", fast_sleep)
        task = asyncio.create_task(emitter.run_loop())
        while ticks < 3:
            await real_sleep(0)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert len(_snapshots(capture)) == 1


# ── Ordering against the alarm line that changed the set ─────────────────────


@dataclass
class _Store:
    configs: dict[str, NodeConfig] = field(default_factory=dict)

    def get(self, _record_type: type, key: str) -> Any | None:
        return self.configs.get(key)

    def get_all(self, _record_type: type) -> list[Any]:
        return list(self.configs.values())


def test_set_follows_the_alarm_event_that_changed_it(capture: pytest.LogCaptureFixture) -> None:
    """The cloud applies a set at its first part's seq, so it must come after the event."""
    store = _Store({"node-1": NodeConfig(node_id="node-1", device_id="AA:01", name="Row 1")})
    registry = AlarmRegistry(history_duration_hours=24)
    AlarmEventTelemetryEmitter(registry).register()
    clock = _Clock()
    emitter = AlarmCountedSetTelemetryEmitter(lambda: counted_alarm_uuids(store, registry, None), clock=clock)
    registry.add_transition_listener(emitter.mark_dirty)
    emitter.tick()

    registry.get_or_create("node-1").process_alarm_events(
        [
            AlarmEvent(
                node_id="node-1",
                alarm_id=0,
                is_active=True,
                causality="binary",
                event_type="alarm_active",
                feature_set="envsns",
                message="Sensor board absent",
            )
        ]
    )
    clock.now += 1
    emitter.tick()

    (event,) = _envelopes(capture, "telemetry.alarm_event")
    latest_set = _envelopes(capture)[-1]
    assert latest_set["data"]["alarm_uuids"] == [event["data"]["alarm_uuid"]]
    assert event["seq"] < latest_set["seq"]
