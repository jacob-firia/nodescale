# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Tests for the re-registration observer on MeshGateway.

Verifies the observer that fires when an already-registered MAC sends its
first ``register`` RPC since it last answered a poll (a reboot, or contact
lost and regained). Brand-new registrations and repeats with no answer in
between do NOT fire the observer.

Wired in production by ``src/app.py`` so that re-registrations trigger
``Node.mark_for_reclassification`` on the corresponding aggregate, causing
the next poll's feature set to REPLACE the accumulator. See
``src/core/devices/aggregate/device_aggregate.py::_reconcile_sub_aggregates``
for the sub-aggregate teardown that follows.
"""

from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest

from src.core.devices.use_cases.property_sync_manager import CommandsManager
from src.mesh.feature_data import ConnectionStatus
from src.mesh.gateway import MeshGateway

pytestmark = pytest.mark.unit


@pytest.fixture
def mock_rpc() -> Any:
    rpc = MagicMock()
    rpc.send_rpc = AsyncMock()
    rpc.send_rpc_with_timeout = AsyncMock()
    return rpc


@pytest.fixture
def mock_udp_rpc() -> Any:
    udp_rpc = MagicMock()
    udp_rpc.register_handler = MagicMock()
    return udp_rpc


@pytest.fixture
def gateway(mock_rpc: Any, mock_udp_rpc: Any) -> MeshGateway:
    """MeshGateway with mocked transports and a real sync manager factory."""
    commands_manager = CommandsManager()
    gw = MeshGateway(
        rpc=mock_rpc,
        udp_rpc=mock_udp_rpc,
        mesh_config={"rpc_timeout": 1.0, "advertisement_interval": 10},
        sync_manager_factory=commands_manager.create_mesh_sync_manager,
    )
    return gw


class TestRegistrationObserverMachinery:
    """Pure observer-list mechanics: register, notify, exception isolation."""

    def test_register_adds_observer(self, gateway: MeshGateway) -> None:
        called: list[str] = []

        def observer(mac: str) -> None:
            called.append(mac)

        gateway.register_registration_observer(observer)
        gateway._notify_registration("AA:BB:CC:DD:EE:01")
        assert called == ["AA:BB:CC:DD:EE:01"]

    def test_register_dedup_silently_ignores_duplicate(self, gateway: MeshGateway) -> None:
        """Same callable registered twice is added once — the gateway tolerates
        idempotent re-registration so composition code can be defensive."""
        called: list[str] = []

        def observer(mac: str) -> None:
            called.append(mac)

        gateway.register_registration_observer(observer)
        gateway.register_registration_observer(observer)
        gateway._notify_registration("AA:BB:CC:DD:EE:01")
        assert called == ["AA:BB:CC:DD:EE:01"]  # not twice

    def test_notify_isolates_observer_exceptions(self, gateway: MeshGateway) -> None:
        """One observer raising must not prevent later observers from running."""
        log: list[str] = []

        def bad_observer(mac: str) -> None:
            log.append(f"bad:{mac}")
            raise RuntimeError("boom")

        def good_observer(mac: str) -> None:
            log.append(f"good:{mac}")

        gateway.register_registration_observer(bad_observer)
        gateway.register_registration_observer(good_observer)
        gateway._notify_registration("AA:BB:CC:DD:EE:01")
        assert log == ["bad:AA:BB:CC:DD:EE:01", "good:AA:BB:CC:DD:EE:01"]

    def test_no_observers_is_a_silent_noop(self, gateway: MeshGateway) -> None:
        # Should not raise.
        gateway._notify_registration("AA:BB:CC:DD:EE:01")


class TestHandleRegistrationFiresObserver:
    """End-to-end behaviour of handle_registration's observer dispatch.

    A registration is news only if the node has answered a poll since its
    last one, so the tests bump ``response_count`` to stand in for that answer.
    """

    @pytest.mark.asyncio
    async def test_new_registration_does_not_fire_observer(self, gateway: MeshGateway) -> None:
        """A brand-new MAC has no prior state — no observer should fire."""
        calls: list[str] = []
        gateway.register_registration_observer(lambda mac: calls.append(mac))

        await gateway.handle_registration(("::1", 5683), ["AA:BB:CC:DD:EE:01"])

        assert calls == []
        assert "AA:BB:CC:DD:EE:01" in gateway.registered_nodes  # new twin exists

    @pytest.mark.asyncio
    async def test_repeat_with_no_answer_in_between_does_not_fire(self, gateway: MeshGateway) -> None:
        """A node re-sends ``register`` on every advertisement until it is reached."""
        calls: list[str] = []
        gateway.register_registration_observer(lambda mac: calls.append(mac))

        await gateway.handle_registration(("::1", 5683), ["AA:BB:CC:DD:EE:02"])
        await gateway.handle_registration(("::1", 5683), ["AA:BB:CC:DD:EE:02"])

        assert calls == []

    @pytest.mark.asyncio
    async def test_re_registration_after_an_answer_fires_observer(self, gateway: MeshGateway) -> None:
        """A registration after the node has answered a poll fires the observer."""
        calls: list[str] = []
        gateway.register_registration_observer(lambda mac: calls.append(mac))

        # First register creates the twin.
        await gateway.handle_registration(("::1", 5683), ["AA:BB:CC:DD:EE:03"])
        assert calls == []  # new registration — no fire

        twin = gateway.registered_nodes["AA:BB:CC:DD:EE:03"]
        # The node answers a poll; its next registration is news.
        twin.response_count += 1

        # Re-register: this time the observer should fire.
        await gateway.handle_registration(("::1", 5683), ["AA:BB:CC:DD:EE:03"])
        assert calls == ["AA:BB:CC:DD:EE:03"]

    @pytest.mark.asyncio
    async def test_reconnect_from_offline_fires_observer(self, gateway: MeshGateway) -> None:
        """When a previously-offline node re-registers, the observer fires.
        A device that lost connectivity and announces itself again may have
        changed capabilities, so it is reclassified. The node stays OFFLINE:
        only its first poll reply brings it online."""
        calls: list[str] = []
        gateway.register_registration_observer(lambda mac: calls.append(mac))

        # Register, answer a poll, then go offline.
        await gateway.handle_registration(("::1", 5683), ["AA:BB:CC:DD:EE:04"])
        twin = gateway.registered_nodes["AA:BB:CC:DD:EE:04"]
        # TransportNodeProxy has no mark_offline — directly set the status,
        # which is the test pattern used elsewhere in tests/unit/mesh/.
        twin.status = ConnectionStatus.OFFLINE
        assert twin.status == ConnectionStatus.OFFLINE
        twin.response_count += 1

        await gateway.handle_registration(("::1", 5683), ["AA:BB:CC:DD:EE:04"])
        assert calls == ["AA:BB:CC:DD:EE:04"]
        assert twin.status == ConnectionStatus.OFFLINE
