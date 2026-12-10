# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""MeshService hands its broadcast provider to the gateway it constructs."""

from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest

from src.mesh.service import MeshService

pytestmark = pytest.mark.unit


def _mock_rpc() -> Any:
    rpc = MagicMock()
    rpc.send_rpc = AsyncMock()
    rpc.send_rpc_with_timeout = AsyncMock()
    return rpc


def _mock_udp_rpc() -> Any:
    udp = MagicMock()
    udp.register_handler = MagicMock()
    udp.send_rpc = AsyncMock()
    return udp


class _Word:
    def current_status_word(self) -> int:
        return 0x0004


async def test_meshservice_forwards_the_broadcast_provider_to_gateway() -> None:
    provider = _Word()
    service = MeshService(rpc=_mock_rpc(), udp_rpc=_mock_udp_rpc(), broadcast_status_provider=provider)
    await service.start()
    try:
        assert service._gateway is not None
        assert service._gateway.broadcast_status is provider
        assert service._gateway.mcast_status_word == 0x0004
    finally:
        await service.stop()
