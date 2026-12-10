# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Tests for the get_external_fw_activity query."""

from typing import Any

import pytest

from src.core.devices.node_domain import NodeRegistry
from src.core.devices.records import NodeConfig
from src.mesh.features_desc import NODE_SET


class _StubStore:
    """Minimal StorePort stand-in: get_all(NodeConfig) -> list[NodeConfig]."""

    def __init__(self, configs: list[NodeConfig]) -> None:
        self._configs = configs

    def get_all(self, record_type: Any) -> list[Any]:
        if record_type is NodeConfig:
            return list(self._configs)
        return []


class _StubCoordinator:
    def __init__(self, managed: set[str]) -> None:
        self._managed = managed

    def get_active_node_ids(self) -> set[str]:
        return self._managed


@pytest.mark.unit
def test_external_device_appears_managed_excluded() -> None:
    from src.core.firmware.use_cases.queries.get_external_fw_activity import (
        get_external_fw_activity,
    )

    registry = NodeRegistry()
    # External device: mid main update, not managed.
    ext = registry.get_or_create("MAC-EXT")
    ext.merge_feature_data(NODE_SET, {"fwMainCur": 1.4, "fwMainSet": 1.5, "fwMainPct": 50})
    # Managed device: also mid update, but owned by a rollout.
    mgd = registry.get_or_create("MAC-MGD")
    mgd.merge_feature_data(NODE_SET, {"fwMainCur": 1.4, "fwMainSet": 1.5, "fwMainPct": 60})

    configs = [
        NodeConfig(node_id="wp-ext", device_id="MAC-EXT", name="External Row"),
        NodeConfig(node_id="wp-mgd", device_id="MAC-MGD", name="Managed Row"),
    ]
    store = _StubStore(configs)
    coordinator = _StubCoordinator(managed={"wp-mgd"})

    resp = get_external_fw_activity(node_registry=registry, store=store, coordinator=coordinator)

    assert resp.total == 1
    assert [i.node_id for i in resp.items] == ["wp-ext"]
    assert resp.items[0].activity_kind == "in_progress"
    assert resp.items[0].device_name == "External Row"


@pytest.mark.unit
def test_config_without_node_is_skipped() -> None:
    from src.core.firmware.use_cases.queries.get_external_fw_activity import (
        get_external_fw_activity,
    )

    registry = NodeRegistry()  # no nodes created
    configs = [NodeConfig(node_id="wp-x", device_id="MAC-NONE", name="Never Polled")]
    store = _StubStore(configs)
    coordinator = _StubCoordinator(managed=set())

    resp = get_external_fw_activity(node_registry=registry, store=store, coordinator=coordinator)

    assert resp.total == 0
    assert resp.items == []


@pytest.mark.unit
def test_items_sorted_by_node_then_processor() -> None:
    from src.core.firmware.use_cases.queries.get_external_fw_activity import (
        get_external_fw_activity,
    )

    registry = NodeRegistry()
    a = registry.get_or_create("MAC-A")
    a.merge_feature_data(
        NODE_SET,
        {
            "fwMainCur": 1.0,
            "fwMainSet": 1.1,
            "fwMainPct": 10,
            "fwCoprocCur": 2.0,
            "fwCoprocSet": 2.1,
            "fwCoprocPct": 20,
        },
    )
    configs = [NodeConfig(node_id="wp-a", device_id="MAC-A", name="A")]
    store = _StubStore(configs)
    coordinator = _StubCoordinator(managed=set())

    resp = get_external_fw_activity(node_registry=registry, store=store, coordinator=coordinator)

    assert [(i.node_id, i.processor) for i in resp.items] == [("wp-a", "coproc"), ("wp-a", "main")]
