# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""A mesh per radio: the radio files, the meshes built from them, and how nodes are attributed.

A two-radio gateway runs a mesh on each radio whose file names a protocol, and each mesh is
polled and advertised on by itself. A node's mesh is the one whose interface
carries its address's prefix; a gateway with one mesh puts every node on it.
"""

from __future__ import annotations

import asyncio
import contextlib
from typing import TYPE_CHECKING, Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.infrastructure.radio.radio_files import core_radio_protocols
from src.mesh.border_router.factory import create_meshes
from src.mesh.border_router.radios import RadioProtocol, RadioProtocols, read_radio_config
from src.mesh.coap_rpc import THREAD_TIMING, WISUN_TIMING
from src.mesh.gateway import MeshGateway
from src.mesh.interface_prefixes import interface_networks, mesh_by_prefix
from src.mesh.mesh_sweep import MeshRoute

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

pytestmark = pytest.mark.unit


def _radio(tmp_path: Path, radio: str, text: str) -> None:
    (tmp_path / f"{radio}.conf").write_text(text)


# ── The radio files ────────────────────────────────────────────────────


def test_a_radio_file_names_its_protocol_and_settings(tmp_path: Path) -> None:
    _radio(tmp_path, "subghz", "# written by gateway-server\nPROTOCOL=wisun\nNETWORK_NAME=Lab-Net-1\nSIZE=SMALL\n")
    config = read_radio_config(tmp_path, "subghz")
    assert config.protocol == "wisun"
    assert config.settings == {"NETWORK_NAME": "Lab-Net-1", "SIZE": "SMALL"}


def test_a_missing_radio_file_is_off(tmp_path: Path) -> None:
    assert read_radio_config(tmp_path, "2p4ghz").protocol == "off"


def test_values_are_taken_literally_and_malformed_lines_skipped(tmp_path: Path) -> None:
    _radio(tmp_path, "2p4ghz", "PROTOCOL=thread\r\nNETWORK_NAME=a=b $(x)\nlower=case\nnot a setting\n")
    config = read_radio_config(tmp_path, "2p4ghz")
    assert config.protocol == "thread"
    assert config.settings == {"NETWORK_NAME": "a=b $(x)"}


# ── The meshes built from them ─────────────────────────────────────────

CORE = RadioProtocols(core_radio_protocols(openthread_container="openthread"))
#: A made-up protocol the 2.4 GHz radio runs with no platform mesh.
ACME = RadioProtocol(radio="2p4ghz", id="acme", label="Acme", container="acme", border_router=None)


def _meshes(radio_dir: Path | None, **kwargs: Any) -> list[tuple[str, str]]:
    meshes = create_meshes(
        radio_dir=str(radio_dir) if radio_dir is not None else None,
        protocols=kwargs.get("protocols", CORE),
        configured=kwargs.get("configured"),
        product_default=kwargs.get("product_default", "wsbrd"),
        mock_mesh_implied=False,
        mock_technology=kwargs.get("mock_technology", "wisun"),
    )
    return [(mesh.id, mesh.adapter.kind) for mesh in meshes]


def test_each_radio_with_a_protocol_is_a_mesh(tmp_path: Path) -> None:
    _radio(tmp_path, "subghz", "PROTOCOL=wisun\nNETWORK_NAME=n\n")
    _radio(tmp_path, "2p4ghz", "PROTOCOL=thread\nNETWORK_NAME=t\n")
    assert _meshes(tmp_path) == [("subghz", "wsbrd"), ("2p4ghz", "openthread")]


def test_every_radio_off_is_no_mesh(tmp_path: Path) -> None:
    _radio(tmp_path, "subghz", "PROTOCOL=off\n")
    assert _meshes(tmp_path) == []


def test_a_protocol_the_radio_cannot_run_leaves_it_off(tmp_path: Path) -> None:
    _radio(tmp_path, "subghz", "PROTOCOL=thread\n")
    _radio(tmp_path, "2p4ghz", "PROTOCOL=thread\nNETWORK_NAME=t\n")
    assert _meshes(tmp_path) == [("2p4ghz", "openthread")]


def test_a_protocol_with_no_platform_mesh_builds_none(tmp_path: Path) -> None:
    _radio(tmp_path, "subghz", "PROTOCOL=wisun\nNETWORK_NAME=n\n")
    _radio(tmp_path, "2p4ghz", "PROTOCOL=acme\n")
    with_acme = RadioProtocols((*CORE, ACME))
    assert _meshes(tmp_path, protocols=with_acme) == [("subghz", "wsbrd")]
    assert _meshes(tmp_path) == [("subghz", "wsbrd")], "a protocol nobody registered leaves the radio off"


def test_the_registry_refuses_off_an_unknown_radio_and_a_duplicate() -> None:
    with pytest.raises(ValueError, match="off"):
        RadioProtocols([RadioProtocol(radio="2p4ghz", id="off", label="Off", container="x", border_router=None)])
    with pytest.raises(ValueError, match="not a radio"):
        RadioProtocols([RadioProtocol(radio="5ghz", id="acme", label="Acme", container="x", border_router=None)])  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="two 'acme'"):
        RadioProtocols([ACME, ACME])


def test_radio_files_win_over_border_router(tmp_path: Path) -> None:
    _radio(tmp_path, "2p4ghz", "PROTOCOL=thread\nNETWORK_NAME=t\n")
    assert _meshes(tmp_path, configured="wsbrd") == [("2p4ghz", "openthread")]


def test_without_radio_files_one_mesh_on_the_radio_its_technology_uses() -> None:
    assert _meshes(None) == [("subghz", "wsbrd")]
    assert _meshes(None, configured="mock", mock_technology="thread") == [("2p4ghz", "mock")]


def test_each_adapter_says_where_its_advertisement_goes(tmp_path: Path) -> None:
    _radio(tmp_path, "subghz", "PROTOCOL=wisun\nNETWORK_NAME=n\n")
    _radio(tmp_path, "2p4ghz", "PROTOCOL=thread\nNETWORK_NAME=t\n")
    meshes = create_meshes(
        radio_dir=str(tmp_path), protocols=CORE, configured=None, product_default="wsbrd", mock_mesh_implied=False
    )
    assert [(m.adapter.interface, m.adapter.advertise_source) for m in meshes] == [
        ("tun0", None),
        ("wpan0", "fdde:ad00:beef::1"),
    ]


# ── Telling a node's mesh by prefix ────────────────────────────────────

# Two global addresses, one on each mesh interface, and a link-local one that
# says nothing about which mesh a node is on.
IF_INET6 = """\
fd120000000000000000000000000001 05 40 00 80   tun0
fddead00beef00000000000000000001 06 40 00 80  wpan0
fe800000000000000000000000000001 06 40 20 80  wpan0
00000000000000000000000000000001 01 80 10 80     lo
"""


def test_interface_networks_reads_the_routable_prefixes(tmp_path: Path) -> None:
    table = tmp_path / "if_inet6"
    table.write_text(IF_INET6)
    networks = {name: [str(n) for n in nets] for name, nets in interface_networks(table).items()}
    assert networks == {"tun0": ["fd12::/64"], "wpan0": ["fdde:ad00:beef::/64"]}


def test_a_node_is_on_the_mesh_whose_interface_holds_its_prefix(tmp_path: Path) -> None:
    table = tmp_path / "if_inet6"
    table.write_text(IF_INET6)
    interfaces = {"subghz": "tun0", "2p4ghz": "wpan0"}
    assert mesh_by_prefix("fd12::abcd", interfaces, table) == "subghz"
    assert mesh_by_prefix("fdde:ad00:beef::1234", interfaces, table) == "2p4ghz"
    assert mesh_by_prefix("fd99::1", interfaces, table) is None
    assert mesh_by_prefix("not an address", interfaces, table) is None


def test_an_unreadable_table_holds_no_prefix(tmp_path: Path) -> None:
    assert mesh_by_prefix("fd12::1", {"subghz": "tun0"}, tmp_path / "missing") is None


# ── The gateway, per mesh ──────────────────────────────────────────────

TWO_MESHES = [
    MeshRoute(id="subghz", technology="wisun", timing=WISUN_TIMING, interface="tun0"),
    MeshRoute(
        id="2p4ghz", technology="thread", timing=THREAD_TIMING, interface="wpan0", advertise_source="fdde:ad00:beef::1"
    ),
]


def _gateway(meshes: list[MeshRoute] | None = None, mesh_of: Any = None, **config: Any) -> MeshGateway:
    udp = MagicMock()
    udp.send_rpc = AsyncMock()
    gateway = MeshGateway(MagicMock(), udp, meshes=meshes, mesh_of=mesh_of, mesh_config=config or None)
    gateway._sync_manager_factory = lambda mac, _status: MagicMock()
    return gateway


async def test_a_registration_lands_on_the_mesh_of_its_prefix() -> None:
    gateway = _gateway(TWO_MESHES, mesh_of=lambda a: "2p4ghz" if a.startswith("fdde:") else "subghz")
    await gateway.handle_registration(("fdde:ad00:beef::7", 2113), ["0011223344556677"])
    await gateway.handle_registration(("fd12::9", 2113), ["8899aabbccddeeff"])
    assert gateway.registered_nodes["0011223344556677"].mesh_id == "2p4ghz"
    assert gateway.registered_nodes["8899aabbccddeeff"].mesh_id == "subghz"
    assert [n.mac for n in gateway.nodes_on("2p4ghz")] == ["0011223344556677"]


async def test_a_node_that_registers_from_the_other_mesh_moves() -> None:
    gateway = _gateway(TWO_MESHES, mesh_of=lambda a: "2p4ghz" if a.startswith("fdde:") else "subghz")
    await gateway.handle_registration(("fd12::9", 2113), ["0011223344556677"])
    await gateway.handle_registration(("fdde:ad00:beef::9", 2113), ["0011223344556677"])
    assert gateway.registered_nodes["0011223344556677"].mesh_id == "2p4ghz"


async def test_an_address_in_no_mesh_is_counted_on_the_first() -> None:
    gateway = _gateway(TWO_MESHES, mesh_of=lambda _a: None)
    await gateway.handle_registration(("fd99::1", 2113), ["0011223344556677"])
    assert gateway.registered_nodes["0011223344556677"].mesh_id == "subghz"


async def test_with_no_mesh_a_registration_is_ignored() -> None:
    gateway = _gateway([])
    await gateway.handle_registration(("fd12::1", 2113), ["0011223344556677"])
    assert gateway.registered_nodes == {}


async def test_each_mesh_gets_its_own_advertisement() -> None:
    gateway = _gateway(TWO_MESHES)
    await gateway.advertise_once()
    routes = [call.kwargs for call in gateway.udp_rpc.send_rpc.await_args_list]
    assert routes == [{"interface": "tun0"}, {"interface": "wpan0", "source": "fdde:ad00:beef::1"}]


async def test_one_mesh_failing_to_advertise_does_not_silence_the_other() -> None:
    gateway = _gateway(TWO_MESHES)
    gateway.udp_rpc.send_rpc.side_effect = [OSError("no route"), None]
    await gateway.advertise_once()
    assert gateway.udp_rpc.send_rpc.await_count == 2
    assert gateway.sweeps["subghz"].last_advertisement_at is None
    assert gateway.sweeps["2p4ghz"].last_advertisement_at is not None


async def _eventually(condition: Callable[[], bool], *, within: float = 2.0) -> bool:
    """True as soon as ``condition`` holds, False if it has not within ``within`` seconds."""
    deadline = asyncio.get_running_loop().time() + within
    while not condition():
        if asyncio.get_running_loop().time() >= deadline:
            return False
        await asyncio.sleep(0.01)
    return True


async def test_each_mesh_advertises_at_its_own_interval() -> None:
    gateway = _gateway(TWO_MESHES)
    gateway.update_config({"advertisement_interval": 0.05}, mesh_id="subghz")
    gateway.update_config({"advertisement_interval": 60}, mesh_id="2p4ghz")
    sent: list[list[str]] = []

    async def record(sweeps: Any = None) -> None:
        sent.append([s.id for s in sweeps] if sweeps is not None else list(gateway.sweeps))

    gateway.advertise_once = record  # type: ignore[method-assign]
    gateway._advertise_ready.set()
    task = asyncio.create_task(gateway.advertise_periodically())
    try:
        # Waits for each send rather than sleeping a fixed time, so a loaded
        # machine (the suite runs in parallel) is slower, never wrong.
        assert await _eventually(lambda: len(sent) >= 3), "the fast mesh never advertised again"
        assert all(ids == ["subghz"] for ids in sent[1:])

        seen = len(sent)
        gateway.broadcast_word_changed()
        assert await _eventually(lambda: ["subghz", "2p4ghz"] in sent[seen:]), (
            "a changed status word goes out on every mesh"
        )
    finally:
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task


def test_tuning_goes_to_every_mesh_or_the_one_named() -> None:
    gateway = _gateway(TWO_MESHES, polling_interval=7, advertisement_interval=12)
    assert [s.tuning["polling_interval"] for s in gateway.sweeps.values()] == [7, 7]
    assert [s.tuning["advertisement_interval"] for s in gateway.sweeps.values()] == [12, 12]
    assert "polling_interval" not in gateway.config
    assert "advertisement_interval" not in gateway.config

    gateway.update_config({"polling_interval": 2, "max_concurrent_polls": 4}, mesh_id="2p4ghz")
    assert gateway.sweeps["subghz"].tuning["polling_interval"] == 7
    assert gateway.sweeps["2p4ghz"].tuning["polling_interval"] == 2
    assert gateway.sweeps["2p4ghz"].poll_semaphore._value == 4


async def test_a_silent_mesh_stalls_alone() -> None:
    """One mesh's nodes not answering stalls that mesh's count only."""
    gateway = _gateway(TWO_MESHES, mesh_of=lambda a: "2p4ghz" if a.startswith("fdde:") else "subghz")
    await gateway.handle_registration(("fd12::9", 2113), ["aa"])
    await gateway.handle_registration(("fdde:ad00:beef::9", 2113), ["bb"])
    answering, silent = gateway.registered_nodes["aa"], gateway.registered_nodes["bb"]
    for sweep, node, answered in (
        (gateway.sweeps["subghz"], answering, True),
        (gateway.sweeps["2p4ghz"], silent, False),
    ):
        pre = sweep.begin_cycle([node])
        if answered:
            node._connectivity.response_count += 1
        sweep.end_cycle([node], pre, lambda _mac: False)
    assert gateway.sweeps["subghz"].consecutive_all_timeout_cycles == 0
    assert gateway.sweeps["2p4ghz"].consecutive_all_timeout_cycles == 1
    assert gateway.stall_cycles() == {"subghz": 0, "2p4ghz": 1}

    up, stalled = gateway.mesh_report("subghz", None), gateway.mesh_report("2p4ghz", False)
    assert (up.node_macs, up.stall_cycles, up.stall_seconds, up.technology) == (("aa",), 0, None, "wisun")
    assert (stalled.node_macs, stalled.stall_cycles, stalled.technology) == (("bb",), 1, "thread")
    assert stalled.stall_seconds is not None
    assert stalled.cycle.completed_targets == 1
    assert stalled.cycle.completed_replies == 0


async def test_a_change_made_as_a_wait_times_out_still_goes_out_on_every_mesh() -> None:
    gateway = _gateway(TWO_MESHES)
    gateway.update_config({"advertisement_interval": 60}, mesh_id="subghz")
    gateway.update_config({"advertisement_interval": 60}, mesh_id="2p4ghz")
    sent: list[list[str]] = []

    async def record(sweeps: Any = None) -> None:
        sent.append([s.id for s in sweeps] if sweeps is not None else list(gateway.sweeps))

    gateway.advertise_once = record  # type: ignore[method-assign]
    gateway._advertise_ready.set()
    real_wait_for = asyncio.wait_for
    calls = 0

    async def times_out_as_the_flag_is_set(awaitable: Any, timeout: float | None) -> Any:
        # The second wait (the first in the recurring loop) ends in a timeout at
        # the moment the status word changes, as a cancelled wait can.
        nonlocal calls
        calls += 1
        if calls == 2:
            awaitable.close()
            gateway.broadcast_word_changed()
            raise TimeoutError
        return await real_wait_for(awaitable, timeout)

    with patch("src.mesh.gateway.asyncio.wait_for", times_out_as_the_flag_is_set):
        task = asyncio.create_task(gateway.advertise_periodically())
        try:
            for _ in range(100):
                if ["subghz", "2p4ghz"] in sent[1:]:
                    break
                await asyncio.sleep(0.01)
        finally:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task
    assert ["subghz", "2p4ghz"] in sent[1:], "the change was lost with the timed-out wait"
