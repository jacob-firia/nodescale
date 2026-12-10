# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for MeshService.send_command_in_poll_slot.

A command sent to a node in the middle of a poll queues in aiocoap behind
that poll's exchange while its own deadline runs, and can report "no reply"
though nothing was lost. This variant waits for the node's poll lock and a
poll slot first, as a poll does, so its deadline measures the node, not the
queue.
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from typing import Any

import pytest

from src.core.devices.exceptions import MeshNodeNotFoundError, MeshNodeOfflineError, MeshServiceUnavailableError
from src.mesh.coap_rpc import WISUN_TIMING
from src.mesh.service import MeshService

pytestmark = pytest.mark.unit


class _Node:
    def __init__(self, mesh_id: str = "subghz") -> None:
        self.online = True
        self.uri = "coap://[::1]"
        self.poll_lock = asyncio.Lock()
        self.mesh_id = mesh_id


class _Gateway:
    """One sweep per mesh, each with its own poll slots, as ``MeshGateway`` has."""

    def __init__(self, node: _Node, slots: int = 20) -> None:
        self.registered_nodes = {"aa:bb": node}
        self.sweeps = {
            "subghz": SimpleNamespace(poll_semaphore=asyncio.Semaphore(slots), timing=WISUN_TIMING),
            "2p4ghz": SimpleNamespace(poll_semaphore=asyncio.Semaphore(slots), timing=WISUN_TIMING),
        }


class _RPC:
    def __init__(self) -> None:
        self.calls: list[tuple[str, list[Any]]] = []

    def attempt_timeout(self, uri: str, configured: float, verb: str, *, timing: Any = None) -> float:
        return configured

    async def send_rpc_with_timeout(
        self, uri: str, verb: str, args: list[Any], timeout: float, *, timing: Any = None
    ) -> Any:
        self.calls.append((verb, args))
        return [1, False, "Network Name: Lab-Net-3\r\n"]


def _service(gateway: Any, rpc: _RPC) -> MeshService:
    svc = MeshService(rpc=rpc)
    svc._gateway = gateway
    return svc


async def _settle() -> None:
    for _ in range(20):
        await asyncio.sleep(0)


async def test_waits_for_a_poll_in_flight_before_sending() -> None:
    node, rpc = _Node(), _RPC()
    svc = _service(_Gateway(node), rpc)

    await node.poll_lock.acquire()  # a poll of this node is on the air
    send = asyncio.ensure_future(svc.send_command_in_poll_slot("aa:bb", "wisun name"))
    await _settle()
    assert rpc.calls == [], "the command must not reach the wire while the node is mid-poll"

    node.poll_lock.release()
    assert await send == "Network Name: Lab-Net-3\r\n"
    assert rpc.calls == [("cmd", ["wisun name"])]


async def test_holds_the_node_lock_while_sending() -> None:
    node = _Node()
    seen: list[bool] = []

    class _Watching(_RPC):
        async def send_rpc_with_timeout(
            self, uri: str, verb: str, args: list[Any], timeout: float, *, timing: Any = None
        ) -> Any:
            seen.append(node.poll_lock.locked())
            return await super().send_rpc_with_timeout(uri, verb, args, timeout, timing=timing)

    await _service(_Gateway(node), _Watching()).send_command_in_poll_slot("aa:bb", "wisun name")
    assert seen == [True], "a poll starting during the send must queue behind it"
    assert not node.poll_lock.locked()


async def test_waits_for_a_free_poll_slot() -> None:
    node, rpc = _Node(), _RPC()
    gateway = _Gateway(node, slots=1)
    svc = _service(gateway, rpc)

    slots = gateway.sweeps["subghz"].poll_semaphore
    await slots.acquire()  # every poll slot is taken
    send = asyncio.ensure_future(svc.send_command_in_poll_slot("aa:bb", "wisun name"))
    await _settle()
    assert rpc.calls == []

    slots.release()
    await send
    assert rpc.calls == [("cmd", ["wisun name"])]
    assert not slots.locked(), "the slot is given back"


async def test_takes_a_slot_of_the_nodes_own_mesh() -> None:
    """Another mesh's full sweep does not hold the command back."""
    node, rpc = _Node(mesh_id="subghz"), _RPC()
    gateway = _Gateway(node, slots=1)
    svc = _service(gateway, rpc)

    await gateway.sweeps["2p4ghz"].poll_semaphore.acquire()  # the other mesh is full
    await svc.send_command_in_poll_slot("aa:bb", "wisun name")
    assert rpc.calls == [("cmd", ["wisun name"])]


async def test_a_node_that_went_offline_while_waiting_is_not_sent_to() -> None:
    node, rpc = _Node(), _RPC()
    svc = _service(_Gateway(node), rpc)

    await node.poll_lock.acquire()
    send = asyncio.ensure_future(svc.send_command_in_poll_slot("aa:bb", "wisun name"))
    await _settle()
    node.online = False  # that poll was the third to fail
    node.poll_lock.release()

    with pytest.raises(MeshNodeOfflineError):
        await send
    assert rpc.calls == []


async def test_unknown_node_and_no_mesh() -> None:
    with pytest.raises(MeshNodeNotFoundError):
        await _service(_Gateway(_Node()), _RPC()).send_command_in_poll_slot("cc:dd", "wisun name")
    with pytest.raises(MeshServiceUnavailableError):
        await MeshService(rpc=_RPC()).send_command_in_poll_slot("aa:bb", "wisun name")
