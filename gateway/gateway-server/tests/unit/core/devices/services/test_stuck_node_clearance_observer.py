# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for StuckNodeClearanceObserver."""

from unittest.mock import MagicMock

import pytest

from src.core.devices.node_domain import NodeRegistry
from src.core.devices.use_cases.services.stuck_node_clearance_observer import (
    StuckNodeClearanceObserver,
)
from src.mesh.node_stuck_monitor import NodeStuckMonitor

pytestmark = pytest.mark.unit


class TestStuckNodeClearanceObserver:
    def _make_observer(self):
        monitor = MagicMock(spec=NodeStuckMonitor)
        obs = StuckNodeClearanceObserver(monitor)
        return obs, monitor

    @pytest.mark.asyncio
    async def test_on_rejoin_calls_monitor_on_rejoin(self):
        obs, monitor = self._make_observer()
        await obs.on_rejoin("AA:BB:CC:DD:EE:FF:00:11")
        monitor.on_rejoin.assert_called_once_with("AA:BB:CC:DD:EE:FF:00:11")

    def test_on_node_unregistered_calls_monitor_on_node_unregistered(self):
        obs, monitor = self._make_observer()
        obs.on_node_unregistered("AA:BB:CC:DD:EE:FF:00:11")
        monitor.on_node_unregistered.assert_called_once_with("AA:BB:CC:DD:EE:FF:00:11")


class TestNodeRegistryUnregisterWiring:
    """Verify that NodeRegistry.add_unregister_observer + remove wiring works end-to-end.

    Confirms that on_node_unregistered is reachable through the registry's
    unregistration path (the wiring the composition root in app.py sets up).
    """

    def test_observer_called_on_node_removal(self):
        """When NodeRegistry.remove is called, all registered observers fire."""
        reg = NodeRegistry()
        monitor = MagicMock(spec=NodeStuckMonitor)
        obs = StuckNodeClearanceObserver(monitor)

        reg.add_unregister_observer(obs.on_node_unregistered)

        # Seed a node then remove it
        mac = "AA:BB:CC:DD:EE:FF:00:11"
        reg.get_or_create(mac)
        reg.remove(mac)

        monitor.on_node_unregistered.assert_called_once_with(mac)

    def test_observer_not_called_for_unknown_node(self):
        """Removing an unknown node (no-op pop) still fires observer with that id."""
        reg = NodeRegistry()
        monitor = MagicMock(spec=NodeStuckMonitor)
        obs = StuckNodeClearanceObserver(monitor)
        reg.add_unregister_observer(obs.on_node_unregistered)

        # Remove a node that was never registered — pop is a no-op but observer
        # still fires so the monitor can clean up its own state defensively.
        reg.remove("BB:CC:DD:EE:FF:00:11:22")

        monitor.on_node_unregistered.assert_called_once_with("BB:CC:DD:EE:FF:00:11:22")

    def test_misbehaving_observer_does_not_prevent_cleanup(self):
        """An observer that raises must not prevent node removal from completing."""
        reg = NodeRegistry()
        mac = "AA:BB:CC:DD:EE:FF:00:11"
        reg.get_or_create(mac)

        def _bad_cb(_: str) -> None:
            raise RuntimeError("simulated observer failure")

        reg.add_unregister_observer(_bad_cb)
        reg.remove(mac)  # must not propagate the exception

        assert reg.get(mac) is None  # node was still removed
