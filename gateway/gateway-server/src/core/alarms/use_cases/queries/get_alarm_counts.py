# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Get aggregated alarm counts."""

from __future__ import annotations

from typing import TYPE_CHECKING, Optional

from src.core.alarms.use_cases.alarm_domain import is_annunciated, merged_alarm_records
from src.core.alarms.use_cases.queries.alarm_scope import is_config_in_alarm_scope, site_alarm_manager
from src.core.devices.node_queries import get_all_configs
from src.core.devices.rules.device_classification import role_matches, roles_from_features
from src.core.devices.rules.device_type_helpers import derive_device_type

if TYPE_CHECKING:
    from collections.abc import Mapping

    from src.core.alarms.use_cases.alarm_manager import AlarmManager, AlarmRegistry
    from src.core.alarms.use_cases.schemas.alarm_schemas import AlarmCountsResponse
    from src.core.devices.node_domain import NodeRegistry
    from src.core.devices.ports import StorePort


def _carries_role(role: str, node_registry: NodeRegistry | None, device_id: str) -> bool:
    """Does this device carry the filtered role?

    Single in-memory source of truth: the open role map derived from the
    feature-set names the device has reported. A device the registry has never
    seen carries no roles, so it matches a positive filter never and a negated
    one always — the same answer as a device carrying no matching feature set.
    """
    node = node_registry.get(device_id) if node_registry is not None else None
    feature_sets = node.get_all_feature_data() if node else {}
    return role_matches(role, roles_from_features(feature_sets.keys()))


def _passes_device_filters(
    node_registry: NodeRegistry | None,
    device_id: str,
    *,
    role: Optional[str],
    kind_filters: Mapping[str, bool],
) -> bool:
    """Does this device pass the role filter and the device-kind filters?

    A different question from ``_carries_role``: that asks which capabilities
    the device has, this asks which single kind it classifies as, so the kind
    filters partition the fleet. ``kind_filters`` maps a kind to whether the
    device must classify as it. A device the registry has never seen
    classifies as no kind and fails every positive filter.
    """
    if role is not None and not _carries_role(role, node_registry, device_id):
        return False
    if not kind_filters:
        return True
    node = node_registry.get(device_id) if node_registry is not None else None
    feature_sets = node.get_all_feature_data() if node else {}
    device_type = derive_device_type(feature_sets.keys())
    return all((device_type == kind) == wanted for kind, wanted in kind_filters.items())


def _managers_in_scope(
    store: StorePort | None,
    alarm_registry: AlarmRegistry,
    node_registry: NodeRegistry | None,
    *,
    node_id: Optional[str],
    kind_filters: Mapping[str, bool],
    role: Optional[str],
) -> list[AlarmManager]:
    """The alarm managers of every device the filters admit, and the site's when asked."""
    managers: list[AlarmManager] = []
    for cfg in get_all_configs(store) if store else []:
        if node_id and cfg.node_id != node_id:
            continue

        # Fleet scope only. Asked about one device, this answers for that device
        # whatever its service state -- a parked device's own page is its own
        # record and must still show its alarms. Asked about the site, a row the
        # operator has taken out of service is not part of how the site is doing.
        if not node_id and not is_config_in_alarm_scope(cfg, node_registry):
            continue

        if not _passes_device_filters(
            node_registry,
            cfg.device_id,
            role=role,
            kind_filters=kind_filters,
        ):
            continue

        mgr = alarm_registry.get(cfg.node_id)
        if mgr:
            managers.append(mgr)

    # The site alarms count with the fleet, as in the heartbeat's count
    # (counted_alarm_uuids).
    site = site_alarm_manager(
        alarm_registry,
        node_id=node_id,
        device_filtered=role is not None or bool(kind_filters),
    )
    if site is not None:
        managers.append(site)
    return managers


def get_alarm_counts(
    store: StorePort | None,
    alarm_registry: AlarmRegistry,
    *,
    node_id: Optional[str] = None,
    kind_filters: Mapping[str, bool] | None = None,
    role: Optional[str] = None,
    node_registry: NodeRegistry | None = None,
) -> AlarmCountsResponse:
    """Get aggregated alarm counts.

    ``kind_filters`` maps a device kind to whether a counted device must
    classify as it.
    """
    from src.core.alarms.use_cases.schemas.alarm_schemas import AlarmCausalityCounts, AlarmCountsResponse

    active_unacknowledged = 0
    active_acknowledged = 0
    rtn = 0
    annunciated = 0
    total = 0
    causality_counts: dict[str, int] = {
        "threshold": 0,
        "rate": 0,
        "both": 0,
        "sensor_error": 0,
        "binary": 0,
        "unknown": 0,
    }

    managers = _managers_in_scope(
        store,
        alarm_registry,
        node_registry,
        node_id=node_id,
        kind_filters=kind_filters or {},
        role=role,
    )
    for mgr in managers:
        # The stored records, uncopied: an archived one counts as returned to
        # normal whatever it says, which is the rule the merged history
        # applies by copying every archived record, a cost paid per history
        # entry on each poll of the overview.
        for alarm_dict, archived in merged_alarm_records(mgr):
            is_rtn = archived or alarm_dict.get("returned_to_normal", False)
            is_ack = alarm_dict.get("acknowledged", False)

            # Everything on record in scope -- the row count of the alarm
            # list's "All" view. A recovered-and-acknowledged alarm is fully
            # handled, so it lands in none of the named buckets below, and it
            # is still on record, so it counts here.
            total += 1

            if is_annunciated(is_rtn=is_rtn, is_ack=is_ack):
                annunciated += 1

            if not is_rtn and not is_ack:
                active_unacknowledged += 1
            elif not is_rtn and is_ack:
                active_acknowledged += 1
            elif is_rtn and not is_ack:
                rtn += 1

            # Causality breakdown
            causality = alarm_dict.get("causality", "unknown")
            if causality in causality_counts:
                causality_counts[causality] += 1
            else:
                causality_counts["unknown"] += 1

    return AlarmCountsResponse(
        active_unacknowledged=active_unacknowledged,
        active_acknowledged=active_acknowledged,
        rtn=rtn,
        annunciated=annunciated,
        total=total,
        by_causality=AlarmCausalityCounts(**causality_counts),
    )
