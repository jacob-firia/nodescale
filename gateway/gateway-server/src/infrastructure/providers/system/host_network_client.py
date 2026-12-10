# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Reads host network configuration from the kernel.

Every container in the deployment runs `network_mode: host`, so psutil and /proc
report the real host interfaces and routes with no extra privileges. DNS is the
exception — see `_resolver_sources`.
"""

import ipaddress
import logging
import socket
import struct
from pathlib import Path
from typing import Optional

import psutil

from src.core.system.schemas.host_network import DnsConfig, HostNetworkConfig, NetworkInterface

log = logging.getLogger(__name__)

_PROC_ROUTE = Path("/proc/net/route")
_RTF_GATEWAY = 0x2

# Docker gives a container its own /etc/resolv.conf, so the host's resolver config
# has to be bind-mounted in.
#
# The assembled resolv.conf is the source of truth, NOT the per-interface fragments
# under /run/resolvconf/interfaces. openresolv supports an *exclusive* subscriber,
# and Tailscale registers as one: on a Tailscale-managed gateway the assembled file
# holds only MagicDNS, while eth0's DHCP fragments still sit on disk, suppressed.
# Reading the fragments would list nameservers the resolver is deliberately not
# using — actively misleading on a panel whose job is to answer "what DNS is this
# box using?". The fragments are only a last-resort fallback.
#
# The unprefixed paths let a dev machine outside a container still report something
# real.
_HOST_RESOLV_CONF = Path("/host/etc/resolv.conf")
_LOCAL_RESOLV_CONF = Path("/etc/resolv.conf")
_HOST_RESOLVCONF_DIR = Path("/host/run/resolvconf/interfaces")
_LOCAL_RESOLVCONF_DIR = Path("/run/resolvconf/interfaces")


def _prefix_length(netmask: str) -> Optional[int]:
    """Count the set bits in a dotted-quad or colon-hex netmask."""
    try:
        return int(ipaddress.ip_address(netmask)).bit_count()
    except ValueError:
        return None


def _to_cidr(address: str, netmask: Optional[str]) -> str:
    """Render an address as CIDR, dropping any IPv6 zone suffix."""
    address = address.split("%")[0]
    if not netmask:
        return address
    prefix = _prefix_length(netmask)
    return f"{address}/{prefix}" if prefix is not None else address


def _read_default_route() -> tuple[Optional[str], Optional[str]]:
    """Return (next-hop, interface) for the lowest-metric IPv4 default route."""
    try:
        lines = _PROC_ROUTE.read_text().splitlines()[1:]
    except OSError as e:
        log.warning("Cannot read %s: %s", _PROC_ROUTE, e)
        return None, None

    best: Optional[tuple[int, str, str]] = None
    for line in lines:
        fields = line.split()
        if len(fields) < 8:
            continue
        iface, destination, gateway = fields[0], fields[1], fields[2]
        if destination != "00000000":
            continue
        try:
            flags = int(fields[3], 16)
            metric = int(fields[6])
            if not flags & _RTF_GATEWAY:
                continue
            # /proc/net/route holds the address little-endian, as ASCII hex.
            packed = struct.unpack("<I", bytes.fromhex(gateway))[0]
            next_hop = str(ipaddress.IPv4Address(packed))
        except (ValueError, struct.error):
            continue
        if best is None or metric < best[0]:
            best = (metric, next_hop, iface)

    if best is None:
        return None, None
    return best[1], best[2]


def _resolver_sources() -> list[Path]:
    """Resolver files to parse, most authoritative first.

    The assembled resolv.conf wins; per-interface fragments are a fallback for a
    host that has no assembled file mounted in. See the module comment for why the
    ordering matters.
    """
    for assembled in (_HOST_RESOLV_CONF, _LOCAL_RESOLV_CONF):
        if assembled.is_file():
            return [assembled]
    for directory in (_HOST_RESOLVCONF_DIR, _LOCAL_RESOLVCONF_DIR):
        if directory.is_dir():
            fragments = sorted(p for p in directory.iterdir() if p.is_file())
            if fragments:
                return fragments
    return []


def _read_dns() -> DnsConfig:
    """Parse nameservers and search domains, preserving order and de-duplicating."""
    nameservers: list[str] = []
    search_domains: list[str] = []

    for path in _resolver_sources():
        try:
            content = path.read_text()
        except OSError as e:
            log.warning("Cannot read %s: %s", path, e)
            continue
        for raw in content.splitlines():
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            keyword, _, rest = line.partition(" ")
            values = rest.split()
            if keyword == "nameserver":
                nameservers.extend(v for v in values if v not in nameservers)
            elif keyword in ("search", "domain"):
                search_domains.extend(v for v in values if v not in search_domains)

    return DnsConfig(nameservers=nameservers, search_domains=search_domains)


class HostNetworkClient:
    """Host interfaces, routing, and resolver configuration."""

    def read(self) -> HostNetworkConfig:
        """Read the current host network configuration.

        Degrades to empty collections rather than raising — this feeds a status
        panel, and a partial answer beats a 500.
        """
        default_gateway, default_iface = _read_default_route()

        interfaces: list[NetworkInterface] = []
        try:
            stats = psutil.net_if_stats()
            addresses = psutil.net_if_addrs()
        except Exception as e:  # noqa: BLE001
            log.warning("Cannot enumerate host interfaces: %s", e)
        else:
            # Union of both maps: net_if_addrs omits interfaces with no address,
            # and an interface that is down (wlan0 on an unprovisioned gateway) is
            # exactly what an operator is looking for on this panel.
            for name in sorted(set(stats) | set(addresses)):
                ipv4: list[str] = []
                ipv6: list[str] = []
                mac: Optional[str] = None
                for addr in addresses.get(name, []):
                    if addr.family == socket.AF_INET:
                        ipv4.append(_to_cidr(addr.address, addr.netmask))
                    elif addr.family == socket.AF_INET6:
                        ipv6.append(_to_cidr(addr.address, addr.netmask))
                    elif addr.family == psutil.AF_LINK:
                        mac = addr.address
                stat = stats.get(name)
                interfaces.append(
                    NetworkInterface(
                        name=name,
                        is_up=bool(stat.isup) if stat else False,
                        mac=mac,
                        mtu=stat.mtu if stat else None,
                        ipv4_addresses=ipv4,
                        ipv6_addresses=ipv6,
                        carries_default_route=name == default_iface,
                    )
                )

        return HostNetworkConfig(
            hostname=socket.gethostname(),
            interfaces=interfaces,
            default_gateway=default_gateway,
            dns=_read_dns(),
        )
