# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The mesh_node envelope reports a closed ten-minute window, per node.

This is the only per-node mesh history that reaches cloud, and nothing on the
gateway keeps a per-node ten-minute series, so a window that emits wrong is not
correctable later — there is no source to recompute it from.

Every number here is a delta. The failure this file exists to prevent is the
one the fleet channel already shipped once: a value that looks plausible,
reads as healthy, and is measuring something other than what its name says.
The specific traps are lifetime counters worn as a window (a node dead for ten
minutes still reading 99.9% because it was perfect for a month), and latency
read live off `node_metrics`, which is wiped every 60 seconds and would put a
one-minute sample under a ten-minute label.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from src.infrastructure.tasks.mesh_telemetry import MeshNodeSnapshotBuilder
from src.mesh.feature_data import ConnectionStatus
from src.mesh.features_desc import NODE_SET


def _proxy(
    mac: str,
    *,
    status: ConnectionStatus = ConnectionStatus.ONLINE,
    polls: int = 0,
    responses: int = 0,
    last_response_time: float | None = None,
    mesh_id: str = "subghz",
) -> SimpleNamespace:
    return SimpleNamespace(
        mac=mac,
        mesh_id=mesh_id,
        uri=f"coap://[{mac}]",
        status=status,
        poll_count=polls,
        response_count=responses,
        last_response_time=last_response_time,
    )


def _gateway(*proxies: SimpleNamespace) -> SimpleNamespace:
    return SimpleNamespace(registered_nodes={p.mac: p for p in proxies})


class _Registry:
    """Minimal NodeRegistry stand-in: mac→node and mac→feature data."""

    def __init__(
        self,
        nodes: dict[str, str] | None = None,
        feature_data: dict[str, dict[str, Any]] | None = None,
    ) -> None:
        self._nodes = nodes or {}
        self._feature_data = feature_data or {}

    def node_for_mac(self, mac: str) -> str | None:
        return self._nodes.get(mac)

    def get(self, mac: str) -> Any:
        if mac not in self._feature_data:
            return None
        data = self._feature_data[mac]
        return SimpleNamespace(get_feature_data=lambda name: data.get(name))


class _Monitor:
    """PerformanceMonitor stand-in returning fixed completed windows."""

    def __init__(self, *windows: SimpleNamespace) -> None:
        self._windows = list(windows)

    def windows_since(self, since: Any) -> list[SimpleNamespace]:
        """Ignores the mark: these tests fix the window set and vary the node."""
        _ = since
        return self._windows


def _window(uri: str, *, requests: int, p50: float, p95: float) -> SimpleNamespace:
    return SimpleNamespace(nodes={uri: {"requests": requests, "poll_latency_ms": {"p50": p50, "p95": p95}}})


def _rows(snapshot: dict | None) -> list[dict[str, Any]]:
    assert snapshot is not None
    return snapshot["nodes"]


class TestTheFirstTick:
    def test_a_fresh_builder_emits_nothing(self) -> None:
        """There is no window yet — only a lifetime total, which is not one."""
        builder = MeshNodeSnapshotBuilder()

        assert builder.build(_gateway(_proxy("aa", polls=900, responses=880))) is None

    def test_a_node_that_appears_later_waits_a_window_too(self) -> None:
        builder = MeshNodeSnapshotBuilder()
        first = _proxy("aa", polls=10, responses=10)
        builder.build(_gateway(first))

        first.poll_count, first.response_count = 20, 20
        snapshot = builder.build(_gateway(first, _proxy("bb", polls=5, responses=5)))

        assert [r["mac"] for r in _rows(snapshot)] == ["aa"]


class TestTheDeltas:
    def test_it_reports_the_window_not_the_lifetime(self) -> None:
        builder = MeshNodeSnapshotBuilder()
        proxy = _proxy("aa", polls=1000, responses=990)
        builder.build(_gateway(proxy))

        proxy.poll_count, proxy.response_count = 1010, 1005
        row = _rows(builder.build(_gateway(proxy)))[0]

        assert row["polls"] == 10  # 1010 - 1000
        assert row["responses"] == 15  # 1005 - 990

    def test_a_month_of_perfection_does_not_hide_ten_dead_minutes(self) -> None:
        """The reason success_pct is derived from deltas and nothing else."""
        builder = MeshNodeSnapshotBuilder()
        proxy = _proxy("aa", polls=100_000, responses=100_000)
        builder.build(_gateway(proxy))

        proxy.poll_count = 100_010  # ten polls, no answers
        row = _rows(builder.build(_gateway(proxy)))[0]

        assert row["success_pct"] == 0.0

    def test_success_pct_is_none_when_the_node_was_not_polled(self) -> None:
        """Zero would read as a total outage; the node was simply not reached."""
        builder = MeshNodeSnapshotBuilder()
        proxy = _proxy("aa", polls=50, responses=50)
        builder.build(_gateway(proxy))

        row = _rows(builder.build(_gateway(proxy)))[0]

        assert row["polls"] == 0
        assert row["success_pct"] is None

    def test_a_healthy_window_reads_as_healthy(self) -> None:
        builder = MeshNodeSnapshotBuilder()
        proxy = _proxy("aa", polls=0, responses=0)
        builder.build(_gateway(proxy))

        proxy.poll_count, proxy.response_count = 40, 39
        row = _rows(builder.build(_gateway(proxy)))[0]

        assert row["success_pct"] == 97.5

    def test_an_operator_stats_reset_skips_the_row(self) -> None:
        """MeshService.reset_node_stats zeroes both counters mid-window. A
        negative delta is not a measurement, and clamping it to zero would
        invent an outage that never happened."""
        builder = MeshNodeSnapshotBuilder()
        proxy = _proxy("aa", polls=500, responses=490)
        builder.build(_gateway(proxy))

        proxy.poll_count, proxy.response_count = 3, 3  # reset, then polled thrice
        assert builder.build(_gateway(proxy)) is None

    def test_it_recovers_the_window_after_a_reset(self) -> None:
        builder = MeshNodeSnapshotBuilder()
        proxy = _proxy("aa", polls=500, responses=490)
        builder.build(_gateway(proxy))
        proxy.poll_count, proxy.response_count = 3, 3
        builder.build(_gateway(proxy))  # skipped, but the new baseline is kept

        proxy.poll_count, proxy.response_count = 13, 12
        row = _rows(builder.build(_gateway(proxy)))[0]

        assert row["polls"] == 10
        assert row["responses"] == 9


class TestIdentity:
    def test_the_node_id_comes_from_the_registry(self) -> None:
        builder = MeshNodeSnapshotBuilder()
        registry = _Registry(nodes={"aa": "node-aa"})
        proxy = _proxy("aa")
        builder.build(_gateway(proxy), registry)

        proxy.poll_count = 1
        row = _rows(builder.build(_gateway(proxy), registry))[0]

        assert row["node_id"] == "node-aa"

    def test_an_uncommissioned_node_falls_back_to_its_mac(self) -> None:
        builder = MeshNodeSnapshotBuilder()
        proxy = _proxy("aa")
        builder.build(_gateway(proxy), _Registry())

        proxy.poll_count = 1
        row = _rows(builder.build(_gateway(proxy), _Registry()))[0]

        assert row["node_id"] == "aa"

    def test_the_mac_rides_along_for_field_cross_checks(self) -> None:
        builder = MeshNodeSnapshotBuilder()
        registry = _Registry(nodes={"aa": "node-aa"})
        proxy = _proxy("aa")
        builder.build(_gateway(proxy), registry)

        proxy.poll_count = 1
        assert _rows(builder.build(_gateway(proxy), registry))[0]["mac"] == "aa"

    def test_each_row_names_the_mesh_its_node_is_on(self) -> None:
        """Rollups are stored per mesh so each mesh's trends are drawn by themselves."""
        builder = MeshNodeSnapshotBuilder()
        wisun, thread = _proxy("aa"), _proxy("bb", mesh_id="2p4ghz")
        builder.build(_gateway(wisun, thread))

        wisun.poll_count = thread.poll_count = 1
        rows = _rows(builder.build(_gateway(wisun, thread)))
        assert {r["mac"]: r["mesh"] for r in rows} == {"aa": "subghz", "bb": "2p4ghz"}

    def test_one_row_per_node(self) -> None:
        """The cloud indexes on node_id per snapshot; duplicates break it."""
        builder = MeshNodeSnapshotBuilder()
        proxies = [_proxy(m) for m in ("aa", "bb", "cc")]
        builder.build(_gateway(*proxies))

        for p in proxies:
            p.poll_count = 1
        rows = _rows(builder.build(_gateway(*proxies)))

        assert len({r["node_id"] for r in rows}) == len(rows) == 3


class TestStatusAndFreshness:
    @pytest.mark.parametrize("status", list(ConnectionStatus))
    def test_it_carries_the_meshs_own_verdict(self, status: ConnectionStatus) -> None:
        builder = MeshNodeSnapshotBuilder()
        proxy = _proxy("aa", status=status)
        builder.build(_gateway(proxy))

        proxy.poll_count = 1
        assert _rows(builder.build(_gateway(proxy)))[0]["status"] == status.value

    def test_a_node_never_heard_from_has_no_age(self) -> None:
        builder = MeshNodeSnapshotBuilder()
        proxy = _proxy("aa", last_response_time=None)
        builder.build(_gateway(proxy))

        proxy.poll_count = 1
        assert _rows(builder.build(_gateway(proxy)))[0]["last_response_age_s"] is None

    def test_the_age_is_measured_from_the_last_response(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr("src.core.shared.clock.epoch", lambda: 1_000.0)
        builder = MeshNodeSnapshotBuilder()
        proxy = _proxy("aa", last_response_time=880.0)
        builder.build(_gateway(proxy))

        proxy.poll_count = 1
        assert _rows(builder.build(_gateway(proxy)))[0]["last_response_age_s"] == 120.0


class TestRssi:
    def test_the_never_reported_sentinel_emits_as_null(self) -> None:
        """-255 is "no reading", not a catastrophically weak link."""
        builder = MeshNodeSnapshotBuilder()
        registry = _Registry(feature_data={"aa": {NODE_SET: {"meshRssi": -255}}})
        proxy = _proxy("aa")
        builder.build(_gateway(proxy), registry)

        proxy.poll_count = 1
        assert _rows(builder.build(_gateway(proxy), registry))[0]["rssi_dbm"] is None

    def test_a_real_reading_passes_through(self) -> None:
        builder = MeshNodeSnapshotBuilder()
        registry = _Registry(feature_data={"aa": {NODE_SET: {"meshRssi": -74}}})
        proxy = _proxy("aa")
        builder.build(_gateway(proxy), registry)

        proxy.poll_count = 1
        assert _rows(builder.build(_gateway(proxy), registry))[0]["rssi_dbm"] == -74

    def test_a_node_without_the_node_set_reports_none(self) -> None:
        builder = MeshNodeSnapshotBuilder()
        registry = _Registry(feature_data={"aa": {}})
        proxy = _proxy("aa")
        builder.build(_gateway(proxy), registry)

        proxy.poll_count = 1
        assert _rows(builder.build(_gateway(proxy), registry))[0]["rssi_dbm"] is None


class TestLatency:
    def test_it_weights_windows_by_the_polls_behind_them(self) -> None:
        """A window holding two polls must not count as much as one holding
        forty; that is how a single slow retry becomes a fake latency spike."""
        builder = MeshNodeSnapshotBuilder()
        proxy = _proxy("aa")
        uri = proxy.uri
        builder.build(_gateway(proxy))

        proxy.poll_count = 1
        monitor = _Monitor(
            _window(uri, requests=40, p50=100.0, p95=200.0),
            _window(uri, requests=10, p50=600.0, p95=700.0),
        )
        row = _rows(builder.build(_gateway(proxy), None, monitor))[0]

        # (100*40 + 600*10) / 50 == 200.0, not the 350.0 a flat mean would give
        assert row["latency_p50_ms"] == 200.0
        assert row["latency_p95_ms"] == 300.0

    def test_a_node_absent_from_every_window_has_no_latency(self) -> None:
        builder = MeshNodeSnapshotBuilder()
        proxy = _proxy("aa")
        builder.build(_gateway(proxy))

        proxy.poll_count = 1
        monitor = _Monitor(_window("coap://[somebody-else]", requests=5, p50=50.0, p95=60.0))
        row = _rows(builder.build(_gateway(proxy), None, monitor))[0]

        assert row["latency_p50_ms"] is None
        assert row["latency_p95_ms"] is None

    def test_no_monitor_wired_is_not_an_error(self) -> None:
        builder = MeshNodeSnapshotBuilder()
        proxy = _proxy("aa")
        builder.build(_gateway(proxy))

        proxy.poll_count = 1
        assert _rows(builder.build(_gateway(proxy)))[0]["latency_p50_ms"] is None


class TestTheWindowItself:
    def test_it_states_the_span_it_measured(self) -> None:
        builder = MeshNodeSnapshotBuilder()
        proxy = _proxy("aa")
        builder.build(_gateway(proxy))

        proxy.poll_count = 1
        snapshot = builder.build(_gateway(proxy))

        assert snapshot is not None
        # Real clock, back-to-back calls: a real, tiny, non-null measurement.
        assert snapshot["window_seconds"] is not None
        assert snapshot["window_seconds"] >= 0


class TestNothingToReport:
    def test_no_gateway_yet_emits_nothing(self) -> None:
        assert MeshNodeSnapshotBuilder().build(None) is None

    def test_an_empty_fleet_emits_nothing(self) -> None:
        """Unlike the fleet rollup, there is no per-node row to report."""
        assert MeshNodeSnapshotBuilder().build(_gateway()) is None

    def test_a_broken_gateway_emits_nothing_rather_than_raising(self) -> None:
        """Telemetry must never take the server down; the tick is skipped."""

        class Exploding:
            @property
            def registered_nodes(self) -> dict:
                raise RuntimeError("registry is mid-swap")

        assert MeshNodeSnapshotBuilder().build(Exploding()) is None
