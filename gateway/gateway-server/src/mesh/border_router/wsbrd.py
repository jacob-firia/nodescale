# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The wsbrd adapter — the Wi-SUN border router (``wisun-br-linux``), reached over D-Bus.

It holds wsbrd's D-Bus reader and control client, both over one bus session
(``wsbrd_dbus``), and the host's RCP factories. The parent-pointer view it
serves is derived back from its generic graph, which round-trips wsbrd's
routing graph unchanged. wsbrd keeps a TxDuration counter, knows each routed
node's MAC and reports the network name and size it runs with, so this adapter
offers all three optional readers.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, ClassVar

from src.core.shared.clock import now
from src.mesh.border_router.contract import (
    BorderRouterAdapter,
    BorderRouterKind,
    Capabilities,
    MeshGraph,
    TopologyMode,
    graph_from_routing_entries,
)
from src.mesh.border_router.graph_client import GraphTopologyClient
from src.mesh.border_router.wsbrd_dbus import DBusBorderRouterControlClient, DBusTopologyClient, WsbrdBus
from src.mesh.coap_rpc import WISUN_TIMING

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

    from src.core.gateway.ports import RCPLogSourcePort, RCPManagerPort
    from src.mesh.border_router.contract import RoutedNode
    from src.mesh.border_router.wsbrd_dbus import WisunRunningValues
    from src.mesh.border_router_control import BorderRouterControlClient
    from src.mesh.topology_client import TopologyClient

#: wsbrd holds the whole RPL routing graph and answers it over D-Bus without
#: touching the mesh; every node has ranked parents; the graph carries no
#: per-link metrics; the PAN-version and DODAG-version bumps are its own verbs;
#: it logs each fatal radio fault as ``rcp error NAME``; a Wi-SUN field polls
#: with Wi-SUN's timing; its nodes register with their EUI-64s.
WSBRD_CAPABILITIES = Capabilities(
    technology="wisun",
    passive_full_topology=True,
    has_parent_hierarchy=True,
    mesh_wide_link_metrics=False,
    refresh_operations=("pan_version_increment", "rpl_dodag_version_increment"),
    max_routing_nodes=None,
    logs_rcp_faults=True,
    timing=WISUN_TIMING,
    ids_are_eui64=True,
)


#: The tun interface wsbrd brings up (``tun_device`` in ``deploy/wsbrd/config/wsbrd.conf``).
WSBRD_INTERFACE = "tun0"


class WsbrdBorderRouterAdapter(BorderRouterAdapter):
    """wsbrd: the D-Bus reader and control client on one bus, plus the RCP factories.

    Args:
        reader: wsbrd's D-Bus reader; by default one on the adapter's bus.
        control: wsbrd's control client; by default one on the same bus.
    """

    kind: ClassVar[BorderRouterKind] = "wsbrd"

    def __init__(
        self,
        *,
        reader: DBusTopologyClient | None = None,
        control: BorderRouterControlClient | None = None,
    ) -> None:
        bus = WsbrdBus()
        self._routing = reader if reader is not None else DBusTopologyClient(bus)
        self._topology = GraphTopologyClient(self.get_topology, on_close=self._routing.close)
        self._control = control if control is not None else DBusBorderRouterControlClient(bus)

    @property
    def capabilities(self) -> Capabilities:
        return WSBRD_CAPABILITIES

    @property
    def topology_client(self) -> TopologyClient:
        return self._topology

    @property
    def network_refresh(self) -> BorderRouterControlClient:
        return self._control

    @property
    def interface(self) -> str:
        return WSBRD_INTERFACE

    @property
    def tx_counter(self) -> Callable[[], Awaitable[int | None]]:
        return self._routing.get_tx_duration

    @property
    def routed_nodes(self) -> Callable[[], Awaitable[list[RoutedNode]]]:
        return self._routing.get_routed_nodes

    @property
    def running_values(self) -> Callable[[], Awaitable[WisunRunningValues | None]]:
        return self._routing.get_wisun_running_values

    async def get_topology(self, mode: TopologyMode = "cached") -> MeshGraph:  # noqa: ARG002 — passive stack
        """Read the routing graph; wsbrd is passive, so every mode is one D-Bus read.

        wsbrd lists itself as the only parentless entry, so a graph with exactly
        one names its border router. Anything else (a transient connecting node,
        an empty read) leaves the border router unnamed rather than guessed.
        """
        entries = await self._routing.get_routing_graph()
        parentless = [e.node_ipv6 for e in entries if not e.parent_ipv6_addrs]
        return graph_from_routing_entries(
            entries,
            as_of=now(),
            border_router_key=parentless[0] if len(parentless) == 1 else None,
        )

    def create_rcp_manager(self, force_container: bool | None = None) -> RCPManagerPort:
        from src.infrastructure.rcp.factory import create_rcp_manager

        return create_rcp_manager(force_container=force_container)

    def create_rcp_log_source(self, *, since_unix_s: int | None = None) -> RCPLogSourcePort:
        from src.infrastructure.rcp.factory import create_rcp_log_source

        return create_rcp_log_source(since_unix_s=since_unix_s)

    async def close(self) -> None:
        """Disconnect the control client's D-Bus connection."""
        await self._control.close()
