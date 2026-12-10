# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The radio services and gateway-server's own process (``RadioServicesPort``).

Each protocol runs in its own container (``wisun-br`` as ``wsbrd``, ``openthread``),
restarted through the Docker socket proxy as the RCP reset is. gateway-server
restarts itself by ending its process: compose's restart policy starts it
again, and it builds its meshes from the radio files as it starts.
"""

from __future__ import annotations

import asyncio
import logging
import os
import signal
from typing import TYPE_CHECKING

from src.core.gateway.exceptions.gateway_exceptions import RadioServiceRestartError
from src.infrastructure.rcp.docker_rcp import RCPManagerContainer

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

log = logging.getLogger(__name__)

#: How long gateway-server waits before ending itself, for the reply that
#: asked for the restart to reach the browser.
GATEWAY_RESTART_DELAY_S = 1.0


def _terminate_self() -> None:
    log.warning("Restarting gateway-server to apply a change to its meshes")
    os.kill(os.getpid(), signal.SIGTERM)


class DockerRadioServices:
    """Restarts radio service containers, one at a time, and gateway-server itself.

    Args:
        containers: Each protocol's radio service container.
        terminate: Ends gateway-server's process; a test passes a stand-in.
    """

    def __init__(self, containers: Mapping[str, str], terminate: Callable[[], None] = _terminate_self) -> None:
        self._containers = dict(containers)
        self._terminate = terminate
        self._lock = asyncio.Lock()

    async def restart(self, protocol: str) -> None:
        container = self._containers[protocol]
        async with self._lock:
            result = await RCPManagerContainer(container_name=container).reset_rcp()
        if result.get("status") != "success":
            raise RadioServiceRestartError(
                f"The settings are saved, but the {container} service did not restart: "
                f"{result.get('error', 'unknown error')}"
            )
        log.info("Restarted radio service %s", container)

    def restart_gateway(self) -> None:
        asyncio.get_running_loop().call_later(GATEWAY_RESTART_DELAY_S, self._terminate)
