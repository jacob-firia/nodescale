# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for the per-node poll-schedule route.

The route's job is to hand back one coherent snapshot: every field read in the
same breath, against the gateway's own clock. Anything that splits it -- two
reads, or a client subtracting these timestamps from its own clock -- puts two
moments of truth into one small panel, which is the failure this endpoint exists
to remove.
"""

from __future__ import annotations

from typing import Any

import pytest
from fastapi import APIRouter, FastAPI
from fastapi.testclient import TestClient

from src.api.dependencies import get_mesh_service
from src.core.devices.connectivity import NodeConnectivity
from src.core.devices.records import NodeConfig
from src.infrastructure.errors import ApiError, api_error_handler
from src.infrastructure.store import get_store
from src.infrastructure.store.store import Store
from tests._signed_in import sign_in

pytestmark = pytest.mark.unit


WP_ID = "node-001"
DEVICE_ID = "AA:BB:CC:DD:EE:01"


class _FakeNode:
    """Stands in for the transport twin, delegating to a real state machine.

    The connectivity object is the genuine article rather than a stub, so these
    tests exercise the same derivation the gateway does -- a hand-faked
    ``attempt_in_flight`` would assert the route's plumbing while quietly
    excusing it from the logic that matters.
    """

    def __init__(self, conn: NodeConnectivity) -> None:
        self._c = conn

    @property
    def online(self) -> bool:
        return self._c.online

    @property
    def last_response_time(self) -> float | None:
        return self._c.last_response_time

    @property
    def next_poll_at(self) -> float | None:
        return self._c.next_poll_at

    @property
    def effective_poll_interval_sec(self) -> float:
        return self._c.effective_poll_interval_sec

    @property
    def failed_polls(self) -> int:
        return self._c.failed_polls

    @property
    def max_failed_polls(self) -> int:
        return self._c.max_failed_polls

    @property
    def attempt_in_flight(self) -> bool:
        return self._c.attempt_in_flight

    @property
    def attempt_deadline_at(self) -> float | None:
        return self._c.attempt_deadline_at


class _FakeMesh:
    def __init__(self, node: Any = None) -> None:
        self._node = node

    def get_node(self, device_id: str) -> Any:
        return self._node


def _make_conn() -> NodeConnectivity:
    c = NodeConnectivity(mac=DEVICE_ID)
    c.apply_poll_schedule(
        max_failed_polls=3,
        poll_interval_sec=5,
        offline_retry_interval_sec=30,
        rpc_timeout_sec=10,
    )
    return c


def _make_app(*, store: Store, mesh: _FakeMesh) -> FastAPI:
    from src.api.routers.node_routes_poll_schedule import (
        router as wp_poll_schedule_router,
    )

    app = sign_in(FastAPI())
    app.add_exception_handler(ApiError, api_error_handler)
    nodes_router = APIRouter(prefix="/api/v1/nodes", tags=["Nodes"])
    nodes_router.include_router(wp_poll_schedule_router)
    app.include_router(nodes_router)

    app.dependency_overrides[get_store] = lambda: store
    app.dependency_overrides[get_mesh_service] = lambda: mesh

    @app.middleware("http")
    async def _request_id(request: Any, call_next: Any) -> Any:
        request.state.request_id = "test-req-id"
        return await call_next(request)

    return app


def _store_with(*configs: NodeConfig) -> Store:
    store = Store()
    store.register(NodeConfig, persistent=False)
    for cfg in configs:
        store.put(NodeConfig, cfg.node_id, cfg)
    return store


def _cfg() -> NodeConfig:
    return NodeConfig(node_id=WP_ID, device_id=DEVICE_ID, name="Row A1")


class TestPollScheduleReportsTheMeasuredSchedule:
    """End-to-end: the schedule the panel reads survives a property write.

    The countdown artifact was only ever visible through this route -- the
    connectivity unit tests pin the derivation, but this is the surface an
    operator's popover actually polls once a second.
    """

    def test_next_poll_at_reports_the_measured_estimate(self) -> None:
        conn = _make_conn()
        conn.stamp_cycle_period(57.0)
        conn.record_poll_attempt(from_sweep=True)
        conn.record_successful_response()

        app = _make_app(store=_store_with(_cfg()), mesh=_FakeMesh(_FakeNode(conn)))
        response = TestClient(app).get(f"/api/v1/nodes/{WP_ID}/poll-schedule")

        assert response.status_code == 200
        assert response.json()["data"]["nextPollAt"] is not None

    def test_an_out_of_band_poll_does_not_change_what_the_route_reports(self) -> None:
        """Setting a property dispatches an expedited poll; the schedule holds."""
        conn = _make_conn()
        conn.stamp_cycle_period(57.0)
        conn.record_poll_attempt(from_sweep=True)
        conn.record_successful_response()

        app = _make_app(store=_store_with(_cfg()), mesh=_FakeMesh(_FakeNode(conn)))
        client = TestClient(app)
        before = client.get(f"/api/v1/nodes/{WP_ID}/poll-schedule").json()["data"]

        # Exactly what set_device_properties -> expedited loop -> poll_node does.
        conn.record_poll_attempt()
        conn.record_successful_response()

        after = client.get(f"/api/v1/nodes/{WP_ID}/poll-schedule").json()["data"]

        assert after["nextPollAt"] == before["nextPollAt"]
        # ...while the contact stamp legitimately moves: the node really did answer.
        assert after["lastSeen"] >= before["lastSeen"]


class TestGetNodePollScheduleRoute:
    def test_returns_404_when_node_unknown(self) -> None:
        app = _make_app(store=_store_with(), mesh=_FakeMesh(None))
        response = TestClient(app).get("/api/v1/nodes/UNKNOWN/poll-schedule")

        assert response.status_code == 404
        assert response.json().get("type") == "urn:problem-type:node-not-found"

    def test_configured_but_unregistered_node_reports_nothing_scheduled(self) -> None:
        """A device added but never discovered is a real state, not an error.

        404-ing it would tell the caller the node does not exist, which is
        false and would blank a page that should be saying "not seen yet".
        """
        app = _make_app(store=_store_with(_cfg()), mesh=_FakeMesh(None))
        response = TestClient(app).get(f"/api/v1/nodes/{WP_ID}/poll-schedule")

        assert response.status_code == 200
        data = response.json()["data"]
        assert data["online"] is False
        assert data["nextPollAt"] is None
        assert data["attemptInFlight"] is False
        assert data["serverNow"] is not None

    def test_healthy_node_reports_its_anchor_and_cadence(self) -> None:
        conn = _make_conn()
        conn.record_poll_attempt()
        conn.record_successful_response()

        app = _make_app(store=_store_with(_cfg()), mesh=_FakeMesh(_FakeNode(conn)))
        response = TestClient(app).get(f"/api/v1/nodes/{WP_ID}/poll-schedule")

        assert response.status_code == 200
        data = response.json()["data"]
        assert data["online"] is True
        assert data["failedPolls"] == 0
        assert data["maxFailedPolls"] == 3
        assert data["pollIntervalSec"] == 5
        assert data["nextPollAt"] is not None
        assert data["lastSeen"] is not None
        # Resolved, so nothing is waiting on the radio.
        assert data["attemptInFlight"] is False
        assert data["attemptDeadlineAt"] is None

    def test_in_flight_attempt_is_reported_with_its_deadline(self) -> None:
        conn = _make_conn()
        conn.record_poll_attempt()  # sent, no verdict yet

        app = _make_app(store=_store_with(_cfg()), mesh=_FakeMesh(_FakeNode(conn)))
        response = TestClient(app).get(f"/api/v1/nodes/{WP_ID}/poll-schedule")

        data = response.json()["data"]
        assert data["attemptInFlight"] is True
        assert data["attemptDeadlineAt"] is not None

    def test_missed_polls_are_reported_before_the_node_goes_offline(self) -> None:
        """The amber rung of the ladder, which is the whole point of the widget."""
        conn = _make_conn()
        conn.record_poll_attempt()
        conn.record_successful_response()
        conn.record_poll_attempt()
        conn.record_failed_poll(max_failed_polls=3)

        app = _make_app(store=_store_with(_cfg()), mesh=_FakeMesh(_FakeNode(conn)))
        data = TestClient(app).get(f"/api/v1/nodes/{WP_ID}/poll-schedule").json()["data"]

        assert data["failedPolls"] == 1
        assert data["online"] is True
        assert data["attemptInFlight"] is False

    def test_offline_node_counts_down_on_the_retry_cadence(self) -> None:
        """An offline node is retried slowly; promising the fast cadence would lie."""
        conn = _make_conn()
        conn.record_poll_attempt()
        for _ in range(3):
            conn.record_failed_poll(max_failed_polls=3)

        app = _make_app(store=_store_with(_cfg()), mesh=_FakeMesh(_FakeNode(conn)))
        data = TestClient(app).get(f"/api/v1/nodes/{WP_ID}/poll-schedule").json()["data"]

        assert data["online"] is False
        assert data["failedPolls"] == 3
        assert data["pollIntervalSec"] == 30
