# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""NodeStatusChangeObserver wiring for firmware rollout recovery.

On OFFLINE→ONLINE transitions, notifies RolloutCoordinator so it can re-queue
processors that failed because the device was offline at trigger time. We do
NOT react to ONLINE→OFFLINE — failures during IN_PROGRESS are already handled
by the existing timeout mechanism.
"""

from src.core.devices.ports import NodeStatusChangeObserver
from src.core.firmware.use_cases.rollout_coordinator import RolloutCoordinator
from src.mesh.feature_data import ConnectionStatus


def make_rollout_recovery_observer(
    coordinator: RolloutCoordinator,
) -> NodeStatusChangeObserver:
    """Build an observer that notifies RolloutCoordinator of OFFLINE→ONLINE
    transitions so it can re-queue offline-caused processor failures."""

    def observer(mac: str, old: ConnectionStatus, new: ConnectionStatus) -> None:
        if old == ConnectionStatus.OFFLINE and new == ConnectionStatus.ONLINE:
            coordinator.on_node_recovered(mac)

    return observer
