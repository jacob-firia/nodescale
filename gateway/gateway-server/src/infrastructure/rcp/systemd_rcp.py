# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Systemd RCP manager.

Used when the gateway runs on bare metal (Pi or similar) and
``wisun-borderrouter.service`` is a systemd unit. Drives ``systemctl``
and ``wsbrd`` via subprocess.

Implements RCPManagerPort (defined in src/core/gateway/ports.py).
"""

from __future__ import annotations

import asyncio
import logging
import subprocess
import time
from typing import Any

log = logging.getLogger(__name__)


class RCPManager:
    """Manages RCP reset operations via systemd."""

    SERVICE_NAME = "wisun-borderrouter.service"
    WSBRD_CMD = "wsbrd"
    COMMAND_TIMEOUT = 10  # Timeout for subprocess commands in seconds
    SERVICE_START_TIMEOUT = 10  # Max wait time for service to become active

    def __init__(self) -> None:
        """Initialize RCP manager with systemd service control."""
        self.service_name = self.SERVICE_NAME
        self.wsbrd_cmd = self.WSBRD_CMD

        # Lock to prevent concurrent reset operations
        self._reset_lock = asyncio.Lock()

        log.info("RCP Manager initialized for service: %s", self.service_name)

    async def reset_rcp(self) -> dict[str, Any]:
        """Reset RCP configuration by clearing wisun-borderrouter state.

        Sequence:
        1. Stop wisun-borderrouter.service
        2. Execute wsbrd -DD to clear network state
        3. Start wisun-borderrouter.service
        4. Poll until service is active (up to 10 seconds)

        Returns:
            Dict with status information:
            - step: Current/completed step
            - status: 'success' or 'failed'
            - error: Error message (if failed)
            - service_status: Final service status
            - duration: Time taken
        """
        # Check if reset is already in progress
        if self._reset_lock.locked():
            log.warning("RCP reset already in progress - rejecting concurrent request")
            return {
                "step": "rejected",
                "status": "failed",
                "error": "RCP reset already in progress. Please wait for current operation to complete.",
                "service_status": "unknown",
            }

        # Acquire lock to prevent concurrent resets
        async with self._reset_lock:
            return await self._execute_reset()

    def _check_sudo_permission(self, stderr: str) -> bool:
        """Check if error is due to sudo permissions/password.

        Args:
            stderr: Command stderr output.

        Returns:
            True if error is sudo-related, False otherwise.
        """
        sudo_error_patterns = [
            "password is required",
            "no tty present",
            "not allowed to execute",
            "not permitted",
            "incorrect password attempts",
        ]
        stderr_lower = stderr.lower()
        return any(pattern in stderr_lower for pattern in sudo_error_patterns)

    def _build_step_error(self, stderr: str, step: str, action_desc: str, service_status: str) -> dict[str, Any]:
        """Build error response for a failed subprocess step.

        Args:
            stderr: Raw stderr from the subprocess.
            step: Step name for the response.
            action_desc: Human-readable description (e.g. "stop service").
            service_status: Service status to report.

        Returns:
            Error response dict.
        """
        error_msg = stderr.strip()
        error_type = "sudo_permission" if self._check_sudo_permission(error_msg) else "command_failed"

        if error_type == "sudo_permission":
            error_msg = (
                "Sudo permissions not configured. "
                "The gateway needs passwordless sudo access to manage the WiSUN Border Router service."
            )
        else:
            error_msg = f"Failed to {action_desc}: {error_msg}"

        return {
            "step": step,
            "status": "failed",
            "error": error_msg,
            "error_type": error_type,
            "service_status": service_status,
        }

    async def _execute_reset(self) -> dict[str, Any]:
        """Execute RCP reset commands.

        Returns:
            Dict with step, status, error, and service_status.
        """
        start_time = time.time()

        try:
            # Step 1: Stop service
            log.info("RCP Reset Step 1: Stopping %s", self.service_name)
            result = subprocess.run(  # noqa: S603
                ["sudo", "systemctl", "stop", self.service_name],  # noqa: S607
                capture_output=True,
                text=True,
                timeout=self.COMMAND_TIMEOUT,
            )

            if result.returncode != 0:
                return self._build_step_error(result.stderr, "stop_service", "stop service", "unknown")

            # Step 2: Clear network state
            log.info("RCP Reset Step 2: Clearing network state with %s -DD", self.wsbrd_cmd)
            result = subprocess.run(  # noqa: S603
                ["sudo", self.wsbrd_cmd, "-DD"],  # noqa: S607
                capture_output=True,
                text=True,
                timeout=self.COMMAND_TIMEOUT,
            )

            if result.returncode != 0:
                return self._build_step_error(result.stderr, "clear_state", "clear state", "stopped")

            # Step 3: Start service
            log.info("RCP Reset Step 3: Starting %s", self.service_name)
            result = subprocess.run(  # noqa: S603
                ["sudo", "systemctl", "start", self.service_name],  # noqa: S607
                capture_output=True,
                text=True,
                timeout=self.COMMAND_TIMEOUT,
            )

            if result.returncode != 0:
                return self._build_step_error(result.stderr, "start_service", "start service", "failed")

            # Step 4: Poll for service to become active
            log.info("RCP Reset Step 4: Polling for service to become active")
            service_status = await self._poll_service_status()
            duration = time.time() - start_time

            if service_status != "active":
                return {
                    "step": "verify",
                    "status": "failed",
                    "error": f"Service failed to start properly. Status: {service_status}",
                    "service_status": service_status,
                    "duration": f"{duration:.1f}s",
                }

            log.info(f"RCP Reset completed successfully in {duration:.1f}s")

        except subprocess.TimeoutExpired:
            return {
                "step": "timeout",
                "status": "failed",
                "error": f"Command timed out after {self.COMMAND_TIMEOUT} seconds",
                "service_status": "unknown",
            }
        except Exception as e:
            log.exception("RCP reset failed with exception")
            return {
                "step": "exception",
                "status": "failed",
                "error": str(e),
                "service_status": "unknown",
            }
        return {
            "step": "complete",
            "status": "success",
            "service_status": service_status,
            "duration": f"{duration:.1f}s",
        }

    async def _poll_service_status(self) -> str:
        """Poll service status until active or timeout.

        Polls up to SERVICE_START_TIMEOUT seconds, checking every
        second.

        Returns:
            'active', 'inactive', 'failed', or 'unavailable'.
        """
        for attempt in range(self.SERVICE_START_TIMEOUT):
            await asyncio.sleep(1)
            service_status = self._check_service_status()

            if service_status == "active":
                log.debug("Service became active after %d second(s)", attempt + 1)
                return "active"
            if service_status == "failed":
                log.warning("Service entered failed state after %d second(s)", attempt + 1)
                return "failed"
            log.debug("Service status: %s (attempt %d/%d)", service_status, attempt + 1, self.SERVICE_START_TIMEOUT)

        # Timeout - return last known status
        final_status = self._check_service_status()
        log.warning(
            "Service did not become active within %ds. Final status: %s", self.SERVICE_START_TIMEOUT, final_status
        )
        return final_status

    def _check_service_status(self) -> str:
        """Check systemd service status.

        Returns:
            'active', 'inactive', 'failed', or 'unavailable'.
        """
        try:
            result = subprocess.run(  # noqa: S603
                [  # noqa: S607
                    "systemctl",
                    "show",
                    self.service_name,
                    "--no-pager",
                    "--property=ActiveState,SubState",
                ],
                capture_output=True,
                text=True,
                timeout=5,
            )

            info = {}
            for line in result.stdout.splitlines():
                key, _, value = line.partition("=")
                info[key] = value

            active_state = info.get("ActiveState", "").lower()

            if active_state == "active":
                return "active"
            if active_state == "inactive":
                return "inactive"
            if active_state == "failed":
                return "failed"
        except Exception:  # noqa: BLE001
            return "unavailable"
        return "inactive"

    async def reset_rcp_destructive(self) -> dict[str, Any]:
        """Destructive bare-metal reset — delegates to existing
        reset_rcp() which runs wsbrd -DD."""
        return await self.reset_rcp()

    def get_status(self) -> str:
        """Get current RCP service status.

        Returns:
            'active', 'inactive', 'failed', or 'unavailable'.
        """
        return self._check_service_status()
