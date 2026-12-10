# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for AlarmManager."""

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from src.core.alarms.use_cases.alarm_manager import AlarmEvent, AlarmManager
from src.mesh.features_desc import NODE_SET

pytestmark = pytest.mark.unit


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_manager(history_hours: Any = 72, config_cache: Any = None) -> Any:
    return AlarmManager(
        history_duration_hours=history_hours,
        config_cache=config_cache,
    )


def _make_event(
    node_id: Any = "node-001",
    alarm_id: Any = 0,
    is_active: Any = True,
    causality: Any = "threshold",
    feature_set: str = "envsns",
    **kwargs: Any,
) -> Any:
    return AlarmEvent(
        node_id=node_id,
        alarm_id=alarm_id,
        is_active=is_active,
        causality=causality,
        feature_set=feature_set,
        **kwargs,
    )


def _make_rtn_event(
    node_id: Any = "node-001",
    alarm_id: Any = 0,
    causality: Any = "threshold",
    feature_set: str = "envsns",
    **kwargs: Any,
) -> Any:
    """Create an RTN (return-to-normal) event."""
    return AlarmEvent(
        node_id=node_id,
        alarm_id=alarm_id,
        is_active=False,
        causality=causality,
        event_type="alarm_rtn",
        feature_set=feature_set,
        **kwargs,
    )


# ---------------------------------------------------------------------------
# TestAlarmManagerInit
# ---------------------------------------------------------------------------


class TestAlarmManagerInit:
    """Tests for AlarmManager.__init__."""

    def test_empty_state(self) -> None:
        mgr = _make_manager()
        assert mgr.active_alarms == {}
        assert mgr.alarms_by_id == {}
        assert len(mgr.alarm_history) == 0
        assert mgr.max_history_size == 200

    def test_configurable_history_duration(self) -> None:
        mgr = _make_manager(history_hours=24)
        assert mgr.history_duration == timedelta(hours=24)

    def test_default_history_duration(self) -> None:
        mgr = _make_manager(history_hours=72)
        assert mgr.history_duration == timedelta(hours=72)

    def test_config_cache_stored(self) -> None:
        cc = {"some": "cache"}
        mgr = _make_manager(config_cache=cc)
        assert mgr.config_cache is cc


# ---------------------------------------------------------------------------
# TestProcessAlarmEvents
# ---------------------------------------------------------------------------


class TestProcessAlarmEvents:
    """Tests for AlarmManager.process_alarm_events."""

    def test_new_alarm_creates_alarm_state(self) -> None:
        mgr = _make_manager()
        event = _make_event()
        mgr.process_alarm_events([event])

        assert len(mgr.active_alarms) == 1
        key = ("node-001", "envsns", 0)
        alarm = mgr.active_alarms[key]
        assert alarm.node_id == "node-001"
        assert alarm.alarm_id == 0
        assert alarm.causality == "threshold"
        assert alarm.returned_to_normal is False
        assert alarm.acknowledged is False
        assert alarm.occurrence_count == 1

    def test_duplicate_active_alarm_is_ignored(self) -> None:
        mgr = _make_manager()
        event1 = _make_event()
        event2 = _make_event()
        mgr.process_alarm_events([event1])
        alarm_id_before = mgr.active_alarms[("node-001", "envsns", 0)].id

        mgr.process_alarm_events([event2])

        # Still only one alarm, same instance
        assert len(mgr.active_alarms) == 1
        assert mgr.active_alarms[("node-001", "envsns", 0)].id == alarm_id_before
        assert mgr.active_alarms[("node-001", "envsns", 0)].occurrence_count == 1

    def test_rtn_event_marks_returned_to_normal(self) -> None:
        mgr = _make_manager()
        mgr.process_alarm_events([_make_event()])
        mgr.process_alarm_events([_make_rtn_event()])

        alarm = mgr.active_alarms[("node-001", "envsns", 0)]
        assert alarm.returned_to_normal is True
        assert alarm.rtn_at is not None

    def test_rtn_then_reactivate_increments_occurrence_count(self) -> None:
        mgr = _make_manager()
        t1 = datetime(2024, 1, 1, 10, 0, 0, tzinfo=UTC)
        t2 = datetime(2024, 1, 1, 10, 30, 0, tzinfo=UTC)
        t3 = datetime(2024, 1, 1, 11, 0, 0, tzinfo=UTC)
        mgr.process_alarm_events([_make_event(timestamp=t1)])
        mgr.process_alarm_events([_make_rtn_event(timestamp=t2)])
        mgr.process_alarm_events([_make_event(timestamp=t3)])

        alarm = mgr.active_alarms[("node-001", "envsns", 0)]
        assert alarm.occurrence_count == 2
        assert alarm.returned_to_normal is False
        assert alarm.rtn_at is None
        assert alarm.previous_rtn_at == t2
        # trip_at must advance to the re-trigger timestamp,
        # while started_at stays pinned to the original trigger. The frontend
        # alarm timeline labels depend on this invariant.
        assert alarm.started_at == t1
        assert alarm.trip_at == t3

    def test_rtn_for_unknown_alarm_uses_event_message(self) -> None:
        mgr = _make_manager()
        mgr.process_alarm_events(
            [
                _make_rtn_event(
                    message="Sensor board absent",
                    feature_set="envsns",
                    causality="binary",
                )
            ]
        )

        key = ("node-001", "envsns", 0)
        alarm = mgr.active_alarms[key]
        assert alarm.returned_to_normal is True
        assert alarm.message == "Sensor board absent"

    def test_rtn_for_unknown_alarm_announces_alarm_cleared(self) -> None:
        """A recovered alarm is a transition its listeners must hear about.

        The gateway sees the RTN bit but never saw the ACTIVE bit (the fault
        came and went inside one poll gap, or the gateway restarted). Creating
        the recovered alarm silently left the device summaries and the cloud
        alarm rail without it.
        """
        heard: list[tuple[str, Any]] = []
        mgr = _make_manager()
        mgr.add_transition_listener(lambda event_type, alarm: heard.append((event_type, alarm)))

        mgr.process_alarm_events([_make_rtn_event()])

        assert [event_type for event_type, _ in heard] == ["alarm_cleared"]
        alarm = heard[0][1]
        assert alarm.returned_to_normal is True
        assert alarm.acknowledged is False
        assert alarm.rtn_at is not None
        assert alarm.node_id == "node-001"
        assert alarm.alarm_id == 0

    def test_repeat_rtn_for_recovered_alarm_does_not_reannounce(self) -> None:
        """Firmware re-reports the RTN bit every poll; only the first one is news."""
        heard: list[str] = []
        mgr = _make_manager()
        mgr.add_transition_listener(lambda event_type, _alarm: heard.append(event_type))

        mgr.process_alarm_events([_make_rtn_event()])
        mgr.process_alarm_events([_make_rtn_event()])
        mgr.process_alarm_events([_make_rtn_event()])

        assert heard == ["alarm_cleared"]

    def test_already_acknowledged_alarm_plus_rtn_archives_immediately(self) -> None:
        mgr = _make_manager()
        mgr.process_alarm_events([_make_event()])
        alarm = mgr.active_alarms[("node-001", "envsns", 0)]
        # Manually acknowledge while still active (simulating edge case)
        alarm.acknowledged = True

        mgr.process_alarm_events([_make_rtn_event()])

        # Should have been archived and removed from active
        assert ("node-001", "envsns", 0) not in mgr.active_alarms
        assert len(mgr.alarm_history) == 1

    def test_non_alarm_event_objects_are_ignored(self) -> None:
        mgr = _make_manager()
        mgr.process_alarm_events(["not an event", 42, None])
        assert len(mgr.active_alarms) == 0

    def test_pre_formatted_message_preserved(self) -> None:
        mgr = _make_manager()
        event = _make_event(
            message="Air temperature high",
            feature_set="envsns",
            causality="binary",
        )
        mgr.process_alarm_events([event])

        alarm = mgr.active_alarms[("node-001", "envsns", 0)]
        assert alarm.message == "Air temperature high"

    def test_multiple_different_alarms_tracked_independently(self) -> None:
        mgr = _make_manager()
        event1 = _make_event(alarm_id=0)
        event2 = _make_event(alarm_id=1)
        event3 = _make_event(node_id="node-002", alarm_id=0)
        mgr.process_alarm_events([event1, event2, event3])

        assert len(mgr.active_alarms) == 3
        assert ("node-001", "envsns", 0) in mgr.active_alarms
        assert ("node-001", "envsns", 1) in mgr.active_alarms
        assert ("node-002", "envsns", 0) in mgr.active_alarms


# ---------------------------------------------------------------------------
# TestAcknowledgeAlarmById
# ---------------------------------------------------------------------------


class TestAcknowledgeAlarmById:
    """Tests for AlarmManager.acknowledge_alarm_by_id."""

    def test_acknowledges_rtn_alarm(self) -> None:
        mgr = _make_manager()
        mgr.process_alarm_events([_make_event()])
        mgr.process_alarm_events([_make_rtn_event()])

        alarm = mgr.active_alarms[("node-001", "envsns", 0)]
        alarm_uuid = alarm.id

        result = mgr.acknowledge_alarm_by_id("node-001", alarm_uuid, "admin")

        assert result is True
        # Should be archived and removed from active
        assert ("node-001", "envsns", 0) not in mgr.active_alarms
        assert alarm_uuid not in mgr.alarms_by_id
        assert len(mgr.alarm_history) == 1
        assert mgr.alarm_history.get_all()[0]["acknowledged"] is True
        assert mgr.alarm_history.get_all()[0]["acknowledged_by"] == "admin"

    def test_rejects_active_alarm(self) -> None:
        mgr = _make_manager()
        mgr.process_alarm_events([_make_event()])
        alarm = mgr.active_alarms[("node-001", "envsns", 0)]

        result = mgr.acknowledge_alarm_by_id("node-001", alarm.id, "admin")

        assert result is False
        # Alarm should still be active
        assert ("node-001", "envsns", 0) in mgr.active_alarms

    def test_rejects_wrong_node(self) -> None:
        mgr = _make_manager()
        mgr.process_alarm_events([_make_event()])
        mgr.process_alarm_events([_make_rtn_event()])
        alarm = mgr.active_alarms[("node-001", "envsns", 0)]

        result = mgr.acknowledge_alarm_by_id("N-999", alarm.id, "admin")

        assert result is False
        assert ("node-001", "envsns", 0) in mgr.active_alarms

    def test_returns_false_for_unknown_uuid(self) -> None:
        mgr = _make_manager()
        result = mgr.acknowledge_alarm_by_id("node-001", "nonexistent-uuid", "admin")
        assert result is False


# ---------------------------------------------------------------------------
# TestAcknowledgeAllAlarms
# ---------------------------------------------------------------------------


class TestAcknowledgeAllAlarms:
    """Tests for AlarmManager.acknowledge_all_alarms."""

    def test_acknowledges_all_rtn_alarms(self) -> None:
        mgr = _make_manager()
        # Create two alarms that RTN
        mgr.process_alarm_events([_make_event(alarm_id=0)])
        mgr.process_alarm_events([_make_event(alarm_id=1)])
        mgr.process_alarm_events([_make_rtn_event(alarm_id=0)])
        mgr.process_alarm_events([_make_rtn_event(alarm_id=1)])

        count = mgr.acknowledge_all_alarms("admin")

        assert count == 2
        assert len(mgr.active_alarms) == 0
        assert len(mgr.alarm_history) == 2
        for record in mgr.alarm_history.get_all():
            assert record["acknowledged"] is True
            assert record["acknowledged_by"] == "admin"

    def test_skips_active_alarms(self) -> None:
        mgr = _make_manager()
        # One RTN, one still active
        mgr.process_alarm_events([_make_event(alarm_id=0)])
        mgr.process_alarm_events([_make_event(alarm_id=1)])
        mgr.process_alarm_events([_make_rtn_event(alarm_id=0)])

        count = mgr.acknowledge_all_alarms("admin")

        assert count == 1
        # Active alarm should remain
        assert len(mgr.active_alarms) == 1
        assert ("node-001", "envsns", 1) in mgr.active_alarms

    def test_returns_zero_when_nothing_to_acknowledge(self) -> None:
        mgr = _make_manager()
        count = mgr.acknowledge_all_alarms("admin")
        assert count == 0

    def test_returns_zero_with_only_active_alarms(self) -> None:
        mgr = _make_manager()
        mgr.process_alarm_events([_make_event()])
        count = mgr.acknowledge_all_alarms("admin")
        assert count == 0
        assert len(mgr.active_alarms) == 1

    def test_skips_already_acknowledged_alarms(self) -> None:
        mgr = _make_manager()
        mgr.process_alarm_events([_make_event(alarm_id=0)])
        mgr.process_alarm_events([_make_event(alarm_id=1)])
        mgr.process_alarm_events([_make_rtn_event(alarm_id=0)])
        mgr.process_alarm_events([_make_rtn_event(alarm_id=1)])

        # Manually acknowledge one first
        alarm0 = mgr.active_alarms[("node-001", "envsns", 0)]
        alarm0.acknowledged = True

        count = mgr.acknowledge_all_alarms("admin")

        # Only alarm_id=1 should be acknowledged (alarm_id=0 was already acked)
        assert count == 1

    def test_user_id_defaults_to_none(self) -> None:
        mgr = _make_manager()
        mgr.process_alarm_events([_make_event()])
        mgr.process_alarm_events([_make_rtn_event()])

        count = mgr.acknowledge_all_alarms()

        assert count == 1
        assert mgr.alarm_history.get_all()[0]["acknowledged_by"] is None


# ---------------------------------------------------------------------------
# TestGetAlarmCounts
# ---------------------------------------------------------------------------


class TestGetAlarmCounts:
    """Tests for AlarmManager.get_alarm_counts."""

    def test_counts_active_unacknowledged(self) -> None:
        mgr = _make_manager()
        mgr.process_alarm_events([_make_event(alarm_id=0)])
        mgr.process_alarm_events([_make_event(alarm_id=1)])

        counts = mgr.get_alarm_counts("node-001")
        assert counts["active_unacknowledged"] == 2
        assert counts["total"] == 2

    def test_counts_rtn(self) -> None:
        mgr = _make_manager()
        mgr.process_alarm_events([_make_event(alarm_id=0)])
        mgr.process_alarm_events([_make_rtn_event(alarm_id=0)])

        counts = mgr.get_alarm_counts("node-001")
        assert counts["rtn"] == 1
        assert counts["active_unacknowledged"] == 0

    def test_ignores_other_nodes(self) -> None:
        mgr = _make_manager()
        mgr.process_alarm_events([_make_event(node_id="node-001")])
        mgr.process_alarm_events([_make_event(node_id="node-002")])

        counts = mgr.get_alarm_counts("node-001")
        assert counts["active_unacknowledged"] == 1
        assert counts["total"] == 1

    def test_empty_counts(self) -> None:
        mgr = _make_manager()
        counts = mgr.get_alarm_counts("node-001")
        assert counts == {
            "active_unacknowledged": 0,
            "active_acknowledged": 0,
            "rtn": 0,
            "total": 0,
            "annunciated": 0,
        }

    def test_total_counts_the_registry_annunciated_counts_the_live(self) -> None:
        """`total` and `annunciated` answer different questions.

        `total` is how many alarms this node has on record in the registry
        -- the size of the thing the buckets partition, so the three buckets
        always sum to it. `annunciated` is how many demand attention right now.
        A recovered alarm is on record and not demanding attention, so the two
        diverge exactly when one exists.
        """
        mgr = _make_manager()
        mgr.process_alarm_events([_make_event(alarm_id=0)])
        mgr.process_alarm_events([_make_event(alarm_id=1)])
        mgr.process_alarm_events([_make_rtn_event(alarm_id=1)])

        counts = mgr.get_alarm_counts("node-001")
        assert counts["total"] == 2
        assert counts["annunciated"] == 1
        assert counts["total"] == (counts["active_unacknowledged"] + counts["active_acknowledged"] + counts["rtn"])

    def test_recovered_acknowledged_alarm_is_in_total_not_annunciated(self) -> None:
        """The recovered-and-acknowledged corner: fully handled, still on record."""
        mgr = _make_manager()
        mgr.process_alarm_events([_make_event(alarm_id=0)])
        mgr.process_alarm_events([_make_rtn_event(alarm_id=0)])
        for alarm in mgr.active_alarms.values():
            alarm.acknowledged = True

        counts = mgr.get_alarm_counts("node-001")
        assert counts["total"] == 1
        assert counts["annunciated"] == 0
        # rtn wins the bucket: a recovered alarm's bucket is rtn whether or
        # not it was acknowledged, which is what keeps annunciated == the sum
        # of the two active buckets.
        assert counts["rtn"] == 1


# ---------------------------------------------------------------------------
# TestHistoryPruning
# ---------------------------------------------------------------------------


class TestHistoryEviction:
    """Tests for AlarmManager history eviction via RingBuffer."""

    def test_evicts_oldest_when_capacity_reached(self) -> None:
        mgr = _make_manager()
        # Replace the RingBuffer with a small capacity for testing
        from src.core.shared.ring_buffer import RingBuffer

        mgr.max_history_size = 3
        mgr.alarm_history = RingBuffer(3)

        # Create and archive 5 alarms
        for i in range(5):
            mgr.process_alarm_events([_make_event(alarm_id=i)])
            mgr.process_alarm_events([_make_rtn_event(alarm_id=i)])
            alarm = mgr.active_alarms[("node-001", "envsns", i)]
            alarm.acknowledge("admin")
            mgr._archive_alarm_to_history(alarm)
            mgr._remove_active_alarm(alarm)

        assert len(mgr.alarm_history) == 3
        # Oldest alarms (0, 1) should have been evicted; 2, 3, 4 remain
        remaining_ids = [r["alarm_id"] for r in mgr.alarm_history.get_all()]
        assert remaining_ids == [2, 3, 4]

    def test_old_records_evicted_by_size(self) -> None:
        """Old records are naturally evicted when the buffer reaches capacity."""
        from src.core.shared.ring_buffer import RingBuffer

        mgr = _make_manager(history_hours=1)
        mgr.alarm_history = RingBuffer(2)

        # Add an old record manually
        old_record = {
            "id": "old-alarm",
            "started_at": datetime.now(UTC) - timedelta(hours=2),
            "node_id": "node-001",
            "alarm_id": 0,
        }
        mgr.alarm_history.append(old_record)

        # Add two more recent records to push the old one out
        for alarm_id in [1, 2]:
            mgr.process_alarm_events([_make_event(alarm_id=alarm_id)])
            mgr.process_alarm_events([_make_rtn_event(alarm_id=alarm_id)])
            alarm = mgr.active_alarms[("node-001", "envsns", alarm_id)]
            alarm.acknowledge("admin")
            mgr._archive_alarm_to_history(alarm)
            mgr._remove_active_alarm(alarm)

        # Old record should have been evicted by size
        for record in mgr.alarm_history.get_all():
            assert record["id"] != "old-alarm"


# ---------------------------------------------------------------------------
# TestAckSuppression — prevents alarm "pop back" after acknowledge
# ---------------------------------------------------------------------------


class TestAckSuppression:
    """After acknowledging an alarm, RTN events for the same key should be
    suppressed for a short window to prevent the alarm from being recreated
    during the optimistic-update-to-firmware-ack gap."""

    def test_rtn_suppressed_after_ack(self) -> None:
        """RTN event for a recently acked alarm should NOT create a new alarm."""
        mgr = _make_manager()

        # Simulate: alarm triggers, returns to normal, gets acknowledged
        mgr.process_alarm_events([_make_event(alarm_id=0)])
        mgr.process_alarm_events([_make_rtn_event(alarm_id=0)])
        alarm = mgr.active_alarms[("node-001", "envsns", 0)]
        alarm.acknowledge("admin")
        mgr._archive_alarm_to_history(alarm)
        mgr._remove_active_alarm(alarm)
        mgr.record_ack("node-001", "envsns", 0)

        # Next poll: firmware still has RTN bit set (ack not yet processed)
        mgr.process_alarm_events([_make_rtn_event(alarm_id=0)])

        # Should NOT recreate the alarm
        assert ("node-001", "envsns", 0) not in mgr.active_alarms

    def test_rtn_allowed_after_suppression_expires(self) -> None:
        """After suppression window expires, RTN events create alarms normally."""
        mgr = _make_manager()
        mgr._ack_suppression_seconds = 0  # Expire immediately

        mgr.record_ack("node-001", "envsns", 0)

        # RTN event after expiry should create a recovered alarm
        mgr.process_alarm_events([_make_rtn_event(alarm_id=0)])

        assert ("node-001", "envsns", 0) in mgr.active_alarms

    def test_rtn_allowed_for_different_alarm(self) -> None:
        """Suppression only applies to the specific alarm that was acked."""
        mgr = _make_manager()
        mgr.record_ack("node-001", "envsns", 0)

        # RTN for alarm_id=1 (different alarm) should still create
        mgr.process_alarm_events([_make_rtn_event(alarm_id=1)])

        assert ("node-001", "envsns", 1) in mgr.active_alarms

    def test_active_alarm_not_suppressed(self) -> None:
        """Active alarm events are never suppressed — only RTN recreation."""
        mgr = _make_manager()
        mgr.record_ack("node-001", "envsns", 0)

        # Active alarm should still be processed
        mgr.process_alarm_events([_make_event(alarm_id=0)])

        assert ("node-001", "envsns", 0) in mgr.active_alarms

    def test_acknowledge_by_id_records_suppression(self) -> None:
        """acknowledge_alarm_by_id should record suppression automatically."""
        mgr = _make_manager()
        mgr.process_alarm_events([_make_event(alarm_id=5)])
        mgr.process_alarm_events([_make_rtn_event(alarm_id=5)])

        alarm = mgr.active_alarms[("node-001", "envsns", 5)]
        mgr.acknowledge_alarm_by_id("node-001", alarm.id, "admin")

        # Should be in recently_acked
        assert mgr._is_recently_acked(("node-001", "envsns", 5))

    def test_acknowledge_all_records_suppression(self) -> None:
        """acknowledge_all_alarms should record suppression for each alarm."""
        mgr = _make_manager()
        mgr.process_alarm_events([_make_event(alarm_id=0)])
        mgr.process_alarm_events([_make_event(alarm_id=1)])
        mgr.process_alarm_events([_make_rtn_event(alarm_id=0)])
        mgr.process_alarm_events([_make_rtn_event(alarm_id=1)])

        mgr.acknowledge_all_alarms("admin")

        assert mgr._is_recently_acked(("node-001", "envsns", 0))
        assert mgr._is_recently_acked(("node-001", "envsns", 1))


# ---------------------------------------------------------------------------
# TestAutoClearAlarm
# ---------------------------------------------------------------------------


class TestAutoClearAlarm:
    """Tests for AlarmManager.auto_clear_alarm."""

    def test_clears_existing_alarm(self) -> None:
        """auto_clear_alarm sets RTN, acknowledges, archives, and removes."""
        mgr = _make_manager()
        mgr.process_alarm_events([_make_event(alarm_id=63, causality="binary", feature_set=NODE_SET)])
        assert ("node-001", NODE_SET, 63) in mgr.active_alarms

        result = mgr.auto_clear_alarm("node-001", NODE_SET, 63, "system:auto_reconnect")

        assert result is True
        assert ("node-001", NODE_SET, 63) not in mgr.active_alarms
        assert len(mgr.alarm_history) == 1
        archived = mgr.alarm_history.get_all()[0]
        assert archived["acknowledged"] is True
        assert archived["acknowledged_by"] == "system:auto_reconnect"
        assert archived["returned_to_normal"] is True

    def test_returns_false_when_no_alarm(self) -> None:
        """auto_clear_alarm returns False when no matching active alarm exists."""
        mgr = _make_manager()

        result = mgr.auto_clear_alarm("node-001", NODE_SET, 63, "system:auto_reconnect")

        assert result is False
        assert len(mgr.alarm_history) == 0

    def test_announces_alarm_cleared(self) -> None:
        """auto_clear_alarm announces alarm_cleared to the transition listeners."""
        heard: list[str] = []
        mgr = _make_manager()
        mgr.process_alarm_events([_make_event(alarm_id=63, causality="binary", feature_set=NODE_SET)])
        mgr.add_transition_listener(lambda event_type, _alarm: heard.append(event_type))

        mgr.auto_clear_alarm("node-001", NODE_SET, 63, "system:auto_reconnect")

        assert heard == ["alarm_cleared"]
