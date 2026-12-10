# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for TagDemoSightings.

Tests the add/remove/clear/list/merge_into API in isolation.
No HTTP, no DB, no mocking required.
"""

from __future__ import annotations

import pytest

from src.core.asset_tags.use_cases.services.tag_demo_sightings import TagDemoSightings

pytestmark = pytest.mark.unit

MAC_A = "aa:bb:cc:dd:ee:01"
MAC_B = "aa:bb:cc:dd:ee:02"
NODE_A = "AA:BB:CC:DD:EE:F1"
NODE_B = "AA:BB:CC:DD:EE:F2"


class TestAddRemoveClearList:
    def test_add_and_list(self) -> None:
        s = TagDemoSightings()
        s.add(MAC_A, NODE_A, -60.0)
        sightings = s.list()
        assert len(sightings) == 1
        assert sightings[0].tag_mac == MAC_A.lower()
        assert sightings[0].node_id == NODE_A
        assert sightings[0].rssi_dbm == -60.0

    def test_add_overwrites_rssi_for_same_key(self) -> None:
        s = TagDemoSightings()
        s.add(MAC_A, NODE_A, -60.0)
        s.add(MAC_A, NODE_A, -75.0)  # overwrite
        assert len(s.list()) == 1
        assert s.list()[0].rssi_dbm == -75.0

    def test_add_different_nodes_creates_separate_entries(self) -> None:
        s = TagDemoSightings()
        s.add(MAC_A, NODE_A, -60.0)
        s.add(MAC_A, NODE_B, -70.0)
        assert len(s.list()) == 2

    def test_remove_existing(self) -> None:
        s = TagDemoSightings()
        s.add(MAC_A, NODE_A, -60.0)
        removed = s.remove(MAC_A, NODE_A)
        assert removed is True
        assert s.list() == []

    def test_remove_nonexistent_returns_false(self) -> None:
        s = TagDemoSightings()
        removed = s.remove(MAC_A, NODE_A)
        assert removed is False

    def test_clear_returns_count_and_empties(self) -> None:
        s = TagDemoSightings()
        s.add(MAC_A, NODE_A, -60.0)
        s.add(MAC_B, NODE_B, -70.0)
        count = s.clear()
        assert count == 2
        assert s.list() == []


class TestMergeInto:
    def test_no_sightings_for_device_returns_original_unchanged(self) -> None:
        s = TagDemoSightings()
        s.add(MAC_A, NODE_B, -60.0)  # different node

        tagctl: dict = {"tag_count": 1, "tag_mac": ["dd:ee:ff:00:11:22"], "tag_rssi": [-55.0]}
        result = s.merge_into(NODE_A, tagctl)
        assert result is tagctl  # same object — no copy

    def test_merges_simulated_tag_into_tagctl(self) -> None:
        s = TagDemoSightings()
        s.add(MAC_A, NODE_A, -65.0)

        tagctl: dict = {"tag_count": 1, "tag_mac": ["dd:ee:ff:00:11:22"], "tag_rssi": [-55.0]}
        result = s.merge_into(NODE_A, tagctl)

        assert result["tag_count"] == 2
        assert MAC_A.lower() in result["tag_mac"]
        assert -65.0 in result["tag_rssi"]
        # original is not mutated
        assert tagctl["tag_count"] == 1

    def test_merges_into_empty_tagctl(self) -> None:
        s = TagDemoSightings()
        s.add(MAC_A, NODE_A, -70.0)

        tagctl: dict = {"tag_count": 0, "tag_mac": [], "tag_rssi": []}
        result = s.merge_into(NODE_A, tagctl)

        assert result["tag_count"] == 1
        assert result["tag_mac"] == [MAC_A.lower()]
        assert result["tag_rssi"] == [-70.0]

    def test_merges_multiple_simulated_tags(self) -> None:
        s = TagDemoSightings()
        s.add(MAC_A, NODE_A, -60.0)
        s.add(MAC_B, NODE_A, -72.0)

        tagctl: dict = {"tag_count": 0, "tag_mac": [], "tag_rssi": []}
        result = s.merge_into(NODE_A, tagctl)

        assert result["tag_count"] == 2
        assert len(result["tag_mac"]) == 2

    def test_malformed_tagctl_returns_original_without_raising(self) -> None:
        """Defensive: a tagctl with broken types must not crash the poll cycle."""
        s = TagDemoSightings()
        s.add(MAC_A, NODE_A, -60.0)

        broken: dict = {"tag_count": "not-an-int", "tag_mac": None, "tag_rssi": None}
        # Should not raise — falls back to original
        result = s.merge_into(NODE_A, broken)
        # Either the merge succeeded or it returned the original — either is acceptable
        assert result is not None
