# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The device list can be filtered by device kind.

The UI's "Type" select is a single control writing a single query parameter,
and the values it offers are the flagged kinds' short names. Aimed at one of
the kinds' independent booleans instead, it would send a word where the route
expects ``true``, and FastAPI would reject every selection with a 422
``bool_parsing`` error. To an operator the filter would simply do nothing.

These tests pin both halves — the short names are accepted and forwarded, and a
value outside the vocabulary is refused rather than silently ignored — over two
kinds a pack might register.
"""

from __future__ import annotations

from typing import Any
from unittest.mock import MagicMock

import pytest
from fastapi import APIRouter, FastAPI
from fastapi.testclient import TestClient

from src.api.dependencies import (
    get_alarm_registry,
    get_commands_manager,
    get_node_registry,
)
from src.core.devices.rules import device_classification as dc
from src.core.devices.rules.device_classification import CORE_DEVICE_KINDS, DeviceKind, KindFlag
from src.infrastructure.errors import ApiError, api_error_handler
from src.infrastructure.store import get_store
from tests._signed_in import sign_in

pytestmark = pytest.mark.unit


@pytest.fixture
def captured() -> dict[str, Any]:
    """Holds the ListDevicesQuery the route built, for inspection."""
    return {}


PROBE_KINDS = (
    DeviceKind("river_buoy", "buoy", 10, flag=KindFlag("is_river_buoy", "Filter by river buoy", "buoy")),
    DeviceKind("tide_gauge", "tide", 50, flag=KindFlag("is_tide_gauge", "Filter by tide gauge", "tide")),
)


@pytest.fixture
def client(captured: dict[str, Any], monkeypatch: pytest.MonkeyPatch) -> TestClient:
    """The list route, with the use case stubbed to record its query.

    Stubbed deliberately: what is under test here is the parameter contract
    between the UI and the route, not the filtering itself (which
    ``test_list_devices_device_type`` covers over real summaries).
    """
    from src.api.routers import node_routes_list
    from src.core.devices.schemas.node import NodeSummaryFlat
    from src.core.devices.use_cases.queries.list_devices import ListDevicesResult
    from src.infrastructure.errors.handler_registrations import register_domain_exception_handlers

    def _fake_list_devices(_store: Any, query: Any, **_kwargs: Any) -> ListDevicesResult:
        captured["query"] = query
        return ListDevicesResult(items=[], total_count=0, offset=0, limit=25)

    monkeypatch.setattr(node_routes_list, "list_devices", _fake_list_devices)
    # The route's kind filters are the registered kinds' when it is built.
    monkeypatch.setattr(dc, "_device_kinds", {k.kind: k for k in (*CORE_DEVICE_KINDS, *PROBE_KINDS)})

    app = sign_in(FastAPI())
    app.add_exception_handler(ApiError, api_error_handler)
    register_domain_exception_handlers(app)
    nodes = APIRouter(prefix="/api/v1/nodes")
    nodes.include_router(node_routes_list.build_node_list_router(NodeSummaryFlat))
    app.include_router(nodes)
    app.dependency_overrides[get_store] = lambda: MagicMock()
    app.dependency_overrides[get_alarm_registry] = lambda: MagicMock()
    app.dependency_overrides[get_node_registry] = lambda: MagicMock()
    app.dependency_overrides[get_commands_manager] = lambda: MagicMock()

    return TestClient(app, raise_server_exceptions=False)


@pytest.mark.parametrize("short_name", ["buoy", "tide"])
def test_every_ui_type_option_is_accepted(client: TestClient, captured: dict[str, Any], short_name: str) -> None:
    response = client.get("/api/v1/nodes/", params={"deviceType": short_name})

    assert response.status_code == 200, f"the Type filter's {short_name!r} option was rejected"
    assert captured["query"].device_type == short_name


def test_a_name_outside_the_vocabulary_is_refused(client: TestClient) -> None:
    # Better a loud 422 than a filter that quietly returns the whole fleet.
    response = client.get("/api/v1/nodes/", params={"deviceType": "toaster"})

    assert response.status_code == 422


def test_no_type_selection_leaves_the_filter_unset(client: TestClient, captured: dict[str, Any]) -> None:
    response = client.get("/api/v1/nodes/")

    assert response.status_code == 200
    assert captured["query"].device_type is None


def test_the_kind_booleans_still_work(client: TestClient, captured: dict[str, Any]) -> None:
    """deviceType is additive — the boolean form other callers use is untouched."""
    response = client.get("/api/v1/nodes/", params={"isTideGauge": "true", "isRiverBuoy": "false"})

    assert response.status_code == 200
    assert captured["query"].kind_filters == {"tide_gauge": True, "river_buoy": False}
    assert captured["query"].device_type is None
