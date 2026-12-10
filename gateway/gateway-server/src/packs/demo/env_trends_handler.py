# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Handler: record an environmental sensor's readings into its trend series.

Reads the node's accumulated ``envsns`` twin after each answered poll and
adds one sample to the ``EnvTrendsRegistry``. A node without ``envsns`` (every
node of another pack) is skipped, so this costs such a gateway one dict lookup
per poll.
"""

from __future__ import annotations

import math
from typing import TYPE_CHECKING, Any

from src.core.shared.clock import now

if TYPE_CHECKING:
    from collections.abc import Callable

    from src.core.devices.node_domain import NodeRegistry
    from src.core.devices.poll_result import PollResult
    from src.core.devices.ports import StorePort
    from src.packs.demo.env_trends_registry import EnvTrendsRegistry


def _reading(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float) or math.isnan(value):
        return None
    return float(value)


def make_env_trends_handler(
    env_trends_registry: EnvTrendsRegistry,
    node_registry: NodeRegistry,
) -> Callable[[StorePort, PollResult], None]:
    """Return a handler that records envsns temperature and humidity per poll."""

    # The response count of the poll each device's latest sample came from.
    answered: dict[str, int] = {}

    def handler(_store: StorePort, result: PollResult) -> None:
        # A point per poll the node answered, even one that brought nothing
        # new: a steady sensor's readings stay inside their deadband, so its
        # polls carry no envsns change (and the gateway does not count them
        # as successes), yet its twin still holds what it measured. A missed
        # poll reaches the handlers too, with the response count unmoved; a
        # count that moved either way (a re-registered node starts again) is
        # a new answer.
        responses = result.connectivity.response_count
        if answered.get(result.device_id) == responses:
            return
        node = node_registry.get(result.device_id)
        envsns = node.get_feature_data("envsns") if node is not None else None
        if not envsns:
            return
        answered[result.device_id] = responses
        env_trends_registry.record(
            result.device_id, _reading(envsns.get("air_temp")), _reading(envsns.get("humidity")), now()
        )

    return handler
