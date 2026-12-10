# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The Setup status, end to end on the reference application's mock fleet.

The reference application's pack turns on the setup status option, so a node
whose commissioning checklist is incomplete reads ``pending`` (shown as Setup)
until it is named, its commission settings have synced and it is in service.
Every surface reads a node's status from one of these routes: the node list
(the site list and the map), the node detail (the device page) and the
device view models, listed and one at a time (the dashboard). These tests hold
them to one answer, with the view-model cache on and off, check the list's
filter on it, and check the status clears on the read straight after the write
that completes the checklist. A product that does not turn the option on reads
every one of these nodes as it did before.
"""

from __future__ import annotations

import dataclasses
from typing import TYPE_CHECKING, Any

import pytest

from src.simulation.mock.scenarios.factory import NodeFactory
from tests.e2e._harness import E2EHarness

if TYPE_CHECKING:
    from collections.abc import AsyncIterator, Callable

    from fastapi import FastAPI

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]

NOMINAL = "tst_node-6"  # demo_default's nominal environmental sensor
IN_ALARM = "tst_node-7"  # demo_default's environmental sensor parked in a high-temperature alarm


def _demo_without_the_option() -> FastAPI:
    """The reference application with its pack's setup status option taken off."""
    from src.app import create_app
    from src.composition.demo import packs
    from src.composition.reference_catalog import BORDER_ROUTER_DEFAULT

    product_packs = [dataclasses.replace(p, status_options=frozenset()) for p in packs()]
    NodeFactory.compose(packs=product_packs)
    return create_app(product_packs, border_router_default=BORDER_ROUTER_DEFAULT)


async def _harness(app_factory: Callable[[], FastAPI]) -> AsyncIterator[E2EHarness]:
    NodeFactory.compose(packs=[])
    try:
        harness = E2EHarness(use_test_clock=True, scenario="demo_default", app_factory=app_factory)
        await harness.start()
        try:
            await harness.advertise()
            await harness.poll()
            await harness.poll()
            yield harness
        finally:
            await harness.shutdown()
    finally:
        NodeFactory.reset_templates()


@pytest.fixture
async def demo_harness() -> AsyncIterator[E2EHarness]:
    import src.composition.demo

    async for harness in _harness(src.composition.demo.create_app):
        yield harness


@pytest.fixture
async def option_off_harness() -> AsyncIterator[E2EHarness]:
    async for harness in _harness(_demo_without_the_option):
        yield harness


@pytest.fixture(params=["cache on", "cache off"])
async def either_cache(request: pytest.FixtureRequest, demo_harness: E2EHarness) -> E2EHarness:
    """The reference application, its view models served from the cache or built per read."""
    if request.param == "cache off":
        resp = await demo_harness.client.patch("/api/v1/gateway/settings/cache", json={"viewModelCacheEnabled": False})
        assert resp.status_code == 200, resp.text
    return demo_harness


async def _get(harness: E2EHarness, path: str, **params: Any) -> Any:
    resp = await harness.client.get(path, params=params)
    assert resp.status_code == 200, resp.text
    return resp.json()["data"]


Statuses = tuple[str, str, str, str]
ROUTES = ("list", "detail", "view models", "view model")


async def _statuses(harness: E2EHarness) -> dict[str, Statuses]:
    """Each node's status from every route, in the order of ``ROUTES``."""
    rows = (await _get(harness, "/api/v1/nodes", limit=200))["items"]
    listed = {row["id"]: row["nodeStatus"] for row in rows}
    vms = {
        vm["id"]: vm["nodeStatus"]
        for vm in (await _get(harness, "/api/v1/devices/view-models", pageSize=200))["items"]
        if vm.get("id")
    }
    out: dict[str, Statuses] = {}
    for wp, status in listed.items():
        detail = await _get(harness, f"/api/v1/nodes/{wp}")
        one = await _get(harness, f"/api/v1/devices/{wp}/view-model")
        out[wp] = (status, detail["nodeStatus"], vms.get(wp, "<none>"), one["nodeStatus"])
    return out


async def _status_of(harness: E2EHarness, mac: str) -> Statuses:
    return (await _statuses(harness))[harness.node_id_for(mac)]


def _every_route(status: str) -> Statuses:
    return (status,) * len(ROUTES)  # type: ignore[return-value]


async def test_the_routes_agree_and_an_unfinished_node_reads_pending(either_cache: E2EHarness) -> None:
    statuses = await _statuses(either_cache)
    for wp, seen in statuses.items():
        assert len(set(seen)) == 1, f"{wp}: " + ", ".join(f"{r} {s}" for r, s in zip(ROUTES, seen, strict=True))
    assert await _status_of(either_cache, NOMINAL) == _every_route("pending")
    # An alarm outranks setup: the node in alarm is just as unfinished, and reads in alarm.
    assert await _status_of(either_cache, IN_ALARM) == _every_route("alarm")


async def test_the_list_filters_on_pending(demo_harness: E2EHarness) -> None:
    statuses = await _statuses(demo_harness)
    pending = {wp for wp, seen in statuses.items() if seen[0] == "pending"}
    assert demo_harness.node_id_for(NOMINAL) in pending

    filtered = await _get(demo_harness, "/api/v1/nodes", limit=200, nodeStatus="pending")
    assert {row["id"] for row in filtered["items"]} == pending
    assert filtered["totalCount"] == len(pending)


async def test_the_status_clears_on_the_read_after_the_last_setup_write(either_cache: E2EHarness) -> None:
    harness = either_cache
    wp = harness.node_id_for(NOMINAL)

    assert await harness.write_property(wp, "envsns.sample_interval", 30) == 200
    assert await _status_of(harness, NOMINAL) == _every_route("pending"), "a write still waiting for the node"

    await harness.wait_for_sync(NOMINAL, "envsns", "sample_interval", "synced")
    resp = await harness.client.put(f"/api/v1/nodes/{wp}/name", json={"name": "Cold room east"})
    assert resp.status_code == 200, resp.text
    assert await _status_of(harness, NOMINAL) == _every_route("pending"), "not in service yet"

    resp = await harness.client.patch(f"/api/v1/nodes/{wp}/commissioned", json={"isCommissioned": True})
    assert resp.status_code == 200, resp.text
    assert await _status_of(harness, NOMINAL) == _every_route("normal")


async def test_without_the_option_no_node_reads_pending(option_off_harness: E2EHarness) -> None:
    statuses = await _statuses(option_off_harness)
    assert all("pending" not in seen for seen in statuses.values()), statuses
    assert await _status_of(option_off_harness, NOMINAL) == _every_route("normal")
    filtered = await _get(option_off_harness, "/api/v1/nodes", limit=200, nodeStatus="pending")
    assert filtered["items"] == []


async def test_the_status_clears_when_the_last_setting_syncs(either_cache: E2EHarness) -> None:
    """The node's own report is the last step: no write from the console comes after it."""
    harness = either_cache
    wp = harness.node_id_for(NOMINAL)

    resp = await harness.client.put(f"/api/v1/nodes/{wp}/name", json={"name": "Cold room west"})
    assert resp.status_code == 200, resp.text
    resp = await harness.client.patch(f"/api/v1/nodes/{wp}/commissioned", json={"isCommissioned": True})
    assert resp.status_code == 200, resp.text
    assert await _status_of(harness, NOMINAL) == _every_route("pending"), "the sample interval is still unset"

    assert await harness.write_property(wp, "envsns.sample_interval", 30) == 200
    await harness.wait_for_sync(NOMINAL, "envsns", "sample_interval", "synced")
    assert await _status_of(harness, NOMINAL) == _every_route("normal")


async def test_an_unfinished_node_that_goes_offline_reads_offline(either_cache: E2EHarness) -> None:
    """Offline outranks setup, on every route."""
    await either_cache.drive_offline(NOMINAL)
    assert await _status_of(either_cache, NOMINAL) == _every_route("offline")
