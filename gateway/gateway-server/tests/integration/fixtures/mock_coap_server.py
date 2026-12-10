# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""
Mock CoAP Server implementation for testing.

Provides MockNodeCoAPServer that wraps mock nodes in real aiocoap servers
running on localhost for protocol-level testing.
"""

import logging
from typing import Any

import aiocoap
import aiocoap.resource as resource
import cbor2

log = logging.getLogger(__name__)


class MockRPCResource(resource.Resource):  # type: ignore[misc]
    """CoAP resource that handles RPC requests for mock nodes."""

    def __init__(self, mock_node: Any) -> None:
        """Initialize RPC resource with a mock node.

        Args:
            mock_node: MockNode instance (SimpleMockNode, etc.)
        """
        super().__init__()
        self._mock_node = mock_node

    async def render_get(self, request: Any) -> Any:
        """Handle CoAP GET requests (poll operation)."""
        log.debug(f"MockRPCResource GET from {request.remote}")

        # Update mock node state and get current data
        state = self._mock_node.update_state()

        # Encode response as CBOR
        payload = cbor2.dumps(state)

        return aiocoap.Message(payload=payload, code=aiocoap.CONTENT)

    async def render_post(self, request: Any) -> Any:
        """Handle CoAP POST requests with CBOR-encoded RPC calls."""
        log.debug(f"MockRPCResource POST from {request.remote}")

        try:
            # Decode CBOR payload
            rpc_data = cbor2.loads(request.payload)

            # RPC format: [function_name, args]
            if isinstance(rpc_data, list) and len(rpc_data) >= 1:
                func_name = rpc_data[0]
                args = rpc_data[1] if len(rpc_data) > 1 else []

                # Handle different RPC methods
                if func_name == "poll" or func_name == "get":
                    # Both poll and get return current state
                    state = self._mock_node.update_state()
                    payload = cbor2.dumps(state)
                    return aiocoap.Message(payload=payload, code=aiocoap.CONTENT)

                if func_name == "set_alarm_config":
                    # Set alarm configuration (if supported by mock node)
                    if hasattr(self._mock_node, "set_alarm_config"):
                        self._mock_node.set_alarm_config(args)
                    payload = cbor2.dumps({"status": "ok"})
                    return aiocoap.Message(payload=payload, code=aiocoap.CHANGED)

                # Unknown function
                log.warning(f"Unknown RPC function: {func_name}")
                payload = cbor2.dumps({"error": f"Unknown function: {func_name}"})
                return aiocoap.Message(payload=payload, code=aiocoap.BAD_REQUEST)

            # Invalid RPC format
            log.warning(f"Invalid RPC format: {rpc_data}")
            payload = cbor2.dumps({"error": "Invalid RPC format"})
            return aiocoap.Message(payload=payload, code=aiocoap.BAD_REQUEST)

        except Exception as e:
            log.exception("Error handling RPC request")
            payload = cbor2.dumps({"error": str(e)})
            return aiocoap.Message(payload=payload, code=aiocoap.INTERNAL_SERVER_ERROR)


class MockNodeCoAPServer:
    """Wrapper to run a mock node as a real CoAP server on localhost."""

    def __init__(self, mock_node: Any, port: int, enable_discovery: bool = False):  # noqa: FBT001, FBT002
        """Initialize mock CoAP server.

        Args -> None:
            mock_node: MockNode instance to serve
            port: Port number to listen on (e.g., 15700)
            enable_discovery: Enable UDP discovery/registration (reserved for future use)
        """
        self._mock_node = mock_node
        self._port = port
        self._enable_discovery = enable_discovery
        self._context = None

    async def start(self) -> None:
        """Start the CoAP server."""
        log.info(f"Starting MockNodeCoAPServer on port {self._port}")

        # Create site with RPC resource
        site = resource.Site()
        site.add_resource(
            [".well-known", "core"],
            resource.WKCResource(site.get_resources_as_linkheader),
        )
        site.add_resource(["rpc"], MockRPCResource(self._mock_node))

        # Create server context
        self._context = await aiocoap.Context.create_server_context(bind=("::1", self._port), site=site)

        log.info(f"MockNodeCoAPServer started on [::1]:{self._port}")

    async def stop(self) -> None:
        """Stop the CoAP server."""
        if self._context:
            log.info(f"Stopping MockNodeCoAPServer on port {self._port}")
            await self._context.shutdown()
            log.info("MockNodeCoAPServer stopped")
