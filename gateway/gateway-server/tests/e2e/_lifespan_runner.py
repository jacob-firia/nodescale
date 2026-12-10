# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""LifespanRunner — encapsulates one ASGI app + LifespanManager + httpx client.

Designed to be created, used, torn down, and re-created — same backing
DB and mesh bus, fresh app each time. Drives the gateway-server through
its three-phase lifespan startup; the harness layer above this owns the
persistent state that survives restarts.

Used by E2EHarness; not intended for direct use by tests.
"""

from __future__ import annotations

import asyncio
import contextlib
from typing import TYPE_CHECKING, Any
from unittest.mock import patch

from asgi_lifespan import LifespanManager
from httpx import ASGITransport, AsyncClient

if TYPE_CHECKING:
    from collections.abc import Callable

    from fastapi import FastAPI

    from src.mesh.gateway import MeshGateway


# The library's default start-up bound is 5 s, which a whole gateway start
# (imports, migrations, every service) can pass on a loaded machine: it then
# fails the test at setup with a bare TimeoutError, whatever the test is about.
LIFESPAN_STARTUP_TIMEOUT_S = 60.0
# Comfortably above ServiceRegistry's per-service budget so the registry's
# named CRITICAL fires first; the outer close bound is larger again.
LIFESPAN_SHUTDOWN_TIMEOUT_S = 90.0
LIFESPAN_CLOSE_TIMEOUT_S = 120.0


class LifespanRunner:
    """Owns one ASGI app + its LifespanManager + httpx client.

    The runner is single-use per cycle: `boot()` sets up; `shutdown()`
    tears down. To restart the gateway, create a new runner with the
    same configuration.
    """

    def __init__(
        self,
        *,
        transport_patches: list[tuple[str, Any]],
        app_factory: Callable[[], FastAPI],
    ) -> None:
        """Initialize the runner.

        Args:
            transport_patches: List of (dotted_path, replacement) pairs
                applied while the lifespan is active. Example:
                  [("src.mesh.transport_factory._coap_override", MockCoAPRPC), ...]
            app_factory: Zero-argument callable that builds the product's
                FastAPI app, called once per boot after the transport patches
                are applied, e.g. ``src.composition.demo.create_app``.
        """
        self._transport_patches = list(transport_patches)
        self._app_factory: Callable[[], FastAPI] = app_factory
        self._exit_stack: contextlib.AsyncExitStack | None = None
        self._app: FastAPI | None = None
        self._client: AsyncClient | None = None
        self._gateway: MeshGateway | None = None

    async def boot(self) -> None:
        """Boot the ASGI app, run lifespan startup, expose client/gateway."""
        if self._exit_stack is not None:
            raise RuntimeError("LifespanRunner already booted; call shutdown() first")

        self._exit_stack = contextlib.AsyncExitStack()
        try:
            # 1. Apply all transport patches (sync context managers). These
            #    stay live for the whole booted lifetime — the mock mesh
            #    transport is exercised on every poll.
            for dotted_path, replacement in self._transport_patches:
                self._exit_stack.enter_context(patch(dotted_path, replacement))

            # 2. Build the app AFTER the transport patches are in place so
            #    module-level imports inside the app see the patched names.
            self._app = self._app_factory()

            # 3. Run the ASGI lifespan startup. LifespanManager is async;
            #    ASGITransport alone does NOT trigger lifespan events.
            #
            #    shutdown_timeout is raised well above the per-service budget in
            #    ServiceRegistry so the registry names the offending service
            #    before the library gives up. The library's own path after its
            #    timeout is a single cancel followed by an unbounded await,
            #    which is no bound at all against a task that ignores
            #    cancellation.
            manager = await self._exit_stack.enter_async_context(
                LifespanManager(
                    self._app,
                    startup_timeout=LIFESPAN_STARTUP_TIMEOUT_S,
                    shutdown_timeout=LIFESPAN_SHUTDOWN_TIMEOUT_S,
                )
            )

            # 4. Wrap in httpx client.
            transport = ASGITransport(app=manager.app)
            self._client = await self._exit_stack.enter_async_context(
                AsyncClient(transport=transport, base_url="http://test")
            )

            # 5. Resolve gateway reference and pin a 1s offline timeout to keep
            #    offline-retry timing snappy in tests (mirrors the production
            #    lifespan, which seeds this from gateway_settings). Bind to a
            #    local so Pyright narrows; app.state.* returns Any.
            gateway: MeshGateway = self._app.state.mesh_service.gateway
            gateway.update_config({"offline_timeout": 1})
            self._gateway = gateway
        except BaseException:
            # If anything raises during boot, unwind anything that succeeded.
            await self._exit_stack.aclose()
            self._exit_stack = None
            self._app = None
            self._client = None
            self._gateway = None
            raise

    async def shutdown(self) -> None:
        """Tear down the lifespan, exit patches, drop references.

        Bounded and loud. The close itself runs under `asyncio.wait` (never
        `wait_for`, which cancels the inner task on timeout and then awaits it
        — deadlocking on exactly the kind of task we are trying to detect), and
        afterwards the app's ServiceRegistry is asked whether it abandoned
        anything. Either condition raises, so a background loop that ignores
        its shutdown surfaces as a named test error instead of a suite that
        stops producing output.
        """
        if self._exit_stack is None:
            return  # idempotent
        stack, self._exit_stack = self._exit_stack, None
        app, self._app = self._app, None
        self._client = None
        self._gateway = None

        close_task = asyncio.ensure_future(stack.aclose())
        _, pending = await asyncio.wait({close_task}, timeout=LIFESPAN_CLOSE_TIMEOUT_S)
        if pending:
            raise RuntimeError(
                f"gateway-server lifespan did not close within {LIFESPAN_CLOSE_TIMEOUT_S}s. "
                "A background service is ignoring its shutdown; the CRITICAL log above "
                "names it and shows its live task stacks."
            )
        close_task.result()  # re-raise anything the close itself raised

        registry = getattr(getattr(app, "state", None), "services", None)
        stuck = list(registry.stuck) if registry is not None else []
        if stuck:
            raise RuntimeError(
                f"gateway-server shutdown left {len(stuck)} service(s) stuck: {', '.join(stuck)}. "
                "Each was logged CRITICAL with its live task stacks and then abandoned."
            )

    @property
    def app(self) -> FastAPI:
        if self._app is None:
            raise RuntimeError("LifespanRunner not booted — call boot() first")
        return self._app

    @property
    def client(self) -> AsyncClient:
        if self._client is None:
            raise RuntimeError("LifespanRunner not booted — call boot() first")
        return self._client

    @property
    def gateway(self) -> MeshGateway:
        if self._gateway is None:
            raise RuntimeError("LifespanRunner not booted — call boot() first")
        return self._gateway
