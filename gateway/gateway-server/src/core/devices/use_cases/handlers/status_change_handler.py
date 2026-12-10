# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Observer factory bridging NodeStatusChangeObserver to PropertySyncManager.

Wired in app.py's _init_mesh after CommandsManager.wire(...).

The factory returns a plain Callable matching NodeStatusChangeObserver:
    (mac: str, old: ConnectionStatus, new: ConnectionStatus) -> None

It is deliberately simple — it only forwards for devices that already have a
PropertySyncManager. Devices with no queued writes have nothing to re-queue
and no offline state to flip, so allocating a new manager per notification
would be an unbounded memory leak.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from src.mesh.feature_data import ConnectionStatus

if TYPE_CHECKING:
    from src.core.devices.ports import NodeStatusChangeObserver
    from src.core.devices.use_cases.property_sync_manager import CommandsManager


def make_sync_manager_status_observer(
    commands_manager: CommandsManager,
) -> NodeStatusChangeObserver:
    """Build an observer that forwards node status changes to the sync manager.

    Only forwards for devices that already have a PropertySyncManager.

    Args:
        commands_manager: Must expose get_existing_sync_manager(device_id).

    Returns:
        An observer function suitable for mesh_service.register_status_change_observer.
    """

    def observer(mac: str, _old: ConnectionStatus, new: ConnectionStatus) -> None:
        psm = commands_manager.get_existing_sync_manager(mac)
        if psm is None:
            return
        psm.handle_node_status_change(is_offline=(new == ConnectionStatus.OFFLINE))

    return observer
