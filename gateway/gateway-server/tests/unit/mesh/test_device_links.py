# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Device identity across meshes: the registry is keyed by device id, a link is a radio on a mesh.

A node with a coprocessor registers as ``[link_mac, device_id]``: the MAC of the radio it is using
and its main SoC's EUI-64, the same on either mesh. Only a registration moves a
device to a new link; the routing-graph seed resolves link MACs through the
link map and never moves anything (``src/mesh/device_links.py``).
"""

from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest

from src.mesh.border_router.contract import RoutedNode
from src.mesh.coap_rpc import THREAD_TIMING, WISUN_TIMING
from src.mesh.device_links import FLAP_WINDOW_SEC, MOVE_HOLDOFF_SEC, DeviceLinks, MeshLink, registration_ids
from src.mesh.feature_data import ConnectionStatus
from src.mesh.gateway import MeshGateway
from src.mesh.mesh_sweep import MeshRoute

pytestmark = pytest.mark.unit

WISUN, THREAD = "subghz", "2p4ghz"
TWO_MESHES = [
    MeshRoute(id=WISUN, technology="wisun", timing=WISUN_TIMING, interface="tun0"),
    MeshRoute(
        id=THREAD, technology="thread", timing=THREAD_TIMING, interface="wpan0", advertise_source="fdde:ad00:beef::1"
    ),
]
# A node with a coprocessor: its main SoC (the device id, and its Wi-SUN link) and its coprocessor (its Thread link).
DEVICE = "00:00:5E:EF:10:00:00:0B"
COPROC_MAC = "00:00:5E:EF:10:00:00:08"
WISUN_ADDR = "fd12:3456::200:5eef:1000:b"
THREAD_ADDR = "fdde:ad00:beef:0:1234:5678:9abc:def0"


class MemoryStore:
    """A ``LinkStore`` in a dict, standing in for the ``device_links`` table."""

    def __init__(self) -> None:
        self.rows: dict[tuple[str, str], MeshLink] = {}

    def load(self) -> list[MeshLink]:
        return list(self.rows.values())

    def save(self, links: Any) -> None:
        for link in links:
            self.rows[(link.mesh_id, link.link_mac)] = link

    def delete(self, device_id: str) -> None:
        self.rows = {key: link for key, link in self.rows.items() if link.device_id != device_id}


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    now = [1000.0]
    monkeypatch.setattr("src.mesh.gateway.monotonic", lambda: now[0])
    monkeypatch.setattr("src.mesh.gateway.epoch", lambda: 1_790_000_000.0 + now[0])
    return now


def _gateway(store: MemoryStore | None = None, *, strict_ids: bool = True) -> MeshGateway:
    udp = MagicMock()
    udp.send_rpc = AsyncMock()
    gateway = MeshGateway(
        MagicMock(),
        udp,
        meshes=TWO_MESHES,
        mesh_of=lambda a: THREAD if a.startswith("fdde:") else WISUN,
        links=DeviceLinks(store),
        strict_ids=strict_ids,
    )
    gateway._sync_manager_factory = lambda mac, _status: MagicMock()
    return gateway


async def _register(gateway: MeshGateway, address: str, *ids: str) -> None:
    await gateway.handle_registration((address, 2113), list(ids))


# --- the registration's ids -------------------------------------------------


def test_current_firmware_sends_the_link_then_the_device() -> None:
    assert registration_ids([COPROC_MAC, DEVICE], strict=True) == (COPROC_MAC, DEVICE)


def test_older_firmware_sends_one_mac_that_is_both() -> None:
    assert registration_ids([DEVICE], strict=True) == (DEVICE, DEVICE)


@pytest.mark.parametrize(
    "args",
    [[], [""], [COPROC_MAC, ""], ["00005EEF1000000B"], ["00:00:5e:ef:10:00:00:0b"], [COPROC_MAC, 7], [3]],
)
def test_on_real_radios_anything_but_an_eui64_is_dropped(args: list[Any]) -> None:
    assert registration_ids(args, strict=True) is None


def test_the_mock_fleets_names_pass_when_not_strict_but_an_empty_id_does_not() -> None:
    assert registration_ids(["tst_node-1"], strict=False) == ("tst_node-1", "tst_node-1")
    assert registration_ids([""], strict=False) is None
    assert registration_ids(["tst_node-1", " "], strict=False) is None


async def test_a_malformed_registration_adds_no_node() -> None:
    """An empty MAC adds no phantom node to be polled beside the real one."""
    gateway = _gateway()
    await _register(gateway, THREAD_ADDR, "", DEVICE)
    await _register(gateway, THREAD_ADDR, "")
    assert gateway.registered_nodes == {}


# --- registration and moves ---------------------------------------------------


async def test_a_wp2_on_thread_is_keyed_by_its_device_id_and_polled_through_its_coproc() -> None:
    gateway = _gateway()
    await _register(gateway, THREAD_ADDR, COPROC_MAC, DEVICE)

    twin = gateway.registered_nodes[DEVICE]
    assert list(gateway.registered_nodes) == [DEVICE]
    assert (twin.mesh_id, twin.link_mac) == (THREAD, COPROC_MAC)
    assert twin.uri == f"coap://[{THREAD_ADDR}]:5683"
    assert gateway.links.active(DEVICE) == MeshLink(THREAD, COPROC_MAC, DEVICE, THREAD_ADDR, twin_heard(gateway), True)


def twin_heard(gateway: MeshGateway) -> float | None:
    link = gateway.links.active(DEVICE)
    return link.last_heard if link is not None else None


async def test_older_firmware_keys_on_its_one_mac_as_before() -> None:
    gateway = _gateway()
    await _register(gateway, WISUN_ADDR, DEVICE)
    twin = gateway.registered_nodes[DEVICE]
    assert (twin.mesh_id, twin.link_mac) == (WISUN, DEVICE)


async def test_a_move_between_meshes_keeps_the_one_device(clock: list[float]) -> None:
    """The twin, and so everything keyed on the device id above it, stays; the old link goes inactive."""
    gateway = _gateway()
    await _register(gateway, THREAD_ADDR, COPROC_MAC, DEVICE)
    twin = gateway.registered_nodes[DEVICE]
    twin.mark_online()
    last_answer = 1_790_000_900.0
    twin.last_response_time = last_answer

    clock[0] += 600
    await _register(gateway, WISUN_ADDR, DEVICE, DEVICE)

    assert gateway.registered_nodes[DEVICE] is twin
    assert list(gateway.registered_nodes) == [DEVICE]
    assert (twin.mesh_id, twin.link_mac) == (WISUN, DEVICE)
    assert twin.uri == f"coap://[{WISUN_ADDR}]:5683"
    assert twin.needs_full_read is True
    assert f"coap://[{THREAD_ADDR}]:5683" not in gateway.nodes_by_uri
    links = gateway.links.links_of(DEVICE)
    assert [(link.mesh_id, link.link_mac, link.active) for link in links] == [
        (WISUN, DEVICE, True),
        (THREAD, COPROC_MAC, False),
    ]
    assert links[1].last_heard == last_answer
    assert [n.mac for n in gateway.nodes_on(THREAD)] == []


async def test_a_move_fires_the_registration_observers() -> None:
    """The devices context replaces the node's feature set from its next poll, which is a full read."""
    gateway = _gateway()
    seen: list[str] = []
    gateway.register_registration_observer(seen.append)
    await _register(gateway, THREAD_ADDR, COPROC_MAC, DEVICE)
    gateway.registered_nodes[DEVICE].mark_online()
    await _register(gateway, WISUN_ADDR, DEVICE, DEVICE)
    assert seen == [DEVICE]


async def test_a_move_back_soon_after_is_refused_then_taken_once_the_holdoff_passes(clock: list[float]) -> None:
    """One id registering alternately from two links is reported and rate-limited, not followed."""
    gateway = _gateway()
    await _register(gateway, THREAD_ADDR, COPROC_MAC, DEVICE)
    twin = gateway.registered_nodes[DEVICE]
    clock[0] += 100
    await _register(gateway, WISUN_ADDR, DEVICE, DEVICE)
    assert twin.mesh_id == WISUN

    clock[0] += MOVE_HOLDOFF_SEC / 2
    await _register(gateway, THREAD_ADDR, COPROC_MAC, DEVICE)
    assert (twin.mesh_id, twin.link_mac) == (WISUN, DEVICE)

    clock[0] += MOVE_HOLDOFF_SEC
    await _register(gateway, THREAD_ADDR, COPROC_MAC, DEVICE)
    assert (twin.mesh_id, twin.link_mac) == (THREAD, COPROC_MAC)


async def test_a_flap_is_recorded(clock: list[float]) -> None:
    from src.infrastructure.errors.error_store import get_error_store, init_error_store

    init_error_store(capacity=50)
    gateway = _gateway()
    await _register(gateway, THREAD_ADDR, COPROC_MAC, DEVICE)
    clock[0] += 100
    await _register(gateway, WISUN_ADDR, DEVICE, DEVICE)
    clock[0] += MOVE_HOLDOFF_SEC + 1
    await _register(gateway, THREAD_ADDR, COPROC_MAC, DEVICE)

    store = get_error_store()
    assert store is not None
    codes = [record["error_code"] for record in store.get_recent(50)]
    assert codes.count("mesh.device_link_flap") == 1


async def test_a_deliberate_round_trip_is_not_a_flap(clock: list[float]) -> None:
    """A deliberate move to Wi-SUN and back takes minutes, so it is not a flap."""
    from src.infrastructure.errors.error_store import get_error_store, init_error_store

    init_error_store(capacity=50)
    gateway = _gateway()
    await _register(gateway, THREAD_ADDR, COPROC_MAC, DEVICE)
    clock[0] += 100
    await _register(gateway, WISUN_ADDR, DEVICE, DEVICE)
    clock[0] += FLAP_WINDOW_SEC + 150
    await _register(gateway, THREAD_ADDR, COPROC_MAC, DEVICE)

    store = get_error_store()
    assert store is not None
    assert gateway.registered_nodes[DEVICE].mesh_id == THREAD
    assert "mesh.device_link_flap" not in [record["error_code"] for record in store.get_recent(50)]


# --- the routing-graph seed -------------------------------------------------


async def test_a_departed_link_still_in_the_routing_graph_moves_nothing(clock: list[float]) -> None:
    """Wi-SUN keeps a departed node in its graph for hours; the seed must not drag the device back."""
    gateway = _gateway()
    await _register(gateway, WISUN_ADDR, DEVICE, DEVICE)
    clock[0] += 600
    await _register(gateway, THREAD_ADDR, COPROC_MAC, DEVICE)

    assert gateway.seed_routed_nodes([RoutedNode(mac=DEVICE, ipv6=WISUN_ADDR)], WISUN) == 0
    twin = gateway.registered_nodes[DEVICE]
    assert (twin.mesh_id, twin.link_mac) == (THREAD, COPROC_MAC)
    assert list(gateway.registered_nodes) == [DEVICE]


async def test_after_a_restart_the_departed_link_resolves_from_the_store_and_adds_nothing(
    clock: list[float],
) -> None:
    store = MemoryStore()
    before = _gateway(store)
    await _register(before, WISUN_ADDR, DEVICE, DEVICE)
    clock[0] += 600
    await _register(before, THREAD_ADDR, COPROC_MAC, DEVICE)

    after = _gateway(store)
    assert after.seed_routed_nodes([RoutedNode(mac=DEVICE, ipv6=WISUN_ADDR)], WISUN) == 0
    assert after.registered_nodes == {}

    await _register(after, THREAD_ADDR, COPROC_MAC, DEVICE)
    assert (after.registered_nodes[DEVICE].mesh_id, after.registered_nodes[DEVICE].link_mac) == (THREAD, COPROC_MAC)


async def test_after_a_restart_a_device_on_its_seeded_link_is_seeded_under_its_device_id() -> None:
    store = MemoryStore()
    store.save([MeshLink(WISUN, "02:00:00:FF:FE:00:00:01", DEVICE, WISUN_ADDR, 1.0, True)])
    gateway = _gateway(store)

    assert gateway.seed_routed_nodes([RoutedNode(mac="02:00:00:FF:FE:00:00:01", ipv6=WISUN_ADDR)], WISUN) == 1
    twin = gateway.registered_nodes[DEVICE]
    assert (twin.link_mac, twin.status) == ("02:00:00:FF:FE:00:00:01", ConnectionStatus.OFFLINE)


async def test_an_unknown_routed_node_is_seeded_under_its_mac_until_it_registers_as_another_device() -> None:
    """The seed knows only link MACs; a registration naming another device replaces its guess."""
    gateway = _gateway()
    assert gateway.seed_routed_nodes([RoutedNode(mac=COPROC_MAC, ipv6=THREAD_ADDR)], THREAD) == 1
    assert list(gateway.registered_nodes) == [COPROC_MAC]

    await _register(gateway, THREAD_ADDR, COPROC_MAC, DEVICE)
    assert list(gateway.registered_nodes) == [DEVICE]
    assert gateway.nodes_by_uri[f"coap://[{THREAD_ADDR}]:5683"].mac == DEVICE


# --- the link map -----------------------------------------------------------


def test_links_persist_on_activation_only_when_they_change() -> None:
    saves: list[int] = []

    class CountingStore(MemoryStore):
        def save(self, links: Any) -> None:
            saves.append(len(links))
            super().save(links)

    store = CountingStore()
    links = DeviceLinks(store)

    links.activate(DEVICE, THREAD, COPROC_MAC, THREAD_ADDR, heard_at=1.0)
    links.activate(DEVICE, THREAD, COPROC_MAC, THREAD_ADDR, heard_at=1.2)
    assert saves == [1]

    links.activate(DEVICE, WISUN, DEVICE, WISUN_ADDR, heard_at=2.0, left_heard_at=1.5, now_monotonic=0.0)
    assert saves == [1, 2]
    assert store.rows[(THREAD, COPROC_MAC)].active is False
    assert store.rows[(THREAD, COPROC_MAC)].last_heard == 1.5
    assert DeviceLinks(store).active(DEVICE) == store.rows[(WISUN, DEVICE)]


def test_a_store_that_fails_costs_persistence_not_registration() -> None:
    store = MagicMock()
    store.load.side_effect = RuntimeError("database locked")
    store.save.side_effect = RuntimeError("database locked")
    links = DeviceLinks(store)
    links.activate(DEVICE, THREAD, COPROC_MAC, THREAD_ADDR, heard_at=1.0)
    assert links.device_of(THREAD, COPROC_MAC) == DEVICE


# --- a deleted device ---------------------------------------------------------


async def test_a_deleted_silent_device_loses_its_links(clock: list[float]) -> None:
    store = MemoryStore()
    gateway = _gateway(store)
    await _register(gateway, WISUN_ADDR, DEVICE, DEVICE)
    clock[0] += MOVE_HOLDOFF_SEC + 1
    await _register(gateway, THREAD_ADDR, COPROC_MAC, DEVICE)
    gateway.registered_nodes[DEVICE].status = ConnectionStatus.OFFLINE

    gateway.release_node(DEVICE)

    assert gateway.links.links_of(DEVICE) == []
    assert store.rows == {}


async def test_a_deleted_answering_device_keeps_its_links(clock: list[float]) -> None:
    store = MemoryStore()
    gateway = _gateway(store)
    await _register(gateway, THREAD_ADDR, COPROC_MAC, DEVICE)
    gateway.registered_nodes[DEVICE].record_successful_response()

    gateway.release_node(DEVICE)

    assert gateway.links.active(DEVICE) is not None
    assert list(store.rows) == [(THREAD, COPROC_MAC)]


def test_a_deleted_device_not_polled_since_a_restart_loses_its_links() -> None:
    store = MemoryStore()
    store.save([MeshLink(THREAD, COPROC_MAC, DEVICE, THREAD_ADDR, 1.0, active=True)])
    other = MeshLink(WISUN, "00:00:5E:EF:10:00:00:09", "00:00:5E:EF:10:00:00:09", WISUN_ADDR, 1.0, active=True)
    store.save([other])
    gateway = _gateway(store)

    gateway.release_node(DEVICE)

    assert gateway.links.device_of(THREAD, COPROC_MAC) is None
    assert list(store.rows.values()) == [other]
