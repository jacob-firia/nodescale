# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The parent-pointer view every adapter serves, derived from its own generic graph.

Rollout depth and the map links read a ``TopologyClient``. Each adapter
hands them this one, built over its ``get_topology``, so the parent view is
derived from the graph the same way on every stack (``contract.parent_view``)
instead of each adapter keeping a second copy of its own mesh logic.

``get_routing_graph`` reads the ``cached`` graph by default, for the rollout
and the map; a polled read that must not wait on a mesh query
(a Thread sweep) asks for ``background``.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from src.mesh.border_router.contract import parent_view
from src.mesh.topology_client import TopologyClient

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

    from src.mesh.border_router.contract import MeshGraph, TopologyEntry, TopologyMode


class GraphTopologyClient(TopologyClient):
    """A ``TopologyClient`` over an adapter's ``get_topology``.

    Args:
        read_graph: The adapter's ``get_topology``.
        on_close: What closing this client releases (wsbrd's D-Bus session,
            the OpenThread control session).
    """

    def __init__(
        self,
        read_graph: Callable[[TopologyMode], Awaitable[MeshGraph]],
        *,
        on_close: Callable[[], Awaitable[None]] | None = None,
    ) -> None:
        self._read_graph = read_graph
        self._on_close = on_close

    async def get_routing_graph(self, mode: TopologyMode = "cached") -> list[TopologyEntry]:
        return parent_view(await self._read_graph(mode))

    async def close(self) -> None:
        if self._on_close is not None:
            await self._on_close()
