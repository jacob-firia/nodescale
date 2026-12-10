# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""A product whose pack lists other image targets gets rollouts, and the served list, for those.

Boots the reference application on the E2E harness with its pack's image-target
table replaced by a made-up board's: one chip, ``mainchip``, that the node's core
runs on, carried by the ``node`` set's main-processor properties. The gateway
serves that list, the node list reports each node's version under it, a
rollout to it runs through the download, the arm and the commit to completion,
and a rollout naming a chip the table does not list is refused.
"""

from __future__ import annotations

import dataclasses
from typing import TYPE_CHECKING, Any

import pytest

from src.core.firmware.rules.image_targets import ImageApply, ImageTarget, ImageTargetProperties
from src.simulation.mock.scenarios.factory import NodeFactory
from tests.e2e._harness import E2EHarness

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

    from fastapi import FastAPI

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]

NODE = "tst_node-1"
TARGET = "9.9"
_TICK_SECONDS = 60
_MAX_TICKS = 30

MAINCHIP = ImageTarget(
    id="mainchip",
    label="Main chip",
    tag="MC",
    description="The board's only chip.",
    apply=ImageApply.SELF,
    multicast_target=7,
    properties=ImageTargetProperties(
        goal="fwMainSet",
        current="fwMainCur",
        progress="fwMainPct",
        state="fwMainSta",
        error="fwMainErr",
        armed="fwMainArm",
        commit="fwMainCmt",
    ),
)


def _create_app() -> FastAPI:
    """The reference application, its pack listing the made-up board's one chip."""
    from src.app import create_app
    from src.composition import demo
    from src.composition.reference_catalog import BORDER_ROUTER_DEFAULT

    packs = [dataclasses.replace(pack, image_targets=(MAINCHIP,)) for pack in demo.packs()]
    NodeFactory.compose(packs=packs)
    return create_app(packs=packs, border_router_default=BORDER_ROUTER_DEFAULT)


@pytest.fixture
async def harness() -> AsyncIterator[E2EHarness]:
    NodeFactory.compose(packs=[])
    try:
        harness = E2EHarness(use_test_clock=True, scenario="demo_default", app_factory=_create_app)
        await harness.start()
        try:
            yield harness
        finally:
            await harness.shutdown()
    finally:
        NodeFactory.reset_templates()


async def _data(harness: E2EHarness, path: str) -> Any:
    resp = await harness.client.get(path)
    assert resp.status_code == 200, resp.text
    return resp.json()["data"]


async def test_the_gateway_serves_the_packs_targets(harness: E2EHarness) -> None:
    targets = (await _data(harness, "/api/v1/firmware/targets"))["targets"]
    assert [(t["id"], t["kind"], t["apply"], t["applyOrder"]) for t in targets] == [
        ("mainchip", "image", "self", 0),
        ("app", "bundle", "bundle", 1),
    ]
    (chip,) = [t for t in targets if t["id"] == "mainchip"]
    assert chip["label"] == "Main chip"
    assert chip["multicast"] is True
    assert chip["properties"]["current"] == "fwMainCur"
    assert chip["properties"]["commit"] == "fwMainCmt"


async def test_a_rollout_to_the_packs_target_completes_and_another_chip_is_refused(harness: E2EHarness) -> None:
    await harness.advertise()
    await harness.poll()
    node_id = harness.node_id_for(NODE)
    node = harness.nodes[NODE]

    items = (await _data(harness, "/api/v1/nodes?pageSize=9999"))["items"]
    (row,) = [i for i in items if i["id"] == node_id]
    assert set(row["firmwareVersions"]) == {"mainchip"}
    assert row["firmwareVersions"]["mainchip"] == pytest.approx(node.fw_main_cur)

    refused = await harness.client.post(
        "/api/v1/firmware/rollouts",
        json={"nodeIds": [node_id], "firmwareTargets": {"main": TARGET}, "stagePercentages": [100]},
    )
    assert 400 <= refused.status_code < 500, refused.text
    assert "main" in refused.text

    harness.app.state.firmware_provider.add_version("mainchip", TARGET, size_bytes=74000)
    body = {"nodeIds": [node_id], "firmwareTargets": {"mainchip": TARGET}, "stagePercentages": [100]}
    resp = await harness.client.post("/api/v1/firmware/rollouts", json=body)
    assert resp.status_code == 201, resp.text
    rollout_id = resp.json()["data"]["rolloutId"]

    coordinator = harness.app.state.rollout_coordinator
    status: dict[str, Any] = {}
    for _ in range(_MAX_TICKS):
        await coordinator._process_rollouts()
        harness.advance_time(_TICK_SECONDS)
        await harness.poll_through(_TICK_SECONDS)
        status = await _data(harness, f"/api/v1/firmware/rollouts/{rollout_id}")
        if status.get("status") in ("completed", "failed", "cancelled"):
            break
    assert status["status"] == "completed", status

    (device,) = await _data(harness, f"/api/v1/firmware/rollouts/{rollout_id}/devices")
    assert [(p["processor"], p["status"]) for p in device["processors"]] == [("mainchip", "completed")]
    assert node.fw_main_cur == pytest.approx(float(TARGET))
    # The chip applies by the commit: the gateway wrote its commit property.
    assert any(w["property"] == "fwMainCmt" and float(w["value"]) > 0 for w in node.received_writes)
