# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Device action use cases: identify, reboot, reset mesh stats.

Pure use-case functions that coordinate StorePort lookups with MeshServicePort
operations. No framework dependencies — suitable for direct unit testing.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from src.core.devices.exceptions import MeshNodeNotFoundError, NodeNotFoundError
from src.core.devices.node_queries import get_config
from src.core.devices.use_cases.commands.set_device_properties import set_single_property
from src.mesh.features_desc import NODE_SET

if TYPE_CHECKING:
    from src.core.devices.ports import MeshServicePort, StorePort

log = logging.getLogger(__name__)


def identify_device(
    store: StorePort,
    mesh_service: MeshServicePort,
    node_id: str,
    active: bool = True,  # noqa: FBT001, FBT002
    *,
    source_actor: str | None = None,
    client_ip: str | None = None,
    auth_source: str | None = None,
    request_id: str | None = None,
) -> bool:
    """Toggle identification mode (LED blink) on a node device.

    Routes through the canonical write function so write observers fire
    and an expedited poll is scheduled.

    Returns True if the command was queued successfully, False if the
    node record or its mesh node could not be found.
    """
    config = get_config(store, node_id)
    if not config:
        return False

    # Identify is an operator-initiated UI/CLI action.
    # Imported locally to keep this module's import graph free of observability
    # at module load time.
    from src.core.observability.use_cases.source_taxonomy import (
        SourceKind,
        SourceSubsystem,
    )

    try:
        result = set_single_property(
            store=store,
            mesh_service=mesh_service,
            node_id=node_id,
            feature_set=NODE_SET,
            prop_name="do_id",
            value=active,
            source=(SourceKind.OPERATOR, SourceSubsystem.IDENTIFY),
            source_actor=source_actor,
            client_ip=client_ip,
            auth_source=auth_source,
            request_id=request_id,
        )
    except (NodeNotFoundError, MeshNodeNotFoundError):
        log.debug("Failed to set identify on %s", node_id, exc_info=True)
        return False
    # do_id is RW (non-NV); set_single_property returns status='failed' when
    # the node is offline, so check the result instead of assuming
    # success on the non-exception path.
    return result.status != "failed"


def reboot_device(
    store: StorePort,
    mesh_service: MeshServicePort,
    node_id: str,
    delay_seconds: int = 5,
    *,
    source_actor: str | None = None,
    client_ip: str | None = None,
    auth_source: str | None = None,
    request_id: str | None = None,
) -> bool:
    """Schedule a remote reboot on a node.

    Writes ``node.rebootTmo = delay_seconds`` via the canonical write path.
    Firmware schedules a charger hard-reset followed by a soft-reset of both
    the coprocessor and the main SoC.

    Returns True if the command was delivered (queued), False if the
    node record cannot be found or the node is offline (rebootTmo is RW
    non-NV, so offline writes return ``status="failed"``).
    """
    from src.core.observability.use_cases.source_taxonomy import (
        SourceKind,
        SourceSubsystem,
    )

    config = get_config(store, node_id)
    if not config:
        return False

    try:
        result = set_single_property(
            store=store,
            mesh_service=mesh_service,
            node_id=node_id,
            feature_set=NODE_SET,
            prop_name="rebootTmo",
            value=delay_seconds,
            source=(SourceKind.OPERATOR, SourceSubsystem.DEVICE_CONTROL_TAB),
            source_actor=source_actor,
            client_ip=client_ip,
            auth_source=auth_source,
            request_id=request_id,
        )
    except (NodeNotFoundError, MeshNodeNotFoundError):
        log.debug("Failed to schedule reboot on %s", node_id, exc_info=True)
        return False
    return result.status != "failed"


def reset_mesh_stats(mesh_service: MeshServicePort, device_id: str) -> bool:
    """Reset poll/response counters for a single mesh node.

    Returns True if the node was found and counters were reset.
    """
    return mesh_service.reset_node_stats(device_id)


def reset_all_mesh_stats(mesh_service: MeshServicePort) -> tuple[int, int]:
    """Reset poll/response counters for all discovered mesh nodes.

    Returns:
        (reset_count, skipped_count) — how many nodes were reset vs
        how many could not be found/reset.
    """
    nodes = mesh_service.get_discovered_nodes()
    reset_count = 0
    skipped_count = 0
    for node in nodes:
        if mesh_service.reset_node_stats(node.mac):
            reset_count += 1
        else:
            skipped_count += 1
    return reset_count, skipped_count
