# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""NV config drift-detection ingestion handler factory.

Returns a handler that detects and reconciles NV config drift on each poll.
Reads from the node aggregate, not PollResult.raw_data.
Registered in the ingestion pipeline by app.py's lifespan.
"""

from __future__ import annotations

import logging
from dataclasses import replace
from typing import TYPE_CHECKING, Any

from src.core.devices.node_queries import get_config_by_device_id
from src.core.devices.records import NodeConfig
from src.core.devices.use_cases.commands.commands_domain import filter_nv_properties, merge_nv_config
from src.core.devices.use_cases.handlers.nv_schema_filter import (
    partition_registered_nv,
    registered_feature_set_names,
)
from src.mesh.features_desc import NODE_SET

if TYPE_CHECKING:
    from collections.abc import Callable, Collection

    from src.core.devices.node_domain import NodeRegistry
    from src.core.devices.poll_result import PollResult
    from src.core.devices.ports import StorePort

log = logging.getLogger(__name__)


def _diff_nv_config(
    old: dict[str, dict[str, Any]] | None,
    new: dict[str, dict[str, Any]],
) -> list[tuple[str, str, Any, Any]]:
    """Return ``(feature_set, prop, old_value, new_value)`` for every property
    whose value in ``new`` differs from ``old``.

    A property absent from ``old`` is a first-set and reports ``old_value=None``.
    Keys only present in ``old`` are never reported — ``merge_nv_config`` only
    adds/overwrites, it never removes.
    """
    old = old or {}
    changes: list[tuple[str, str, Any, Any]] = []
    for fs_name, props in new.items():
        old_props = old.get(fs_name) or {}
        for prop_name, new_value in props.items():
            old_value = old_props.get(prop_name)
            if old_value != new_value:
                changes.append((fs_name, prop_name, old_value, new_value))
    return changes


def _drop_null_island(
    stored: dict[str, dict[str, Any]] | None,
    reported: dict[str, dict[str, Any]],
) -> dict[str, dict[str, Any]]:
    """Strip a reported ``node.lat``/``lon`` pair of zeros over a real position.

    ``node.lat``/``lon`` (INT32 decimicrodegrees) carry ``init_value=0``, so a
    node reports ``(0, 0)`` from boot until the gateway has pushed its stored
    position down. Merged naively, that boot value overwrites the coordinate the
    gateway holds — and since NV is the *only* copy, there is nothing left to
    push back. The position is gone for good, and quietly:
    ``resolve_node_latlng`` reads ``(0, 0)`` as "no position", so the device
    simply stops anchoring anything.

    A freshly auto-commissioned node loses it within the same poll pass that
    created it — ``auto_commission`` computes and stores the pyramid position,
    then this handler merges the same poll's reported zeros straight over it.

    Null Island is never a real site, so a zeroed pair is not a position that
    disagrees with the stored one; it is the absence of a report. Drop it and
    keep what we have. A genuine relocation reports its new coordinates and
    overwrites normally, and a node that really has been zeroed still reads as
    unpositioned to every consumer — via the resolver, not via data loss.

    Only the full pair is dropped: one zeroed axis beside a real one is a real
    coordinate (a site can sit on a meridian), and the resolver treats it as one.
    """
    node_props = reported.get(NODE_SET)
    if not isinstance(node_props, dict) or node_props.get("lat") != 0 or node_props.get("lon") != 0:
        return reported

    stored_node_props = (stored or {}).get(NODE_SET) or {}
    if stored_node_props.get("lat") in (None, 0) and stored_node_props.get("lon") in (None, 0):
        return reported

    return {
        **reported,
        NODE_SET: {k: v for k, v in node_props.items() if k not in ("lat", "lon")},
    }


def make_nv_config_handler(
    node_registry: NodeRegistry,
    *,
    registered_feature_sets: Collection[str] | None = None,
) -> Callable[[StorePort, PollResult], None]:
    """Return a handler that detects and reconciles NV config drift.

    Args:
        node_registry: Canonical device aggregate registry. Feature data is
            read from the node aggregate, not the differential poll response.
        registered_feature_sets: The composed product's registered schema. Any
            reported RW_NV drift for a feature set NOT in this set is dropped
            before the merge, so a product without some pack never grows stored
            ``nv_config`` with residue it can never sync.
            Defaults (``None``) to the live registry — under which every set is
            registered, so the filter is a no-op and a full product's
            behaviour is unchanged.

    Returns:
        A handler callable with signature ``(store, result) -> None``.

    The handler:
    1. Reads accumulated feature sets from the node aggregate.
    2. Filters to only RW_NV properties using mesh metadata.
    3. Drops any drift for feature sets absent from the composed registry.
    4. Looks up the device's NodeConfig in the StorePort.
    5. Drops a reported all-zero coordinate pair over a stored real one
       (see ``_drop_null_island``).
    6. Merges the reported NV props into the stored config.
    7. If the merged result differs from the stored config, writes the
       updated NodeConfig back to the StorePort (triggering DB flush).
    """

    def handler(store: StorePort, result: PollResult) -> None:
        node = node_registry.get(result.device_id)
        if node is None:
            return

        feature_data = node.get_all_feature_data()
        if not feature_data:
            return

        reported_nv = filter_nv_properties(feature_data)
        if not reported_nv:
            return

        # Quarantine: never merge reported drift for a
        # feature set the composed registry does not register — it could only
        # ever become unsyncable residue in stored config. No-op when every set
        # is registered (a product whose packs cover the fleet). The push handler owns the once-per-device
        # ErrorStore record; this path stays silent to avoid a per-poll record.
        registered = registered_feature_sets if registered_feature_sets is not None else registered_feature_set_names()
        reported_nv, _quarantined = partition_registered_nv(reported_nv, registered)
        if not reported_nv:
            return

        config = get_config_by_device_id(store, result.device_id)
        if config is None:
            return

        reported_nv = _drop_null_island(config.nv_config, reported_nv)

        merged = merge_nv_config(config.nv_config, reported_nv)
        if merged == config.nv_config:
            return

        # Observability: the merge->persist of RW_NV config is otherwise silent,
        # so a coordinate (or any NV) value changing to 0 would leave no forwarded trace.
        # Emit one INFO line per changed property (device . feature.prop . old->new);
        # these ship to the log stream at INFO and reconstruct the NV-config history.
        for fs_name, prop_name, old_value, new_value in _diff_nv_config(config.nv_config, merged):
            log.info(
                "nv_config change %s %s.%s: %r -> %r",
                result.device_id,
                fs_name,
                prop_name,
                old_value,
                new_value,
            )

        updated = replace(config, nv_config=merged)
        store.put(NodeConfig, config.node_id, updated, source="nv_config_handler")

    return handler
