# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""POST /api/v1/nodes/{node_id}/commission takes the product's request model.

A pack adds what its commissioning wizard sends with the last step through a
subclass of the request in the ``commission_node`` slot; a probe pack
stands in for one here, with a stubbed node service.
"""

from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any, Optional
from unittest.mock import MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import Field

from src.api.dependencies import get_node_service
from src.api.dependencies.node_deps import get_device_commissioned_hooks
from src.api.routers.node_routes_device import build_commission_router
from src.api.schemas.node_requests import CommissionNodeRequest as CoreCommissionNodeRequest
from tests._signed_in import sign_in

pytestmark = pytest.mark.unit

_PATH = "/api/v1/nodes/node-1/commission"


class CommissionNodeRequest(CoreCommissionNodeRequest):
    """A pack's commissioning request: the core's, plus a probe's zero offset.

    Named as the core's model is, as a pack's slot model must be.
    """

    probe_offset_c: Optional[float] = Field(None, ge=-5, le=5, description="Probe zero offset (°C)")


_PROBE = SimpleNamespace(id="probe", response_models={"commission_node": CommissionNodeRequest})


def _app(packs: tuple[Any, ...] = ()) -> tuple[FastAPI, MagicMock]:
    service = MagicMock()
    service.commission_node_complete.return_value = datetime(2026, 1, 1, tzinfo=UTC)
    app = sign_in(FastAPI())
    app.include_router(build_commission_router(packs), prefix="/api/v1/nodes", tags=["Nodes"])
    app.dependency_overrides[get_node_service] = lambda: service
    app.dependency_overrides[get_device_commissioned_hooks] = lambda: ()
    return app, service


def _request_schema(app: FastAPI) -> dict[str, Any]:
    return app.openapi()["components"]["schemas"]["CommissionNodeRequest"]


def test_the_core_request_documents_no_pack_field() -> None:
    app, _ = _app()
    assert "probeOffsetC" not in _request_schema(app)["properties"]


def test_a_pack_model_documents_its_fields_under_the_core_name() -> None:
    app, _ = _app((_PROBE,))
    schema = _request_schema(app)
    assert schema["properties"]["probeOffsetC"]["description"] == "Probe zero offset (°C)"
    assert {"userId", "deviceName"} <= set(schema["properties"])


def test_a_pack_model_validates_its_fields() -> None:
    app, service = _app((_PROBE,))
    resp = TestClient(app).post(_PATH, json={"probeOffsetC": 9})
    assert resp.status_code == 422, resp.text
    service.commission_node_complete.assert_not_called()


def test_the_route_commissions_with_the_pack_model() -> None:
    app, service = _app((_PROBE,))
    resp = TestClient(app).post(_PATH, json={"userId": "alice", "probeOffsetC": 0.5})
    assert resp.status_code == 200, resp.text
    kwargs = service.commission_node_complete.call_args.kwargs
    assert kwargs["node_id"] == "node-1"
    assert kwargs["commissioned_by"] == "alice"
    # What the pack's model adds, and only that, is the readings.
    assert kwargs["readings"] == {"probe_offset_c": 0.5}


def test_the_core_request_hands_over_no_readings() -> None:
    app, service = _app()
    resp = TestClient(app).post(_PATH, json={"userId": "alice", "deviceName": "Probe A"})
    assert resp.status_code == 200, resp.text
    kwargs = service.commission_node_complete.call_args.kwargs
    assert kwargs["device_name"] == "Probe A"
    assert kwargs["readings"] == {}
