# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for MeshService.send_command()."""

from unittest.mock import ANY, AsyncMock, MagicMock

import aiocoap.error
import pytest

from src.core.devices.exceptions.mesh_exceptions import (
    MeshCommandTimeoutError,
    MeshNodeNotFoundError,
    MeshNodeOfflineError,
    MeshServiceUnavailableError,
)
from src.mesh.coap_rpc import THREAD_TIMING
from src.mesh.mesh_sweep import MeshRoute, MeshSweep
from src.mesh.service import MeshService


@pytest.mark.unit
class TestSendCommand:
    @pytest.mark.asyncio
    async def test_raises_404_when_device_not_found(self) -> None:
        service = MeshService()
        service._gateway = MagicMock()
        service._gateway.registered_nodes = {}

        with pytest.raises(MeshNodeNotFoundError):
            await service.send_command("unknown-device", "version")

    @pytest.mark.asyncio
    async def test_raises_409_when_device_offline(self) -> None:
        service = MeshService()
        service._gateway = MagicMock()
        mock_node = MagicMock()
        mock_node.online = False
        service._gateway.registered_nodes = {"node-1": mock_node}

        with pytest.raises(MeshNodeOfflineError):
            await service.send_command("node-1", "version")

    @pytest.mark.asyncio
    async def test_sends_rpc_and_returns_response(self) -> None:
        # send_command now delegates timing to CoAPRPC.send_rpc_with_timeout,
        # so unit tests target that helper rather than the bare send_rpc.
        service = MeshService()
        service._gateway = MagicMock()
        service._rpc = AsyncMock()
        service._rpc.attempt_timeout = MagicMock(return_value=47.0)
        service._rpc.send_rpc_with_timeout.return_value = [1, False, "radio v0.2"]
        mock_node = MagicMock()
        mock_node.online = True
        mock_node.uri = "coap://[::1]:5683"
        service._gateway.registered_nodes = {"node-1": mock_node}

        result = await service.send_command("node-1", "version")

        assert result == "radio v0.2"
        service._rpc.send_rpc_with_timeout.assert_called_once_with(
            "coap://[::1]:5683", "cmd", ["version"], timeout=5.0, timing=ANY
        )

    @pytest.mark.asyncio
    async def test_a_command_to_a_thread_node_is_sent_on_the_thread_timing(self) -> None:
        service = MeshService()
        service._gateway = MagicMock()
        service._gateway.sweeps = {
            "2p4ghz": MeshSweep(MeshRoute(id="2p4ghz", technology="thread", timing=THREAD_TIMING))
        }
        service._rpc = AsyncMock()
        service._rpc.attempt_timeout = MagicMock(return_value=14.0)
        service._rpc.send_rpc_with_timeout.return_value = "v0.2"
        mock_node = MagicMock(online=True, uri="coap://[fdde:ad00:beef::9]:5683", mesh_id="2p4ghz")
        service._gateway.registered_nodes = {"node-1": mock_node}

        await service.send_command("node-1", "version")

        assert service._rpc.send_rpc_with_timeout.call_args.kwargs["timing"] is THREAD_TIMING
        assert service._rpc.attempt_timeout.call_args.kwargs["timing"] is THREAD_TIMING

    @pytest.mark.asyncio
    async def test_raises_504_on_timeout(self) -> None:
        service = MeshService()
        service._gateway = MagicMock()
        service._rpc = AsyncMock()
        service._rpc.attempt_timeout = MagicMock(return_value=47.0)
        service._rpc.send_rpc_with_timeout.side_effect = TimeoutError()
        mock_node = MagicMock()
        mock_node.online = True
        mock_node.uri = "coap://[::1]:5683"
        service._gateway.registered_nodes = {"node-1": mock_node}

        with pytest.raises(MeshCommandTimeoutError):
            await service.send_command("node-1", "version")

    @pytest.mark.asyncio
    async def test_raises_504_when_the_node_never_answers(self) -> None:
        """The CoAP give-up is a timeout to the caller, not a transport error."""
        service = MeshService()
        service._gateway = MagicMock()
        service._rpc = AsyncMock()
        service._rpc.attempt_timeout = MagicMock(return_value=47.0)
        service._rpc.send_rpc_with_timeout.side_effect = aiocoap.error.ConRetransmitsExceeded()
        mock_node = MagicMock()
        mock_node.online = True
        mock_node.uri = "coap://[::1]:5683"
        service._gateway.registered_nodes = {"node-1": mock_node}

        with pytest.raises(MeshCommandTimeoutError) as exc:
            await service.send_command("node-1", "version")
        assert exc.value.timeout_seconds == 47

    @pytest.mark.asyncio
    async def test_raises_404_when_no_gateway(self) -> None:
        service = MeshService()
        # _gateway is None by default

        with pytest.raises((MeshServiceUnavailableError, MeshNodeNotFoundError)):
            await service.send_command("node-1", "version")

    @pytest.mark.asyncio
    async def test_raises_503_on_library_shutdown(self) -> None:
        """LibraryShutdown from a stale CoAP context maps to 503, not 500.

        Defense-in-depth: CoAPRPC.restart_context() keeps the wrapper stable, so
        this path should stay closed, but if a stale context ever reaches it the
        operator should see a meaningful 503 with a retry hint rather than a generic 500
        "An unexpected error occurred".
        """
        import aiocoap.error

        service = MeshService()
        service._gateway = MagicMock()
        service._rpc = AsyncMock()
        service._rpc.attempt_timeout = MagicMock(return_value=47.0)
        service._rpc.send_rpc_with_timeout.side_effect = aiocoap.error.LibraryShutdown()
        mock_node = MagicMock()
        mock_node.online = True
        mock_node.uri = "coap://[::1]:5683"
        service._gateway.registered_nodes = {"node-1": mock_node}

        with pytest.raises(MeshServiceUnavailableError):
            await service.send_command("node-1", "version")


@pytest.mark.unit
@pytest.mark.asyncio
async def test_send_command_translates_network_error_to_transport_error():
    """Transient NetworkError (DNS lookup failed, host unreachable) →
    MeshTransportError → HTTP 502 with retry hint, not a generic 500."""
    from unittest.mock import AsyncMock, MagicMock

    import aiocoap.error

    from src.core.devices.exceptions import MeshTransportError
    from src.mesh.service import MeshService

    service = MeshService()
    service._rpc = MagicMock()
    service._rpc.attempt_timeout = MagicMock(return_value=47.0)
    service._rpc.send_rpc_with_timeout = AsyncMock(side_effect=aiocoap.error.NetworkError("dns lookup failed"))
    service._gateway = MagicMock()
    node = MagicMock()
    node.uri = "coap://example:5683"
    node.online = True
    service._gateway.registered_nodes = {"node-1": node}

    with pytest.raises(MeshTransportError):
        await service.send_command("node-1", "version")


@pytest.mark.unit
@pytest.mark.asyncio
async def test_send_command_translates_transient_error_to_503() -> None:
    """MeshTransportTransientError from the helper (raised when the CoAP
    context is mid-restart) is translated to MeshServiceUnavailableError →
    HTTP 503 with retry hint, mirroring the LibraryShutdown handler."""
    from src.core.devices.exceptions import MeshTransportTransientError

    service = MeshService()
    service._gateway = MagicMock()
    service._rpc = AsyncMock()
    service._rpc.attempt_timeout = MagicMock(return_value=47.0)
    service._rpc.send_rpc_with_timeout.side_effect = MeshTransportTransientError("CoAP context restart in progress")
    mock_node = MagicMock()
    mock_node.online = True
    mock_node.uri = "coap://[::1]:5683"
    service._gateway.registered_nodes = {"node-1": mock_node}

    with pytest.raises(MeshServiceUnavailableError):
        await service.send_command("node-1", "version")
