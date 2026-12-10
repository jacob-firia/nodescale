# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Tests for GET /api/v1/devices/{device_id}/events route."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

import pytest
from fastapi import APIRouter, FastAPI
from fastapi.testclient import TestClient

from src.api.dependencies import get_device_event_ring
from src.core.observability.use_cases.device_event import DeviceEvent
from src.core.observability.use_cases.device_event_ring import DeviceEventRing
from src.core.observability.use_cases.event_kind import EventKind, Outcome
from src.core.observability.use_cases.source_taxonomy import (
    SourceKind,
    SourceSubsystem,
)
from src.infrastructure.errors import ApiError, api_error_handler
from tests._signed_in import sign_in

pytestmark = pytest.mark.unit


def _make_event(**overrides: Any) -> DeviceEvent:
    defaults: dict[str, Any] = {
        "event_id": uuid4(),
        "timestamp": datetime.now(UTC),
        "device_id": "AA:BB:CC:DD:EE:FF",
        "event_kind": EventKind.COMMAND_ISSUED,
        "feature_set": "envsns",
        "property_name": "manAngle",
        "value": 45.0,
        "previous_value": None,
        "source_kind": SourceKind.OPERATOR,
        "source_subsystem": SourceSubsystem.PROPERTIES_PAGE,
        "source_actor": "alice",
        "request_id": "cmd:abc-123",
        "outcome": Outcome.PENDING,
        "message": None,
    }
    defaults.update(overrides)
    return DeviceEvent(**defaults)


def _make_app(ring: DeviceEventRing) -> FastAPI:
    from src.api.routers.device_event_routes import router as device_event_router

    app = sign_in(FastAPI())
    app.add_exception_handler(ApiError, api_error_handler)
    parent = APIRouter(prefix="/api/v1/devices", tags=["Devices"])
    parent.include_router(device_event_router)
    app.include_router(parent)
    app.dependency_overrides[get_device_event_ring] = lambda: ring
    return app


class TestGetDeviceEvents:
    def test_empty_ring_returns_empty_list(self) -> None:
        ring = DeviceEventRing(capacity=10)
        client = TestClient(_make_app(ring))
        response = client.get("/api/v1/devices/AA:BB:CC:DD:EE:FF/events")
        assert response.status_code == 200
        data = response.json()["data"]
        assert data["items"] == []
        assert data["totalCount"] == 0

    def test_returns_events_for_device(self) -> None:
        ring = DeviceEventRing(capacity=10)
        ring.append(_make_event(device_id="AA:BB:CC:DD:EE:FF"))
        ring.append(_make_event(device_id="BB:CC:DD:EE:FF:00"))  # different device
        ring.append(_make_event(device_id="AA:BB:CC:DD:EE:FF"))
        client = TestClient(_make_app(ring))
        response = client.get("/api/v1/devices/AA:BB:CC:DD:EE:FF/events")
        assert response.status_code == 200
        items = response.json()["data"]["items"]
        assert len(items) == 2
        for item in items:
            assert item["deviceId"] == "AA:BB:CC:DD:EE:FF"

    def test_filter_by_event_kind(self) -> None:
        ring = DeviceEventRing(capacity=10)
        ring.append(_make_event(event_kind=EventKind.COMMAND_ISSUED))
        ring.append(_make_event(event_kind=EventKind.REPORTED_DRIFT))
        client = TestClient(_make_app(ring))
        response = client.get("/api/v1/devices/AA:BB:CC:DD:EE:FF/events?eventKind=reported_drift")
        assert response.status_code == 200
        items = response.json()["data"]["items"]
        assert len(items) == 1
        assert items[0]["eventKind"] == "reported_drift"

    def test_filter_by_source_kind(self) -> None:
        ring = DeviceEventRing(capacity=10)
        ring.append(
            _make_event(
                source_kind=SourceKind.OPERATOR,
                source_subsystem=SourceSubsystem.FLEET_WIZARD,
                source_actor="alice",
            )
        )
        ring.append(
            _make_event(
                source_kind=SourceKind.SYNC,
                source_subsystem=SourceSubsystem.TWIN_WINS,
                source_actor=None,
            )
        )
        client = TestClient(_make_app(ring))
        response = client.get("/api/v1/devices/AA:BB:CC:DD:EE:FF/events?sourceKind=sync")
        items = response.json()["data"]["items"]
        assert len(items) == 1
        assert items[0]["sourceKind"] == "sync"

    def test_filter_by_source_subsystem(self) -> None:
        ring = DeviceEventRing(capacity=10)
        ring.append(
            _make_event(
                source_kind=SourceKind.OPERATOR,
                source_subsystem=SourceSubsystem.FLEET_WIZARD,
            )
        )
        ring.append(
            _make_event(
                source_kind=SourceKind.OPERATOR,
                source_subsystem=SourceSubsystem.IDENTIFY,
            )
        )
        client = TestClient(_make_app(ring))
        response = client.get("/api/v1/devices/AA:BB:CC:DD:EE:FF/events?sourceSubsystem=operator.identify")
        items = response.json()["data"]["items"]
        assert len(items) == 1
        assert items[0]["sourceSubsystem"] == "operator.identify"

    def test_limit_param(self) -> None:
        ring = DeviceEventRing(capacity=10)
        for _ in range(5):
            ring.append(_make_event())
        client = TestClient(_make_app(ring))
        response = client.get("/api/v1/devices/AA:BB:CC:DD:EE:FF/events?limit=2")
        items = response.json()["data"]["items"]
        assert len(items) == 2

    def test_has_more_false_when_all_events_returned(self) -> None:
        ring = DeviceEventRing(capacity=200)
        for _ in range(5):
            ring.append(_make_event())
        client = TestClient(_make_app(ring))
        response = client.get("/api/v1/devices/AA:BB:CC:DD:EE:FF/events?limit=100")
        body = response.json()["data"]
        assert body["hasMore"] is False
        assert len(body["items"]) == 5

    def test_has_more_true_when_more_events_exist(self) -> None:
        ring = DeviceEventRing(capacity=200)
        for _ in range(150):
            ring.append(_make_event())
        client = TestClient(_make_app(ring))
        response = client.get("/api/v1/devices/AA:BB:CC:DD:EE:FF/events?limit=50")
        body = response.json()["data"]
        assert body["hasMore"] is True
        assert len(body["items"]) == 50

    def test_filter_returns_up_to_limit_when_matching_events_exist_past_limit(
        self,
    ) -> None:
        """Post-filter is applied before limit; 12 matching events in a ring of
        15 total with limit=10 should return 10 items, not fewer."""
        ring = DeviceEventRing(capacity=50)
        for _ in range(5):
            ring.append(
                _make_event(
                    source_kind=SourceKind.OPERATOR,
                    source_subsystem=SourceSubsystem.PROPERTIES_PAGE,
                )
            )
        for _ in range(3):
            ring.append(
                _make_event(
                    source_kind=SourceKind.SYNC,
                    source_subsystem=SourceSubsystem.TWIN_WINS,
                )
            )
        for _ in range(7):
            ring.append(
                _make_event(
                    source_kind=SourceKind.OPERATOR,
                    source_subsystem=SourceSubsystem.PROPERTIES_PAGE,
                )
            )
        client = TestClient(_make_app(ring))
        response = client.get(
            "/api/v1/devices/AA:BB:CC:DD:EE:FF/events" "?limit=10&sourceSubsystem=operator.properties_page"
        )
        assert response.status_code == 200
        body = response.json()["data"]
        items = body["items"]
        assert len(items) == 10, f"Expected 10 (12 match in ring of 15), got {len(items)}"
        assert all(item["sourceSubsystem"] == "operator.properties_page" for item in items)

    def test_503_when_ring_missing(self) -> None:
        """ApiError(503) is raised when app.state.device_event_ring is unset."""
        app = sign_in(FastAPI())
        app.add_exception_handler(ApiError, api_error_handler)
        from src.api.routers.device_event_routes import router as device_event_router

        parent = APIRouter(prefix="/api/v1/devices", tags=["Devices"])
        parent.include_router(device_event_router)
        app.include_router(parent)

        client = TestClient(app, raise_server_exceptions=False)
        response = client.get("/api/v1/devices/AA:BB/events")
        assert response.status_code == 503


class TestGetDeviceCommands:
    """``GET /api/v1/devices/{id}/commands`` returns Commands targeting one device."""

    @staticmethod
    def _make_app_with_cmd_ring(
        evt_ring: DeviceEventRing,
        cmd_ring: Any,
    ) -> FastAPI:
        from src.api.dependencies import get_command_ring
        from src.api.routers.device_event_routes import router as device_event_router

        app = sign_in(FastAPI())
        app.add_exception_handler(ApiError, api_error_handler)
        parent = APIRouter(prefix="/api/v1/devices", tags=["Devices"])
        parent.include_router(device_event_router)
        app.include_router(parent)
        app.dependency_overrides[get_device_event_ring] = lambda: evt_ring
        app.dependency_overrides[get_command_ring] = lambda: cmd_ring
        return app

    def test_returns_commands_targeting_device(self) -> None:
        from src.core.devices.use_cases.commands.command import Command
        from src.core.observability.use_cases.command_ring import CommandRing
        from src.core.observability.use_cases.event_kind import (
            CancellationContract,
            CommandKind,
            CommandStatus,
        )

        cmd_ring = CommandRing(capacity=10)
        # Command targeting our device.
        cmd_ring.append(
            Command(
                command_id=uuid4(),
                created_at=datetime.now(UTC),
                finished_at=None,
                kind=CommandKind.FLEET_SET_PROPERTIES,
                source_kind=SourceKind.OPERATOR,
                source_subsystem=SourceSubsystem.FLEET_WIZARD,
                source_actor="alice",
                target_set=("AA:BB:CC:DD:EE:FF", "BB:CC:DD:EE:FF:00"),
                parameters={},
                status=CommandStatus.IN_PROGRESS,
                cancellation_contract=CancellationContract.SOFT_TICK,
                message=None,
            )
        )
        # Command targeting a different device only — should be excluded.
        cmd_ring.append(
            Command(
                command_id=uuid4(),
                created_at=datetime.now(UTC),
                finished_at=None,
                kind=CommandKind.SET_PROPERTY,
                source_kind=SourceKind.OPERATOR,
                source_subsystem=SourceSubsystem.PROPERTIES_PAGE,
                source_actor="alice",
                target_set=("CC:DD:EE:FF:00:11",),
                parameters={},
                status=CommandStatus.PENDING,
                cancellation_contract=CancellationContract.IMMEDIATE,
                message=None,
            )
        )
        evt_ring = DeviceEventRing(capacity=10)
        client = TestClient(self._make_app_with_cmd_ring(evt_ring, cmd_ring))
        response = client.get("/api/v1/devices/AA:BB:CC:DD:EE:FF/commands")
        assert response.status_code == 200
        items = response.json()["data"]["items"]
        assert len(items) == 1
        assert "AA:BB:CC:DD:EE:FF" in items[0]["targetSet"]

    def test_empty_when_no_matching_commands(self) -> None:
        from src.core.observability.use_cases.command_ring import CommandRing

        cmd_ring = CommandRing(capacity=10)
        evt_ring = DeviceEventRing(capacity=10)
        client = TestClient(self._make_app_with_cmd_ring(evt_ring, cmd_ring))
        response = client.get("/api/v1/devices/AA:BB:CC:DD:EE:FF/commands")
        assert response.status_code == 200
        data = response.json()["data"]
        assert data["items"] == []
        assert data["totalCount"] == 0

    def test_limit_param(self) -> None:
        from src.core.devices.use_cases.commands.command import Command
        from src.core.observability.use_cases.command_ring import CommandRing
        from src.core.observability.use_cases.event_kind import (
            CancellationContract,
            CommandKind,
            CommandStatus,
        )

        cmd_ring = CommandRing(capacity=10)
        for _ in range(5):
            cmd_ring.append(
                Command(
                    command_id=uuid4(),
                    created_at=datetime.now(UTC),
                    finished_at=None,
                    kind=CommandKind.FLEET_SET_PROPERTIES,
                    source_kind=SourceKind.OPERATOR,
                    source_subsystem=SourceSubsystem.FLEET_WIZARD,
                    source_actor="alice",
                    target_set=("AA:BB:CC:DD:EE:FF",),
                    parameters={},
                    status=CommandStatus.PENDING,
                    cancellation_contract=CancellationContract.SOFT_TICK,
                    message=None,
                )
            )
        evt_ring = DeviceEventRing(capacity=10)
        client = TestClient(self._make_app_with_cmd_ring(evt_ring, cmd_ring))
        response = client.get("/api/v1/devices/AA:BB:CC:DD:EE:FF/commands?limit=2")
        items = response.json()["data"]["items"]
        assert len(items) == 2
