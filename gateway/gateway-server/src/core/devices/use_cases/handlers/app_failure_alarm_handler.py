# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Post-ingest handler: the application failure alarm (TheoryOfOps.md 5.8).

The node core's supervisor restarts an application that raised out of main.py,
returned or hung, and counts each failure in ``app.crashCnt``, kept in NV
across reboots, with the last one in ``app.exc`` (shared/features_core.py).
The node raises no alarm bit for it: the gateway does, here, when the count
rises, so an operator learns of a failure the node already recovered from.

The alarm is an event, not a condition: the application is running again by
the time the gateway hears of it, or will be after the supervisor's backoff.
So each rise sends ACTIVE then RTN in one call, leaving an alarm the operator
can acknowledge at once; a further rise before the acknowledgement
re-triggers it and bumps its occurrence count. ``app`` carries no
``alarms_ack``, so the acknowledgement writes nothing to the node
(``GATEWAY_DERIVED_ALARM_SETS``).

The last count seen is per device, in this factory's closure. The first sight
of a device, after a gateway restart too, only records its count: failures
while the gateway was down are not alarmed, and are still counted on the node.
A count that falls (NV erased, a board replaced) is taken as the new baseline.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from src.core.alarms.use_cases.alarm_domain import APP_FAILURE_ALARM_ID, AlarmEvent

if TYPE_CHECKING:
    from collections.abc import Callable

    from src.core.alarms.use_cases.alarm_manager import AlarmRegistry
    from src.core.devices.node_domain import NodeRegistry
    from src.core.devices.poll_result import PollResult
    from src.core.devices.ports import StorePort

log = logging.getLogger(__name__)


def format_app_failure_message(new: int, count: int, exc: str) -> str:
    """The alarm's text: how many failures this rise is, the node's total, and the last."""
    what = "Application failed" if new == 1 else f"Application failed {new} times"
    message = f"{what} ({count} on this node)"
    return f"{message}: {exc}" if exc else message


def make_app_failure_alarm_handler(
    alarm_registry: AlarmRegistry,
    node_registry: NodeRegistry,
) -> Callable[[StorePort, PollResult], None]:
    """Return a handler that alarms when a node's ``app.crashCnt`` rises."""
    last_count: dict[str, int] = {}

    def handler(_store: StorePort, result: PollResult) -> None:
        if not result.raw_data or "app" not in result.raw_data:
            return  # crashCnt can only have moved in a poll that carried app
        node = node_registry.get(result.device_id)
        app = node.get_feature_data("app") if node is not None else None
        if not app:
            return
        count = app.get("crashCnt")
        if not isinstance(count, int):
            return
        previous = last_count.get(result.device_id)
        last_count[result.device_id] = count
        if previous is None or count <= previous:
            return
        node_id = node_registry.node_for_mac(result.device_id)
        if node_id is None:
            return
        exc = app.get("exc")
        message = format_app_failure_message(count - previous, count, exc if isinstance(exc, str) else "")

        def event(*, active: bool) -> AlarmEvent:
            return AlarmEvent(
                node_id=node_id,
                device_id=result.device_id,
                alarm_id=APP_FAILURE_ALARM_ID,
                is_active=active,
                causality="binary",
                event_type="alarm_active" if active else "alarm_rtn",
                feature_set="app",
                message=message,
            )

        alarm_registry.get_or_create(node_id).process_alarm_events([event(active=True), event(active=False)])
        log.warning("Node %s: %s", node_id, message)

    return handler
