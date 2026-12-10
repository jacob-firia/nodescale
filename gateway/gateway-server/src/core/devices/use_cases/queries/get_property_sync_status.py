# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Build a property sync status response from a resolved device."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from src.core.devices.rules.freshness import compute_quality
from src.core.devices.rules.property_judgment import judge_property
from src.core.devices.schemas.sync import PropertySyncInfo, PropertySyncStatusResponse
from src.core.shared.clock import epoch

if TYPE_CHECKING:
    from src.core.devices.rules.freshness import Quality
    from src.core.devices.use_cases.queries.device_resolver import ResolvedDevice


def build_property_sync_info(
    sync_state: Any,
    reported: Any,
    *,
    feature_set: str,
    prop_name: str,
    is_online: bool,
    quality: Quality,
    poll_interval_sec: float,
    now_epoch: float,
) -> PropertySyncInfo:
    """Build the judged per-property block for one property.

    The sync endpoint's shape: the judged verdict (rules/property_judgment.py)
    plus the fields copied straight off the state.
    """
    judgment = judge_property(
        sync_state,
        feature_set=feature_set,
        prop_name=prop_name,
        is_online=is_online,
        quality=quality,
        poll_interval_sec=poll_interval_sec,
        now_epoch=now_epoch,
    )
    queued_at = sync_state.queued_at
    return PropertySyncInfo(
        desired=sync_state.desired,
        reported=reported,
        syncStatus=judgment.status,
        quality=judgment.quality,
        autoCaptured=getattr(sync_state, "auto_captured", False),
        stuck=judgment.stuck,
        reason=judgment.reason,
        pendingSince=datetime.fromtimestamp(queued_at, tz=UTC) if queued_at is not None else None,
        sentAt=datetime.fromtimestamp(sync_state.sent_at, tz=UTC) if sync_state.sent_at is not None else None,
        errorMessage=sync_state.error_message,
        undoValue=sync_state.undo_value,
        isWritable=judgment.is_writable,
        isPersistent=judgment.is_persistent,
        isVolatile=judgment.is_volatile,
    )


def build_property_sync_status(
    node_id: str,
    resolved: ResolvedDevice,
    *,
    poll_interval_sec: float,
) -> PropertySyncStatusResponse:
    """Build a PropertySyncStatusResponse from a ResolvedDevice.

    Args:
        node_id: Node identifier.
        resolved: ResolvedDevice containing sync states and feature set data.
        poll_interval_sec: The live mesh poll cadence. Keyword-only and
            required: the STUCK threshold is a multiple of it, so a default
            here would silently judge against the wrong rate whenever an
            operator had changed the interval.

    Returns:
        PropertySyncStatusResponse with per-property sync info.
    """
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

    properties: dict[str, Any] = {}
    for feature_set, props in resolved.sync_states.items():
        feature_props: dict[str, Any] = {}
        for prop_name, sync_state in props.items():
            raw_data = resolved.raw_feature_sets.get(feature_set, {})
            feature_props[prop_name] = build_property_sync_info(
                sync_state,
                raw_data.get(prop_name),
                feature_set=feature_set,
                prop_name=prop_name,
                is_online=is_online,
                quality=quality,
                poll_interval_sec=poll_interval_sec,
                now_epoch=now_epoch,
            )
        if feature_props:
            properties[feature_set] = feature_props

    return PropertySyncStatusResponse(
        node_id=node_id,
        online=is_online,
        properties=properties,
        timestamp=datetime.now(UTC),
    )
