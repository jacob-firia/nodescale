# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""A sick node must not set every node's poll cadence.

A sweep that gathered every poll would let one node deep in its retry tail (a
30 s RTO, one retransmit, then the fresh-msg_id retry: ~270 s) hold every other
node on a ~5-minute cycle.
"""

from __future__ import annotations

import asyncio
from typing import Any
from unittest.mock import MagicMock

import pytest

import src.mesh.gateway as gateway_module
from src.mesh import ConnectionStatus
from src.mesh.coap_rpc import MeshTiming
from src.mesh.gateway import MeshGateway
from src.mesh.mesh_sweep import DEFAULT_MESH_ID

pytestmark = pytest.mark.unit


def _twin(mac: str) -> MagicMock:
    twin = MagicMock()
    twin.mac = mac
    twin.mesh_id = DEFAULT_MESH_ID
    twin.status = ConnectionStatus.ONLINE
    twin.response_count = 0
    twin.needs_full_read = False
    twin.fget_on_cooldown = MagicMock(return_value=False)
    twin.poll_lock = asyncio.Lock()
    twin.last_poll_attempt_monotonic = 0.0
    return twin


def _gateway(*macs: str) -> MeshGateway:
    gw = MeshGateway(rpc=MagicMock(), udp_rpc=MagicMock())
    # A poll is a straggler past the mesh's probe wait and the margin.
    gw.sweeps[DEFAULT_MESH_ID].timing = MeshTiming(1.0, 4.0, probe_ack_timeout_sec=0.0)
    for mac in macs:
        gw.registered_nodes[mac] = _twin(mac)
    return gw


@pytest.fixture
def fast_straggler(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(gateway_module, "SWEEP_STRAGGLER_MARGIN_SEC", 0.05)
    monkeypatch.setattr(gateway_module, "SWEEP_WAIT_STEP_SEC", 0.01)


def _stub_polls(gw: MeshGateway, hang: dict[str, asyncio.Event]) -> list[str]:
    """poll_node stand-in: reaches the node at once; a node in *hang* answers when released."""
    polled: list[str] = []

    async def _poll(node_twin: Any, **_kwargs: Any) -> None:
        async with node_twin.poll_lock:
            node_twin.last_poll_attempt_monotonic = gateway_module.monotonic()
            polled.append(node_twin.mac)
            if node_twin.mac in hang:
                await hang[node_twin.mac].wait()
            node_twin.response_count += 1

    gw.poll_node = _poll  # type: ignore[method-assign]
    return polled


@pytest.mark.asyncio
@pytest.mark.usefixtures("fast_straggler")
async def test_a_straggler_does_not_hold_the_sweep_and_counts_as_unanswered() -> None:
    gw = _gateway("A", "B")
    release = asyncio.Event()
    _stub_polls(gw, {"B": release})

    await asyncio.wait_for(gw.poll_all_once(), timeout=2)

    assert gw.sweeps[DEFAULT_MESH_ID].cycle_final == (1, 2)
    assert len(gw._sweep_stragglers) == 1
    release.set()
    await asyncio.wait_for(asyncio.gather(*gw._sweep_stragglers), timeout=2)
    assert not gw._sweep_stragglers


@pytest.mark.asyncio
@pytest.mark.usefixtures("fast_straggler")
async def test_the_next_sweep_skips_a_node_still_being_polled() -> None:
    gw = _gateway("A", "B")
    release = asyncio.Event()
    polled = _stub_polls(gw, {"B": release})

    await gw.poll_all_once()
    await gw.poll_all_once()

    assert polled == ["A", "B", "A"]
    assert gw.sweeps[DEFAULT_MESH_ID].cycle_final == (1, 1)
    release.set()
    await asyncio.gather(*gw._sweep_stragglers)


@pytest.mark.asyncio
@pytest.mark.usefixtures("fast_straggler")
async def test_a_poll_still_queued_for_a_slot_is_waited_for() -> None:
    """Late is not a straggler: only time on the wire counts."""
    gw = _gateway("A", "B")
    gw.sweeps[DEFAULT_MESH_ID].update_tuning({"max_concurrent_polls": 1})
    _stub_polls(gw, {})
    slow = gw.poll_node

    async def _poll_under_slot(node_twin: Any, **kwargs: Any) -> None:
        async with gw.sweeps[DEFAULT_MESH_ID].poll_semaphore:
            if node_twin.mac == "A":
                await asyncio.sleep(0.2)  # B waits for the slot four straggler windows
            await slow(node_twin, **kwargs)

    gw.poll_node = _poll_under_slot  # type: ignore[method-assign]

    await asyncio.wait_for(gw.poll_all_once(), timeout=2)

    assert gw.sweeps[DEFAULT_MESH_ID].cycle_final == (2, 2)
    assert not gw._sweep_stragglers


@pytest.mark.asyncio
@pytest.mark.usefixtures("fast_straggler")
async def test_stop_cancels_stragglers() -> None:
    gw = _gateway("A")
    _stub_polls(gw, {"A": asyncio.Event()})

    await gw.poll_all_once()
    orphans = gw.cancel_pending_probes()

    assert len(orphans) == 1
    await asyncio.gather(*orphans, return_exceptions=True)
    assert orphans[0].cancelled()
