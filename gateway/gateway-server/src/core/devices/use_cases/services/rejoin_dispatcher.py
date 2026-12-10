# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Composite RejoinObserver that fans out to subscribers.

Built and wired in src/app.py. Holds a reference to NodeRegistry
so it can check has_been_confirmed() before dispatching — first-time
registrations (nodes that have never responded to a CoAP poll) are
silently skipped.

Subscriber failures do not block other subscribers or the dispatcher;
they are logged at WARN level.
"""
from __future__ import annotations

import asyncio
import logging
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from src.core.devices.node_domain import NodeRegistry

log = logging.getLogger(__name__)


class RejoinDispatcher:
    """Composite rejoin observer; dispatches to a list of subscribers.

    Each subscriber must implement ``async def on_rejoin(self, device_id: str) -> None``.

    Args:
        node_registry: Used to check has_been_confirmed() before
            dispatching. If None, confirmation check is skipped (useful
            for isolated unit tests of the fan-out logic).
    """

    def __init__(self, node_registry: NodeRegistry | None = None) -> None:
        self._node_registry = node_registry
        self._subscribers: list[Any] = []

    def subscribe(self, observer: Any) -> None:
        """Register an observer to receive on_rejoin events.

        Idempotent: subscribing the same observer instance twice is a no-op.
        """
        if observer not in self._subscribers:
            self._subscribers.append(observer)

    @property
    def subscriber_count(self) -> int:
        """How many observers a rejoin fans out to."""
        return len(self._subscribers)

    async def on_rejoin(self, device_id: str) -> None:
        """Dispatch a rejoin event to all subscribers.

        Skips dispatch if:
        - node_registry is set AND the node is not found in the registry
        - node_registry is set AND node.has_been_confirmed() is False
          (first-time registration, not a re-registration)

        Subscribers run concurrently via asyncio.gather(return_exceptions=True)
        so one failure does not block others.
        """
        if self._node_registry is not None:
            node = self._node_registry.get(device_id)
            if node is None:
                log.debug(
                    "RejoinDispatcher: node %s not in registry; skipping dispatch",
                    device_id,
                )
                return
            if not node.has_been_confirmed():
                log.debug(
                    "RejoinDispatcher: node %s not yet confirmed; "
                    "treating as first registration, skipping dispatch",
                    device_id,
                )
                return

        if not self._subscribers:
            return

        # Snapshot the observers: one may subscribe while the gather is
        # pending, and each result must pair with the observer that made it.
        subscribers = list(self._subscribers)
        log.info(
            "Dispatching on_rejoin for %s to %d subscriber(s)",
            device_id,
            len(subscribers),
        )
        results = await asyncio.gather(
            *(obs.on_rejoin(device_id) for obs in subscribers),
            return_exceptions=True,
        )
        for obs, result in zip(subscribers, results, strict=True):
            if isinstance(result, BaseException):
                log.warning(
                    "RejoinObserver %s raised on on_rejoin for %s: %r",
                    obs.__class__.__name__,
                    device_id,
                    result,
                )
