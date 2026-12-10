# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Reaching the two history layers.

The service is deliberately thin — every decision lives in the pure
``mesh_trends`` module — so what is pinned here is the reaching: that the short
range never touches the database, that the long ranges never touch memory, and
that a half-started gateway renders an empty chart carrying its honest
resolution note instead of a 500 that hides which layer is missing.

The last one matters more than it looks: this page is what somebody opens when
the mesh is unhealthy, which is exactly when the mesh service may not be there.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any

import pytest

from src.core.observability.mesh_rollup import MeshRollup
from src.core.observability.use_cases.mesh_trend_service import MeshTrendService
from src.mesh.stats_window import StatsWindow

pytestmark = pytest.mark.unit

NOON = datetime(2026, 8, 14, 12, 0, tzinfo=UTC)


class _Monitor:
    def __init__(self, windows: list[Any] | None = None, open_window: Any = None) -> None:
        self.windows = windows or []
        self._open = open_window
        self.asked = False

    def windows_since(self, since: Any) -> list[Any]:
        """Records that it was asked; the span itself is the service's business."""
        _ = since
        self.asked = True
        return self.windows

    def open_window(self) -> Any:
        return self._open


class _Repo:
    def __init__(self, rollups: list[MeshRollup] | None = None) -> None:
        self.rollups = rollups or []
        self.asked = False

    def read_range(
        self, *, since: Any, until: Any = None, node_id: Any = None, mesh: Any = None
    ) -> list[MeshRollup]:
        """Signature-compatible with the real repo: narrows to ``mesh`` as the real one does."""
        _ = (since, until, node_id)
        self.asked = True
        return [r for r in self.rollups if mesh is None or r.mesh == mesh]


def _cycle(offset_s: float) -> dict[str, Any]:
    return {"ts": (NOON + timedelta(seconds=offset_s)).timestamp(), "polled": 10, "successes": 9}


def _rollup(node_id: str = "N-1", *, bucket: datetime = NOON, mesh: str = "subghz") -> MeshRollup:
    return MeshRollup(
        node_id=node_id,
        mesh=mesh,
        bucket_start=bucket,
        bucket_end=bucket + timedelta(minutes=10),
        polls=40,
        responses=39,
        success_pct=97.5,
    )


def _sweep(cycles: list[Any] | None = None) -> SimpleNamespace:
    return SimpleNamespace(poll_cycle_history=SimpleNamespace(get_all=lambda: list(cycles or [])))


def _mesh_service(
    *proxies: SimpleNamespace, cycles: list[Any] | None = None, other_cycles: list[Any] | None = None
) -> SimpleNamespace:
    """A gateway with a ``subghz`` mesh (``cycles``) and a ``2p4ghz`` mesh (``other_cycles``)."""
    gateway = SimpleNamespace(
        sweeps={"subghz": _sweep(cycles), "2p4ghz": _sweep(other_cycles)},
        nodes_on=lambda mesh: [p for p in proxies if p.mesh_id == mesh],
    )
    return SimpleNamespace(gateway=gateway)


def _proxy(mac: str, mesh: str = "subghz") -> SimpleNamespace:
    return SimpleNamespace(mac=mac, uri=f"coap://[{mac}]", mesh_id=mesh)


def _window(timestamp: datetime, nodes: dict[str, dict[str, Any]]) -> StatsWindow:
    return StatsWindow(timestamp=timestamp, window_seconds=60.0, nodes=nodes, totals={})


class _Registry:
    def __init__(self, nodes: dict[str, str]) -> None:
        self._nodes = nodes

    def node_for_mac(self, mac: str) -> str | None:
        return self._nodes.get(mac)


class TestLayerSelection:
    def test_the_short_range_never_touches_the_database(self) -> None:
        """A per-poll chart reading a ten-minute table would be slower and less
        detailed than the memory it already has."""
        repo = _Repo([_rollup()])
        service = MeshTrendService(
            mesh_service=_mesh_service(cycles=[_cycle(-60)]),
            performance_monitor=_Monitor(),
            rollup_repo=repo,
        )

        service.query("3h", "subghz", now=NOON)

        assert repo.asked is False

    @pytest.mark.parametrize("range_key", ["24h", "7d"])
    def test_the_long_ranges_never_touch_memory(self, range_key: str) -> None:
        """Memory only holds a few hours; reading it for a 7 d chart would draw
        a week's axis over an afternoon's data."""
        monitor = _Monitor()
        service = MeshTrendService(
            mesh_service=_mesh_service(cycles=[_cycle(-60)]),
            performance_monitor=monitor,
            rollup_repo=_Repo([_rollup(bucket=NOON - timedelta(hours=1))]),
        )

        trends = service.query(range_key, "subghz", now=NOON)

        assert monitor.asked is False
        assert trends.resolution == "rollup"

    def test_the_short_range_reads_the_poll_cycle_ring(self) -> None:
        service = MeshTrendService(
            mesh_service=_mesh_service(cycles=[_cycle(-60), _cycle(-54)]),
            performance_monitor=_Monitor(),
        )

        trends = service.query("3h", "subghz", now=NOON)

        assert trends.resolution == "fine"
        assert len(trends.points) == 1


class TestTheUriIndex:
    def test_it_names_nodes_by_node(self) -> None:
        """The stats windows are keyed by URI; every surface a person reads is
        keyed by node."""
        window = _window(NOON - timedelta(minutes=1), {"coap://[aa]": {"requests": 5, "success_rate": 100.0}})
        service = MeshTrendService(
            mesh_service=_mesh_service(_proxy("aa")),
            performance_monitor=_Monitor([window]),
            node_registry=_Registry({"aa": "node-aa"}),
        )

        trends = service.query("3h", "subghz", now=NOON)

        assert [n.node_id for n in trends.nodes] == ["node-aa"]

    def test_the_table_is_not_blank_before_a_window_closes(self) -> None:
        """A stats window only lands when it closes, so for the first minute
        after a restart the completed windows hold nothing — which is exactly
        when somebody is watching to see whether the restart helped."""
        open_window = _window(NOON, {"coap://[aa]": {"requests": 3, "success_rate": 100.0}})
        service = MeshTrendService(
            mesh_service=_mesh_service(_proxy("aa")),
            performance_monitor=_Monitor([], open_window=open_window),
            node_registry=_Registry({"aa": "node-aa"}),
        )

        trends = service.query("3h", "subghz", now=NOON)

        assert [n.node_id for n in trends.nodes] == ["node-aa"]

    def test_an_uncommissioned_node_is_named_by_mac(self) -> None:
        window = _window(NOON - timedelta(minutes=1), {"coap://[aa]": {"requests": 5, "success_rate": 100.0}})
        service = MeshTrendService(
            mesh_service=_mesh_service(_proxy("aa")),
            performance_monitor=_Monitor([window]),
            node_registry=_Registry({}),
        )

        assert [n.node_id for n in service.query("3h", "subghz", now=NOON).nodes] == ["aa"]


class TestOneMeshAtATime:
    """Each mesh is drawn by itself: another mesh's cycles, nodes and rollups stay out."""

    def test_the_fine_layer_reads_only_that_meshs_cycles(self) -> None:
        service = MeshTrendService(
            mesh_service=_mesh_service(cycles=[_cycle(-60), _cycle(-54)], other_cycles=[_cycle(-300), _cycle(-294)]),
            performance_monitor=_Monitor(),
        )

        assert len(service.query("3h", "subghz", now=NOON).points) == 1
        assert len(service.query("3h", "2p4ghz", now=NOON).points) == 1
        assert service.query("3h", "subghz", now=NOON).points != service.query("3h", "2p4ghz", now=NOON).points

    def test_the_fine_layer_lists_only_that_meshs_nodes(self) -> None:
        window = _window(
            NOON - timedelta(minutes=1),
            {
                "coap://[aa]": {"requests": 5, "success_rate": 100.0},
                "coap://[bb]": {"requests": 5, "success_rate": 100.0},
            },
        )
        service = MeshTrendService(
            mesh_service=_mesh_service(_proxy("aa"), _proxy("bb", mesh="2p4ghz")),
            performance_monitor=_Monitor([window]),
            node_registry=_Registry({}),
        )

        assert [n.node_id for n in service.query("3h", "subghz", now=NOON).nodes] == ["aa"]
        assert [n.node_id for n in service.query("3h", "2p4ghz", now=NOON).nodes] == ["bb"]

    def test_the_rollup_layer_reads_only_that_meshs_rows(self) -> None:
        hour_ago = NOON - timedelta(hours=1)
        service = MeshTrendService(
            rollup_repo=_Repo([_rollup("N-1", bucket=hour_ago), _rollup("N-2", bucket=hour_ago, mesh="2p4ghz")]),
        )

        assert [n.node_id for n in service.query("24h", "2p4ghz", now=NOON).nodes] == ["N-2"]

    def test_a_mesh_the_gateway_does_not_run_draws_an_empty_chart(self) -> None:
        service = MeshTrendService(mesh_service=_mesh_service(cycles=[_cycle(-60), _cycle(-54)]))

        assert service.query("3h", "nosuch", now=NOON).points == []


class TestDegradedWiring:
    def test_no_mesh_service_still_answers(self) -> None:
        """This page is opened when the mesh is unhealthy — which is exactly
        when the mesh service may not be there."""
        trends = MeshTrendService().query("3h", "subghz", now=NOON)

        assert trends.points == []
        assert trends.resolution == "fine"
        assert trends.resolution_note  # the honesty line survives the outage

    def test_no_rollup_repo_still_answers(self) -> None:
        trends = MeshTrendService(mesh_service=_mesh_service()).query("7d", "subghz", now=NOON)

        assert trends.points == []
        assert trends.range_key == "7d"

    def test_a_gateway_that_has_recorded_no_cycle_yet_still_answers(self) -> None:
        service = MeshTrendService(mesh_service=_mesh_service())

        assert service.query("3h", "subghz", now=NOON).points == []

    def test_an_unknown_range_answers_the_default(self) -> None:
        trends = MeshTrendService().query("42y", "subghz", now=NOON)

        assert trends.range_key == "3h"
