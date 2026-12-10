# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for AlarmConfigCache: each device's thresholds, and the source a pack builds."""

from __future__ import annotations

from typing import Any

import pytest

from src.core.alarms.use_cases.alarm_manager import AlarmConfigCache

pytestmark = pytest.mark.unit


class BuoySource:
    """A test pack's threshold source: names its buoys' channels and says which colour each is."""

    def __init__(self, **channels: str) -> None:
        self.channels = {int(k.removeprefix("ch")): v for k, v in channels.items()}

    def channel_name(self, node_id: str, channel: int) -> str | None:
        return self.channels.get(channel)

    def describe(self, node_id: str) -> dict[str, Any]:
        return {"buoy_colour": "red", "node": node_id}


class TestSource:
    """The engine asks the attached source; without one it gets generic answers."""

    def test_without_a_source_no_channel_is_named(self) -> None:
        cache = AlarmConfigCache()
        assert cache.source is None
        assert cache.channel_name("node-1", 0) is None
        assert cache.describe("node-1") == {}

    def test_the_attached_source_names_channels(self) -> None:
        cache = AlarmConfigCache()
        source = BuoySource(ch0="Keel", ch1="Mast")
        cache.attach_source(source)

        assert cache.source is source
        assert (cache.channel_name("node-1", 0), cache.channel_name("node-1", 7)) == ("Keel", None)

    def test_the_attached_source_describes_a_device(self) -> None:
        cache = AlarmConfigCache()
        cache.attach_source(BuoySource())

        assert cache.describe("node-1") == {"buoy_colour": "red", "node": "node-1"}


# ---------------------------------------------------------------------------
# Threshold operations
# ---------------------------------------------------------------------------


class TestThresholdSetAndGet:
    """Tests for set_threshold + get_threshold."""

    def test_set_and_get_returns_config(self) -> None:
        cache = AlarmConfigCache()
        cfg = {"alarm_id": 0, "threshold_trip": 85.0}
        cache.set_threshold("node-1", 0, cfg)
        assert cache.get_threshold("node-1", 0) == cfg

    def test_get_missing_returns_none(self) -> None:
        cache = AlarmConfigCache()
        assert cache.get_threshold("node-1", 0) is None

    def test_get_wrong_node_returns_none(self) -> None:
        cache = AlarmConfigCache()
        cache.set_threshold("node-1", 0, {"alarm_id": 0})
        assert cache.get_threshold("node-2", 0) is None

    def test_get_wrong_alarm_id_returns_none(self) -> None:
        cache = AlarmConfigCache()
        cache.set_threshold("node-1", 0, {"alarm_id": 0})
        assert cache.get_threshold("node-1", 1) is None

    def test_overwrite_existing(self) -> None:
        cache = AlarmConfigCache()
        cache.set_threshold("node-1", 0, {"alarm_id": 0, "old": True})
        cache.set_threshold("node-1", 0, {"alarm_id": 0, "new": True})
        assert cache.get_threshold("node-1", 0) == {"alarm_id": 0, "new": True}

    def test_multiple_alarms_per_node(self) -> None:
        cache = AlarmConfigCache()
        cache.set_threshold("node-1", 0, {"alarm_id": 0})
        cache.set_threshold("node-1", 1, {"alarm_id": 1})
        result0 = cache.get_threshold("node-1", 0)
        assert result0 is not None
        assert result0["alarm_id"] == 0
        result1 = cache.get_threshold("node-1", 1)
        assert result1 is not None
        assert result1["alarm_id"] == 1


class TestSetThresholdsForNode:
    """Tests for set_thresholds_for_node — replaces all for that node."""

    def test_replaces_existing_configs(self) -> None:
        cache = AlarmConfigCache()
        cache.set_threshold("node-1", 0, {"alarm_id": 0, "old": True})
        cache.set_threshold("node-1", 1, {"alarm_id": 1, "old": True})

        new_configs = [
            {"alarm_id": 2, "new": True},
            {"alarm_id": 3, "new": True},
        ]
        cache.set_thresholds_for_node("node-1", new_configs)

        assert cache.get_threshold("node-1", 0) is None
        assert cache.get_threshold("node-1", 1) is None
        assert cache.get_threshold("node-1", 2) == {"alarm_id": 2, "new": True}
        assert cache.get_threshold("node-1", 3) == {"alarm_id": 3, "new": True}

    def test_does_not_affect_other_nodes(self) -> None:
        cache = AlarmConfigCache()
        cache.set_threshold("node-1", 0, {"alarm_id": 0})
        cache.set_threshold("node-2", 0, {"alarm_id": 0, "keep": True})

        cache.set_thresholds_for_node("node-1", [{"alarm_id": 5}])
        assert cache.get_threshold("node-2", 0) == {"alarm_id": 0, "keep": True}

    def test_empty_configs_clears_node_thresholds(self) -> None:
        cache = AlarmConfigCache()
        cache.set_threshold("node-1", 0, {"alarm_id": 0})
        cache.set_thresholds_for_node("node-1", [])
        assert cache.get_threshold("node-1", 0) is None


class TestGetThresholdsForNode:
    """Tests for get_thresholds_for_node."""

    def test_returns_all_configs(self) -> None:
        cache = AlarmConfigCache()
        cache.set_threshold("node-1", 0, {"alarm_id": 0})
        cache.set_threshold("node-1", 3, {"alarm_id": 3})
        cache.set_threshold("node-2", 0, {"alarm_id": 0})

        result = cache.get_thresholds_for_node("node-1")
        assert len(result) == 2
        alarm_ids = {cfg["alarm_id"] for cfg in result}
        assert alarm_ids == {0, 3}

    def test_returns_empty_for_unknown_node(self) -> None:
        cache = AlarmConfigCache()
        assert cache.get_thresholds_for_node("node-999") == []


# ---------------------------------------------------------------------------
# Clear operations
# ---------------------------------------------------------------------------


class TestClearNode:
    """Tests for clear_node: a node's thresholds go, others' stay."""

    def test_clears_thresholds(self) -> None:
        cache = AlarmConfigCache()
        cache.set_threshold("node-1", 0, {"alarm_id": 0})
        cache.set_threshold("node-1", 1, {"alarm_id": 1})

        cache.clear_node("node-1")

        assert cache.get_threshold("node-1", 0) is None
        assert cache.get_threshold("node-1", 1) is None

    def test_does_not_affect_other_nodes(self) -> None:
        cache = AlarmConfigCache()
        cache.set_threshold("node-1", 0, {"alarm_id": 0})
        cache.set_threshold("node-2", 0, {"alarm_id": 0})

        cache.clear_node("node-1")

        assert cache.get_threshold("node-2", 0) is not None

    def test_noop_for_unknown_node(self) -> None:
        cache = AlarmConfigCache()
        cache.clear_node("node-999")  # Should not raise


class TestClearAll:
    """Tests for clear_all: every node's thresholds go."""

    def test_empties_everything(self) -> None:
        cache = AlarmConfigCache()
        cache.set_threshold("node-1", 0, {"alarm_id": 0})
        cache.set_threshold("node-2", 1, {"alarm_id": 1})

        cache.clear_all()

        assert cache.get_threshold("node-1", 0) is None
        assert cache.get_threshold("node-2", 1) is None

    def test_clear_empty_cache_is_noop(self) -> None:
        cache = AlarmConfigCache()
        cache.clear_all()  # Should not raise
