# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""A registration says a node can hear the gateway, not that the gateway can reach it.

Firmware re-sends ``register`` on every advertisement until a request reaches
it, so a node whose downlink is broken keeps registering while it answers
nothing. If a registration marked the node ONLINE and zeroed its dropped-poll
count, then after a reboot — exactly when an operator is watching — the node
would read online, its offline alarm would clear and the roll-out would re-queue
it, all before it had answered anything.

Only a poll reply brings a node online. What a registration still does is
put an OFFLINE node on the next poll round, so a node that has just rebooted is
not left waiting out its offline-retry window. Every registration does that,
repeats included: if the first one's probe is lost, the node's continued
announcements must still get it asked.
"""

from __future__ import annotations

import time
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import aiocoap.error
import pytest

from src.core.devices.use_cases.property_sync_manager import CommandsManager
from src.mesh.feature_data import ConnectionStatus
from src.mesh.gateway import MeshGateway

pytestmark = pytest.mark.unit

MAC = "AA:BB:CC:DD:EE:20"
ADDR = ("fd12::20", 2113)
RETRY_WINDOW = 30


@pytest.fixture
def gateway() -> MeshGateway:
    rpc: Any = MagicMock()
    rpc.send_rpc_with_timeout = AsyncMock(side_effect=aiocoap.error.ConRetransmitsExceeded)
    udp_rpc: Any = MagicMock()
    udp_rpc.register_handler = MagicMock()
    return MeshGateway(
        rpc=rpc,
        udp_rpc=udp_rpc,
        mesh_config={"rpc_timeout": 1.0, "advertisement_interval": 10, "offline_timeout": RETRY_WINDOW},
        sync_manager_factory=CommandsManager().create_mesh_sync_manager,
    )


async def _known_offline_node(gateway: MeshGateway, *, attempted_ago: float) -> Any:
    """A node that has answered before, has since gone OFFLINE, and was last tried `attempted_ago` s ago."""
    await gateway.handle_registration(ADDR, [MAC])
    twin = gateway.registered_nodes[MAC]
    twin.record_poll_attempt()
    twin.record_successful_response()
    twin.status = ConnectionStatus.OFFLINE
    twin.failed_polls = 4
    twin.last_poll_attempt_monotonic = time.monotonic() - attempted_ago
    return twin


async def test_a_registration_leaves_an_offline_node_offline(gateway: MeshGateway) -> None:
    twin = await _known_offline_node(gateway, attempted_ago=100.0)
    transitions: list[tuple[str, ConnectionStatus, ConnectionStatus]] = []
    gateway.register_status_change_observer(lambda m, o, n: transitions.append((m, o, n)))

    await gateway.handle_registration(ADDR, [MAC])

    assert twin.status is ConnectionStatus.OFFLINE
    assert twin.failed_polls == 4
    assert twin.needs_full_read is True
    assert transitions == []


async def test_a_new_node_registers_offline(gateway: MeshGateway) -> None:
    await gateway.handle_registration(ADDR, [MAC])

    assert gateway.registered_nodes[MAC].status is ConnectionStatus.OFFLINE


async def test_a_new_node_is_polled_on_the_next_round(gateway: MeshGateway) -> None:
    await gateway.handle_registration(ADDR, [MAC])

    await gateway.poll_all_once()

    assert gateway.rpc.send_rpc_with_timeout.await_count == 1


async def test_the_first_registration_of_an_episode_puts_the_node_on_the_next_round(gateway: MeshGateway) -> None:
    """Tried 5 s ago, so its retry window has 25 s left; the registration overrides that once."""
    twin = await _known_offline_node(gateway, attempted_ago=5.0)
    assert not twin.should_retry_offline(RETRY_WINDOW)

    await gateway.handle_registration(ADDR, [MAC])

    assert twin.should_retry_offline(RETRY_WINDOW)
    await gateway.poll_all_once()
    assert gateway.rpc.send_rpc_with_timeout.await_count == 1


async def test_a_repeat_in_the_same_episode_puts_it_on_the_round_again(gateway: MeshGateway) -> None:
    """The first registration's probe was lost; the repeat gets the node asked again, and is counted."""
    twin = await _known_offline_node(gateway, attempted_ago=5.0)
    await gateway.handle_registration(ADDR, [MAC])
    await gateway.poll_all_once()
    assert not twin.should_retry_offline(RETRY_WINDOW)
    repeated = twin.registrations_repeated

    await gateway.handle_registration(ADDR, [MAC])

    assert twin.should_retry_offline(RETRY_WINDOW)
    assert twin.registrations_repeated == repeated + 1
    await gateway.poll_all_once()
    assert gateway.rpc.send_rpc_with_timeout.await_count == 2


async def test_a_round_takes_one_retry_however_many_repeats_came_before_it(gateway: MeshGateway) -> None:
    twin = await _known_offline_node(gateway, attempted_ago=5.0)
    for _ in range(4):
        await gateway.handle_registration(ADDR, [MAC])

    await gateway.poll_all_once()

    assert gateway.rpc.send_rpc_with_timeout.await_count == 1
    assert not twin.should_retry_offline(RETRY_WINDOW)


async def test_the_first_answer_brings_the_node_online_once_before_ingest(gateway: MeshGateway) -> None:
    """Registration does not mark a node online, so the alarm clear, the sync
    re-queue and roll-out recovery all ride the transition a poll reply makes.
    They must see it once, and before the reply is ingested, as every recovery
    does."""
    events: list[str] = []
    gateway.register_status_change_observer(lambda mac, old, new: events.append(f"{old.value}->{new.value}"))
    gateway.set_poll_ingest(SimpleNamespace(ingest=lambda twin, data, **_meta: events.append("ingest")))
    await gateway.handle_registration(ADDR, [MAC])
    await gateway.poll_all_once()
    assert gateway.rpc.send_rpc_with_timeout.await_count == 1
    assert "offline->online" not in events, "a registration and a failed poll are not transitions"
    events.clear()

    gateway.rpc.send_rpc_with_timeout.side_effect = None
    gateway.rpc.send_rpc_with_timeout.return_value = {}
    twin = gateway.registered_nodes[MAC]
    await gateway.poll_node(twin)
    await gateway.poll_node(twin)

    assert events[0] == "offline->online"
    assert events.count("offline->online") == 1
    assert "ingest" in events[1:]
    assert twin.status is ConnectionStatus.ONLINE
