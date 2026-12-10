# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for subsystem-aware alarm keying.

`AlarmManager.active_alarms` / `_recently_acked` key on
`(node_id, feature_set, alarm_id)`, so an alarm_id that collides across
subsystems on one node (envsns bit 1 vs tagctl bit 1 on an envsensor node
that also scans tags) resolves to two distinct alarms — and an ack of one never
suppresses the other.
"""

from __future__ import annotations

import pytest

from src.core.alarms.use_cases.alarm_manager import AlarmEvent, AlarmManager
from src.mesh.features_desc import NODE_SET

pytestmark = pytest.mark.unit


def _active(node_id: str, feature_set: str, alarm_id: int, message: str) -> AlarmEvent:
    return AlarmEvent(
        node_id=node_id,
        alarm_id=alarm_id,
        is_active=True,
        causality="binary",
        event_type="alarm_active",
        feature_set=feature_set,
        message=message,
    )


def _rtn(node_id: str, feature_set: str, alarm_id: int) -> AlarmEvent:
    return AlarmEvent(
        node_id=node_id,
        alarm_id=alarm_id,
        is_active=False,
        causality="binary",
        event_type="alarm_rtn",
        feature_set=feature_set,
    )


class TestCrossSubsystemCollision:
    def test_same_alarm_id_two_subsystems_are_distinct(self) -> None:
        """envsns bit 1 (TEMP_LOW) and tagctl bit 1 (OVERFLOW) coexist as two alarms."""
        mgr = AlarmManager(history_duration_hours=24)
        mgr.process_alarm_events(
            [
                _active("node-1", "envsns", 1, "Temperature below temp_low threshold"),
                _active("node-1", "tagctl", 1, "More tags detected than TAG_MAX_TAGS capacity"),
            ]
        )

        assert ("node-1", "envsns", 1) in mgr.active_alarms
        assert ("node-1", "tagctl", 1) in mgr.active_alarms
        assert len(mgr.active_alarms) == 2
        assert mgr.is_alarm_active("node-1", "envsns", 1)
        assert mgr.is_alarm_active("node-1", "tagctl", 1)
        # The two carry their own labels — no cross-contamination.
        assert mgr.active_alarms[("node-1", "envsns", 1)].message == "Temperature below temp_low threshold"
        assert mgr.active_alarms[("node-1", "tagctl", 1)].message == "More tags detected than TAG_MAX_TAGS capacity"

    def test_rtn_and_ack_of_one_leaves_the_other_active_and_unsuppressed(self) -> None:
        """Acking the envsns alarm must not suppress the colliding tagctl alarm."""
        mgr = AlarmManager(history_duration_hours=24)
        mgr.process_alarm_events(
            [
                _active("node-1", "envsns", 1, "Temperature below temp_low threshold"),
                _active("node-1", "tagctl", 1, "More tags detected than TAG_MAX_TAGS capacity"),
            ]
        )

        # RTN + ack the envsns one only.
        mgr.process_alarm_events([_rtn("node-1", "envsns", 1)])
        envsns_alarm = mgr.active_alarms[("node-1", "envsns", 1)]
        assert mgr.acknowledge_alarm_by_id("node-1", envsns_alarm.id) is True

        # envsns alarm archived; tagctl alarm still active.
        assert ("node-1", "envsns", 1) not in mgr.active_alarms
        assert ("node-1", "tagctl", 1) in mgr.active_alarms
        assert not mgr.is_alarm_active("node-1", "envsns", 1)
        assert mgr.is_alarm_active("node-1", "tagctl", 1)

        # Suppression is keyed per feature_set: the tagctl key is NOT suppressed,
        # so a fresh tagctl RTN would still be processed normally.
        assert mgr._is_recently_acked(("node-1", "envsns", 1))
        assert not mgr._is_recently_acked(("node-1", "tagctl", 1))

    def test_record_ack_is_per_feature_set(self) -> None:
        mgr = AlarmManager(history_duration_hours=24)
        mgr.record_ack("node-1", "envsns", 1)
        assert mgr._is_recently_acked(("node-1", "envsns", 1))
        assert not mgr._is_recently_acked(("node-1", "tagctl", 1))
        assert not mgr._is_recently_acked(("node-1", NODE_SET, 1))
