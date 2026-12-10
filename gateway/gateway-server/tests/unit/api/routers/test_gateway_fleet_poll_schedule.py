# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for the poll-schedule route: each mesh's poll cycle, read at one moment.

Its job is one coherent snapshot: each mesh's reply count, cycle anchor and
predicted next start, all read in the same breath against the gateway's own
clock. Two reads would let a panel show its count from one moment and its
countdown from another, which is the failure this endpoint exists to remove.
Each mesh is polled on its own cadence, so each has its own cycle and nothing
is added across them.
"""

from __future__ import annotations

import pytest
from fastapi import APIRouter, FastAPI
from fastapi.testclient import TestClient

from src.api.dependencies import get_current_user, get_mesh_service
from src.infrastructure.errors import ApiError, api_error_handler
from src.mesh.mesh_sweep import MeshReport, PollCycle
from tests._signed_in import sign_in

pytestmark = pytest.mark.unit


_IDLE = PollCycle(
    started_at=None,
    next_cycle_at=None,
    replies=0,
    targets=0,
    completed_replies=0,
    completed_targets=0,
    period_sec=None,
    in_progress=False,
)


def _report(mesh: str, cycle: PollCycle) -> MeshReport:
    return MeshReport(
        mesh=mesh,
        technology="thread" if mesh == "2p4ghz" else "wisun",
        node_macs=(),
        online=0,
        polling_interval=5.0,
        last_cycle_at=None,
        stall_cycles=0,
        stall_seconds=None,
        no_route_since=None,
        poll_success_pct=None,
        last_response_at=None,
        tx_wedged=None,
        cycle=cycle,
    )


class _FakeMesh:
    def __init__(self, cycles: dict[str, PollCycle]) -> None:
        self._reports = [_report(mesh, cycle) for mesh, cycle in cycles.items()]

    def mesh_reports(self) -> list[MeshReport]:
        return self._reports


def _client(cycles: dict[str, PollCycle]) -> TestClient:
    from src.api.routers.gateway_mesh_routes import router as mesh_router

    app = sign_in(FastAPI())
    app.add_exception_handler(ApiError, api_error_handler)
    gateway_router = APIRouter(prefix="/api/v1/gateway", tags=["Gateway"])
    gateway_router.include_router(mesh_router)
    app.include_router(gateway_router)
    app.dependency_overrides[get_mesh_service] = lambda: _FakeMesh(cycles)
    # A read: the lowest role passes it.
    app.dependency_overrides[get_current_user] = lambda: {"username": "viewer", "role": "viewer"}
    return TestClient(app)


def _get_all(cycles: dict[str, PollCycle]) -> dict:
    response = _client(cycles).get("/api/v1/gateway/poll-schedule")
    assert response.status_code == 200
    return response.json()["data"]


def _get(cycle: PollCycle) -> dict:
    """The one mesh's schedule, on a gateway running one mesh."""
    data = _get_all({"subghz": cycle})
    assert data["serverNow"] is not None
    (mesh,) = data["meshes"]
    assert (mesh["mesh"], mesh["protocol"]) == ("subghz", "wisun")
    return mesh


class TestFleetPollScheduleRoute:
    def test_reports_a_cycle_in_progress(self) -> None:
        data = _get(
            PollCycle(
                started_at=1_780_000_000.0,
                next_cycle_at=1_780_000_050.0,
                replies=38,
                targets=102,
                completed_replies=99,
                completed_targets=102,
                period_sec=50.0,
                in_progress=True,
            )
        )

        assert data["pollReplies"] == 38
        # The one bit a client cannot reconstruct from the counts: whether
        # 38/102 is a sweep still filling or a cycle that ended short.
        assert data["sweepInProgress"] is True
        assert data["pollTargets"] == 102
        # The mid-sweep count and the number a colour grades are separate on
        # the wire, so a client cannot accidentally grade the one that is still
        # filling. 38/102 is 37%; 99/102 is 97%; only one of those is a verdict
        # about the fleet.
        assert data["completedReplies"] == 99
        assert data["completedTargets"] == 102
        assert data["measuredPeriodSec"] == 50.0
        assert data["cycleStartedAt"] is not None
        assert data["nextCycleAt"] is not None

    def test_a_gateway_that_has_never_polled_reports_an_empty_cycle(self) -> None:
        """A real state at startup, not an error: nothing has been asked yet.

        `serverNow` is still present (``_get`` checks it) -- a client needs its
        clock offset before it has anything to count down.
        """
        data = _get(
            PollCycle(
                started_at=None,
                next_cycle_at=None,
                replies=0,
                targets=0,
                completed_replies=0,
                completed_targets=0,
                period_sec=None,
                in_progress=False,
            )
        )

        assert data["pollReplies"] == 0
        assert data["pollTargets"] == 0
        assert data["sweepInProgress"] is False
        assert data["cycleStartedAt"] is None
        assert data["nextCycleAt"] is None
        assert data["measuredPeriodSec"] is None

    def test_an_unknown_period_yields_no_predicted_start(self) -> None:
        """Counts without a countdown, rather than a countdown to a made-up time."""
        data = _get(
            PollCycle(
                started_at=1_780_000_000.0,
                next_cycle_at=None,
                replies=4,
                targets=9,
                completed_replies=8,
                completed_targets=9,
                period_sec=None,
                in_progress=True,
            )
        )

        assert data["cycleStartedAt"] is not None
        assert data["nextCycleAt"] is None
        assert data["pollReplies"] == 4


class TestEachMeshHasItsOwnCycle:
    def test_two_meshes_are_reported_side_by_side_not_summed(self) -> None:
        sweeping = PollCycle(
            started_at=1_780_000_000.0,
            next_cycle_at=1_780_000_050.0,
            replies=38,
            targets=102,
            completed_replies=99,
            completed_targets=102,
            period_sec=50.0,
            in_progress=True,
        )

        data = _get_all({"subghz": sweeping, "2p4ghz": _IDLE})

        assert [(m["mesh"], m["protocol"], m["pollReplies"], m["completedTargets"]) for m in data["meshes"]] == [
            ("subghz", "wisun", 38, 102),
            ("2p4ghz", "thread", 0, 0),
        ]
        assert [m["sweepInProgress"] for m in data["meshes"]] == [True, False]

    def test_a_gateway_running_no_mesh_reports_none(self) -> None:
        data = _get_all({})

        assert data["meshes"] == []
        assert data["serverNow"] is not None
