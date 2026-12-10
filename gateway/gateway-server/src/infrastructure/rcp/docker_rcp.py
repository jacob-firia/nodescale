# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Docker-socket RCP manager.

Used when the gateway runs inside a container and the WiSUN border-router
runs as a sibling container (Docker Compose). All operations talk to a
Docker socket proxy over HTTP — no systemd dependency.

Implements RCPManagerPort (defined in src/core/gateway/ports.py).

Two of Docker's rules shape this code:

- Stopping a container that is not running, or starting one that is, answers
  304 Not Modified. That is "already so", not a failure; without it a reset
  could not bring back a stopped radio.
- A container in a restart loop keeps ``State.Running`` true, with
  ``State.Status`` ``restarting``. The list's ``State`` is that status, so a
  wsbrd that dies on every start is not reported as running.

The container is addressed by its name, and its state is read from the
container list, never from inspect. The proxy allows inspect for no
container this manager drives: openthread's inspect body carries its
environment, the Thread network key included.
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
from typing import Any, Optional
from urllib.error import HTTPError
from urllib.request import Request, urlopen

log = logging.getLogger(__name__)

HTTP_NOT_MODIFIED = 304


def _container_status(entry: Any) -> str:
    """The container's state from its entry in Docker's container list.

    The list's ``State`` is inspect's ``State.Status`` (``running``,
    ``restarting``, ``exited``, ...), so a restart loop reads as
    ``restarting``, not running.
    """
    if not isinstance(entry, dict):
        return "unknown"
    state = entry.get("State")
    if isinstance(state, str) and state:
        return state.lower()
    return "unknown"


class RCPManagerContainer:
    """Manages RCP reset operations for containerized WiSUN Border Router.

    Uses Docker socket proxy API to control the container.
    """

    COMMAND_TIMEOUT = 10  # HTTP request timeout
    SERVICE_START_TIMEOUT = 10  # Max wait time for container to become healthy

    def __init__(
        self,
        docker_proxy_url: str = "http://localhost:2375",
        container_name: str = "wsbrd",
    ):
        """Initialize container-based RCP manager.

        Args:
            docker_proxy_url: Docker socket proxy URL.
            container_name: Container name.
        """
        self.docker_proxy_url = docker_proxy_url
        self.container_name = container_name

        # Lock to prevent concurrent reset operations
        self._reset_lock = asyncio.Lock()

        log.info("RCP Container Manager initialized for container: %s", self.container_name)

    async def reset_rcp(self) -> dict[str, Any]:
        """Reset RCP by restarting the container.

        Sequence:
        1. Stop container
        2. Remove container to clear state
        3. Start container (assumes docker-compose or similar will recreate)
        4. Poll until container is running/healthy

        Returns:
            Dict with status information:
            - step: Current/completed step
            - status: 'success' or 'failed'
            - error: Error message (if failed)
            - service_status: Final container status
            - duration: Time taken
        """
        # Check if reset is already in progress
        if self._reset_lock.locked():
            log.warning("Container RCP reset already in progress - rejecting concurrent request")
            return {
                "step": "rejected",
                "status": "failed",
                "error": "RCP reset already in progress. Please wait for current operation to complete.",
                "service_status": "unknown",
            }

        # Acquire lock to prevent concurrent resets
        async with self._reset_lock:
            return await self._execute_reset()

    async def _execute_reset(self) -> dict[str, Any]:
        """Execute container restart sequence.

        Returns:
            Dict with step, status, error, and service_status.
        """
        start_time = time.time()

        try:
            # Step 1: Find the container
            log.info("RCP Container Reset Step 1: Finding container %s", self.container_name)
            if await self._list_state() is None:
                return {
                    "step": "find_container",
                    "status": "failed",
                    "error": f"Container '{self.container_name}' not found",
                    "service_status": "not_found",
                }

            # Step 2: Stop container
            log.info("RCP Container Reset Step 2: Stopping container %s", self.container_name)
            success, error = await self._stop_container()

            if not success:
                return {
                    "step": "stop_container",
                    "status": "failed",
                    "error": error,
                    "service_status": "unknown",
                }

            # Step 3: Start container
            log.info("RCP Container Reset Step 3: Starting container %s", self.container_name)
            success, error = await self._start_container()

            if not success:
                return {
                    "step": "start_container",
                    "status": "failed",
                    "error": error,
                    "service_status": "failed",
                }

            # Step 4: Poll for container to become running
            log.info("RCP Container Reset Step 4: Polling for container to become running")
            container_status = await self._poll_container_status()
            duration = time.time() - start_time

            if container_status != "running":
                return {
                    "step": "verify",
                    "status": "failed",
                    "error": f"Container failed to start properly. Status: {container_status}",
                    "service_status": container_status,
                    "duration": f"{duration:.1f}s",
                }

            log.info(f"RCP Container Reset completed successfully in {duration:.1f}s")

        except Exception as e:
            log.exception("RCP container reset failed with exception")
            return {
                "step": "exception",
                "status": "failed",
                "error": str(e),
                "service_status": "unknown",
            }
        return {
            "step": "complete",
            "status": "success",
            "service_status": container_status,
            "duration": f"{duration:.1f}s",
        }

    async def _http_request(self, method: str, path: str, timeout: Optional[int] = None) -> tuple[bool, Any]:
        """Make HTTP request to Docker socket proxy.

        Args:
            method: HTTP method (GET, POST, etc.).
            path: API path (e.g., /containers/json).
            timeout: Request timeout in seconds.

        Returns:
            Tuple of (success, response_data or error_message).
        """
        url = f"{self.docker_proxy_url}{path}"
        timeout = timeout or self.COMMAND_TIMEOUT

        try:
            # Run synchronous urllib in thread pool to avoid blocking
            loop = asyncio.get_event_loop()
            response = await asyncio.wait_for(
                loop.run_in_executor(None, lambda: self._sync_http_request(method, url, timeout)),
                timeout=timeout,
            )
        except TimeoutError:
            error_msg = f"Request to {url} timed out after {timeout}s"
            log.exception(error_msg)
            return False, error_msg
        except Exception as e:
            error_msg = f"HTTP request failed: {e}"
            log.exception(error_msg)
            return False, error_msg
        return True, response

    def _sync_http_request(self, method: str, url: str, timeout: float) -> Any:
        """Synchronous HTTP request helper.

        Args:
            method: HTTP method.
            url: Full URL.
            timeout: Seconds each socket operation may take. It bounds the
                worker thread, which an awaiting caller's own timeout cannot
                stop.

        Returns:
            Parsed JSON response or None.

        Raises:
            URLError: Network connection failed.
            HTTPError: HTTP status error other than 304, which returns None.
        """
        req = Request(url, method=method)  # noqa: S310
        try:
            opened = urlopen(req, timeout=timeout)  # noqa: S310
        except HTTPError as e:
            # Docker's "already stopped" / "already started": the container is
            # already in the state asked for.
            if e.code == HTTP_NOT_MODIFIED:
                return None
            raise
        with opened as response:
            if response.status == 200 or response.status == 204:
                body = response.read()
                if body:
                    return json.loads(body.decode("utf-8"))
                return None
            raise HTTPError(
                url,
                response.status,
                f"HTTP {response.status}",
                response.headers,
                None,
            )

    def _list_path(self) -> str:
        """The container list, filtered to this container's name."""
        return f'/containers/json?all=1&filters={{"name":["{self.container_name}"]}}'

    def _state_from_list(self, response: Any) -> Optional[str]:
        """This container's state from the list, or None when it is not in it.

        Docker's name filter matches any name containing the given one, so the
        entry is picked by its exact name.
        """
        if not isinstance(response, list):
            return None
        for entry in response:
            if isinstance(entry, dict) and f"/{self.container_name}" in (entry.get("Names") or []):
                return _container_status(entry)
        return None

    async def _list_state(self) -> Optional[str]:
        """This container's state, or None when Docker has no container by its name."""
        success, response = await self._http_request("GET", self._list_path())
        if not success:
            return None
        return self._state_from_list(response)

    async def _stop_container(self) -> tuple[bool, str]:
        """Stop the container.

        Returns:
            Tuple of (success, error_message).
        """
        success, response = await self._http_request("POST", f"/containers/{self.container_name}/stop")

        if not success:
            return False, f"Failed to stop container: {response}"

        return True, ""

    async def _start_container(self) -> tuple[bool, str]:
        """Start the container.

        Returns:
            Tuple of (success, error_message).
        """
        success, response = await self._http_request("POST", f"/containers/{self.container_name}/start")

        if not success:
            return False, f"Failed to start container: {response}"

        return True, ""

    async def _check_container_status(self) -> str:
        """The container's status: 'running', 'exited', 'created', ... or 'unknown'."""
        return await self._list_state() or "unknown"

    async def _poll_container_status(self) -> str:
        """Poll container status until running or timeout.

        Returns:
            'running', 'exited', 'created', or 'unknown'.
        """
        for attempt in range(self.SERVICE_START_TIMEOUT):
            await asyncio.sleep(1)
            status = await self._check_container_status()

            if status == "running":
                log.debug("Container became running after %d second(s)", attempt + 1)
                return "running"
            log.debug("Container status: %s (attempt %d/%d)", status, attempt + 1, self.SERVICE_START_TIMEOUT)

        # Timeout - return last known status
        final_status = await self._check_container_status()
        log.warning("Container did not start within %ds. Final status: %s", self.SERVICE_START_TIMEOUT, final_status)
        return final_status

    async def reset_rcp_destructive(self) -> dict[str, Any]:
        """Not supported in Docker deployments — wsbrd -DD is a
        bare-metal operation."""
        raise NotImplementedError(
            "reset_rcp_destructive is only available on bare-metal " "deployments; use reset_rcp() for Docker."
        )

    def get_status(self) -> str:
        """Get current RCP container status (synchronous).

        Returns:
            'active' if running, 'inactive' if stopped/exited,
            'unavailable' if not found.
        """
        try:
            response = self._sync_http_request(
                "GET", f"{self.docker_proxy_url}{self._list_path()}", self.COMMAND_TIMEOUT
            )
        except Exception as e:  # noqa: BLE001
            log.debug("Failed to check container status: %s", e)
            return "unavailable"
        status = self._state_from_list(response)
        if status == "running":
            return "active"
        # A restart loop is a radio that dies on every start: down.
        if status in ["exited", "created", "paused", "dead", "restarting"]:
            return "inactive"
        return "unavailable"
