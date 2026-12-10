# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Registration repeats and deleted devices: two ways the poll loop could do work for nothing.

Firmware re-sends ``register`` on every advertisement until a request from the
gateway reaches it. With a broken downlink that is every few seconds for as long
as the break lasts, and each one must not force a full read and a rejoin
fan-out. And a deleted node's board must leave the poll registry rather than
be probed forever.
"""

from __future__ import annotations

from typing import TYPE_CHECKING
from unittest.mock import MagicMock

import pytest

from src.mesh import ConnectionStatus
from src.mesh.gateway import MeshGateway

if TYPE_CHECKING:
    from src.mesh.node_proxy import TransportNodeProxy

pytestmark = pytest.mark.unit

MAC = "AA:BB:CC:DD:EE:10"
ADDR = ("fd12::10", 5683)


@pytest.fixture
def gateway() -> MeshGateway:
    gw = MeshGateway(rpc=MagicMock(), udp_rpc=MagicMock())
    gw._sync_manager_factory = lambda _mac, _dev: MagicMock()
    return gw


def _answer(twin: TransportNodeProxy) -> None:
    """The node answers a poll."""
    twin.response_count += 1


class TestRegistrationEpisodes:
    @pytest.mark.asyncio
    async def test_repeats_with_no_answer_in_between_are_one_episode(self, gateway: MeshGateway) -> None:
        calls: list[str] = []
        gateway.register_registration_observer(calls.append)
        await gateway.handle_registration(ADDR, [MAC])
        twin = gateway.registered_nodes[MAC]
        _answer(twin)
        twin.needs_full_read = False

        for _ in range(5):
            await gateway.handle_registration(ADDR, [MAC])

        assert calls == [MAC]
        assert twin.needs_full_read is True

    @pytest.mark.asyncio
    async def test_an_answer_ends_the_episode(self, gateway: MeshGateway) -> None:
        calls: list[str] = []
        gateway.register_registration_observer(calls.append)
        await gateway.handle_registration(ADDR, [MAC])
        twin = gateway.registered_nodes[MAC]

        _answer(twin)
        await gateway.handle_registration(ADDR, [MAC])
        _answer(twin)
        await gateway.handle_registration(ADDR, [MAC])

        assert calls == [MAC, MAC]

    @pytest.mark.asyncio
    async def test_a_new_address_is_always_taken(self, gateway: MeshGateway) -> None:
        await gateway.handle_registration(ADDR, [MAC])
        twin = gateway.registered_nodes[MAC]

        await gateway.handle_registration(("fd12::99", 5683), [MAC])

        assert twin.uri == "coap://[fd12::99]:5683"

    @pytest.mark.asyncio
    async def test_a_seeded_node_takes_its_first_registration(self, gateway: MeshGateway) -> None:
        """The seed guessed the address and nothing has answered; registration is the authority.

        Taken, but it stays OFFLINE: only a poll reply brings a node online.
        """
        calls: list[str] = []
        gateway.register_registration_observer(calls.append)
        gateway.seed_routed_nodes([MagicMock(mac=MAC, ipv6=ADDR[0])])
        twin = gateway.registered_nodes[MAC]
        assert twin.status is ConnectionStatus.OFFLINE

        await gateway.handle_registration(ADDR, [MAC])

        assert calls == [MAC]
        assert twin.status is ConnectionStatus.OFFLINE


class TestReleaseNode:
    @pytest.mark.asyncio
    async def test_an_answering_node_stays_and_rebaselines(self, gateway: MeshGateway) -> None:
        await gateway.handle_registration(ADDR, [MAC])
        twin = gateway.registered_nodes[MAC]
        twin.record_successful_response()
        twin.needs_full_read = False

        gateway.release_node(MAC)

        assert gateway.registered_nodes[MAC] is twin
        assert twin.needs_full_read is True

    @pytest.mark.asyncio
    async def test_a_silent_node_is_forgotten(self, gateway: MeshGateway) -> None:
        await gateway.handle_registration(ADDR, [MAC])
        gateway.registered_nodes[MAC].status = ConnectionStatus.OFFLINE
        gateway._expedited_pending.add(MAC)

        gateway.release_node(MAC)

        assert MAC not in gateway.registered_nodes
        assert all(twin.mac != MAC for twin in gateway.nodes_by_uri.values())
        assert MAC not in gateway._expedited_pending

    @pytest.mark.asyncio
    async def test_a_forgotten_node_that_returns_is_new(self, gateway: MeshGateway) -> None:
        await gateway.handle_registration(ADDR, [MAC])
        old = gateway.registered_nodes[MAC]
        old.status = ConnectionStatus.OFFLINE
        gateway.release_node(MAC)

        await gateway.handle_registration(ADDR, [MAC])

        twin = gateway.registered_nodes[MAC]
        assert twin is not old
        assert twin.status is ConnectionStatus.OFFLINE  # new, so nothing has answered yet
        assert twin.needs_full_read is True

    def test_an_unknown_mac_is_a_no_op(self, gateway: MeshGateway) -> None:
        gateway.release_node(MAC)
        assert MAC not in gateway.registered_nodes
