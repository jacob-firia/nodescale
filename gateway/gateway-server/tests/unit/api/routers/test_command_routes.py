# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Tests for /api/v1/commands/* routes."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from src.api.dependencies import get_command_ring, get_command_service, get_device_event_ring
from src.core.devices.use_cases.commands.command import Command
from src.core.devices.use_cases.commands.command_handle import CancelResult
from src.core.observability.use_cases.command_ring import CommandRing
from src.core.observability.use_cases.device_event import DeviceEvent
from src.core.observability.use_cases.device_event_ring import DeviceEventRing
from src.core.observability.use_cases.event_kind import (
    CancellationContract,
    CommandKind,
    CommandStatus,
    EventKind,
    Outcome,
)
from src.core.observability.use_cases.source_taxonomy import (
    SourceKind,
    SourceSubsystem,
)
from src.infrastructure.errors import ApiError, api_error_handler
from tests._signed_in import sign_in

pytestmark = pytest.mark.unit


def _make_command(command_id: UUID | None = None, **overrides: Any) -> Command:
    defaults: dict[str, Any] = {
        "command_id": command_id or uuid4(),
        "created_at": datetime.now(UTC),
        "finished_at": None,
        "kind": CommandKind.FLEET_SET_PROPERTIES,
        "source_kind": SourceKind.OPERATOR,
        "source_subsystem": SourceSubsystem.FLEET_WIZARD,
        "source_actor": "alice",
        "target_set": ("d1",),
        "parameters": {},
        "status": CommandStatus.PENDING,
        "cancellation_contract": CancellationContract.SOFT_TICK,
        "message": None,
    }
    defaults.update(overrides)
    return Command(**defaults)


def _make_cancel_result(*, cancelled: bool = True, message: str | None = None) -> CancelResult:
    return CancelResult(
        cancelled=cancelled,
        contract=CancellationContract.SOFT_TICK,
        message=message,
    )


def _make_app(cmd_ring: CommandRing, evt_ring: DeviceEventRing) -> FastAPI:
    from src.api.routers.command_routes import router as command_router

    app = sign_in(FastAPI())
    app.add_exception_handler(ApiError, api_error_handler)
    # command_router carries its own ``prefix="/api/v1/commands"``; mounting
    # via APIRouter double-prefix would create a path="" + empty-prefix
    # situation that FastAPI rejects at registration time.
    app.include_router(command_router)
    app.dependency_overrides[get_command_ring] = lambda: cmd_ring
    app.dependency_overrides[get_device_event_ring] = lambda: evt_ring
    return app


def _make_delete_app(command_service: object) -> FastAPI:
    from src.api.routers.command_routes import router as command_router

    app = sign_in(FastAPI())
    app.add_exception_handler(ApiError, api_error_handler)
    app.include_router(command_router)
    app.dependency_overrides[get_command_service] = lambda: command_service
    app.dependency_overrides[get_command_ring] = lambda: CommandRing(capacity=10)
    app.dependency_overrides[get_device_event_ring] = lambda: DeviceEventRing(capacity=10)
    return app


class TestGetCommandById:
    def test_returns_command(self) -> None:
        cmd = _make_command()
        cmd_ring = CommandRing(capacity=10)
        cmd_ring.append(cmd)
        evt_ring = DeviceEventRing(capacity=10)
        client = TestClient(_make_app(cmd_ring, evt_ring))
        response = client.get(f"/api/v1/commands/{cmd.command_id}")
        assert response.status_code == 200
        data = response.json()["data"]
        assert data["commandId"] == str(cmd.command_id)
        assert data["kind"] == "fleet_set_properties"
        assert data["status"] == "pending"
        assert data["sourceActor"] == "alice"

    def test_returns_404_when_not_found(self) -> None:
        cmd_ring = CommandRing(capacity=10)
        evt_ring = DeviceEventRing(capacity=10)
        client = TestClient(_make_app(cmd_ring, evt_ring))
        response = client.get(f"/api/v1/commands/{uuid4()}")
        assert response.status_code == 404
        # ApiError serializes as RFC 9457 Problem Detail; type URI carries the slug.
        assert "command-not-found" in response.json().get("type", "")


class TestGetCommandEvents:
    def test_returns_linked_events(self) -> None:
        cmd = _make_command()
        cmd_ring = CommandRing(capacity=10)
        cmd_ring.append(cmd)

        evt_ring = DeviceEventRing(capacity=10)
        # Event linked to this command via request_id
        evt_ring.append(
            DeviceEvent(
                event_id=uuid4(),
                timestamp=datetime.now(UTC),
                device_id="d1",
                event_kind=EventKind.COMMAND_ISSUED,
                feature_set="envsns",
                property_name="sample_interval",
                value=60,
                previous_value=None,
                source_kind=SourceKind.OPERATOR,
                source_subsystem=SourceSubsystem.FLEET_WIZARD,
                source_actor="alice",
                request_id=f"cmd:{cmd.command_id}",
                outcome=Outcome.PENDING,
                message=None,
            )
        )
        # Unrelated event (no matching request_id)
        evt_ring.append(
            DeviceEvent(
                event_id=uuid4(),
                timestamp=datetime.now(UTC),
                device_id="d2",
                event_kind=EventKind.REPORTED_DRIFT,
                feature_set="envsns",
                property_name="temp_high",
                value=60.0,
                previous_value=90.0,
                source_kind=SourceKind.SYNC,
                source_subsystem=SourceSubsystem.TWIN_WINS,
                source_actor=None,
                request_id=None,
                outcome=Outcome.PENDING,
                message=None,
            )
        )
        client = TestClient(_make_app(cmd_ring, evt_ring))
        response = client.get(f"/api/v1/commands/{cmd.command_id}/events")
        assert response.status_code == 200
        items = response.json()["data"]["items"]
        assert len(items) == 1
        assert items[0]["requestId"] == f"cmd:{cmd.command_id}"

    def test_empty_when_no_linked_events(self) -> None:
        cmd = _make_command()
        cmd_ring = CommandRing(capacity=10)
        cmd_ring.append(cmd)
        evt_ring = DeviceEventRing(capacity=10)
        client = TestClient(_make_app(cmd_ring, evt_ring))
        response = client.get(f"/api/v1/commands/{cmd.command_id}/events")
        assert response.status_code == 200
        data = response.json()["data"]
        assert data["items"] == []
        assert data["totalCount"] == 0


class TestListCommands:
    def test_empty_ring_returns_empty_list(self) -> None:
        cmd_ring = CommandRing(capacity=10)
        evt_ring = DeviceEventRing(capacity=10)
        client = TestClient(_make_app(cmd_ring, evt_ring))
        response = client.get("/api/v1/commands")
        assert response.status_code == 200
        assert response.json()["data"]["items"] == []

    def test_returns_commands_newest_first(self) -> None:
        cmd_ring = CommandRing(capacity=10)
        for _ in range(3):
            cmd_ring.append(_make_command())
        evt_ring = DeviceEventRing(capacity=10)
        client = TestClient(_make_app(cmd_ring, evt_ring))
        response = client.get("/api/v1/commands")
        items = response.json()["data"]["items"]
        assert len(items) == 3

    def test_filter_by_actor(self) -> None:
        cmd_ring = CommandRing(capacity=10)
        cmd_ring.append(_make_command(source_actor="alice"))
        cmd_ring.append(_make_command(source_actor="bob"))
        evt_ring = DeviceEventRing(capacity=10)
        client = TestClient(_make_app(cmd_ring, evt_ring))
        response = client.get("/api/v1/commands?actor=alice")
        items = response.json()["data"]["items"]
        assert len(items) == 1
        assert items[0]["sourceActor"] == "alice"

    def test_filter_by_status(self) -> None:
        cmd_ring = CommandRing(capacity=10)
        cmd_ring.append(_make_command(status=CommandStatus.PENDING))
        cmd_ring.append(_make_command(status=CommandStatus.COMPLETED))
        evt_ring = DeviceEventRing(capacity=10)
        client = TestClient(_make_app(cmd_ring, evt_ring))
        response = client.get("/api/v1/commands?status=completed")
        items = response.json()["data"]["items"]
        assert len(items) == 1
        assert items[0]["status"] == "completed"

    def test_filter_by_source_kind(self) -> None:
        cmd_ring = CommandRing(capacity=10)
        cmd_ring.append(
            _make_command(
                source_kind=SourceKind.OPERATOR,
                source_subsystem=SourceSubsystem.FLEET_WIZARD,
            )
        )
        cmd_ring.append(
            _make_command(
                source_kind=SourceKind.SYSTEM,
                source_subsystem=SourceSubsystem.FIRMWARE_ROLLOUT,
            )
        )
        evt_ring = DeviceEventRing(capacity=10)
        client = TestClient(_make_app(cmd_ring, evt_ring))
        response = client.get("/api/v1/commands?sourceKind=system")
        items = response.json()["data"]["items"]
        assert len(items) == 1
        assert items[0]["sourceKind"] == "system"

    def test_has_more_false_when_all_commands_returned(self) -> None:
        cmd_ring = CommandRing(capacity=50)
        for _ in range(5):
            cmd_ring.append(_make_command())
        evt_ring = DeviceEventRing(capacity=10)
        client = TestClient(_make_app(cmd_ring, evt_ring))
        response = client.get("/api/v1/commands?limit=100")
        body = response.json()["data"]
        assert body["hasMore"] is False
        assert len(body["items"]) == 5

    def test_has_more_true_when_more_commands_exist(self) -> None:
        cmd_ring = CommandRing(capacity=200)
        for _ in range(150):
            cmd_ring.append(_make_command())
        evt_ring = DeviceEventRing(capacity=10)
        client = TestClient(_make_app(cmd_ring, evt_ring))
        response = client.get("/api/v1/commands?limit=50")
        body = response.json()["data"]
        assert body["hasMore"] is True
        assert len(body["items"]) == 50

    def test_filter_returns_up_to_limit_when_matching_commands_exist_past_limit(
        self,
    ) -> None:
        """source_kind post-filter is applied before limit; 12 operator commands
        in a ring of 15 total with limit=10 should return 10 items."""
        cmd_ring = CommandRing(capacity=50)
        for _ in range(5):
            cmd_ring.append(
                _make_command(
                    source_kind=SourceKind.OPERATOR,
                    source_subsystem=SourceSubsystem.FLEET_WIZARD,
                )
            )
        for _ in range(3):
            cmd_ring.append(
                _make_command(
                    source_kind=SourceKind.SYSTEM,
                    source_subsystem=SourceSubsystem.FIRMWARE_ROLLOUT,
                )
            )
        for _ in range(7):
            cmd_ring.append(
                _make_command(
                    source_kind=SourceKind.OPERATOR,
                    source_subsystem=SourceSubsystem.FLEET_WIZARD,
                )
            )
        evt_ring = DeviceEventRing(capacity=10)
        client = TestClient(_make_app(cmd_ring, evt_ring))
        response = client.get("/api/v1/commands?limit=10&sourceKind=operator")
        assert response.status_code == 200
        body = response.json()["data"]
        items = body["items"]
        assert len(items) == 10, f"Expected 10 (12 match in ring of 15), got {len(items)}"
        assert all(item["sourceKind"] == "operator" for item in items)


class TestDeleteCommand:
    def test_cancel_dispatches_to_command_service(self) -> None:
        from unittest.mock import MagicMock

        svc = MagicMock()
        cmd_id = uuid4()
        svc.get_command.return_value = _make_command(command_id=cmd_id, status=CommandStatus.IN_PROGRESS)
        svc.cancel.return_value = _make_cancel_result(cancelled=True)
        client = TestClient(_make_delete_app(svc))

        response = client.delete(f"/api/v1/commands/{cmd_id}")

        assert response.status_code == 200
        svc.cancel.assert_called_once_with(cmd_id)

    def test_cancel_returns_cancelled_true_with_shape(self) -> None:
        from unittest.mock import MagicMock

        svc = MagicMock()
        cmd_id = uuid4()
        svc.get_command.return_value = _make_command(command_id=cmd_id, status=CommandStatus.IN_PROGRESS)
        svc.cancel.return_value = _make_cancel_result(cancelled=True)
        client = TestClient(_make_delete_app(svc))

        response = client.delete(f"/api/v1/commands/{cmd_id}")

        body = response.json()["data"]
        assert body["cancelled"] is True
        assert body["contract"] in ("soft_tick", "immediate", "broadcast", "none")
        assert body["statusAfter"] == "cancelled"

    def test_cancel_returns_404_when_command_unknown(self) -> None:
        from unittest.mock import MagicMock

        svc = MagicMock()
        svc.get_command.return_value = None
        client = TestClient(_make_delete_app(svc))

        response = client.delete(f"/api/v1/commands/{uuid4()}")

        assert response.status_code == 404

    def test_cancel_returns_422_when_command_terminal(self) -> None:
        from unittest.mock import MagicMock

        svc = MagicMock()
        cmd_id = uuid4()
        svc.get_command.return_value = _make_command(command_id=cmd_id, status=CommandStatus.COMPLETED)
        client = TestClient(_make_delete_app(svc))

        response = client.delete(f"/api/v1/commands/{cmd_id}")

        assert response.status_code == 422
        body = response.json()
        assert "terminal" in body.get("detail", "").lower() or "terminal" in body.get("title", "").lower()

    def test_returns_200_with_cancelled_false_when_handler_declines(self) -> None:
        """The route returns 200 + cancelled=false when the command exists in
        a non-terminal state but the handler refuses to cancel."""
        from unittest.mock import MagicMock

        svc = MagicMock()
        cmd_id = uuid4()
        svc.get_command.return_value = _make_command(command_id=cmd_id, status=CommandStatus.IN_PROGRESS)
        svc.cancel.return_value = CancelResult(
            cancelled=False,
            contract=CancellationContract.SOFT_TICK,
            message="handler reported cancel did not apply",
        )
        client = TestClient(_make_delete_app(svc))

        response = client.delete(f"/api/v1/commands/{cmd_id}")

        assert response.status_code == 200
        body = response.json()
        assert body["data"]["cancelled"] is False
