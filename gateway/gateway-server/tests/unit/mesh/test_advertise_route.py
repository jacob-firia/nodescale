# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Where the 2112 advertisement is sent, from which interface and address.

A wsbrd gateway has always sent it to ``[ff03::1]:2112`` with nothing pinned:
wsbrd installs a multicast route for ff03::1 on its tun interface, so the
kernel's choice was right. A Thread gateway has no such route, and its Thread
interface carries several addresses of which only some are stable — so it pins
the outgoing interface (``IPV6_MULTICAST_IF``) and the source address (a bind),
and nodes register back to exactly that source.

These tests hold both halves: nothing pinned means the advertisement goes out
exactly as before; pinned means the socket is set up as configured.
"""

from __future__ import annotations

import asyncio
import socket
from typing import Any, ClassVar
from unittest.mock import AsyncMock, MagicMock

import pytest

from src.mesh import udp6_rpc as udp6_module
from src.mesh.border_router.radios import Mesh
from src.mesh.coap_rpc import THREAD_TIMING, WISUN_TIMING
from src.mesh.gateway import MeshGateway
from src.mesh.mesh_sweep import MeshRoute
from src.mesh.service import MeshService
from src.mesh.udp6_rpc import UDP6RPC

pytestmark = pytest.mark.unit


class _RecordingSocket:
    """Stands in for the send socket; records what the RPC does to it."""

    instances: ClassVar[list[_RecordingSocket]] = []

    def __init__(self, family: int, kind: int) -> None:
        self.family = family
        self.kind = kind
        self.options: list[tuple[int, int, Any]] = []
        self.bound_to: tuple[str, int] | None = None
        self.closed = False
        self.transport: Any = None
        _RecordingSocket.instances.append(self)

    def setsockopt(self, level: int, option: int, value: Any) -> None:
        self.options.append((level, option, value))

    def bind(self, address: tuple[str, int]) -> None:
        self.bound_to = address

    def close(self) -> None:
        self.closed = True


class _SocketModule:
    """The ``socket`` module as ``udp6_rpc`` sees it, with sockets recorded.

    Replacing the module reference in ``udp6_rpc`` only — not ``socket.socket``
    itself — keeps the event loop's own sockets real.
    """

    socket = _RecordingSocket

    @staticmethod
    def if_nametoindex(name: str) -> int:
        return {"wpan0": 7}[name]

    def __getattr__(self, name: str) -> Any:
        return getattr(socket, name)


class _Transport:
    def __init__(self) -> None:
        self.sent: list[tuple[bytes, tuple[str, int]]] = []

    def sendto(self, payload: bytes, address: tuple[str, int]) -> None:
        self.sent.append((payload, address))

    def close(self) -> None:
        pass


@pytest.fixture
async def sockets(monkeypatch: pytest.MonkeyPatch) -> list[_RecordingSocket]:
    _RecordingSocket.instances = []
    transport = _Transport()

    async def _endpoint(_factory: Any, sock: Any) -> tuple[_Transport, Any]:
        sock.transport = transport
        return transport, None

    monkeypatch.setattr(asyncio.get_running_loop(), "create_datagram_endpoint", _endpoint)
    monkeypatch.setattr(udp6_module, "socket", _SocketModule())
    return _RecordingSocket.instances


async def test_an_unpinned_advertisement_is_sent_as_it_always_was(sockets: list[_RecordingSocket]) -> None:
    await UDP6RPC().send_rpc("[ff03::1]:2112", "advertisement", [1])
    (sock,) = sockets
    assert sock.bound_to == ("::", 0)
    assert (socket.IPPROTO_IPV6, socket.IPV6_MULTICAST_IF, 7) not in sock.options
    assert (socket.IPPROTO_IPV6, socket.IPV6_MULTICAST_HOPS, 64) in sock.options
    assert sock.transport.sent[0][1] == ("ff03::1", 2112)


async def test_a_pinned_interface_sets_the_multicast_interface(sockets: list[_RecordingSocket]) -> None:
    await UDP6RPC().send_rpc("[ff03::1]:2112", "advertisement", [1], interface="wpan0")
    (sock,) = sockets
    assert (socket.IPPROTO_IPV6, socket.IPV6_MULTICAST_IF, 7) in sock.options


async def test_a_pinned_source_is_the_address_the_socket_binds(sockets: list[_RecordingSocket]) -> None:
    await UDP6RPC().send_rpc("[ff03::1]:2112", "advertisement", [1], interface="wpan0", source="fdde:ad00:beef::1")
    (sock,) = sockets
    assert sock.bound_to == ("fdde:ad00:beef::1", 0)


def _gateway(**kwargs: Any) -> tuple[MeshGateway, AsyncMock]:
    udp_rpc = MagicMock()
    udp_rpc.send_rpc = AsyncMock()
    return MeshGateway(rpc=MagicMock(), udp_rpc=udp_rpc, **kwargs), udp_rpc.send_rpc


async def test_the_gateway_advertises_unpinned_by_default() -> None:
    """Exactly today's call: no interface, no source keyword at all."""
    gateway, send = _gateway()
    await gateway.advertise_once()
    ((address, verb, _args), kwargs) = send.call_args
    assert (address, verb, kwargs) == ("[ff03::1]:2112", "advertisement", {})


async def test_the_gateway_advertises_through_its_pinned_route() -> None:
    gateway, send = _gateway(
        multicast_address="[ff03::1]:2112",
        meshes=[
            MeshRoute(
                id="2p4ghz",
                technology="thread",
                timing=THREAD_TIMING,
                interface="wpan0",
                advertise_source="fdde:ad00:beef::1",
            )
        ],
    )
    await gateway.advertise_once()
    assert send.call_args.kwargs == {"interface": "wpan0", "source": "fdde:ad00:beef::1"}


def test_the_mesh_service_hands_each_mesh_route_to_the_gateway() -> None:
    """The route is the adapter's: its timing, its interface and the address it advertises from."""
    adapter = MagicMock()
    adapter.capabilities.technology = "thread"
    adapter.capabilities.timing = THREAD_TIMING
    adapter.interface = "wpan0"
    adapter.advertise_source = "fdde:ad00:beef::1"
    service = MeshService(multicast_address="[ff03::2]:2112", meshes=[Mesh(radio="2p4ghz", adapter=adapter)])
    assert service._multicast_address == "[ff03::2]:2112"
    assert service._routes() == [
        MeshRoute(
            id="2p4ghz",
            technology="thread",
            timing=THREAD_TIMING,
            interface="wpan0",
            advertise_source="fdde:ad00:beef::1",
        )
    ]


async def test_a_mesh_whose_advertisement_cannot_be_sent_is_logged_once_and_on_recovery(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A stopped Thread radio service takes wpan0 with it; the gateway once logged a traceback every 15 s."""
    gateway, send = _gateway(
        meshes=[
            MeshRoute(id="subghz", technology="wisun", timing=WISUN_TIMING),
            MeshRoute(id="2p4ghz", technology="thread", timing=THREAD_TIMING, interface="wpan0"),
        ],
    )

    async def _no_wpan0(*_args: Any, **kwargs: Any) -> None:
        if kwargs.get("interface") == "wpan0":
            raise OSError(19, "No such device")

    send.side_effect = _no_wpan0
    caplog.set_level("DEBUG", logger="src.mesh.gateway")

    for _ in range(4):
        await gateway.advertise_once()
    send.side_effect = None
    await gateway.advertise_once()
    await gateway.advertise_once()

    lines = [(r.levelname, r.getMessage(), r.exc_info is not None) for r in caplog.records]
    above_debug = [line for line in lines if "advertisement" in line[1] and line[0] != "DEBUG"]
    assert [(level, tb) for level, _msg, tb in above_debug] == [("WARNING", False), ("INFO", False)]
    assert "2p4ghz" in above_debug[0][1]
    assert "No such device" in above_debug[0][1]
    assert "2p4ghz" in above_debug[1][1]
    assert "4 failed" in above_debug[1][1]
    assert gateway.sweeps["subghz"].advertisement_failing_since is None
    assert gateway.sweeps["2p4ghz"].advertisement_failures == 0


async def test_an_unexpected_advertisement_failure_keeps_its_traceback(caplog: pytest.LogCaptureFixture) -> None:
    gateway, send = _gateway()
    send.side_effect = ValueError("a bug, not a missing interface")

    await gateway.advertise_once()
    await gateway.advertise_once()

    errors = [r for r in caplog.records if r.levelname == "ERROR"]
    assert len(errors) == 1
    assert errors[0].exc_info is not None
