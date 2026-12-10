# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Handler: update field summary TimeSeriesWindow from poll data.

Reads a node's latest temperatures through its device kind
(``DeviceKind.temperatures``) and forwards them to the field summary
TimeSeriesWindow. A device no kind reads a temperature from, and one
reporting no temperature, are silently skipped.

Reads accumulated feature data from the NodeRegistry aggregate (spec 06)
rather than from PollResult.raw_data.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from src.core.devices.rules.device_classification import device_temperatures
from src.core.shared.clock import now

if TYPE_CHECKING:
    from collections.abc import Callable

    from src.core.devices.node_domain import NodeRegistry
    from src.core.devices.poll_result import PollResult
    from src.core.devices.ports import StorePort


def make_field_summary_handler(
    field_summary_window: Any,
    node_registry: NodeRegistry,
) -> Callable[[StorePort, PollResult], None]:
    """Return a handler that forwards temperatures to a TimeSeriesWindow.

    Args:
        field_summary_window: A TimeSeriesWindow[HourlyBucket] instance.
            The handler calls ``get_bucket(current_time).update(temps)`` on each poll.
        node_registry: NodeRegistry for reading accumulated feature data.

    Returns:
        A handler callable with signature ``(store, result) -> None``.
    """

    def handler(_store: StorePort, result: PollResult) -> None:
        if not result.raw_data:
            return

        node = node_registry.get(result.device_id)
        if node is None:
            return

        temps = device_temperatures(node.get_feature_data)
        if not temps:
            return

        current_time = now()
        bucket = field_summary_window.get_bucket(current_time)
        if bucket is not None:
            bucket.update(temps)

    return handler
