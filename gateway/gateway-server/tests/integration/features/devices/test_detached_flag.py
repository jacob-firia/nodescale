# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""A node's detached flag, end to end on the reference application's mock fleet.

An operator detaches a node from the node's config page; the gateway stores
the flag on the node's config. Every surface reads it from one of these
routes: the node list, the node detail and the device view models,
listed and one at a time (the reference console's device header reads the
last). These tests hold them to one answer, with the view-model cache on and
off, on the read straight after the toggle and after the toggle back.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import pytest

from src.simulation.mock.scenarios.factory import NodeFactory
from tests.e2e._harness import E2EHarness

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]

NODE = "tst_node-6"  # demo_default's nominal environmental sensor
ROUTES = ("list", "detail", "view models", "view model")


@pytest.fixture(params=["cache on", "cache off"])
async def either_cache(request: pytest.FixtureRequest) -> AsyncIterator[E2EHarness]:
    """The reference application, its view models served from the cache or built per read."""
    import src.composition.demo

    NodeFactory.compose(packs=[])
    try:
        harness = E2EHarness(use_test_clock=True, scenario="demo_default", app_factory=src.composition.demo.create_app)
        await harness.start()
        try:
            await harness.advertise()
            await harness.poll()
            await harness.poll()
            if request.param == "cache off":
                resp = await harness.client.patch(
                    "/api/v1/gateway/settings/cache", json={"viewModelCacheEnabled": False}
                )
                assert resp.status_code == 200, resp.text
            yield harness
        finally:
            await harness.shutdown()
    finally:
        NodeFactory.reset_templates()


async def _get(harness: E2EHarness, path: str, **params: Any) -> Any:
    resp = await harness.client.get(path, params=params)
    assert resp.status_code == 200, resp.text
    return resp.json()["data"]


async def _detached(harness: E2EHarness, wp: str) -> tuple[bool, bool, bool, bool]:
    """The node's detached flag from every route, in the order of ``ROUTES``."""
    rows = (await _get(harness, "/api/v1/nodes", limit=200))["items"]
    listed = next(row["isDetached"] for row in rows if row["id"] == wp)
    vms = (await _get(harness, "/api/v1/devices/view-models", pageSize=200))["items"]
    in_vms = next(vm["isDetached"] for vm in vms if vm.get("id") == wp)
    detail = await _get(harness, f"/api/v1/nodes/{wp}")
    one = await _get(harness, f"/api/v1/devices/{wp}/view-model")
    return listed, detail["isDetached"], in_vms, one["isDetached"]


async def _toggle(harness: E2EHarness, wp: str, *, detached: bool) -> None:
    resp = await harness.client.patch(f"/api/v1/nodes/{wp}/detached", json={"isDetached": detached})
    assert resp.status_code == 200, resp.text


async def test_every_route_reads_the_flag_on_the_read_after_the_toggle(either_cache: E2EHarness) -> None:
    harness = either_cache
    wp = harness.node_id_for(NODE)
    assert await _detached(harness, wp) == (False,) * len(ROUTES)

    await _toggle(harness, wp, detached=True)
    assert await _detached(harness, wp) == (True,) * len(ROUTES), dict(
        zip(ROUTES, await _detached(harness, wp), strict=True)
    )

    await _toggle(harness, wp, detached=False)
    assert await _detached(harness, wp) == (False,) * len(ROUTES)


async def test_the_flag_survives_the_next_poll(either_cache: E2EHarness) -> None:
    harness = either_cache
    wp = harness.node_id_for(NODE)
    await _toggle(harness, wp, detached=True)
    await harness.poll()
    assert await _detached(harness, wp) == (True,) * len(ROUTES)
