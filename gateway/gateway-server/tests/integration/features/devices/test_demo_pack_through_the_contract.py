# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The environmental sensor is the demo pack's, wired only through the pack contract.

A gateway that composes no pack boots the demo fleet with none of the sensor's
pieces: no trend series on ``app.state``, no trend route, no ``envsns`` alarm
catalog, and an ``envsns`` node classifies as ``unknown``. With the demo pack, its trend handler runs in
the core's ingestion chain, among the packs' handlers in pack order: a pack
composed after it sees the sample it recorded from the same poll.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import pytest

from src.app import create_app
from src.composition.contract import PackRegistration, PackServices
from src.composition.demo import packs as demo_packs
from src.composition.pack_registries import reset_to
from src.core.alarms.catalog import DEFAULT_ALARM_CATALOG
from src.simulation.mock.scenarios.factory import NodeFactory
from tests.e2e._harness import E2EHarness

if TYPE_CHECKING:
    from collections.abc import AsyncIterator, Callable, Sequence

    from fastapi import FastAPI

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]


def _factory(packs: Callable[[], Sequence[PackRegistration]], built: dict[str, FastAPI]) -> Callable[[], FastAPI]:
    """Build the product of exactly these packs, with every registry returned to the core's first."""

    def build() -> FastAPI:
        composed = list(packs())
        reset_to(composed)
        built["app"] = create_app(packs=composed, border_router_default="mock")
        return built["app"]

    return build


async def _harness(factory: Callable[[], FastAPI]) -> AsyncIterator[E2EHarness]:
    # The demo fleet's envsensor node is a core mock template, so it builds with no pack composed.
    NodeFactory.compose(packs=[])
    try:
        harness = E2EHarness(use_test_clock=True, scenario="demo_default", app_factory=factory)
        await harness.start()
        try:
            yield harness
        finally:
            await harness.shutdown()
    finally:
        NodeFactory.reset_templates()


async def _envsns_macs(harness: E2EHarness) -> list[str]:
    await harness.advertise()
    for _ in range(3):
        await harness.poll()
    macs = [node.device_id for node in harness.node_registry.all() if node.get_feature_data("envsns")]
    assert macs, "the demo fleet's environmental sensor reported no envsns after polling"
    return macs


@pytest.fixture
async def core_alone() -> AsyncIterator[E2EHarness]:
    async for harness in _harness(_factory(list, {})):
        yield harness


async def test_the_core_alone_has_none_of_the_sensors_pieces(core_alone: E2EHarness) -> None:
    harness = core_alone
    macs = await _envsns_macs(harness)

    assert not hasattr(harness.app.state, "env_trends_registry")
    assert DEFAULT_ALARM_CATALOG.entry_for("envsns") is None
    resp = await harness.client.get("/api/v1/devices/view-models", params={"pageSize": 200})
    assert resp.status_code == 200, resp.text
    items = resp.json()["data"]["items"]
    kinds = {vm["id"]: vm["kind"] for vm in items}
    sensors = [harness.node_id_for(mac) for mac in macs]
    assert {kinds[wid] for wid in sensors} == {"unknown"}
    trends = await harness.client.get(f"/api/v1/devices/{sensors[0]}/environment-trends")
    assert trends.status_code == 404


@pytest.fixture
async def demo_then_probe() -> AsyncIterator[tuple[E2EHarness, list[int]]]:
    """The demo pack, then a pack whose handler counts the sensor's samples when it runs."""
    built: dict[str, FastAPI] = {}
    seen: list[int] = []

    def make_probe(node_registry: Any) -> Callable[[Any, Any], None]:
        def handler(_store: Any, result: Any) -> None:
            node = node_registry.get(result.device_id)
            if node is not None and node.get_feature_data("envsns"):
                seen.append(len(built["app"].state.env_trends_registry.samples(result.device_id)))

        return handler

    probe = PackRegistration(
        id="probe", lifespan_services=(lambda _ctx: PackServices(ingestion_handlers=[make_probe]),)
    )
    async for harness in _harness(_factory(lambda: [*demo_packs(), probe], built)):
        yield harness, seen


async def test_the_trend_handler_runs_before_the_packs_after_it(
    demo_then_probe: tuple[E2EHarness, list[int]],
) -> None:
    harness, seen = demo_then_probe
    (mac, *_) = await _envsns_macs(harness)

    samples = len(harness.app.state.env_trends_registry.samples(mac))
    assert samples >= 2
    # The probe ran after the demo's handler on every poll: by then the sample
    # of that poll was recorded, so the count it saw last is the final count.
    assert seen
    assert seen[-1] == samples
