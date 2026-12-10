# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for make_alarm_status_observer.

Verifies the observer correctly translates ONLINE↔OFFLINE transitions
into AlarmManager.process_alarm_events / auto_clear_alarm calls, and
handles the edge cases (unknown device, dedup, no-active-alarm-to-clear,
startup-amnesia guard).
"""

from __future__ import annotations

from typing import TYPE_CHECKING
from unittest.mock import MagicMock

import pytest

from src.mesh.features_desc import NODE_SET

if TYPE_CHECKING:
    from src.core.devices.node_domain import NodeRegistry

pytestmark = pytest.mark.unit


def _make_registry_with_link(mac: str, node_id: str) -> NodeRegistry:
    from src.core.devices.device_domain import NodeIndex
    from src.core.devices.node_domain import NodeRegistry

    idx = NodeIndex()
    idx.link(mac, node_id)
    reg = NodeRegistry()
    reg.set_node_index(idx)
    return reg


class TestAlarmStatusObserver:
    def test_observer_fires_offline_alarm_on_online_to_offline(self) -> None:
        """ONLINE→OFFLINE transition fires process_alarm_events with is_active=True."""
        from src.core.alarms.use_cases.alarm_domain import OFFLINE_ALARM_ID
        from src.core.devices.use_cases.handlers.alarm_handler import make_alarm_status_observer
        from src.mesh.feature_data import ConnectionStatus

        mac = "AA:BB:CC:DD:EE:01"
        node_id = "node-001"
        alarm_mgr = MagicMock()
        alarm_mgr.is_alarm_active.return_value = False
        alarm_registry = MagicMock()
        alarm_registry.get_or_create.return_value = alarm_mgr

        reg = _make_registry_with_link(mac, node_id)

        observer = make_alarm_status_observer(alarm_registry, reg)
        observer(mac, ConnectionStatus.ONLINE, ConnectionStatus.OFFLINE)

        assert alarm_mgr.process_alarm_events.called, "Expected process_alarm_events to fire"
        events = alarm_mgr.process_alarm_events.call_args[0][0]
        assert len(events) == 1
        evt = events[0]
        assert evt.node_id == node_id
        assert evt.alarm_id == OFFLINE_ALARM_ID
        assert evt.is_active is True
        assert evt.causality == "binary"
        assert evt.feature_set == NODE_SET

    def test_observer_auto_clears_on_offline_to_online(self) -> None:
        """OFFLINE→ONLINE transition fires auto_clear_alarm with reason=system:auto_reconnect.

        This covers the clear path.
        """
        from src.core.alarms.use_cases.alarm_domain import OFFLINE_ALARM_ID
        from src.core.devices.use_cases.handlers.alarm_handler import make_alarm_status_observer
        from src.mesh.feature_data import ConnectionStatus

        mac = "AA:BB:CC:DD:EE:02"
        node_id = "node-002"
        alarm_mgr = MagicMock()
        alarm_mgr.is_alarm_active.return_value = True  # alarm is active, so clear should fire
        alarm_registry = MagicMock()
        alarm_registry.get_or_create.return_value = alarm_mgr

        reg = _make_registry_with_link(mac, node_id)

        observer = make_alarm_status_observer(alarm_registry, reg)
        observer(mac, ConnectionStatus.OFFLINE, ConnectionStatus.ONLINE)

        alarm_mgr.auto_clear_alarm.assert_called_once_with(
            node_id,
            NODE_SET,
            OFFLINE_ALARM_ID,
            reason="system:auto_reconnect",
        )
        assert not alarm_mgr.process_alarm_events.called

    def test_observer_skips_unknown_device(self) -> None:
        """Unknown device MAC (no node link) is silently ignored."""
        from src.core.devices.node_domain import NodeRegistry
        from src.core.devices.use_cases.handlers.alarm_handler import make_alarm_status_observer
        from src.mesh.feature_data import ConnectionStatus

        alarm_mgr = MagicMock()
        alarm_registry = MagicMock()
        alarm_registry.get_or_create.return_value = alarm_mgr

        reg = NodeRegistry()  # no NodeIndex attached → node_for_mac returns None

        observer = make_alarm_status_observer(alarm_registry, reg)
        observer("AA:BB:CC:DD:EE:99", ConnectionStatus.ONLINE, ConnectionStatus.OFFLINE)

        assert not alarm_mgr.process_alarm_events.called
        assert not alarm_mgr.auto_clear_alarm.called

    def test_observer_does_not_refire_when_alarm_already_active(self) -> None:
        """Dedup: if the offline alarm is already active, don't re-fire."""
        from src.core.devices.use_cases.handlers.alarm_handler import make_alarm_status_observer
        from src.mesh.feature_data import ConnectionStatus

        mac = "AA:BB:CC:DD:EE:03"
        node_id = "node-003"
        alarm_mgr = MagicMock()
        alarm_mgr.is_alarm_active.return_value = True  # already active
        alarm_registry = MagicMock()
        alarm_registry.get_or_create.return_value = alarm_mgr

        reg = _make_registry_with_link(mac, node_id)

        observer = make_alarm_status_observer(alarm_registry, reg)
        observer(mac, ConnectionStatus.ONLINE, ConnectionStatus.OFFLINE)

        assert not alarm_mgr.process_alarm_events.called

    def test_observer_does_not_clear_when_no_active_alarm(self) -> None:
        """No-op guard: if no offline alarm is active, don't call auto_clear_alarm."""
        from src.core.devices.use_cases.handlers.alarm_handler import make_alarm_status_observer
        from src.mesh.feature_data import ConnectionStatus

        mac = "AA:BB:CC:DD:EE:04"
        node_id = "node-004"
        alarm_mgr = MagicMock()
        alarm_mgr.is_alarm_active.return_value = False  # not active
        alarm_registry = MagicMock()
        alarm_registry.get_or_create.return_value = alarm_mgr

        reg = _make_registry_with_link(mac, node_id)

        observer = make_alarm_status_observer(alarm_registry, reg)
        observer(mac, ConnectionStatus.OFFLINE, ConnectionStatus.ONLINE)

        assert not alarm_mgr.auto_clear_alarm.called

    def test_startup_state_does_not_alarm_spuriously(self) -> None:
        """Startup guard: the observer must NOT fire on UNKNOWN→OFFLINE.

        The mesh layer filters UNKNOWN→OFFLINE before it reaches any
        observer (observers only fire on real ONLINE↔OFFLINE transitions).
        The alarm observer guards against it too: the OFFLINE branch requires
        `old == ConnectionStatus.ONLINE`. This keeps the observer self-sufficient
        even if directly invoked in tests that bypass the mesh layer, and makes this
        startup-amnesia test deterministic (`call_count == 0`).
        """
        from src.core.devices.use_cases.handlers.alarm_handler import make_alarm_status_observer
        from src.mesh.feature_data import ConnectionStatus

        mac = "AA:BB:CC:DD:EE:05"
        node_id = "node-005"
        alarm_mgr = MagicMock()
        alarm_mgr.is_alarm_active.return_value = False
        alarm_registry = MagicMock()
        alarm_registry.get_or_create.return_value = alarm_mgr

        reg = _make_registry_with_link(mac, node_id)

        observer = make_alarm_status_observer(alarm_registry, reg)

        # UNKNOWN→OFFLINE: the observer's `old == ONLINE` guard must reject
        # this; no alarm should fire.
        observer(mac, ConnectionStatus.UNKNOWN, ConnectionStatus.OFFLINE)

        assert alarm_mgr.process_alarm_events.call_count == 0, (
            "Observer fired on UNKNOWN→OFFLINE — the defensive "
            "`old == ConnectionStatus.ONLINE` guard is missing or wrong."
        )
        assert alarm_mgr.auto_clear_alarm.call_count == 0


def test_alarm_handler_no_longer_references_offline_prev_status() -> None:
    """alarm_handler keeps no offline_prev_status dict; the observer tracks transitions."""
    import inspect

    from src.core.devices.use_cases.handlers import alarm_handler

    source = inspect.getsource(alarm_handler)
    assert "offline_prev_status" not in source, (
        "offline_prev_status still referenced in alarm_handler.py — the status observer raises the offline alarm."
    )
    assert "_eval_offline_alarm" not in source, (
        "_eval_offline_alarm still referenced in alarm_handler.py — the status observer raises the offline alarm."
    )
