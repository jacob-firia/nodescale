# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""E2E test harness: boots the full gateway-server app with mock mesh nodes.

Patches transport classes with in-memory mocks, creates mock nodes from
the default scenario, boots the FastAPI app via httpx.AsyncClient +
ASGITransport, and exposes advertise()/poll()/client helpers.

Usage:
    @pytest.mark.e2e
    async def test_something(harness) -> None:
        await harness.advertise()
        await harness.poll()
        resp = await harness.client.get("/api/v1/nodes")
        assert resp.status_code == 200
"""

from __future__ import annotations

import logging
import os
from typing import TYPE_CHECKING, Any

# Pin mesh ports to defaults BEFORE importing mesh modules. base_node.py
# caches _GATEWAY_REGISTRATION_PORT at import time from MESH_UDP_PORT, so
# offset dev ports in a developer's .env would otherwise leave the mock nodes and the
# gateway disagreeing on the registration port.
os.environ["MESH_UDP_PORT"] = "2113"
os.environ["MESH_COAP_PORT"] = "5683"

import pytest
from tests.e2e._harness import E2EHarness
from tests.e2e._radios import FakeRadioServices, Xg2Radios

from src.infrastructure.radio import radio_files, radio_services
from src.infrastructure.radio.radio_files import RadioFileStore, core_radio_protocols
from src.mesh.border_router.radios import RadioProtocols
from src.mesh.wire import COAP_PORT
from src.simulation.mock.addressing import mock_node_addr
from src.simulation.mock.core.base_node import MockNode
from src.simulation.mock.mesh_bus import (
    MockCoAPRPC,
    MockUDP6RPC,
)
from src.simulation.mock.scenarios.factory import NodeFactory
from src.simulation.mock.scenarios.loader import ScenarioLoader

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator
    from pathlib import Path

log = logging.getLogger(__name__)


# --- Environment management ---

_ENV_OVERRIDES = {
    "DEV_USE_MOCK_FIRMWARE": "true",
    "DEV_DISABLE_AUTH": "true",
    # Required by the lifespan auth guard: disabling auth
    # is only legitimate when dev endpoints are also enabled. Without this the
    # entire e2e suite errors out at app boot before any test body runs.
    "DEV_ENABLE_DEV_ENDPOINTS": "true",
    "MESH_AUTO_START_LOOPS": "false",
    "DB_URL": "sqlite://",
    # Pin mesh ports to defaults so gateway (via Settings) and mock nodes
    # (via os.environ in base_node.py) agree on registration/CoAP ports
    # regardless of offset dev ports in a developer's .env.
    "MESH_UDP_PORT": "2113",
    "MESH_COAP_PORT": "5683",
}


def _set_env(overrides: dict[str, str]) -> dict[str, str | None]:
    """Set env vars and return originals for restore."""
    originals = {}
    for key, value in overrides.items():
        originals[key] = os.environ.get(key)
        os.environ[key] = value
    return originals


def _restore_env(originals: dict[str, str | None]) -> None:
    """Restore env vars from saved originals."""
    for key, value in originals.items():
        if value is None:
            os.environ.pop(key, None)
        else:
            os.environ[key] = value


# --- Mock node creation (follows test_gateway_cli_e2e.py pattern) ---


async def _create_mock_nodes(scenario: str = "demo_default", base_index: int = 0) -> Any:
    """Create mock nodes from a scenario, returning (nodes, coap_rpcs, udp_rpcs, expected_count).

    Nodes register their RPC endpoints with the InMemoryMeshBus. This must
    be called BEFORE the app boots so nodes are ready when the gateway starts.

    ``base_index`` offsets each node's fd00 address via ``mock_node_addr(base_index
    + i)``, so a runtime fleet swap (``E2EHarness.swap_to_nodes``) hands the new
    fleet a fresh address block instead of reusing the departed fleet's.

    Honors scenario-level ``emit_sparse`` opt-ins (sparse-delta wire form for
    selected array properties) and ``initial_observations`` seeding (BLE tag
    observations that pre-populate each node's TagScanner). Mirrors the
    relevant logic from MockNetwork._create_nodes_from_scenario so the
    harness reproduces production scenario semantics.
    """
    loader = ScenarioLoader()
    config = loader.load_scenario(scenario)

    MockNode.gateway_interface = config.gateway_interface

    coap_rpcs = []
    udp_rpcs = []
    nodes = []
    nodes_by_id: dict[str, Any] = {}

    fleet_index = 0
    for node_config in config.nodes:
        for i in range(node_config.count):
            # Address each node like real hardware: its own loopback address on
            # CoAP port 5683. On the in-memory bus this is a routing
            # key, so the gateway routes by registration address — no
            # test_node_ports injection, no name->port guessing, no provisioning.
            # base_index offsets the block so a swapped-in fleet gets fresh
            # addresses and can't alias onto a departed proxy.
            node_addr = mock_node_addr(base_index + fleet_index)

            coap_rpc = await MockCoAPRPC.create_server(bind=(node_addr, COAP_PORT))
            coap_rpcs.append(coap_rpc)

            udp_rpc = await MockUDP6RPC.create_server(
                bind=(node_addr, config.udp_port),
                reuse_addr=True,
                interface=config.gateway_interface,
                multicast_group="ff03::1",
            )
            udp_rpcs.append(udp_rpc)

            if node_config.device_id and node_config.count == 1:
                device_id = node_config.device_id
            else:
                if "tst_node" in node_config.id_pattern:
                    device_id = node_config.id_pattern.format(i=fleet_index + 1)
                else:
                    device_id = node_config.id_pattern.format(i=i)

            node = NodeFactory.create_node(
                device_id=device_id,
                template=node_config.template,
                config=node_config.config,
                coap_rpc=coap_rpc,
                udp_rpc=udp_rpc,
            )
            # A scenario's `secure: true` node answers the mesh as a secure build.
            NodeFactory.apply_secure(node, node_config)
            # Apply scenario-declared sparse-delta opt-ins. No-op when
            # node_config.emit_sparse is empty (the schema default).
            NodeFactory.apply_emit_sparse(node, node_config)
            # Apply initial alarm bit overrides declared in YAML. No-op for a
            # node kind without them or when initial_alarm_bits is absent/empty.
            NodeFactory.apply_initial_alarm_bits(node, node_config)
            nodes.append(node)
            nodes_by_id[device_id] = node
            fleet_index += 1

    # Seed scenario.initial_observations into each node's TagScanner.
    # Mirrors MockNetwork._apply_initial_observations: registers tags into
    # a per-call WorldTagRegistry, flips scan_en to True around add_tag so
    # the seed lands regardless of firmware-default scan_en=False, and
    # records observers so the registry's bookkeeping stays consistent.
    if config.initial_observations:
        from src.simulation.mock.behaviors.world_tags import WorldTagRegistry

        # Local registry — the harness has its own world_tags but the
        # initial seed should not pollute it. Tests that drive observations
        # via harness.add_tag_to_node use harness.world_tags directly.
        seed_registry = WorldTagRegistry()
        for tag_cfg in config.world_tags:
            seed_registry.register(tag_cfg.mac, name=tag_cfg.name)

        for seed_node_id, observations in config.initial_observations.items():
            target_node = nodes_by_id.get(seed_node_id)
            if target_node is None:
                continue
            scanner = getattr(target_node, "_tag_scanner", None)
            if scanner is None:
                continue
            previous_scan_en = scanner.scan_en
            scanner.scan_en = True
            try:
                for obs in observations:
                    if isinstance(obs.tag, int):
                        seed_registry.register(obs.tag)
                        mac = obs.tag
                    else:
                        mac = seed_registry.resolve(obs.tag).mac
                    scanner.add_tag(mac, obs.rssi)
                    seed_registry.record_observation(mac, seed_node_id)
            finally:
                scanner.scan_en = previous_scan_en

    return nodes, coap_rpcs, udp_rpcs, fleet_index


# --- Fixture ---


@pytest.fixture
async def harness(
    request: pytest.FixtureRequest,
    reset_process_globals: None,
) -> AsyncGenerator[Any, None]:
    """Boot the full gateway-server app with mock mesh nodes.

    Yields an E2EHarness with advertise(), poll(), and client helpers.
    Function-scoped: each test gets a clean app, database, bus, and Store.

    Default scenario is ``demo_default``. Two ways to override:

    The TestClock is **on by default**. The mock fleet models radio latency —
    a 0.1-5s contention backoff before each node registers, plus per-response
    delays — and under the injectable clock those waits cost nothing instead of
    being slept through in real time. Time does not auto-advance: sleeps yield
    and return, and a test that needs time to pass calls ``advance_time()``.

    To opt **out** and run against the real wall clock (only for a test that
    genuinely depends on real elapsed time)::

        @pytest.mark.parametrize("harness", [{"use_test_clock": False}], indirect=True)

    Scenario-only opt-in (string form):
        @pytest.mark.parametrize("harness", ["demo"], indirect=True)
        async def test_something(harness): ...

    Combined / explicit (dict form):
        @pytest.mark.parametrize(
            "harness",
            [{"scenario": "demo", "use_test_clock": True}],
            indirect=True,
        )
        async def test_something(harness): ...

    Login on (dict form only). The real AuthMiddleware runs against a users
    file holding ``admin`` (admin) and ``operator`` (not admin); sign in with
    ``await harness.login("admin")``. Use it for anything a permission or the
    request's actor could change — with login off, every request is an admin::

        @pytest.mark.parametrize("harness", [{"auth": True}], indirect=True)

    A new gateway (dict form only): login on and no users file, so no user
    exists until a test claims it with ``harness.new_setup_code()``::

        @pytest.mark.parametrize("harness", [{"auth": "unclaimed"}], indirect=True)

    Site location (dict form only). The harness boots with a stored site
    location; a test about a gateway whose location was never set opts out::

        @pytest.mark.parametrize("harness", [{"location": None}], indirect=True)
    """
    param = getattr(request, "param", None)
    auth: bool | str = False
    location: Any = ...  # the harness's default location
    if isinstance(param, dict):
        use_test_clock = bool(param.get("use_test_clock", False))
        scenario = str(param.get("scenario", "demo_default"))
        auth = param.get("auth", False)
        location = param.get("location", ...)
    elif isinstance(param, str):
        use_test_clock = True
        scenario = param
    else:
        use_test_clock = True
        scenario = "demo_default"

    # Process-global state is cleared by the ``reset_process_globals`` fixture
    # this one depends on, so start() gets a genuinely clean process and not
    # just a clean app.
    from src.composition.demo import create_app

    h = E2EHarness(
        use_test_clock=use_test_clock,
        scenario=scenario,
        auth=auth,
        location=location,
        app_factory=create_app,
    )
    await h.start()
    try:
        yield h
    finally:
        await h.shutdown()


# --- Radio files fixture ---


@pytest.fixture
def xg2_radios(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Xg2Radios:
    """Radio files with Wi-SUN Lab-Net-1 on subghz and 2p4ghz off, and stand-in radio services."""
    radio_dir = tmp_path / "radio"
    radio_dir.mkdir()
    (radio_dir / "subghz.conf").write_text("PROTOCOL=wisun\nNETWORK_NAME=Lab-Net-1\n")
    (radio_dir / "2p4ghz.conf").write_text("PROTOCOL=off\n")
    services = FakeRadioServices()
    # Set as a real two-radio gateway sets it: the composition root reads it to leave out
    # what only a single-radio gateway runs (the Wi-SUN card and its network rename).
    monkeypatch.setenv("RADIO_DIR", str(radio_dir))
    protocols = RadioProtocols(core_radio_protocols(openthread_container="openthread"))
    monkeypatch.setattr(radio_files, "SetupRadios", lambda _meshes, **_: RadioFileStore(radio_dir, protocols))
    monkeypatch.setattr(radio_services, "DockerRadioServices", lambda _containers: services)
    return Xg2Radios(radio_dir=radio_dir, services=services)
