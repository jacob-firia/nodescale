# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Tests for rollout action endpoints (pause/resume/approve)."""

from typing import Any

import pytest
from fastapi.testclient import TestClient


class TestPauseRolloutAPI:
    """Tests for POST /api/v1/firmware/rollouts/{rollout_id}/pause."""

    @pytest.mark.asyncio
    async def test_pause_rollout_success(self, mock_app: Any) -> None:
        """Test pausing an active rollout."""
        mock_app.state.rollout_coordinator.pause_rollout.return_value = {
            "status": "success",
            "message": "Rollout paused",
        }

        client = TestClient(mock_app)
        response = client.post("/api/v1/firmware/rollouts/rollout-abc123/pause")

        assert response.status_code == 200
        data = response.json()["data"]
        assert data["status"] == "paused"

    @pytest.mark.asyncio
    async def test_pause_rollout_not_found(self, mock_app: Any) -> None:
        """Test 404 when pausing non-existent rollout."""
        mock_app.state.rollout_coordinator.pause_rollout.return_value = {
            "status": "error",
            "message": "Rollout not found",
        }

        client = TestClient(mock_app)
        response = client.post("/api/v1/firmware/rollouts/nonexistent/pause")

        assert response.status_code == 404

    @pytest.mark.asyncio
    async def test_pause_rollout_invalid_status(self, mock_app: Any) -> None:
        """Test 400 when pausing rollout with invalid status."""
        mock_app.state.rollout_coordinator.pause_rollout.return_value = {
            "status": "error",
            "message": "Cannot pause rollout with status completed",
        }

        client = TestClient(mock_app)
        response = client.post("/api/v1/firmware/rollouts/rollout-abc123/pause")

        assert response.status_code == 400


class TestResumeRolloutAPI:
    """Tests for POST /api/v1/firmware/rollouts/{rollout_id}/resume."""

    @pytest.mark.asyncio
    async def test_resume_rollout_success(self, mock_app: Any) -> None:
        """Test resuming a paused rollout."""
        mock_app.state.rollout_coordinator.resume_rollout.return_value = {
            "status": "success",
            "message": "Rollout resumed",
        }

        client = TestClient(mock_app)
        response = client.post("/api/v1/firmware/rollouts/rollout-abc123/resume")

        assert response.status_code == 200
        data = response.json()["data"]
        assert data["status"] == "resumed"

    @pytest.mark.asyncio
    async def test_resume_rollout_not_found(self, mock_app: Any) -> None:
        """Test 404 when resuming non-existent rollout."""
        mock_app.state.rollout_coordinator.resume_rollout.return_value = {
            "status": "error",
            "message": "Rollout not found",
        }

        client = TestClient(mock_app)
        response = client.post("/api/v1/firmware/rollouts/nonexistent/resume")

        assert response.status_code == 404

    @pytest.mark.asyncio
    async def test_resume_rollout_invalid_status(self, mock_app: Any) -> None:
        """Test 400 when resuming rollout with invalid status."""
        mock_app.state.rollout_coordinator.resume_rollout.return_value = {
            "status": "error",
            "message": "Cannot resume rollout with status active",
        }

        client = TestClient(mock_app)
        response = client.post("/api/v1/firmware/rollouts/rollout-abc123/resume")

        assert response.status_code == 400


class TestApproveNextStageAPI:
    """Tests for POST /api/v1/firmware/rollouts/{rollout_id}/approve-next-stage."""

    @pytest.mark.asyncio
    async def test_approve_next_stage_success(self, mock_app: Any) -> None:
        """Test approving the next stage."""
        mock_app.state.rollout_coordinator.approve_next_stage.return_value = {
            "status": "success",
            "message": "Advanced to stage 1",
        }

        client = TestClient(mock_app)
        response = client.post("/api/v1/firmware/rollouts/rollout-abc123/approve-next-stage")

        assert response.status_code == 200
        data = response.json()["data"]
        assert data["status"] == "approved"

    @pytest.mark.asyncio
    async def test_approve_next_stage_not_found(self, mock_app: Any) -> None:
        """Test 404 when approving non-existent rollout."""
        mock_app.state.rollout_coordinator.approve_next_stage.return_value = {
            "status": "error",
            "message": "Rollout not found",
        }

        client = TestClient(mock_app)
        response = client.post("/api/v1/firmware/rollouts/nonexistent/approve-next-stage")

        assert response.status_code == 404

    @pytest.mark.asyncio
    async def test_approve_next_stage_not_ready(self, mock_app: Any) -> None:
        """Test 400 when current stage not complete."""
        mock_app.state.rollout_coordinator.approve_next_stage.return_value = {
            "status": "error",
            "message": "Current stage is not complete",
        }

        client = TestClient(mock_app)
        response = client.post("/api/v1/firmware/rollouts/rollout-abc123/approve-next-stage")

        assert response.status_code == 400
        assert "not complete" in response.json()["detail"]

    @pytest.mark.asyncio
    async def test_approve_next_stage_already_at_last(self, mock_app: Any) -> None:
        """Test 400 when already at last stage."""
        mock_app.state.rollout_coordinator.approve_next_stage.return_value = {
            "status": "error",
            "message": "Already at last stage",
        }

        client = TestClient(mock_app)
        response = client.post("/api/v1/firmware/rollouts/rollout-abc123/approve-next-stage")

        assert response.status_code == 400
        assert "last stage" in response.json()["detail"]


class TestCancelRolloutAPI:
    """Tests for POST /api/v1/firmware/rollouts/{rollout_id}/cancel."""

    @pytest.mark.asyncio
    async def test_cancel_rollout_success(self, mock_app: Any) -> None:
        """Test cancelling an active rollout."""
        mock_app.state.rollout_coordinator.cancel_rollout.return_value = {
            "status": "success",
            "message": "Rollout cancelled",
        }

        client = TestClient(mock_app)
        response = client.post("/api/v1/firmware/rollouts/rollout-abc123/cancel")

        assert response.status_code == 200
        data = response.json()["data"]
        assert data["status"] == "cancelled"

    @pytest.mark.asyncio
    async def test_cancel_rollout_not_found(self, mock_app: Any) -> None:
        """Test 404 when cancelling non-existent rollout."""
        mock_app.state.rollout_coordinator.cancel_rollout.return_value = {
            "status": "error",
            "message": "Rollout not found",
        }

        client = TestClient(mock_app)
        response = client.post("/api/v1/firmware/rollouts/nonexistent/cancel")

        assert response.status_code == 404

    @pytest.mark.asyncio
    async def test_cancel_rollout_invalid_status(self, mock_app: Any) -> None:
        """Refusing to cancel a terminal rollout is 422, from whichever tier refused.

        The coordinator path and the command path share one mapping, so the
        status an operator sees does not depend on whether the rollout predates
        the last restart.
        """
        mock_app.state.rollout_coordinator.cancel_rollout.return_value = {
            "status": "error",
            "message": "Cannot cancel rollout with status failed",
        }

        client = TestClient(mock_app)
        response = client.post("/api/v1/firmware/rollouts/rollout-abc123/cancel")

        assert response.status_code == 422


class TestRetryFailedDevicesAPI:
    """Tests for POST /api/v1/firmware/rollouts/{rollout_id}/retry-failed."""

    @pytest.mark.asyncio
    async def test_retry_failed_devices_success(self, mock_app: Any) -> None:
        """Test retrying failed devices on a failed rollout."""
        mock_app.state.rollout_coordinator.retry_failed_devices.return_value = {
            "status": "success",
            "message": "Retried 3 processors",
            "retried_count": 3,
        }

        client = TestClient(mock_app)
        response = client.post("/api/v1/firmware/rollouts/rollout-abc123/retry-failed")

        assert response.status_code == 200
        data = response.json()["data"]
        assert data["status"] == "retried"

    @pytest.mark.asyncio
    async def test_retry_failed_devices_not_found(self, mock_app: Any) -> None:
        """Test 404 when retrying non-existent rollout."""
        mock_app.state.rollout_coordinator.retry_failed_devices.return_value = {
            "status": "error",
            "message": "Rollout not found",
        }

        client = TestClient(mock_app)
        response = client.post("/api/v1/firmware/rollouts/nonexistent/retry-failed")

        assert response.status_code == 404


class TestRollbackAPI:
    """Tests for POST /api/v1/firmware/rollouts/{rollout_id}/rollback.

    Note: this endpoint returns ApiResponse[dict[str, Any]] (not RolloutActionResponse),
    so the response shape is the raw payload from create_rollback rather than a
    {status: 'rolled-back'} envelope.
    """

    @pytest.mark.asyncio
    async def test_rollback_success(self, mock_app: Any) -> None:
        """Test rollback returns node IDs and original firmware targets."""
        mock_app.state.rollout_coordinator.create_rollback.return_value = {
            "status": "success",
            "message": "Rollback needed for 2 devices",
            "rollback_node_ids": ["wp1", "wp2"],
            "original_firmware_targets": {"main": "1.4"},
        }

        client = TestClient(mock_app)
        response = client.post("/api/v1/firmware/rollouts/rollout-abc123/rollback")

        assert response.status_code == 200
        data = response.json()["data"]
        assert data["rollbackNodeIds"] == ["wp1", "wp2"]
        assert data["originalFirmwareTargets"] == {"main": "1.4"}

    @pytest.mark.asyncio
    async def test_rollback_not_found(self, mock_app: Any) -> None:
        """Test 404 when rolling back a non-existent rollout."""
        mock_app.state.rollout_coordinator.create_rollback.return_value = {
            "status": "error",
            "message": "Rollout not found",
        }

        client = TestClient(mock_app)
        response = client.post("/api/v1/firmware/rollouts/nonexistent/rollback")

        assert response.status_code == 404

    @pytest.mark.asyncio
    async def test_rollback_no_completed_devices(self, mock_app: Any) -> None:
        """Test 400 when no devices completed (nothing to roll back)."""
        mock_app.state.rollout_coordinator.create_rollback.return_value = {
            "status": "error",
            "message": "No completed devices to rollback",
        }

        client = TestClient(mock_app)
        response = client.post("/api/v1/firmware/rollouts/rollout-abc123/rollback")

        assert response.status_code == 400
        assert "No completed devices" in response.json()["detail"]
