# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Every property a node reports, with its value, sync state and freshness: the advanced values read.

The per-node ``/advanced/values`` route serves this, and so does any read that
covers many nodes at once, so a value means the same wherever it is read.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from src.core.devices.rules.freshness import compute_quality
from src.core.devices.schemas.advanced_schemas import AdvancedValuesResponse
from src.core.devices.use_cases.queries.get_advanced_schema import LearnedSetView, learned_set_views
from src.core.devices.use_cases.queries.get_fleet_properties import build_property_value_info
from src.core.shared.clock import epoch
from src.mesh import FEATURES, PropAccess

if TYPE_CHECKING:
    from src.core.devices.use_cases.queries.device_resolver import ResolvedDevice

__all__ = ["build_values_response", "learned_access"]


def learned_access(prop: Any, view: LearnedSetView) -> tuple[bool, bool, bool]:
    """``(is_writable, is_persistent, is_volatile)`` of a learned property, from its schema and hints."""
    hints = view.hints.get("props", {}).get(str(prop.key), {})
    writable = bool(prop.access & PropAccess.WRITE) and hints.get("writable") is not False
    return writable, bool(prop.access & PropAccess.NV), bool(prop.access & PropAccess.VOLATILE)


def build_values_response(
    resolved: ResolvedDevice,
    *,
    poll_interval_sec: float,
    learned: dict[str, LearnedSetView] | None = None,
    learned_service: Any = None,
) -> AdvancedValuesResponse:
    """Build an AdvancedValuesResponse from a ResolvedDevice.

    Walks every property the device reports, not only the ones carrying a sync
    state, and stamps each with the same judged verdict the sync endpoint
    serves. ``poll_interval_sec`` is what STUCK is scaled to; it is required
    rather than defaulted so a caller cannot silently judge against a poll rate
    the gateway is not running. A set the node's application bundle declares is
    walked from that bundle (*learned*, or built from *learned_service* for a
    device resolved after a refresh), its access read from the bundle's schema.
    """
    if learned is None:
        learned = learned_set_views(learned_service, resolved)
    values_response: dict[str, Any] = {}
    is_online = resolved.connectivity is not None and resolved.connectivity.status == "online"
    now_epoch = epoch()
    # One clock, one instant: the same now_epoch that ages the pending episodes
    # also ages the last-heard evidence, so a response cannot claim a device is
    # fresh in one field and overdue in another.
    last_seen = resolved.connectivity.last_seen if resolved.connectivity is not None else None
    quality = compute_quality(
        is_online=is_online,
        seconds_since_last_heard=int(now_epoch - last_seen) if last_seen is not None else None,
    )

    for feature_name in resolved.feature_set_names:
        view = None if feature_name in FEATURES else learned.get(feature_name)
        if feature_name not in FEATURES and view is None:
            continue

        feature_def = FEATURES[feature_name] if view is None else view.feature_set
        raw_data = resolved.raw_feature_sets.get(feature_name, {})
        stamps = resolved.reported_at.get(feature_name, {})
        feature_values: dict[str, Any] = {}

        for prop in feature_def.properties:
            # BYTE_STRING values (e.g. pwr.chgRegs) serialize as base64 via
            # PropertyValueInfo's own field serializer.
            feature_values[prop.name] = build_property_value_info(
                resolved.sync_states.get(feature_name, {}).get(prop.name),
                raw_data.get(prop.name),
                feature_set=feature_name,
                prop_name=prop.name,
                is_online=is_online,
                quality=quality,
                poll_interval_sec=poll_interval_sec,
                now_epoch=now_epoch,
                reported_at=stamps.get(prop.name),
                access=None if view is None else learned_access(prop, view),
            )

        if feature_values:
            values_response[feature_name] = feature_values

    return AdvancedValuesResponse(
        node_id=resolved.node_id,
        online=is_online,
        quality=quality,
        values=values_response,
        timestamp=datetime.now(UTC),
    )
