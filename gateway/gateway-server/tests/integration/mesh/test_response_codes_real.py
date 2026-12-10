# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Real-aiocoap response-code surfacing tests."""

import aiocoap
import pytest

from src.core.devices.exceptions import MeshNodeRpcError
from src.mesh.coap_rpc import CoAPRPC


@pytest.mark.integration
@pytest.mark.asyncio
async def test_real_aiocoap_4_04_response_raises_mesh_node_rpc_error(fault_node, coap_rpc_client: CoAPRPC) -> None:
    fault_node.configure_respond_with(aiocoap.NOT_FOUND, b"unknown verb")

    with pytest.raises(MeshNodeRpcError) as exc_info:
        await coap_rpc_client.send_rpc(fault_node.uri, "fake_verb", [])

    assert exc_info.value.code == int(aiocoap.NOT_FOUND)
    assert exc_info.value.payload == b"unknown verb"


@pytest.mark.integration
@pytest.mark.asyncio
async def test_real_aiocoap_5_00_response_raises_mesh_node_rpc_error(fault_node, coap_rpc_client: CoAPRPC) -> None:
    fault_node.configure_respond_with(aiocoap.INTERNAL_SERVER_ERROR, b"firmware bug")

    with pytest.raises(MeshNodeRpcError) as exc_info:
        await coap_rpc_client.send_rpc(fault_node.uri, "set_thing", [])

    assert exc_info.value.code == int(aiocoap.INTERNAL_SERVER_ERROR)
