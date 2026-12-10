# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for OTA mock compliance with real device behavior.

Tests verify that MockNode and FirmwareUpdateNode OTA lifecycle matches
the observable CoAP property changes of the real node firmware
(state-reporting flow — fw*set is a gateway-owned goal the node never writes):
- Single download phase: progress 1->99 (never 100 until armed)
- Main-SoC download-then-commit: pct=100 + fwMainArm + fwMainSta=ARMED, hold until
  the gateway writes a matching fwMainCmt, then reboot into the new version
- Node offline during the commit reboot
- 5-second holdoff between transfers
- The coprocessor processed before the main SoC
"""

import asyncio
import sys
from pathlib import Path
from typing import Any
from unittest.mock import Mock, patch

import pytest

# Add gateway-server root to path so mesh package is importable
_project_root = str(Path(__file__).parent.parent.parent.parent)
if _project_root not in sys.path:
    sys.path.insert(0, _project_root)

import contextlib  # noqa: E402

from src.mesh.features_desc import NODE_SET
from src.simulation.mock.core.base_node import MockNode  # noqa: E402


def _make_node(device_id: str = "test-node") -> MockNode:
    """Create a MockNode with mocked RPC and alarm configs."""
    mock_rpc = Mock()
    mock_rpc.register_handler = Mock()
    mock_udp = Mock()
    mock_udp.register_handler = Mock()
    with patch.object(MockNode, "_load_default_alarm_configs"):
        return MockNode(device_id, mock_rpc, mock_udp)


@pytest.mark.unit
class TestSinglePhaseProgress:
    """Real device reports progress 1-99 during TFTP download, never 100."""

    @pytest.mark.asyncio
    async def test_progress_never_reaches_100(self) -> None:
        """Progress should peak at 99, matching real device's capped TFTP percentage."""
        node = _make_node()
        node.ota_download_duration = 0.05
        node.ota_reboot_duration = 0.05

        observed_progress = []
        original_set = node._set_progress

        def tracking_set(processor: Any, pct: Any) -> None:
            observed_progress.append(pct)
            original_set(processor, pct)

        node._set_progress = tracking_set  # type: ignore[method-assign, assignment]
        node._start_firmware_update("main", 2.0)
        assert node._ota_task is not None
        await node._ota_task

        assert max(observed_progress) == 99
        assert 100 not in observed_progress

    @pytest.mark.asyncio
    async def test_progress_starts_at_1(self) -> None:
        """First progress report should be 1, matching real device's initial fwMainPct."""
        node = _make_node()
        node.ota_download_duration = 0.05
        node.ota_reboot_duration = 0.05

        observed_progress = []
        original_set = node._set_progress

        def tracking_set(processor: Any, pct: Any) -> None:
            observed_progress.append(pct)
            original_set(processor, pct)

        node._set_progress = tracking_set  # type: ignore[method-assign, assignment]
        node._start_firmware_update("main", 2.0)
        assert node._ota_task is not None
        await node._ota_task

        assert observed_progress[0] >= 1

    @pytest.mark.asyncio
    async def test_no_installing_state(self) -> None:
        """OTA state should never be 'installing' -- only idle, downloading, rebooting."""
        node = _make_node()
        node.ota_download_duration = 0.05
        node.ota_reboot_duration = 0.05

        observed_states = []
        original_set = node._set_progress

        def tracking_set(processor: Any, pct: Any) -> None:
            observed_states.append(node._ota_state)
            original_set(processor, pct)

        node._set_progress = tracking_set  # type: ignore[method-assign, assignment]
        node._start_firmware_update("main", 2.0)
        assert node._ota_task is not None
        await node._ota_task

        assert "installing" not in observed_states
        assert "downloading" in observed_states

    @pytest.mark.asyncio
    async def test_main_download_arms_and_holds(self) -> None:
        """A main-SoC download completes into an ARMED hold — no reboot, no fw*set write.

        On real device: last TFTP block -> verify -> fwMainPct=100, fwMainArm=target,
        fwMainSta=ARMED. The node holds until the gateway writes fwMainCmt.
        """
        node = _make_node()
        node.fw_main_cur = 1.0  # Set known initial version
        node.ota_download_duration = 0.05
        node.ota_reboot_duration = 0.05

        node._start_firmware_update("main", 2.0)
        assert node._ota_task is not None
        await node._ota_task

        # Armed and holding: goal untouched, version unchanged, no reboot
        assert node.fw_main_set == 2.0
        assert node.fw_main_pct == 100
        assert node.fw_main_arm == 2.0
        assert node.fw_main_sta == 2  # ARMED
        assert node.fw_main_cur == 1.0
        assert node._online is True

    @pytest.mark.asyncio
    async def test_main_commit_applies_and_reboots(self) -> None:
        """A matching fwMainCmt releases the hold: reboot, new version, IDLE."""
        node = _make_node()
        node.fw_main_cur = 1.0
        node.ota_download_duration = 0.05
        node.ota_reboot_duration = 0.05

        node._start_firmware_update("main", 2.0)
        assert node._ota_task is not None
        await node._ota_task
        assert node.fw_main_sta == 2  # ARMED

        # Mismatched commit is refused (interlock)
        await node._process_desired_properties({NODE_SET: {"fwMainCmt": 3.0}})
        assert node._main_commit_task is None

        await node._process_desired_properties({NODE_SET: {"fwMainCmt": 2.0}})
        assert node._main_commit_task is not None
        await node._main_commit_task

        assert node.fw_main_cur == 2.0
        assert node.fw_main_arm == 0.0
        assert node.fw_main_pct == 0
        assert node.fw_main_sta == 0  # IDLE
        assert node.fw_main_set == 2.0  # goal met, never cleared by the node
        assert node._online is True


@pytest.mark.unit
class TestRebootUnreachability:
    """Real device is completely offline during the commit reboot."""

    @staticmethod
    async def _arm_and_commit(node: Any, target: float) -> None:
        """Run the download to ARMED, then release the commit."""
        node._start_firmware_update("main", target)
        assert node._ota_task is not None
        await node._ota_task
        assert node.fw_main_sta == 2  # ARMED
        await node._process_desired_properties({NODE_SET: {"fwMainCmt": target}})
        assert node._main_commit_task is not None

    @staticmethod
    async def _wait_for_offline(node: Any, deadline_s: float = 2.0) -> None:
        """Poll until the commit lifecycle takes the node offline.

        A fixed sleep flakes on a loaded event loop; polling against a
        generous deadline is deterministic while still failing fast.
        """
        waited = 0.0
        while node._online:
            assert waited < deadline_s, "commit lifecycle never took the node offline"
            await asyncio.sleep(0.01)
            waited += 0.01

    @pytest.mark.asyncio
    async def test_node_offline_during_reboot(self) -> None:
        """Node should report as offline during the commit reboot."""
        node = _make_node()
        node.ota_download_duration = 0.05
        node.ota_reboot_duration = 0.3

        await self._arm_and_commit(node, 2.0)
        await self._wait_for_offline(node)
        assert node.fw_main_sta == 3  # COMMITTING

        await node._main_commit_task
        assert node._online is True
        assert node.fw_main_cur == 2.0

    @pytest.mark.asyncio
    async def test_handle_get_raises_during_reboot(self) -> None:
        """CoAP get requests should fail while the node applies the commit."""
        node = _make_node()
        node.ota_download_duration = 0.001
        node.ota_reboot_duration = 0.5

        await self._arm_and_commit(node, 2.0)
        await self._wait_for_offline(node)

        with pytest.raises(ConnectionError):
            await node.handle_get(None, [])

        await node._main_commit_task

    @pytest.mark.asyncio
    async def test_handle_get_works_after_reboot(self) -> None:
        """CoAP get requests should work again after the commit reboot completes."""
        node = _make_node()
        node.ota_download_duration = 0.05
        node.ota_reboot_duration = 0.05

        await self._arm_and_commit(node, 2.0)
        await node._main_commit_task

        # Should not raise
        result = await node.handle_get(None, [])
        assert isinstance(result, dict)


@pytest.mark.unit
class TestTransferHoldoff:
    """Real device has 5-second cooldown between OTA transfers."""

    OTA_HOLDOFF_SECONDS = 5.0

    @pytest.mark.asyncio
    async def test_update_blocked_during_holdoff(self) -> None:
        """Starting a new update immediately after completion should be blocked."""
        node = _make_node()
        node.ota_download_duration = 0.05
        node.ota_reboot_duration = 0.05

        node._start_firmware_update("main", 2.0)
        assert node._ota_task is not None
        await node._ota_task

        assert node.fw_main_sta == 2  # ARMED, holding for commit
        assert node._ota_state == "idle"

        # Immediately try another (different-target) update — blocked by holdoff
        node._start_firmware_update("main", 3.0)
        assert node._ota_state == "idle"  # Still idle, not downloading
        assert node.fw_main_sta == 2  # still holding the armed 2.0, no new transfer
        assert node.fw_main_set == 3.0  # the goal is kept, for the re-check after the holdoff

    @pytest.mark.asyncio
    async def test_holdoff_after_failure(self) -> None:
        """Holdoff should also apply after failed transfers."""
        from src.simulation.mock.nodes.firmware import FirmwareUpdateNode

        mock_rpc = Mock()
        mock_rpc.register_handler = Mock()
        mock_udp = Mock()
        mock_udp.register_handler = Mock()

        with patch.object(FirmwareUpdateNode, "_load_default_alarm_configs"):
            node = FirmwareUpdateNode(
                device_id="test-fw",
                coap_rpc=mock_rpc,
                udp_rpc=mock_udp,
                update_duration_seconds=0.1,
                fail_at_percent=50,
            )

        node.fw_main_cur = 1.0  # Set known initial version
        node._start_firmware_update("main", 2.0)
        assert node._ota_task is not None
        await node._ota_task

        # Failed — version unchanged
        assert node.fw_main_cur == 1.0
        assert node._ota_state == "idle"

        # Immediately try again — should be blocked
        node._start_firmware_update("main", 2.0)
        assert node._ota_state == "idle"

    @pytest.mark.asyncio
    async def test_update_allowed_after_holdoff_expires(self) -> None:
        """Update should be allowed once holdoff period expires."""
        node = _make_node()
        node.ota_download_duration = 0.05
        node.ota_reboot_duration = 0.05

        node._start_firmware_update("main", 2.0)
        assert node._ota_task is not None
        await node._ota_task

        # Manually expire the holdoff for testing
        node._ota_cooldown_until = 0.0

        node._start_firmware_update("main", 3.0)
        assert node._ota_state == "downloading"


@pytest.mark.unit
class TestCoprocBeforeMainOrdering:
    """A real device processes the coprocessor update before the main SoC's, because
    a main-SoC reboot would abort an in-progress coprocessor DFU."""

    @pytest.mark.asyncio
    async def test_coproc_starts_when_both_requested(self) -> None:
        """When main and coproc updates arrive together, the coproc update starts first."""
        node = _make_node()
        node.fw_coproc_cur = 1.0  # Must be non-zero for coproc trigger guard
        node.ota_download_duration = 0.5
        node.ota_reboot_duration = 0.05

        # Send both updates in one desired-properties payload
        desired = {
            NODE_SET: {
                "fwMainSet": 2.0,
                "fwCoprocSet": 1.5,
            }
        }
        await node._process_desired_properties(desired)

        # coproc should have started, not main
        assert node._ota_processor == "coproc"
        assert node._ota_state == "downloading"
        assert node.fw_coproc_set == 1.5
        # main should be untouched (blocked because OTA already in progress)
        assert node.fw_main_set == 0.0

        # Cleanup
        assert node._ota_task is not None
        node._ota_task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await node._ota_task


@pytest.mark.unit
class TestCoprocLifecycle:
    """A coproc update is a coprocessor DFU — no reboot, node stays online."""

    @pytest.mark.asyncio
    async def test_coproc_stays_online_during_update(self) -> None:
        """Node must remain online throughout coproc DFU (no reboot)."""
        node = _make_node()
        node.fw_coproc_cur = 1.0
        node.ota_download_duration = 0.1
        node.ota_reboot_duration = 0.05

        online_during_update = []
        original_set = node._set_progress

        def tracking_set(processor: Any, pct: Any) -> None:
            online_during_update.append(node._online)
            original_set(processor, pct)

        node._set_progress = tracking_set  # type: ignore[method-assign, assignment]
        node._start_firmware_update("coproc", 2.0)
        assert node._ota_task is not None
        await node._ota_task

        assert all(online_during_update), "Node went offline during coproc DFU"
        assert node._online is True

    @pytest.mark.asyncio
    async def test_coproc_cur_updates_immediately(self) -> None:
        """fwCoprocCur should equal target right after lifecycle (no reboot delay)."""
        node = _make_node()
        node.fw_coproc_cur = 1.0
        node.ota_download_duration = 0.05
        node.ota_reboot_duration = 0.05

        node._start_firmware_update("coproc", 2.0)
        assert node._ota_task is not None
        await node._ota_task

        assert node.fw_coproc_cur == 2.0

    @pytest.mark.asyncio
    async def test_coproc_set_not_cleared_on_success(self) -> None:
        """fwCoprocSet should NOT be cleared after successful coproc DFU.

        Real firmware leaves set == cur on success (only clears on error).
        """
        node = _make_node()
        node.fw_coproc_cur = 1.0
        node.ota_download_duration = 0.05
        node.ota_reboot_duration = 0.05

        node._start_firmware_update("coproc", 2.0)
        assert node._ota_task is not None
        await node._ota_task

        # set should still hold the target value (not cleared to 0.0)
        assert node.fw_coproc_set == 2.0

    @pytest.mark.asyncio
    async def test_coproc_preserves_main_set_on_completion(self) -> None:
        """coproc completion MUST NOT clear fwMainSet; it belongs to the main SoC."""
        node = _make_node()
        node.fw_coproc_cur = 1.0
        node.fw_main_set = 1.5  # Pre-set main target
        node.ota_download_duration = 0.05
        node.ota_reboot_duration = 0.05

        node._start_firmware_update("coproc", 2.0)
        assert node._ota_task is not None
        await node._ota_task

        assert node.fw_main_set == 1.5, "coproc completion must not clear fwMainSet"

    @pytest.mark.asyncio
    async def test_coproc_no_uptime_reset(self) -> None:
        """coproc DFU should NOT reset uptime (no reboot)."""
        node = _make_node()
        node.fw_coproc_cur = 1.0
        node.ota_download_duration = 0.05
        node.ota_reboot_duration = 0.05

        start_time_before = node._start_time
        node._start_firmware_update("coproc", 2.0)
        assert node._ota_task is not None
        await node._ota_task

        assert node._start_time == start_time_before, "coproc DFU should not reset uptime"


@pytest.mark.unit
class TestHoldoffRecheck:
    """After holdoff expires, _check_pending_ota re-checks stored properties."""

    @pytest.mark.asyncio
    async def test_holdoff_recheck_starts_pending_update(self) -> None:
        """Setting fwCoprocSet during holdoff should trigger update after holdoff expires."""
        node = _make_node()
        node.fw_coproc_cur = 1.0
        node.ota_download_duration = 0.05
        node.ota_reboot_duration = 0.05
        node.OTA_HOLDOFF_SECONDS = 0.1  # Short holdoff for test

        # Complete an update to enter holdoff
        node._start_firmware_update("main", 2.0)
        assert node._ota_task is not None
        await node._ota_task

        # Set coproc target and attempt to start during holdoff — schedules re-check
        node.fw_coproc_set = 2.0
        node._start_firmware_update("coproc", 2.0)

        # Wait for holdoff + re-check callback
        await asyncio.sleep(0.4)

        # Should have started and completed coproc update via re-check
        if node._ota_task and not node._ota_task.done():
            await node._ota_task
        assert node.fw_coproc_cur == 2.0

    @pytest.mark.asyncio
    async def test_a_goal_written_in_the_holdoff_starts_after_it(self) -> None:
        """A goal that lands in the holdoff is not lost: the re-check finds it, as a real node's does."""
        node = _make_node()
        node.ota_download_duration = 0.05
        node.ota_reboot_duration = 0.05
        node.OTA_HOLDOFF_SECONDS = 0.1

        node._start_firmware_update("main", 2.0)
        assert node._ota_task is not None
        await node._ota_task

        await node._process_desired_properties({NODE_SET: {"fwMainSet": 3.0}})
        assert node._ota_state == "idle"  # the holdoff refused it for now

        await asyncio.sleep(0.4)
        if node._ota_task and not node._ota_task.done():
            await node._ota_task
        assert node.fw_main_arm == pytest.approx(3.0)

    @pytest.mark.asyncio
    async def test_holdoff_recheck_respects_coproc_before_main(self) -> None:
        """When both coproc and main are pending during holdoff, coproc should start first."""
        node = _make_node()
        node.fw_coproc_cur = 1.0
        node.ota_download_duration = 0.5  # Long enough to catch mid-OTA
        node.ota_reboot_duration = 0.05
        node.OTA_HOLDOFF_SECONDS = 0.1

        # Complete an update to enter holdoff
        node._start_firmware_update("main", 2.0)
        assert node._ota_task is not None
        await node._ota_task

        # Set both targets and attempt coproc during holdoff — schedules re-check
        node.fw_coproc_set = 3.0
        node.fw_main_set = 4.0
        node._start_firmware_update("coproc", 3.0)

        # Wait for re-check to fire (~0.2s) and start coproc
        await asyncio.sleep(0.3)

        # coproc should have started first (re-check prioritizes coproc before main)
        assert node._ota_processor == "coproc"
        assert node._ota_state == "downloading"

        # Cleanup
        if node._ota_task and not node._ota_task.done():
            node._ota_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await node._ota_task


@pytest.mark.unit
class TestCoprocTriggerGuard:
    """coproc DFU should be blocked when fwCoprocCur is 0.0 (device never reported)."""

    @pytest.mark.asyncio
    async def test_coproc_blocked_when_cur_is_zero(self) -> None:
        """coproc DFU must be rejected when fwCoprocCur=0.0."""
        node = _make_node()
        assert node.fw_coproc_cur == 0.0  # Default

        desired = {NODE_SET: {"fwCoprocSet": 2.0}}
        await node._process_desired_properties(desired)

        assert node._ota_state == "idle"
        assert node._ota_processor is None

    @pytest.mark.asyncio
    async def test_coproc_allowed_when_cur_is_nonzero(self) -> None:
        """coproc DFU should proceed when fwCoprocCur is non-zero."""
        node = _make_node()
        node.fw_coproc_cur = 1.0
        node.ota_download_duration = 0.05
        node.ota_reboot_duration = 0.05

        desired = {NODE_SET: {"fwCoprocSet": 2.0}}
        await node._process_desired_properties(desired)

        assert node._ota_state == "downloading"
        assert node._ota_processor == "coproc"

        # Cleanup
        if node._ota_task and not node._ota_task.done():
            node._ota_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await node._ota_task
