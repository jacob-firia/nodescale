# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Read and control the wsbrd container through the docker-socket proxy.

Implements ``WsbrdRadioPort`` (``src/core/gateway/ports.py``). gateway-server
has no Docker socket of its own; the docker-socket proxy on the host
is the deliberate, narrowed channel, bound to 127.0.0.1:2375; its
configuration (``deploy/proxy/haproxy.cfg``) allows each call this reader
makes by method and exact path.

Judges by ``State.Status``. Docker keeps ``State.Running`` true while a
container is restarting, so a reader that checks ``Running`` first takes a
crash-looping wsbrd for healthy. It reads inspect, not the container list,
for the restart count, start time and exit code the Wi-SUN card shows.

``stop``, ``start`` and ``restart`` are Docker's verbs, addressed by container
name. Docker answers 204 when it acted and 304 when the container was already
in that state; both are done.

Not exported from ``src.infrastructure.rcp``: that package is imported from
core, and ``httpx`` must stay out of core's import chain (``core_purity``).
"""

from __future__ import annotations

import logging
from typing import Any, Optional

import httpx

from src.core.gateway.exceptions import RadioControlError
from src.core.gateway.ports import RadioInspection

log = logging.getLogger(__name__)

DEFAULT_PROXY_URL = "http://localhost:2375"
DEFAULT_CONTAINER = "wsbrd"

# An operator's page load waits on this read. The proxy is on loopback and
# answers in milliseconds; anything slower is a proxy in trouble.
DEFAULT_TIMEOUT_S = 3.0

# Seconds Docker gives wsbrd to exit on SIGTERM before it kills it. wsbrd
# exits at once on SIGTERM, so this is a ceiling, not a wait.
STOP_GRACE_S = 5

# A stop or restart can take the whole grace period, and a start opens the
# radio's serial device; leave room for both.
CONTROL_TIMEOUT_S = 20.0

# What each verb does, for the error an operator reads.
_VERB_TEXT = {"stop": "stop", "start": "start", "restart": "restart"}


class DockerWsbrdRadio:
    """The wsbrd container, read through the docker-socket proxy."""

    def __init__(
        self,
        proxy_url: str = DEFAULT_PROXY_URL,
        container_name: str = DEFAULT_CONTAINER,
        timeout_s: float = DEFAULT_TIMEOUT_S,
        control_timeout_s: float = CONTROL_TIMEOUT_S,
    ) -> None:
        self._proxy_url = proxy_url
        self._container_name = container_name
        self._timeout_s = timeout_s
        self._control_timeout_s = control_timeout_s

    async def inspect(self) -> Optional[RadioInspection]:
        """``GET /containers/wsbrd/json``, or None when it cannot be read."""
        try:
            async with httpx.AsyncClient(base_url=self._proxy_url, timeout=self._timeout_s) as client:
                response = await client.get(f"/containers/{self._container_name}/json")
        except httpx.HTTPError as e:
            log.debug("wsbrd container state unavailable: %r", e)
            return None
        if response.status_code != 200:
            log.debug("wsbrd container inspect returned HTTP %d", response.status_code)
            return None
        try:
            body: Any = response.json()
        except ValueError:
            log.debug("wsbrd container inspect returned a body that is not JSON")
            return None
        return _inspection_from(body)

    async def stop(self) -> None:
        """``POST /containers/wsbrd/stop``; 304 (already stopped) is done."""
        await self._control("stop", {"t": STOP_GRACE_S})

    async def start(self) -> None:
        """``POST /containers/wsbrd/start``; 304 (already running) is done."""
        await self._control("start", None)

    async def restart(self) -> None:
        """``POST /containers/wsbrd/restart``: stop if running, then start."""
        await self._control("restart", {"t": STOP_GRACE_S})

    async def _control(self, verb: str, params: Optional[dict[str, Any]]) -> None:
        """Send one of Docker's container verbs, raising ``RadioControlError`` unless it is done."""
        what = f"{_VERB_TEXT[verb]} the mesh radio"
        try:
            async with httpx.AsyncClient(base_url=self._proxy_url, timeout=self._control_timeout_s) as client:
                response = await client.post(f"/containers/{self._container_name}/{verb}", params=params)
        except httpx.HTTPError as e:
            raise RadioControlError(f"The gateway could not reach Docker to {what}: {e!r}") from e
        if response.status_code in {204, 304}:
            log.info("wsbrd %s: HTTP %d", verb, response.status_code)
            return
        if response.status_code == 404:
            raise RadioControlError(
                f"Docker has no container named {self._container_name}, so the gateway could not {what}."
            )
        raise RadioControlError(f"Docker refused to {what} (HTTP {response.status_code}): {_docker_message(response)}")


def _docker_message(response: httpx.Response) -> str:
    """Docker's own explanation from an error reply, or the reply text."""
    try:
        body: Any = response.json()
    except ValueError:
        return response.text.strip()[:200] or "no explanation given"
    message = body.get("message") if isinstance(body, dict) else None
    return message if isinstance(message, str) and message else "no explanation given"


def _inspection_from(body: Any) -> Optional[RadioInspection]:
    """Map Docker's inspect body onto the port's value, or None if malformed."""
    state = body.get("State") if isinstance(body, dict) else None
    if not isinstance(state, dict) or not isinstance(state.get("Status"), str):
        log.debug("wsbrd container inspect has no State.Status")
        return None
    exit_code = state.get("ExitCode")
    restart_count = body.get("RestartCount")
    started_at = state.get("StartedAt")
    return RadioInspection(
        status=state["Status"].lower(),
        restarting=bool(state.get("Restarting", False)),
        restart_count=restart_count if isinstance(restart_count, int) else 0,
        started_at=started_at if isinstance(started_at, str) else None,
        exit_code=exit_code if isinstance(exit_code, int) else None,
    )
