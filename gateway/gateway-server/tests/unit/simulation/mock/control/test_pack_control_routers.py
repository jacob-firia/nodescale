# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""A pack's mock control routes, mounted by the control plane beside the core's."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest
from fastapi import APIRouter
from httpx import ASGITransport, AsyncClient

from src.composition.errors import PackConflictError
from src.simulation.mock.control.server import create_control_app
from src.simulation.mock.network import MockNetwork
from src.simulation.mock.scenarios.factory import NodeFactory

pytestmark = pytest.mark.unit

probe_router = APIRouter(prefix="/probe")


@probe_router.get("/ping")
async def _ping() -> dict[str, str]:
    return {"probe": "pong"}


clashing_router = APIRouter()


@clashing_router.get("/status")
async def _status() -> dict[str, str]:
    return {"probe": "status"}


def _pack(*routers: APIRouter) -> Any:
    return SimpleNamespace(
        id="probe", mock_templates={}, mock_scenarios=None, mock_verbs={}, mock_control_routers=routers
    )


@pytest.fixture(autouse=True)
def _restore_composition() -> Any:
    yield
    NodeFactory.compose(packs=[])


async def _get(path: str) -> int:
    app = create_control_app(MockNetwork())
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://control") as client:
        return (await client.get(path)).status_code


@pytest.mark.asyncio
async def test_a_composed_packs_route_is_served() -> None:
    NodeFactory.compose(packs=[_pack(probe_router)])

    assert await _get("/probe/ping") == 200


@pytest.mark.asyncio
async def test_the_next_product_does_not_keep_it() -> None:
    NodeFactory.compose(packs=[_pack(probe_router)])
    NodeFactory.compose(packs=[])

    assert await _get("/probe/ping") == 404


def test_a_route_the_core_serves_stops_the_control_app() -> None:
    NodeFactory.compose(packs=[_pack(clashing_router)])

    with pytest.raises(PackConflictError, match="GET /status is mounted 2 times"):
        create_control_app(MockNetwork())
