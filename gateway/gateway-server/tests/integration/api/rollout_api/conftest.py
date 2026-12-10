# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Shared fixtures for rollout API tests."""

from datetime import UTC, datetime
from typing import Any
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.exceptions import RequestValidationError

from src.api.dependencies import get_current_user
from src.core.devices.use_cases.commands.command_handle import CancelResult, CommandHandle
from src.core.observability.use_cases.event_kind import CancellationContract, CommandStatus
from src.infrastructure.errors import (
    ApiError,
    api_error_handler,
    http_exception_handler,
    validation_error_handler,
)
from tests._signed_in import sign_in


@pytest.fixture
def mock_app() -> Any:
    """Create FastAPI app with mocked rollout coordinator."""
    from src.api.routers import firmware_router as router

    app = sign_in(FastAPI())
    app.include_router(router)

    # Register error handlers
    app.add_exception_handler(ApiError, api_error_handler)
    app.add_exception_handler(HTTPException, http_exception_handler)
    app.add_exception_handler(RequestValidationError, validation_error_handler)

    # Mock rollout coordinator
    mock_coordinator = Mock()
    # Make async methods return awaitable mocks
    mock_coordinator.create_rollout = AsyncMock()
    mock_coordinator.get_rollout_status = AsyncMock()
    mock_coordinator.pause_rollout = AsyncMock()
    mock_coordinator.resume_rollout = AsyncMock()
    mock_coordinator.approve_next_stage = AsyncMock()
    mock_coordinator.cancel_rollout = AsyncMock()
    mock_coordinator.retry_failed_devices = AsyncMock()
    mock_coordinator.create_rollback = AsyncMock()
    mock_coordinator.get_rollout_events = AsyncMock(return_value=[])

    # The create and cancel routes dispatch through CommandService, as every
    # command does, so the app needs one wired even for tests about the
    # coordinator: without it the dependency 503s before the route body runs.
    mock_command_service = Mock()
    mock_command_service.execute_command = Mock(
        return_value=CommandHandle(
            command_id=uuid4(),
            initial_status=CommandStatus.IN_PROGRESS,
            accepted_at=datetime.now(tz=UTC),
        )
    )
    mock_command_service.cancel = Mock(
        return_value=CancelResult(
            cancelled=False,
            contract=CancellationContract.NONE,
            message="command not found or expired",
        )
    )

    # Routes that record an operator action resolve get_current_user; without an
    # override it reaches the real session backend and raises before the route
    # body runs, which reads as an auth failure rather than the 422/201 the test
    # is asserting on.
    app.dependency_overrides[get_current_user] = lambda: {
        "username": "admin",
        "display_name": "Admin User",
    }

    app.state.rollout_coordinator = mock_coordinator
    app.state.firmware_provider = Mock()
    app.state.command_service = mock_command_service

    return app
