# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Every advertisement carries the word the gateway's broadcast provider holds."""

from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest

from src.mesh.broadcast_status import BroadcastStatusProvider, NullBroadcastStatusProvider
from src.mesh.gateway import MeshGateway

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
    def __init__(self, word: int) -> None:
        self.word = word

    def current_status_word(self) -> int:
        return self.word


def test_without_a_provider_every_advert_carries_zero() -> None:
    gw = MeshGateway(rpc=_mock_rpc(), udp_rpc=_mock_udp_rpc())
    assert isinstance(gw.broadcast_status, NullBroadcastStatusProvider)
    assert gw.mcast_status_word == 0
    assert gw.current_status_word() == 0


def test_the_word_is_read_through_to_the_provider() -> None:
    provider = _Word(0x0074)
    gw = MeshGateway(rpc=_mock_rpc(), udp_rpc=_mock_udp_rpc(), broadcast_status_provider=provider)
    assert gw.broadcast_status is provider
    assert gw.mcast_status_word == 0x0074
    provider.word = 0x0004
    assert gw.current_status_word() == 0x0004


async def test_an_advertisement_carries_the_providers_word() -> None:
    udp = _mock_udp_rpc()
    gw = MeshGateway(
        rpc=_mock_rpc(), udp_rpc=udp, multicast_address="[ff03::1]:2112", broadcast_status_provider=_Word(0x0A51)
    )
    await gw.advertise_once()
    sent = [call.args for call in udp.send_rpc.await_args_list]
    assert sent, "no advertisement was sent"
    assert all(args[2][2] == 0x0A51 for args in sent), sent


def test_the_null_provider_satisfies_the_port() -> None:
    assert isinstance(NullBroadcastStatusProvider(), BroadcastStatusProvider)
