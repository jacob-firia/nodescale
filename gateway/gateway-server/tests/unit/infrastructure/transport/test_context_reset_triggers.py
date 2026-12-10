# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests: what does and does not reset the CoAP context.

Only evidence about the socket itself (the recvq watchdog and the fast
post-ICMP check) resets it. A mesh that stops answering, and node errnos on
every node, are reported as health and never acted on. When every node polled
on a mesh in a cycle fails with no route, that mesh enters ``no_route_to_mesh``.
"""

import asyncio
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest

from src.mesh.feature_data import ConnectionStatus
from src.mesh.gateway import MeshGateway
from src.mesh.mesh_sweep import DEFAULT_MESH_ID, MeshSweep
from src.mesh.node_proxy import TransportNodeProxy


def _make_dummy_sync_manager() -> MagicMock:
    """MagicMock with serializable defaults so CBOR encoding in observability decorators doesn't explode."""
    sm = MagicMock()
    sm.get_pending_desired_data.return_value = {}
    sm.get_earliest_queue_time.return_value = None
    return sm


def _dummy_sync_manager_factory(_mac: str, _node_status_ref: Any) -> MagicMock:
    return _make_dummy_sync_manager()


@pytest.fixture
def mock_rpc() -> Any:
    rpc = MagicMock()
    rpc.send_rpc = AsyncMock()

    async def _swt(uri, func, args, *, timeout, response_expected=True, probe=False, timing=None):
        # send_rpc_with_timeout shim: callers configure side_effect/return_value
        # on rpc.send_rpc and the helper delegates here. We honour the timeout
        # argument so tests that arrange a hanging send_rpc see a TimeoutError
        # under the same wall-clock contract the real helper enforces.
        return await asyncio.wait_for(
            rpc.send_rpc(uri, func, args, response_expected=response_expected),
            timeout=timeout,
        )

    rpc.send_rpc_with_timeout = AsyncMock(side_effect=_swt)
    return rpc


@pytest.fixture
def mock_udp_rpc() -> Any:
    udp_rpc = MagicMock()
    udp_rpc.register_handler = MagicMock()
    return udp_rpc


@pytest.fixture
async def gateway(mock_rpc: Any, mock_udp_rpc: Any) -> Any:
    gw = MeshGateway(
        rpc=mock_rpc,
        udp_rpc=mock_udp_rpc,
        sync_manager_factory=_dummy_sync_manager_factory,
        mesh_config={
            "rpc_timeout": 0.1,
            "max_failed_polls": 50,
        },
    )
    yield gw
    # A stuck errno arms the fast reader check; reap it rather than leave it pending.
    pending = gw.cancel_pending_probes()
    if pending:
        await asyncio.wait(pending)


def _register_online_node(gateway: Any, mac: Any = "AA:BB:CC:DD:EE:01") -> Any:
    twin = TransportNodeProxy(node_mac=mac, node_uri="coap://[fe80::1]:5683", sync_manager=_make_dummy_sync_manager())
    twin.status = ConnectionStatus.ONLINE
    gateway.registered_nodes[mac] = twin
    gateway.nodes_by_uri[twin.uri] = twin
    return twin


def _sweep(gateway: MeshGateway) -> MeshSweep:
    return gateway.sweeps[DEFAULT_MESH_ID]


@pytest.mark.unit
class TestContextResetTriggers:
    """Tests for trigger classification in context reset."""

    async def test_stuck_errnos_on_every_node_never_reset(self, gateway: Any, mock_rpc: Any) -> None:
        """ECONNREFUSED from every node is a fact about the nodes, not the socket."""
        import errno as _errno

        for i in range(5):
            _register_online_node(gateway, mac=f"AA:BB:CC:DD:EE:{i + 1:02X}")
        mock_rpc.send_rpc.side_effect = OSError(_errno.ECONNREFUSED, "Connection refused")

        for _ in range(3):
            await gateway.poll_all_once()

        assert gateway.context_reset_count == 0
        assert gateway._context_reset_trigger == ""
        assert _sweep(gateway).no_route_to_mesh is False

    async def test_an_all_timeout_mesh_is_counted_and_never_reset(self, gateway: Any, mock_rpc: Any) -> None:
        """Silence is health: the stall counter climbs and nothing is rebuilt."""
        _register_online_node(gateway)

        async def _block_forever(*_a: Any, **_kw: Any) -> None:
            await asyncio.sleep(10)

        mock_rpc.send_rpc.side_effect = _block_forever

        for _ in range(8):
            await gateway.poll_all_once()

        assert _sweep(gateway).consecutive_all_timeout_cycles == 8
        assert gateway.context_reset_count == 0
        assert gateway._context_reset_trigger == ""

    async def test_perform_context_reset_preserves_rpc_wrapper_identity(self, gateway: Any) -> None:
        """A context reset must not leave holders with a shut-down context.

        If ``_perform_context_reset()`` constructed a NEW ``CoAPRPC`` wrapper
        (via ``CoAPRPC.create_server(...)``) and reassigned ``self.rpc``,
        external holders — most notably ``MeshService._rpc``, which is set once
        in ``start()`` and never refreshed — would keep pointing at the OLD
        wrapper whose underlying aiocoap context had been shut down. Their
        ``send_command()`` calls would raise ``LibraryShutdown`` and the user
        would see a generic 500 "An unexpected error occurred" toast.

        So ``_perform_context_reset()`` calls
        ``self.rpc.restart_context()`` which replaces only the inner
        ``aiocoap.Context`` in place. The wrapper object identity is
        preserved so every holder continues to see a live context with no
        coordination required.
        """
        from unittest.mock import patch

        import src.mesh.gateway as mod
        from src.mesh.service import MeshService

        # Mimic what MeshService.start() does in production: hand the same
        # CoAPRPC instance to both the service and the gateway. (Production
        # creates the rpc inside MeshService.start() and passes it to
        # MeshGateway; we wire the relationship backwards here because the
        # gateway fixture already owns mock_rpc.)
        service = MeshService()
        service._gateway = gateway
        service._rpc = gateway.rpc

        original_wrapper = gateway.rpc

        gateway.context_reset_in_progress = False

        # Stub the inner-context shutdown so the test never opens a real socket.
        # Provide an AsyncMock for restart_context so the post-fix code path
        # ("await self.rpc.restart_context()") is awaitable on the MagicMock.
        gateway.rpc._context = MagicMock()
        gateway.rpc._context.shutdown = AsyncMock()
        gateway.rpc._rpc_handlers = {}
        gateway.rpc.restart_context = AsyncMock()

        # Bypass the 1s socket-cleanup sleep in mesh_gateway (matches the
        # pattern from test_reset_log_contains_trigger).
        original_sleep = mod.sleep

        async def fast_sleep(_duration: Any) -> None:
            return None

        mod.sleep = fast_sleep  # type: ignore[assignment]
        try:
            # SENTINEL: a context reset MUST NOT create a new CoAPRPC
            # wrapper. A reset that swaps the wrapper fires this assertion.
            with patch(
                "src.mesh.coap_rpc.CoAPRPC.create_server",
                new_callable=AsyncMock,
            ) as mock_create_server:
                await gateway._perform_context_reset("recvq_stall")

            mock_create_server.assert_not_called()
        finally:
            mod.sleep = original_sleep

        # Wrapper identity preserved — gateway.rpc is the SAME object.
        assert gateway.rpc is original_wrapper, "wrapper was swapped (regression)"

        # MeshService still points at the same wrapper, so its next
        # send_command() call will reach the live context.
        assert service._rpc is gateway.rpc, "MeshService._rpc no longer matches gateway.rpc"

        # The reset must have called the new wrapper-stable restart method.
        gateway.rpc.restart_context.assert_called_once()

    async def test_reset_log_contains_trigger(self, gateway: Any) -> None:
        """The _context_reset_log 'started' entry records the trigger."""
        _sweep(gateway).consecutive_all_timeout_cycles = 5
        gateway.context_reset_in_progress = False

        # Stub the wrapper-stable restart_context() so we don't open a real
        # socket. _perform_context_reset() now delegates to this method (see
        # test_perform_context_reset_preserves_rpc_wrapper_identity for the
        # contract this preserves).
        gateway.rpc._context = MagicMock()
        gateway.rpc.restart_context = AsyncMock()

        import src.mesh.gateway as mod

        original_sleep = mod.sleep

        async def fast_sleep(_duration: Any) -> None:
            return None

        mod.sleep = fast_sleep  # type: ignore[assignment]
        try:
            await gateway._perform_context_reset("recvq_stall")
        finally:
            mod.sleep = original_sleep

        # Check the "started" log entry
        started_entries = [e for e in gateway._context_reset_log if e["type"] == "started"]
        assert len(started_entries) == 1
        assert started_entries[0]["trigger"] == "recvq_stall"
        assert started_entries[0]["stall_cycles"] == {DEFAULT_MESH_ID: 5}

        # Check the "completed" log entry
        completed_entries = [e for e in gateway._context_reset_log if e["type"] == "completed"]
        assert len(completed_entries) == 1
        assert completed_entries[0]["trigger"] == "recvq_stall"
        assert gateway._context_reset_trigger == "recvq_stall"

        # A reset is not a node success: the stall health is left as it was.
        assert _sweep(gateway).consecutive_all_timeout_cycles == 5


def _no_route() -> OSError:
    import errno as _errno

    return OSError(_errno.ENETUNREACH, "Network is unreachable")


@pytest.mark.unit
class TestNoRouteToMesh:
    """Every node polled failing with no route is a state, not a reset."""

    async def test_every_node_unreachable_enters_the_state_without_a_reset(self, gateway: Any, mock_rpc: Any) -> None:
        import errno as _errno
        from unittest.mock import patch

        for i in range(3):
            _register_online_node(gateway, mac=f"AA:BB:CC:DD:EE:{i + 1:02X}")
        errors = [_no_route(), OSError(_errno.EHOSTUNREACH, "No route to host"), _no_route()]
        mock_rpc.send_rpc.side_effect = errors
        store = MagicMock()

        with patch("src.mesh.mesh_sweep.get_error_store", return_value=store):
            await gateway.poll_all_once()

        assert _sweep(gateway).no_route_to_mesh is True
        assert _sweep(gateway).no_route_to_mesh_since is not None
        assert gateway.mesh_report(DEFAULT_MESH_ID, None).no_route_since == _sweep(gateway).no_route_to_mesh_since
        assert gateway.context_reset_count == 0
        codes = [c.args[0].error_code for c in store.record.call_args_list]
        assert codes.count("no_route_to_mesh") == 1

    async def test_the_state_is_recorded_once_per_episode(self, gateway: Any, mock_rpc: Any) -> None:
        from unittest.mock import patch

        _register_online_node(gateway)
        mock_rpc.send_rpc.side_effect = _no_route()
        store = MagicMock()

        with patch("src.mesh.mesh_sweep.get_error_store", return_value=store):
            await gateway.poll_all_once()
            since = _sweep(gateway).no_route_to_mesh_since
            await gateway.poll_all_once()

        assert _sweep(gateway).no_route_to_mesh_since == since
        codes = [c.args[0].error_code for c in store.record.call_args_list]
        assert codes.count("no_route_to_mesh") == 1

    async def test_one_node_failing_another_way_keeps_the_route(self, gateway: Any, mock_rpc: Any) -> None:
        import errno as _errno

        for i in range(2):
            _register_online_node(gateway, mac=f"AA:BB:CC:DD:EE:{i + 1:02X}")
        mock_rpc.send_rpc.side_effect = [_no_route(), OSError(_errno.ECONNREFUSED, "Connection refused")]

        await gateway.poll_all_once()

        assert _sweep(gateway).no_route_to_mesh is False

    async def test_a_success_clears_it(self, gateway: Any, mock_rpc: Any) -> None:
        from unittest.mock import patch

        _register_online_node(gateway)
        mock_rpc.send_rpc.side_effect = _no_route()
        await gateway.poll_all_once()
        assert _sweep(gateway).no_route_to_mesh is True

        mock_rpc.send_rpc.side_effect = None
        mock_rpc.send_rpc.return_value = {"1": {}}
        with patch("src.mesh.gateway.decode_inbound_partial", return_value=({}, {}, {})):
            await gateway.poll_all_once()

        assert _sweep(gateway).no_route_to_mesh is False
        assert _sweep(gateway).no_route_to_mesh_since is None

    async def test_a_timeout_clears_it(self, gateway: Any, mock_rpc: Any) -> None:
        """A timeout means the packet left, so the route is back."""
        _register_online_node(gateway)
        mock_rpc.send_rpc.side_effect = _no_route()
        await gateway.poll_all_once()
        assert _sweep(gateway).no_route_to_mesh is True

        async def _block_forever(*_a: Any, **_kw: Any) -> None:
            await asyncio.sleep(10)

        mock_rpc.send_rpc.side_effect = _block_forever
        await gateway.poll_all_once()

        assert _sweep(gateway).no_route_to_mesh is False
