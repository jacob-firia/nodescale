# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for derive_node_alarm_summary."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from src.core.devices.enums import NodeStatusEnum
from src.core.devices.rules.derive_node_alarm_summary import (
    derive_node_alarm_summary,
)

pytestmark = pytest.mark.unit


def _registry(alarms_by_node: dict[str, list[MagicMock]]) -> MagicMock:
    """Build a mock AlarmRegistry whose `.get(node_id).active_alarms`
    returns a dict of MagicMock alarms with `.acknowledged` and
    `.returned_to_normal` attributes."""
    registry = MagicMock()

    def get(node_id: str) -> MagicMock | None:
        if node_id not in alarms_by_node:
            return None
        mgr = MagicMock()
        mgr.active_alarms = {(node_id, i): a for i, a in enumerate(alarms_by_node[node_id])}
        return mgr

    registry.get.side_effect = get
    return registry


def _alarm(*, acknowledged: bool, returned_to_normal: bool) -> MagicMock:
    a = MagicMock()
    a.acknowledged = acknowledged
    a.returned_to_normal = returned_to_normal
    return a


class TestDeriveNodeAlarmSummary:
    def test_registry_none_returns_zero_and_normal_when_online(self) -> None:
        count, has_unacknowledged, status = derive_node_alarm_summary(
            alarm_registry=None,
            node_id="N-1",
            is_online=True,
        )
        assert count == 0
        assert has_unacknowledged is False
        assert status is NodeStatusEnum.NORMAL

    def test_registry_none_returns_zero_and_offline_when_offline(self) -> None:
        count, has_unacknowledged, status = derive_node_alarm_summary(
            alarm_registry=None,
            node_id="N-1",
            is_online=False,
        )
        assert count == 0
        assert has_unacknowledged is False
        assert status is NodeStatusEnum.OFFLINE

    def test_node_id_none_returns_zero_and_normal(self) -> None:
        registry = _registry({"N-1": [_alarm(acknowledged=False, returned_to_normal=False)]})
        count, has_unacknowledged, status = derive_node_alarm_summary(
            alarm_registry=registry,
            node_id=None,
            is_online=True,
        )
        assert count == 0
        assert has_unacknowledged is False
        assert status is NodeStatusEnum.NORMAL

    def test_unregistered_node_returns_zero_and_normal(self) -> None:
        registry = _registry({"WP-OTHER": [_alarm(acknowledged=False, returned_to_normal=False)]})
        count, has_unacknowledged, status = derive_node_alarm_summary(
            alarm_registry=registry,
            node_id="N-1",
            is_online=True,
        )
        assert count == 0
        assert has_unacknowledged is False
        assert status is NodeStatusEnum.NORMAL

    def test_unacked_alarm_online_returns_alarm(self) -> None:
        registry = _registry({"N-1": [_alarm(acknowledged=False, returned_to_normal=False)]})
        count, has_unacknowledged, status = derive_node_alarm_summary(
            alarm_registry=registry,
            node_id="N-1",
            is_online=True,
        )
        assert count == 1
        assert has_unacknowledged is True
        assert status is NodeStatusEnum.ALARM

    def test_acked_active_alarm_online_returns_acknowledged(self) -> None:
        registry = _registry({"N-1": [_alarm(acknowledged=True, returned_to_normal=False)]})
        count, has_unacknowledged, status = derive_node_alarm_summary(
            alarm_registry=registry,
            node_id="N-1",
            is_online=True,
        )
        assert count == 1
        assert has_unacknowledged is False
        assert status is NodeStatusEnum.ACKNOWLEDGED

    def test_rtn_alarm_online_returns_rtn(self) -> None:
        registry = _registry({"N-1": [_alarm(acknowledged=True, returned_to_normal=True)]})
        count, has_unacknowledged, status = derive_node_alarm_summary(
            alarm_registry=registry,
            node_id="N-1",
            is_online=True,
        )
        # The alarm is on the device and on its pages; it is not a live one.
        assert count == 0
        assert has_unacknowledged is False
        assert status is NodeStatusEnum.NORMAL

    def test_a_recovered_unacknowledged_alarm_is_not_a_live_alarm(self) -> None:
        """An alarm that returned to normal and was never acknowledged is not live.

        Counted as unacknowledged here, it would resolve the status chain to
        ALARM before it ever reached its own RTN rung -- a device that recovered
        on its own would paint red, on every roster, until someone acked it by hand.
        """
        registry = _registry({"N-1": [_alarm(acknowledged=False, returned_to_normal=True)]})
        count, has_unacknowledged, status = derive_node_alarm_summary(
            alarm_registry=registry,
            node_id="N-1",
            is_online=True,
        )
        assert count == 0
        assert has_unacknowledged is False
        assert status is NodeStatusEnum.NORMAL

    def test_a_live_alarm_beside_a_recovered_one_counts_once(self) -> None:
        """Two alarms on the device, one condition still happening."""
        registry = _registry(
            {
                "N-1": [
                    _alarm(acknowledged=False, returned_to_normal=False),
                    _alarm(acknowledged=False, returned_to_normal=True),
                ]
            }
        )
        count, has_unacknowledged, status = derive_node_alarm_summary(
            alarm_registry=registry,
            node_id="N-1",
            is_online=True,
        )
        assert count == 1
        assert has_unacknowledged is True
        assert status is NodeStatusEnum.ALARM

    def test_offline_overrides_alarm_priority(self) -> None:
        registry = _registry({"N-1": [_alarm(acknowledged=False, returned_to_normal=False)]})
        count, has_unacknowledged, status = derive_node_alarm_summary(
            alarm_registry=registry,
            node_id="N-1",
            is_online=False,
        )
        assert count == 1
        # has_unacknowledged reflects the alarm set, independent of the offline status override.
        assert has_unacknowledged is True
        assert status is NodeStatusEnum.OFFLINE

    def test_mixed_alarms_highest_priority_wins(self) -> None:
        """Unack + ack + rtn all present → ALARM (highest priority)."""
        registry = _registry(
            {
                "N-1": [
                    _alarm(acknowledged=False, returned_to_normal=False),
                    _alarm(acknowledged=True, returned_to_normal=False),
                    _alarm(acknowledged=True, returned_to_normal=True),
                ]
            }
        )
        count, has_unacknowledged, status = derive_node_alarm_summary(
            alarm_registry=registry,
            node_id="N-1",
            is_online=True,
        )
        # Three alarms recorded, two of them still happening.
        assert count == 2
        assert has_unacknowledged is True
        assert status is NodeStatusEnum.ALARM

    def test_no_alarms_returns_normal(self) -> None:
        registry = _registry({"N-1": []})
        count, has_unacknowledged, status = derive_node_alarm_summary(
            alarm_registry=registry,
            node_id="N-1",
            is_online=True,
        )
        assert count == 0
        assert has_unacknowledged is False
        assert status is NodeStatusEnum.NORMAL
