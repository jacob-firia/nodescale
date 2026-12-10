# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for clear_rtn_alarms command."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from src.core.alarms.use_cases.commands.clear_rtn_alarms import clear_rtn_alarms
from src.core.devices.exceptions.node_not_found import NodeNotFoundError

pytestmark = pytest.mark.unit


def _make_alarm(node_id: str, alarm_id: int, *, returned_to_normal: bool, acknowledged: bool) -> MagicMock:
    alarm = MagicMock()
    alarm.node_id = node_id
    alarm.alarm_id = alarm_id
    alarm.returned_to_normal = returned_to_normal
    alarm.acknowledged = acknowledged
    return alarm


def _make_mgr(node_id: str, active_alarms: dict) -> MagicMock:
    mgr = MagicMock()
    mgr.active_alarms = active_alarms
    mgr.get_alarm_counts.return_value = {
        "active_unacknowledged": 0,
        "active_acknowledged": 0,
        "rtn": 0,
        "total": 0,
    }
    # _remove_active_alarm is called per cleared alarm; let it be a no-op mock.
    return mgr


def _make_registry(node_id: str, mgr: MagicMock) -> MagicMock:
    registry = MagicMock()
    registry.get.side_effect = lambda wp_id: mgr if wp_id == node_id else None
    return registry


class TestClearRtnAlarms:
    def test_clears_rtn_acknowledged_alarms(self):
        """Alarms that are both RTN and acknowledged are removed; cleared_count matches."""
        node_id = "wp-clear-1"
        alarm_rtn_acked = _make_alarm(node_id, alarm_id=0, returned_to_normal=True, acknowledged=True)
        alarm_active = _make_alarm(node_id, alarm_id=1, returned_to_normal=False, acknowledged=False)

        active_alarms = {
            (node_id, 0): alarm_rtn_acked,
            (node_id, 1): alarm_active,
        }
        mgr = _make_mgr(node_id, active_alarms)
        registry = _make_registry(node_id, mgr)

        result = clear_rtn_alarms(alarm_registry=registry, node_id=node_id)

        assert result.cleared_count == 1
        assert result.node_id == node_id
        # _remove_active_alarm should have been called once for the RTN+acked alarm.
        mgr._remove_active_alarm.assert_called_once_with(alarm_rtn_acked)

    def test_response_carries_annunciated_beside_total(self):
        """The breakdown reports both numbers: on record, and demanding attention.

        A node holding only recovered-unacked alarms is the shape that
        made a single `total` ambiguous: it has 2 on record and 0 demanding
        attention, and a response saying rtn=2 total=0 read as arithmetic
        nonsense to anyone holding the other meaning of the word.
        """
        node_id = "wp-clear-3"
        mgr = _make_mgr(node_id, {})
        mgr.get_alarm_counts.return_value = {
            "active_unacknowledged": 0,
            "active_acknowledged": 0,
            "rtn": 2,
            "total": 2,
            "annunciated": 0,
        }
        registry = _make_registry(node_id, mgr)

        result = clear_rtn_alarms(alarm_registry=registry, node_id=node_id)

        assert result.alarm_counts.total == 2
        assert result.alarm_counts.annunciated == 0
        assert result.alarm_counts.rtn == 2

    def test_unknown_node_raises_not_found(self):
        """clear_rtn_alarms raises NodeNotFoundError for an unregistered node."""
        registry = MagicMock()
        registry.get.return_value = None

        with pytest.raises(NodeNotFoundError):
            clear_rtn_alarms(alarm_registry=registry, node_id="wp-missing")

    def test_no_clearable_alarms_returns_zero(self):
        """Node with only active (non-RTN) alarms yields cleared_count == 0."""
        node_id = "wp-clear-2"
        alarm_active = _make_alarm(node_id, alarm_id=0, returned_to_normal=False, acknowledged=False)
        alarm_rtn_unacked = _make_alarm(node_id, alarm_id=1, returned_to_normal=True, acknowledged=False)

        active_alarms = {
            (node_id, 0): alarm_active,
            (node_id, 1): alarm_rtn_unacked,
        }
        mgr = _make_mgr(node_id, active_alarms)
        registry = _make_registry(node_id, mgr)

        result = clear_rtn_alarms(alarm_registry=registry, node_id=node_id)

        assert result.cleared_count == 0
        mgr._remove_active_alarm.assert_not_called()
