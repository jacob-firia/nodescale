# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Tests for mesh depth computation used by topology-aware rollout ordering."""

from src.core.firmware.rules.mesh_depth import (
    compute_node_depths,
    extract_ip_from_uri,
)
from src.mesh.border_router.contract import TopologyEntry


class TestExtractIpFromUri:
    def test_standard_coap_uri(self):
        assert extract_ip_from_uri("coap://[fd12:3456::1]:5683") == "fd12:3456::1"

    def test_none(self):
        assert extract_ip_from_uri(None) is None

    def test_empty(self):
        assert extract_ip_from_uri("") is None

    def test_malformed(self):
        assert extract_ip_from_uri("http://example.com") is None


class TestComputeNodeDepths:
    def test_empty_topology(self):
        assert compute_node_depths([], {"wp1": "fd12::1"}) == {}

    def test_empty_node_map(self):
        entries = [TopologyEntry("fd12::1", False, [])]
        assert compute_node_depths(entries, {}) == {}

    def test_star_topology_all_depth_zero(self):
        """All nodes are direct children of the BR (empty parent list)."""
        entries = [
            TopologyEntry("fd12::1", False, []),
            TopologyEntry("fd12::2", False, []),
            TopologyEntry("fd12::3", False, []),
        ]
        wp_map = {"wp1": "fd12::1", "wp2": "fd12::2", "wp3": "fd12::3"}
        depths = compute_node_depths(entries, wp_map)
        assert depths == {"wp1": 0, "wp2": 0, "wp3": 0}

    def test_chain_topology(self):
        """A -> B -> C, where A is direct child of BR."""
        entries = [
            TopologyEntry("fd12::a", False, []),
            TopologyEntry("fd12::b", False, ["fd12::a"]),
            TopologyEntry("fd12::c", False, ["fd12::b"]),
        ]
        wp_map = {"wpA": "fd12::a", "wpB": "fd12::b", "wpC": "fd12::c"}
        depths = compute_node_depths(entries, wp_map)
        assert depths == {"wpA": 0, "wpB": 1, "wpC": 2}

    def test_mixed_depths(self):
        """Tree with multiple branches at different depths."""
        entries = [
            TopologyEntry("fd12::1", False, []),  # depth 0
            TopologyEntry("fd12::2", False, []),  # depth 0
            TopologyEntry("fd12::3", False, ["fd12::1"]),  # depth 1
            TopologyEntry("fd12::4", False, ["fd12::1"]),  # depth 1
            TopologyEntry("fd12::5", False, ["fd12::3"]),  # depth 2
        ]
        wp_map = {
            "w1": "fd12::1",
            "w2": "fd12::2",
            "w3": "fd12::3",
            "w4": "fd12::4",
            "w5": "fd12::5",
        }
        depths = compute_node_depths(entries, wp_map)
        assert depths == {"w1": 0, "w2": 0, "w3": 1, "w4": 1, "w5": 2}

    def test_node_not_in_topology(self):
        """Nodes without topology entries are omitted from result."""
        entries = [TopologyEntry("fd12::1", False, [])]
        wp_map = {"wp1": "fd12::1", "wp_missing": "fd12::99"}
        depths = compute_node_depths(entries, wp_map)
        assert depths == {"wp1": 0}
        assert "wp_missing" not in depths

    def test_ipv6_canonicalization(self):
        """Expanded and compressed IPv6 forms should match."""
        entries = [
            TopologyEntry("fd12:3456:0000:0000:0000:0000:0000:0001", False, []),
            TopologyEntry("fd12::2", False, ["fd12:3456:0000:0000:0000:0000:0000:0001"]),
        ]
        wp_map = {"wpA": "fd12:3456::1", "wpB": "fd12::2"}
        depths = compute_node_depths(entries, wp_map)
        assert depths == {"wpA": 0, "wpB": 1}

    def test_parent_is_br_address_not_in_graph(self):
        """A node whose parent IPv6 is NOT in the topology is at depth 0
        (parent is the border router itself, which doesn't appear as a node)."""
        br_ipv6 = "fd12::ffff"
        entries = [
            TopologyEntry("fd12::1", False, [br_ipv6]),
            TopologyEntry("fd12::2", False, ["fd12::1"]),
        ]
        wp_map = {"wp1": "fd12::1", "wp2": "fd12::2"}
        depths = compute_node_depths(entries, wp_map)
        assert depths == {"wp1": 0, "wp2": 1}

    def test_subset_of_topology_in_node_map(self):
        """Only nodes in the map are returned, even if topology is larger."""
        entries = [
            TopologyEntry("fd12::1", False, []),
            TopologyEntry("fd12::2", False, ["fd12::1"]),
            TopologyEntry("fd12::3", False, ["fd12::2"]),
        ]
        wp_map = {"wp3": "fd12::3"}
        depths = compute_node_depths(entries, wp_map)
        assert depths == {"wp3": 2}
