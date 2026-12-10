# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for POST /api/v1/dev/poll.

The route drives one mesh poll cycle and reports which nodes did not answer
it. That second half is what the frontend e2e harness needs: a CoAP poll can
time out under load, a timed-out node keeps its previous values, and a caller
that reads "the poll returned" as "my property landed" then asserts against
the pre-poll value. Per-node success lets the harness retry the one node it
cares about.

A node answered iff its ``response_count`` advanced across the cycle.
"""

from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from src.api.dependencies import get_mesh_service
from tests._signed_in import sign_in

pytestmark = pytest.mark.unit


def _make_app(mesh_service: Any) -> FastAPI:
    from src.api.routers.dev_routes import router as dev_router

    app = sign_in(FastAPI())
    app.include_router(dev_router)
    app.dependency_overrides[get_mesh_service] = lambda: mesh_service
    return app


def _node(mac: str, response_count: int) -> MagicMock:
    node = MagicMock()
    node.mac = mac
    node.response_count = response_count
    return node


def _mesh_service(before: list[MagicMock], after: list[MagicMock]) -> MagicMock:
    """Mesh service whose node view changes across the poll call."""
    service = MagicMock()
    snapshots = iter([before, after])
    service.get_discovered_nodes = MagicMock(side_effect=lambda: next(snapshots))
    service.poll_once = AsyncMock(return_value=len(before))
    return service


def test_every_node_answering_reports_none_unresponsive() -> None:
    client = TestClient(
        _make_app(
            _mesh_service(
                before=[_node("tst_node-1", 4), _node("tst_node-2", 4)],
                after=[_node("tst_node-1", 5), _node("tst_node-2", 5)],
            )
        )
    )

    body = client.post("/api/v1/dev/poll").json()

    assert body == {"success": True, "polled": 2, "unresponsive": []}


def test_a_node_whose_count_did_not_advance_is_unresponsive() -> None:
    client = TestClient(
        _make_app(
            _mesh_service(
                before=[_node("tst_node-1", 4), _node("tst_node-2", 9)],
                after=[_node("tst_node-1", 5), _node("tst_node-2", 9)],
            )
        )
    )

    body = client.post("/api/v1/dev/poll").json()

    assert body["unresponsive"] == ["tst_node-2"]


def test_a_node_that_registered_during_the_cycle_is_not_reported() -> None:
    """No prior count means nothing to conclude — reporting it would be a guess."""
    client = TestClient(
        _make_app(
            _mesh_service(
                before=[_node("tst_node-1", 4)],
                after=[_node("tst_node-1", 5), _node("tst_node-9", 0)],
            )
        )
    )

    body = client.post("/api/v1/dev/poll").json()

    assert body["unresponsive"] == []


def test_an_empty_fleet_polls_cleanly() -> None:
    client = TestClient(_make_app(_mesh_service(before=[], after=[])))

    body = client.post("/api/v1/dev/poll").json()

    assert body == {"success": True, "polled": 0, "unresponsive": []}
