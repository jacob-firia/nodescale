# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Alarm ingestion handler factory.

Returns a handler registered in the ingestion pipeline by app.py's lifespan.
Evaluates alarm events for each device based on accumulated feature data.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

from src.core.alarms import boards
from src.core.alarms.boards import rtn_not_active as _rtn_not_active
from src.core.alarms.use_cases.alarm_domain import (
    NODE_ALARM_COUNT,
    OFFLINE_ALARM_ID,
    AlarmEvent,
    format_node_alarm_message,
)
from src.core.devices.node_queries import get_config_by_device_id
from src.core.devices.use_cases.handlers.learned_alarm_hook import raise_learned_alarms
from src.mesh.feature_data import ConnectionStatus
from src.mesh.features_desc import NODE_SET

if TYPE_CHECKING:
    from collections.abc import Callable

    from src.core.alarms.use_cases.alarm_manager import AlarmRegistry
    from src.core.devices.node_domain import NodeRegistry
    from src.core.devices.poll_result import PollResult
    from src.core.devices.ports import NodeStatusChangeObserver, StorePort

log = logging.getLogger(__name__)


# The board this handler reads with code of its own; the catalog's boards are
# read by their codecs or a slot scan (``core.alarms.boards``).
_BOARDS_WITH_HANDLER_CODE = frozenset({NODE_SET})


def _battery_message(alarm_id: int, pwr_data: dict[str, Any] | None) -> str:
    """The node alarm message, with the pack reading that raised it.

    Both numbers ride along because firmware raises on either one: a gauge
    reading 100 % on a low-voltage pack is the case the operator needs to see.
    """
    message = format_node_alarm_message(alarm_id)
    if not pwr_data:
        return message
    parts = []
    if pwr_data.get("vBat") is not None:
        parts.append(f"{float(pwr_data['vBat']):.1f} V")
    if pwr_data.get("batSoc") is not None:
        parts.append(f"{int(pwr_data['batSoc'])}%")
    return f"{message} ({', '.join(parts)})" if parts else message


def make_alarm_status_observer(
    alarm_registry: AlarmRegistry,
    node_registry: NodeRegistry,
) -> NodeStatusChangeObserver:
    """Build an observer that fires/clears the synthetic OFFLINE alarm
    on node ONLINE↔OFFLINE transitions.

    Driven by the connectivity layer's status-change signals rather than a
    previous-status dict of its own, so it fires only on real transitions:
    nothing is forgotten at startup and no fast flip is missed.

    Defensive guards: both branches gate on `old` so the observer is
    self-sufficient if ever invoked outside the status-change observer's
    filtering (e.g., in unit tests). Under that contract this is redundant but
    harmless — UNKNOWN→OFFLINE and UNKNOWN→ONLINE never reach here.
    """

    def observer(mac: str, old: ConnectionStatus, new: ConnectionStatus) -> None:
        node_id = node_registry.node_for_mac(mac)
        if node_id is None:
            return  # unknown device — safe to ignore
        alarm_mgr = alarm_registry.get_or_create(node_id)

        if new == ConnectionStatus.OFFLINE and old == ConnectionStatus.ONLINE:
            if not alarm_mgr.is_alarm_active(node_id, NODE_SET, OFFLINE_ALARM_ID):
                event = AlarmEvent(
                    node_id=node_id,
                    device_id=mac,
                    alarm_id=OFFLINE_ALARM_ID,
                    is_active=True,
                    causality="binary",
                    event_type="alarm_active",
                    feature_set=NODE_SET,
                    message="Device offline",
                )
                alarm_mgr.process_alarm_events([event])
                log.info("Node %s: Offline alarm triggered", node_id)
        elif (
            new == ConnectionStatus.ONLINE
            and old == ConnectionStatus.OFFLINE
            and alarm_mgr.is_alarm_active(node_id, NODE_SET, OFFLINE_ALARM_ID)
        ):
            alarm_mgr.auto_clear_alarm(
                node_id,
                NODE_SET,
                OFFLINE_ALARM_ID,
                reason="system:auto_reconnect",
            )
            log.info(
                "Node %s: Offline alarm auto-cleared (device reconnected)",
                node_id,
            )

    return observer


def make_alarm_handler(
    alarm_registry: AlarmRegistry,
    node_registry: NodeRegistry | None = None,
    learned_sets: Callable[..., Any] | None = None,
) -> Callable[[StorePort, PollResult], None]:
    """Return a handler that evaluates alarm events for each device.

    Registered in the ingestion pipeline by app.py's lifespan.

    Args:
        alarm_registry: AlarmRegistry used to look up or create AlarmManagers.
        node_registry: Optional NodeRegistry. When provided, accumulated feature
            data is read from Node objects instead of the StorePort.
        learned_sets: Optional; the learned sets of the bundle a node runs, from
            its ``app`` set. When provided, their alarm blocks raise too.
    """

    def handler(store: StorePort, result: PollResult) -> None:
        config = get_config_by_device_id(store, result.device_id)
        if not config:
            return

        node_id = config.node_id
        alarm_mgr = alarm_registry.get_or_create(node_id)

        # Read ALL feature data from the canonical aggregate.
        # node_registry is always supplied for this handler — set to None
        # only by dead mocking paths.
        node = node_registry.get(result.device_id) if node_registry is not None else None
        pwr_data = node.get_feature_data("pwr") if node else None
        node_data = node.get_feature_data(NODE_SET) if node else None

        # Every board in the order core.alarms.boards pins; node is last.
        boards.follow_board_readings(alarm_mgr, node, node_id)
        boards.raise_board_alarms(alarm_mgr, node, node_id, result.device_id, after_learned=False)
        boards.raise_catalog_alarms(alarm_mgr, node, node_id)
        raise_learned_alarms(alarm_mgr, node_id, result.device_id, node, learned_sets, _BOARDS_WITH_HANDLER_CODE)
        boards.raise_board_alarms(alarm_mgr, node, node_id, result.device_id, after_learned=True)

        # --- Node alarm events (from node bitmasks) ---
        # NODE_ALM_LOWBATT is the battery-low alarm. Firmware decides it on the
        # resting pack voltage first and the gauge second; the gateway reports
        # that decision rather than re-deriving one from batSoc, which reads
        # 100 % on a pack a fast discharge has taken below the lockout floor.
        node_alarms_active: int | None = None
        node_alarms_rtn = 0
        if node_data and "alarms_active" in node_data:
            node_alarms_active = int(node_data.get("alarms_active", 0))
            node_alarms_rtn = _rtn_not_active(node_alarms_active, node_data)

            node_alarm_events: list[AlarmEvent] = []
            for alarm_id in range(NODE_ALARM_COUNT):
                bit_mask = 1 << alarm_id
                if node_alarms_active & bit_mask:
                    node_alarm_events.append(
                        AlarmEvent(
                            node_id=node_id,
                            device_id=result.device_id,
                            alarm_id=alarm_id,
                            is_active=True,
                            causality="binary",
                            event_type="alarm_active",
                            feature_set=NODE_SET,
                            message=_battery_message(alarm_id, pwr_data),
                        )
                    )
                if node_alarms_rtn & bit_mask:
                    node_alarm_events.append(
                        AlarmEvent(
                            node_id=node_id,
                            device_id=result.device_id,
                            alarm_id=alarm_id,
                            is_active=False,
                            causality="binary",
                            event_type="alarm_rtn",
                            feature_set=NODE_SET,
                            message=format_node_alarm_message(alarm_id),
                        )
                    )
            if node_alarm_events:
                alarm_mgr.process_alarm_events(node_alarm_events)

        # --- Firmware reconciliation (needs accumulated bitmasks) ---
        boards.reconcile_boards(alarm_mgr, node, node_id)
        if node_alarms_active is not None:
            alarm_mgr.reconcile_node_alarms_with_firmware(node_id, node_alarms_active, node_alarms_rtn)

    return handler
