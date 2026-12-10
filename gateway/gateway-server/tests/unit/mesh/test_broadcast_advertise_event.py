# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for the changed-word immediate-advertise event mechanism.

Verifies:
1. broadcast_word_changed sets _broadcast_flag_changed.
2. Several calls before the loop consumes the wake are one advertisement.
3. advertise_periodically wakes early when the event is set (word change path).
4. advertise_periodically wakes on timeout when the word does not change (heartbeat path).
"""

from __future__ import annotations

import asyncio
import contextlib
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest

from src.core.devices.use_cases.property_sync_manager import CommandsManager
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
    """MeshGateway with mocked transports."""
    commands_manager = CommandsManager()
    return MeshGateway(
        rpc=mock_rpc,
        udp_rpc=mock_udp_rpc,
        mesh_config={"rpc_timeout": 1.0, "advertisement_interval": 10},
        sync_manager_factory=commands_manager.create_mesh_sync_manager,
    )


class TestBroadcastFlagChangedEvent:
    """Tests for the _broadcast_flag_changed asyncio.Event behaviour."""

    def test_event_is_clear_on_construction(self, gateway: MeshGateway) -> None:
        """The event starts unset — no spurious wake on first loop iteration."""
        assert not gateway._broadcast_flag_changed.is_set()

    def test_a_changed_word_sets_the_event(self, gateway: MeshGateway) -> None:
        """broadcast_word_changed sets the event the advertise loop waits on."""
        assert not gateway._broadcast_flag_changed.is_set()
        gateway.broadcast_word_changed()
        assert gateway._broadcast_flag_changed.is_set()

    def test_multiple_sets_before_consume_coalesce(self, gateway: MeshGateway) -> None:
        """asyncio.Event.set() is idempotent: several changes before consume are one wake."""
        gateway.broadcast_word_changed()
        gateway.broadcast_word_changed()
        # Still set: the loop will advertise once, with the latest word.
        assert gateway._broadcast_flag_changed.is_set()
        gateway._broadcast_flag_changed.clear()
        assert not gateway._broadcast_flag_changed.is_set()


class TestAdvertisePeriodicallyEventDriven:
    """Tests for advertise_periodically waking on event vs timeout."""

    @pytest.mark.asyncio
    async def test_advertise_periodically_wakes_on_event(self, gateway: MeshGateway) -> None:
        """advertise_periodically wakes early when broadcast_word_changed sets the event.

        Uses a 60-second advertisement_interval so the test cannot pass via timeout.
        Within 1 second of the flag change the loop must have advertised.
        """
        gateway.update_config({"advertisement_interval": 60})  # effectively infinite for this test
        gateway.advertise_once = AsyncMock()  # type: ignore[method-assign]
        # Unblock the boot-recovery gate immediately.
        gateway._advertise_ready.set()

        task = asyncio.create_task(gateway.advertise_periodically())
        try:
            # Allow the task to start and reach wait_for.
            await asyncio.sleep(0.05)
            bootstrap_count = gateway.advertise_once.call_count  # 1 (bootstrap)

            # A changed word → the event is set → task wakes.
            gateway.broadcast_word_changed()

            # Give the loop up to 1 second to react (ample on any CI).
            async with asyncio.timeout(1.0):
                while gateway.advertise_once.call_count < bootstrap_count + 1:
                    await asyncio.sleep(0.01)

            assert gateway.advertise_once.call_count >= bootstrap_count + 1
        finally:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task

    @pytest.mark.asyncio
    async def test_advertise_periodically_wakes_on_timeout(self, gateway: MeshGateway) -> None:
        """advertise_periodically fires on the natural timeout when the word does not change."""
        gateway.update_config({"advertisement_interval": 0.1})  # 100ms ticks for fast test
        gateway.advertise_once = AsyncMock()  # type: ignore[method-assign]
        gateway._advertise_ready.set()

        task = asyncio.create_task(gateway.advertise_periodically())
        try:
            await asyncio.sleep(0.05)
            # After ~400ms we expect at least 3 total calls (1 bootstrap + ≥2 timeout ticks).
            await asyncio.sleep(0.4)
            assert gateway.advertise_once.call_count >= 3
        finally:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task
