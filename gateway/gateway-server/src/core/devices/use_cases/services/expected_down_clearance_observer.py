# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Clears expected-down state when a device re-registers.

Subscribes to the rejoin signal (``RegistrationObserver.on_rejoin``, through
the ``RejoinDispatcher`` app.py builds). When a device marked expected-down
rejoins, clears the state immediately rather than waiting for the deadline.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from src.core.devices.node_domain import NodeRegistry

log = logging.getLogger(__name__)


class ExpectedDownClearanceObserver:
    """Listens for node re-registration events and clears expected-down state."""

    def __init__(self, node_registry: NodeRegistry) -> None:
        self._node_registry = node_registry

    async def on_rejoin(self, device_id: str) -> None:
        """Called by RegistrationObserver when a device re-registers.

        No-op when the device is not currently expected-down (idempotent).
        """
        node = self._node_registry.get(device_id)
        if node is None:
            log.debug("on_rejoin: device %s not found in registry; skipping clear", device_id)
            return

        if node.is_expected_down():
            status = node.expected_down_status()
            cause = status.cause if status is not None else "unknown"
            log.info(
                "Clearing expected_down for %s after re-registration (cause was %s)",
                device_id,
                cause,
            )
            node.clear_expected_down()
        else:
            log.debug(
                "on_rejoin: device %s is not expected-down; nothing to clear",
                device_id,
            )
