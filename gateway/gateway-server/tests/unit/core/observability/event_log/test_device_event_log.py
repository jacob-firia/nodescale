# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for DeviceEventLog."""

import pytest

from src.core.observability.use_cases.event_log import DeviceEventLog
from src.mesh.features_desc import NODE_SET


@pytest.mark.unit
class TestRecordDiff:
    def test_creates_event_per_feature_set(self) -> None:
        log = DeviceEventLog()
        diff = {"envsns": {"sample_interval": 0}, NODE_SET: {"uptime": 100}}
        log.record_diff("AA:BB:CC:DD:EE:FF", diff)

        events = log.get_device_events("AA:BB:CC:DD:EE:FF")
        assert len(events) == 2
        feature_sets = {e.feature_set for e in events}
        assert feature_sets == {"envsns", NODE_SET}

    def test_all_events_are_reported_diff_type(self) -> None:
        log = DeviceEventLog()
        log.record_diff("AA:BB:CC:DD:EE:FF", {"envsns": {"sample_interval": 0}})

        events = log.get_device_events("AA:BB:CC:DD:EE:FF")
        assert all(e.event_type == "reported_diff" for e in events)

    def test_skips_none_diff(self) -> None:
        log = DeviceEventLog()
        log.record_diff("AA:BB:CC:DD:EE:FF", None)

        assert log.get_device_events("AA:BB:CC:DD:EE:FF") == []

    def test_skips_empty_diff(self) -> None:
        log = DeviceEventLog()
        log.record_diff("AA:BB:CC:DD:EE:FF", {})

        assert log.get_device_events("AA:BB:CC:DD:EE:FF") == []

    def test_skips_feature_set_with_empty_props(self) -> None:
        log = DeviceEventLog()
        log.record_diff("AA:BB:CC:DD:EE:FF", {"envsns": {}, NODE_SET: {"uptime": 100}})

        events = log.get_device_events("AA:BB:CC:DD:EE:FF")
        assert len(events) == 1
        assert events[0].feature_set == NODE_SET

    def test_properties_stored_correctly(self) -> None:
        log = DeviceEventLog()
        log.record_diff("AA:BB:CC:DD:EE:FF", {"envsns": {"sample_interval": 0, "temp_high": 15.3}})

        events = log.get_device_events("AA:BB:CC:DD:EE:FF")
        assert events[0].properties == {"sample_interval": 0, "temp_high": 15.3}


@pytest.mark.unit
class TestPreviousProperties:
    def test_first_diff_has_no_previous(self) -> None:
        log = DeviceEventLog()
        log.record_diff("DEV-1", {"envsns": {"sample_interval": 0}})

        events = log.get_device_events("DEV-1")
        assert events[0].previous_properties is None

    def test_second_diff_has_previous_values(self) -> None:
        log = DeviceEventLog()
        log.record_diff("DEV-1", {"envsns": {"sample_interval": 0}})
        log.record_diff("DEV-1", {"envsns": {"sample_interval": 1}})

        events = log.get_device_events("DEV-1")
        assert events[0].properties == {"sample_interval": 1}
        assert events[0].previous_properties == {"sample_interval": 0}

    def test_previous_only_includes_changed_keys(self) -> None:
        log = DeviceEventLog()
        log.record_diff("DEV-1", {"envsns": {"sample_interval": 0, "temp_high": 10.0}})
        # Second call: full snapshot but only temp_high changed
        log.record_diff("DEV-1", {"envsns": {"sample_interval": 0, "temp_high": 15.0}})

        events = log.get_device_events("DEV-1")
        # Only temp_high changed, so only that appears
        assert events[0].properties == {"temp_high": 15.0}
        assert events[0].previous_properties == {"temp_high": 10.0}

    def test_unchanged_data_produces_no_event(self) -> None:
        log = DeviceEventLog()
        log.record_diff("DEV-1", {"envsns": {"sample_interval": 0}})
        log.record_diff("DEV-1", {"envsns": {"sample_interval": 0}})

        events = log.get_device_events("DEV-1")
        # Second call had no actual changes, so only 1 event
        assert len(events) == 1

    def test_command_events_have_no_previous(self) -> None:
        log = DeviceEventLog()
        log.record_command("DEV-1", "envsns", "sample_interval", 1)

        events = log.get_device_events("DEV-1")
        assert events[0].previous_properties is None


@pytest.mark.unit
class TestRecordCommand:
    def test_creates_single_event(self) -> None:
        log = DeviceEventLog()
        log.record_command("AA:BB:CC:DD:EE:FF", "envsns", "sample_interval", 1)

        events = log.get_device_events("AA:BB:CC:DD:EE:FF")
        assert len(events) == 1
        assert events[0].event_type == "command_sent"
        assert events[0].feature_set == "envsns"
        assert events[0].properties == {"sample_interval": 1}

    def test_device_id_stored(self) -> None:
        log = DeviceEventLog()
        log.record_command("AA:BB:CC:DD:EE:FF", "envsns", "sample_interval", 1)

        events = log.get_device_events("AA:BB:CC:DD:EE:FF")
        assert events[0].device_id == "AA:BB:CC:DD:EE:FF"

    def test_source_stored(self) -> None:
        log = DeviceEventLog()
        log.record_command("DEV-1", "envsns", "sample_interval", 1, source="Control: Mode")

        events = log.get_device_events("DEV-1")
        assert events[0].source == "Control: Mode"

    def test_source_defaults_to_none(self) -> None:
        log = DeviceEventLog()
        log.record_command("DEV-1", "envsns", "sample_interval", 1)

        events = log.get_device_events("DEV-1")
        assert events[0].source is None

    def test_diff_events_have_no_source(self) -> None:
        log = DeviceEventLog()
        log.record_diff("DEV-1", {"envsns": {"sample_interval": 0}})

        events = log.get_device_events("DEV-1")
        assert events[0].source is None


@pytest.mark.unit
class TestBufferBounds:
    def test_per_feature_set_buffer_evicts_oldest(self) -> None:
        log = DeviceEventLog(per_feature_set_capacity=3)
        for i in range(5):
            log.record_command("AA:BB:CC:DD:EE:FF", "envsns", "sample_interval", i)

        events = log.get_device_events("AA:BB:CC:DD:EE:FF")
        assert len(events) == 3
        # Newest first — values should be 4, 3, 2
        values = [e.properties["sample_interval"] for e in events]
        assert values == [4, 3, 2]

    def test_separate_feature_sets_have_independent_capacity(self) -> None:
        log = DeviceEventLog(per_feature_set_capacity=2)
        # Fill envsns buffer
        for i in range(5):
            log.record_command("DEV-1", "envsns", "sample_interval", i)
        # Fill pwr buffer separately
        for i in range(5):
            log.record_diff("DEV-1", {"pwr": {"vBat": float(i)}})

        events = log.get_device_events("DEV-1")
        # 2 from envsns + 2 from pwr = 4 total
        assert len(events) == 4
        envsns_events = [e for e in events if e.feature_set == "envsns"]
        pwr_events = [e for e in events if e.feature_set == "pwr"]
        assert len(envsns_events) == 2
        assert len(pwr_events) == 2

    def test_global_buffer_evicts_oldest(self) -> None:
        log = DeviceEventLog(global_capacity=3)
        for i in range(5):
            log.record_command(f"DEV-{i}", "envsns", "sample_interval", i)

        events = log.get_recent_events(limit=10)
        assert len(events) == 3
        device_ids = [e.device_id for e in events]
        assert device_ids == ["DEV-4", "DEV-3", "DEV-2"]


@pytest.mark.unit
class TestQueries:
    def test_get_device_events_newest_first(self) -> None:
        log = DeviceEventLog()
        log.record_command("AA:BB:CC:DD:EE:FF", "envsns", "sample_interval", 1)
        log.record_command("AA:BB:CC:DD:EE:FF", "envsns", "sample_interval", 2)

        events = log.get_device_events("AA:BB:CC:DD:EE:FF")
        values = [e.properties["sample_interval"] for e in events]
        assert values == [2, 1]

    def test_get_device_events_merges_across_feature_sets(self) -> None:
        log = DeviceEventLog()
        log.record_diff("DEV-1", {"envsns": {"sample_interval": 0}})
        log.record_diff("DEV-1", {"pwr": {"vBat": 25.0}})

        events = log.get_device_events("DEV-1")
        assert len(events) == 2
        feature_sets = {e.feature_set for e in events}
        assert feature_sets == {"envsns", "pwr"}

    def test_get_device_events_filters_by_type(self) -> None:
        log = DeviceEventLog()
        log.record_command("AA:BB:CC:DD:EE:FF", "envsns", "sample_interval", 1)
        log.record_diff("AA:BB:CC:DD:EE:FF", {"envsns": {"sample_interval": 1}})

        diffs = log.get_device_events("AA:BB:CC:DD:EE:FF", event_type="reported_diff")
        assert len(diffs) == 1
        assert diffs[0].event_type == "reported_diff"

        cmds = log.get_device_events("AA:BB:CC:DD:EE:FF", event_type="command_sent")
        assert len(cmds) == 1
        assert cmds[0].event_type == "command_sent"

    def test_get_device_events_respects_limit(self) -> None:
        log = DeviceEventLog()
        for i in range(10):
            log.record_command("AA:BB:CC:DD:EE:FF", "envsns", "sample_interval", i)

        events = log.get_device_events("AA:BB:CC:DD:EE:FF", limit=3)
        assert len(events) == 3

    def test_get_device_events_returns_empty_for_unknown_device(self) -> None:
        log = DeviceEventLog()
        assert log.get_device_events("UNKNOWN") == []

    def test_get_recent_events_filters_by_type(self) -> None:
        log = DeviceEventLog()
        log.record_command("DEV-1", "envsns", "sample_interval", 1)
        log.record_diff("DEV-2", {NODE_SET: {"uptime": 100}})

        cmds = log.get_recent_events(event_type="command_sent")
        assert len(cmds) == 1
        assert cmds[0].device_id == "DEV-1"


@pytest.mark.unit
class TestLazyBufferCreation:
    def test_buffers_created_on_first_event(self) -> None:
        log = DeviceEventLog()
        assert len(log._buffers) == 0

        log.record_command("DEV-1", "envsns", "sample_interval", 1)
        assert len(log._buffers) == 1
        assert ("DEV-1", "envsns") in log._buffers

    def test_separate_buffers_per_feature_set(self) -> None:
        log = DeviceEventLog()
        log.record_command("DEV-1", "envsns", "sample_interval", 1)
        log.record_diff("DEV-1", {"pwr": {"vBat": 25.0}})

        assert len(log._buffers) == 2
        assert ("DEV-1", "envsns") in log._buffers
        assert ("DEV-1", "pwr") in log._buffers

    def test_separate_buffers_per_device(self) -> None:
        log = DeviceEventLog()
        log.record_command("DEV-1", "envsns", "sample_interval", 1)
        log.record_command("DEV-2", "envsns", "sample_interval", 2)

        assert len(log._buffers) == 2
        assert len(log.get_device_events("DEV-1")) == 1
        assert len(log.get_device_events("DEV-2")) == 1


@pytest.mark.unit
class TestStats:
    def test_fleet_stats(self) -> None:
        log = DeviceEventLog(per_feature_set_capacity=100, global_capacity=2000)
        log.record_command("DEV-1", "envsns", "sample_interval", 1)
        log.record_diff("DEV-2", {NODE_SET: {"uptime": 100}})

        stats = log.get_stats()
        assert stats["device_count"] == 2
        assert stats["buffer_count"] == 2
        assert stats["total_events"] == 2
        assert stats["global_buffer_size"] == 2
        assert stats["global_buffer_capacity"] == 2000
        assert stats["per_feature_set_capacity"] == 100

    def test_device_stats(self) -> None:
        log = DeviceEventLog()
        log.record_command("DEV-1", "envsns", "sample_interval", 1)
        log.record_diff("DEV-1", {NODE_SET: {"uptime": 100}})

        stats = log.get_device_stats("DEV-1")
        assert stats["device_id"] == "DEV-1"
        assert stats["event_count"] == 2
        assert stats["diff_count"] == 1
        assert stats["command_count"] == 1
        assert stats["feature_sets"] == {"envsns": 1, NODE_SET: 1}

    def test_device_stats_unknown_device(self) -> None:
        log = DeviceEventLog()
        stats = log.get_device_stats("UNKNOWN")
        assert "error" in stats
