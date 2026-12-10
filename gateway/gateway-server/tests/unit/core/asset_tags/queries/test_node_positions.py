# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for _node_positions sourcing (get_asset_tags).

Verifies asset-tag anchors are resolved from the per-property sync table's
node.lat/lon and that a zeroed/absent position excludes the node as an
anchor.
"""

from __future__ import annotations

from typing import Any

import pytest

from src.core.asset_tags.use_cases.queries.get_asset_tags import _node_positions
from src.core.devices.records import NodeConfig, PropertySyncEntry, PropertySyncSnapshot
from src.mesh.features_desc import NODE_SET

pytestmark = pytest.mark.unit


class _StubStore:
    """Serves configs and the per-node sync snapshots positions come from."""

    def __init__(self, configs: list[NodeConfig]) -> None:
        self._configs = configs
        self._snapshots: dict[str, PropertySyncSnapshot] = {}

    def get_all(self, record_type: type) -> list[Any]:
        if record_type is NodeConfig:
            return list(self._configs)
        return []

    def is_registered(self, record_type: type) -> bool:
        return record_type in (NodeConfig, PropertySyncSnapshot)

    def get(self, record_type: type, key: str) -> Any:
        if record_type is PropertySyncSnapshot:
            return self._snapshots.get(key)
        return None

    def with_reported(self, node_id: str, values: dict) -> _StubStore:
        self._snapshots[node_id] = PropertySyncSnapshot(
            node_id=node_id,
            entries={
                fs: {prop: PropertySyncEntry(reported=v) for prop, v in props.items()} for fs, props in values.items()
            },
        )
        return self


def _cfg(device_id: str) -> NodeConfig:
    return NodeConfig(
        node_id=device_id,
        device_id=device_id,
        name=device_id,
    )


def test_resolvable_node_is_an_anchor() -> None:
    # 50000000 -> 5.0 (decimicrodegrees).
    store = _StubStore([_cfg("N-1")]).with_reported("N-1", {NODE_SET: {"lat": 50000000, "lon": 50000000}})
    positions = _node_positions(store)
    assert "N-1" in positions
    assert positions["N-1"].lat == 5.0
    assert positions["N-1"].lng == 5.0


def test_zeroed_position_excluded_as_anchor() -> None:
    """(0, 0) is the firmware init sentinel, not a site on Null Island."""
    store = _StubStore([_cfg("N-1")]).with_reported("N-1", {NODE_SET: {"lat": 0, "lon": 0}})
    assert _node_positions(store) == {}


def test_absent_position_excluded_as_anchor() -> None:
    """A device that has never reported a position anchors nothing."""
    store = _StubStore([_cfg("N-1")])
    assert _node_positions(store) == {}
