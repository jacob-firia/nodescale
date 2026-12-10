# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Tests for POST /api/v1/firmware/rollouts (create rollout)."""

from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from tests._signed_in import sign_in


class TestCreateRolloutAPI:
    """Tests for POST /api/v1/firmware/rollouts."""

    @pytest.mark.asyncio
    async def test_create_rollout_default_values(self, mock_app: Any) -> None:
        """Creating a rollout dispatches a command carrying the schema defaults.

        The route does not call the coordinator directly — command-kind
        operations go through CommandService, which
        owns the operator-visible command record. So the defaults are asserted
        where they actually land: the command's parameters.
        """
        client = TestClient(mock_app)
        response = client.post(
            "/api/v1/firmware/rollouts",
            json={
                "node_ids": ["node-001"],
                "firmware_targets": {"main": "1.1"},
            },
        )

        assert response.status_code == 201
        mock_app.state.command_service.execute_command.assert_called_once()
        command = mock_app.state.command_service.execute_command.call_args[0][0]
        assert command.parameters["stage_percentages"] == [5, 25, 100]
        assert command.parameters["auto_advance"] is False
        assert command.target_set == ("node-001",)

    @pytest.mark.asyncio
    async def test_create_rollout_validation_empty_nodes(self, mock_app: Any) -> None:
        """Test validation rejects empty node list."""
        client = TestClient(mock_app)
        response = client.post(
            "/api/v1/firmware/rollouts",
            json={
                "node_ids": [],
                "firmware_targets": {"main": "1.1"},
            },
        )

        assert response.status_code == 422

    @pytest.mark.asyncio
    async def test_create_rollout_validation_empty_firmware_targets(self, mock_app: Any) -> None:
        """Test validation rejects empty firmware targets."""
        client = TestClient(mock_app)
        response = client.post(
            "/api/v1/firmware/rollouts",
            json={
                "node_ids": ["node-001"],
                "firmware_targets": {},
            },
        )

        assert response.status_code == 422

    @pytest.mark.asyncio
    async def test_create_rollout_rejection_is_reported(self, mock_app: Any) -> None:
        """A refusal from the dispatch tier surfaces as 400, not a 201 with no rollout."""
        mock_app.state.command_service.execute_command.side_effect = ValueError("Invalid stage percentages")

        client = TestClient(mock_app)
        response = client.post(
            "/api/v1/firmware/rollouts",
            json={
                "node_ids": ["node-001"],
                "firmware_targets": {"main": "1.1"},
                "stage_percentages": [10, 5, 100],  # not ascending
            },
        )

        assert response.status_code == 400
        assert "Invalid stage percentages" in response.text

    @pytest.mark.asyncio
    async def test_create_rollout_coordinator_not_available(self) -> None:
        """Test 503 when coordinator not initialized."""
        from fastapi import HTTPException
        from fastapi.exceptions import RequestValidationError

        from src.api.routers import firmware_router as router
        from src.infrastructure.errors import (
            ApiError,
            api_error_handler,
            http_exception_handler,
            validation_error_handler,
        )

        app = sign_in(FastAPI())
        app.include_router(router)

        # Register error handlers
        app.add_exception_handler(ApiError, api_error_handler)
        app.add_exception_handler(HTTPException, http_exception_handler)
        app.add_exception_handler(RequestValidationError, validation_error_handler)

        app.state.rollout_coordinator = None
        # Starting a rollout needs the operator role, checked before anything else.
        from src.api.dependencies import get_current_user

        app.dependency_overrides[get_current_user] = lambda: {"username": "op", "role": "operator"}

        client = TestClient(app)
        response = client.post(
            "/api/v1/firmware/rollouts",
            json={
                "node_ids": ["node-001"],
                "firmware_targets": {"main": "1.1"},
            },
        )

        assert response.status_code == 503
