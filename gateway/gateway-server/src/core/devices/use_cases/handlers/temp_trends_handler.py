# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Handler: record temperature readings from poll data into per-device registry.

Reads a node's latest temperatures through its device kind
(``DeviceKind.temperatures``) and forwards them to the device's
TempTrendsRegistry. A device no kind reads a temperature from, and one with no
valid temperature data, are silently skipped.

Reads accumulated feature data from the NodeRegistry aggregate (spec 06)
rather than from PollResult.raw_data.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from src.core.devices.rules.device_classification import device_temperatures
from src.core.shared.clock import now

if TYPE_CHECKING:
    from collections.abc import Callable

    from src.core.devices.node_domain import NodeRegistry
    from src.core.devices.poll_result import PollResult
    from src.core.devices.ports import StorePort
    from src.core.devices.use_cases.temp_trends_registry import TempTrendsRegistry


def make_temp_trends_handler(
    temp_trends_registry: TempTrendsRegistry,
    node_registry: NodeRegistry,
) -> Callable[[StorePort, PollResult], None]:
    """Return a handler that records temperature data into the per-device registry.

    Args:
        temp_trends_registry: Per-device temperature time-series registry.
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

        temperatures = device_temperatures(node.get_feature_data)
        if not temperatures:
            return

        temp_trends_registry.record(result.device_id, temperatures, now())

    return handler
