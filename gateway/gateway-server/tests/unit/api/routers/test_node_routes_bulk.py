# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for node_routes_bulk.py — POST /nodes/bulk/properties."""

from __future__ import annotations

from datetime import UTC, datetime
from unittest.mock import MagicMock
from uuid import uuid4

import pytest
from fastapi import APIRouter, FastAPI
from fastapi.testclient import TestClient

from src.api.dependencies import get_command_service
from src.core.devices.schemas.bulk_job_schemas import BulkJobResponse
from src.core.devices.use_cases.commands.command_errors import EmptyTargetSetError
from src.core.devices.use_cases.commands.command_handle import CommandHandle
from src.core.observability.use_cases.event_kind import CommandKind, CommandStatus
from src.core.observability.use_cases.source_taxonomy import SourceKind, SourceSubsystem
from src.infrastructure.errors import ApiError, api_error_handler
from src.mesh.features_desc import NODE_SET
from tests._signed_in import sign_in

pytestmark = pytest.mark.unit

_VALID_PAYLOAD = {"deviceIds": ["node-1", "node-2"], "properties": {"tagctl": {"scan_en": True}}}


def _make_handle(*, status: CommandStatus = CommandStatus.IN_PROGRESS) -> CommandHandle:
    return CommandHandle(
        command_id=uuid4(),
        initial_status=status,
        accepted_at=datetime.now(tz=UTC),
    )


def _make_app(command_service: object, response_model: type[BulkJobResponse] = BulkJobResponse) -> FastAPI:
    from src.api.routers.node_routes_bulk import build_node_bulk_router
    from src.infrastructure.errors.handler_registrations import register_domain_exception_handlers

    app = sign_in(FastAPI())
    app.add_exception_handler(ApiError, api_error_handler)
    register_domain_exception_handlers(app)
    nodes_router = APIRouter(prefix="/api/v1/nodes")
    nodes_router.include_router(build_node_bulk_router(response_model))
    app.include_router(nodes_router)
    app.dependency_overrides[get_command_service] = lambda: command_service
    return app


class TestPostBulkSetProperties:
    def test_dispatches_to_command_service_with_fleet_set_properties_kind(self) -> None:
        svc = MagicMock()
        svc.execute_command.return_value = _make_handle()
        client = TestClient(_make_app(svc))

        response = client.post("/api/v1/nodes/bulk/properties", json=_VALID_PAYLOAD)

        assert response.status_code == 201
        svc.execute_command.assert_called_once()
        cmd = svc.execute_command.call_args[0][0]
        assert cmd.kind == CommandKind.FLEET_SET_PROPERTIES
        assert set(cmd.target_set) == {"node-1", "node-2"}
        assert cmd.parameters["properties"] == {"tagctl": {"scan_en": True}}

    def test_a_caller_that_names_itself_is_filed_under_that_name(self) -> None:
        """An audit trail that files every fleet write as the UI is not one."""
        svc = MagicMock()
        svc.execute_command.return_value = _make_handle()
        client = TestClient(_make_app(svc))

        response = client.post(
            "/api/v1/nodes/bulk/properties",
            json={**_VALID_PAYLOAD, "sourceKind": "operator", "sourceSubsystem": "operator.site_ops"},
        )

        assert response.status_code == 201
        cmd = svc.execute_command.call_args[0][0]
        assert cmd.source_subsystem == SourceSubsystem.SITE_OPS

    def test_a_caller_that_names_nothing_is_still_the_fleet_wizard(self) -> None:
        """The UI sends no source and must keep the attribution it had."""
        svc = MagicMock()
        svc.execute_command.return_value = _make_handle()
        client = TestClient(_make_app(svc))

        response = client.post("/api/v1/nodes/bulk/properties", json=_VALID_PAYLOAD)

        assert response.status_code == 201
        cmd = svc.execute_command.call_args[0][0]
        assert cmd.source_kind == SourceKind.OPERATOR
        assert cmd.source_subsystem == SourceSubsystem.FLEET_WIZARD

    def test_returns_job_id_and_properties(self) -> None:
        svc = MagicMock()
        handle = _make_handle()
        svc.execute_command.return_value = handle
        client = TestClient(_make_app(svc))

        response = client.post("/api/v1/nodes/bulk/properties", json=_VALID_PAYLOAD)

        assert response.status_code == 201
        data = response.json()["data"]
        assert data["jobId"] == str(handle.command_id)
        assert data["properties"] == {"tagctl": {"scan_en": True}}

    def test_the_core_answer_carries_only_the_cores_fields(self) -> None:
        """A product whose packs run no job kinds of their own names none of their fields."""
        svc = MagicMock()
        svc.execute_command.return_value = _make_handle()
        client = TestClient(_make_app(svc))

        response = client.post("/api/v1/nodes/bulk/properties", json=_VALID_PAYLOAD)

        assert set(response.json()["data"]) == {"jobId", "status", "message", "properties"}

    def test_a_packs_model_answers_with_its_fields_left_null(self) -> None:
        """A pack's job kinds add fields; a property job leaves them at their defaults."""

        class _PackJobResponse(BulkJobResponse):
            target: str | None = None

        svc = MagicMock()
        svc.execute_command.return_value = _make_handle()
        client = TestClient(_make_app(svc, _PackJobResponse))

        response = client.post("/api/v1/nodes/bulk/properties", json=_VALID_PAYLOAD)

        assert response.status_code == 201
        data = response.json()["data"]
        assert data["target"] is None
        assert data["properties"] == {"tagctl": {"scan_en": True}}

    def test_antenna_property_accepted(self) -> None:
        svc = MagicMock()
        svc.execute_command.return_value = _make_handle()
        client = TestClient(_make_app(svc))

        response = client.post(
            "/api/v1/nodes/bulk/properties",
            json={"deviceIds": ["node-1"], "properties": {NODE_SET: {"coprocAnt": 1}}},
        )

        assert response.status_code == 201
        cmd = svc.execute_command.call_args[0][0]
        assert cmd.parameters["properties"] == {NODE_SET: {"coprocAnt": 1}}

    def test_returns_400_for_a_property_a_packs_write_policy_refuses(self) -> None:
        from src.composition.contract import PackRegistration
        from src.composition.pack_registries import reset_to
        from src.core.devices.rules.write_policies import WritePolicy

        reason = "the heater pack sets each node's mode from its own schedule"
        policy = WritePolicy(fleet_refusals={"htrMode": reason})
        reset_to([PackRegistration(id="heater", write_policies={"pwr": policy})])
        svc = MagicMock()
        client = TestClient(_make_app(svc))

        response = client.post(
            "/api/v1/nodes/bulk/properties",
            json={"deviceIds": ["node-1"], "properties": {"pwr": {"htrMode": 2}}},
        )

        assert response.status_code == 400
        assert f"pwr.htrMode: {reason}" in response.json()["detail"]
        svc.execute_command.assert_not_called()

    def test_returns_400_for_the_service_state(self) -> None:
        """A fleet job would put every row in service with no one recorded."""
        svc = MagicMock()
        client = TestClient(_make_app(svc))

        response = client.post(
            "/api/v1/nodes/bulk/properties",
            json={"deviceIds": ["node-1", "node-2"], "properties": {NODE_SET: {"commissioned": True}}},
        )

        assert response.status_code == 400
        assert "node.commissioned" in response.json()["detail"]
        assert "/commissioned" in response.json()["detail"]
        svc.execute_command.assert_not_called()

    def test_returns_400_for_mixed_batch_with_disallowed_property(self) -> None:
        svc = MagicMock()
        client = TestClient(_make_app(svc))

        response = client.post(
            "/api/v1/nodes/bulk/properties",
            json={
                "deviceIds": ["node-1"],
                "properties": {"tagctl": {"scan_en": True}, NODE_SET: {"uptime": 1}},
            },
        )

        assert response.status_code == 400
        assert "node.uptime" in response.json()["detail"]
        svc.execute_command.assert_not_called()

    def test_accepts_a_property_the_old_allowlist_would_have_refused(self) -> None:
        """The gate is a rule now, not a two-entry list, so ordinary
        site-wide configuration goes through the job instead of a client-side
        loop pretending to be one."""
        svc = MagicMock()
        svc.execute_command.return_value = _make_handle()
        client = TestClient(_make_app(svc))

        response = client.post(
            "/api/v1/nodes/bulk/properties",
            json={"deviceIds": ["node-1"], "properties": {"tagctl": {"rssi_thresh": -60}}},
        )

        assert response.status_code == 201
        svc.execute_command.assert_called_once()

    def test_returns_400_for_invalid_property_value(self) -> None:
        svc = MagicMock()
        client = TestClient(_make_app(svc))

        response = client.post(
            "/api/v1/nodes/bulk/properties",
            json={"deviceIds": ["node-1"], "properties": {"tagctl": {"scan_en": "banana"}}},
        )

        assert response.status_code == 400
        svc.execute_command.assert_not_called()

    def test_returns_422_for_empty_device_ids(self) -> None:
        svc = MagicMock()
        client = TestClient(_make_app(svc))

        response = client.post(
            "/api/v1/nodes/bulk/properties",
            json={"deviceIds": [], "properties": {"tagctl": {"scan_en": True}}},
        )

        assert response.status_code == 422
        svc.execute_command.assert_not_called()

    def test_returns_400_when_command_service_raises_empty_target_set(self) -> None:
        svc = MagicMock()
        svc.execute_command.side_effect = EmptyTargetSetError("empty")
        client = TestClient(_make_app(svc))

        response = client.post("/api/v1/nodes/bulk/properties", json=_VALID_PAYLOAD)

        assert response.status_code == 400

    def test_returns_500_when_handle_indicates_failure(self) -> None:
        svc = MagicMock()
        svc.execute_command.return_value = _make_handle(status=CommandStatus.FAILED)
        client = TestClient(_make_app(svc), raise_server_exceptions=False)

        response = client.post("/api/v1/nodes/bulk/properties", json=_VALID_PAYLOAD)

        assert response.status_code == 500
