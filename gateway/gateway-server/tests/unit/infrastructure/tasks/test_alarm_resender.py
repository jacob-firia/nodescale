# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for AlarmResender.

The cloud's alarm list can fall short of what the gateway counts — a lost
line, a cloud restored from a backup — and alarms live in gateway memory
only, so nothing resends them until gateway-server restarts. The resender is
the one resend, reached three ways: the boot snapshot, a request the cloud
sends back on its heartbeat reply, and an hourly timer as a backup.

These tests hold what each request answers (sent, already served, deferred,
ignored), the hourly timer, and the property every reader depends on: a
resend is one synchronous block, so its lines and its counted set take one
unbroken run of ``seq`` values and no live transition can land between them.
"""

from __future__ import annotations

import asyncio
import inspect
import logging
from dataclasses import dataclass, field
from typing import Any

import pytest

from src.core.alarms.use_cases.alarm_manager import AlarmEvent, AlarmRegistry
from src.core.alarms.use_cases.queries.alarm_scope import counted_alarm_uuids
from src.core.devices.records import NodeConfig
from src.infrastructure.tasks.telemetry_emitters import (
    AlarmCountedSetTelemetryEmitter,
    AlarmEventTelemetryEmitter,
    AlarmResender,
)

pytestmark = pytest.mark.unit

_EVENT = "telemetry.alarm_event"
_SET = "telemetry.alarm_counted_set"
_HOUR = 3600


class _Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


@dataclass
class _Events:
    """Stands in for the alarm-event emitter: counts calls, sends ``lines`` lines."""

    lines: int = 3
    calls: list[str | None] = field(default_factory=list)

    def emit_state(self, resync_id: str | None = None) -> int:
        self.calls.append(resync_id)
        return self.lines


@dataclass
class _CountedSet:
    parts: int = 1
    error: Exception | None = None
    calls: list[str | None] = field(default_factory=list)
    dirty: int = 0

    def send_now(self, resync_id: str | None = None) -> int:
        self.calls.append(resync_id)
        if self.error is not None:
            raise self.error
        return self.parts

    def mark_dirty(self, *_args: Any) -> None:
        self.dirty += 1


def _ids() -> Any:
    counter = iter(range(1, 1_000_000))
    return lambda: f"hourly-{next(counter)}"


def _resender(
    clock: _Clock,
    events: _Events | None = None,
    counted_set: _CountedSet | None = None,
    **kw: Any,
) -> tuple[AlarmResender, _Events, _CountedSet]:
    events = events or _Events()
    counted_set = counted_set or _CountedSet()
    kw.setdefault("rng", lambda: 0.0)
    kw.setdefault("new_hourly_id", _ids())
    return AlarmResender(events, counted_set, clock=clock, **kw), events, counted_set


def _after_the_floor(clock: _Clock) -> None:
    """Move past the boot snapshot's floor, so a request is served at once."""
    clock.now += AlarmResender.MIN_GAP_SECONDS


class TestRequests:
    def test_a_request_is_sent(self) -> None:
        clock = _Clock()
        resender, events, counted_set = _resender(clock)
        _after_the_floor(clock)

        result = resender.handle_request("r1", ["alarms"])

        assert result == {
            "resync_id": "r1",
            "status": "sent",
            "alarm_lines": 3,
            "counted_set_parts": 1,
            "ignored_domains": [],
            "retry_after_s": None,
        }
        assert events.calls == ["r1"]
        assert counted_set.calls == ["r1"]

    def test_a_repeated_id_is_already_served_and_sends_nothing(self) -> None:
        clock = _Clock()
        resender, events, _ = _resender(clock)
        _after_the_floor(clock)
        resender.handle_request("r1", ["alarms"])
        clock.now += AlarmResender.MIN_GAP_SECONDS

        result = resender.handle_request("r1", ["alarms"])

        assert result["status"] == "already_served"
        assert result["alarm_lines"] == 0
        assert events.calls == ["r1"]

    def test_a_request_inside_the_floor_is_deferred_and_served_later(self) -> None:
        """The floor caps a cloud that mints a fresh id every beat. A deferred
        id is not marked served, so the cloud's next beat repeats it and gets it."""
        clock = _Clock()
        resender, events, _ = _resender(clock)
        clock.now += 100  # 100 s after the boot snapshot

        deferred = resender.handle_request("r1", ["alarms"])
        assert deferred["status"] == "deferred"
        assert deferred["retry_after_s"] == 200
        assert deferred["alarm_lines"] == 0
        assert events.calls == []

        clock.now += 200
        assert resender.handle_request("r1", ["alarms"])["status"] == "sent"
        assert events.calls == ["r1"]

    def test_the_floor_counts_from_the_last_resend_of_any_kind(self) -> None:
        clock = _Clock()
        resender, _, _ = _resender(clock)
        _after_the_floor(clock)
        resender.handle_request("r1", ["alarms"])
        clock.now += 299

        result = resender.handle_request("r2", ["alarms"])

        assert result["status"] == "deferred"
        assert result["retry_after_s"] == 1

    def test_unknown_domains_are_listed_and_logged(self, caplog: pytest.LogCaptureFixture) -> None:
        clock = _Clock()
        resender, _, _ = _resender(clock)
        _after_the_floor(clock)
        caplog.set_level(logging.WARNING)

        result = resender.handle_request("r1", ["roster", "alarms", "forecast"])

        assert result["status"] == "sent"
        assert result["ignored_domains"] == ["forecast", "roster"]
        assert any("roster" in r.getMessage() and r.levelno == logging.WARNING for r in caplog.records)

    def test_a_request_without_alarms_is_ignored(self) -> None:
        clock = _Clock()
        resender, events, _ = _resender(clock)
        _after_the_floor(clock)

        result = resender.handle_request("r1", ["roster"])

        assert result["status"] == "ignored"
        assert result["ignored_domains"] == ["roster"]
        assert events.calls == []
        # Ignored is not served: the same id asking for alarms later is sent.
        assert resender.handle_request("r1", ["alarms"])["status"] == "sent"

    def test_each_request_logs_one_info_line(self, caplog: pytest.LogCaptureFixture) -> None:
        clock = _Clock()
        resender, _, _ = _resender(clock)
        _after_the_floor(clock)
        caplog.set_level(logging.INFO)

        resender.handle_request("r1", ["alarms"])

        lines = [r.getMessage() for r in caplog.records if r.levelno == logging.INFO]
        assert len(lines) == 1
        assert "r1" in lines[0]
        assert "sent" in lines[0]
        assert "3" in lines[0]

    def test_the_served_memory_drops_its_oldest_entry(self) -> None:
        clock = _Clock()
        resender, events, _ = _resender(clock)
        for i in range(AlarmResender.SERVED_MEMORY + 1):
            clock.now += AlarmResender.MIN_GAP_SECONDS
            assert resender.handle_request(f"r{i}", ["alarms"])["status"] == "sent"

        clock.now += AlarmResender.MIN_GAP_SECONDS
        # r0 has been forgotten; r1 is still remembered.
        assert resender.handle_request("r1", ["alarms"])["status"] == "already_served"
        assert resender.handle_request("r0", ["alarms"])["status"] == "sent"
        assert len(events.calls) == AlarmResender.SERVED_MEMORY + 2

    def test_a_counted_set_failure_still_sends_the_lines(self) -> None:
        clock = _Clock()
        counted_set = _CountedSet(error=RuntimeError("store unavailable"))
        resender, events, _ = _resender(clock, counted_set=counted_set)
        _after_the_floor(clock)

        result = resender.handle_request("r1", ["alarms"])

        assert result["status"] == "sent"
        assert result["alarm_lines"] == 3
        assert result["counted_set_parts"] == 0
        assert events.calls == ["r1"]
        assert counted_set.dirty == 1

    def test_no_counted_set_still_sends_the_lines(self) -> None:
        clock = _Clock()
        events = _Events()
        resender = AlarmResender(events, None, clock=clock, rng=lambda: 0.0)
        _after_the_floor(clock)

        assert resender.resend("r1") == (3, 0)


class TestHourly:
    def test_silent_before_an_hour(self) -> None:
        clock = _Clock()
        resender, events, _ = _resender(clock)
        clock.now += _HOUR - 1

        resender.tick_hourly()

        assert events.calls == []

    def test_sends_an_hourly_id_after_an_hour(self) -> None:
        clock = _Clock()
        resender, events, counted_set = _resender(clock)
        clock.now += _HOUR

        resender.tick_hourly()

        assert events.calls == ["hourly-1"]
        assert counted_set.calls == ["hourly-1"]

    def test_the_default_hourly_id_is_prefixed(self) -> None:
        clock = _Clock()
        events = _Events()
        resender = AlarmResender(events, _CountedSet(), clock=clock, rng=lambda: 0.0)
        clock.now += _HOUR

        resender.tick_hourly()

        (resync_id,) = events.calls
        assert resync_id is not None
        assert resync_id.startswith("hourly-")
        assert len(resync_id) <= 64

    def test_a_requested_resend_re_arms_the_hour(self) -> None:
        clock = _Clock()
        resender, events, _ = _resender(clock)
        clock.now += 59 * 60
        resender.handle_request("r1", ["alarms"])

        clock.now += 60  # an hour after boot, a minute after the request
        resender.tick_hourly()
        assert events.calls == ["r1"]

        clock.now += 59 * 60  # an hour after the request
        resender.tick_hourly()
        assert events.calls == ["r1", "hourly-1"]

    def test_an_hourly_resend_counts_toward_the_floor(self) -> None:
        clock = _Clock()
        resender, _, _ = _resender(clock)
        clock.now += _HOUR
        resender.tick_hourly()
        clock.now += 10

        assert resender.handle_request("r1", ["alarms"])["status"] == "deferred"

    def test_interval_zero_never_sends(self) -> None:
        clock = _Clock()
        resender, events, _ = _resender(clock, interval_seconds=0)
        clock.now += 10 * _HOUR

        resender.tick_hourly()

        assert events.calls == []


class TestRunLoop:
    async def test_interval_zero_returns_at_once(self) -> None:
        resender, _, _ = _resender(_Clock(), interval_seconds=0)

        await asyncio.wait_for(resender.run_loop(), timeout=1)

    async def test_sleeps_until_due_plus_jitter(self, monkeypatch: pytest.MonkeyPatch) -> None:
        clock = _Clock()
        resender, events, _ = _resender(clock, rng=lambda: 0.5, jitter_seconds=300)
        slept: list[float] = []

        async def fake_sleep(seconds: float) -> None:
            slept.append(seconds)
            clock.now += seconds
            if len(slept) == 3:
                resender.stop()  # the pass after a stop sends nothing

        monkeypatch.setattr("src.infrastructure.tasks.telemetry_emitters.asyncio.sleep", fake_sleep)
        await asyncio.wait_for(resender.run_loop(), timeout=1)

        assert slept == [_HOUR + 150] * 3
        assert events.calls == ["hourly-1", "hourly-2"]

    async def test_is_cancellable(self, monkeypatch: pytest.MonkeyPatch) -> None:
        passes = 0
        real_sleep = asyncio.sleep

        async def fast_sleep(_seconds: float) -> None:
            nonlocal passes
            passes += 1
            await real_sleep(0)

        resender, _, _ = _resender(_Clock())
        monkeypatch.setattr("src.infrastructure.tasks.telemetry_emitters.asyncio.sleep", fast_sleep)
        task = asyncio.create_task(resender.run_loop())
        while passes < 3:
            await real_sleep(0)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    async def test_the_stop_flag_ends_the_loop(self, monkeypatch: pytest.MonkeyPatch) -> None:
        resender, _, _ = _resender(_Clock())

        async def stopping_sleep(_seconds: float) -> None:
            resender.stop()

        monkeypatch.setattr("src.infrastructure.tasks.telemetry_emitters.asyncio.sleep", stopping_sleep)
        await asyncio.wait_for(resender.run_loop(), timeout=1)


# ── The one-block guarantee ──────────────────────────────────────────────────


@dataclass
class _Store:
    configs: dict[str, NodeConfig] = field(default_factory=dict)

    def get(self, _record_type: type, key: str) -> Any | None:
        return self.configs.get(key)

    def get_all(self, _record_type: type) -> list[Any]:
        return list(self.configs.values())


def _trip(node_id: str, alarm_id: int) -> AlarmEvent:
    return AlarmEvent(
        node_id=node_id,
        alarm_id=alarm_id,
        is_active=True,
        causality="binary",
        event_type="alarm_active",
        feature_set="envsns",
        message=f"alarm {alarm_id}",
    )


def _real_chain() -> tuple[AlarmRegistry, AlarmResender]:
    """A real registry and both emitters, with three open alarms."""
    store = _Store(
        {f"node-{i}": NodeConfig(node_id=f"node-{i}", device_id=f"AA:0{i}", name=f"Row {i}") for i in (1, 2, 3)}
    )
    registry = AlarmRegistry(history_duration_hours=24)
    for i in (1, 2, 3):
        registry.get_or_create(f"node-{i}").process_alarm_events([_trip(f"node-{i}", 0)])
    events = AlarmEventTelemetryEmitter(registry)
    events.register()
    counted_set = AlarmCountedSetTelemetryEmitter(lambda: counted_alarm_uuids(store, registry, None))
    registry.add_transition_listener(counted_set.mark_dirty)
    return registry, AlarmResender(events, counted_set, rng=lambda: 0.0)


def _envelopes(caplog: pytest.LogCaptureFixture) -> list[dict[str, Any]]:
    return [r.msg for r in caplog.records if r.name in (_EVENT, _SET)]  # type: ignore[misc]


def test_resend_is_one_unbroken_block(caplog: pytest.LogCaptureFixture) -> None:
    """The cloud applies a set at its lowest part's ``seq``. The set must come
    straight after the lines it restates, above every one of them."""
    _registry, resender = _real_chain()
    caplog.set_level(logging.INFO, logger=_EVENT)
    caplog.set_level(logging.INFO, logger=_SET)
    caplog.clear()

    assert resender.resend("r1") == (3, 1)

    envelopes = _envelopes(caplog)
    lines = [e for e in envelopes if e["channel"] == "alarm_event"]
    (part,) = [e for e in envelopes if e["channel"] == "alarm_counted_set"]
    seqs = [e["seq"] for e in envelopes]
    assert seqs == list(range(seqs[0], seqs[0] + 4))
    assert part["seq"] == max(seqs)
    assert {e["data"]["resync_id"] for e in envelopes} == {"r1"}
    assert sorted(part["data"]["alarm_uuids"]) == sorted(e["data"]["alarm_uuid"] for e in lines)


async def test_a_transition_queued_on_the_loop_lands_after_the_resend(caplog: pytest.LogCaptureFixture) -> None:
    """A live trip that is ready to run when a resend starts cannot run inside it.

    Every transition reaches the emitter on the event loop's one thread. The
    trip is queued first, but the resend never yields, so the trip's line takes
    a ``seq`` above the whole resend — its counted set included.
    """
    registry, resender = _real_chain()
    caplog.set_level(logging.INFO, logger=_EVENT)
    caplog.set_level(logging.INFO, logger=_SET)
    caplog.clear()

    asyncio.get_running_loop().call_soon(registry.get_or_create("node-1").process_alarm_events, [_trip("node-1", 2)])
    resender.resend("r1")
    await asyncio.sleep(0)

    envelopes = _envelopes(caplog)
    trip = envelopes[-1]
    assert trip["data"]["transition"] == "trip"
    assert "resync_id" not in trip["data"]
    resent = envelopes[:-1]
    assert len(resent) == 4
    assert all(e["data"]["resync_id"] == "r1" for e in resent)
    assert trip["seq"] > max(e["seq"] for e in resent)


def test_resend_is_not_a_coroutine() -> None:
    """A coroutine could await between lines and let a live line in."""
    assert not inspect.iscoroutinefunction(AlarmResender.resend)
    assert not inspect.iscoroutinefunction(AlarmResender.handle_request)
    assert not inspect.iscoroutinefunction(AlarmResender.tick_hourly)
