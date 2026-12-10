# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for POST /api/v1/dev/wsbrd, the mock-mode radio control."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from fastapi import APIRouter, FastAPI
from fastapi.testclient import TestClient

from src.api.dependencies import get_wsbrd_fake_radio
from src.api.dependencies.auth_deps import get_current_user
from src.infrastructure.errors import ApiError, api_error_handler
from src.infrastructure.providers.gateway.wsbrd_files import WsbrdFileReader
from src.infrastructure.rcp.fake_wsbrd_radio import FakeWsbrdRadio

if TYPE_CHECKING:
    from pathlib import Path

pytestmark = pytest.mark.unit


@pytest.fixture
def fake(tmp_path: Path) -> FakeWsbrdRadio:
    (tmp_path / "config").mkdir()
    (tmp_path / "storage").mkdir()
    (tmp_path / "config" / "wsbrd.conf").write_text("network_name = Lab-Net-3\nsize = MEDIUM\n")
    radio = FakeWsbrdRadio(WsbrdFileReader(tmp_path / "config", tmp_path / "storage"), tmp_path / "storage")
    radio.start_from_config()
    return radio


def _client(fake: FakeWsbrdRadio) -> TestClient:
    from src.api.routers.dev_wsbrd_routes import router as dev_wsbrd_router

    app = FastAPI()
    app.add_exception_handler(ApiError, api_error_handler)
    dev = APIRouter(prefix="/api/v1/dev")
    dev.include_router(dev_wsbrd_router)
    app.include_router(dev)
    app.dependency_overrides[get_wsbrd_fake_radio] = lambda: fake
    # The route declares the owner role; sign an owner in.
    app.dependency_overrides[get_current_user] = lambda: {"username": "dev", "role": "owner"}
    return TestClient(app)


def test_an_empty_body_reports_the_state(fake: FakeWsbrdRadio) -> None:
    response = _client(fake).post("/api/v1/dev/wsbrd", json={})
    assert response.status_code == 200
    assert response.json()["data"] == {
        "status": "running",
        "dbus": True,
        "runningName": "Lab-Net-3",
        "runningSize": "MEDIUM",
        "restartCount": 0,
        "storedName": "Lab-Net-3",
        "refuseSize": None,
        "refuseName": None,
    }


def test_sets_the_values_given_and_keeps_the_rest(fake: FakeWsbrdRadio) -> None:
    data = _client(fake).post("/api/v1/dev/wsbrd", json={"runningSize": "LARGE", "restartCount": 3}).json()["data"]
    assert data["runningSize"] == "LARGE"
    assert data["restartCount"] == 3
    assert data["runningName"] == "Lab-Net-3"


def test_a_null_running_value_is_a_property_wsbrd_does_not_expose(fake: FakeWsbrdRadio) -> None:
    data = _client(fake).post("/api/v1/dev/wsbrd", json={"runningSize": None}).json()["data"]
    assert data["runningSize"] is None


def test_stored_name_is_written_then_the_radio_restarts_on_the_config(fake: FakeWsbrdRadio) -> None:
    data = (
        _client(fake).post("/api/v1/dev/wsbrd", json={"storedName": "Lab-Net-1", "startFromConfig": True}).json()["data"]
    )
    assert data["storedName"] == "Lab-Net-1"
    assert data["status"] == "restarting"
    assert data["restartCount"] == 1


def test_an_empty_stored_name_removes_br_info(fake: FakeWsbrdRadio) -> None:
    assert _client(fake).post("/api/v1/dev/wsbrd", json={"storedName": ""}).json()["data"]["storedName"] is None


def test_an_unknown_status_is_refused(fake: FakeWsbrdRadio) -> None:
    assert _client(fake).post("/api/v1/dev/wsbrd", json={"status": "sleeping"}).status_code == 422


def test_refuse_size_is_set_and_cleared(fake: FakeWsbrdRadio) -> None:
    client = _client(fake)
    assert client.post("/api/v1/dev/wsbrd", json={"refuseSize": "LARGE"}).json()["data"]["refuseSize"] == "LARGE"
    assert fake.refuse_size == "LARGE"
    assert client.post("/api/v1/dev/wsbrd", json={"refuseSize": None}).json()["data"]["refuseSize"] is None


def test_refuse_name_is_set_and_cleared(fake: FakeWsbrdRadio) -> None:
    client = _client(fake)
    assert client.post("/api/v1/dev/wsbrd", json={"refuseName": "Lab-Net-4"}).json()["data"]["refuseName"] == "Lab-Net-4"
    assert fake.refuse_name == "Lab-Net-4"
    assert client.post("/api/v1/dev/wsbrd", json={"refuseName": None}).json()["data"]["refuseName"] is None
