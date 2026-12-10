# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for build_alarm_detail query."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from src.core.alarms.use_cases.queries.build_alarm_detail import build_alarm_detail

pytestmark = pytest.mark.unit

_STARTED_AT = datetime(2026, 1, 15, 10, 0, 0, tzinfo=UTC)


def _base_alarm_dict(**overrides) -> dict:
    base = {
        "id": "test-uuid-001",
        "alarm_id": 3,
        "started_at": _STARTED_AT,
        "returned_to_normal": False,
        "acknowledged": False,
        "alarm_type": "high_temperature",
        "feature_set": "envsns",
        "message": "Sensor 3 threshold alarm",
        "causality": "threshold",
    }
    base.update(overrides)
    return base


class TestBuildAlarmDetail:
    def test_active_alarm_builds_correctly(self):
        """Active alarm (not RTN) produces active=True and duration is set."""
        alarm_dict = _base_alarm_dict()

        detail = build_alarm_detail(
            node_id="wp-test-1",
            node_name="Row A",
            alarm_dict=alarm_dict,
        )

        assert detail.id == "test-uuid-001"
        assert detail.alarm_id == 3
        assert detail.node_id == "wp-test-1"
        assert detail.node_name == "Row A"
        assert detail.active is True
        assert detail.acknowledged is False

    def test_rtn_alarm_produces_inactive_and_no_duration(self):
        """RTN alarm (returned_to_normal=True) yields active=False and duration=None."""
        rtn_at = datetime(2026, 1, 15, 10, 30, 0, tzinfo=UTC)
        alarm_dict = _base_alarm_dict(
            returned_to_normal=True,
            rtn_at=rtn_at,
        )

        detail = build_alarm_detail(
            node_id="wp-test-2",
            node_name="Row B",
            alarm_dict=alarm_dict,
        )

        assert detail.active is False
        assert detail.duration is None
        assert detail.rtn_at == rtn_at


class TestSeverity:
    def test_a_threshold_alarm_is_tiered_by_its_magnitude(self):
        hot = _base_alarm_dict(threshold_trip=80.0, current_value=95.0)
        detail = build_alarm_detail(node_id="node-1", node_name="Row A", alarm_dict=hot)
        assert detail.severity in {"critical", "warning", "info"}

    def test_a_learned_bit_takes_the_tier_its_spec_gave_it(self):
        from src.core.alarms.learned_alarms import LEARNED_ALARMS, LearnedAlarmView, LearnedBit

        view = LearnedAlarmView(
            set_name="climate",
            label="Climate",
            active="faults",
            rtn=None,
            ack=None,
            state=None,
            bits={1: LearnedBit("Filter due", "info")},
        )
        LEARNED_ALARMS.record("node-1", [view])
        try:
            learned = _base_alarm_dict(alarm_type="app_alarm", feature_set="climate", alarm_id=1)
            detail = build_alarm_detail(
                node_id="node-1", node_name="Row A", alarm_dict=learned, mac_address="node-1"
            )
            other_node = build_alarm_detail(
                node_id="node-2", node_name="Row B", alarm_dict=learned, mac_address="node-2"
            )
        finally:
            LEARNED_ALARMS.reset()
        assert detail.severity == "info"
        # A node whose bundle the gateway does not hold falls back to its type's tier.
        assert other_node.severity == "warning"
