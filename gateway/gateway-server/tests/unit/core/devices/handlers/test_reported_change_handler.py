# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for the REPORTED_CHANGE ingestion handler."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from src.core.devices.use_cases.handlers.reported_change_handler import (
    make_reported_change_handler,
)
from src.core.observability.use_cases.device_event_ring import DeviceEventRing
from src.core.observability.use_cases.event_kind import EventKind, Outcome
from src.core.observability.use_cases.source_taxonomy import (
    SourceKind,
    SourceSubsystem,
)
from src.mesh.features_desc import NODE_SET

pytestmark = pytest.mark.unit


def _node(mac: str = "AA:BB:CC:DD:EE:FF") -> SimpleNamespace:
    """Minimal node stand-in — the handler only reads ``.mac``."""
    return SimpleNamespace(mac=mac)


class TestReportedChangeHandler:
    def test_emits_one_event_per_feature_set(self) -> None:
        ring = DeviceEventRing(capacity=10)
        handler = make_reported_change_handler(ring)
        handler(
            _node(),
            {
                NODE_SET: {"uptime": 900},
                "envsns": {"temp_high": 60.0, "temp_low": 60.0},
            },
        )
        events = ring.get_recent()
        # Two feature sets → two events, both flagged REPORTED_CHANGE.
        assert len(events) == 2
        kinds = {e.feature_set for e in events}
        assert kinds == {NODE_SET, "envsns"}
        for evt in events:
            assert evt.event_kind == EventKind.REPORTED_CHANGE
            assert evt.source_kind == SourceKind.SYNC
            assert evt.source_subsystem == SourceSubsystem.POLL_OBSERVED
            assert evt.outcome == Outcome.OBSERVED
            assert evt.device_id == "AA:BB:CC:DD:EE:FF"
            assert evt.property_name is None  # whole-feature-set snapshot

    def test_payload_preserves_full_feature_set(self) -> None:
        ring = DeviceEventRing(capacity=10)
        handler = make_reported_change_handler(ring)
        handler(_node(), {"envsns": {"temp_high": 60.0, "temp_low": 75.0}})
        evt = ring.get_recent()[0]
        # ``value`` holds the entire decoded feature-set dict — the whole
        # wire payload.
        assert evt.value == {"temp_high": 60.0, "temp_low": 75.0}

    def test_empty_update_is_a_no_op(self) -> None:
        ring = DeviceEventRing(capacity=10)
        handler = make_reported_change_handler(ring)
        handler(_node(), {})
        assert ring.get_recent() == []

    def test_skips_non_dict_feature_values(self) -> None:
        """Defensive: any decoder change that emits non-dict values is ignored.

        Without this guard a malformed entry would slip a non-dict ``value``
        into the ring, breaking downstream consumers that expect dicts.
        """
        ring = DeviceEventRing(capacity=10)
        handler = make_reported_change_handler(ring)
        handler(_node(), {NODE_SET: "not-a-dict", "envsns": {"temp_high": 60.0}})
        events = ring.get_recent()
        assert len(events) == 1
        assert events[0].feature_set == "envsns"

    def test_missing_mac_attribute_is_a_no_op(self) -> None:
        """A node-like without ``.mac`` is skipped — defensive against test stubs."""
        ring = DeviceEventRing(capacity=10)
        handler = make_reported_change_handler(ring)
        handler(SimpleNamespace(), {NODE_SET: {"uptime": 900}})
        assert ring.get_recent() == []
