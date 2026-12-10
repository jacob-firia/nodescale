# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for acknowledge_all_alarms command."""

# isort: skip_file
# ruff: noqa: I001

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

# Pre-load to avoid circular import from deferred set_device_properties import.
import src.core.alarms.use_cases.commands._helpers as _helpers_mod
import src.core.devices.use_cases.commands.set_device_properties  # noqa: F401  # pyright: ignore[reportUnusedImport]

from src.core.alarms.use_cases.commands.acknowledge_all_alarms import acknowledge_all_alarms
from src.core.devices.exceptions.node_not_found import NodeNotFoundError

pytestmark = pytest.mark.unit


def _make_rtn_alarm(node_id: str, alarm_id: int, alarm_uuid: str) -> MagicMock:
    alarm = MagicMock()
    alarm.id = alarm_uuid
    alarm.node_id = node_id
    alarm.alarm_id = alarm_id
    alarm.returned_to_normal = True
    alarm.acknowledged = False
    alarm.feature_set = "envsns"
    return alarm


def _make_mgr(node_id: str, *, rtn_alarms: list[MagicMock] | None = None, ack_count: int = 0) -> MagicMock:
    mgr = MagicMock()
    active_alarms: dict = {}
    for a in rtn_alarms or []:
        key = (a.node_id, a.alarm_id)
        active_alarms[key] = a
    mgr.active_alarms = active_alarms
    mgr.acknowledge_all_alarms.return_value = ack_count
    mgr.get_alarm_counts.return_value = {
        "active_unacknowledged": 0,
        "active_acknowledged": 0,
        "rtn": 2,
        "total": 2,
        "annunciated": 0,
    }
    return mgr


def _make_registry(node_id: str, mgr: MagicMock) -> MagicMock:
    registry = MagicMock()
    registry.get.side_effect = lambda wp_id: mgr if wp_id == node_id else None
    return registry


class TestAcknowledgeAllAlarms:
    def test_all_rtn_alarms_acknowledged(self, monkeypatch):
        """Command returns acknowledged_count == number of RTN alarms on the node."""
        node_id = "wp-ack-all-1"
        alarm_a = _make_rtn_alarm(node_id, alarm_id=0, alarm_uuid="uuid-a")
        alarm_b = _make_rtn_alarm(node_id, alarm_id=1, alarm_uuid="uuid-b")
        mgr = _make_mgr(node_id, rtn_alarms=[alarm_a, alarm_b], ack_count=2)
        registry = _make_registry(node_id, mgr)

        monkeypatch.setattr(_helpers_mod, "get_config", lambda _s, _w: None)

        result = acknowledge_all_alarms(
            alarm_registry=registry,
            mesh_service=None,
            store=None,
            node_id=node_id,
            user_id="operator-1",
        )

        assert result.acknowledged_count == 2
        assert result.node_id == node_id

    def test_unknown_node_raises_not_found(self):
        """Ack-all for an unknown node raises NodeNotFoundError."""
        registry = MagicMock()
        registry.get.return_value = None

        with pytest.raises(NodeNotFoundError):
            acknowledge_all_alarms(
                alarm_registry=registry,
                mesh_service=None,
                store=None,
                node_id="wp-ghost",
                user_id="operator-1",
            )

    def test_no_rtn_alarms_returns_zero_count(self, monkeypatch):
        """Node with no RTN alarms yields acknowledged_count == 0."""
        node_id = "wp-ack-all-2"
        # No RTN alarms in active_alarms (all acknowledged already)
        mgr = _make_mgr(node_id, rtn_alarms=[], ack_count=0)
        registry = _make_registry(node_id, mgr)

        monkeypatch.setattr(_helpers_mod, "get_config", lambda _s, _w: None)

        result = acknowledge_all_alarms(
            alarm_registry=registry,
            mesh_service=None,
            store=None,
            node_id=node_id,
            user_id="operator-1",
        )

        assert result.acknowledged_count == 0
        assert result.node_id == node_id


def test_response_carries_annunciated_beside_total(monkeypatch):
    """Acknowledging everything reports both counts, not one word doing two jobs."""
    node_id = "wp-ack-all-annunciated"
    mgr = _make_mgr(node_id, rtn_alarms=[], ack_count=0)
    registry = _make_registry(node_id, mgr)
    monkeypatch.setattr(_helpers_mod, "get_config", lambda _s, _w: None)

    result = acknowledge_all_alarms(
        alarm_registry=registry,
        mesh_service=None,
        store=None,
        node_id=node_id,
        user_id="operator-1",
    )

    assert result.alarm_counts.total == 2
    assert result.alarm_counts.annunciated == 0
    assert result.alarm_counts.rtn == 2
