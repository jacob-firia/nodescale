# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Handler: record poll diffs to the device event log.

Reads the current feature data from the node aggregate (NOT from
PollResult.raw_data) so the event log always reflects the canonical
accumulated state.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable

    from src.core.devices.node_domain import NodeRegistry
    from src.core.devices.poll_result import PollResult
    from src.core.devices.ports import StorePort
    from src.core.observability.use_cases.event_log import DeviceEventLog


def make_event_log_handler(
    event_log: DeviceEventLog,
    node_registry: NodeRegistry,
) -> Callable[[StorePort, PollResult], None]:
    """Create a handler that records diffs to the event log.

    Args:
        event_log: DeviceEventLog instance for recording property changes.
        node_registry: Canonical device aggregate registry. The handler
            reads ``get_all_feature_data()`` from the node so diffs
            reflect accumulated state, not the differential poll response.

    Returns:
        A handler callable with signature ``(store, result) -> None``.
    """

    def handler(_store: StorePort, result: PollResult) -> None:
        node = node_registry.get(result.device_id)
        if node is None:
            return
        feature_data = node.get_all_feature_data()
        if feature_data:
            event_log.record_diff(result.device_id, feature_data)

    return handler
