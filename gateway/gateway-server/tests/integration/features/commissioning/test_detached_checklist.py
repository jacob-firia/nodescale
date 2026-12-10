# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""A set-up node's checklist while it is detached, end to end on the reference application's mock fleet.

Detaching a node stops delivery to it and clears its live sync records, but
leaves the operator's stored targets standing. A setting that had synced before
the node was detached is still set, so the node stays complete: its checklist
and its status do not fall back to Setup, on the read after the toggle, after
the next polls, or after it is attached again. Checked with the view-model
cache on and off, since the status rides on the cached view model.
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


@pytest.fixture(params=["cache on", "cache off"])
async def set_up(request: pytest.FixtureRequest) -> AsyncIterator[tuple[E2EHarness, str]]:
    """The demo fleet with NODE named, its sample interval synced and put in service."""
    import src.composition.demo

    NodeFactory.compose(packs=[])
    try:
        harness = E2EHarness(use_test_clock=True, scenario="demo_default", app_factory=src.composition.demo.create_app)
        await harness.start()
        try:
            await harness.advertise()
            await harness.poll()
            if request.param == "cache off":
                resp = await harness.client.patch(
                    "/api/v1/gateway/settings/cache", json={"viewModelCacheEnabled": False}
                )
                assert resp.status_code == 200, resp.text
            wp = harness.node_id_for(NODE)
            assert await harness.write_property(wp, "envsns.sample_interval", 30) == 200
            await harness.wait_for_sync(NODE, "envsns", "sample_interval", "synced")
            resp = await harness.client.put(f"/api/v1/nodes/{wp}/name", json={"name": "Cold room east"})
            assert resp.status_code == 200, resp.text
            resp = await harness.client.patch(f"/api/v1/nodes/{wp}/commissioned", json={"isCommissioned": True})
            assert resp.status_code == 200, resp.text
            yield harness, wp
        finally:
            await harness.shutdown()
    finally:
        NodeFactory.reset_templates()


async def _toggle(harness: E2EHarness, wp: str, *, detached: bool) -> None:
    resp = await harness.client.patch(f"/api/v1/nodes/{wp}/detached", json={"isDetached": detached})
    assert resp.status_code == 200, resp.text


async def _setup(harness: E2EHarness, wp: str) -> tuple[list[str], str]:
    """What the checklist still lacks, and the node's status on its view model."""
    resp = await harness.client.get(f"/api/v1/commissioning/{wp}/checklist")
    assert resp.status_code == 200, resp.text
    checklist: dict[str, Any] = resp.json()["data"]
    missing = [item["label"] for item in checklist["items"] if item["state"] != "done"]
    assert checklist["complete"] is (not missing)
    resp = await harness.client.get(f"/api/v1/devices/{wp}/view-model")
    assert resp.status_code == 200, resp.text
    return missing, resp.json()["data"]["nodeStatus"]


async def test_a_detached_node_keeps_the_settings_it_synced(set_up: tuple[E2EHarness, str]) -> None:
    harness, wp = set_up
    assert await _setup(harness, wp) == ([], "normal")

    await _toggle(harness, wp, detached=True)
    assert await _setup(harness, wp) == ([], "normal")

    await harness.poll()
    await harness.poll()
    assert await _setup(harness, wp) == ([], "normal")


async def test_attaching_it_again_leaves_it_complete(set_up: tuple[E2EHarness, str]) -> None:
    harness, wp = set_up
    await _toggle(harness, wp, detached=True)
    await _toggle(harness, wp, detached=False)
    await harness.poll()
    assert await _setup(harness, wp) == ([], "normal")
