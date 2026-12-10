# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for RolloutHistoryRing."""

from datetime import UTC, datetime

import pytest

from src.core.firmware.use_cases.rollout_history_ring import RolloutHistoryRing


def _ts(minute: int = 0) -> datetime:
    return datetime(2026, 5, 27, 12, minute, tzinfo=UTC)


def _record(ring: RolloutHistoryRing, rollout_id: str = "r-1", **kwargs):
    defaults = {
        "rollout_id": rollout_id,
        "status": "completed",
        "firmware_targets": {"main": "2.0"},
        "total_devices": 5,
        "devices_completed": 5,
        "devices_failed": 0,
        "created_at": _ts(0),
        "finalized_at": _ts(10),
        "node_ids": ["node-1", "node-2", "node-3", "node-4", "node-5"],
    }
    defaults.update(kwargs)
    return ring.record(**defaults)


@pytest.mark.unit
class TestRolloutHistoryRing:
    def test_record_appends_entry(self):
        ring = RolloutHistoryRing(max_entries=10)
        entry = _record(ring)
        assert entry.rollout_id == "r-1"
        assert entry.status == "completed"
        assert ring.total_count == 1

    def test_get_all_returns_entries(self):
        ring = RolloutHistoryRing(max_entries=10)
        _record(ring, "r-1")
        _record(ring, "r-2")
        _record(ring, "r-3")
        entries = ring.get_all()
        assert len(entries) == 3
        assert [e.rollout_id for e in entries] == ["r-1", "r-2", "r-3"]

    def test_get_by_id_finds_entry(self):
        ring = RolloutHistoryRing(max_entries=10)
        _record(ring, "r-1")
        _record(ring, "r-2")
        result = ring.get_by_id("r-2")
        assert result is not None
        assert result.rollout_id == "r-2"

    def test_get_by_id_returns_none_for_unknown(self):
        ring = RolloutHistoryRing(max_entries=10)
        _record(ring, "r-1")
        assert ring.get_by_id("r-unknown") is None

    def test_eviction_at_capacity(self):
        ring = RolloutHistoryRing(max_entries=3)
        _record(ring, "r-1")
        _record(ring, "r-2")
        _record(ring, "r-3")
        assert ring.total_count == 3

        _record(ring, "r-4")
        assert ring.total_count == 3
        assert ring.get_by_id("r-1") is None
        assert [e.rollout_id for e in ring.get_all()] == ["r-2", "r-3", "r-4"]

    def test_total_count_tracks_correctly(self):
        ring = RolloutHistoryRing(max_entries=10)
        assert ring.total_count == 0
        _record(ring, "r-1")
        assert ring.total_count == 1
        _record(ring, "r-2")
        assert ring.total_count == 2

    def test_entry_preserves_all_fields(self):
        ring = RolloutHistoryRing(max_entries=10)
        entry = ring.record(
            rollout_id="r-99",
            status="cancelled",
            firmware_targets={"main": "1.0", "coproc": "0.5"},
            total_devices=25,
            devices_completed=10,
            devices_failed=3,
            created_at=_ts(0),
            finalized_at=_ts(30),
            node_ids=["wp-a", "wp-b"],
        )
        assert entry.rollout_id == "r-99"
        assert entry.status == "cancelled"
        assert entry.firmware_targets == {"main": "1.0", "coproc": "0.5"}
        assert entry.total_devices == 25
        assert entry.devices_completed == 10
        assert entry.devices_failed == 3
        assert entry.created_at == _ts(0)
        assert entry.finalized_at == _ts(30)
        assert entry.node_ids == ["wp-a", "wp-b"]

    def test_node_ids_defaults_to_empty_list(self):
        ring = RolloutHistoryRing(max_entries=10)
        entry = ring.record(
            rollout_id="r-1",
            status="completed",
            firmware_targets={"main": "1.0"},
            total_devices=0,
            devices_completed=0,
            devices_failed=0,
            created_at=_ts(0),
            finalized_at=_ts(10),
        )
        assert entry.node_ids == []
