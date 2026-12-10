# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for differential snapshot updates matching firmware data_model.c.

Tests verify that DifferentialSnapshot implements the same change detection
as the C firmware: snapshot-based diffs with per-property deadband thresholds.
"""

import math
import sys
from pathlib import Path
from unittest.mock import Mock, patch

import pytest

# Add gateway-server root to path so mesh package is importable
_project_root = str(Path(__file__).parent.parent.parent.parent)
if _project_root not in sys.path:
    sys.path.insert(0, _project_root)

from src.mesh.features_desc import NODE_SET
from src.simulation.mock.core.base_node import (  # noqa: E402
    DifferentialSnapshot,
    MockNode,
    _float_changed,
)


def _make_node(device_id: str = "test-node") -> MockNode:
    """Create a MockNode with mocked RPC and alarm configs."""
    mock_rpc = Mock()
    mock_rpc.register_handler = Mock()
    mock_udp = Mock()
    mock_udp.register_handler = Mock()
    with patch.object(MockNode, "_load_default_alarm_configs"):
        return MockNode(device_id, mock_rpc, mock_udp)


@pytest.mark.unit
class TestFirstPollFullState:
    """First poll returns all properties (snapshot not valid)."""

    def test_first_poll_returns_full_data(self) -> None:
        snap = DifferentialSnapshot()
        full = {NODE_SET: {"uptime": 100, "fwMainCur": 0.2, "ledA1": True}}
        result = snap.compute_differential(full)
        assert result == full

    def test_first_poll_after_invalidate_returns_full(self) -> None:
        snap = DifferentialSnapshot()
        full = {NODE_SET: {"uptime": 100}}
        snap.compute_differential(full)  # First call stores snapshot
        snap.invalidate()
        result = snap.compute_differential(full)
        assert result == full


@pytest.mark.unit
class TestSecondPollNoChanges:
    """Second poll with no changes returns empty dict (or only changed props)."""

    def test_identical_data_returns_empty(self) -> None:
        snap = DifferentialSnapshot()
        full = {NODE_SET: {"ledA1": True, "fwMainCur": 0.2}}
        snap.compute_differential(full)  # First poll
        result = snap.compute_differential(full)  # Second poll, no changes
        assert result == {}

    def test_uptime_changes_every_poll(self) -> None:
        """Uptime increments each poll, so it should always appear in diff."""
        snap = DifferentialSnapshot()
        full1 = {NODE_SET: {"uptime": 100, "ledA1": True}}
        snap.compute_differential(full1)
        full2 = {NODE_SET: {"uptime": 101, "ledA1": True}}
        result = snap.compute_differential(full2)
        assert result == {NODE_SET: {"uptime": 101}}


@pytest.mark.unit
class TestFloatDeadbandDefault:
    """DEADBAND_DEFAULT (0.1): change within 0.1 not reported."""

    def test_change_within_deadband_not_reported(self) -> None:
        assert not _float_changed(25.0, 25.05, 0.1)

    def test_change_just_within_deadband_not_reported(self) -> None:
        assert not _float_changed(25.0, 25.09, 0.1)

    def test_change_beyond_deadband_reported(self) -> None:
        assert _float_changed(25.0, 25.2, 0.1)


@pytest.mark.unit
class TestFloatDeadband1_0:  # noqa: N801
    """DEADBAND_1_0 (1.0): temperature changes within 1.0 not reported."""

    def test_change_within_deadband_not_reported(self) -> None:
        assert not _float_changed(30.0, 30.5, 1.0)

    def test_change_at_boundary_not_reported(self) -> None:
        assert not _float_changed(30.0, 31.0, 1.0)

    def test_change_beyond_deadband_reported(self) -> None:
        assert _float_changed(30.0, 31.5, 1.0)


@pytest.mark.unit
class TestExactComparison:
    """EXACT: bool/int changes always reported."""

    def test_bool_change_reported(self) -> None:
        snap = DifferentialSnapshot()
        full1 = {NODE_SET: {"ledA1": False}}
        snap.compute_differential(full1)
        full2 = {NODE_SET: {"ledA1": True}}
        result = snap.compute_differential(full2)
        assert result == {NODE_SET: {"ledA1": True}}

    def test_int_change_reported(self) -> None:
        snap = DifferentialSnapshot()
        full1 = {NODE_SET: {"fwMainPct": 0}}
        snap.compute_differential(full1)
        full2 = {NODE_SET: {"fwMainPct": 50}}
        result = snap.compute_differential(full2)
        assert result == {NODE_SET: {"fwMainPct": 50}}

    def test_same_bool_not_reported(self) -> None:
        snap = DifferentialSnapshot()
        full = {NODE_SET: {"ledA1": True}}
        snap.compute_differential(full)
        result = snap.compute_differential(full)
        assert result == {}


@pytest.mark.unit
class TestFloatArrayDeadband:
    """Float array: element-wise comparison with threshold."""

    def test_no_change_within_deadband(self) -> None:
        assert not _float_changed(25.0, 25.05, 0.1)

    def test_single_element_beyond_deadband(self) -> None:
        from src.simulation.mock.core.base_node import _array_changed

        old = [25.0, 30.0, 28.0]
        new = [25.0, 30.0, 29.5]
        assert _array_changed(old, new, 1.0)

    def test_all_within_deadband(self) -> None:
        from src.simulation.mock.core.base_node import _array_changed

        old = [25.0, 30.0, 28.0]
        new = [25.5, 30.5, 28.5]
        assert not _array_changed(old, new, 1.0)

    def test_length_change(self) -> None:
        from src.simulation.mock.core.base_node import _array_changed

        assert _array_changed([1.0, 2.0], [1.0, 2.0, 3.0], 1.0)


@pytest.mark.unit
class TestNanHandling:
    """NaN handling matches firmware float_changed_with_threshold()."""

    def test_nan_equals_nan(self) -> None:
        """NaN == NaN -> no change."""
        assert not _float_changed(math.nan, math.nan, 0.1)

    def test_nan_to_value(self) -> None:
        """NaN -> value -> change."""
        assert _float_changed(math.nan, 25.0, 0.1)

    def test_value_to_nan(self) -> None:
        """value -> NaN -> change."""
        assert _float_changed(25.0, math.nan, 0.1)


@pytest.mark.unit
class TestSnapshotInvalidation:
    """Snapshot resets produce full state on next poll."""

    def test_invalidate_causes_full_state(self) -> None:
        snap = DifferentialSnapshot()
        full = {NODE_SET: {"uptime": 100, "ledA1": True}}
        snap.compute_differential(full)  # First poll
        snap.compute_differential(full)  # Second poll (empty diff)
        snap.invalidate()
        result = snap.compute_differential(full)  # Should be full again
        assert result == full

    def test_advertisement_hash_invalidates(self) -> None:
        """New advertisement hash triggers snapshot invalidation.

        In production, MockNode compares adv_hash and calls invalidate() on
        change. Here we test the invariant directly on DifferentialSnapshot:
        after a seed poll, invalidate() resets snapshot to None so the next
        poll returns the full state.
        """
        snap = DifferentialSnapshot()
        full = {NODE_SET: {"uptime": 100}}
        snap.compute_differential(full)  # Seed snapshot
        assert snap._snapshot is not None, "snapshot must be set after first poll"
        snap.invalidate()  # Simulates adv_hash change triggering invalidation
        assert snap._snapshot is None, "invalidate() must reset snapshot to None"


@pytest.mark.unit
class TestFirmwareVersionDefaults:
    """Firmware version defaults match FW_MAIN_VERSION/coproc init."""

    def test_mocknode_main_default(self) -> None:
        node = _make_node()
        assert node.fw_main_cur == 0.2

    def test_mocknode_coproc_default(self) -> None:
        node = _make_node()
        assert node.fw_coproc_cur == 0.0

    def test_firmware_update_node_defaults(self) -> None:
        from src.simulation.mock.nodes.firmware import FirmwareUpdateNode

        mock_rpc = Mock()
        mock_rpc.register_handler = Mock()
        mock_udp = Mock()
        mock_udp.register_handler = Mock()
        with patch.object(MockNode, "_load_default_alarm_configs"):
            node = FirmwareUpdateNode("fw-test", mock_rpc, mock_udp)
        assert node.fw_main_cur == 0.2
        assert node.fw_coproc_cur == 0.0

    def test_nodestate_defaults(self) -> None:
        from src.simulation.mock.core.base_node import NodeState

        state = NodeState(device_id="test", node_type="envsensor")
        assert state.firmware_main_cur == 0.2
        assert state.firmware_coproc_cur == 0.0


@pytest.mark.unit
class TestSelectiveSnapshotUpdate:
    """Selective snapshot: unsent properties retain their last-reported baseline."""

    def test_unchanged_props_retain_baseline(self) -> None:
        """Slow float drift < deadband must accumulate against last-reported value.

        Uses ``node.sysTmp`` (DEADBAND_1_0 = 1.0). Three-poll sequence:
        initial → small drift (within 1.0 deadband) → crossing.
        A snapshot that drifted with the current value would never detect the
        crossing; the snapshot stays at the initial value, so poll 4 fires.
        """
        snap = DifferentialSnapshot()

        # Poll 1 — first call returns full state and seeds snapshot at 25.0
        snap.compute_differential({NODE_SET: {"sysTmp": 25.0}})

        # Poll 2 — delta 0.2, within deadband (1.0); must NOT update snapshot
        result_p2 = snap.compute_differential({NODE_SET: {"sysTmp": 25.2}})
        assert NODE_SET not in result_p2, "within-deadband value must not appear in diff"

        # Poll 3 — delta 0.4 from initial; must still NOT update snapshot
        result_p3 = snap.compute_differential({NODE_SET: {"sysTmp": 25.4}})
        assert NODE_SET not in result_p3, "within-deadband value must not appear in diff"

        # Poll 4 — delta 1.2 from INITIAL snapshot (25.0), crosses deadband (1.0)
        result_p4 = snap.compute_differential({NODE_SET: {"sysTmp": 26.2}})
        assert NODE_SET in result_p4, "must fire when delta exceeds deadband from last-reported"
        assert result_p4[NODE_SET]["sysTmp"] == pytest.approx(26.2)

    def test_selective_snapshot_sparse_array_partial_update(self) -> None:
        """Sparse snapshot: only masked indices refresh; others stay at initial value.

        Uses ``tagctl.tag_rssi`` (FLOAT_ARRAY, DEADBAND_1_0=1.0) with sparse opt-in.
        Index 1 jumps by 5.0 (>1.0); indices 0/2/3 drift by 0.4 (<1.0).
        After sparse emit, snapshot keeps indices 0/2/3 at their initial values so
        continued drift of 0.4 → 0.8 stays within deadband.
        """
        snap = DifferentialSnapshot()
        snap.configure_emit_sparse("tagctl", "tag_rssi")

        initial = [-50.0, -50.0, -50.0, -50.0]

        # Seed snapshot
        snap.compute_differential({"tagctl": {"tag_rssi": initial}})

        # Poll 2 — index 1 jumps by 5.0; indices 0,2,3 drift by 0.4 within deadband (1.0)
        current = [-50.4, -45.0, -50.4, -50.0]
        result = snap.compute_differential({"tagctl": {"tag_rssi": current}})

        # Diff should be sparse: only index 1 changed
        assert "tagctl" in result
        emitted = result["tagctl"]["tag_rssi"]
        assert isinstance(emitted, list), "sparse form [mask, values]"
        assert len(emitted) == 2, "sparse form [mask, values]"
        mask, values = emitted
        assert mask == 0b0010, f"only index 1 changed, expected mask=2, got {mask}"
        assert values == [pytest.approx(-45.0)]

        # Poll 3 — drift indices 0,2 further (still within 1.0 from ORIGINAL -50.0)
        current2 = [-50.8, -45.0, -50.8, -50.0]
        result2 = snap.compute_differential({"tagctl": {"tag_rssi": current2}})
        # Indices 0,2,3 delta from original: 0.8, 0.8, 0.0 — all within deadband (1.0)
        assert "tagctl" not in result2 or "tag_rssi" not in result2.get(
            "tagctl", {}
        ), "indices 0/2/3 must still be within deadband from original snapshot"

    def test_force_include_emits_property_within_deadband(self) -> None:
        """Properties in force_include are always emitted, even if unchanged.

        Uses ``node.fwMainCur`` (FLOAT, threshold=0.0 — any change triggers),
        with the same value on both polls so the normal deadband gate would
        exclude it. With force_include, it must appear in the diff.
        """
        snap = DifferentialSnapshot()

        # Seed snapshot with fwMainCur = 0.2
        snap.compute_differential({NODE_SET: {"fwMainCur": 0.2, "uptime": 100}})

        # Normal poll — no changes; diff should be empty
        no_force = snap.compute_differential({NODE_SET: {"fwMainCur": 0.2, "uptime": 100}})
        assert not no_force, f"expected empty diff, got {no_force}"

        # Forced poll — fwMainCur is force-included even though value is identical
        forced = snap.compute_differential(
            {NODE_SET: {"fwMainCur": 0.2, "uptime": 100}},
            force_include={NODE_SET: {"fwMainCur"}},
        )
        assert NODE_SET in forced
        assert "fwMainCur" in forced[NODE_SET]

    def test_force_include_unknown_feature_silently_dropped(self) -> None:
        """Unknown feature name in force_include must not raise or corrupt diff."""
        snap = DifferentialSnapshot()
        snap.compute_differential({NODE_SET: {"uptime": 100}})

        # Pass a bogus feature name; no exception, no extra props in diff
        result = snap.compute_differential(
            {NODE_SET: {"uptime": 100}},
            force_include={"bogus_feature": {"some_prop"}},
        )
        # uptime is int/bool, exact equality: no change → no diff
        assert not result, f"expected empty diff, got {result}"

    def test_force_include_emits_full_array_not_sparse(self) -> None:
        """Forced reads bypass sparse encoding and emit the full array.

        Uses ``tagctl.tag_rssi`` (FLOAT_ARRAY, DEADBAND_1_0=1.0) with sparse opt-in.
        Without force, a single-index jump produces [mask, [values]].
        With force_include, the full array is emitted regardless.
        """
        snap = DifferentialSnapshot()
        snap.configure_emit_sparse("tagctl", "tag_rssi")

        initial = [-50.0, -50.0, -50.0, -50.0]
        snap.compute_differential({"tagctl": {"tag_rssi": initial}})

        # Without force: index 1 jumps → sparse diff (consume + advance snapshot)
        current = [-50.0, -45.0, -50.0, -50.0]
        snap.compute_differential({"tagctl": {"tag_rssi": current}})

        # Reset snapshot so we can test force path from same baseline
        snap.invalidate()
        snap.compute_differential({"tagctl": {"tag_rssi": initial}})

        # With force: must emit full array regardless of sparse opt-in
        forced_result = snap.compute_differential(
            {"tagctl": {"tag_rssi": current}},
            force_include={"tagctl": {"tag_rssi"}},
        )
        assert "tagctl" in forced_result
        emitted = forced_result["tagctl"]["tag_rssi"]
        # Full array is a list of 4 floats (not [mask, values])
        assert isinstance(emitted, list), f"forced read must emit full array, got {emitted}"
        assert len(emitted) == 4, f"forced read must emit full array, got {emitted}"
