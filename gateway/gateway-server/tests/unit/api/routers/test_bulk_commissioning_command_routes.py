# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Tests for POST /commissioning/bulk/set-install-params and POST /cancel — CommandService dispatch."""

from __future__ import annotations

from datetime import UTC, datetime
from unittest.mock import MagicMock
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from src.api.dependencies import get_bulk_commissioning_service, get_command_service
from src.core.devices.use_cases.commands.command_handle import CancelResult, CommandHandle
from src.core.observability.use_cases.event_kind import CancellationContract, CommandKind, CommandStatus
from src.infrastructure.errors import ApiError, api_error_handler
from tests._signed_in import sign_in

pytestmark = pytest.mark.unit


def _make_handle() -> CommandHandle:
    return CommandHandle(
        command_id=uuid4(),
        initial_status=CommandStatus.IN_PROGRESS,
        accepted_at=datetime.now(tz=UTC),
    )


def _make_cancel_result(
    *,
    cancelled: bool = True,
    message: str | None = None,
) -> CancelResult:
    return CancelResult(
        cancelled=cancelled,
        contract=CancellationContract.SOFT_TICK,
        message=message,
    )


def _make_app(command_service: object) -> FastAPI:
    from src.api.routers.bulk_commissioning_routes import router as commissioning_router

    app = sign_in(FastAPI())
    app.add_exception_handler(ApiError, api_error_handler)
    app.include_router(commissioning_router, prefix="/api/v1/commissioning")
    app.dependency_overrides[get_command_service] = lambda: command_service
    return app


def _make_cancel_app(command_service: object) -> FastAPI:
    from src.api.routers.bulk_commissioning_routes import router as commissioning_router

    app = sign_in(FastAPI())
    app.add_exception_handler(ApiError, api_error_handler)
    app.include_router(commissioning_router, prefix="/api/v1/commissioning")
    app.dependency_overrides[get_command_service] = lambda: command_service
    app.dependency_overrides[get_bulk_commissioning_service] = lambda: MagicMock()
    return app


class TestPostBulkSetInstallParams:
    def test_dispatches_to_command_service(self) -> None:
        svc = MagicMock()
        svc.execute_command.return_value = _make_handle()
        client = TestClient(_make_app(svc))

        response = client.post(
            "/api/v1/commissioning/bulk/set-install-params",
            json={"nodeIds": ["node-1", "node-2"], "installParams": {"rampRate": 5.0}},
        )

        assert response.status_code == 200
        svc.execute_command.assert_called_once()
        cmd = svc.execute_command.call_args[0][0]
        assert cmd.kind == CommandKind.COMMISSION

    def test_command_target_set_contains_node_ids(self) -> None:
        svc = MagicMock()
        svc.execute_command.return_value = _make_handle()
        client = TestClient(_make_app(svc))

        client.post(
            "/api/v1/commissioning/bulk/set-install-params",
            json={"nodeIds": ["node-1", "node-2", "node-3"], "installParams": {"x": 1}},
        )

        cmd = svc.execute_command.call_args[0][0]
        assert set(cmd.target_set) == {"node-1", "node-2", "node-3"}

    def test_install_params_passed_through_parameters(self) -> None:
        svc = MagicMock()
        svc.execute_command.return_value = _make_handle()
        client = TestClient(_make_app(svc))

        client.post(
            "/api/v1/commissioning/bulk/set-install-params",
            json={"nodeIds": ["node-1"], "installParams": {"rampRate": 3.0, "mountOffset": 180}},
        )

        cmd = svc.execute_command.call_args[0][0]
        assert cmd.parameters["install_params"] == {"rampRate": 3.0, "mountOffset": 180}

    def test_source_is_operator_commissioning_wizard(self) -> None:
        from src.core.observability.use_cases.source_taxonomy import SourceKind, SourceSubsystem

        svc = MagicMock()
        svc.execute_command.return_value = _make_handle()
        client = TestClient(_make_app(svc))

        client.post(
            "/api/v1/commissioning/bulk/set-install-params",
            json={"nodeIds": ["node-1"], "installParams": {"x": 1}},
        )

        cmd = svc.execute_command.call_args[0][0]
        assert cmd.source_kind == SourceKind.OPERATOR
        assert cmd.source_subsystem == SourceSubsystem.COMMISSIONING_WIZARD

    def test_returns_200_with_command_id_as_job_id(self) -> None:
        svc = MagicMock()
        handle = _make_handle()
        svc.execute_command.return_value = handle
        client = TestClient(_make_app(svc))

        response = client.post(
            "/api/v1/commissioning/bulk/set-install-params",
            json={"nodeIds": ["node-1"], "installParams": {"x": 1}},
        )

        assert response.status_code == 200
        body = response.json()
        assert body["data"]["jobId"] == str(handle.command_id)

    def test_rejects_empty_node_ids(self) -> None:
        svc = MagicMock()
        client = TestClient(_make_app(svc))

        response = client.post(
            "/api/v1/commissioning/bulk/set-install-params",
            json={"nodeIds": [], "installParams": {"x": 1}},
        )

        assert response.status_code == 400
        svc.execute_command.assert_not_called()

    def test_rejects_empty_install_params(self) -> None:
        svc = MagicMock()
        client = TestClient(_make_app(svc))

        response = client.post(
            "/api/v1/commissioning/bulk/set-install-params",
            json={"nodeIds": ["node-1"], "installParams": {}},
        )

        assert response.status_code == 400
        svc.execute_command.assert_not_called()


class TestPostBulkCancelJob:
    def test_cancel_dispatches_to_command_service(self) -> None:
        svc = MagicMock()
        job_id = uuid4()
        svc.cancel.return_value = _make_cancel_result(cancelled=True)
        client = TestClient(_make_cancel_app(svc))

        response = client.post(f"/api/v1/commissioning/bulk/jobs/{job_id}/cancel")

        assert response.status_code == 200
        svc.cancel.assert_called_once()
        called_id = svc.cancel.call_args[0][0]
        assert called_id == job_id

    def test_cancel_returns_200_with_cancelled_status(self) -> None:
        from uuid import UUID

        svc = MagicMock()
        job_id = uuid4()
        svc.cancel.return_value = _make_cancel_result(cancelled=True)
        client = TestClient(_make_cancel_app(svc))

        response = client.post(f"/api/v1/commissioning/bulk/jobs/{job_id}/cancel")

        assert response.status_code == 200
        body = response.json()["data"]
        assert body["jobId"] == str(job_id)
        assert body["status"] == "cancelled"
        assert "cancelled" in body["message"].lower()
        _ = UUID  # suppress unused import warning

    def test_cancel_returns_404_when_not_found(self) -> None:
        svc = MagicMock()
        svc.cancel.return_value = _make_cancel_result(cancelled=False, message="command not found or expired")
        client = TestClient(_make_cancel_app(svc))

        response = client.post(f"/api/v1/commissioning/bulk/jobs/{uuid4()}/cancel")

        assert response.status_code == 404

    def test_cancel_returns_422_when_terminal(self) -> None:
        svc = MagicMock()
        svc.cancel.return_value = _make_cancel_result(cancelled=False, message="command already terminal (completed)")
        client = TestClient(_make_cancel_app(svc))

        response = client.post(f"/api/v1/commissioning/bulk/jobs/{uuid4()}/cancel")

        assert response.status_code == 422

    def test_cancel_returns_400_for_non_uuid_job_id(self) -> None:
        svc = MagicMock()
        client = TestClient(_make_cancel_app(svc))

        response = client.post("/api/v1/commissioning/bulk/jobs/BULK-ABCD1234/cancel")

        assert response.status_code == 400
        svc.cancel.assert_not_called()

    def test_cancel_returns_409_on_other_failure(self) -> None:
        svc = MagicMock()
        svc.cancel.return_value = _make_cancel_result(cancelled=False, message="handler raised: something unexpected")
        client = TestClient(_make_cancel_app(svc))

        response = client.post(f"/api/v1/commissioning/bulk/jobs/{uuid4()}/cancel")

        assert response.status_code == 409


# ---------------------------------------------------------------------------
# W-6: execute_command return-value inspection
# ---------------------------------------------------------------------------


def test_create_job_returns_500_when_handler_returns_failed_status() -> None:
    svc = MagicMock()
    svc.execute_command.return_value = CommandHandle(
        command_id=uuid4(),
        initial_status=CommandStatus.FAILED,
        accepted_at=datetime.now(tz=UTC),
    )
    client = TestClient(_make_app(svc), raise_server_exceptions=False)

    response = client.post(
        "/api/v1/commissioning/bulk/set-install-params",
        json={"nodeIds": ["NODE_A"], "installParams": {"foo": "bar"}},
    )

    assert response.status_code == 500
