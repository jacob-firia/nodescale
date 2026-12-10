# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The mesh telemetry's counting: what the ``mesh_stats`` and ``mesh_node`` envelopes report.

``build_mesh_snapshot`` counts the gateway's and each mesh's nodes;
``MeshNodeSnapshotBuilder`` closes one per-node window of poll deltas;
``build_mesh_rollups`` turns that window into the rows the local trend
charts keep. The emitters (``telemetry_emitters.py``) publish them on
their cadence; this module only counts, so each count is tested on its own.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from src.mesh.features_desc import NODE_SET


def build_mesh_snapshot(gateway: Any) -> dict[str, Any] | None:
    """Node counts for the 60-second ``telemetry.mesh_stats`` envelope: the gateway's, and each mesh's.

    Returns None when there is nothing to report — no gateway yet, or the
    rollup raised — because the emitter treats None as "skip this tick"
    rather than publishing a half-formed snapshot.

    A node is online by the mesh's own verdict, ``node.status``, the way
    ``MeshService.mesh_reports`` counts it. The stall count is each mesh's
    own, in ``meshes``: no figure is read across meshes.
    """
    try:
        from src.mesh.feature_data import ConnectionStatus

        if gateway is None:
            return None
        registered = getattr(gateway, "registered_nodes", {})
        online = sum(1 for n in registered.values() if n.status == ConnectionStatus.ONLINE)
        return {
            "nodes_total": len(registered),
            "nodes_online": online,
            "context_reset_count": getattr(gateway, "context_reset_count", 0),
            "meshes": [
                {
                    "mesh": report.mesh,
                    "nodes_total": report.registered,
                    "nodes_online": report.online,
                    "consecutive_all_timeout_cycles": report.stall_cycles,
                }
                for report in (gateway.mesh_report(mesh_id, None) for mesh_id in gateway.sweeps)
            ],
        }
    except Exception:  # noqa: BLE001
        return None


def _weighted_latency(windows: list[Any], uri: str) -> tuple[float | None, float | None]:
    """Poll-count-weighted p50/p95 for one node across completed stats windows.

    Averaging percentiles is not the same as computing one: the raw latency
    samples are cleared on every window flush, so by the time a ten-minute
    consumer asks, all that survives is each minute's own p50 and p95. This
    weights those by the polls behind them, which keeps a window holding two
    polls from counting the same as one holding forty.

    Returns (None, None) when no window in range polled this node — the node
    was suppressed, expected-down, or simply not reached — because a zero
    would read as a suspiciously fast link.
    """
    weighted_p50 = weighted_p95 = 0.0
    total = 0
    for window in windows:
        stats = window.nodes.get(uri)
        if not stats:
            continue
        latency = stats.get("poll_latency_ms")
        requests = stats.get("requests") or 0
        if not latency or requests <= 0:
            continue
        weighted_p50 += latency.get("p50", 0.0) * requests
        weighted_p95 += latency.get("p95", 0.0) * requests
        total += requests
    if total == 0:
        return None, None
    return round(weighted_p50 / total, 1), round(weighted_p95 / total, 1)


class MeshNodeSnapshotBuilder:
    """Builds one closed per-node window for the ``mesh_node`` channel.

    Stateful by necessity: every number it reports is a *delta*, so it holds
    the previous tick's counters and the timestamp that bounds the window. A
    node that was perfect for a month and dead for the last ten minutes has to
    read as dead here, which lifetime counters cannot express.

    Instantiable on its own, so the delta and reset paths, where a counting
    bug would hide, are tested in isolation.
    """

    def __init__(self) -> None:
        # mac -> (poll_count, response_count) as of the previous emit.
        self._counters: dict[str, tuple[int, int]] = {}
        # Upper bound of the last window; None until the first tick closes one.
        self._window_end: datetime | None = None

    def build(
        self,
        gateway: Any,
        node_registry: Any = None,
        performance_monitor: Any = None,
    ) -> dict[str, Any] | None:
        """One snapshot, or None to skip this tick.

        Skips on the first tick after a start: with no previous counters there
        is no window, and emitting lifetime totals would draw a ten-minute
        spike the size of however long the gateway had been up.
        """
        try:
            from src.core.devices.entities.node_entity import normalize_rssi
            from src.core.shared.clock import epoch

            if gateway is None:
                return None
            registered = getattr(gateway, "registered_nodes", {})
            if not registered:
                return None

            now = datetime.now(UTC)
            windows = performance_monitor.windows_since(self._window_end) if performance_monitor is not None else []
            span = (now - self._window_end).total_seconds() if self._window_end else None
            clock_now = epoch()

            rows: list[dict[str, Any]] = []
            for proxy in registered.values():
                mac = proxy.mac
                previous = self._counters.get(mac)
                self._counters[mac] = (proxy.poll_count, proxy.response_count)
                if previous is None:
                    continue  # first sighting of this node — no window to close yet

                polls = proxy.poll_count - previous[0]
                responses = proxy.response_count - previous[1]
                if polls < 0 or responses < 0:
                    # An operator ran "reset mesh stats" mid-window
                    # (MeshService.reset_node_stats zeroes both counters).
                    # Skipping the row is honest; a negative delta is not, and
                    # clamping to zero would invent a total outage.
                    continue

                p50, p95 = _weighted_latency(windows, proxy.uri)
                last_response = proxy.last_response_time
                node_props = None
                if node_registry is not None:
                    node = node_registry.get(mac) if hasattr(node_registry, "get") else None
                    node_props = node.get_feature_data(NODE_SET) if node is not None else None

                rows.append(
                    {
                        "node_id": (node_registry.node_for_mac(mac) if node_registry is not None else None)
                        or mac,
                        # Carried alongside the node id so a cross-check with
                        # a tool that speaks MACs needs no lookup.
                        "mac": mac,
                        "mesh": proxy.mesh_id,
                        "status": proxy.status.value,
                        "polls": polls,
                        "responses": responses,
                        # From the deltas, never the lifetime counters.
                        "success_pct": round(responses / polls * 100, 1) if polls > 0 else None,
                        "last_response_age_s": (round(clock_now - last_response, 1) if last_response else None),
                        "rssi_dbm": normalize_rssi((node_props or {}).get("meshRssi")),
                        "latency_p50_ms": p50,
                        "latency_p95_ms": p95,
                    }
                )

            self._window_end = now
        except Exception:  # noqa: BLE001
            return None
        else:
            # `is not None`, not a truth test: a tick that lands back-to-back with
            # the previous one has a span of 0.0, which is a real measurement.
            return {"window_seconds": round(span, 1) if span is not None else None, "nodes": rows} if rows else None


def build_mesh_rollups(snapshot: dict[str, Any] | None, rssi: dict[str, tuple[int, int, int]]) -> list[Any]:
    """Turn one emitted window into the rows that outlive a restart.

    Takes the *same* snapshot the cloud emitter publishes, so the local trend
    charts and the cloud channel cannot disagree about the same ten minutes.
    A second independent aggregator would produce numbers that are
    almost equal and never reconcilable, which is the worst kind to debug in
    the field.

    ``rssi`` is the accumulator's drained ``{id: (avg, worst, samples)}``. A node
    with no samples still gets a row — its poll counts are the point, and the
    RSSI columns are honestly null rather than absent.
    """
    from src.core.observability.mesh_rollup import MeshRollup

    if not snapshot:
        return []
    nodes = snapshot.get("nodes") or []
    span = snapshot.get("window_seconds")
    end = datetime.now(UTC)
    # Reconstruct the start from the span the builder measured rather than
    # assuming the nominal interval: a tick delayed by a slow poll cycle
    # covers more than ten minutes, and the stored bounds have to say so or
    # the gap detection downstream reads the overrun as missing data.
    start = end - timedelta(seconds=span) if span is not None else end

    rollups: list[Any] = []
    for node in nodes:
        node_id = node.get("node_id")
        if not node_id:
            continue
        avg, worst, samples = rssi.get(node_id, (None, None, 0))
        rollups.append(
            MeshRollup(
                node_id=node_id,
                mesh=node["mesh"],
                bucket_start=start,
                bucket_end=end,
                polls=node.get("polls", 0),
                responses=node.get("responses", 0),
                success_pct=node.get("success_pct"),
                rssi_avg_pct=avg,
                rssi_worst_pct=worst,
                rssi_samples=samples,
                latency_p50_ms=node.get("latency_p50_ms"),
                latency_p95_ms=node.get("latency_p95_ms"),
            )
        )
    return rollups
