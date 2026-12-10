# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for RejoinDispatcher."""

from unittest.mock import AsyncMock, MagicMock

import pytest

from src.core.devices.use_cases.services.rejoin_dispatcher import RejoinDispatcher


@pytest.mark.unit
class TestRejoinDispatcherNoRegistry:
    """Fan-out behaviour when no node_registry is injected."""

    @pytest.mark.asyncio
    async def test_zero_subscribers_is_noop(self):
        dispatcher = RejoinDispatcher()
        await dispatcher.on_rejoin("AA:BB:CC:DD:EE:FF:00:11")  # no error

    @pytest.mark.asyncio
    async def test_single_subscriber_receives_event(self):
        obs = AsyncMock()
        dispatcher = RejoinDispatcher()
        dispatcher.subscribe(obs)
        await dispatcher.on_rejoin("AA:BB:CC:DD:EE:FF:00:11")
        obs.on_rejoin.assert_awaited_once_with("AA:BB:CC:DD:EE:FF:00:11")

    @pytest.mark.asyncio
    async def test_multiple_subscribers_all_called(self):
        obs1 = AsyncMock()
        obs2 = AsyncMock()
        dispatcher = RejoinDispatcher()
        dispatcher.subscribe(obs1)
        dispatcher.subscribe(obs2)
        await dispatcher.on_rejoin("AA:BB:CC:DD:EE:FF:00:11")
        obs1.on_rejoin.assert_awaited_once_with("AA:BB:CC:DD:EE:FF:00:11")
        obs2.on_rejoin.assert_awaited_once_with("AA:BB:CC:DD:EE:FF:00:11")

    @pytest.mark.asyncio
    async def test_one_subscriber_raises_others_still_run(self):
        good_obs = AsyncMock()
        bad_obs = AsyncMock()
        bad_obs.on_rejoin.side_effect = RuntimeError("boom")
        dispatcher = RejoinDispatcher()
        dispatcher.subscribe(bad_obs)
        dispatcher.subscribe(good_obs)
        await dispatcher.on_rejoin("AA:BB:CC:DD:EE:FF:00:11")
        good_obs.on_rejoin.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_subscribe_idempotent(self):
        obs = AsyncMock()
        dispatcher = RejoinDispatcher()
        dispatcher.subscribe(obs)
        dispatcher.subscribe(obs)  # duplicate
        await dispatcher.on_rejoin("AA:BB:CC:DD:EE:FF:00:11")
        obs.on_rejoin.assert_awaited_once()

    def test_subscriber_count_counts_each_observer_once(self):
        dispatcher = RejoinDispatcher()
        assert dispatcher.subscriber_count == 0
        first, second = AsyncMock(), AsyncMock()
        dispatcher.subscribe(first)
        dispatcher.subscribe(first)
        dispatcher.subscribe(second)
        assert dispatcher.subscriber_count == 2


@pytest.mark.unit
class TestRejoinDispatcherWithRegistry:
    """Confirmation-gate behaviour with a node_registry."""

    def _make_registry(self, *, confirmed: bool, node_found: bool = True):
        node = MagicMock()
        node.has_been_confirmed.return_value = confirmed
        registry = MagicMock()
        registry.get.return_value = node if node_found else None
        return registry

    @pytest.mark.asyncio
    async def test_confirmed_node_dispatches(self):
        obs = AsyncMock()
        dispatcher = RejoinDispatcher(node_registry=self._make_registry(confirmed=True))
        dispatcher.subscribe(obs)
        await dispatcher.on_rejoin("AA:BB:CC:DD:EE:FF:00:11")
        obs.on_rejoin.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_unconfirmed_node_skips_dispatch(self):
        obs = AsyncMock()
        dispatcher = RejoinDispatcher(node_registry=self._make_registry(confirmed=False))
        dispatcher.subscribe(obs)
        await dispatcher.on_rejoin("AA:BB:CC:DD:EE:FF:00:11")
        obs.on_rejoin.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_node_not_in_registry_skips_dispatch(self):
        obs = AsyncMock()
        dispatcher = RejoinDispatcher(node_registry=self._make_registry(confirmed=True, node_found=False))
        dispatcher.subscribe(obs)
        await dispatcher.on_rejoin("AA:BB:CC:DD:EE:FF:00:11")
        obs.on_rejoin.assert_not_awaited()
