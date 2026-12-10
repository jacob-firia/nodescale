# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""A node that keeps registering gets polled, first; and the registrations are spread to the mesh.

On a large mesh nodes kept hearing advertisements and re-sending ``register``
for many minutes before they were polled. Only the first registration of an
episode put an offline node on the next sweep, so a lost probe wasted every
announcement after it; and the retry queued behind every online node and every
dead offline one. Now every registration from a node that is not online makes
it due, and the sweep polls those first. The advertisement also carries a
registration spread sized to how many nodes on that mesh are expected to
register, so they do not all arrive inside the same five seconds.
"""

from __future__ import annotations

import logging
import time
from typing import TYPE_CHECKING, Any
from unittest.mock import AsyncMock, MagicMock

import pytest

from src.mesh.coap_rpc import THREAD_TIMING, WISUN_TIMING
from src.mesh.feature_data import ConnectionStatus
from src.mesh.gateway import (
    ADVERTISEMENT_RESPONSE_WINDOW_SEC,
    REGISTRATION_SPREAD_MAX_SEC,
    MeshGateway,
    registration_spread_sec,
)
from src.mesh.mesh_sweep import MeshRoute

if TYPE_CHECKING:
    from src.mesh.node_proxy import TransportNodeProxy

pytestmark = pytest.mark.unit

RETRY_WINDOW = 30
TWO_MESHES = [
    MeshRoute(id="subghz", technology="wisun", timing=WISUN_TIMING, interface="tun0"),
    MeshRoute(
        id="2p4ghz", technology="thread", timing=THREAD_TIMING, interface="wpan0", advertise_source="fdde:ad00:beef::1"
    ),
]


def _gateway(meshes: list[MeshRoute] | None = None, mesh_of: Any = None) -> MeshGateway:
    udp = MagicMock()
    udp.send_rpc = AsyncMock()
    gateway = MeshGateway(
        MagicMock(),
        udp,
        meshes=meshes,
        mesh_of=mesh_of,
        mesh_config={"offline_timeout": RETRY_WINDOW},
    )
    gateway._sync_manager_factory = lambda _mac, _status: MagicMock()
    return gateway


def _mac(i: int) -> str:
    return f"00112233445566{i:02x}"


def _addr(i: int) -> tuple[str, int]:
    return (f"fd12::{i:x}", 2113)


async def _registered(
    gateway: MeshGateway, i: int, status: ConnectionStatus, *, attempted_ago: float
) -> TransportNodeProxy:
    """A node that registered, was polled `attempted_ago` s ago, and is now `status`."""
    await gateway.handle_registration(_addr(i), [_mac(i)])
    twin = gateway.registered_nodes[_mac(i)]
    twin.record_poll_attempt()
    twin.last_poll_attempt_monotonic = time.monotonic() - attempted_ago
    twin.status = status
    return twin


class TestEveryRegistrationFromANodeNotOnline:
    async def test_a_new_node_is_due_and_counted(self) -> None:
        gateway = _gateway()
        before = time.time()

        await gateway.handle_registration(_addr(1), [_mac(1)])

        twin = gateway.registered_nodes[_mac(1)]
        assert twin.retry_due
        assert twin.registrations_received == 1
        assert twin.registrations_repeated == 0
        assert twin.last_registration_at is not None
        assert twin.last_registration_at >= before

    async def test_each_repeat_from_an_offline_node_makes_it_due_and_is_counted(self) -> None:
        gateway = _gateway()
        twin = await _registered(gateway, 1, ConnectionStatus.OFFLINE, attempted_ago=5.0)

        for repeat in range(1, 4):
            assert not twin.should_retry_offline(RETRY_WINDOW)
            await gateway.handle_registration(_addr(1), [_mac(1)])
            assert twin.retry_due
            assert twin.should_retry_offline(RETRY_WINDOW)
            assert twin.registrations_repeated == repeat
            twin.record_poll_attempt()  # the sweep's probe, lost

        assert twin.registrations_received == 4

    async def test_a_repeat_still_does_not_count_as_news(self) -> None:
        """The dedup holds: no full read, no rejoin fan-out, for a repeat."""
        gateway = _gateway()
        calls: list[str] = []
        gateway.register_registration_observer(calls.append)
        twin = await _registered(gateway, 1, ConnectionStatus.OFFLINE, attempted_ago=5.0)
        twin.needs_full_read = False

        await gateway.handle_registration(_addr(1), [_mac(1)])

        assert calls == []
        assert twin.needs_full_read is False

    async def test_repeats_from_an_online_node_are_counted_but_not_made_due(self) -> None:
        gateway = _gateway()
        twin = await _registered(gateway, 1, ConnectionStatus.ONLINE, attempted_ago=5.0)

        await gateway.handle_registration(_addr(1), [_mac(1)])
        await gateway.handle_registration(_addr(1), [_mac(1)])

        assert not twin.retry_due
        assert twin.registrations_received == 3
        assert twin.registrations_repeated == 2

    async def test_a_repeat_is_logged_at_info_once_a_minute_with_the_count(self, caplog: Any) -> None:
        gateway = _gateway()
        twin = await _registered(gateway, 1, ConnectionStatus.OFFLINE, attempted_ago=5.0)
        caplog.set_level(logging.INFO, logger="src.mesh.gateway")

        for _ in range(3):
            await gateway.handle_registration(_addr(1), [_mac(1)])
        twin.repeat_logged_monotonic = time.monotonic() - 61
        await gateway.handle_registration(_addr(1), [_mac(1)])

        lines = [r.getMessage() for r in caplog.records if r.levelno == logging.INFO]
        lines = [line for line in lines if "still registering" in line]
        assert len(lines) == 2
        assert "1 repeats since the last of these lines, 1 in all" in lines[0]
        assert "3 repeats since the last of these lines, 4 in all" in lines[1]


class TestTheSweepPollsRegisteredNodesFirst:
    async def test_registered_retries_then_online_nodes_then_other_offline_retries(self) -> None:
        gateway = _gateway()
        silent = await _registered(gateway, 1, ConnectionStatus.OFFLINE, attempted_ago=100.0)
        online = await _registered(gateway, 2, ConnectionStatus.ONLINE, attempted_ago=5.0)
        announced = await _registered(gateway, 3, ConnectionStatus.OFFLINE, attempted_ago=5.0)
        await gateway.handle_registration(_addr(3), [_mac(3)])
        order: list[str] = []

        async def poll_node(twin: TransportNodeProxy, **_kwargs: Any) -> None:
            order.append(twin.mac)
            twin.record_poll_attempt(from_sweep=True)

        gateway.poll_node = poll_node  # type: ignore[method-assign]
        await gateway.poll_all_once()

        assert order == [announced.mac, online.mac, silent.mac]
        assert not announced.retry_due, "the poll consumes the retry"

    async def test_a_node_is_polled_once_a_sweep_however_often_it_registered(self) -> None:
        gateway = _gateway()
        await _registered(gateway, 1, ConnectionStatus.OFFLINE, attempted_ago=5.0)
        for _ in range(5):
            await gateway.handle_registration(_addr(1), [_mac(1)])
        order: list[str] = []

        async def poll_node(twin: TransportNodeProxy, **_kwargs: Any) -> None:
            order.append(twin.mac)
            twin.record_poll_attempt(from_sweep=True)

        gateway.poll_node = poll_node  # type: ignore[method-assign]
        await gateway.poll_all_once()
        await gateway.poll_all_once()

        assert order == [_mac(1)]


class TestTheRegistrationSpread:
    @pytest.mark.parametrize(
        ("not_online", "spread"),
        [
            (0, ADVERTISEMENT_RESPONSE_WINDOW_SEC),
            (1, ADVERTISEMENT_RESPONSE_WINDOW_SEC),
            (10, ADVERTISEMENT_RESPONSE_WINDOW_SEC),
            (11, 6),
            (100, 50),
            (240, REGISTRATION_SPREAD_MAX_SEC),
            (5000, REGISTRATION_SPREAD_MAX_SEC),
        ],
    )
    def test_sized_to_the_nodes_expected_to_register(self, not_online: int, spread: int) -> None:
        assert registration_spread_sec(not_online) == spread

    async def test_each_advertisement_carries_five_items_ending_in_the_window_and_the_spread(self) -> None:
        gateway = _gateway()
        await gateway.advertise_once()

        (call,) = gateway.udp_rpc.send_rpc.await_args_list
        _address, rpc, args = call.args
        assert rpc == "advertisement"
        assert len(args) == 5
        assert args[3] == ADVERTISEMENT_RESPONSE_WINDOW_SEC
        assert args[4] == ADVERTISEMENT_RESPONSE_WINDOW_SEC  # nothing known yet, so nothing to spread

    async def test_each_mesh_gets_the_spread_of_its_own_nodes(self) -> None:
        gateway = _gateway(TWO_MESHES, mesh_of=lambda a: "2p4ghz" if a.startswith("fdde:") else "subghz")
        for i in range(1, 101):
            await gateway.handle_registration(_addr(i), [_mac(i)])  # 100 offline on subghz
        for i in range(101, 111):
            await gateway.handle_registration((f"fdde:ad00:beef::{i:x}", 2113), [_mac(i)])
        for i in range(1, 21):
            gateway.registered_nodes[_mac(i)].status = ConnectionStatus.ONLINE  # 80 left offline there

        await gateway.advertise_once()

        spreads = {call.kwargs["interface"]: call.args[2][4] for call in gateway.udp_rpc.send_rpc.await_args_list}
        assert spreads == {"tun0": 40, "wpan0": ADVERTISEMENT_RESPONSE_WINDOW_SEC}
