# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Response code surfacing in CoAPRPC.send_rpc.

Today the gateway awaits request_handle.response (not response_raising)
and inspects only the payload. A 4.04 NOT_FOUND from firmware looks
like a successful empty response: send_command returns "" to the user.

This test pins the desired post-fix behavior: a 4.xx/5.xx response
must raise MeshNodeRpcError so the HTTP layer can return 422/502.
"""

from unittest.mock import AsyncMock, MagicMock

import aiocoap
import pytest

from src.core.devices.exceptions import MeshNodeRpcError
from src.mesh.coap_rpc import CoAPRPC


@pytest.mark.unit
@pytest.mark.asyncio
async def test_send_rpc_raises_on_4_04_not_found():
    """4.04 from device must raise MeshNodeRpcError."""
    mock_context = MagicMock()
    rpc = CoAPRPC(context=mock_context, port=5683)

    response = MagicMock()
    response.code = aiocoap.NOT_FOUND
    response.payload = b"unknown verb"
    request_handle = MagicMock()
    request_handle.response = AsyncMock(return_value=response)()

    mock_context.request = MagicMock(return_value=request_handle)

    with pytest.raises(MeshNodeRpcError) as exc_info:
        await rpc.send_rpc("coap://[::1]:5683", "fake_verb", [])

    assert exc_info.value.code == int(aiocoap.NOT_FOUND)
    assert exc_info.value.payload == b"unknown verb"
    assert exc_info.value.func_name == "fake_verb"


@pytest.mark.unit
@pytest.mark.asyncio
async def test_send_rpc_raises_on_5_00_internal_server_error():
    """5.00 from device must raise MeshNodeRpcError."""
    mock_context = MagicMock()
    rpc = CoAPRPC(context=mock_context, port=5683)

    response = MagicMock()
    response.code = aiocoap.INTERNAL_SERVER_ERROR
    response.payload = b"firmware bug"
    request_handle = MagicMock()
    request_handle.response = AsyncMock(return_value=response)()

    mock_context.request = MagicMock(return_value=request_handle)

    with pytest.raises(MeshNodeRpcError) as exc_info:
        await rpc.send_rpc("coap://[::1]:5683", "set_thing", [])

    assert exc_info.value.code == int(aiocoap.INTERNAL_SERVER_ERROR)
