# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""UDP6 listener recovery — restart_listener preservation + connection_lost wiring.

Where an end-to-end test walks the watchdog → restart flow against the full
app boot, these tests pin two narrow contracts against the real ``UDP6RPC`` running on a real
loopback socket:

1. ``restart_listener`` is in-place: registered handlers and the bind tuple
   survive the swap, and ``_listener_dead`` is cleared.
2. The inner ``_UDP6ServerProtocol.connection_lost(exc)`` path flips the
   wrapper's ``_listener_dead`` flag and writes a HIGH-severity
   ``listener_connection_lost`` ErrorRecord so an operator sees the failure
   on the diagnostic endpoints instead of in a silent log line.
"""

from __future__ import annotations

import pytest

from src.mesh.udp6_rpc import UDP6RPC


@pytest.mark.integration
@pytest.mark.asyncio
async def test_restart_listener_preserves_registered_handlers(free_port: int) -> None:
    """After ``restart_listener``, registered handlers must still be available.

    The wrapper holds ``_rpc_handlers``; the inner protocol reads through the
    owner reference. So a transport swap must not lose handlers — registering
    after every restart would defeat the watchdog's whole point.
    """
    udp = await UDP6RPC.create_server(bind=("::1", free_port))

    handler_calls: list[tuple[tuple[str, int], list]] = []

    async def my_handler(remote_addr: tuple[str, int], args: list) -> None:
        handler_calls.append((remote_addr, args))

    udp.register_handler("test_func", my_handler)

    await udp.restart_listener()

    # After restart, the handler should still be registered against the
    # same wrapper, with the same callable identity.
    assert "test_func" in udp._rpc_handlers
    assert udp._rpc_handlers["test_func"] is my_handler

    await udp.shutdown()


@pytest.mark.integration
@pytest.mark.asyncio
async def test_restart_listener_preserves_bind_and_clears_dead_flag(free_port: int) -> None:
    """``restart_listener`` rebinds to the preserved tuple and clears the dead flag.

    The bind tuple is stamped on ``UDP6RPC.create_server`` so the watchdog
    doesn't need to know it. ``_listener_dead`` is the predicate the watchdog
    reads before deciding to restart — the post-restart state must be False.
    """
    bind_tuple = ("::1", free_port)
    udp = await UDP6RPC.create_server(bind=bind_tuple)
    assert udp._bind == bind_tuple

    # Simulate the kernel-reported death state the watchdog would observe.
    udp._listener_dead = True

    await udp.restart_listener()

    assert udp._bind == bind_tuple
    assert udp._listener_dead is False

    await udp.shutdown()


@pytest.mark.unit
@pytest.mark.asyncio
async def test_connection_lost_sets_dead_flag_and_records_error(free_port: int) -> None:
    """``connection_lost`` flips ``_listener_dead`` and records a HIGH ErrorRecord.

    The inner ``_UDP6ServerProtocol`` is a nested class on ``UDP6RPC`` and holds
    a back-reference to its owner so it can mutate listener-health state on the
    wrapper. Constructing one directly is the cleanest way to assert that
    ``connection_lost(exc)`` calls flow through to:

    1. ``owner._listener_dead = True`` (read by the watchdog), and
    2. a ``listener_connection_lost`` row in the ``ErrorStore`` with
       ``severity=HIGH`` and ``component="mesh.udp6"`` (read by the diag
       endpoints — the silent-failure fix that this whole task is about).
    """
    from src.infrastructure.errors.error_store import (
        get_error_store,
        init_error_store,
    )

    # Fresh store so we don't depend on prior test ordering.
    init_error_store(capacity=10)
    store = get_error_store()
    assert store is not None
    pre_count = sum(1 for r in store.get_recent(limit=100) if r["error_code"] == "listener_connection_lost")

    udp = await UDP6RPC.create_server(bind=("::1", free_port))

    # Construct the inner protocol directly so the test isn't coupled to
    # the live transport's private ``_protocol`` reference, which is set
    # by the asyncio runtime and could change shape.
    proto = UDP6RPC._UDP6ServerProtocol(udp)
    proto.connection_lost(OSError("simulated transport death"))

    assert udp._listener_dead is True

    post_count = sum(1 for r in store.get_recent(limit=100) if r["error_code"] == "listener_connection_lost")
    assert post_count == pre_count + 1

    # The recorded row should be HIGH-severity and tagged with the mesh.udp6
    # component so it surfaces via the diagnostic endpoints.
    recorded = next(r for r in store.get_recent(limit=100) if r["error_code"] == "listener_connection_lost")
    assert recorded["severity"] == "HIGH"
    assert recorded["component"] == "mesh.udp6"

    await udp.shutdown()
