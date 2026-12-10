# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""A poll the node answers with an error code: contact, not silence.

``send_rpc`` raises ``MeshNodeRpcError`` for any non-success CoAP code. The
node heard the poll and answered, so the poll counts as contact: the node
stays (or comes back) ONLINE and the refusal is kept with the ingest
accounting as an answered poll that produced no state. The desired values
that rode it are tagged refused and stay pending. A busy node (5.03) is asked
again inside a short window, so an application holding its data model for
a moment costs a late answer rather than a cycle.
"""

from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.core.devices.exceptions import MeshNodeRpcError
from src.mesh.feature_data import ConnectionStatus
from src.mesh.mesh_sweep import DEFAULT_MESH_ID

pytestmark = pytest.mark.unit

MAC = "AA:BB:CC:DD:EE:FF"


def _refusal(code: int = 128, code_name: str = "4.00 Bad Request") -> MeshNodeRpcError:
    return MeshNodeRpcError(
        code=code,
        code_name=code_name,
        payload=b"value out of range",
        uri="coap://[fd12::1]:5683",
        func_name="get",
    )


def _busy() -> MeshNodeRpcError:
    return _refusal(code=(5 << 5) | 3, code_name="5.03 Service Unavailable")


def _twin(pending: dict) -> MagicMock:
    twin = MagicMock()
    twin.mac = MAC
    twin.mesh_id = DEFAULT_MESH_ID
    twin.uri = "coap://[fd12::1]:5683"
    twin.is_detached = False
    twin.ack_supported = True
    twin.consecutive_ingest_failures = 0
    twin._sync_manager = MagicMock()
    twin._sync_manager.get_pending_desired_data.return_value = pending
    twin.record_poll_attempt = MagicMock()
    twin.record_successful_response = MagicMock(return_value=False)
    return twin


def _gateway(*answers: object) -> Any:
    from src.core.devices.node_domain import Node, NodeRegistry
    from src.mesh.gateway import MeshGateway

    rpc = MagicMock()
    rpc.send_rpc_with_timeout = AsyncMock(side_effect=list(answers))
    gateway = MeshGateway(rpc=rpc, udp_rpc=MagicMock())
    registry = NodeRegistry()
    registry._nodes[MAC] = Node(MAC)
    gateway.set_node_registry(registry)
    return gateway


class _Clock:
    """monotonic() and sleep() for the gateway module: sleeping advances time."""

    def __init__(self) -> None:
        self.now = 1000.0
        self.sleeps: list[float] = []

    def monotonic(self) -> float:
        return self.now

    async def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds


@pytest.fixture
def clock():
    c = _Clock()
    with patch("src.mesh.gateway.monotonic", c.monotonic), patch("src.mesh.gateway.sleep", c.sleep):
        yield c


# ----------------------------------------------------------- any reply is contact


@pytest.mark.asyncio
async def test_a_refused_poll_is_contact_not_a_failed_poll() -> None:
    gateway = _gateway(_refusal())
    twin = _twin({})

    assert await gateway.poll_node(twin) is None

    twin.record_successful_response.assert_called_once()
    twin.record_failed_poll.assert_not_called()


@pytest.mark.asyncio
async def test_a_refusal_brings_an_offline_node_back_online() -> None:
    gateway = _gateway(_refusal())
    twin = _twin({})
    twin.record_successful_response.return_value = True  # OFFLINE -> ONLINE
    seen: list[tuple[str, ConnectionStatus, ConnectionStatus]] = []
    gateway._notify_status_change = lambda mac, old, new: seen.append((mac, old, new))

    await gateway.poll_node(twin)

    assert seen == [(MAC, ConnectionStatus.OFFLINE, ConnectionStatus.ONLINE)]


@pytest.mark.asyncio
async def test_a_refusal_is_counted_as_an_answer_that_produced_no_state() -> None:
    gateway = _gateway(_refusal())
    twin = _twin({})

    await gateway.poll_node(twin)

    assert twin.consecutive_ingest_failures == 1
    assert "4.00 Bad Request" in twin.last_ingest_failure_reason


@pytest.mark.asyncio
async def test_a_timeout_is_still_a_failed_poll() -> None:
    gateway = _gateway(TimeoutError())
    twin = _twin({})

    await gateway.poll_node(twin)

    twin.record_failed_poll.assert_called_once()
    twin.record_successful_response.assert_not_called()


# ------------------------------------------------------- the writes that rode it


@pytest.mark.asyncio
async def test_a_refused_poll_tags_the_properties_that_rode_it() -> None:
    gateway = _gateway(_refusal())
    twin = _twin({"envsns": {"sample_interval": 30}})

    await gateway.poll_node(twin)

    twin._sync_manager.mark_properties_refused.assert_called_once_with(
        {"envsns": {"sample_interval": 30}}, 128, "4.00 Bad Request"
    )


@pytest.mark.asyncio
async def test_a_refused_poll_does_not_mark_anything_delivered() -> None:
    """The device rejected the write; treating it as sent would be a lie."""
    gateway = _gateway(_refusal())
    twin = _twin({"envsns": {"sample_interval": 30}})

    await gateway.poll_node(twin)

    twin._sync_manager.mark_properties_delivered.assert_not_called()


@pytest.mark.asyncio
async def test_a_timeout_tags_nothing() -> None:
    """Silence is not a refusal: this is the distinction the tag exists to make."""
    gateway = _gateway(TimeoutError())
    twin = _twin({"envsns": {"sample_interval": 30}})

    await gateway.poll_node(twin)

    twin._sync_manager.mark_properties_refused.assert_not_called()


@pytest.mark.asyncio
async def test_a_refused_poll_carrying_nothing_tags_nothing() -> None:
    """A refused read has no write to attribute the refusal to."""
    gateway = _gateway(_refusal())
    twin = _twin({})

    await gateway.poll_node(twin)

    twin._sync_manager.mark_properties_refused.assert_not_called()


@pytest.mark.asyncio
async def test_a_failure_to_tag_does_not_fail_the_poll() -> None:
    """Diagnosis is best-effort; it must never take the poll loop down with it."""
    gateway = _gateway(_refusal())
    twin = _twin({"envsns": {"sample_interval": 30}})
    twin._sync_manager.mark_properties_refused.side_effect = RuntimeError("boom")

    assert await gateway.poll_node(twin) is None


# ----------------------------------------------------------------- a busy node


@pytest.mark.asyncio
async def test_a_busy_node_is_asked_again_and_its_late_answer_is_taken(clock: _Clock) -> None:
    gateway = _gateway(_busy(), {})
    twin = _twin({"envsns": {"temp_high": 45.0}})

    await gateway.poll_node(twin)

    assert gateway.rpc.send_rpc_with_timeout.await_count == 2
    assert clock.sleeps == [1.0]
    twin._sync_manager.mark_properties_delivered.assert_called_once()
    twin._sync_manager.mark_properties_refused.assert_not_called()
    assert twin.consecutive_ingest_failures == 0


@pytest.mark.asyncio
async def test_the_desired_values_ride_every_attempt(clock: _Clock) -> None:
    gateway = _gateway(_busy(), {})
    twin = _twin({"envsns": {"temp_high": 45.0}})

    await gateway.poll_node(twin)

    first, second = gateway.rpc.send_rpc_with_timeout.await_args_list
    assert first.args == second.args


@pytest.mark.asyncio
async def test_a_node_busy_past_the_window_ends_the_poll_refused(clock: _Clock) -> None:
    gateway = _gateway(*[_busy()] * 10)
    twin = _twin({})

    await gateway.poll_node(twin)

    # Instant replies: asked at 0, 1, 2 and 3 s, the last ask inside the 3 s window.
    assert gateway.rpc.send_rpc_with_timeout.await_count == 4
    assert clock.sleeps == [1.0, 1.0, 1.0]
    twin.record_successful_response.assert_called_once()
    twin.record_failed_poll.assert_not_called()
    assert "5.03" in twin.last_ingest_failure_reason


@pytest.mark.asyncio
async def test_other_refusals_are_not_asked_again(clock: _Clock) -> None:
    gateway = _gateway(_refusal(), {})
    twin = _twin({})

    await gateway.poll_node(twin)

    assert gateway.rpc.send_rpc_with_timeout.await_count == 1
    assert clock.sleeps == []
