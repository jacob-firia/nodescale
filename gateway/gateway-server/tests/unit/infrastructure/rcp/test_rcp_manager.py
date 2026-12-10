# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for RCP Manager business logic.

Tests the RCP reset functionality including:
- Successful reset sequence (STOP → CLEAR → START → VERIFY)
- Concurrent request rejection
- Error handling at each step
- Timeout handling
- Service status polling
"""

import asyncio
import importlib.util
import subprocess
import sys
from pathlib import Path
from typing import Any
from unittest.mock import Mock, patch

import pytest

# Import directly from systemd_rcp.py to avoid circular import via __init__.py.
# src/infrastructure/rcp/ holds systemd_rcp.py, docker_rcp.py and factory.py. This test only exercises RCPManager
# (the bare-metal/systemd implementation), so loading just that file is sufficient.
rcp_module_path = (
    Path(__file__).parent.parent.parent.parent.parent / "src" / "infrastructure" / "rcp" / "systemd_rcp.py"
)
spec = importlib.util.spec_from_file_location("rcp_module_for_tests", rcp_module_path)
assert spec is not None
assert spec.loader is not None
rcp_module = importlib.util.module_from_spec(spec)
sys.modules["rcp_module_for_tests"] = rcp_module
spec.loader.exec_module(rcp_module)

RCPManager = rcp_module.RCPManager


@pytest.fixture
def rcp_manager() -> Any:
    """Create RCPManager instance."""
    return RCPManager()


class TestRCPResetSuccess:
    """Tests for successful RCP reset sequence."""

    @pytest.mark.asyncio
    async def test_reset_rcp_complete_success(self, rcp_manager: Any) -> None:
        """Test successful reset completes all steps."""
        # Mock all subprocess calls
        mock_stop = Mock(returncode=0, stderr="")
        mock_clear = Mock(returncode=0, stderr="")
        mock_start = Mock(returncode=0, stderr="")
        mock_status = Mock(stdout="ActiveState=active\nSubState=running\n")

        with patch(
            "subprocess.run",
            side_effect=[mock_stop, mock_clear, mock_start, mock_status],
        ):
            result = await rcp_manager.reset_rcp()

        assert result["status"] == "success"
        assert result["step"] == "complete"
        assert result["service_status"] == "active"
        assert "duration" in result
        assert "s" in result["duration"]  # Check duration has seconds unit
        assert "files_cleared" not in result  # Should not include files_cleared

    @pytest.mark.asyncio
    async def test_reset_rcp_calls_correct_sequence(self, rcp_manager: Any) -> None:
        """Test that reset calls systemctl and wsbrd in correct order."""
        mock_result = Mock(returncode=0, stderr="", stdout="ActiveState=active\n")

        with patch("subprocess.run", return_value=mock_result) as mock_run:
            await rcp_manager.reset_rcp()

        # Verify calls: stop, clear, start, then N status checks
        assert mock_run.call_count >= 4  # At least 4 (3 commands + 1 status check)

        # Check first 3 calls
        calls = mock_run.call_args_list

        # Call 1: Stop service
        assert calls[0][0][0] == ["sudo", "systemctl", "stop", rcp_manager.service_name]

        # Call 2: Clear state
        assert calls[1][0][0] == ["sudo", rcp_manager.wsbrd_cmd, "-DD"]

        # Call 3: Start service
        assert calls[2][0][0] == [
            "sudo",
            "systemctl",
            "start",
            rcp_manager.service_name,
        ]

        # Subsequent calls: Status checks (during polling)
        for call in calls[3:]:
            assert call[0][0][0] == "systemctl"
            assert call[0][0][1] == "show"

    @pytest.mark.asyncio
    async def test_reset_rcp_polls_service_status(self, rcp_manager: Any) -> None:
        """Test that reset polls service status instead of fixed sleep."""
        mock_success = Mock(returncode=0, stderr="")
        mock_status = Mock(stdout="ActiveState=active\nSubState=running\n")

        with (
            patch(
                "subprocess.run",
                side_effect=[mock_success, mock_success, mock_success, mock_status],
            ),
            patch.object(
                rcp_manager,
                "_poll_service_status",
                wraps=rcp_manager._poll_service_status,
            ) as mock_poll,
        ):
            await rcp_manager.reset_rcp()

            # Should have called polling method
            mock_poll.assert_called_once()


class TestRCPResetFailures:
    """Tests for RCP reset failure scenarios."""

    @pytest.mark.asyncio
    async def test_reset_rcp_stop_service_fails(self, rcp_manager: Any) -> None:
        """Test reset fails gracefully when stop service fails."""
        mock_stop = Mock(returncode=1, stderr="Failed to stop service")

        with patch("subprocess.run", return_value=mock_stop):
            result = await rcp_manager.reset_rcp()

        assert result["status"] == "failed"
        assert result["step"] == "stop_service"
        assert "Failed to stop service" in result["error"]
        assert result["service_status"] == "unknown"

    @pytest.mark.asyncio
    async def test_reset_rcp_clear_state_fails(self, rcp_manager: Any) -> None:
        """Test reset fails gracefully when clear state fails."""
        mock_stop = Mock(returncode=0, stderr="")
        mock_clear = Mock(returncode=1, stderr="Failed to clear state")

        with patch("subprocess.run", side_effect=[mock_stop, mock_clear]):
            result = await rcp_manager.reset_rcp()

        assert result["status"] == "failed"
        assert result["step"] == "clear_state"
        assert "Failed to clear state" in result["error"]
        assert result["service_status"] == "stopped"

    @pytest.mark.asyncio
    async def test_reset_rcp_start_service_fails(self, rcp_manager: Any) -> None:
        """Test reset fails gracefully when start service fails."""
        mock_stop = Mock(returncode=0, stderr="")
        mock_clear = Mock(returncode=0, stderr="")
        mock_start = Mock(returncode=1, stderr="Failed to start service")

        with patch("subprocess.run", side_effect=[mock_stop, mock_clear, mock_start]):
            result = await rcp_manager.reset_rcp()

        assert result["status"] == "failed"
        assert result["step"] == "start_service"
        assert "Failed to start service" in result["error"]
        assert result["service_status"] == "failed"

    @pytest.mark.asyncio
    async def test_reset_rcp_verify_fails_service_inactive(self, rcp_manager: Any) -> None:
        """Test reset fails when service doesn't become active."""
        mock_success = Mock(returncode=0, stderr="")
        mock_status = Mock(stdout="ActiveState=inactive\nSubState=dead\n")

        # Need: 3 commands (stop, clear, start) + 10 polling checks + 1 final check = 14 total
        mocks = [mock_success, mock_success, mock_success] + [mock_status] * 11

        with patch("subprocess.run", side_effect=mocks):
            result = await rcp_manager.reset_rcp()

        assert result["status"] == "failed"
        assert result["step"] == "verify"
        assert "Service failed to start properly" in result["error"]
        assert result["service_status"] == "inactive"

    @pytest.mark.asyncio
    async def test_reset_rcp_verify_fails_service_failed(self, rcp_manager: Any) -> None:
        """Test reset fails when service enters failed state."""
        mock_success = Mock(returncode=0, stderr="")
        mock_status = Mock(stdout="ActiveState=failed\nSubState=failed\n")

        with patch(
            "subprocess.run",
            side_effect=[mock_success, mock_success, mock_success, mock_status],
        ):
            result = await rcp_manager.reset_rcp()

        assert result["status"] == "failed"
        assert result["step"] == "verify"
        assert result["service_status"] == "failed"


class TestRCPResetTimeout:
    """Tests for timeout handling."""

    @pytest.mark.asyncio
    async def test_reset_rcp_stop_timeout(self, rcp_manager: Any) -> None:
        """Test reset handles timeout during stop command."""
        with patch("subprocess.run", side_effect=subprocess.TimeoutExpired("systemctl", 10)):
            result = await rcp_manager.reset_rcp()

        assert result["status"] == "failed"
        assert result["step"] == "timeout"
        assert "timed out" in result["error"].lower()
        assert result["service_status"] == "unknown"

    @pytest.mark.asyncio
    async def test_reset_rcp_clear_timeout(self, rcp_manager: Any) -> None:
        """Test reset handles timeout during clear command."""
        mock_stop = Mock(returncode=0, stderr="")

        with patch(
            "subprocess.run",
            side_effect=[mock_stop, subprocess.TimeoutExpired("wsbrd", 10)],
        ):
            result = await rcp_manager.reset_rcp()

        assert result["status"] == "failed"
        assert result["step"] == "timeout"
        assert result["service_status"] == "unknown"


class TestRCPResetConcurrency:
    """Tests for concurrent reset protection."""

    @pytest.mark.asyncio
    async def test_reset_rcp_rejects_concurrent_requests(self, rcp_manager: Any) -> Any:
        """Test that concurrent reset requests are rejected."""
        import time

        mock_result = Mock(returncode=0, stderr="", stdout="ActiveState=active\n")

        # Track call count for subprocess.run to add delay on first call
        call_count = {"count": 0}

        def slow_subprocess_run(*args: Any, **kwargs: Any) -> Any:
            """Add blocking delay to first subprocess call."""
            call_count["count"] += 1
            if call_count["count"] == 1:
                # First call (from first reset) - block for a bit
                time.sleep(0.2)
            return mock_result

        with patch("subprocess.run", side_effect=slow_subprocess_run):
            # Start first reset (will block in subprocess.run)
            task1 = asyncio.create_task(rcp_manager.reset_rcp())

            # Wait a bit to ensure first reset has acquired lock and is running
            await asyncio.sleep(0.05)

            # Try second reset while first is running
            result2 = await rcp_manager.reset_rcp()

            # Second should be rejected
            assert result2["status"] == "failed"
            assert result2["step"] == "rejected"
            assert "already in progress" in result2["error"].lower()
            assert result2["service_status"] == "unknown"

            # Wait for first reset to complete
            result1 = await task1
            assert result1["status"] == "success"


class TestRCPResetExceptions:
    """Tests for exception handling."""

    @pytest.mark.asyncio
    async def test_reset_rcp_handles_generic_exception(self, rcp_manager: Any) -> None:
        """Test reset handles unexpected exceptions gracefully."""
        with patch("subprocess.run", side_effect=Exception("Unexpected error")):
            result = await rcp_manager.reset_rcp()

        assert result["status"] == "failed"
        assert result["step"] == "exception"
        assert "Unexpected error" in result["error"]
        assert result["service_status"] == "unknown"


class TestServicePolling:
    """Tests for service status polling mechanism."""

    @pytest.mark.asyncio
    async def test_poll_service_status_returns_active_immediately(self, rcp_manager: Any) -> None:
        """Test polling returns immediately when service is active."""
        mock_status = Mock(stdout="ActiveState=active\nSubState=running\n")

        with patch("subprocess.run", return_value=mock_status):
            status = await rcp_manager._poll_service_status()

        assert status == "active"

    @pytest.mark.asyncio
    async def test_poll_service_status_returns_failed_immediately(self, rcp_manager: Any) -> None:
        """Test polling returns immediately when service fails."""
        mock_status = Mock(stdout="ActiveState=failed\nSubState=failed\n")

        with patch("subprocess.run", return_value=mock_status):
            status = await rcp_manager._poll_service_status()

        assert status == "failed"

    @pytest.mark.asyncio
    async def test_poll_service_status_waits_for_activation(self, rcp_manager: Any) -> None:
        """Test polling waits for service to become active."""
        # First 2 checks: activating, then active
        mock_activating = Mock(stdout="ActiveState=activating\nSubState=start\n")
        mock_active = Mock(stdout="ActiveState=active\nSubState=running\n")

        with patch("subprocess.run", side_effect=[mock_activating, mock_active]):
            status = await rcp_manager._poll_service_status()

        assert status == "active"

    @pytest.mark.asyncio
    async def test_poll_service_status_times_out(self, rcp_manager: Any) -> None:
        """Test polling times out after SERVICE_START_TIMEOUT."""
        mock_inactive = Mock(stdout="ActiveState=inactive\nSubState=dead\n")

        # Override timeout to 2 seconds for faster test
        original_timeout = rcp_manager.SERVICE_START_TIMEOUT
        rcp_manager.SERVICE_START_TIMEOUT = 2

        try:
            with patch("subprocess.run", return_value=mock_inactive):
                status = await rcp_manager._poll_service_status()

            assert status == "inactive"
        finally:
            rcp_manager.SERVICE_START_TIMEOUT = original_timeout


class TestServiceStatusChecking:
    """Tests for _check_service_status method."""

    def test_check_service_status_active(self, rcp_manager: Any) -> None:
        """Test parsing active service status."""
        mock_result = Mock(stdout="ActiveState=active\nSubState=running\n")

        with patch("subprocess.run", return_value=mock_result):
            status = rcp_manager._check_service_status()

        assert status == "active"

    def test_check_service_status_inactive(self, rcp_manager: Any) -> None:
        """Test parsing inactive service status."""
        mock_result = Mock(stdout="ActiveState=inactive\nSubState=dead\n")

        with patch("subprocess.run", return_value=mock_result):
            status = rcp_manager._check_service_status()

        assert status == "inactive"

    def test_check_service_status_failed(self, rcp_manager: Any) -> None:
        """Test parsing failed service status."""
        mock_result = Mock(stdout="ActiveState=failed\nSubState=failed\n")

        with patch("subprocess.run", return_value=mock_result):
            status = rcp_manager._check_service_status()

        assert status == "failed"

    def test_check_service_status_exception(self, rcp_manager: Any) -> None:
        """Test service status check handles exceptions."""
        with patch("subprocess.run", side_effect=Exception("Command failed")):
            status = rcp_manager._check_service_status()

        assert status == "unavailable"


class TestServiceConfiguration:
    """Tests for service configuration."""

    def test_manager_uses_correct_service_name(self) -> None:
        """Test manager uses wisun-borderrouter.service."""
        manager = RCPManager()
        assert manager.service_name == "wisun-borderrouter.service"
        assert manager.wsbrd_cmd == "wsbrd"

    def test_manager_has_correct_timeouts(self) -> None:
        """Test manager has sensible timeout values."""
        manager = RCPManager()
        assert manager.COMMAND_TIMEOUT == 10
        assert manager.SERVICE_START_TIMEOUT == 10
