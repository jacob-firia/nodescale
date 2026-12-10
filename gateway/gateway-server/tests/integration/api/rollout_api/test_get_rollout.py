# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Tests for GET /api/v1/firmware/rollouts/{rollout_id} endpoints."""

from datetime import UTC, datetime
from typing import Any
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient


class TestGetRolloutStatusAPI:
    """Tests for GET /api/v1/firmware/rollouts/{rollout_id}."""

    @pytest.mark.asyncio
    async def test_get_rollout_status_not_found(self, mock_app: Any) -> None:
        """Test 404 for non-existent rollout."""
        mock_app.state.rollout_coordinator.get_rollout_status.return_value = None

        client = TestClient(mock_app)
        response = client.get("/api/v1/firmware/rollouts/nonexistent")

        assert response.status_code == 404
        assert response.json()["type"] == "urn:problem-type:rollout-not-found"


class TestGetRolloutDevicesAPI:
    """Tests for GET /api/v1/firmware/rollouts/{rollout_id}/devices."""

    @pytest.mark.asyncio
    async def test_get_rollout_devices_not_found(self, mock_app: Any) -> None:
        """Test 404 for non-existent rollout."""
        mock_app.state.rollout_coordinator.get_rollout_status.return_value = None

        client = TestClient(mock_app)
        response = client.get("/api/v1/firmware/rollouts/nonexistent/devices")

        assert response.status_code == 404


class TestListRolloutsAPI:
    """Tests for GET /api/v1/firmware/rollouts (the list endpoint).

    Guards the wire format used by the rollouts list page card. Each item must
    expose `overallProgress` so the bar can render smooth firmware-download
    progress instead of binary devicesCompleted/totalDevices ratios.
    """

    @pytest.mark.asyncio
    async def test_list_rollouts_includes_overall_progress(self, mock_app: Any) -> None:
        """Each summary item exposes camelCase overallProgress in 0-100."""
        mock_app.state.rollout_coordinator.list_rollouts = AsyncMock(
            return_value=[
                {
                    "rollout_id": "rollout-abc",
                    "status": "active",
                    "total_devices": 1,
                    "devices_completed": 0,
                    "devices_failed": 0,
                    "current_stage": 0,
                    "total_stages": 1,
                    "overall_progress": 42,
                    "firmware_targets": {"main": "2.0"},
                    "created_at": datetime(2026, 5, 6, 20, 0, tzinfo=UTC),
                }
            ]
        )

        client = TestClient(mock_app)
        response = client.get("/api/v1/firmware/rollouts")

        assert response.status_code == 200
        payload = response.json()
        items = payload["data"]["items"]
        assert len(items) == 1
        assert items[0]["overallProgress"] == 42
        assert 0 <= items[0]["overallProgress"] <= 100

    @pytest.mark.asyncio
    async def test_list_rollouts_empty(self, mock_app: Any) -> None:
        """Empty rollout list returns empty items array, not 500."""
        mock_app.state.rollout_coordinator.list_rollouts = AsyncMock(return_value=[])

        client = TestClient(mock_app)
        response = client.get("/api/v1/firmware/rollouts")

        assert response.status_code == 200
        assert response.json()["data"]["items"] == []
