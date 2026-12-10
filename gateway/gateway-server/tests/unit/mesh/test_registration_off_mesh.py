# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""A registration from off every mesh is refused and counted, and moves nothing.

The mesh ports listen on the host's other interfaces too, so a host on the LAN
can send a registration. A registration moves a node's record to the address
it came from, and the gateway then polls that address, so a LAN host that
registers a node's id would have its own numbers shown as the node's. Only a
source a mesh's interface holds may register; a
link-local source counts by the interface its scope id names.
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from typing import TYPE_CHECKING, Any
from unittest.mock import AsyncMock, MagicMock

import cbor2
import pytest

from src.mesh.coap_rpc import WISUN_TIMING
from src.mesh.gateway import MeshGateway
from src.mesh.interface_prefixes import source_in_meshes
from src.mesh.mesh_sweep import MeshRoute
from src.mesh.service import MeshService
from src.mesh.udp6_rpc import UDP6RPC

if TYPE_CHECKING:
    from pathlib import Path

pytestmark = pytest.mark.unit

# tun0 carries the Wi-SUN prefix, wpan0 the Thread one, eth0 the LAN's.
IF_INET6 = """\
fd123456000000000000000000000001 05 40 00 80   tun0
fddead00beef00000000000000000001 06 40 00 80  wpan0
fe800000000000000000000000000001 06 40 20 80  wpan0
fd990000000000000000000000000001 02 40 00 80   eth0
00000000000000000000000000000001 01 80 10 80     lo
"""
INDEXES = {2: "eth0", 5: "tun0", 6: "wpan0"}
MESH_INTERFACES = ("tun0", "wpan0")


def _table(tmp_path: Path) -> Path:
    table = tmp_path / "if_inet6"
    table.write_text(IF_INET6)
    return table


def _name(index: int) -> str:
    try:
        return INDEXES[index]
    except KeyError:
        raise OSError(f"no interface {index}") from None


def _in_mesh(tmp_path: Path, source: tuple[Any, ...]) -> bool:
    return source_in_meshes(source, MESH_INTERFACES, _table(tmp_path), _name)


# ── Which sources are a mesh's ─────────────────────────────────────────


def test_a_source_in_a_mesh_interfaces_prefix_is_a_mesh_s(tmp_path: Path) -> None:
    assert _in_mesh(tmp_path, ("fd12:3456::abcd", 2113, 0, 0))
    assert _in_mesh(tmp_path, ("fdde:ad00:beef::7", 2113))


def test_a_lan_source_is_not(tmp_path: Path) -> None:
    assert not _in_mesh(tmp_path, ("fd99::5", 2113, 0, 0))
    assert not _in_mesh(tmp_path, ("2001:db8::5", 2113, 0, 0))
    assert not _in_mesh(tmp_path, ("::1", 2113, 0, 0))
    assert not _in_mesh(tmp_path, ("::ffff:192.168.1.20", 2113, 0, 0))


def test_a_link_local_source_counts_by_its_interface(tmp_path: Path) -> None:
    assert _in_mesh(tmp_path, ("fe80::1234", 2113, 0, 5))
    assert not _in_mesh(tmp_path, ("fe80::1234", 2113, 0, 2))
    assert not _in_mesh(tmp_path, ("fe80::1234", 2113, 0, 9))
    # With no scope id it names no interface at all.
    assert not _in_mesh(tmp_path, ("fe80::1234", 2113, 0, 0))


def test_a_lan_link_local_source_rewritten_into_the_mesh_prefix_is_still_refused(tmp_path: Path) -> None:
    # The listener rewrites fe80::x to fd12:3456::x and keeps the scope id.
    assert not _in_mesh(tmp_path, ("fd12:3456::1234", 2113, 0, 2))
    assert _in_mesh(tmp_path, ("fd12:3456::1234", 2113, 0, 5))


def test_with_no_interface_table_no_source_is_a_mesh_s(tmp_path: Path) -> None:
    assert not source_in_meshes(("fd12:3456::1", 2113), MESH_INTERFACES, tmp_path / "missing", _name)
    assert not _in_mesh(tmp_path, ("not an address", 2113))


# ── The gateway ────────────────────────────────────────────────────────

NODE = "0011223344556677"


def _gateway(accepts: Any) -> MeshGateway:
    udp = MagicMock()
    udp.send_rpc = AsyncMock()
    gateway = MeshGateway(
        MagicMock(),
        udp,
        meshes=[MeshRoute(id="subghz", technology="wisun", timing=WISUN_TIMING, interface="tun0")],
        accepts_source=accepts,
    )
    gateway._sync_manager_factory = lambda _mac, _status: MagicMock()
    return gateway


async def test_a_registration_from_off_the_mesh_is_refused_and_counted(tmp_path: Path) -> None:
    gateway = _gateway(lambda source: _in_mesh(tmp_path, source))
    await gateway.handle_registration(("fd99::5", 2113, 0, 0), [NODE])
    assert gateway.registered_nodes == {}
    assert gateway.registrations_refused == 1


async def test_a_node_s_record_does_not_move_to_an_address_off_the_mesh(tmp_path: Path) -> None:
    gateway = _gateway(lambda source: _in_mesh(tmp_path, source))
    await gateway.handle_registration(("fd12:3456::7", 2113, 0, 0), [NODE])
    twin = gateway.registered_nodes[NODE]
    before = (twin.uri, twin.mesh_id, twin.registrations_received)

    await gateway.handle_registration(("fd99::5", 2113, 0, 0), [NODE])
    await gateway.handle_registration(("fd12:3456::1234", 2113, 0, 2), [NODE])

    twin = gateway.registered_nodes[NODE]
    assert (twin.uri, twin.mesh_id, twin.registrations_received) == before
    assert twin.uri == "coap://[fd12:3456::7]:5683"
    assert set(gateway.nodes_by_uri) == {"coap://[fd12:3456::7]:5683"}
    assert gateway.registrations_refused == 2


async def test_a_refused_address_is_recorded_once_per_interval_but_every_one_is_counted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = MagicMock()
    monkeypatch.setattr("src.mesh.gateway.get_error_store", lambda: store)
    gateway = _gateway(lambda source: _in_mesh(tmp_path, source))
    for _ in range(3):
        await gateway.handle_registration(("fd99::5", 2113, 0, 0), [NODE])
    assert gateway.registrations_refused == 3
    assert store.record.call_count == 1
    assert store.record.call_args.args[0].error_code == "mesh.registration_off_mesh"


async def test_without_a_filter_every_source_registers() -> None:
    gateway = _gateway(None)
    await gateway.handle_registration(("fd00::12", 2113), [NODE])
    assert NODE in gateway.registered_nodes
    assert gateway.registrations_refused == 0


# ── Which meshes are filtered ──────────────────────────────────────────


def _mesh(interface: str | None) -> Any:
    return SimpleNamespace(radio="r", id="r", adapter=SimpleNamespace(interface=interface))


def _service_filter(meshes: list[Any]) -> Any:
    service = MeshService(rpc=MagicMock(), udp_rpc=MagicMock())
    service._meshes = tuple(meshes)
    return service._source_filter()


def test_a_mesh_on_a_radio_is_filtered() -> None:
    assert _service_filter([_mesh("tun0")]) is not None
    assert _service_filter([_mesh("tun0"), _mesh("wpan0")]) is not None


def test_an_in_memory_mesh_is_not() -> None:
    assert _service_filter([_mesh(None)]) is None
    assert _service_filter([]) is None


# ── The listener keeps the scope id ────────────────────────────────────


async def test_the_listener_keeps_a_link_local_sender_s_scope_id() -> None:
    rpc = UDP6RPC()
    seen: list[tuple[Any, ...]] = []

    async def register(source: tuple[Any, ...], _args: list[Any]) -> None:
        seen.append(source)

    rpc.register_handler("register", register)
    protocol = UDP6RPC._UDP6ServerProtocol(rpc)
    protocol.datagram_received(cbor2.dumps(["register", [NODE]]), ("fe80::1234", 2113, 0, 2))
    for _ in range(20):
        if seen:
            break
        await asyncio.sleep(0)
    assert seen == [("fd12:3456::1234", 2113, 0, 2)]
