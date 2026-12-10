# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Fetches whichever history layer answers a mesh trend range.

Thin on purpose. Every decision — which layer, what the resolution is called,
how the numbers are aggregated — lives in ``mesh_trends``, which is pure and
tested without a gateway or a database. This class only knows how to *reach*
the two layers, so a mistake here is a wiring mistake and shows up as an empty
chart rather than as a wrong number.

Separate from ``ObservabilityService`` because that one reads the live in-memory
loggers and nothing else. This reads across memory *and* storage, and the whole
point of the rollup table is that the two disagree about what survives a
restart.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from src.core.observability.use_cases.mesh_trends import build_mesh_trends, resolve_range

if TYPE_CHECKING:
    from src.core.observability.use_cases.mesh_trends import MeshTrends


class MeshTrendService:
    """Assembles one range's trend series from the layer that can answer it."""

    def __init__(
        self,
        *,
        mesh_service: Any = None,
        performance_monitor: Any = None,
        rollup_repo: Any = None,
        node_registry: Any = None,
    ) -> None:
        self._mesh_service = mesh_service
        self._performance_monitor = performance_monitor
        self._rollup_repo = rollup_repo
        # Passed in rather than reached for through the mesh service. A
        # getattr against a plausible-but-absent attribute is exactly how this
        # channel shipped a metric that read healthy through an outage; a
        # missing constructor argument fails where it is wired instead.
        self._node_registry = node_registry

    def query(self, range_key: str | None, mesh: str, *, now: datetime | None = None) -> MeshTrends:
        """Mesh ``mesh``'s series for one range. Never raises on a missing layer.

        Only that mesh's poll cycles, its nodes' stats windows and its rollups
        are read: each mesh is drawn by itself.

        A gateway that has not finished starting, or one whose mesh is down,
        should render an empty chart with its honest resolution note — not a
        500 that hides which of the two layers is missing.
        """
        moment = now or datetime.now(UTC)
        _, spec = resolve_range(range_key)

        cycles: list[Any] = []
        windows: list[Any] = []
        open_window: Any = None
        rollups: list[Any] = []
        uri_to_id: dict[str, str] = {}

        if spec.source == "fine":
            gateway = getattr(self._mesh_service, "gateway", None)
            sweep = gateway.sweeps.get(mesh) if gateway is not None else None
            if sweep is not None:
                cycles = sweep.poll_cycle_history.get_all()
            uri_to_id = self._uri_index(gateway, mesh)
            if self._performance_monitor is not None:
                windows = [
                    _only(window, uri_to_id) for window in self._performance_monitor.windows_since(moment - spec.span)
                ]
                # The window still filling. Without it the per-node table is
                # blank for the first minute after every restart — which is
                # precisely when somebody is watching to see whether the
                # restart fixed anything.
                open_window = self._performance_monitor.open_window()
                if open_window is not None:
                    open_window = _only(open_window, uri_to_id)
        elif self._rollup_repo is not None:
            rollups = self._rollup_repo.read_range(since=moment - spec.span, mesh=mesh)

        return build_mesh_trends(
            range_key,
            now=moment,
            cycles=cycles,
            windows=windows,
            open_window=open_window,
            rollups=rollups,
            uri_to_id=uri_to_id,
        )

    def _uri_index(self, gateway: Any, mesh: str) -> dict[str, str]:
        """URI → node id of mesh ``mesh``'s nodes, the mapping the stats windows do not carry.

        Built from the live proxies because they are the only place a node's URI
        and MAC sit side by side; the registry maps MAC to node from there.
        It is also what says which windows' nodes are this mesh's, so a node
        the gateway has forgotten drops out of the fine layer.
        """
        if gateway is None:
            return {}
        registry = self._node_registry
        index: dict[str, str] = {}
        for proxy in gateway.nodes_on(mesh):
            node_id = registry.node_for_mac(proxy.mac) if registry is not None else None
            index[proxy.uri] = node_id or proxy.mac
        return index


def _only(window: Any, uri_to_id: dict[str, str]) -> Any:
    """``window`` with only the nodes ``uri_to_id`` names: one mesh's share of a gateway-wide window."""
    return replace(window, nodes={uri: stats for uri, stats in window.nodes.items() if uri in uri_to_id})
