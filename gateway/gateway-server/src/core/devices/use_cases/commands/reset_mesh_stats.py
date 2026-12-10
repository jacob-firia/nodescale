# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Reset mesh statistics command for a node."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from src.core.devices.exceptions import MeshServiceUnavailableError

if TYPE_CHECKING:
    from src.mesh.service import MeshService

log = logging.getLogger(__name__)


def reset_mesh_stats_command(node_id: str, device_id: str, mesh_service: MeshService) -> None:
    """Reset mesh polling statistics for a node device.

    Args:
        node_id: Node identifier (for logging).
        device_id: Hardware device ID used by the mesh service.
        mesh_service: Mesh transport providing the reset operation.

    Raises:
        MeshServiceUnavailableError: when the node is not on the mesh.
    """
    from src.core.devices.use_cases.commands.device_actions import reset_mesh_stats as reset_mesh_stats_fn

    success = reset_mesh_stats_fn(mesh_service, device_id)
    if not success:
        raise MeshServiceUnavailableError(f"Node {node_id} is not on the mesh")
    log.info("Reset mesh polling statistics for node %s", node_id)
