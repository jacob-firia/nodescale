# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Feature-declaration-driven prune ingestion handler factory.

When a device reports an authoritative feature-set declaration — a pinned
``node.featSets`` array — decode it (via
``feature_dialects.declared_enabled_sets``) into the set of currently-enabled
feature-set names and:

0. Persist the raw ``node.featureMask`` on the device's ``NodeConfig`` so device type
   survives a gateway restart. Without it the registry is empty at boot and
   every commissioned device reads as type "Unknown" until its own first poll
   lands — on a large site that is several minutes of a fleet that looks like
   it is missing. The write is gated on the *persisted* value changing, so a
   steady-state fleet writes nothing.
1. Prune the Node aggregate's accumulator to that set (drop any feature sets
   the device is no longer running).
2. Arm a fresh full-data-read (``fget``) on the next poll if the active
   feature-set membership has *changed* since the prior observation
   (recommission, firmware reflash, role swap). First observation of a
   device after gateway restart is silently seeded — registration already
   armed a full read, so a second one would only add mesh load.
3. Prune the persisted ``NodeConfig.nv_config`` to the same set so the
   gateway doesn't push one kind's stale config to another (after a role swap)
   on the next reconnect.

A set learned from the bundle a node runs (``learned_sets``, the core's
learned-schema service) counts as declared when ``featSets`` names its key,
as the decoder reads it; without that the prune would delete the learned set's
data on every poll. Its properties the running schema lacks (the node moved to
another version of the bundle) are dropped from the accumulator too.

The handler is idempotent — repeated calls with the same declaration are
no-ops after the first prune. Devices that report no authoritative
declaration — no ``featSets``, or a ``featSets`` that names no set — are
skipped, so key-presence classification stands.
"""

from __future__ import annotations

import logging
from dataclasses import replace
from typing import TYPE_CHECKING, Any

from src.core.devices.feature_dialects import declared_enabled_sets
from src.core.devices.node_queries import get_config_by_device_id
from src.core.devices.records import NodeConfig
from src.mesh.features_desc import NODE_SET

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

    from src.core.devices.node_domain import NodeRegistry
    from src.core.devices.poll_result import PollResult
    from src.core.devices.ports import MeshServicePort, StorePort

log = logging.getLogger(__name__)


def make_feature_mask_prune_handler(
    node_registry: NodeRegistry,
    mesh_service: MeshServicePort,
    learned_sets: Callable[[Mapping[str, Any]], Mapping[int, Any]] | None = None,
) -> Callable[[StorePort, PollResult], None]:
    """Return a handler that prunes Node + nv_config from the wire declaration.

    The authoritative declaration is a pinned ``node.featSets`` array, decoded
    by ``feature_dialects.declared_enabled_sets``. Devices that declare
    nothing (no ``featSets``, or one naming no set) are skipped, so the
    key-presence fallback never drives a prune.
    """
    last_active_names: dict[str, frozenset[str]] = {}

    def handler(store: StorePort, result: PollResult) -> None:
        node = node_registry.get(result.device_id)
        if node is None:
            return

        node_props = node.get_feature_data(NODE_SET)
        if not node_props:
            return

        # Only an authoritative wire declaration drives a prune. Without one,
        # the dialect decoder would fall through to key presence — pruning to
        # what merely happens to be polled, which is exactly what we must NOT do
        # to a device that has not declared its sets.
        app = node.get_feature_data("app") or {}
        pack = app.get("pack") or None
        learned = learned_sets(app) if learned_sets is not None else {}
        for learned_set in learned.values():
            dropped = node.prune_properties(learned_set.name, (p.name for p in learned_set.props))
            if dropped:
                log.info(
                    "Pruned %s properties for %s (not in its running bundle's schema): %s",
                    learned_set.name,
                    result.device_id,
                    sorted(dropped),
                )
        active_names = declared_enabled_sets(node_props, pack, {key: s.name for key, s in learned.items()})
        if active_names is None:
            return

        mask = node_props.get("featureMask")
        declaration = f"featSets={list(node_props['featSets'])}"

        removed = node.set_authoritative_feature_set(active_names)
        if removed:
            log.info(
                "Pruned Node feature sets for %s (%s): %s",
                result.device_id,
                declaration,
                sorted(removed),
            )

        current = frozenset(active_names)
        prior = last_active_names.get(result.device_id)
        last_active_names[result.device_id] = current
        if prior is not None and prior != current:
            log.info(
                "Active feature-set membership changed for %s (%s); arming full read on next poll",
                result.device_id,
                declaration,
            )
            mesh_service.set_needs_full_read(result.device_id)

        config = get_config_by_device_id(store, result.device_id)
        if config is not None:
            _persist_mask_and_prune_config(store, config, mask, active_names, result.device_id)

    return handler


def _persist_mask_and_prune_config(
    store: StorePort,
    config: NodeConfig,
    mask: int | None,
    active_names: set[str],
    device_id: str,
) -> None:
    """Write the observed mask and drop stale nv_config, in a single store put.

    Both changes are collected before writing because the ingestion pipeline
    runs this once per poll per device: two puts would double the row traffic
    on an SD card for no gain.
    """
    updates: dict[str, Any] = {}

    # Persist the mask itself. Gated on the *stored* value rather than on the
    # in-memory ``last_active_names`` above, because that dict is rebuilt empty
    # on every boot and deliberately ignores a device's first observation --
    # which is the exact poll that has to reach the database. A device that
    # declares its sets with ``featSets`` alone reports no mask, and that must
    # not erase one stored earlier.
    if mask is not None and config.feature_mask != mask:
        updates["feature_mask"] = mask

    # Prune stale nv_config feature sets. Detached devices are exempt (an
    # operator keeping old config for restoration should not have the gateway
    # quietly discard it) but still get the mask write above: the mask is the
    # device describing itself, not operator config, and its type should
    # survive a restart either way.
    stale: set[str] = set()
    if config.nv_config and not config.is_detached:
        stale = set(config.nv_config.keys()) - active_names
        if stale:
            updates["nv_config"] = {k: v for k, v in config.nv_config.items() if k in active_names}

    if not updates:
        return

    store.put(
        NodeConfig,
        config.node_id,
        replace(config, **updates),
        source="feature_mask_prune",
    )
    if "feature_mask" in updates:
        prior = f"0x{config.feature_mask:x}" if config.feature_mask is not None else "unset"
        log.info("Stored feature mask for %s: 0x%x (was %s)", device_id, mask, prior)
    if stale:
        log.info(
            "Pruned nv_config feature sets for %s (mask=%s): %s",
            device_id,
            f"0x{mask:x}" if mask is not None else "not reported",
            sorted(stale),
        )
