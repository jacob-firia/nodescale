# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Which host interface's prefix holds an address: how a registering node's mesh is told.

Each mesh is reached through its own interface (wsbrd's ``tun0``, ot-daemon's
``wpan0``), and each interface carries the mesh's prefix: Wi-SUN's
``ipv6_prefix`` and Thread's mesh-local prefix. A node registers from an
address in its mesh's prefix, so the interface whose addresses share that
prefix names the mesh. Read from ``/proc/net/if_inet6`` at each registration:
an interface can come and go with its border router, and registrations are
rare.
"""

from __future__ import annotations

import ipaddress
import logging
import socket
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Mapping

log = logging.getLogger(__name__)

IF_INET6 = Path("/proc/net/if_inet6")

# /proc/net/if_inet6 scope values that are not on-link: link-local (0x20) and
# host (0x10) addresses say nothing about which mesh a node is on.
_LINK_OR_HOST_SCOPES = frozenset({0x10, 0x20})


def interface_networks(path: Path = IF_INET6) -> dict[str, list[ipaddress.IPv6Network]]:
    """Each interface's routable prefixes, from ``/proc/net/if_inet6``.

    A line is ``address ifindex prefixlen scope flags name``, the address as 32
    hex digits. An unreadable file is no interfaces.
    """
    try:
        text = path.read_text(encoding="ascii")
    except OSError:
        log.warning("Cannot read %s; no mesh can be told by prefix", path)
        return {}
    networks: dict[str, list[ipaddress.IPv6Network]] = {}
    for line in text.splitlines():
        fields = line.split()
        if len(fields) != 6:
            continue
        hex_address, _ifindex, prefix_len, scope, _flags, name = fields
        if int(scope, 16) in _LINK_OR_HOST_SCOPES:
            continue
        address = ipaddress.IPv6Address(int(hex_address, 16))
        networks.setdefault(name, []).append(ipaddress.IPv6Network((address, int(prefix_len, 16)), strict=False))
    return networks


def mesh_by_prefix(address: str, interfaces: Mapping[str, str], path: Path = IF_INET6) -> str | None:
    """The mesh whose interface carries a prefix holding ``address``, or ``None``.

    Args:
        address: The registering node's address.
        interfaces: Mesh id to the interface it is reached through.
        path: The ``if_inet6`` table to read.
    """
    try:
        node = ipaddress.IPv6Address(address)
    except ValueError:
        return None
    networks = interface_networks(path)
    for mesh_id, interface in interfaces.items():
        if any(node in network for network in networks.get(interface, ())):
            return mesh_id
    return None


def source_in_meshes(
    source: tuple[Any, ...],
    interfaces: Iterable[str],
    path: Path = IF_INET6,
    interface_of: Callable[[int], str] = socket.if_indextoname,
) -> bool:
    """Whether a datagram from ``source`` came from one of the gateway's meshes.

    The mesh ports listen on the host's other interfaces too, so a host on the
    LAN can send a registration, and a registration moves a node's record to
    the address it came from: its readings would then be the sender's. Only a
    node on a mesh may register.

    A source that carries a scope id came from a link-local address, which says
    nothing about where it is: it counts only when that scope's interface is a
    mesh's. Any other source counts when a prefix of a mesh's interface holds
    it.

    Args:
        source: The datagram's source, ``(address, port[, flowinfo, scope_id])``.
        interfaces: The interfaces the meshes are reached through.
        path: The ``if_inet6`` table to read.
        interface_of: Names the interface of a scope id.
    """
    names = set(interfaces)
    scope_id = source[3] if len(source) > 3 else 0
    if scope_id:
        try:
            return interface_of(scope_id) in names
        except OSError:
            return False
    try:
        address = ipaddress.IPv6Address(str(source[0]).split("%", 1)[0])
    except ValueError:
        return False
    if address.is_link_local:
        return False
    networks = interface_networks(path)
    return any(address in network for name in names for network in networks.get(name, ()))
