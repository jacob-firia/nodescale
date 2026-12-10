# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Commissioning business logic - pure functions."""

import contextlib
from datetime import UTC, datetime
from typing import Any, cast

from src.core.devices.rules.device_classification import role_for_kind


def _roles_for_kind(kind: str | None) -> dict[str, bool]:
    """The role map for a classified device kind, empty when unclassified.

    Translating rather than copying: a kind name and a role name are different
    words for two of the three kinds, so the kind must be looked up.
    """
    role = role_for_kind(kind) if kind else None
    return {role: True} if role else {}


def parse_coap_uri(uri: str) -> tuple[str, int]:
    """Parse CoAP URI to extract IP address and port.

    Args:
        uri: CoAP URI string (e.g., "coap://192.168.1.100:5683")

    Returns:
        Tuple of (ip_address, port). Returns ("0.0.0.0", 5683) if parsing fails.

    Examples:
        >>> parse_coap_uri("coap://192.168.1.100:5683")
        ('192.168.1.100', 5683)
        >>> parse_coap_uri("coap://10.0.0.1")
        ('10.0.0.1', 5683)
        >>> parse_coap_uri("invalid")
        ('0.0.0.0', 5683)
    """
    if not uri or not isinstance(uri, str):
        return ("0.0.0.0", 5683)  # noqa: S104

    try:
        # Remove coap:// prefix
        uri_without_scheme = uri.replace("coap://", "")

        # Empty after removing prefix - invalid
        if not uri_without_scheme:
            return ("0.0.0.0", 5683)  # noqa: S104

        parts = uri_without_scheme.split(":")

        if len(parts) == 2:
            ip_address = parts[0].strip()
            port = int(parts[1])
            # Basic validation - IP shouldn't be empty
            if not ip_address:
                return ("0.0.0.0", 5683)  # noqa: S104
            return (ip_address, port)
        if len(parts) == 1:
            # URI without port
            ip_address = parts[0].strip()
            # Basic validation - must look like an IP (has dots) or valid hostname
            # Most valid IPs/hostnames contain at least one dot
            if not ip_address or " " in ip_address or "." not in ip_address:
                return ("0.0.0.0", 5683)  # noqa: S104
            return (ip_address, 5683)
    except (ValueError, IndexError, AttributeError):
        pass
    return ("0.0.0.0", 5683)  # noqa: S104


def build_discovered_node_dict(node: Any, node_registry: Any = None) -> dict[str, Any]:
    """Transform a discovered mesh node into discovered-node data.

    Transport details (IP, port, RSSI, last-seen) come from the mesh node
    proxy. Device-role classification comes from the domain ``Node`` looked up
    in ``node_registry`` by MAC: the transport proxy carries no feature data
    (see ``src/mesh/node_proxy.py``), so role is read from ``Node.device_type``
    — the single source of truth. A node absent from the registry (never
    polled) is role-unknown (``device_type=None``).

    Args:
        node: mesh node proxy with mac, uri, rssi, last_response_time, etc.
        node_registry: domain ``NodeRegistry`` for role classification.

    Returns:
        Dictionary with discovered node fields ready for DiscoveredNode schema.
    """
    # Extract IP and port from URI if available
    ip_address = "0.0.0.0"  # noqa: S104
    port = 5683

    if hasattr(node, "uri") and node.uri:
        ip_address, port = parse_coap_uri(node.uri)
    elif hasattr(node, "ip_address"):
        ip_address = node.ip_address

    # Extract timestamp
    last_seen = datetime.now(UTC)
    if hasattr(node, "last_response_time") and node.last_response_time:
        with contextlib.suppress(ValueError, TypeError, OSError):
            last_seen = datetime.fromtimestamp(node.last_response_time, tz=UTC)

    mac = node.mac if hasattr(node, "mac") else "unknown"
    domain_node = node_registry.get(mac) if node_registry is not None else None
    device_type: str | None = domain_node.device_type if domain_node is not None else None

    return {
        "mac_address": mac,
        "ip_address": ip_address,
        "port": port,
        "rssi": getattr(node, "rssi", None),
        "last_seen": last_seen,
        # Derived from `device_type`, not from feature data, so role resolution
        # here stays on the single source this function's docstring names.
        # Discovery therefore reports the classified role only; a node's finer
        # roles surface once it is polled and served through the node schemas.
        #
        # `device_type` is a device KIND, and a kind is not a role name: the
        # two vocabularies may spell one device differently. Using the kind as
        # the key would put a word in this map that no role table has, so the
        # kind is translated (`role_for_kind`) rather than copied, and a test of
        # a kind spelled the same in both cannot catch the mistake.
        "roles": _roles_for_kind(device_type),
        "device_type": device_type,
        "firmware_version": getattr(node, "firmware_version", None),
    }


def sort_discovered_nodes(
    nodes: list[Any],
    sort: str = "last_seen",
    order: str = "desc",
) -> list[Any]:
    """Sort a list of discovered node dicts.

    Args:
        nodes: List of dicts with DiscoveredNode fields.
        sort: Sort field ('last_seen', 'rssi', 'mac_address').
        order: Sort order ('asc' or 'desc').

    Returns:
        New sorted list (does not mutate input).
    """
    reverse = order == "desc"

    if sort == "rssi":
        # None rssi sorts to bottom regardless of order
        def rssi_key(n: dict[str, Any]) -> float:
            val = n.get("rssi")
            if val is None:
                return float("-inf")
            return cast(float, val)

        return sorted(nodes, key=rssi_key, reverse=reverse)

    if sort == "mac_address":
        return sorted(nodes, key=lambda n: n.get("mac_address", ""), reverse=reverse)

    # Default: sort by last_seen
    return sorted(nodes, key=lambda n: n.get("last_seen", ""), reverse=reverse)
