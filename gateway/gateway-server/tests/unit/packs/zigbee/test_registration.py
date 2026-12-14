# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""What the Zigbee pack registers: its radio protocol, its routes' roles and its listener.

Switching the 2.4 GHz radio to Zigbee from the mesh settings
(``PUT /api/v1/gateway/meshes/2p4ghz {"protocol": "zigbee"}``) needs no
settings: the file gets ``PROTOCOL=zigbee`` and channel 25 when it names none,
a channel already there is kept, Thread's container and ``zigbee2mqtt``
restart, and the gateway restarts because the set of meshes changed.
"""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING
from unittest.mock import MagicMock

import pytest
from fastapi import FastAPI
from fastapi.routing import APIRoute

from src.api.authz.require import declared_min_role
from src.core.auth.roles import Role
from src.core.gateway.use_cases.commands.configure_mesh import configure_mesh
from src.core.gateway.use_cases.schemas.mesh_config_schemas import MeshConfigUpdate, MeshTuning
from src.infrastructure.radio.radio_files import RadioFileStore, core_radio_protocols
from src.mesh.border_router.radios import RadioProtocols, read_radio_config
from src.packs.zigbee.bridge import ZigbeeBridge
from src.packs.zigbee.registration import zigbee_protocol, zigbee_registration
from src.packs.zigbee.router import build_router
from tests.unit.packs.zigbee.fake_broker import FakeBroker

if TYPE_CHECKING:
    from pathlib import Path

    from fastapi.dependencies.models import Dependant

pytestmark = pytest.mark.unit

PROTOCOLS = RadioProtocols((*core_radio_protocols(openthread_container="openthread"), zigbee_protocol()))


# ── The radio protocol ───────────────────────────────────────────────────


def test_zigbee_runs_on_the_2p4ghz_radio_with_no_mesh() -> None:
    [protocol] = zigbee_registration(ZigbeeBridge()).radio_protocols
    assert (protocol.radio, protocol.id, protocol.label, protocol.container, protocol.mesh) == (
        "2p4ghz",
        "zigbee",
        "Zigbee",
        "zigbee2mqtt",
        False,
    )
    assert protocol.settings_field is None
    assert protocol.owned_keys == frozenset()
    assert protocol.firmware_image is None


def test_a_host_that_flashes_its_radio_names_the_image() -> None:
    [protocol] = zigbee_registration(ZigbeeBridge(), firmware_image="zigbee_ncp.gbl").radio_protocols
    assert protocol.firmware_image == "zigbee_ncp.gbl"


class _Services:
    def __init__(self) -> None:
        self.restarted: list[str] = []
        self.gateway_restarts = 0

    async def restart(self, protocol: str) -> None:
        self.restarted.append(protocol)

    def restart_gateway(self) -> None:
        self.gateway_restarts += 1


class _Tuning:
    def get(self, _radio: str) -> MeshTuning:
        return MeshTuning()

    def save(self, _radio: str, _update: object) -> MeshTuning:
        return MeshTuning()


async def _switch(radio_dir: Path, protocol: str = "zigbee") -> _Services:
    services = _Services()
    await configure_mesh(
        "2p4ghz",
        MeshConfigUpdate(protocol=protocol),
        files=RadioFileStore(radio_dir, PROTOCOLS),
        services=services,
        tuning=_Tuning(),
        protocols=PROTOCOLS,
    )
    return services


async def test_thread_to_zigbee_needs_no_settings(tmp_path: Path) -> None:
    (tmp_path / "2p4ghz.conf").write_text("PROTOCOL=thread\nNETWORK_NAME=NodeScale\nCHANNELS=15\nANTENNA=external\n")
    services = await _switch(tmp_path)

    config = read_radio_config(tmp_path, "2p4ghz")
    assert config.protocol == "zigbee"
    assert config.settings["CHANNEL"] == "25"
    assert config.settings["ANTENNA"] == "external"
    assert services.restarted == ["thread", "zigbee"]
    assert services.gateway_restarts == 1


async def test_a_channel_and_tx_power_already_set_are_kept(tmp_path: Path) -> None:
    (tmp_path / "2p4ghz.conf").write_text("PROTOCOL=off\nCHANNEL=20\nTX_POWER=10\n")
    await _switch(tmp_path)
    config = read_radio_config(tmp_path, "2p4ghz")
    assert config.settings["CHANNEL"] == "20"
    assert config.settings["TX_POWER"] == "10"


async def test_zigbee_back_to_off_stops_zigbee2mqtt(tmp_path: Path) -> None:
    (tmp_path / "2p4ghz.conf").write_text("PROTOCOL=zigbee\nCHANNEL=25\n")
    services = await _switch(tmp_path, protocol="off")
    assert read_radio_config(tmp_path, "2p4ghz").protocol == "off"
    assert services.restarted == ["zigbee"]
    assert services.gateway_restarts == 1


# ── The routes' roles ────────────────────────────────────────────────────


def _roles(dependant: Dependant) -> set[Role]:
    found: set[Role] = set()
    for dep in dependant.dependencies:
        role = declared_min_role(dep.call)
        if role is not None:
            found.add(role)
        found |= _roles(dep)
    return found


def test_every_route_declares_one_minimum_role() -> None:
    table = {
        f"{method} {r.path}": _roles(r.dependant)
        for r in build_router(MagicMock()).routes
        if isinstance(r, APIRoute)
        for method in sorted(r.methods)
    }
    base = "/api/v1/zigbee"
    assert table == {
        f"GET {base}/devices": {Role.VIEWER},
        f"GET {base}/devices/{{ieee}}": {Role.VIEWER},
        f"GET {base}/network": {Role.VIEWER},
        f"POST {base}/permit-join": {Role.OPERATOR},
        f"POST {base}/devices/{{ieee}}/rename": {Role.OPERATOR},
        f"POST {base}/devices/{{ieee}}/remove": {Role.OPERATOR},
        f"POST {base}/devices/{{ieee}}/interview": {Role.OPERATOR},
        f"POST {base}/devices/{{ieee}}/reconfigure": {Role.OPERATOR},
    }


# ── The listener ─────────────────────────────────────────────────────────


async def test_the_registration_starts_the_listener_and_stops_it() -> None:
    broker = FakeBroker()
    bridge = ZigbeeBridge(url=lambda: "mqtt://127.0.0.1:1883", transport_factory=broker.factory, settle_s=0.5)
    (step,) = zigbee_registration(bridge).state_inits
    assert step.name == "zigbee"
    stop = step.init(FastAPI())
    assert stop is not None
    for _ in range(400):
        if bridge.connected:
            break
        await asyncio.sleep(0.005)
    assert bridge.connected
    await stop()
    assert not bridge.connected
    assert broker.stops == 1


def test_the_reference_application_composes_zigbee() -> None:
    from src.composition.demo import packs

    assert [p.id for p in packs()] == ["demo", "zigbee"]
