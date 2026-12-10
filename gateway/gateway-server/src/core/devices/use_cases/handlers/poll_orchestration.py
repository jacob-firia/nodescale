# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Poll orchestration — per-device processing on each poll response.

Called immediately when a device responds to a poll. Runs the handler chain.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable

    from src.core.devices.poll_result import PollResult
    from src.core.devices.ports import StorePort

    # Handler signature: (store, poll_result) -> None
    DeviceHandler = Callable[[StorePort, PollResult], None]

log = logging.getLogger(__name__)

# Consecutive failure count per handler name. Reset to 0 on success.
_handler_failure_counts: dict[str, int] = {}


def get_handler_health() -> dict[str, int]:
    """Return a copy of the handler failure counts, omitting zero-count entries.

    Intended for consumption by the health endpoint to surface persistent
    handler failures.
    """
    return {name: count for name, count in _handler_failure_counts.items() if count > 0}


def reset_handler_health() -> None:
    """Forget every recorded failure.

    The counts are process-global and only ever cleared by a handler
    succeeding, so a run that never re-invokes a failed handler keeps
    reporting it. Tests call this between cases; nothing in production does.
    """
    _handler_failure_counts.clear()


def on_device_update(
    store: StorePort,
    result: PollResult,
    handlers: list[DeviceHandler],
) -> None:
    """Process a single device's poll result and run handlers.

    Runs each handler in sequence. Handlers use the store for NodeConfig
    reads (identity, NV config). Feature set data and connectivity are now
    maintained by the Device Aggregate registries (NodeRegistry and the
    role registries) via the node_registry_handler in the handler chain.

    Args:
        store: In-memory StorePort instance.
        result: PollResult from the mesh callback adapter.
        handlers: Ordered list of handler callables. auto_commission
            should be first (gate for subsequent handlers).
    """
    # Run handler chain
    for handler in handlers:
        handler_name = getattr(handler, "__name__", repr(handler))
        try:
            handler(store, result)
            _handler_failure_counts[handler_name] = 0
        except Exception:
            count = _handler_failure_counts.get(handler_name, 0) + 1
            _handler_failure_counts[handler_name] = count
            if count >= 10:
                log.error(  # noqa: TRY400
                    "Handler %s has failed %d consecutive times for device %s",
                    handler_name,
                    count,
                    result.device_id,
                )
            elif count >= 3:
                log.warning(
                    "Handler %s has failed %d consecutive times for device %s",
                    handler_name,
                    count,
                    result.device_id,
                )
            else:
                log.exception(
                    "Handler %s failed for device %s",
                    handler_name,
                    result.device_id,
                )
