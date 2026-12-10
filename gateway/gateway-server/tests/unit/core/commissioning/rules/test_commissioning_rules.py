# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Tests for commissioning business logic."""

from datetime import UTC, datetime
from typing import Any
from unittest.mock import Mock

import pytest

from src.core.commissioning.rules import (
    build_discovered_node_dict,
    parse_coap_uri,
    sort_discovered_nodes,
)


class TestParseCoAPUri:
    """Test parse_coap_uri function."""

    def test_parse_uri_with_port(self) -> None:
        """Parse CoAP URI with IP and port."""
        ip, port = parse_coap_uri("coap://192.168.1.100:5683")
        assert ip == "192.168.1.100"
        assert port == 5683

    def test_parse_uri_without_port(self) -> None:
        """Parse CoAP URI without port returns default 5683."""
        ip, port = parse_coap_uri("coap://192.168.1.100")
        assert ip == "192.168.1.100"
        assert port == 5683

    def test_parse_uri_custom_port(self) -> None:
        """Parse CoAP URI with custom port."""
        ip, port = parse_coap_uri("coap://10.0.0.1:1234")
        assert ip == "10.0.0.1"
        assert port == 1234

    def test_parse_invalid_uri_returns_defaults(self) -> None:
        """Invalid URI returns default IP and port."""
        ip, port = parse_coap_uri("invalid-uri")
        assert ip == "0.0.0.0"  # noqa: S104
        assert port == 5683

    def test_parse_empty_uri_returns_defaults(self) -> None:
        """Empty URI returns default IP and port."""
        ip, port = parse_coap_uri("")
        assert ip == "0.0.0.0"  # noqa: S104
        assert port == 5683

    def test_parse_uri_with_invalid_port(self) -> None:
        """URI with non-numeric port returns defaults."""
        ip, port = parse_coap_uri("coap://192.168.1.100:abc")
        assert ip == "0.0.0.0"  # noqa: S104
        assert port == 5683


class _StubNodeRegistry:
    """Maps MAC -> device_type, mirroring NodeRegistry.get(mac).device_type.

    Role lives on the domain ``Node`` (populated on poll), not on the transport
    proxy — so the registry, not the node, decides the type. A MAC absent from
    the map models a node that has never polled.
    """

    def __init__(self, types_by_mac: dict) -> None:
        self._types = types_by_mac

    def get(self, device_id: str) -> Any:
        if device_id not in self._types:
            return None
        node = Mock()
        node.device_type = self._types[device_id]
        return node


class TestBuildDiscoveredNodeDict:
    """Test build_discovered_node_dict function.

    Transport details (IP, port, RSSI, last-seen) come from the mesh node
    proxy; role classification comes from the domain ``Node`` looked up in the
    registry by MAC. The role map derives from the single ``Node.device_type``.
    """

    def test_build_node_dict_with_uri(self) -> None:
        """Transport fields come from the node; role comes from the registry."""
        node = Mock(spec=["mac", "uri", "rssi", "last_response_time", "firmware_version"])
        node.mac = "AA:BB:CC:DD:EE:FF"
        node.uri = "coap://192.168.1.100:5683"
        node.rssi = -45
        node.last_response_time = 1609459200.0  # 2021-01-01 00:00:00 UTC
        node.firmware_version = "1.2.3"

        registry = _StubNodeRegistry({"AA:BB:CC:DD:EE:FF": "env_sensor"})
        result = build_discovered_node_dict(node, registry)

        assert result["mac_address"] == "AA:BB:CC:DD:EE:FF"
        assert result["ip_address"] == "192.168.1.100"
        assert result["port"] == 5683
        assert result["rssi"] == -45
        assert isinstance(result["last_seen"], datetime)
        assert result["roles"] == {"envsensor": True}
        assert result["device_type"] == "env_sensor"
        assert result["firmware_version"] == "1.2.3"

    def test_build_node_dict_with_ip_address_attr(self) -> None:
        """Build node dict from node with ip_address attribute."""
        node = Mock(spec=["mac", "ip_address", "rssi", "last_response_time", "firmware_version"])
        node.mac = "11:22:33:44:55:66"
        node.ip_address = "10.0.0.5"
        node.rssi = None
        node.last_response_time = None
        node.firmware_version = None

        result = build_discovered_node_dict(node)

        assert result["mac_address"] == "11:22:33:44:55:66"
        assert result["ip_address"] == "10.0.0.5"
        assert result["port"] == 5683
        assert result["rssi"] is None

    def test_build_node_dict_minimal_node(self) -> None:
        """Build node dict from minimal node object."""
        node = Mock(spec=["mac"])
        node.mac = "FF:FF:FF:FF:FF:FF"

        result = build_discovered_node_dict(node)

        assert result["mac_address"] == "FF:FF:FF:FF:FF:FF"
        assert result["ip_address"] == "0.0.0.0"  # noqa: S104
        assert result["port"] == 5683
        assert result["rssi"] is None
        assert isinstance(result["last_seen"], datetime)
        assert result["roles"] == {}
        assert result["device_type"] is None
        assert result["firmware_version"] is None

    def test_build_node_dict_with_invalid_timestamp(self) -> None:
        """Build node dict handles invalid timestamp gracefully."""
        node = Mock(spec=["mac", "uri", "last_response_time"])
        node.mac = "12:34:56:78:9A:BC"
        node.uri = "coap://192.168.1.1:5683"
        node.last_response_time = "invalid"  # Invalid timestamp

        result = build_discovered_node_dict(node)

        assert result["mac_address"] == "12:34:56:78:9A:BC"
        # Should use current time instead of crashing
        assert isinstance(result["last_seen"], datetime)

    def test_build_node_dict_translates_the_kind_to_its_role(self) -> None:
        """The role map is keyed by role, which a kind need not be spelled as.

        The reference application's sensor is the kind ``env_sensor`` and the
        role ``envsensor``: copying the kind would put a word in the map that
        no role table has.
        """
        node = Mock(spec=["mac"])
        node.mac = "AA:BB:CC:DD:EE:01"
        registry = _StubNodeRegistry({"AA:BB:CC:DD:EE:01": "env_sensor"})

        result = build_discovered_node_dict(node, registry)

        assert result["roles"] == {"envsensor": True}
        assert result["device_type"] == "env_sensor"

    def test_build_node_dict_device_type_none_without_registry(self) -> None:
        """Without a registry the node is role-unknown (device_type=None)."""
        node = Mock(spec=["mac"])
        node.mac = "01:02:03:04:05:06"

        result = build_discovered_node_dict(node)

        assert result["roles"] == {}
        assert result["device_type"] is None

    def test_build_node_dict_device_type_none_when_node_absent_from_registry(self) -> None:
        """A node absent from the registry (never polled) is role-unknown."""
        node = Mock(spec=["mac"])
        node.mac = "AA:AA:AA:AA:AA:AA"
        registry = _StubNodeRegistry({})  # node not present

        result = build_discovered_node_dict(node, registry)

        assert result["roles"] == {}
        assert result["device_type"] is None


@pytest.mark.unit
class TestSortDiscoveredNodes:
    """Tests for sort_discovered_nodes pure function."""

    def _make_node(self, mac: Any = "AA:BB", rssi: Any = -50, last_seen: Any = None) -> Any:
        """Helper to create a node dict matching DiscoveredNode fields."""
        return {
            "mac_address": mac,
            "ip_address": "10.0.0.1",
            "port": 5683,
            "rssi": rssi,
            "last_seen": last_seen or datetime(2024, 1, 1, tzinfo=UTC),
            "roles": {},
            "device_type": None,
            "firmware_version": None,
        }

    def test_sort_by_last_seen_desc(self) -> None:
        early = self._make_node(mac="A", last_seen=datetime(2024, 1, 1, tzinfo=UTC))
        late = self._make_node(mac="B", last_seen=datetime(2024, 6, 1, tzinfo=UTC))
        result = sort_discovered_nodes([early, late], sort="last_seen", order="desc")
        assert result[0]["mac_address"] == "B"

    def test_sort_by_last_seen_asc(self) -> None:
        early = self._make_node(mac="A", last_seen=datetime(2024, 1, 1, tzinfo=UTC))
        late = self._make_node(mac="B", last_seen=datetime(2024, 6, 1, tzinfo=UTC))
        result = sort_discovered_nodes([early, late], sort="last_seen", order="asc")
        assert result[0]["mac_address"] == "A"

    def test_sort_by_rssi_desc(self) -> None:
        weak = self._make_node(mac="weak", rssi=-90)
        strong = self._make_node(mac="strong", rssi=-30)
        result = sort_discovered_nodes([weak, strong], sort="rssi", order="desc")
        assert result[0]["mac_address"] == "strong"

    def test_sort_by_mac_address_asc(self) -> None:
        b = self._make_node(mac="BB:CC")
        a = self._make_node(mac="AA:BB")
        result = sort_discovered_nodes([b, a], sort="mac_address", order="asc")
        assert result[0]["mac_address"] == "AA:BB"

    def test_sort_unknown_field_defaults_to_last_seen(self) -> None:
        early = self._make_node(mac="A", last_seen=datetime(2024, 1, 1, tzinfo=UTC))
        late = self._make_node(mac="B", last_seen=datetime(2024, 6, 1, tzinfo=UTC))
        result = sort_discovered_nodes([early, late], sort="bogus", order="desc")
        assert result[0]["mac_address"] == "B"

    def test_sort_handles_none_rssi(self) -> None:
        """Nodes with None rssi sort to the end."""
        none_rssi = self._make_node(mac="none", rssi=None)
        has_rssi = self._make_node(mac="has", rssi=-50)
        result = sort_discovered_nodes([none_rssi, has_rssi], sort="rssi", order="desc")
        assert result[0]["mac_address"] == "has"
