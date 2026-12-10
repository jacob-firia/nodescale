# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Commission/decommission use cases.

Coordinates StorePort, NodeService (DB), and AlarmRegistry (runtime)
for device lifecycle operations.
"""

from __future__ import annotations

import contextlib
import logging
from functools import partial
from typing import TYPE_CHECKING

from src.core.devices.exceptions import NodeNotFoundError
from src.core.devices.node_queries import get_all_configs, get_config
from src.core.devices.records import NodeConfig, PropertySyncSnapshot

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

    from src.core.alarms.use_cases.alarm_manager import AlarmConfigCache, AlarmRegistry
    from src.core.commissioning.ports import RolloutMembershipPort
    from src.core.devices.aggregate.device_aggregate import DeviceRegistry
    from src.core.devices.aggregate.view_model_cache import ViewModelCache
    from src.core.devices.node_domain import NodeRegistry
    from src.core.devices.ports import MeshServicePort, StorePort
    from src.core.devices.use_cases.node_service import NodeService
    from src.core.devices.use_cases.temp_trends_registry import TempTrendsRegistry
    from src.core.observability.use_cases.event_log import DeviceEventLog

log = logging.getLogger(__name__)


def decommission_device(
    store: StorePort,
    node_service: NodeService,
    alarm_registry: AlarmRegistry,
    node_id: str,
) -> None:
    """Decommission a node: remove from DB, AlarmRegistry, and StorePort.

    Raises:
        NodeNotFoundError: If the node is not found in the StorePort.
    """
    config = get_config(store, node_id)
    if not config:
        raise NodeNotFoundError(node_id)

    # DB delete + audit logging (suppress if already gone from DB)
    with contextlib.suppress(NodeNotFoundError):
        node_service.decommission_node(node_id)

    # Remove alarm state for this node
    alarm_registry.remove(node_id)

    # Remove from StorePort
    store.delete(NodeConfig, node_id, source="commission_device")


def _forget_sync_targets(store: StorePort, node_id: str) -> None:
    """Drop the node's property-sync record, and with it its ``property_sync`` rows."""
    if getattr(store, "is_registered", lambda _t: True)(PropertySyncSnapshot):
        store.delete(PropertySyncSnapshot, node_id, source="commission_device")


def delete_device_fully(
    store: StorePort,
    node_service: NodeService,
    alarm_registry: AlarmRegistry,
    device_registry: DeviceRegistry,
    alarm_config_cache: AlarmConfigCache,
    temp_trends_registry: TempTrendsRegistry,
    device_event_log: DeviceEventLog,
    view_model_cache: ViewModelCache,
    mesh_service: MeshServicePort,
    rollout_membership: RolloutMembershipPort,
    node_id: str,
    *,
    on_removed: Sequence[Callable[[str, str], None]] = (),
) -> None:
    """Unified device delete: wipe all in-memory state, release the mesh node, remove DB orphans.

    Resolves ``config.device_id`` (MAC) first — before any registry mutation
    drops the index link. Each non-core cleanup step is best-effort
    (try/except + log); a single failure does not abort the rest or the final
    core removal. ``decommission_device`` is called last and is **not**
    best-effort — it must succeed or raise. ``on_removed`` is what the packs
    keep per device (their ``PackServices.on_device_removed``): each is called
    with the node id and the MAC, best-effort like the core's own steps.

    Raises:
        NodeNotFoundError: If the node is absent from StorePort (→ 404 at
            the route layer for single-delete; skip/log for bulk-delete).
    """
    config = get_config(store, node_id)
    if not config:
        raise NodeNotFoundError(node_id)

    mac = config.device_id

    def _try(label: str, fn: Callable[[], object]) -> None:
        try:
            fn()
        except Exception:
            log.exception(
                "delete_device_fully: cleanup step '%s' failed for node %s (mac %s)",
                label,
                node_id,
                mac,
            )

    # --- In-memory cleanup (best-effort) ---
    # device_registry.remove clears every registry keyed by the device (the node
    # registry, each kind's registry, the commands manager and the node index)
    # in one call.
    _try("device_registry.remove", lambda: device_registry.remove(mac))
    # alarm_config_cache keys by node_id (not MAC)
    _try("alarm_config_cache.clear_node", lambda: alarm_config_cache.clear_node(node_id))
    _try("temp_trends_registry.remove", lambda: temp_trends_registry.remove(mac))
    _try("device_event_log.remove", lambda: device_event_log.remove(mac))
    # What the packs keep per device (their PackServices.on_device_removed).
    for hook in on_removed:
        _try(getattr(hook, "__qualname__", repr(hook)), partial(hook, node_id, mac))
    _try("view_model_cache.evict", lambda: view_model_cache.evict(mac))
    # Re-commission a still-answering device from its next poll; stop polling a silent one
    _try("mesh_service.release_node", lambda: mesh_service.release_node(mac))
    # --- DB orphan cleanup (best-effort, idempotent) ---
    # A pack's own rows for the device go through its on_removed hooks above.
    _try(
        "rollout_membership.remove_node_from_active_rollouts",
        lambda: rollout_membership.remove_node_from_active_rollouts(node_id),
    )
    # A stored target outlives polls, so a device re-commissioned under the
    # same node id would be pushed the deleted one's NV goals.
    _try("property_sync.delete", lambda: _forget_sync_targets(store, node_id))
    # --- Core removal last (not best-effort) ---
    decommission_device(store, node_service, alarm_registry, node_id)


def bulk_delete_offline(
    store: StorePort,
    node_service: NodeService,
    alarm_registry: AlarmRegistry,
    device_registry: DeviceRegistry,
    alarm_config_cache: AlarmConfigCache,
    temp_trends_registry: TempTrendsRegistry,
    device_event_log: DeviceEventLog,
    view_model_cache: ViewModelCache,
    mesh_service: MeshServicePort,
    rollout_membership: RolloutMembershipPort,
    node_registry: NodeRegistry | None = None,
    on_removed: Sequence[Callable[[str, str], None]] = (),
) -> int:
    """Delete all offline nodes using the full unified cleanup. Returns count deleted."""
    configs = get_all_configs(store)
    deleted = 0
    for config in configs:
        node = node_registry.get(config.device_id) if node_registry is not None else None
        is_offline = node is None or not node.is_online
        if is_offline:
            try:
                delete_device_fully(
                    store,
                    node_service,
                    alarm_registry,
                    device_registry,
                    alarm_config_cache,
                    temp_trends_registry,
                    device_event_log,
                    view_model_cache,
                    mesh_service,
                    rollout_membership,
                    config.node_id,
                    on_removed=on_removed,
                )
                deleted += 1
            except Exception:
                log.exception("Failed to fully delete offline node %s", config.node_id)
    return deleted


def purge_devices_not_in_fleet(
    store: StorePort,
    node_service: NodeService,
    alarm_registry: AlarmRegistry,
    device_registry: DeviceRegistry,
    alarm_config_cache: AlarmConfigCache,
    temp_trends_registry: TempTrendsRegistry,
    device_event_log: DeviceEventLog,
    view_model_cache: ViewModelCache,
    mesh_service: MeshServicePort,
    rollout_membership: RolloutMembershipPort,
    keep_device_ids: set[str],
    on_removed: Sequence[Callable[[str, str], None]] = (),
) -> int:
    """Delete every commissioned node whose ``device_id`` is NOT in ``keep_device_ids``.

    Used by the dev scenario control API when it swaps the mock fleet: the prior
    fleet's auto-commissioned devices must be purged or they linger as phantoms in
    the gateway registries, counted in every fleet read model as if they were
    still there. Uses the full
    ``delete_device_fully`` cleanup (incl. view-model-cache eviction) so the UI
    drops the phantoms too. Best-effort per device (one bad config never aborts the
    rest), mirroring ``bulk_delete_offline``. Returns the count deleted.
    """
    configs = get_all_configs(store)
    deleted = 0
    for config in configs:
        if config.device_id in keep_device_ids:
            continue
        try:
            delete_device_fully(
                store,
                node_service,
                alarm_registry,
                device_registry,
                alarm_config_cache,
                temp_trends_registry,
                device_event_log,
                view_model_cache,
                mesh_service,
                rollout_membership,
                config.node_id,
                on_removed=on_removed,
            )
            deleted += 1
        except Exception:
            log.exception("Failed to purge non-fleet node %s", config.node_id)
    return deleted
