# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Metadata write use cases: name and detached mode.

Pure use-case functions operating on the StorePort. Each reads the current
NodeConfig, validates existence, applies the change via dataclasses.replace,
and writes back to the StorePort.
"""

from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING

from src.core.devices.exceptions.node_not_found import NodeNotFoundError
from src.core.devices.node_queries import get_config
from src.core.devices.records import NodeConfig, PropertySyncSnapshot
from src.core.devices.use_cases.sync_state_seed import build_states

if TYPE_CHECKING:
    from src.core.devices.ports import MeshServicePort, StorePort


def _get_config_or_404(store: StorePort, node_id: str) -> NodeConfig:
    """Fetch NodeConfig or raise NodeNotFoundError."""
    config = get_config(store, node_id)
    if not config:
        raise NodeNotFoundError(node_id)
    return config


def update_name(store: StorePort, node_id: str, new_name: str) -> NodeConfig:
    """Update a node's display name in the StorePort."""
    config = _get_config_or_404(store, node_id)
    updated = replace(config, name=new_name)
    store.put(NodeConfig, node_id, updated, source="update_metadata")
    return updated


def toggle_detached(
    store: StorePort,
    mesh_service: MeshServicePort,
    node_id: str,
    is_detached: bool,  # noqa: FBT001
) -> NodeConfig:
    """Toggle detached config mode for a node.

    When entering detached mode (is_detached=True), clears pending property
    sync states on the mesh node so no stale writes are delivered. The
    is_detached flag is also mirrored onto the transport proxy in BOTH
    directions so the polling and ingestion paths can suppress (or resume)
    enforcement based on the current toggle state.

    Detaching cancels delivery, not intent: the durable targets are left
    standing, so the operator still sees what they asked for while the device
    is detached, and re-attaching resumes that intent rather than adopting
    whatever the device reported meanwhile. Nothing is pushed to a detached
    node either way — enforcement is gated on the flag, not on live state
    being empty.

    Re-attaching therefore has to put those targets back into live state
    first. The first poll after re-attach runs NV auto-capture, which skips
    only properties already tracked live and consults nothing durable, so an
    empty manager means it captures the device's own reported values as the
    targets — replacing the operator's position with a GPS reading one poll
    after the device comes back.
    """
    config = _get_config_or_404(store, node_id)

    if is_detached:
        mesh_service.clear_sync_states(config.device_id)
    else:
        snapshot = store.get(PropertySyncSnapshot, node_id)
        if snapshot is not None:
            mesh_service.seed_sync_states(config.device_id, build_states(snapshot))

    mesh_service.set_node_detached(config.device_id, is_detached=is_detached)

    updated = replace(config, is_detached=is_detached)
    store.put(NodeConfig, node_id, updated, source="update_metadata")
    return updated
