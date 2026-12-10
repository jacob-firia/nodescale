# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for NodeIndex — bidirectional device_id <-> node_id index."""

from __future__ import annotations

import pytest

from src.core.devices.device_domain import NodeIndex

pytestmark = pytest.mark.unit


def _index() -> NodeIndex:
    return NodeIndex()


class TestNodeIndex:
    def test_link_creates_bidirectional_mapping(self) -> None:
        idx = _index()
        idx.link("dev:01", "node-1")

        assert idx.node_for("dev:01") == "node-1"
        assert idx.device_for("node-1") == "dev:01"

    def test_link_same_pair_twice_is_idempotent(self) -> None:
        idx = _index()
        idx.link("dev:01", "node-1")
        idx.link("dev:01", "node-1")

        assert idx.count() == 1
        assert idx.node_for("dev:01") == "node-1"

    def test_re_link_device_breaks_old_node_mapping(self) -> None:
        idx = _index()
        idx.link("dev:01", "node-1")
        idx.link("dev:01", "node-2")  # device moves to a new node

        assert idx.node_for("dev:01") == "node-2"
        assert idx.device_for("node-2") == "dev:01"
        # Old node is no longer mapped to any device
        assert idx.device_for("node-1") is None

    def test_re_link_node_breaks_old_device_mapping(self) -> None:
        idx = _index()
        idx.link("dev:01", "node-1")
        idx.link("dev:02", "node-1")  # new device takes over node

        assert idx.device_for("node-1") == "dev:02"
        assert idx.node_for("dev:02") == "node-1"
        # Old device is no longer mapped to any node
        assert idx.node_for("dev:01") is None

    def test_unlink_device_removes_both_directions(self) -> None:
        idx = _index()
        idx.link("dev:01", "node-1")
        idx.unlink_device("dev:01")

        assert idx.node_for("dev:01") is None
        assert idx.device_for("node-1") is None
        assert idx.count() == 0

    def test_unlink_device_unknown_is_noop(self) -> None:
        idx = _index()
        idx.unlink_device("dev:99")  # should not raise
        assert idx.count() == 0

    def test_unlink_node_removes_both_directions(self) -> None:
        idx = _index()
        idx.link("dev:01", "node-1")
        idx.unlink_node("node-1")

        assert idx.node_for("dev:01") is None
        assert idx.device_for("node-1") is None
        assert idx.count() == 0

    def test_unlink_node_unknown_is_noop(self) -> None:
        idx = _index()
        idx.unlink_node("node-99")  # should not raise
        assert idx.count() == 0

    def test_node_for_unknown_device_returns_none(self) -> None:
        idx = _index()
        assert idx.node_for("dev:99") is None

    def test_device_for_unknown_node_returns_none(self) -> None:
        idx = _index()
        assert idx.device_for("node-99") is None

    def test_count_zero_initially(self) -> None:
        idx = _index()
        assert idx.count() == 0

    def test_count_increments_on_link(self) -> None:
        idx = _index()
        idx.link("dev:01", "node-1")
        idx.link("dev:02", "node-2")
        assert idx.count() == 2

    def test_count_decrements_on_unlink_device(self) -> None:
        idx = _index()
        idx.link("dev:01", "node-1")
        idx.link("dev:02", "node-2")
        idx.unlink_device("dev:01")
        assert idx.count() == 1

    def test_count_decrements_on_unlink_node(self) -> None:
        idx = _index()
        idx.link("dev:01", "node-1")
        idx.link("dev:02", "node-2")
        idx.unlink_node("node-2")
        assert idx.count() == 1

    def test_count_does_not_double_count_re_link(self) -> None:
        idx = _index()
        idx.link("dev:01", "node-1")
        idx.link("dev:01", "node-2")  # re-link, not a new entry
        assert idx.count() == 1

    def test_all_device_ids_returns_all_linked(self) -> None:
        idx = _index()
        idx.link("dev:01", "node-1")
        idx.link("dev:02", "node-2")
        idx.link("dev:03", "node-3")

        assert sorted(idx.all_device_ids()) == ["dev:01", "dev:02", "dev:03"]

    def test_all_device_ids_empty_when_no_links(self) -> None:
        idx = _index()
        assert idx.all_device_ids() == []

    def test_all_device_ids_stay_in_sync_after_unlink(self) -> None:
        idx = _index()
        idx.link("dev:01", "node-1")
        idx.link("dev:02", "node-2")
        idx.unlink_device("dev:01")

        assert sorted(idx.all_device_ids()) == ["dev:02"]
