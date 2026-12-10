# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The advertise gate fails open after a bounded timeout."""

from __future__ import annotations

import asyncio
import contextlib
from unittest.mock import AsyncMock, MagicMock

import pytest

from src.mesh.gateway import MeshGateway

pytestmark = pytest.mark.unit


def _gateway() -> MeshGateway:
    rpc = MagicMock()
    rpc.send_rpc = AsyncMock()
    udp = MagicMock()
    udp.register_handler = MagicMock()
    udp.send_rpc = AsyncMock()
    # Tiny timeout + tiny interval so the loop reaches the recurring phase fast.
    return MeshGateway(
        rpc=rpc,
        udp_rpc=udp,
        mesh_config={"advertise_ready_timeout_sec": 0.05, "advertisement_interval": 0.05},
    )


async def test_advertise_proceeds_after_timeout_without_ready_signal() -> None:
    """signal_advertise_ready() is NEVER called; the loop must still advance past
    the gate (via the timeout) into recurring advertisements."""
    gw = _gateway()
    gw.advertise_once = AsyncMock()  # type: ignore[method-assign]

    task = asyncio.create_task(gw.advertise_periodically())
    try:
        # bootstrap (1) + gate timeout (0.05s) + ≥1 recurring (0.05s interval).
        async with asyncio.timeout(2.0):
            while gw.advertise_once.call_count < 2:
                await asyncio.sleep(0.01)
        assert gw.advertise_once.call_count >= 2
        # The gate event was never signalled — we proceeded purely on the timeout.
        assert not gw._advertise_ready.is_set()
    finally:
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task
