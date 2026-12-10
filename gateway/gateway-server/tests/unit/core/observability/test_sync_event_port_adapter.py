# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Tests for SyncEventPortAdapter — bridges SyncEventPort to DeviceEventRing."""

from __future__ import annotations

from datetime import UTC
from uuid import UUID

import pytest

from src.core.observability.use_cases.device_event_ring import DeviceEventRing
from src.core.observability.use_cases.event_kind import EventKind, Outcome
from src.core.observability.use_cases.source_taxonomy import (
    SourceKind,
    SourceSubsystem,
)
from src.core.observability.use_cases.sync_event_port_adapter import (
    SyncEventPortAdapter,
)

pytestmark = pytest.mark.unit


class TestSyncEventPortAdapter:
    def test_emit_appends_to_ring(self) -> None:
        ring = DeviceEventRing(capacity=10)
        adapter = SyncEventPortAdapter(ring)
        adapter.emit(
            device_id="AA:BB:CC:DD:EE:FF",
            event_kind=EventKind.COMMAND_ISSUED,
            feature_set="envsns",
            property_name="manAngle",
            value=45,
            previous_value=None,
            source_kind=SourceKind.OPERATOR,
            source_subsystem=SourceSubsystem.PROPERTIES_PAGE,
            source_actor="alice",
            request_id="cmd:abc-123",
            outcome=Outcome.PENDING,
            message=None,
        )
        events = ring.get_recent()
        assert len(events) == 1
        assert events[0].device_id == "AA:BB:CC:DD:EE:FF"
        assert events[0].event_kind == EventKind.COMMAND_ISSUED
        assert events[0].source_kind == SourceKind.OPERATOR
        assert events[0].request_id == "cmd:abc-123"

    def test_emit_assigns_uuid_and_utc_timestamp(self) -> None:
        ring = DeviceEventRing(capacity=10)
        adapter = SyncEventPortAdapter(ring)
        adapter.emit(
            device_id="AA:BB:CC:DD:EE:FF",
            event_kind=EventKind.PROPERTY_SYNCED,
            feature_set="envsns",
            property_name="manAngle",
            value=45,
            previous_value=None,
            source_kind=SourceKind.OPERATOR,
            source_subsystem=SourceSubsystem.PROPERTIES_PAGE,
            source_actor="alice",
            request_id=None,
            outcome=Outcome.SYNCED,
        )
        event = ring.get_recent()[0]
        assert isinstance(event.event_id, UUID)
        assert event.timestamp.tzinfo == UTC

    def test_emit_never_raises_on_internal_failure(self) -> None:
        # If the ring raises, the adapter must swallow it
        class _BrokenRing:
            def append(self, _event: object) -> None:
                raise RuntimeError("boom")

        adapter = SyncEventPortAdapter(_BrokenRing())  # type: ignore[arg-type]
        # Must not raise
        adapter.emit(
            device_id="AA:BB:CC:DD:EE:FF",
            event_kind=EventKind.COMMAND_ISSUED,
            feature_set="envsns",
            property_name="manAngle",
            value=45,
            previous_value=None,
            source_kind=SourceKind.OPERATOR,
            source_subsystem=SourceSubsystem.PROPERTIES_PAGE,
            source_actor="alice",
            request_id=None,
            outcome=Outcome.PENDING,
        )


def test_get_and_reset_counters_tallies_emissions_and_resets() -> None:
    """Counters increment by EventKind on each emit() and zero on snapshot."""
    ring = DeviceEventRing(capacity=100)
    adapter = SyncEventPortAdapter(ring)

    common_kwargs = {
        "device_id": "N-10",
        "feature_set": "envsns",
        "property_name": "mode",
        "value": "MANUAL",
        "previous_value": None,
        "source_kind": SourceKind.OPERATOR,
        "source_subsystem": SourceSubsystem.PROPERTIES_PAGE,
        "source_actor": "alice",
        "request_id": None,
    }

    adapter.emit(event_kind=EventKind.PROPERTY_SYNCED, outcome=Outcome.SYNCED, **common_kwargs)
    adapter.emit(event_kind=EventKind.PROPERTY_SYNCED, outcome=Outcome.SYNCED, **common_kwargs)
    adapter.emit(event_kind=EventKind.PROPERTY_SENT, outcome=Outcome.SENT, **common_kwargs)
    adapter.emit(event_kind=EventKind.PROPERTY_ERROR, outcome=Outcome.ERROR, **common_kwargs)
    adapter.emit(event_kind=EventKind.REPORTED_DRIFT, outcome=Outcome.SYNCED, **common_kwargs)
    adapter.emit(
        event_kind=EventKind.PROPERTY_OFFLINE_QUEUED,
        outcome=Outcome.OFFLINE,
        **common_kwargs,
    )

    snapshot = adapter.get_and_reset_counters()
    assert snapshot == {
        "fire_and_forget_count": 1,
        "synced_count": 2,
        "not_synced_count": 1,
        "drifted_count": 1,
        "offline_queued_count": 1,
    }

    # Second snapshot must be all zeros (reset semantics).
    assert adapter.get_and_reset_counters() == {
        "fire_and_forget_count": 0,
        "synced_count": 0,
        "not_synced_count": 0,
        "drifted_count": 0,
        "offline_queued_count": 0,
    }
