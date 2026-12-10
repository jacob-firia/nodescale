# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Clears NodeStuckMonitor entries on rejoin and node unregistration.

Subscribes to RejoinDispatcher for rejoin events and is
called directly by the DeviceRegistry unregistration path for removal
events.
"""
from __future__ import annotations

import logging
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from src.mesh.node_stuck_monitor import NodeStuckMonitor

log = logging.getLogger(__name__)


class StuckNodeClearanceObserver:
    """Clears NodeStuckMonitor entries on rejoin and unregistration.

    Args:
        monitor: The NodeStuckMonitor instance to clear entries from.
    """

    def __init__(self, monitor: NodeStuckMonitor) -> None:
        self._monitor = monitor

    async def on_rejoin(self, device_id: str) -> None:
        """Called by RejoinDispatcher when a confirmed node re-registers."""
        self._monitor.on_rejoin(device_id)
        log.debug("StuckNodeClearanceObserver: cleared stuck state for %s on rejoin", device_id)

    def on_node_unregistered(self, device_id: str) -> None:
        """Called by the DeviceRegistry unregistration path."""
        self._monitor.on_node_unregistered(device_id)
        log.debug(
            "StuckNodeClearanceObserver: cleared stuck state for %s on unregistration",
            device_id,
        )
