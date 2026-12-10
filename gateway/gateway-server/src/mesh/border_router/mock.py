# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The mock adapter — an in-memory mesh over the registered fleet, Wi-SUN- or Thread-shaped.

Wi-SUN (the default) wraps the Wi-SUN mock pair: the deterministic tree
``MockTopologyClient`` draws over whatever nodes are registered, and the
counting ``MockBorderRouterControlClient``. It reports wsbrd's capabilities
because it models a wsbrd field; what makes it a mock is ``kind``, not a weaker
contract. So it offers wsbrd's transmit counter and routed-node list too, but
with no radio behind them the counter reads nothing and the list is empty: the
TX-wedge detector runs and never fires, and the fleet registers itself.

Thread (``MOCK_MESH_TECHNOLOGY=thread``) draws a Thread partition over the same
fleet instead (``mock_thread``) — routers with children, link readings on every
uplink, a stale uplink and a router that did not answer — and reports
OpenThread's capabilities, so the map can be driven in Thread shape on a laptop
with no radio. Thread has no PAN- or DODAG-version verbs, no transmit counter
and no routed-node list, so it offers none of them.

The radio factories are the host's real ones: a mocked mesh still runs on a host that may
have an RCP, and ``DEV_DISABLE_RCP_HEALTH_MONITOR`` — not this adapter — is what
turns the log tail off where there is none.
"""

from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING, Any, ClassVar

from src.core.shared.clock import now
from src.mesh.border_router.contract import (
    BorderRouterAdapter,
    BorderRouterKind,
    Capabilities,
    MeshGraph,
    MeshTechnology,
    TopologyMode,
    graph_from_routing_entries,
)
from src.mesh.border_router.graph_client import GraphTopologyClient
from src.mesh.border_router.mock_thread import thread_shaped_graph
from src.mesh.border_router.openthread import OPENTHREAD_CAPABILITIES
from src.mesh.border_router.wsbrd import WSBRD_CAPABILITIES
from src.mesh.border_router_control import BorderRouterControlClient, MockBorderRouterControlClient
from src.mesh.topology_client import MockTopologyClient, TopologyClient

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

    from src.core.gateway.ports import RCPLogSourcePort, RCPManagerPort
    from src.mesh.border_router.contract import RoutedNode

#: The mock tree's first tier has no parent entry and the tree has no
#: border-router entry at all; the generic graph names one under this key.
MOCK_BORDER_ROUTER_KEY = "mock-border-router"

#: The stack the mock models, but its fleet's ids are names, not EUI-64s.
MOCK_WISUN_CAPABILITIES = replace(WSBRD_CAPABILITIES, ids_are_eui64=False)
MOCK_THREAD_CAPABILITIES = replace(OPENTHREAD_CAPABILITIES, ids_are_eui64=False)


class MockBorderRouterAdapter(BorderRouterAdapter):
    """An in-memory mesh drawn over ``registered_node_ids()``.

    Args:
        registered_node_ids: The registered fleet, read afresh on every read.
        technology: The shape to draw: a Wi-SUN tree or a Thread partition.
        thread_faults: In Thread shape, include the stale uplink and the router
            that did not answer (see ``mock_thread``).
    """

    kind: ClassVar[BorderRouterKind] = "mock"

    def __init__(
        self,
        *,
        registered_node_ids: Callable[[], list[str]] = list,
        technology: MeshTechnology = "wisun",
        thread_faults: bool = True,
    ) -> None:
        self._registered = registered_node_ids
        self._technology = technology
        self._thread_faults = thread_faults
        self._tree = MockTopologyClient(get_node_ipv6s=registered_node_ids)
        self._topology = GraphTopologyClient(self.get_topology)
        self._control = MockBorderRouterControlClient()

    @property
    def capabilities(self) -> Capabilities:
        return MOCK_WISUN_CAPABILITIES if self._technology == "wisun" else MOCK_THREAD_CAPABILITIES

    @property
    def topology_client(self) -> TopologyClient:
        return self._topology

    @property
    def network_refresh(self) -> BorderRouterControlClient | None:
        return self._control if self._technology == "wisun" else None

    @property
    def tx_counter(self) -> Callable[[], Awaitable[int | None]] | None:
        return _no_count if self._technology == "wisun" else None

    @property
    def routed_nodes(self) -> Callable[[], Awaitable[list[RoutedNode]]] | None:
        return _none_routed if self._technology == "wisun" else None

    async def get_topology(self, mode: TopologyMode = "cached") -> MeshGraph:  # noqa: ARG002 — in memory
        if self._technology == "thread":
            return thread_shaped_graph(
                self._registered(),
                as_of=now(),
                faults=self._thread_faults,
                border_router_key=MOCK_BORDER_ROUTER_KEY,
            )
        entries = await self._tree.get_routing_graph()
        return graph_from_routing_entries(entries, as_of=now(), border_router_key=MOCK_BORDER_ROUTER_KEY)

    def create_rcp_manager(self, force_container: bool | None = None) -> RCPManagerPort:  # noqa: ARG002 — in memory
        return MockRcpManager()

    def create_rcp_log_source(self, *, since_unix_s: int | None = None) -> RCPLogSourcePort:
        from src.infrastructure.rcp.factory import create_rcp_log_source

        return create_rcp_log_source(since_unix_s=since_unix_s)

    async def close(self) -> None:
        await self._control.close()


async def _no_count() -> int | None:
    """The transmit counter of a mesh with no radio: never read."""
    return None


async def _none_routed() -> list[RoutedNode]:
    """The routed nodes of a mesh with no border router: none; the fleet registers itself."""
    return []


class MockRcpManager:
    """The radio of an in-memory mesh: there is none, so its status is unavailable.

    Asking the host's wsbrd service instead would read a laptop or a test host
    as a gateway whose radio is down. Unavailable is no bad news (its health
    row is UNKNOWN, and the mesh stays up), and a reset changes nothing.
    """

    async def reset_rcp(self) -> dict[str, Any]:
        return {"step": "complete", "status": "success", "service_status": "unavailable", "duration": "0.0s"}

    async def reset_rcp_destructive(self) -> dict[str, Any]:
        return await self.reset_rcp()

    def get_status(self) -> str:
        return "unavailable"
