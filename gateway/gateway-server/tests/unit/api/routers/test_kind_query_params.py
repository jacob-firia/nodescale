# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The monitoring routes' open ``kind`` query param, over a kind a pack might register.

``kind`` names a registered device kind and folds onto the ``role`` filter as
that kind's role, so ``kind=X`` filters as naming X's role does. It is checked
at run time against the kind table: an unknown kind answers 422 naming the
valid ones, and no closed OpenAPI pattern holds the list, so a pack's kind
reaches the API with no core edit. The probe kind's name differs from its
role's on purpose: a fold that passed the kind through unchanged would still
pass a test whose kind and role share a name.
"""

from __future__ import annotations

from typing import TYPE_CHECKING
from unittest.mock import MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from src.api.dependencies import get_monitoring_service, get_node_registry
from src.api.routers.monitoring_routes import _ensure_valid_kind, build_dashboard_router
from src.api.routers.monitoring_routes import router as monitoring_router
from src.core.devices.rules import device_classification as dc
from src.core.devices.rules.device_classification import CORE_DEVICE_KINDS, DeviceKind, KindFlag
from src.core.devices.schemas.monitoring_responses import DashboardStatsResponse, SystemMetricsResponse
from src.infrastructure.errors import ApiError, api_error_handler
from src.infrastructure.store.dependencies import get_store
from tests._signed_in import sign_in

if TYPE_CHECKING:
    from collections.abc import Iterator

pytestmark = pytest.mark.unit

#: A pack's kind whose role is the reference application's, under another name.
PROBE = DeviceKind("soil_probe", "envsensor", 10, flag=KindFlag("is_soil_probe", "Filter by soil probe", "probe"))


@pytest.fixture(autouse=True)
def probe_kinds(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """The core's kinds and the probe, with the discriminators cached from them dropped either side."""
    monkeypatch.setattr(dc, "_device_kinds", {k.kind: k for k in (*CORE_DEVICE_KINDS, PROBE)})
    dc.classification_kind_discriminators.cache_clear()
    dc.device_kind_discriminators.cache_clear()
    yield
    dc.classification_kind_discriminators.cache_clear()
    dc.device_kind_discriminators.cache_clear()


def _monitoring_app() -> tuple[FastAPI, MagicMock]:
    service = MagicMock()
    # The route serializes through its response model, so the stub returns a real one.
    service.dashboard_at.return_value = DashboardStatsResponse(
        total_nodes=0,
        online_nodes=0,
        offline_nodes=0,
        active_alarms=0,
        alarms_by_severity={},
        system_metrics=SystemMetricsResponse(cpu_usage=0.0, memory_usage=0.0, disk_usage=0.0),
    )
    app = sign_in(FastAPI())
    app.add_exception_handler(ApiError, api_error_handler)
    app.include_router(monitoring_router)
    app.include_router(build_dashboard_router())
    app.dependency_overrides[get_monitoring_service] = lambda: service
    for dep in (get_node_registry, get_store):
        app.dependency_overrides[dep] = lambda: MagicMock()
    return app, service


def _get(path: str) -> tuple[int, str, MagicMock]:
    app, service = _monitoring_app()
    resp = TestClient(app, raise_server_exceptions=False).get(path)
    return resp.status_code, resp.text, service


def test_a_registered_kind_or_none_is_valid() -> None:
    _ensure_valid_kind(None)
    _ensure_valid_kind("soil_probe")


def test_an_unknown_kind_is_refused_naming_the_valid_ones() -> None:
    with pytest.raises(ApiError) as excinfo:
        _ensure_valid_kind("banana")
    assert excinfo.value.status == 422
    assert "soil_probe" in (excinfo.value.detail or "")


def test_the_dashboard_folds_a_kind_onto_its_role() -> None:
    """`kind` reaches the service translated into the kind's role, the kind filters unset."""
    status, text, service = _get("/api/v1/monitoring/dashboard?kind=soil_probe")

    assert status == 200, text
    service.dashboard_fleet_part.assert_called_once_with({}, "envsensor")


def test_the_dashboard_passes_role_through_when_kind_is_absent() -> None:
    status, text, service = _get("/api/v1/monitoring/dashboard?role=!envsensor")

    assert status == 200, text
    service.dashboard_fleet_part.assert_called_once_with({}, "!envsensor")


def test_the_dashboard_kind_booleans_reach_the_service_by_kind_name() -> None:
    """A flagged kind's boolean rides beside `role`, not instead of it."""
    status, text, service = _get("/api/v1/monitoring/dashboard?isSoilProbe=false")

    assert status == 200, text
    service.dashboard_fleet_part.assert_called_once_with({"soil_probe": False}, None)


def test_an_unknown_kind_answers_422_naming_the_valid_kinds() -> None:
    status, text, _ = _get("/api/v1/monitoring/dashboard?kind=banana")

    assert status == 422, text
    assert "soil_probe" in text
