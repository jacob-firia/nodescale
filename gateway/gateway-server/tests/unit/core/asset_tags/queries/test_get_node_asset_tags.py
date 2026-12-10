# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for get_node_asset_tags_query."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from src.core.asset_tags.use_cases.asset_tag import AssetTagRegistry
from src.core.asset_tags.use_cases.queries.get_node_asset_tags import (
    get_node_asset_tags_query,
)
from src.core.asset_tags.use_cases.schemas.asset_tag_schemas import NodeAssetTagsResponse

pytestmark = pytest.mark.unit


NODE_A = "AA:BB:CC:DD:EE:01"
NODE_B = "AA:BB:CC:DD:EE:02"
MAC_A = 0x001122334455
MAC_B = 0xAABBCCDDEEFF


def _at(epoch: float) -> datetime:
    return datetime.fromtimestamp(epoch, tz=UTC)


def _populate(reg: AssetTagRegistry, mac: int, by: str, rssi: float, t: datetime) -> None:
    """Send a single-tag snapshot from ``by`` at time ``t``.

    Each call models one TAGCTL poll where ``by`` reports exactly one tag.
    Per-node observations are pruned on each ingest, so calling this
    twice for different MACs leaves only the most recent tag in ``by``'s
    observation map. Tests that need ``by`` to currently see multiple
    tags should call ``reg.ingest`` directly with a multi-MAC payload.
    """
    reg.ingest(by, {"tag_count": 1, "tag_mac": [mac], "tag_rssi": [rssi]}, t)


class TestGetNodeAssetTagsQuery:
    def test_returns_response_with_active_threshold(self) -> None:
        result = get_node_asset_tags_query(
            node_id=NODE_A,
            registry=AssetTagRegistry(),
            threshold_dbm=-55.0,
        )
        assert isinstance(result, NodeAssetTagsResponse)
        assert result.node_id == NODE_A
        assert result.threshold_dbm == -55.0
        assert result.tags == []

    def test_includes_tag_when_this_node_has_qualifying_observation(self) -> None:
        registry = AssetTagRegistry()
        t0 = _at(1_700_000_000.0)
        _populate(registry, MAC_A, NODE_A, -50.0, t0)

        result = get_node_asset_tags_query(
            node_id=NODE_A,
            registry=registry,
            threshold_dbm=-60.0,
        )
        assert len(result.tags) == 1
        row = result.tags[0]
        assert row.mac == "00:11:22:33:44:55"
        assert row.last_rssi_dbm == -50.0
        assert row.last_seen_at == t0
        assert row.sighting_count == 1

    def test_excludes_tag_seen_only_by_other_nodes(self) -> None:
        registry = AssetTagRegistry()
        t0 = _at(1_700_000_000.0)
        _populate(registry, MAC_A, NODE_B, -50.0, t0)

        result = get_node_asset_tags_query(
            node_id=NODE_A,
            registry=registry,
            threshold_dbm=-60.0,
        )
        assert result.tags == []

    def test_excludes_tag_when_this_nodes_observation_below_threshold(self) -> None:
        registry = AssetTagRegistry()
        t0 = _at(1_700_000_000.0)
        _populate(registry, MAC_A, NODE_A, -80.0, t0)

        result = get_node_asset_tags_query(
            node_id=NODE_A,
            registry=registry,
            threshold_dbm=-60.0,
        )
        assert result.tags == []

    def test_uses_per_node_rssi_not_global(self) -> None:
        registry = AssetTagRegistry()
        t0 = _at(1_700_000_000.0)
        # `NODE_A` sees the tag at -55; later `NODE_B` sees it at -45 (becomes new global last_rssi).
        _populate(registry, MAC_A, NODE_A, -55.0, t0)
        _populate(registry, MAC_A, NODE_B, -45.0, _at(1_700_000_010.0))

        result = get_node_asset_tags_query(
            node_id=NODE_A,
            registry=registry,
            threshold_dbm=-60.0,
        )
        assert len(result.tags) == 1
        # NODE_A's row reports its own -55, not the global -45.
        assert result.tags[0].last_rssi_dbm == -55.0

    def test_results_sorted_by_last_seen_at_desc(self) -> None:
        registry = AssetTagRegistry()
        t0 = _at(1_700_000_000.0)
        # Both tags reported in one snapshot so each retains its `NODE_A`
        # observation. Under snapshot semantics, all per-node
        # timestamps from a single poll tie; the desc sort is stable so
        # insertion order is preserved across the tie.
        registry.ingest(
            NODE_A,
            {"tag_count": 2, "tag_mac": [MAC_A, MAC_B], "tag_rssi": [-50.0, -50.0]},
            t0,
        )

        result = get_node_asset_tags_query(
            node_id=NODE_A,
            registry=registry,
            threshold_dbm=-60.0,
        )
        assert len(result.tags) == 2
        assert result.tags[0].last_seen_at >= result.tags[1].last_seen_at
