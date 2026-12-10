# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Test MockNode advertisement handler address extraction."""

import asyncio
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.simulation.mock.core.base_node import MockNode


class TestAdvertisementHandler:
    """Tests for handle_advertisement address handling."""

    @pytest.fixture
    def mock_node(self) -> Any:
        """Create a MockNode with mocked RPC."""
        udp_rpc = MagicMock()
        udp_rpc.send_rpc = AsyncMock()
        udp_rpc.register_handler = MagicMock()

        # Patch the alarm config loading since we don't have the file in tests
        with patch.object(MockNode, "_load_default_alarm_configs"):
            node = MockNode(device_id="test-node-1", udp_rpc=udp_rpc)
        return node

    @pytest.mark.asyncio
    async def test_registers_with_normalized_gateway_address(self, mock_node: Any) -> None:
        """Node should send registration to gateway with proper IPv6 address."""
        # Simulate receiving advertisement from gateway at ("::1", 2113)
        remote_addr = ("::1", 2113)
        args = ["hash123", 12345, 0, 0.1]  # hash, timestamp, mcast_status, resp_window

        await mock_node.handle_advertisement(remote_addr, args)

        # Should register with udp://[::1]:2113
        mock_node.udp_rpc.send_rpc.assert_called_once()
        call_args = mock_node.udp_rpc.send_rpc.call_args
        gw_uri = call_args[0][0]
        assert gw_uri == "udp://[::1]:2113"

    @pytest.mark.asyncio
    async def test_handles_ipv4_loopback_from_gateway(self, mock_node: Any) -> None:
        """Node should handle IPv4 loopback address from gateway."""
        # Simulate receiving advertisement from gateway at 127.0.0.1
        # This shouldn't happen in practice but should still work
        remote_addr = ("127.0.0.1", 2113)
        args = ["hash456", 12345, 0, 0.1]

        await mock_node.handle_advertisement(remote_addr, args)

        mock_node.udp_rpc.send_rpc.assert_called_once()
        call_args = mock_node.udp_rpc.send_rpc.call_args
        gw_uri = call_args[0][0]
        # Should use the address as-is with brackets (normalization happens in bus)
        assert gw_uri == "udp://[127.0.0.1]:2113"

    @pytest.mark.asyncio
    async def test_handles_link_local_with_interface(self, mock_node: Any) -> None:
        """Node should append interface to link-local addresses."""
        MockNode.gateway_interface = "en0"
        remote_addr = ("fe80::1", 2113)
        args = ["hash789", 12345, 0, 0.1]

        await mock_node.handle_advertisement(remote_addr, args)

        mock_node.udp_rpc.send_rpc.assert_called_once()
        call_args = mock_node.udp_rpc.send_rpc.call_args
        gw_uri = call_args[0][0]
        # Link-local should have interface appended
        assert "fe80::1%en0" in gw_uri
        assert gw_uri == "udp://[fe80::1%en0]:2113"

    @pytest.mark.asyncio
    async def test_non_link_local_does_not_append_interface(self, mock_node: Any) -> None:
        """Node should NOT append interface to non-link-local addresses."""
        MockNode.gateway_interface = "en0"
        remote_addr = ("2001:db8::1", 2113)  # Global unicast address
        args = ["hash_global", 12345, 0, 0.1]

        await mock_node.handle_advertisement(remote_addr, args)

        mock_node.udp_rpc.send_rpc.assert_called_once()
        call_args = mock_node.udp_rpc.send_rpc.call_args
        gw_uri = call_args[0][0]
        # Global addresses should NOT have interface appended
        assert "%en0" not in gw_uri
        assert gw_uri == "udp://[2001:db8::1]:2113"

    @pytest.mark.asyncio
    async def test_ignores_duplicate_advertisements(self, mock_node: Any) -> None:
        """Node should ignore duplicate advertisements with same hash."""
        remote_addr = ("::1", 2113)
        args = ["same_hash", 12345, 0, 0.1]

        # First advertisement
        await mock_node.handle_advertisement(remote_addr, args)
        assert mock_node.udp_rpc.send_rpc.call_count == 1

        # Same hash again - should be ignored
        await mock_node.handle_advertisement(remote_addr, args)
        assert mock_node.udp_rpc.send_rpc.call_count == 1

        # Different hash - should register
        args2 = ["different_hash", 12346, 0, 0.1]
        await mock_node.handle_advertisement(remote_addr, args2)
        assert mock_node.udp_rpc.send_rpc.call_count == 2

    @pytest.mark.asyncio
    async def test_rejects_invalid_advertisement_format(self, mock_node: Any) -> None:
        """Node should reject advertisements with too few args."""
        remote_addr = ("::1", 2113)

        await mock_node.handle_advertisement(remote_addr, ["hash_only"])
        assert mock_node.udp_rpc.send_rpc.call_count == 0

    @pytest.mark.asyncio
    async def test_trailing_items_are_skipped_as_firmware_skips_them(self, mock_node: Any) -> None:
        """Firmware's reader leaves the array past the items it reads, so a longer advertisement still registers."""
        await mock_node.handle_advertisement(("::1", 2113), ["hash", 1, 2, 3, 4, 5])
        assert mock_node.udp_rpc.send_rpc.call_count == 1

    @pytest.mark.asyncio
    async def test_the_delay_is_drawn_from_the_spread_when_there_is_one(self, mock_node: Any) -> None:
        delays: list[float] = []

        async def _sleep(seconds: float) -> None:
            delays.append(seconds)

        with patch("src.simulation.mock.core.base_node.clock.sleep", _sleep):
            for i in range(40):
                await mock_node.handle_advertisement(("::1", 2113), [f"h{i}", 1, 0, 5, 60])

        assert max(delays) > 5
        assert all(d < 60 for d in delays)

    @pytest.mark.asyncio
    async def test_the_delay_is_drawn_from_the_window_without_a_spread(self, mock_node: Any) -> None:
        delays: list[float] = []

        async def _sleep(seconds: float) -> None:
            delays.append(seconds)

        with patch("src.simulation.mock.core.base_node.clock.sleep", _sleep):
            for i in range(40):
                await mock_node.handle_advertisement(("::1", 2113), [f"h{i}", 1, 0, 5])

        assert all(d <= 5 for d in delays)

    @pytest.mark.asyncio
    async def test_at_most_one_registration_is_pending(self, mock_node: Any) -> None:
        """An advertisement heard while a registration waits out its delay does not queue a second one."""
        release = asyncio.Event()

        async def _sleep(_seconds: float) -> None:
            await release.wait()

        with patch("src.simulation.mock.core.base_node.clock.sleep", _sleep):
            first = asyncio.create_task(mock_node.handle_advertisement(("::1", 2113), ["h1", 1, 0, 5, 60]))
            await asyncio.sleep(0)
            await mock_node.handle_advertisement(("::1", 2113), ["h2", 1, 0, 5, 60])
            release.set()
            await first

        assert mock_node.udp_rpc.send_rpc.call_count == 1

    @pytest.mark.asyncio
    async def test_registration_includes_node_id(self, mock_node: Any) -> None:
        """Node should include its device_id in registration."""
        remote_addr = ("::1", 2113)
        args = ["hash_for_id_test", 12345, 0, 0.1]

        await mock_node.handle_advertisement(remote_addr, args)

        mock_node.udp_rpc.send_rpc.assert_called_once()
        call_args = mock_node.udp_rpc.send_rpc.call_args
        func_name = call_args[0][1]
        func_args = call_args[0][2]

        assert func_name == "register"
        assert func_args == ["test-node-1"]
