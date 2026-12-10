# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""FORCE_READ_RETURNED emission from PollResult.forced_targets."""

from src.core.devices.poll_result import ConnectivityInfo, PollResult
from src.core.devices.use_cases.handlers.force_read_event_handler import (
    make_force_read_event_handler,
)
from src.core.observability.use_cases.event_kind import EventKind


class _FakeRing:
    def __init__(self) -> None:
        self.events = []

    def append(self, event) -> None:
        self.events.append(event)


def _result(forced, raw, success=True):
    return PollResult(
        device_id="AA:BB",
        success=success,
        raw_data=raw,
        reason=None,
        connectivity=ConnectivityInfo(
            status="online",
            poll_count=1,
            response_count=1,
            failed_polls=0,
            last_seen=1.0,
            uri=None,
        ),
        forced_targets=forced,
        forced_latency_ms=87.5,
    )


def test_emits_one_event_per_forced_feature_with_targeted_values():
    ring = _FakeRing()
    handler = make_force_read_event_handler(ring)
    handler(
        None,
        _result(
            {"envsns": ["air_temp", "humidity"]},
            {"envsns": {"air_temp": 4.7, "humidity": 0.08, "alarm_hyst": 0.5}},
        ),
    )
    assert len(ring.events) == 1
    ev = ring.events[0]
    assert ev.event_kind == EventKind.FORCE_READ_RETURNED
    assert ev.feature_set == "envsns"
    assert ev.value == {"air_temp": 4.7, "humidity": 0.08}  # iMot not targeted
    assert "latency_ms=87.5" in ev.message


def test_unchanged_value_still_emitted_when_present_in_response():
    # The firmware force-includes targeted props even when unchanged — the
    # whole point: this event records what REPORTED_CHANGE cannot.
    ring = _FakeRing()
    make_force_read_event_handler(ring)(
        None,
        _result({"envsns": ["air_temp"]}, {"envsns": {"air_temp": 4.7}}),
    )
    assert ring.events[0].value == {"air_temp": 4.7}


def test_no_forced_targets_or_failed_poll_emits_nothing():
    ring = _FakeRing()
    handler = make_force_read_event_handler(ring)
    handler(None, _result(None, {"envsns": {"air_temp": 1.0}}))
    handler(None, _result({"envsns": ["air_temp"]}, None, success=False))
    assert ring.events == []


def test_targeted_prop_missing_from_response_recorded_as_absent():
    ring = _FakeRing()
    make_force_read_event_handler(ring)(
        None,
        _result({"envsns": ["air_temp"]}, {"pwr": {"batSoc": 90}}),
    )
    ev = ring.events[0]
    assert ev.value == {}
    assert "absent" in ev.message
