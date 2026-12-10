# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Shutdown clears state for symmetry with restart_context."""

from unittest.mock import AsyncMock, MagicMock

import pytest

from src.mesh.coap_rpc import CoAPRPC


@pytest.mark.unit
@pytest.mark.asyncio
async def test_shutdown_clears_context_attribute():
    ctx = MagicMock()
    ctx.shutdown = AsyncMock()
    rpc = CoAPRPC(context=ctx, port=5683)

    await rpc.shutdown()

    assert rpc._context is None


@pytest.mark.unit
@pytest.mark.asyncio
async def test_send_rpc_after_shutdown_raises_runtime_error():
    ctx = MagicMock()
    ctx.shutdown = AsyncMock()
    rpc = CoAPRPC(context=ctx, port=5683)
    await rpc.shutdown()

    with pytest.raises(RuntimeError, match="not initialized"):
        await rpc.send_rpc("coap://[::1]:5683", "anything", [])
