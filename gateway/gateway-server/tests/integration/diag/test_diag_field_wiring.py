# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Integration tests for diag field wiring in UDP6RPC and MeshGateway.

Verifies:
- UDP6RPC._send_failure_count increments when error_received fires.
"""

from __future__ import annotations

import asyncio
from unittest.mock import MagicMock, patch

import pytest

from src.mesh.udp6_rpc import UDP6RPC

pytestmark = pytest.mark.integration


# ── Helpers ───────────────────────────────────────────────────────────────────


def _make_udp6_rpc() -> UDP6RPC:
    """Return a UDP6RPC instance with a mock transport (no real sockets)."""
    rpc = UDP6RPC()
    return rpc


# ── _send_failure_count ───────────────────────────────────────────────────────


class TestSendFailureCountWiring:
    def test_initial_send_failure_count_is_zero(self) -> None:
        rpc = _make_udp6_rpc()
        assert rpc._send_failure_count == 0

    def test_error_received_increments_count(self) -> None:
        """_UDP6ServerProtocol.error_received increments _send_failure_count."""
        rpc = _make_udp6_rpc()
        protocol = UDP6RPC._UDP6ServerProtocol(rpc)

        assert rpc._send_failure_count == 0

        exc = OSError("Simulated kernel error")
        protocol.error_received(exc)

        assert rpc._send_failure_count == 1

    def test_error_received_increments_on_each_call(self) -> None:
        """Multiple error_received calls accumulate correctly."""
        rpc = _make_udp6_rpc()
        protocol = UDP6RPC._UDP6ServerProtocol(rpc)

        for i in range(1, 4):
            protocol.error_received(OSError(f"error {i}"))
            assert rpc._send_failure_count == i

    @pytest.mark.asyncio
    async def test_send_rpc_ose_increments_count(self) -> None:
        """When transport.sendto raises OSError, _send_failure_count increments."""
        rpc = _make_udp6_rpc()
        assert rpc._send_failure_count == 0

        # Use a closed socket as the mock transport source.
        # We patch create_datagram_endpoint to raise OSError directly so we
        # don't need a real network stack.
        bad_transport = MagicMock()
        bad_transport.sendto = MagicMock(side_effect=OSError(101, "ENETUNREACH"))
        bad_transport.close = MagicMock()

        loop = asyncio.get_event_loop()

        async def fake_create_endpoint(proto_factory, sock=None):  # type: ignore[no-untyped-def]
            return bad_transport, proto_factory()

        with (
            patch.object(loop, "create_datagram_endpoint", side_effect=fake_create_endpoint),
            patch("src.mesh.udp6_rpc.socket.socket") as mock_sock_cls,
        ):
            mock_sock = MagicMock()
            mock_sock.bind = MagicMock()
            mock_sock.close = MagicMock()
            mock_sock.setsockopt = MagicMock()
            mock_sock_cls.return_value = mock_sock

            with pytest.raises(OSError, match="ENETUNREACH"):
                await rpc.send_rpc("udp6://[::1]:2112", "advertise", [])

        assert rpc._send_failure_count == 1
