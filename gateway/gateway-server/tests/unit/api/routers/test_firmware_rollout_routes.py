# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Tests for POST /api/v1/firmware/rollouts route — CommandService dispatch."""

from __future__ import annotations

from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest
from fastapi import APIRouter, FastAPI
from fastapi.testclient import TestClient

from src.api.dependencies import get_command_service, get_current_user
from src.api.dependencies.firmware_deps import get_rollout_coordinator
from src.core.devices.use_cases.commands.command_handle import CancelResult, CommandHandle
from src.core.observability.use_cases.event_kind import CancellationContract, CommandKind, CommandStatus
from src.infrastructure.errors import ApiError, api_error_handler
from tests._signed_in import sign_in

pytestmark = pytest.mark.unit

_NODE_IDS = ["wp-aa", "wp-bb"]
_FIRMWARE_TARGETS = {"MAIN": "1.2.3"}

_VALID_PAYLOAD = {
    "nodeIds": _NODE_IDS,
    "firmwareTargets": _FIRMWARE_TARGETS,
}


def _make_handle() -> CommandHandle:
    return CommandHandle(
        command_id=uuid4(),
        initial_status=CommandStatus.IN_PROGRESS,
        accepted_at=datetime.now(tz=UTC),
    )


def _make_cancel_result(*, cancelled: bool, message: str | None = None) -> CancelResult:
    return CancelResult(
        cancelled=cancelled,
        contract=CancellationContract.SOFT_TICK if cancelled else CancellationContract.NONE,
        message=message,
    )


def _coordinator_without(rollout_id: str = "") -> MagicMock:
    """A coordinator that knows nothing about the rollout being cancelled.

    The default for the cancel tests, which are about the command tier. Cancel
    consults the coordinator only when the command ring has no record, so a
    coordinator that reports "not found" leaves the command tier's verdict as
    the one under test.
    """
    coordinator = MagicMock()
    coordinator.cancel_rollout = AsyncMock(
        return_value={"status": "error", "message": f"Rollout {rollout_id} not found"}
    )
    return coordinator


def _make_app(command_service: object, coordinator: object | None = None) -> FastAPI:
    from src.api.routers.firmware_rollout_routes import router as rollout_router

    app = sign_in(FastAPI())
    app.add_exception_handler(ApiError, api_error_handler)
    firmware_router = APIRouter(prefix="/api/v1/firmware")
    firmware_router.include_router(rollout_router)
    app.include_router(firmware_router)
    app.dependency_overrides[get_command_service] = lambda: command_service
    resolved = coordinator if coordinator is not None else _coordinator_without()
    app.dependency_overrides[get_rollout_coordinator] = lambda: resolved
    app.dependency_overrides[get_current_user] = lambda: {
        "username": "admin",
        "display_name": "Admin User",
    }
    return app


class TestCreateRolloutRoute:
    def test_dispatches_to_command_service(self) -> None:
        handle = _make_handle()
        svc = MagicMock()
        svc.execute_command.return_value = handle
        client = TestClient(_make_app(svc))

        response = client.post("/api/v1/firmware/rollouts", json=_VALID_PAYLOAD)

        assert response.status_code == 201
        svc.execute_command.assert_called_once()
        cmd = svc.execute_command.call_args[0][0]
        assert cmd.kind == CommandKind.FIRMWARE_ROLLOUT
        assert set(cmd.target_set) == set(_NODE_IDS)
        assert cmd.parameters["firmware_targets"] == _FIRMWARE_TARGETS

    def test_returns_command_id_as_rollout_id(self) -> None:
        handle = _make_handle()
        svc = MagicMock()
        svc.execute_command.return_value = handle
        client = TestClient(_make_app(svc))

        response = client.post("/api/v1/firmware/rollouts", json=_VALID_PAYLOAD)

        assert response.status_code == 201
        assert response.json()["data"]["rolloutId"] == str(handle.command_id)

    def test_service_raises_value_error_returns_400(self) -> None:
        svc = MagicMock()
        svc.execute_command.side_effect = ValueError("no handler registered")
        client = TestClient(_make_app(svc))

        response = client.post("/api/v1/firmware/rollouts", json=_VALID_PAYLOAD)

        assert response.status_code == 400

    def test_missing_required_fields_returns_422(self) -> None:
        svc = MagicMock()
        client = TestClient(_make_app(svc))

        response = client.post("/api/v1/firmware/rollouts", json={})

        assert response.status_code == 422
        svc.execute_command.assert_not_called()


class TestCancelRolloutRoute:
    def test_cancel_dispatches_to_command_service(self) -> None:
        svc = MagicMock()
        rid = uuid4()
        svc.cancel.return_value = _make_cancel_result(cancelled=True)
        client = TestClient(_make_app(svc))

        response = client.post(f"/api/v1/firmware/rollouts/{rid}/cancel")

        assert response.status_code == 200
        svc.cancel.assert_called_once_with(rid)

    def test_cancel_returns_404_when_neither_tier_knows_it(self) -> None:
        """ "Not found" in the ring is not a verdict — the coordinator is asked too."""
        svc = MagicMock()
        svc.cancel.return_value = _make_cancel_result(cancelled=False, message="command not found or expired")
        coordinator = _coordinator_without()
        client = TestClient(_make_app(svc, coordinator))

        response = client.post(f"/api/v1/firmware/rollouts/{uuid4()}/cancel")

        assert response.status_code == 404
        coordinator.cancel_rollout.assert_awaited_once()

    def test_cancel_falls_through_to_the_coordinator_for_a_restored_rollout(self) -> None:
        """The rollout an operator most needs to stop is the one a restart restored.

        Its command record died with the previous process — the ring is in-memory
        — so the command tier can only say "not found". Stopping there with a
        404 would leave a live rollout with no way to stop it; the coordinator
        owns the durable rollout and can.
        """
        svc = MagicMock()
        svc.cancel.return_value = _make_cancel_result(cancelled=False, message="command not found or expired")
        coordinator = MagicMock()
        coordinator.cancel_rollout = AsyncMock(return_value={"status": "success", "message": "cancelled"})
        rid = uuid4()
        client = TestClient(_make_app(svc, coordinator))

        response = client.post(f"/api/v1/firmware/rollouts/{rid}/cancel")

        assert response.status_code == 200
        assert response.json()["data"]["status"] == "cancelled"
        coordinator.cancel_rollout.assert_awaited_once_with(str(rid))

    def test_cancel_reaches_a_non_uuid_rollout_id(self) -> None:
        """create_rollout still mints `rollout-<hex12>`, which the ring cannot key."""
        svc = MagicMock()
        coordinator = MagicMock()
        coordinator.cancel_rollout = AsyncMock(return_value={"status": "success", "message": "cancelled"})
        client = TestClient(_make_app(svc, coordinator))

        response = client.post("/api/v1/firmware/rollouts/rollout-abc123def456/cancel")

        assert response.status_code == 200
        svc.cancel.assert_not_called()
        coordinator.cancel_rollout.assert_awaited_once_with("rollout-abc123def456")

    def test_a_genuine_refusal_is_not_retried_against_the_coordinator(self) -> None:
        """Only "no record" falls through; "already terminal" is an answer."""
        svc = MagicMock()
        svc.cancel.return_value = _make_cancel_result(cancelled=False, message="command already terminal (completed)")
        coordinator = MagicMock()
        coordinator.cancel_rollout = AsyncMock(return_value={"status": "success", "message": "cancelled"})
        client = TestClient(_make_app(svc, coordinator))

        response = client.post(f"/api/v1/firmware/rollouts/{uuid4()}/cancel")

        assert response.status_code == 422
        coordinator.cancel_rollout.assert_not_awaited()

    def test_cancel_returns_422_on_terminal(self) -> None:
        svc = MagicMock()
        svc.cancel.return_value = _make_cancel_result(cancelled=False, message="command already terminal (completed)")
        client = TestClient(_make_app(svc))

        response = client.post(f"/api/v1/firmware/rollouts/{uuid4()}/cancel")

        assert response.status_code == 422

    def test_cancel_returns_409_on_unexplained_failure(self) -> None:
        svc = MagicMock()
        svc.cancel.return_value = _make_cancel_result(cancelled=False, message="handler reported cancel did not apply")
        client = TestClient(_make_app(svc))

        response = client.post(f"/api/v1/firmware/rollouts/{uuid4()}/cancel")

        assert response.status_code == 409
