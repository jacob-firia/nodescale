# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Which alarms count toward the site — the one answer every fleet reader shares.

The site alarm list, the site alarm count (and the heartbeat number built on
it), the ``counted`` flag on each ``alarm_event`` telemetry line and the
counted-set telemetry snapshot all ask the same question. If each wrote the rule
out for itself, the cloud's list could quietly stop matching the gateway's own
number, so the rule lives here and nowhere else.

An alarm counts when it is annunciated (``is_annunciated``: not returned to
normal) and its device is in scope. A device is in scope when:

- it has a commissioned ``NodeConfig`` — decommissioning a device removes
  its alarms from the site outright; and
- the node that config names (by the config's ``device_id``, so after a board
  swap the new board decides) is administratively enabled. Only the operator's
  out-of-service act, as the device's kind defines it, excludes; a state the
  device's firmware forced does not, and a node the registry has never seen
  counts (``is_node_administratively_enabled``).

Fleet scope only. A device's own pages read its alarms whatever its service
state, and never come through here.

The gateway's site alarms (``SITE_NODE_ID``, ``site_alarms.py``) belong to
no device and always count: they are about the site itself. They are in the
counted set and count on their ``alarm_event`` lines, so the cloud lists and
notifies them, and the gateway's own alarm list and counts take them at fleet
scope (``get_alarms``, ``get_alarm_counts``).
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Optional

from src.core.alarms.use_cases.alarm_domain import SITE_NODE_ID, is_annunciated_alarm
from src.core.devices.node_queries import get_all_configs, get_config
from src.core.devices.rules.operational_rules import is_node_administratively_enabled

if TYPE_CHECKING:
    from src.core.alarms.use_cases.alarm_manager import AlarmManager, AlarmRegistry
    from src.core.devices.node_domain import NodeRegistry
    from src.core.devices.ports import StorePort


def is_config_in_alarm_scope(cfg: Any, node_registry: NodeRegistry | None) -> bool:
    """Does this commissioned device's alarms count toward the site?"""
    return is_node_administratively_enabled(node_registry.get(cfg.device_id) if node_registry else None)


def is_node_in_alarm_scope(store: StorePort | None, node_registry: NodeRegistry | None, node_id: str) -> bool:
    """``is_config_in_alarm_scope`` from a node id.

    ``False`` when there is no store or the node has no ``NodeConfig``:
    an uncommissioned device is outside the fleet. One dict get and one node
    read, so it is cheap enough to ask on every alarm transition. The site
    alarms' node is always in scope.
    """
    if node_id == SITE_NODE_ID:
        return True
    if store is None:
        return False
    cfg = get_config(store, node_id)
    return cfg is not None and is_config_in_alarm_scope(cfg, node_registry)


def counted_alarm_uuids(
    store: StorePort | None,
    alarm_registry: AlarmRegistry | None,
    node_registry: NodeRegistry | None,
) -> list[str]:
    """The UUIDs of every alarm the site counts, sorted.

    The same set ``get_alarm_counts`` tallies as ``annunciated`` at fleet scope.
    Reads the managers' active alarms only: an archived alarm has returned to
    normal by definition, so the history can hold nothing that counts. The
    site alarms count too, as they do in ``get_alarm_counts``.
    """
    if store is None or alarm_registry is None:
        return []
    uuids: list[str] = []
    site = alarm_registry.get(SITE_NODE_ID)
    if site is not None:
        uuids.extend(alarm.id for alarm in site.active_alarms.values() if is_annunciated_alarm(alarm))
    for cfg in get_all_configs(store):
        if not is_config_in_alarm_scope(cfg, node_registry):
            continue
        mgr = alarm_registry.get(cfg.node_id)
        if mgr is None:
            continue
        uuids.extend(alarm.id for alarm in mgr.active_alarms.values() if is_annunciated_alarm(alarm))
    uuids.sort()
    return uuids


def site_alarm_manager(
    alarm_registry: AlarmRegistry,
    *,
    node_id: Optional[str],
    device_filtered: bool,
) -> AlarmManager | None:
    """The site alarms' manager when the alarm list or count asked for them, else None.

    The site alarms belong to no device, so they are listed and counted at
    fleet scope and under their own id, never under a device kind or role
    (``device_filtered``) or another node.
    """
    if device_filtered or node_id not in (None, SITE_NODE_ID):
        return None
    return alarm_registry.get(SITE_NODE_ID)
