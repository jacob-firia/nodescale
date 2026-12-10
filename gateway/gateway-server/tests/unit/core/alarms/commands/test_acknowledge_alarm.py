# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for acknowledge_alarm command."""

# isort: skip_file
# ruff: noqa: I001

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

# Pre-load to avoid circular import from deferred set_device_properties import.
import src.core.alarms.use_cases.commands._helpers as _helpers_mod
import src.core.devices.use_cases.commands.set_device_properties  # noqa: F401  # pyright: ignore[reportUnusedImport]

from src.core.alarms.use_cases.commands.acknowledge_alarm import acknowledge_alarm
from src.core.devices.exceptions.node_not_found import NodeNotFoundError

pytestmark = pytest.mark.unit


def _make_alarm(alarm_uuid: str, node_id: str, alarm_id: int = 0, *, returned_to_normal: bool = True) -> MagicMock:
    alarm = MagicMock()
    alarm.id = alarm_uuid
    alarm.node_id = node_id
    alarm.alarm_id = alarm_id
    alarm.returned_to_normal = returned_to_normal
    alarm.acknowledged = False
    alarm.feature_set = "envsns"
    return alarm


def _make_mgr(node_id: str, *, known_alarm: MagicMock | None = None, ack_succeeds: bool = True) -> MagicMock:
    mgr = MagicMock()
    mgr.alarms_by_id = {}
    if known_alarm is not None:
        mgr.alarms_by_id[known_alarm.id] = known_alarm
    mgr.acknowledge_alarm_by_id.return_value = ack_succeeds
    mgr.active_alarms = {}
    mgr.get_alarm_counts.return_value = {
        "active_unacknowledged": 0,
        "active_acknowledged": 0,
        "rtn": 0,
        "total": 0,
    }
    return mgr


def _make_registry(node_id: str, mgr: MagicMock) -> MagicMock:
    registry = MagicMock()
    registry.get.side_effect = lambda wp_id: mgr if wp_id == node_id else None
    return registry


class TestAcknowledgeAlarm:
    def test_ack_marks_single_alarm_success(self, monkeypatch):
        """Acknowledging a valid alarm returns success with acknowledged_count=1."""
        node_id = "wp-test-1"
        alarm_uuid = "alarm-uuid-001"
        alarm = _make_alarm(alarm_uuid, node_id, alarm_id=3, returned_to_normal=True)
        mgr = _make_mgr(node_id, known_alarm=alarm, ack_succeeds=True)
        registry = _make_registry(node_id, mgr)

        # Stub out the firmware ack path so it doesn't call real infra.
        monkeypatch.setattr(_helpers_mod, "get_config", lambda _s, _w: None)

        result = acknowledge_alarm(
            alarm_registry=registry,
            mesh_service=None,
            store=None,
            node_id=node_id,
            alarm_ids=[alarm_uuid],
            user_id="operator-1",
        )

        assert result.status == "success"
        assert result.acknowledged_count == 1
        assert result.failed_ids == []

    def test_unknown_node_raises_not_found(self):
        """Alarm ack for an unknown node raises NodeNotFoundError."""
        registry = MagicMock()
        registry.get.return_value = None  # node not in registry

        with pytest.raises(NodeNotFoundError):
            acknowledge_alarm(
                alarm_registry=registry,
                mesh_service=None,
                store=None,
                node_id="wp-does-not-exist",
                alarm_ids=["some-uuid"],
                user_id="operator-1",
            )

    def test_already_cleared_alarm_is_idempotent(self, monkeypatch):
        """Alarm not in alarms_by_id (already cleared) -> failed_ids populated, status='failed'."""
        node_id = "wp-test-2"
        # mgr has no known alarms (empty alarms_by_id), acknowledge returns False
        mgr = _make_mgr(node_id, known_alarm=None, ack_succeeds=False)
        registry = _make_registry(node_id, mgr)

        monkeypatch.setattr(_helpers_mod, "get_config", lambda _s, _w: None)

        result = acknowledge_alarm(
            alarm_registry=registry,
            mesh_service=None,
            store=None,
            node_id=node_id,
            alarm_ids=["stale-uuid-999"],
            user_id="operator-1",
        )

        assert result.status == "failed"
        assert result.acknowledged_count == 0
        assert "stale-uuid-999" in result.failed_ids
