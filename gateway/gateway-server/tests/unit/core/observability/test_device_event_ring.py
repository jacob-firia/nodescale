# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Tests for the DeviceEventRing — in-memory ring buffer for DeviceEvents."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

import pytest

from src.core.observability.use_cases.device_event import DeviceEvent
from src.core.observability.use_cases.device_event_ring import DeviceEventRing
from src.core.observability.use_cases.event_kind import EventKind, Outcome
from src.core.observability.use_cases.source_taxonomy import (
    SourceKind,
    SourceSubsystem,
)

pytestmark = pytest.mark.unit


def _make_event(
    *,
    device_id: str = "AA:BB:CC:DD:EE:FF",
    event_kind: EventKind = EventKind.COMMAND_ISSUED,
    source_kind: SourceKind = SourceKind.OPERATOR,
    source_subsystem: SourceSubsystem = SourceSubsystem.FLEET_WIZARD,
    request_id: str | None = "cmd:abc-123",
    feature_set: str | None = "envsns",
    property_name: str | None = "sample_interval",
    timestamp: datetime | None = None,
) -> DeviceEvent:
    return DeviceEvent(
        event_id=uuid4(),
        timestamp=timestamp or datetime.now(UTC),
        device_id=device_id,
        event_kind=event_kind,
        feature_set=feature_set,
        property_name=property_name,
        value=60,
        previous_value=None,
        source_kind=source_kind,
        source_subsystem=source_subsystem,
        source_actor="alice" if source_kind == SourceKind.OPERATOR else None,
        request_id=request_id,
        outcome=Outcome.PENDING,
        message=None,
    )


class TestBasicAppend:
    def test_append_then_get_recent(self) -> None:
        ring = DeviceEventRing(capacity=10)
        e = _make_event()
        ring.append(e)
        assert ring.get_recent() == [e]

    def test_len_grows_with_appends(self) -> None:
        ring = DeviceEventRing(capacity=10)
        for _ in range(3):
            ring.append(_make_event())
        assert len(ring) == 3


class TestCapacityOverflow:
    def test_oldest_evicted_when_full(self) -> None:
        ring = DeviceEventRing(capacity=3)
        events = [_make_event() for _ in range(5)]
        for e in events:
            ring.append(e)
        # capacity=3, oldest 2 evicted, newest 3 remain
        recent = ring.get_recent()
        assert len(recent) == 3
        # Newest first in get_recent
        assert recent[0].event_id == events[4].event_id
        assert recent[1].event_id == events[3].event_id
        assert recent[2].event_id == events[2].event_id


class TestPerDeviceQuery:
    def test_get_device_events_filters_by_mac(self) -> None:
        ring = DeviceEventRing(capacity=100)
        e1 = _make_event(device_id="AA:AA:AA:AA:AA:AA")
        e2 = _make_event(device_id="BB:BB:BB:BB:BB:BB")
        e3 = _make_event(device_id="AA:AA:AA:AA:AA:AA")
        ring.append(e1)
        ring.append(e2)
        ring.append(e3)
        result = ring.get_device_events("AA:AA:AA:AA:AA:AA")
        assert len(result) == 2
        # Newest first
        assert result[0].event_id == e3.event_id
        assert result[1].event_id == e1.event_id

    def test_get_device_events_unknown_returns_empty(self) -> None:
        ring = DeviceEventRing(capacity=10)
        ring.append(_make_event(device_id="AA:AA:AA:AA:AA:AA"))
        assert ring.get_device_events("CC:CC:CC:CC:CC:CC") == []


class TestFilterByEventKind:
    def test_get_recent_filtered_by_event_kind(self) -> None:
        ring = DeviceEventRing(capacity=10)
        ring.append(_make_event(event_kind=EventKind.COMMAND_ISSUED))
        ring.append(_make_event(event_kind=EventKind.PROPERTY_SYNCED))
        ring.append(_make_event(event_kind=EventKind.REPORTED_DRIFT))
        result = ring.get_recent(event_kinds={EventKind.REPORTED_DRIFT})
        assert len(result) == 1
        assert result[0].event_kind == EventKind.REPORTED_DRIFT


class TestFilterBySourceKind:
    def test_get_recent_filtered_by_source_kind(self) -> None:
        ring = DeviceEventRing(capacity=10)
        ring.append(
            _make_event(
                source_kind=SourceKind.OPERATOR,
                source_subsystem=SourceSubsystem.FLEET_WIZARD,
            )
        )
        ring.append(
            _make_event(
                source_kind=SourceKind.SYNC,
                source_subsystem=SourceSubsystem.TWIN_WINS,
            )
        )
        result = ring.get_recent(source_kinds={SourceKind.SYNC})
        assert len(result) == 1
        assert result[0].source_kind == SourceKind.SYNC


class TestFilterByRequestId:
    def test_get_events_for_request_id(self) -> None:
        ring = DeviceEventRing(capacity=10)
        ring.append(_make_event(request_id="cmd:abc-123"))
        ring.append(_make_event(request_id="cmd:def-456"))
        ring.append(_make_event(request_id="cmd:abc-123"))
        ring.append(_make_event(request_id=None))
        result = ring.get_events_for_request_id("cmd:abc-123")
        assert len(result) == 2


class TestStats:
    def test_get_stats(self) -> None:
        ring = DeviceEventRing(capacity=100)
        ring.append(_make_event(device_id="AA:AA:AA:AA:AA:AA"))
        ring.append(_make_event(device_id="BB:BB:BB:BB:BB:BB"))
        stats = ring.get_stats()
        assert stats["total_events"] == 2
        assert stats["capacity"] == 100
        assert stats["unique_devices"] == 2
