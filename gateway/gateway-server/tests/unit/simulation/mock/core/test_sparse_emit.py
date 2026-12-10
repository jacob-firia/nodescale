# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Sparse emission opt-in for DifferentialSnapshot.

Per-property emit_sparse configuration causes compute_differential to emit
the firmware's sparse wire form ``[mask, [values_at_set_bits]]`` for array
properties that are partially changed. Mirrors the firmware encoder gate at
firmware/core/data_model.c (count > 0, count < len(array),
mask != 0, mask != full_mask).
"""

from unittest.mock import Mock, patch

import pytest

from src.simulation.mock.core.base_node import DifferentialSnapshot, MockNode

pytestmark = pytest.mark.unit


def _make_node(device_id: str = "test-node") -> MockNode:
    """Construct a MockNode with mocked RPC and alarm configs."""
    mock_rpc = Mock()
    mock_rpc.register_handler = Mock()
    mock_udp = Mock()
    mock_udp.register_handler = Mock()
    with patch.object(MockNode, "_load_default_alarm_configs"):
        return MockNode(device_id, mock_rpc, mock_udp)


class TestSparseEmitOnDifferentialSnapshot:
    """DifferentialSnapshot honours per-property emit_sparse opt-in."""

    def test_default_full_array_on_partial_change(self) -> None:
        """Default behaviour: partially-changed array emitted in full."""
        snap = DifferentialSnapshot()
        snap.compute_differential({"tagctl": {"tag_rssi": [-46.0, -51.0, -55.0]}})
        diff = snap.compute_differential({"tagctl": {"tag_rssi": [-46.0, -42.0, -55.0]}})
        assert diff == {"tagctl": {"tag_rssi": [-46.0, -42.0, -55.0]}}

    def test_emit_sparse_on_one_index_change_uses_bitmask_pair(self) -> None:
        """With emit_sparse on, one-index change → [mask, [values]]."""
        snap = DifferentialSnapshot()
        snap.configure_emit_sparse("tagctl", "tag_rssi", True)
        snap.compute_differential({"tagctl": {"tag_rssi": [-46.0, -51.0, -55.0]}})
        diff = snap.compute_differential({"tagctl": {"tag_rssi": [-46.0, -42.0, -55.0]}})
        # Index 1 changed → mask = 0b010 = 2; values = [-42.0]
        assert diff == {"tagctl": {"tag_rssi": [0b010, [-42.0]]}}

    def test_emit_sparse_full_change_falls_back_to_full_array(self) -> None:
        """Mirrors firmware gate: when every index changed, emit full not sparse."""
        snap = DifferentialSnapshot()
        snap.configure_emit_sparse("tagctl", "tag_rssi", True)
        snap.compute_differential({"tagctl": {"tag_rssi": [-46.0, -51.0, -55.0]}})
        diff = snap.compute_differential({"tagctl": {"tag_rssi": [-30.0, -31.0, -32.0]}})
        # All-changed → full array (firmware emits full when mask == full_mask)
        assert diff == {"tagctl": {"tag_rssi": [-30.0, -31.0, -32.0]}}

    def test_emit_sparse_no_change_omits_property(self) -> None:
        """No change → property absent from diff entirely."""
        snap = DifferentialSnapshot()
        snap.configure_emit_sparse("tagctl", "tag_rssi", True)
        snap.compute_differential({"tagctl": {"tag_rssi": [-46.0, -51.0]}})
        diff = snap.compute_differential({"tagctl": {"tag_rssi": [-46.0, -51.0]}})
        assert "tag_rssi" not in diff.get("tagctl", {})

    def test_emit_sparse_two_indices_change(self) -> None:
        """Two indices change → mask has both bits set, values in index order."""
        snap = DifferentialSnapshot()
        snap.configure_emit_sparse("tagctl", "tag_rssi", True)
        snap.compute_differential({"tagctl": {"tag_rssi": [-46.0, -51.0, -55.0, -49.0]}})
        diff = snap.compute_differential({"tagctl": {"tag_rssi": [-46.0, -42.0, -55.0, -39.0]}})
        # Indices 1 and 3 changed → mask = 0b1010 = 10; values = [-42.0, -39.0]
        assert diff == {"tagctl": {"tag_rssi": [0b1010, [-42.0, -39.0]]}}

    def test_emit_sparse_unconfigured_property_uses_full_array(self) -> None:
        """Properties without explicit opt-in still emit full arrays."""
        snap = DifferentialSnapshot()
        snap.configure_emit_sparse("tagctl", "tag_rssi", True)
        # Set up snapshot for both props
        snap.compute_differential(
            {
                "tagctl": {"tag_rssi": [-46.0, -51.0]},
                "probe": {"samples": [22.0, 23.0]},
            }
        )
        diff = snap.compute_differential(
            {
                "tagctl": {"tag_rssi": [-46.0, -42.0]},  # partial → sparse
                "probe": {"samples": [22.0, 25.0]},  # partial → still full
            }
        )
        assert diff["tagctl"]["tag_rssi"] == [0b10, [-42.0]]
        # samples not configured: full array even on partial change
        assert diff["probe"]["samples"] == [22.0, 25.0]


class TestMockNodeConfigureEmitSparse:
    """MockNode exposes a configure_emit_sparse delegate to its DifferentialSnapshot."""

    def test_node_delegates_to_diff_snapshot(self) -> None:
        node = _make_node()
        node.configure_emit_sparse("tagctl", "tag_rssi", True)

        # The delegate writes through to MockNode._diff_snapshot.
        diff_snap = node._diff_snapshot
        diff_snap.compute_differential({"tagctl": {"tag_rssi": [-46.0, -51.0]}})
        diff = diff_snap.compute_differential({"tagctl": {"tag_rssi": [-46.0, -42.0]}})
        assert diff["tagctl"]["tag_rssi"] == [0b10, [-42.0]]

    def test_node_default_off_emits_full_array(self) -> None:
        node = _make_node()
        diff_snap = node._diff_snapshot
        diff_snap.compute_differential({"tagctl": {"tag_rssi": [-46.0, -51.0]}})
        diff = diff_snap.compute_differential({"tagctl": {"tag_rssi": [-46.0, -42.0]}})
        assert diff["tagctl"]["tag_rssi"] == [-46.0, -42.0]

    def test_node_configure_emit_sparse_off_after_on(self) -> None:
        node = _make_node()
        node.configure_emit_sparse("tagctl", "tag_rssi", True)
        node.configure_emit_sparse("tagctl", "tag_rssi", False)
        diff_snap = node._diff_snapshot
        diff_snap.compute_differential({"tagctl": {"tag_rssi": [-46.0, -51.0]}})
        diff = diff_snap.compute_differential({"tagctl": {"tag_rssi": [-46.0, -42.0]}})
        # Toggled off → full array
        assert diff["tagctl"]["tag_rssi"] == [-46.0, -42.0]
