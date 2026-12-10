# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""FirmwareUpdateNode - Node for testing OTA firmware updates.

Extends MockNode with configurable update behavior and failure injection.
"""

from __future__ import annotations

import asyncio
import logging
from typing import TYPE_CHECKING, Any

from src.simulation.mock.core.base_node import MockNode, _get_loop_time

if TYPE_CHECKING:
    from src.mesh.coap_rpc import CoAPRPC
    from src.mesh.udp6_rpc import UDP6RPC

log = logging.getLogger(__name__)


class FirmwareUpdateNode(MockNode):
    """Mock node configured for firmware update testing.

    Extends MockNode with:
    - Configurable initial firmware versions
    - Configurable update duration
    - Optional failure injection at specified progress

    Use this node to test:
    - OTA update initiation and progress tracking
    - Update completion and version changes
    - Update failure scenarios
    """

    def __init__(
        self,
        device_id: str,
        coap_rpc: CoAPRPC | None = None,
        udp_rpc: UDP6RPC | None = None,
        initial_main_version: float = 0.2,
        initial_coproc_version: float = 0.0,
        update_duration_seconds: float = 10.0,
        fail_at_percent: int | None = None,
    ):
        """Initialize FirmwareUpdateNode.

        Args:
            device_id: Unique identifier for this node
            coap_rpc: CoAP RPC instance (optional)
            udp_rpc: UDP RPC instance (optional)
            initial_main_version: Starting main-processor version (default 0.2)
            initial_coproc_version: Starting coprocessor version (default 0.0)
            update_duration_seconds: Total update duration (default 10.0)
            fail_at_percent: Progress % at which to fail (None = no failure)
        """
        super().__init__(device_id, coap_rpc, udp_rpc)

        # Override initial firmware versions
        self.fw_main_cur = initial_main_version
        self.fw_coproc_cur = initial_coproc_version

        # Configure update timing
        self.ota_download_duration = update_duration_seconds * 0.85
        self.ota_reboot_duration = update_duration_seconds * 0.15

        # Failure injection
        self.fail_at_percent = fail_at_percent

        log.info(
            f"[{self.device_id}] FirmwareUpdateNode: main={initial_main_version}, "
            f"coproc={initial_coproc_version}, duration={update_duration_seconds}s, "
            f"fail_at={fail_at_percent}%"
        )

    @property
    def node_type(self) -> str:
        """Return the node type identifier."""
        return "firmware_update"

    async def _run_ota_lifecycle(self, target_version: float) -> None:
        """Run OTA lifecycle with failure injection support.

        Without failure injection, defers to the base lifecycle (main-processor
        download-then-commit hold; coprocessor DFU and reboot). With
        fail_at_percent set, aborts the download at that progress and reports
        FW_OTA_ERROR the way real firmware does — fw*set is never touched.
        """
        if self.fail_at_percent is None:
            await super()._run_ota_lifecycle(target_version)
            return

        processor = self._ota_processor

        try:
            self._ota_state = "downloading"
            download_steps = 20
            step_delay = self.ota_download_duration / download_steps

            for i in range(download_steps):
                await asyncio.sleep(step_delay)
                progress = max(1, min(99, int((i + 1) / download_steps * 99)))
                self._set_progress(processor, progress)

                if progress >= self.fail_at_percent:
                    self._handle_ota_failure(processor, progress, target_version)
                    return

            # fail_at_percent >= 100 never triggers; finish like the base flow.
            await super()._run_ota_lifecycle(target_version)

        except asyncio.CancelledError:
            log.warning(f"[{self.device_id}] OTA update cancelled")
            self._ota_state = "idle"
            self._ota_processor = None
            self._online = True
            self._ota_cooldown_until = _get_loop_time() + self.OTA_HOLDOFF_SECONDS
            if processor == "main":
                self.fw_main_pct = 0
                self.fw_main_sta = 0
            else:
                self.fw_coproc_pct = 0
                self.fw_coproc_sta = 0
            raise

    def _handle_ota_failure(self, processor: str | None, progress: int, target_version: float) -> None:
        """Report a terminal OTA failure the way state-reporting firmware does:
        fw*sta=ERROR with a transport reason code; the fw*set goal is untouched."""
        log.warning(
            f"[{self.device_id}] OTA {processor} FAILED at {progress}% "
            f"(fail_at={self.fail_at_percent}). Version {target_version} NOT installed."
        )

        self._ota_state = "idle"
        self._ota_processor = None

        if processor == "main":
            self.fw_main_pct = 0
            self.fw_main_sta = 4  # ERROR
            self.fw_main_err = 4  # FW_OTA_ERR_TFTP
        else:
            self.fw_coproc_pct = 0
            self.fw_coproc_sta = 4  # ERROR
            self.fw_coproc_err = 4  # FW_OTA_ERR_TFTP

        self._ota_cooldown_until = _get_loop_time() + self.OTA_HOLDOFF_SECONDS

    def get_state(self) -> Any:
        """Get current node state with firmware info."""
        state = super().get_state()
        state.extra = {
            "ota_state": self._ota_state,
            "fail_at_percent": self.fail_at_percent,
        }
        return state
