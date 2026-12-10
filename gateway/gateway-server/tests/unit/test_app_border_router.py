# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The composition root builds its meshes over the border routers the settings name.

``_init_mesh`` resolves the gateway's meshes (``create_meshes``): with
``RADIO_DIR``, one per radio whose file names a protocol; without it, the one
``BORDER_ROUTER`` names (explicit value, else a start that implies a mock mesh,
else the product default). It hands the built meshes to the mesh service. These
tests drive ``_init_mesh`` with the mesh service stubbed, so they check the
choice and the wiring, not the transport.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import TYPE_CHECKING, Any
from unittest.mock import AsyncMock, MagicMock

import pytest

import src.app as app_module
from src.app import _init_mesh, create_app
from src.composition.contract import PackRegistration
from src.infrastructure.radio.radio_files import core_radio_protocols
from src.infrastructure.tasks.service_registry import ServiceRegistry
from src.mesh.border_router.radios import RadioProtocol, RadioProtocols
from src.mesh.border_router.wsbrd_dbus import DBusBorderRouterControlClient
from src.mesh.border_router_control import MockBorderRouterControlClient

if TYPE_CHECKING:
    from pathlib import Path

    from src.mesh.border_router.radios import Mesh

pytestmark = pytest.mark.unit


def _settings(*, border_router: str | None = None, dev_endpoints: bool = False, **overrides: Any) -> Any:
    values: dict[str, Any] = {
        "RADIO_DIR": None,
        "BORDER_ROUTER": border_router,
        "DEV_ENABLE_DEV_ENDPOINTS": dev_endpoints,
        "MESH_NODE_STUCK_THRESHOLD_SEC": 60.0,
        "MESH_ADVERTISE_GROUP": "ff03::1",
        "OPENTHREAD_CTL_SOCKET": "/run/openthread/openthread-wpan0.sock",
        "OPENTHREAD_CONTAINER": "openthread",
        "OPENTHREAD_RCP_RESET_COMMAND": "/usr/local/bin/rcp-reset.sh",
        "OPENTHREAD_GATEWAY_ADDRESS": "fdde:ad00:beef::1",
        "MOCK_MESH_TECHNOLOGY": "wisun",
    }
    values.update(overrides)
    return SimpleNamespace(**values)


@pytest.fixture
def mesh_services(monkeypatch: pytest.MonkeyPatch) -> list[Any]:
    """Stub MeshService; record what each construction was handed."""
    built: list[Any] = []

    def _mesh_service(**kwargs: Any) -> Any:
        service = MagicMock(name="MeshService")
        service.kwargs = kwargs
        service.start = AsyncMock()
        service.stop = AsyncMock()
        service.gateway = SimpleNamespace(registered_nodes={})
        built.append(service)
        return service

    monkeypatch.setattr(app_module, "MeshService", _mesh_service)
    monkeypatch.setattr("src.mesh._aiocoap_patches.apply", lambda: None)
    return built


async def _init(settings: Any, **kwargs: Any) -> tuple[Any, tuple[Mesh, ...], ServiceRegistry]:
    services = ServiceRegistry()
    protocols = RadioProtocols(core_radio_protocols(openthread_container=settings.OPENTHREAD_CONTAINER))
    mesh_service, meshes, _commands = await _init_mesh(settings, services, radio_protocols=protocols, **kwargs)
    return mesh_service, meshes, services


async def _one_mesh(settings: Any, **kwargs: Any) -> tuple[Any, Mesh, ServiceRegistry]:
    mesh_service, meshes, services = await _init(settings, **kwargs)
    (mesh,) = meshes
    assert mesh_service.kwargs["meshes"] == meshes
    return mesh_service, mesh, services


async def test_the_default_product_runs_wsbrd_over_dbus(mesh_services: list[Any]) -> None:
    _, mesh, _ = await _one_mesh(_settings())
    assert (mesh.id, mesh.adapter.kind) == ("subghz", "wsbrd")
    assert type(mesh.adapter.network_refresh) is DBusBorderRouterControlClient


async def test_a_product_that_defaults_to_mock_gets_the_mock(mesh_services: list[Any]) -> None:
    _, mesh, _ = await _one_mesh(_settings(), border_router_default="mock")
    assert mesh.adapter.kind == "mock"
    assert type(mesh.adapter.network_refresh) is MockBorderRouterControlClient


async def test_the_mock_mesh_takes_the_shape_the_setting_names(mesh_services: list[Any]) -> None:
    """MOCK_MESH_TECHNOLOGY=thread lets a laptop draw the Thread map with no radio,
    on the radio a Thread mesh runs on."""
    _, thread, _ = await _one_mesh(_settings(MOCK_MESH_TECHNOLOGY="thread"), border_router_default="mock")
    assert (thread.id, thread.technology) == ("2p4ghz", "thread")
    _, wisun, _ = await _one_mesh(_settings(), border_router_default="mock")
    assert (wisun.id, wisun.technology) == ("subghz", "wisun")


async def test_dev_endpoints_still_mean_a_mock_mesh(mesh_services: list[Any]) -> None:
    """Local dev entry points and every test harness start this way and never
    name a border router; they must keep the mock mesh they have always had."""
    _, mesh, _ = await _one_mesh(_settings(dev_endpoints=True))
    assert mesh.adapter.kind == "mock"


async def test_an_explicit_setting_overrides_dev_endpoints(mesh_services: list[Any]) -> None:
    _, mesh, _ = await _one_mesh(_settings(border_router="wsbrd", dev_endpoints=True))
    assert mesh.adapter.kind == "wsbrd"


async def test_the_mock_tree_is_drawn_over_the_live_registry(mesh_services: list[Any]) -> None:
    mesh_service, mesh, _ = await _one_mesh(_settings(), border_router_default="mock")
    mesh_service.gateway.registered_nodes = {"a": SimpleNamespace(mac="wp_000"), "b": SimpleNamespace(mac="wp_001")}
    entries = await mesh.adapter.topology_client.get_routing_graph()
    assert {e.node_ipv6 for e in entries} == {"wp_000", "wp_001"}


async def test_the_adapters_are_registered_for_shutdown_under_the_roster_names(mesh_services: list[Any]) -> None:
    """The services a boot starts are a fixed roster: the mesh, then the
    border-router control adapters under one name."""
    _, _, services = await _init(_settings())
    assert services.started == ["mesh", "border-router-control"]


async def test_the_mesh_advertises_to_the_group_the_settings_name(mesh_services: list[Any]) -> None:
    mesh_service, _, _ = await _init(_settings(MESH_ADVERTISE_GROUP="ff03::2"))
    assert mesh_service.kwargs["multicast_address"] == "[ff03::2]:2112"


async def test_the_default_advertisement_group_is_the_one_the_mesh_always_sent_to(mesh_services: list[Any]) -> None:
    mesh_service, _, _ = await _init(_settings())
    assert mesh_service.kwargs["multicast_address"] == "[ff03::1]:2112"


async def test_openthread_runs_the_mesh_over_the_thread_radio(mesh_services: list[Any]) -> None:
    _, mesh, services = await _one_mesh(
        _settings(
            border_router="openthread",
            OPENTHREAD_CTL_SOCKET="/run/ot/ctl.sock",
            OPENTHREAD_CONTAINER="thread-radio",
            OPENTHREAD_RCP_RESET_COMMAND="/opt/reset --line GPIO23",
            OPENTHREAD_GATEWAY_ADDRESS="fdde:ad00:beef::7",
        )
    )
    adapter: Any = mesh.adapter
    assert (mesh.id, adapter.kind) == ("2p4ghz", "openthread")
    assert adapter.network_refresh is None
    assert adapter._ctl.socket_path == "/run/ot/ctl.sock"
    assert adapter._container_name == "thread-radio"
    assert adapter._rcp_reset_command == ("/opt/reset", "--line", "GPIO23")
    # Its advertisement leaves by wpan0 from the address the radio service pins.
    assert (adapter.interface, adapter.advertise_source) == ("wpan0", "fdde:ad00:beef::7")
    assert services.started == ["mesh", "border-router-control"]


async def test_radio_files_run_a_mesh_on_each_radio(mesh_services: list[Any], tmp_path: Path) -> None:
    """A two-radio gateway: a mesh per radio whose file names a protocol, BORDER_ROUTER unread."""
    (tmp_path / "subghz.conf").write_text("PROTOCOL=wisun\nNETWORK_NAME=n\n")
    (tmp_path / "2p4ghz.conf").write_text("PROTOCOL=thread\nNETWORK_NAME=t\n")
    mesh_service, meshes, _ = await _init(_settings(RADIO_DIR=str(tmp_path), border_router="mock"))
    assert [(m.id, m.adapter.kind) for m in meshes] == [("subghz", "wsbrd"), ("2p4ghz", "openthread")]
    assert mesh_service.kwargs["meshes"] == meshes


async def test_every_radio_off_starts_the_gateway_with_no_mesh(mesh_services: list[Any], tmp_path: Path) -> None:
    (tmp_path / "subghz.conf").write_text("PROTOCOL=off\n")
    mesh_service, meshes, services = await _init(_settings(RADIO_DIR=str(tmp_path)))
    assert meshes == ()
    assert mesh_service.kwargs["meshes"] == ()
    assert services.started == ["mesh", "border-router-control"]


def test_create_app_records_the_product_default() -> None:
    assert create_app(packs=[], border_router_default="mock").state.border_router_default == "mock"
    assert create_app(packs=[]).state.border_router_default == "wsbrd"


def test_create_app_builds_the_radio_protocols_from_the_cores_and_each_packs() -> None:
    acme = RadioProtocol(radio="2p4ghz", id="acme", label="Acme", container="acme", border_router=None)
    protocols = create_app(packs=[PackRegistration(id="acme", radio_protocols=(acme,))]).state.radio_protocols
    assert [(p.radio, p.id, p.container) for p in protocols] == [
        ("subghz", "wisun", "wsbrd"),
        ("2p4ghz", "thread", "openthread"),
        ("2p4ghz", "acme", "acme"),
    ]
    assert [p.id for p in create_app(packs=[]).state.radio_protocols.on("2p4ghz")] == ["thread"]
