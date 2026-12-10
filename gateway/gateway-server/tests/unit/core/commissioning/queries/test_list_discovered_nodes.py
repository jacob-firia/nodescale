# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for list_discovered_nodes query."""

from __future__ import annotations

from typing import Optional
from unittest.mock import MagicMock

import pytest

from src.core.commissioning.use_cases.queries.list_discovered_nodes import (
    list_discovered_nodes_query,
)
from src.core.commissioning.use_cases.schemas.commissioning_schemas import DiscoveredNode
from src.core.devices.records import NodeConfig, PropertySyncEntry, PropertySyncSnapshot
from src.infrastructure.response.envelope import PaginatedList
from src.infrastructure.store.store import Store
from src.mesh.features_desc import NODE_SET

pytestmark = pytest.mark.unit


def _make_store(*configs: NodeConfig) -> Store:
    """Configs plus a device that reports back whatever ``_cfg`` staged.

    The roster asks the device, not the record, so a config alone stages
    nothing. ``_cfg`` writes the goal into ``nv_config`` — where a real
    property write persists it — and this echoes it onto the reported side.
    """
    s = Store()
    s.register(NodeConfig, persistent=False)
    s.register(PropertySyncSnapshot, persistent=False)
    for cfg in configs:
        s.put(NodeConfig, cfg.node_id, cfg)
        reported = bool((cfg.nv_config or {}).get(NODE_SET, {}).get("commissioned", False))
        s.put(
            PropertySyncSnapshot,
            cfg.node_id,
            PropertySyncSnapshot(
                cfg.node_id,
                {NODE_SET: {"commissioned": PropertySyncEntry(reported=reported, sync_status="synced")}},
            ),
        )
    return s


def _cfg(node_id: str, device_id: str, *, commissioned: bool = True) -> NodeConfig:
    return NodeConfig(
        node_id=node_id,
        device_id=device_id,
        name=node_id,
        nv_config={NODE_SET: {"commissioned": commissioned}},
    )


class _StubGatewayService:
    def __init__(self, nodes: Optional[list] = None) -> None:
        self._nodes = nodes or []

    def get_discovered_nodes(self) -> list:
        return self._nodes


class _StubNodeRegistry:
    """Maps MAC -> device_type, mirroring NodeRegistry.get(mac).device_type.

    Role classification lives on the domain ``Node`` (populated on poll), not
    on the transport proxy — so the registry, not the node, decides the type.
    A MAC absent from the map models a node that has never polled.
    """

    def __init__(self, types_by_mac: dict[str, Optional[str]]) -> None:
        self._types = types_by_mac

    def get(self, device_id: str):
        if device_id not in self._types:
            return None
        node = MagicMock()
        node.device_type = self._types[device_id]
        return node


def _make_node(mac: str) -> MagicMock:
    """A transport-layer proxy: identity + connectivity, no feature data."""
    node = MagicMock(spec=["mac", "uri", "ip_address", "last_response_time", "rssi", "firmware_version"])
    node.mac = mac
    node.uri = None
    node.ip_address = "0.0.0.0"  # noqa: S104
    node.last_response_time = None
    node.rssi = None
    node.firmware_version = None
    return node


def test_returns_empty_when_gateway_service_is_none() -> None:
    result = list_discovered_nodes_query(
        gateway_service=None,
        store=_make_store(),
    )
    assert isinstance(result, PaginatedList)
    assert result.total_count == 0
    assert result.items == []


def test_excludes_already_commissioned_macs() -> None:
    commissioned_mac = "aa:bb:cc:dd:ee:01"
    discovered_mac = "aa:bb:cc:dd:ee:02"
    store = _make_store(_cfg("node-001", commissioned_mac))
    gw = _StubGatewayService(
        nodes=[_make_node(commissioned_mac), _make_node(discovered_mac)],
    )
    result = list_discovered_nodes_query(gateway_service=gw, store=store)
    assert result.total_count == 1
    assert result.items[0].mac_address == discovered_mac


def test_includes_uncommissioned_macs_with_config() -> None:
    """Auto-commission creates a NodeConfig for every node on its first
    full poll, so a config row alone must not hide a node from the pending
    list — only the device reporting itself commissioned does."""
    auto_mac = "aa:bb:cc:dd:ee:03"
    store = _make_store(_cfg(f"node-{auto_mac}", auto_mac, commissioned=False))
    gw = _StubGatewayService(nodes=[_make_node(auto_mac)])
    result = list_discovered_nodes_query(gateway_service=gw, store=store)
    assert result.total_count == 1
    assert result.items[0].mac_address == auto_mac


def test_filters_by_device_type_from_registry() -> None:
    """Role comes from the domain Node in the registry (Node.device_type), not
    from the transport proxy — which carries no feature data."""
    sensor_mac = "aa:bb:cc:dd:ee:01"
    unclassified_mac = "aa:bb:cc:dd:ee:02"
    gw = _StubGatewayService(nodes=[_make_node(sensor_mac), _make_node(unclassified_mac)])
    registry = _StubNodeRegistry({sensor_mac: "env_sensor", unclassified_mac: None})
    result = list_discovered_nodes_query(
        gateway_service=gw,
        store=_make_store(),
        node_registry=registry,
        device_type="env_sensor",
    )
    assert result.total_count == 1
    assert result.items[0].mac_address == sensor_mac
    assert result.items[0].roles["envsensor"] is True


def test_never_polled_node_is_role_unknown_and_excluded_when_typed() -> None:
    """A node absent from the registry (registered but never polled) has no
    device_type, so a kind-scoped query excludes it."""
    unpolled_mac = "aa:bb:cc:dd:ee:09"
    gw = _StubGatewayService(nodes=[_make_node(unpolled_mac)])
    registry = _StubNodeRegistry({})  # node not present
    result = list_discovered_nodes_query(
        gateway_service=gw,
        store=_make_store(),
        node_registry=registry,
        device_type="env_sensor",
    )
    assert result.total_count == 0


def test_pagination_slices_items() -> None:
    nodes = [_make_node(f"aa:bb:cc:dd:ee:{i:02x}") for i in range(5)]
    gw = _StubGatewayService(nodes=nodes)
    result = list_discovered_nodes_query(
        gateway_service=gw,
        store=_make_store(),
        limit=2,
        offset=1,
    )
    assert result.total_count == 5
    assert len(result.items) == 2


def test_returns_typed_discovered_node_items() -> None:
    gw = _StubGatewayService(nodes=[_make_node("aa:bb:cc:dd:ee:01")])
    result = list_discovered_nodes_query(gateway_service=gw, store=_make_store())
    assert all(isinstance(item, DiscoveredNode) for item in result.items)


def test_items_are_the_model_the_caller_names() -> None:
    """A pack's ``discovered_node`` model builds each item, so its fields are filled."""

    class _PackNode(DiscoveredNode):
        marker: str = "pack"

    gw = _StubGatewayService(nodes=[_make_node("aa:bb:cc:dd:ee:01")])
    result = list_discovered_nodes_query(gateway_service=gw, store=_make_store(), item_model=_PackNode)
    assert [type(item) for item in result.items] == [_PackNode]
    assert result.items[0].marker == "pack"
