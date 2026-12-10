# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for topology rules — RSSI classification and link building."""

from dataclasses import dataclass, field
from typing import Any, Optional

import pytest

from src.core.devices.rules.topology_rules import (
    _canonicalize_ipv6,
    build_topology_links,
    classify_rssi,
)

pytestmark = pytest.mark.unit


# ── classify_rssi ──────────────────────────────────────────────────────


class TestClassifyRssi:
    """Bands are 60/35 on the percent curve, not raw-dBm breaks.

    The boundary table and the reasoning live in
    ``tests/unit/core/devices/test_signal_bands.py``, alongside the
    frontend-parity assertions. These are the local sanity cases.
    """

    def test_good_signal(self) -> None:
        assert classify_rssi(-55) == "good"

    def test_good_boundary(self) -> None:
        assert classify_rssi(-70) == "good"

    def test_medium_at_boundary(self) -> None:
        assert classify_rssi(-71) == "medium"

    def test_medium_signal(self) -> None:
        assert classify_rssi(-80) == "medium"

    def test_medium_lower_boundary(self) -> None:
        assert classify_rssi(-86) == "medium"

    def test_poor_signal(self) -> None:
        assert classify_rssi(-90) == "poor"

    def test_poor_just_below_boundary(self) -> None:
        assert classify_rssi(-87) == "poor"

    def test_unknown_for_none(self) -> None:
        assert classify_rssi(None) == "unknown"

    def test_unknown_for_the_no_reading_sentinel(self) -> None:
        assert classify_rssi(-255) == "unknown"

    def test_very_strong_signal(self) -> None:
        assert classify_rssi(-30) == "good"

    def test_very_weak_signal(self) -> None:
        assert classify_rssi(-110) == "poor"


# ── build_topology_links ──────────────────────────────────────────────


@dataclass
class _FakeTopologyEntry:
    node_ipv6: str
    is_leaf: bool = False
    parent_ipv6_addrs: list[Any] = field(default_factory=list[Any])


@dataclass
class _FakeNode:
    node_id: str
    device_id: str
    lat: Optional[float]
    lng: Optional[float]
    ip_address: str
    mesh_rssi: Optional[int] = None


class TestBuildTopologyLinks:
    def _make_nodes(self) -> Any:
        return [
            _FakeNode(
                node_id="node-001",
                device_id="AA:BB:CC:DD:EE:01",
                lat=33.0,
                lng=-117.0,
                ip_address="fd00::1",
                mesh_rssi=-60,
            ),
            _FakeNode(
                node_id="node-002",
                device_id="AA:BB:CC:DD:EE:02",
                lat=33.1,
                lng=-117.1,
                ip_address="fd00::2",
                mesh_rssi=-75,
            ),
            _FakeNode(
                node_id="node-003",
                device_id="AA:BB:CC:DD:EE:03",
                lat=33.2,
                lng=-117.2,
                ip_address="fd00::3",
                mesh_rssi=-90,
            ),
        ]

    def test_star_topology_joins_correctly(self) -> None:
        entries = [
            _FakeTopologyEntry(node_ipv6="fd00::1"),
            _FakeTopologyEntry(node_ipv6="fd00::2"),
            _FakeTopologyEntry(node_ipv6="fd00::3"),
        ]
        nodes = self._make_nodes()
        gateway = (33.5, -117.5)

        links = build_topology_links(entries, nodes, gateway)
        assert len(links) == 3

        # All parents are gateway (empty parent_ipv6_addrs)
        for link in links:
            assert link["parent_id"] is None
            assert link["parent_lat"] == 33.5
            assert link["parent_lng"] == -117.5

    def test_node_rssi_quality_assigned(self) -> None:
        entries = [
            _FakeTopologyEntry(node_ipv6="fd00::1"),
            _FakeTopologyEntry(node_ipv6="fd00::2"),
            _FakeTopologyEntry(node_ipv6="fd00::3"),
        ]
        nodes = self._make_nodes()

        links = build_topology_links(entries, nodes, (0, 0))

        qualities = {link["node_id"]: link["rssi_quality"] for link in links}
        assert qualities["node-001"] == "good"
        assert qualities["node-002"] == "medium"
        assert qualities["node-003"] == "poor"

    def test_chain_topology(self) -> None:
        """Node 2 has Node 1 as parent (not gateway)."""
        entries = [
            _FakeTopologyEntry(node_ipv6="fd00::1"),
            _FakeTopologyEntry(node_ipv6="fd00::2", parent_ipv6_addrs=["fd00::1"]),
        ]
        nodes = self._make_nodes()[:2]
        gateway = (33.5, -117.5)

        links = build_topology_links(entries, nodes, gateway)
        assert len(links) == 2

        # node-001 → gateway
        wp1_link = next(lnk for lnk in links if lnk["node_id"] == "node-001")
        assert wp1_link["parent_id"] is None

        # node-002 → node-001
        wp2_link = next(lnk for lnk in links if lnk["node_id"] == "node-002")
        assert wp2_link["parent_id"] == "node-001"
        assert wp2_link["parent_mac"] == "AA:BB:CC:DD:EE:01"
        assert wp2_link["parent_lat"] == 33.0

    def test_unknown_node_ipv6_skipped(self) -> None:
        entries = [_FakeTopologyEntry(node_ipv6="fd00::999")]
        nodes = self._make_nodes()

        links = build_topology_links(entries, nodes, (0, 0))
        assert links == []

    def test_unknown_parent_falls_back_to_gateway(self) -> None:
        """When sole parent is the border router (not a node), treat as gateway."""
        entries = [
            _FakeTopologyEntry(node_ipv6="fd00::1", parent_ipv6_addrs=["fd00::999"]),
        ]
        nodes = self._make_nodes()

        links = build_topology_links(entries, nodes, (33.5, -117.5))
        assert len(links) == 1
        assert links[0]["parent_id"] is None
        assert links[0]["parent_lat"] == 33.5
        assert links[0]["parent_lng"] == -117.5

    def test_border_router_first_known_node_second(self) -> None:
        """When preferred parent is border router (not a node), node
        connects to gateway — backup node parent is NOT used."""
        entries = [
            _FakeTopologyEntry(
                node_ipv6="fd00::2",
                parent_ipv6_addrs=["fd00::999", "fd00::1"],
            ),
        ]
        nodes = self._make_nodes()[:2]

        links = build_topology_links(entries, nodes, (33.5, -117.5))
        assert len(links) == 1
        # First parent is the border router (unknown) → gateway connection
        assert links[0]["parent_id"] is None
        assert links[0]["parent_lat"] == 33.5

    def test_all_parents_unknown_falls_back_to_gateway(self) -> None:
        """When preferred parent is unknown, node connects to gateway."""
        entries = [
            _FakeTopologyEntry(
                node_ipv6="fd00::1",
                parent_ipv6_addrs=["fd00::998", "fd00::999"],
            ),
        ]
        nodes = self._make_nodes()

        links = build_topology_links(entries, nodes, (40.0, -105.0))
        assert len(links) == 1
        assert links[0]["parent_id"] is None
        assert links[0]["parent_lat"] == 40.0

    def test_node_preferred_parent_used(self) -> None:
        """When preferred parent IS a known node, use it (multi-hop mesh)."""
        entries = [
            _FakeTopologyEntry(
                node_ipv6="fd00::2",
                parent_ipv6_addrs=["fd00::1", "fd00::999"],
            ),
        ]
        nodes = self._make_nodes()[:2]

        links = build_topology_links(entries, nodes, (33.5, -117.5))
        assert len(links) == 1
        assert links[0]["parent_id"] == "node-001"
        assert links[0]["parent_mac"] == "AA:BB:CC:DD:EE:01"

    def test_gateway_position_resolved(self) -> None:
        entries = [_FakeTopologyEntry(node_ipv6="fd00::1")]
        nodes = self._make_nodes()[:1]

        links = build_topology_links(entries, nodes, (40.0, -105.0))
        assert links[0]["parent_lat"] == 40.0
        assert links[0]["parent_lng"] == -105.0

    def test_empty_entries_returns_empty(self) -> None:
        links = build_topology_links([], self._make_nodes(), (0, 0))
        assert links == []

    def test_empty_nodes_returns_empty(self) -> None:
        entries = [_FakeTopologyEntry(node_ipv6="fd00::1")]
        links = build_topology_links(entries, [], (0, 0))
        assert links == []

    def test_non_canonical_node_ipv6_matches(self) -> None:
        """Node stores expanded IPv6 from socket; topology has canonical form."""
        wp = _FakeNode(
            node_id="node-001",
            device_id="AA:BB:CC:DD:EE:01",
            lat=33.0,
            lng=-117.0,
            ip_address="fd00:0000:0000:0000:0000:0000:0000:0001",
            mesh_rssi=-60,
        )
        entries = [_FakeTopologyEntry(node_ipv6="fd00::1")]

        links = build_topology_links(entries, [wp], (33.5, -117.5))
        assert len(links) == 1
        assert links[0]["node_id"] == "node-001"

    def test_non_canonical_topology_ipv6_matches(self) -> None:
        """Topology entry has expanded IPv6; node has canonical form."""
        wp = _FakeNode(
            node_id="node-001",
            device_id="AA:BB:CC:DD:EE:01",
            lat=33.0,
            lng=-117.0,
            ip_address="fd00::1",
            mesh_rssi=-60,
        )
        entries = [_FakeTopologyEntry(node_ipv6="fd00:0000:0000:0000:0000:0000:0000:0001")]

        links = build_topology_links(entries, [wp], (33.5, -117.5))
        assert len(links) == 1
        assert links[0]["node_id"] == "node-001"

    def test_non_canonical_parent_ipv6_matches(self) -> None:
        """Parent IPv6 in expanded form still resolves to known node."""
        nodes = self._make_nodes()[:2]
        entries = [
            _FakeTopologyEntry(
                node_ipv6="fd00::2",
                parent_ipv6_addrs=["fd00:0000:0000:0000:0000:0000:0000:0001"],
            ),
        ]

        links = build_topology_links(entries, nodes, (33.5, -117.5))
        assert len(links) == 1
        assert links[0]["parent_id"] == "node-001"

    def test_mac_address_lookup_still_works(self) -> None:
        """Mock mode uses MACs as node_ipv6 — canonicalization must not break this."""
        wp = _FakeNode(
            node_id="node-001",
            device_id="AA:BB:CC:DD:EE:01",
            lat=33.0,
            lng=-117.0,
            ip_address="fd00::1",
            mesh_rssi=-60,
        )
        entries = [_FakeTopologyEntry(node_ipv6="AA:BB:CC:DD:EE:01")]

        links = build_topology_links(entries, [wp], (33.5, -117.5))
        assert len(links) == 1
        assert links[0]["node_id"] == "node-001"


# ── _canonicalize_ipv6 ───────────────────────────────────────────────


class TestCanonicalizeIpv6:
    def test_already_canonical(self) -> None:
        assert _canonicalize_ipv6("fd00::1") == "fd00::1"

    def test_expanded_to_compressed(self) -> None:
        assert _canonicalize_ipv6("fd00:0000:0000:0000:0000:0000:0000:0001") == "fd00::1"

    def test_partial_expansion(self) -> None:
        assert _canonicalize_ipv6("fd00:0000:0000:0000:0211:7b30:0400:1a2b") == "fd00::211:7b30:400:1a2b"

    def test_mac_address_passthrough(self) -> None:
        assert _canonicalize_ipv6("AA:BB:CC:DD:EE:01") == "AA:BB:CC:DD:EE:01"

    def test_empty_string_passthrough(self) -> None:
        assert _canonicalize_ipv6("") == ""
