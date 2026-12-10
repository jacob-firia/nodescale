# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The mesh map's rules: one line per link, coloured the same way on every stack.

The site map draws each node's uplink from the generic graph. A Wi-SUN link
carries only the node's own RSSI (``meshRssi``); a Thread link may carry a link
margin, an RSSI, link qualities, or only link qualities. ``link_band`` picks the
best measure present — margin, then RSSI, then link quality — and bands it
good / fair / weak, so both stacks share one legend.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest

from src.core.devices.rules.topology_rules import (
    STALE_EDGE_AFTER_S,
    build_mesh_map,
    classify_rssi,
    link_band,
)
from src.mesh.border_router.contract import Edge, MeshGraph, NodeRecord

pytestmark = pytest.mark.unit

AS_OF = datetime(2026, 9, 22, 12, 0, tzinfo=UTC)
GATEWAY = (40.0, -40.0)


class TestLinkBand:
    @pytest.mark.parametrize(
        ("margin", "band"),
        [(35.0, "good"), (20.5, "good"), (20.0, "fair"), (10.5, "fair"), (10.0, "weak"), (1.0, "weak")],
    )
    def test_margin_bands_follow_threads_link_quality_thresholds(self, margin: float, band: str) -> None:
        """LQ 3 is a margin above 20 dB, LQ 2 above 10 dB (OpenThread ``link_quality``)."""
        assert link_band(link_margin_db=margin, rssi_dbm=-99, lq_out=1, lq_in=1) == (band, "margin")

    @pytest.mark.parametrize("rssi", [-55, -70, -71, -86, -87, -110])
    def test_rssi_bands_are_the_existing_percent_curve(self, rssi: int) -> None:
        """Wi-SUN's colours must not move: RSSI still bands exactly as classify_rssi does."""
        expected = {"good": "good", "medium": "fair", "poor": "weak"}[classify_rssi(rssi)]
        assert link_band(link_margin_db=None, rssi_dbm=rssi, lq_out=3, lq_in=3) == (expected, "rssi")

    @pytest.mark.parametrize(
        ("lq_out", "lq_in", "band"),
        [(3, 3, "good"), (3, 2, "fair"), (2, None, "fair"), (None, 1, "weak"), (0, 3, "weak")],
    )
    def test_link_quality_bands_the_worse_direction(self, lq_out: int | None, lq_in: int | None, band: str) -> None:
        assert link_band(link_margin_db=None, rssi_dbm=None, lq_out=lq_out, lq_in=lq_in) == (band, "lq")

    def test_nothing_measured_is_unknown_not_weak(self) -> None:
        assert link_band(link_margin_db=None, rssi_dbm=None, lq_out=None, lq_in=None) == ("unknown", "none")

    def test_the_no_reading_sentinel_falls_through_to_link_quality(self) -> None:
        assert link_band(link_margin_db=None, rssi_dbm=-255, lq_out=2, lq_in=2) == ("fair", "lq")

    def test_an_uncalibrated_rssi_is_skipped_for_link_quality(self) -> None:
        """The percent curve is a 915 MHz calibration; a 2.4 GHz reading is shown, not banded on it.

        OpenThread's link quality is its own quantisation of link margin, so it
        is the margin fallback when the edge carries no margin itself.
        """
        assert link_band(link_margin_db=None, rssi_dbm=-88, lq_out=3, lq_in=3, rssi_calibrated=False) == (
            "good",
            "lq",
        )

    def test_an_uncalibrated_rssi_alone_is_unknown(self) -> None:
        assert link_band(link_margin_db=None, rssi_dbm=-60, lq_out=None, lq_in=None, rssi_calibrated=False) == (
            "unknown",
            "none",
        )


def _record(node_id: str, device_id: str, ip: str | None, lat: float | None, lng: float | None, mesh_rssi=None):
    return SimpleNamespace(
        node_id=node_id, device_id=device_id, ip_address=ip, lat=lat, lng=lng, mesh_rssi=mesh_rssi
    )


def _edge(src: str, dst: str, kind: str = "route", *, age_s: int = 0, preference: int = 0, **readings) -> Edge:
    return Edge(
        src=src,
        dst=dst,
        kind=kind,  # type: ignore[arg-type]
        observed_at=AS_OF - timedelta(seconds=age_s),
        preference=preference,
        **readings,
    )


def _thread_graph() -> MeshGraph:
    return MeshGraph(
        nodes=(
            NodeRecord(key="gw", role="border_router", addresses=("fd00::1",)),
            NodeRecord(key="18b4300000000002", role="router", addresses=("fd00::2",), eui64="18b4300000000002"),
            NodeRecord(key="18b4300000000003", role="leaf", addresses=("fd00::3",), eui64="18b4300000000003"),
            NodeRecord(key="ghost", role="unknown"),
        ),
        edges=(
            _edge("18b4300000000002", "gw", lq_out=3, lq_in=3, rssi_dbm=-60.0, source="border_router"),
            _edge("18b4300000000003", "18b4300000000002", "parent", age_s=900, lq_out=2, source="sweep"),
            _edge("18b4300000000003", "gw", "neighbor", lq_out=1, lq_in=1, source="sweep"),
        ),
        as_of=AS_OF,
        complete=False,
        border_router_key="gw",
        unreachable=("ghost",),
    )


class TestBuildMeshMap:
    def test_graph_nodes_join_node_records_by_address_and_the_border_router_sits_on_the_gateway(self) -> None:
        records = [_record("N-2", "aa:02", "fd00::2", 40.1, -40.1), _record("N-3", "aa:03", "fd00:0::3", 40.2, -40.2)]
        nodes, _ = build_mesh_map(_thread_graph(), records, GATEWAY, technology="thread")
        by_key = {n["key"]: n for n in nodes}
        assert (by_key["gw"]["lat"], by_key["gw"]["lng"], by_key["gw"]["node_id"]) == (40.0, -40.0, None)
        assert (by_key["18b4300000000002"]["node_id"], by_key["18b4300000000002"]["lat"]) == ("N-2", 40.1)
        assert by_key["18b4300000000003"]["node_id"] == "N-3"
        assert (by_key["ghost"]["node_id"], by_key["ghost"]["lat"]) == (None, None)

    def test_a_graph_node_keyed_by_eui64_joins_a_record_by_device_id(self) -> None:
        records = [_record("N-2", "18:B4:30:00:00:00:00:02", None, 40.1, -40.1)]
        nodes, _ = build_mesh_map(_thread_graph(), records, GATEWAY, technology="thread")
        assert {n["key"]: n["node_id"] for n in nodes}["18b4300000000002"] == "N-2"

    def test_a_wp2_on_thread_joins_by_its_link_mac_not_its_device_id(self) -> None:
        """On Thread the mesh knows a node by its coprocessor's EUI-64; its device id is its main SoC's."""
        record = _record("N-2", "00:00:5E:EF:10:00:00:0B", None, 40.1, -40.1)
        record.link_mac = "18:B4:30:00:00:00:00:02"
        nodes, _ = build_mesh_map(_thread_graph(), [record], GATEWAY, technology="thread")
        assert {n["key"]: n["node_id"] for n in nodes}["18b4300000000002"] == "N-2"

    def test_the_mock_joins_by_mac_as_the_legacy_links_do(self) -> None:
        graph = MeshGraph(
            nodes=(
                NodeRecord(key="mock-border-router", role="border_router"),
                NodeRecord(key="tst_node-1", role="router", addresses=("tst_node-1",)),
            ),
            edges=(_edge("tst_node-1", "mock-border-router", "parent"),),
            as_of=AS_OF,
            complete=True,
            border_router_key="mock-border-router",
        )
        nodes, _ = build_mesh_map(graph, [_record("N-1", "tst_node-1", None, 40.1, -40.1)], GATEWAY, technology="wisun")
        assert {n["key"]: n["node_id"] for n in nodes}["tst_node-1"] == "N-1"

    def test_every_edge_is_served_with_its_band_age_and_whether_it_is_an_uplink(self) -> None:
        _, edges = build_mesh_map(_thread_graph(), [], GATEWAY, technology="thread")
        by_kind = {(e["src"], e["kind"]): e for e in edges}
        router = by_kind[("18b4300000000002", "route")]
        # -60 dBm is shown but not banded: Thread's colour is margin-based (LQ 3/3).
        assert (router["uplink"], router["quality"], router["quality_basis"]) == (True, "good", "lq")
        assert router["rssi_dbm"] == -60.0
        assert (router["age_s"], router["stale"], router["source"]) == (0, False, "border_router")
        child = by_kind[("18b4300000000003", "parent")]
        assert (child["quality"], child["quality_basis"], child["age_s"], child["stale"]) == ("fair", "lq", 900, True)
        spare = by_kind[("18b4300000000003", "neighbor")]
        assert (spare["uplink"], spare["quality"]) == (False, "weak")

    def test_staleness_starts_after_two_sweep_intervals(self) -> None:
        graph = _thread_graph()
        edges = (
            _edge("18b4300000000002", "gw", age_s=STALE_EDGE_AFTER_S),
            _edge("18b4300000000003", "18b4300000000002", "parent", age_s=STALE_EDGE_AFTER_S + 1),
        )
        _, served = build_mesh_map(MeshGraph(graph.nodes, edges, AS_OF, True, "gw"), [], GATEWAY, technology="thread")
        assert [e["stale"] for e in served] == [False, True]

    def test_a_backup_parent_is_not_an_uplink(self) -> None:
        graph = _thread_graph()
        edges = (
            _edge("18b4300000000003", "18b4300000000002", "parent", preference=0),
            _edge("18b4300000000003", "gw", "parent", preference=1),
        )
        _, served = build_mesh_map(MeshGraph(graph.nodes, edges, AS_OF, True, "gw"), [], GATEWAY, technology="thread")
        assert [e["uplink"] for e in served] == [True, False]

    def test_the_nodes_own_signal_colours_its_uplink(self) -> None:
        """Wi-SUN's routing graph has no readings; the node's meshRssi is the colour, as it always was.

        It wins over what the border router measured, because it is the node's
        own reading of its own uplink — and it rides the regular poll, so it is
        the freshest reading there is.
        """
        nodes = [_record("N-2", "aa:02", "fd00::2", 40.1, -40.1, mesh_rssi=-88)]
        _, edges = build_mesh_map(_thread_graph(), nodes, GATEWAY, technology="wisun")
        router = next(e for e in edges if e["src"] == "18b4300000000002")
        assert router["rssi_dbm"] == -88
        assert (router["quality"], router["quality_basis"]) == ("weak", "rssi")

    def test_a_thread_uplink_shows_the_nodes_signal_but_bands_by_link_quality(self) -> None:
        """On Thread the node's meshRssi is still the reading shown, but the colour is margin-based."""
        nodes = [_record("N-2", "aa:02", "fd00::2", 40.1, -40.1, mesh_rssi=-88)]
        _, edges = build_mesh_map(_thread_graph(), nodes, GATEWAY, technology="thread")
        router = next(e for e in edges if e["src"] == "18b4300000000002")
        assert router["rssi_dbm"] == -88
        assert (router["quality"], router["quality_basis"]) == ("good", "lq")

    def test_a_thread_nodes_signal_is_how_it_hears_its_uplink(self) -> None:
        """A Thread meshRssi is the node's upRssi, so it is the uplink's inbound side."""
        nodes = [_record("N-2", "aa:02", "fd00::2", 40.1, -40.1, mesh_rssi=-88)]
        graph = _thread_graph()
        first = replace(graph.edges[0], rssi_out_dbm=-60.0)
        graph = replace(graph, edges=(first, *graph.edges[1:]))
        _, edges = build_mesh_map(graph, nodes, GATEWAY, technology="thread")
        router = next(e for e in edges if e["src"] == "18b4300000000002")
        assert (router["rssi_out_dbm"], router["rssi_in_dbm"]) == (-60.0, -88)

    def test_a_wisun_nodes_signal_is_no_one_direction(self) -> None:
        """A Wi-SUN meshRssi averages both directions: it is the link's reading, not either end's."""
        nodes = [_record("N-2", "aa:02", "fd00::2", 40.1, -40.1, mesh_rssi=-88)]
        _, edges = build_mesh_map(_thread_graph(), nodes, GATEWAY, technology="wisun")
        router = next(e for e in edges if e["src"] == "18b4300000000002")
        assert (router["rssi_out_dbm"], router["rssi_in_dbm"]) == (None, None)

    def test_a_node_that_never_measured_leaves_the_border_routers_reading(self) -> None:
        """The -255 sentinel is an absence, not a reading: it must not overwrite a real one."""
        nodes = [_record("N-2", "aa:02", "fd00::2", 40.1, -40.1, mesh_rssi=-255)]
        _, edges = build_mesh_map(_thread_graph(), nodes, GATEWAY, technology="wisun")
        router = next(e for e in edges if e["src"] == "18b4300000000002")
        assert router["rssi_dbm"] == -60.0
        assert (router["quality"], router["quality_basis"]) == ("good", "rssi")

    def test_a_never_measured_wisun_uplink_serves_no_rssi(self) -> None:
        """With nothing else to go on, the sentinel is served as null, never as -255 dBm."""
        nodes = [_record("N-3", "aa:03", "fd00::3", 40.2, -40.2, mesh_rssi=-255)]
        graph = MeshGraph(
            nodes=(
                NodeRecord(key="gw", role="border_router"),
                NodeRecord(key="fd00::3", role="leaf", addresses=("fd00::3",)),
            ),
            edges=(_edge("fd00::3", "gw", "parent"),),
            as_of=AS_OF,
            complete=True,
            border_router_key="gw",
        )
        _, edges = build_mesh_map(graph, nodes, GATEWAY, technology="wisun")
        assert edges[0]["rssi_dbm"] is None
        assert (edges[0]["quality"], edges[0]["quality_basis"]) == ("unknown", "none")

    def test_the_nodes_signal_does_not_colour_a_link_that_is_not_its_uplink(self) -> None:
        nodes = [_record("N-3", "aa:03", "fd00::3", 40.2, -40.2, mesh_rssi=-50)]
        _, edges = build_mesh_map(_thread_graph(), nodes, GATEWAY, technology="thread")
        spare = next(e for e in edges if e["kind"] == "neighbor")
        assert spare["rssi_dbm"] is None
