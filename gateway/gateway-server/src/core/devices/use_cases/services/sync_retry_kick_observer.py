# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Sync-retry kick observer: restarts undelivered writes when a node rejoins.

Subscribes to RejoinDispatcher. A device that reboots announces itself with a
registration datagram, which usually arrives well before the gateway's own
online/offline bookkeeping notices anything — and a device that rebooted is
precisely the one most likely to be missing writes.

The status-transition path (``handle_node_status_change``) calls the same
``kick_retries``. Both firing is normal and harmless: the first one to run
leaves nothing eligible, so the second returns 0.

It does no mesh I/O — it only moves local sync state — so there is nothing
to retry and no transient error to absorb. The kicked properties ride the
next ordinary poll.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from src.core.devices.use_cases.property_sync_manager import CommandsManager

log = logging.getLogger(__name__)


class SyncRetryKickObserver:
    """Restarts backoff and re-queues undelivered writes on rejoin."""

    def __init__(self, commands_manager: CommandsManager) -> None:
        self._commands = commands_manager

    async def on_rejoin(self, device_id: str) -> None:
        """Promote this device's undelivered writes for the next poll."""
        try:
            sync_manager = self._commands.get_existing_sync_manager(device_id)
        except Exception:
            log.exception(
                "SyncRetryKickObserver: could not resolve a sync manager for %s",
                device_id,
            )
            return

        if sync_manager is None:
            # No writes have ever been tracked for this device. Nothing to kick;
            # not a problem worth logging above debug.
            log.debug("SyncRetryKickObserver: no sync manager for %s", device_id)
            return

        try:
            count = sync_manager.kick_retries(reason="device rejoined the mesh")
        except Exception:
            log.exception(
                "SyncRetryKickObserver: kick failed for %s",
                device_id,
            )
            return

        if count > 0:
            log.info(
                "SyncRetryKickObserver: re-queued %d properties for %s on rejoin",
                count,
                device_id,
            )
