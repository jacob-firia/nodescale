# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Manages MockNetwork lifecycle as an asyncio task on uvicorn's event loop.

The MockNetwork runs in-process using real CoAP/UDP sockets on loopback.
Mock nodes appear as real devices to the gateway's MeshServicePort — no
monkey-patching or subprocess management needed.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from src.simulation.mock.network import MockNetwork

log = logging.getLogger(__name__)

# Default control plane port for the MockNetwork HTTP server
DEFAULT_CONTROL_PORT = 8888
DEFAULT_SCENARIO = "default"
# How long start() waits for the network to come up before it reports anyway.
START_TIMEOUT_S = 5.0


class MockNetManager:
    """Manages the in-process MockNetwork lifecycle.

    Start/stop the YAML-based MockNetwork as a cancellable asyncio task
    on uvicorn's event loop. Uses real CoAP/UDP sockets so mock nodes
    communicate over loopback just like real firmware devices.
    """

    def __init__(
        self,
        default_scenario: str = DEFAULT_SCENARIO,
        control_port: int = DEFAULT_CONTROL_PORT,
    ):
        self._default_scenario = default_scenario
        self._control_port = control_port
        self._network: MockNetwork | None = None
        self._task: asyncio.Task[Any] | None = None

    @property
    def is_running(self) -> bool:
        """Check if the mock network is currently running.

        Two ownership modes:
        - **Manager-owned**: :meth:`start` spawned ``_task``; the task drives
          the network lifecycle. Running == task alive.
        - **Attached**: a test harness built the network and handed it over
          with :meth:`attach_network`. ``_task`` is ``None``; the network's
          own ``is_running`` flag is authoritative.
        """
        if self._network is None:
            return False
        if self._task is not None:
            return not self._task.done()
        return self._network.is_running

    def attach_network(self, network: MockNetwork) -> None:
        """Attach a :class:`MockNetwork` the caller owns.

        An end-to-end harness that drives its own nodes builds a network over
        them and attaches it here, so the ``/api/v1/dev/mocknet/*`` endpoints
        reach those nodes.

        The manager does not own the attached network's task lifecycle —
        :meth:`stop` will call ``network.stop()`` but will not cancel any task.

        Raises:
            RuntimeError: if a network is already attached or running.
        """
        if self._network is not None:
            raise RuntimeError("MockNetManager already has a network attached")
        self._network = network

    def get_status(self) -> dict[str, Any]:
        """Get current mock network status."""
        if not self.is_running or self._network is None:
            return {
                "running": False,
                "scenario": None,
                "node_count": 0,
                "online_count": 0,
                "offline_count": 0,
            }
        return self._network.get_status()

    async def start(self) -> dict[str, Any]:
        """Start the mock network.

        Returns:
            Status dict after startup.

        Raises:
            RuntimeError: If already running.
        """
        if self.is_running:
            raise RuntimeError("MockNetwork is already running")

        from src.simulation.mock.network import MockNetwork

        self._network = MockNetwork(default_scenario=self._default_scenario)
        from src.infrastructure.tasks.supervised_task import create_supervised_task

        settled = asyncio.Event()
        self._task = create_supervised_task(self._run(settled), component="dev", name="mocknet-manager")

        # The task loads the scenario; it sets ``settled`` once the network is
        # up, or once it has given up and cleared ``_network``.
        try:
            await asyncio.wait_for(settled.wait(), timeout=START_TIMEOUT_S)
        except TimeoutError:
            log.warning("MockNetwork did not start within %.0f seconds", START_TIMEOUT_S)
        else:
            if self._network is None:
                log.warning("MockNetwork did not start")

        status = self.get_status()
        log.info("MockNetwork started: %s nodes, scenario=%s", status.get("node_count", 0), status.get("scenario"))
        return status

    async def stop(self) -> dict[str, Any]:
        """Stop the mock network.

        Returns:
            Status dict after shutdown (running=False).
        """
        if not self.is_running or self._network is None:
            return self.get_status()

        log.info("Stopping MockNetwork...")

        # Stop the network (shuts down nodes, RPC instances, control server)
        await self._network.stop()

        # Cancel the task
        if self._task and not self._task.done():
            self._task.cancel()
            with contextlib.suppress(TimeoutError, asyncio.CancelledError):
                await asyncio.wait_for(self._task, timeout=5.0)

        self._network = None
        self._task = None

        log.info("MockNetwork stopped")
        return self.get_status()

    # ── Pass-through methods (in-process delegation to MockNetwork) ────

    def _require_network(self) -> MockNetwork:
        """Return the live MockNetwork or raise if not running."""
        if self._network is None:
            raise RuntimeError("MockNetwork not running")
        return self._network

    async def send_command(self, device_id: str, command: str, args: dict[str, Any] | None = None) -> dict[str, Any]:
        """Send a command to a mock node.

        Delegates directly to the in-process MockNetwork.

        Returns:
            Command result dict (keys vary by command).

        Raises:
            RuntimeError: If MockNetwork is not running.
            ValueError: If node not found or command invalid (raised by MockNetwork).
        """
        network = self._require_network()
        return await network.send_command(device_id, command, args or {})

    async def send_fleet_command(self, command: str, args: dict[str, Any] | None = None) -> dict[str, Any]:
        """Dispatch a fleet-wide control verb against every mock node.

        Delegates directly to the in-process MockNetwork. Unlike
        :meth:`send_command` there is no ``device_id`` — the verb spans the
        whole registry.

        Returns:
            Fleet command result dict (``success``, ``command``, ``affected``,
            and optionally ``auto_restore_after_seconds``).

        Raises:
            RuntimeError: If MockNetwork is not running.
            ValueError: If the fleet command name is invalid (raised by MockNetwork).
        """
        network = self._require_network()
        return await network.send_fleet_command(command, args or {})

    def list_nodes(self, limit: int = 50, cursor: str | None = None) -> dict[str, Any]:
        """List mock nodes with cursor-based pagination.

        Uses the registry's sorted ID list for stable ordering.

        Returns:
            Dict with ``nodes``, ``total``, and ``next_cursor`` keys.

        Raises:
            RuntimeError: If MockNetwork is not running.
        """
        network = self._require_network()
        all_ids = network.registry._sorted_ids
        total = len(all_ids)

        # Determine start index from cursor
        if cursor:
            import bisect

            start = bisect.bisect_right(all_ids, cursor)
        else:
            start = 0

        page_ids = all_ids[start : start + limit]
        nodes = []
        for nid in page_ids:
            node = network.registry.get(nid)
            if node:
                nodes.append(node.get_state().to_dict())

        next_cursor = page_ids[-1] if len(page_ids) == limit and start + limit < total else None

        return {
            "nodes": nodes,
            "total": total,
            "next_cursor": next_cursor,
        }

    def get_node_info(self, device_id: str) -> dict[str, Any]:
        """Get a single mock node's state as a dict.

        Returns:
            Node state dictionary.

        Raises:
            RuntimeError: If MockNetwork is not running.
            ValueError: If node not found.
        """
        network = self._require_network()
        node = network.get_node(device_id)
        if node is None:
            raise ValueError(f"Node '{device_id}' not found")
        return node.get_state().to_dict()

    def get_received_writes(self, device_id: str) -> list[dict[str, Any]]:
        """A node's received-writes ledger (desired-property deliveries).

        Raises:
            RuntimeError: If MockNetwork is not running.
            ValueError: If node not found.
        """
        network = self._require_network()
        node = network.get_node(device_id)
        if node is None:
            raise ValueError(f"Node '{device_id}' not found")
        return node.received_writes

    def clear_received_writes(self, device_id: str) -> int:
        """Empty a node's received-writes ledger; returns the cleared count.

        Raises:
            RuntimeError: If MockNetwork is not running.
            ValueError: If node not found.
        """
        network = self._require_network()
        node = network.get_node(device_id)
        if node is None:
            raise ValueError(f"Node '{device_id}' not found")
        count = len(node.received_writes)
        node.clear_received_writes()
        return count

    def list_scenarios(self) -> list[dict[str, Any]]:
        """List available YAML scenarios.

        Returns:
            List of scenario info dicts.

        Raises:
            RuntimeError: If MockNetwork is not running.
        """
        network = self._require_network()
        return network.list_scenarios()

    async def start_scenario(self, name: str) -> dict[str, Any]:
        """Stop any running scenario and start a new one by name.

        Returns:
            Network status dict after the switch.

        Raises:
            RuntimeError: If MockNetwork is not running.
            FileNotFoundError: If scenario not found (raised by MockNetwork).
        """
        network = self._require_network()
        await network.start_scenario(name)
        return self.get_status()

    async def reset_network(self) -> dict[str, Any]:
        """Reset MockNetwork to its default scenario.

        Returns:
            Network status dict after reset.

        Raises:
            RuntimeError: If MockNetwork is not running.
        """
        network = self._require_network()
        await network.start_scenario(self._default_scenario)
        return self.get_status()

    async def _run(self, settled: asyncio.Event) -> None:
        """Run the mock network until cancelled; set ``settled`` once it is up or has failed."""
        try:
            if self._network is None:
                return
            await self._network.start(control_port=self._control_port)
            settled.set()
            # Keep alive until cancelled
            await asyncio.get_running_loop().create_future()
        except asyncio.CancelledError:
            log.info("MockNetwork task cancelled")
        except Exception:
            log.exception("MockNetwork crashed unexpectedly")
        finally:
            # Ensure cleanup if task ends for any reason
            if self._network and self._network.is_running:
                try:
                    await self._network.stop()
                except Exception:
                    log.exception("Error during MockNetwork cleanup")
            self._network = None
            self._task = None
            settled.set()
