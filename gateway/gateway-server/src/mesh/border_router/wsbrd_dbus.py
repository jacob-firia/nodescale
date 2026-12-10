# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""wsbrd over D-Bus: one system-bus session, its reader and its control commands.

wsbrd answers on ``com.silabs.Wisun.BorderRouter``. Everything the gateway asks
it goes through one ``WsbrdBus``, which the wsbrd adapter builds and hands to
both clients here:

* ``DBusTopologyClient`` *reads*: the routing graph, the routed nodes with their
  MACs, the TxDuration counter and the running network name and size. A read
  that fails degrades (an empty graph, ``None``), because a poll must not stop
  on a border router that is restarting.
* ``DBusBorderRouterControlClient`` *commands*: the PAN-version and DODAG-version
  bumps. A command that fails says so in its status dict, so an operator sees it.

The interface is introspected on every call, as dbus-fast builds a proxy from
introspection: a wsbrd restarted on another version exposes its own set of
properties, and a cached proxy would keep the old one's.
"""

from __future__ import annotations

import asyncio
import ipaddress
import logging
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from src.mesh.border_router.contract import RoutedNode, TopologyEntry
from src.mesh.border_router_control import BorderRouterControlClient
from src.mesh.topology_client import TopologyClient

if TYPE_CHECKING:
    from src.mesh.border_router.contract import TopologyMode

log = logging.getLogger(__name__)

_DEST = "com.silabs.Wisun.BorderRouter"
_OBJECT_PATH = "/com/silabs/Wisun/BorderRouter"
_INTERFACE = "com.silabs.Wisun.BorderRouter"

# Standard Wi-SUN payload-IE slot. Inserting this IE with empty content and an
# empty frame-type list forces wsbrd to regenerate its PAN configuration (which
# bumps the PAN Version nodes act on) without broadcasting any data.
_PAN_BUMP_FRAME_TYPE = 1
_PAN_BUMP_IE_ID = 0x49


class WsbrdBus:
    """The gateway's one system-bus connection to wsbrd, opened on first use."""

    def __init__(self) -> None:
        self._bus: Any = None

    async def interface(self) -> Any:
        """Connect (once) and return the border-router D-Bus interface proxy."""
        from dbus_fast import BusType
        from dbus_fast.aio import MessageBus

        if self._bus is None:
            self._bus = await MessageBus(bus_type=BusType.SYSTEM).connect()

        introspection = await self._bus.introspect(_DEST, _OBJECT_PATH)
        proxy = self._bus.get_proxy_object(_DEST, _OBJECT_PATH, introspection)
        return proxy.get_interface(_INTERFACE)

    def close(self) -> None:
        """Disconnect; the next call connects again."""
        if self._bus:
            self._bus.disconnect()
            self._bus = None


def _mac_from_wsbrd_ipv6(addr: str) -> str:
    """The node MAC that wsbrd's DHCPv6 server built this address from.

    wsbrd hands each node ``prefix + modified EUI-64``: the interface identifier
    is the node's EUI-64 with the universal/local bit flipped (RFC 4291 App. A),
    so ``fd12:3456::200:5eef:1000:d`` is ``00:00:5E:EF:10:00:00:0D``. The
    result is formatted the way the firmware writes its MAC into a registration
    datagram, so it keys the same entry in the gateway's registry.
    """
    iid = bytearray(ipaddress.IPv6Address(addr).packed[8:])
    iid[0] ^= 0x02
    return ":".join(f"{b:02X}" for b in iid)


@dataclass(frozen=True)
class WisunRunningValues:
    """The Wi-SUN network name and size the running wsbrd is using.

    Either may be None when this wsbrd does not expose that property. ``size``
    is wsbrd's full name for it (``"MEDIUM"``, never ``"M"``).
    """

    network_name: str | None
    size: str | None


class DBusTopologyClient(TopologyClient):
    """Reads wsbrd's routing graph, routed nodes, TxDuration and running name and size.

    Every read returns an empty or ``None`` answer when D-Bus or wsbrd is
    unavailable.
    """

    def __init__(self, bus: WsbrdBus) -> None:
        self._bus = bus
        self._rcp_api_version_logged = False

    async def _iface(self) -> Any:
        return await self._bus.interface()

    async def get_routing_graph(self, mode: TopologyMode = "cached") -> list[TopologyEntry]:  # noqa: ARG002 — always passive
        """Read routing graph from D-Bus.

        Returns empty list if D-Bus is unavailable or if the
        border router service is not running.
        """
        try:
            iface = await self._iface()
            routing_graph = await iface.get_routing_graph()

            await self._log_rcp_api_version_once()

            # RoutingGraph D-Bus type is a(aybaay):
            #   field[0]: bytes  — 16-byte IPv6 address
            #   field[1]: bool   — wsbrd's RPL "external" flag, which it
            #                      documents as "is LFN". Not the same thing on
            #                      v2.10 — see TopologyEntry.
            #   field[2]: list[bytes] — parent IPv6 addresses (raw bytes)
            entries = []
            for node in routing_graph:
                ipv6 = str(ipaddress.IPv6Address(bytes(node[0])))
                is_leaf = node[1]
                parents = [str(ipaddress.IPv6Address(bytes(p))) for p in node[2]]
                entries.append(
                    TopologyEntry(
                        node_ipv6=ipv6,
                        is_leaf=is_leaf,
                        parent_ipv6_addrs=parents,
                    )
                )

        except Exception as e:  # noqa: BLE001
            log.warning("D-Bus topology unavailable: %s", e)
            return []

        else:
            return entries

    async def get_routed_nodes(self) -> list[RoutedNode]:
        """Every parented entry in wsbrd's routing graph, with its MAC.

        The border router is the only parentless entry, so it is skipped. An
        entry is not proof of a downward route — a connecting router is listed
        before its DAO arrives (see ``TopologyEntry``) — so a caller treats
        these as nodes that exist, not nodes that answer.
        """
        return [
            RoutedNode(mac=_mac_from_wsbrd_ipv6(entry.node_ipv6), ipv6=entry.node_ipv6)
            for entry in await self.get_routing_graph()
            if entry.parent_ipv6_addrs
        ]

    async def _read_rcp_api_version(self) -> tuple[int, int, int] | None:
        """Read the RcpApiVersion property, or ``None`` if it is not there.

        wsbrd v2.10 has this property and v2.7 does not, and dbus-fast builds
        its proxy from introspection, so on v2.7 the getter does not exist at
        all — an ``AttributeError``, not a D-Bus error. Both versions are
        supported, so absence here is expected, not a fault.
        """
        try:
            iface = await self._iface()
            major, minor, patch = await iface.get_rcp_api_version()
        except Exception as e:  # noqa: BLE001
            log.debug("D-Bus RcpApiVersion unavailable: %s", e)
            return None
        else:
            return (int(major), int(minor), int(patch))

    async def _log_rcp_api_version_once(self) -> None:
        """Log the RCP's HIF API version the first time it can be read.

        Which RCP firmware a gateway runs is otherwise invisible from here: it
        is a part flashed by hand, with no OTA path. Expect 2.13.1 from an
        RCP built on vendor SDK 2025.6.3 and 2.20.1 from a 2026.6.1 one, so this line
        is how a log says which RCP firmware a gateway runs. Once per
        connection, not per poll.
        """
        if self._rcp_api_version_logged:
            return
        # Set before the read, not after: a wsbrd too old to expose the property
        # will never grow it on this connection, so retrying every poll would
        # only repeat a debug line. close() clears the flag with the bus, so a
        # reconnect logs again.
        self._rcp_api_version_logged = True
        version = await self._read_rcp_api_version()
        if version is not None:
            log.info("RCP HIF API version %d.%d.%d", *version)

    async def get_tx_duration(self) -> int | None:
        """Read the BR TxDuration property; None when D-Bus is unavailable.

        Debug-level on failure (unlike the routing-graph warning) because the
        TX-wedge detector polls this every few seconds — a down wsbrd would
        otherwise flood the log.
        """
        try:
            iface = await self._iface()
            return int(await iface.get_tx_duration())
        except Exception as e:  # noqa: BLE001
            log.debug("D-Bus TxDuration unavailable: %s", e)
            return None

    async def get_wisun_running_values(self, timeout_s: float = 2.0) -> WisunRunningValues | None:
        """Read ``WisunNetworkName`` and ``WisunSize`` through one interface fetch.

        wsbrd reads its config file only when it starts, so these are what the
        mesh is actually using, as opposed to what the file now says. The name
        arrives already decoded (no ``\\xNN`` escapes). wsbrd registers on
        D-Bus only after its config and storage checks pass, so a wsbrd that
        refused to start -- a name its storage was not written under, say --
        has no D-Bus service at all, and this returns None.

        Bounded by ``timeout_s`` because an operator's page load waits on it,
        and the D-Bus calls themselves have no timeout: a wedged wsbrd would
        otherwise hold the request open. Any failure is None, logged at debug;
        a property this wsbrd does not expose is None on its own.
        """
        try:
            return await asyncio.wait_for(self._read_wisun_running_values(), timeout=timeout_s)
        except Exception as e:  # noqa: BLE001
            log.debug("D-Bus WisunNetworkName/WisunSize unavailable: %r", e)
            return None

    async def _read_wisun_running_values(self) -> WisunRunningValues:
        iface = await self._iface()
        name = await iface.get_wisun_network_name()
        # dbus-fast builds the proxy from introspection, so a property this
        # wsbrd does not have is a missing attribute, not a D-Bus error.
        get_size = getattr(iface, "get_wisun_size", None)
        size = await get_size() if get_size is not None else None
        return WisunRunningValues(
            network_name=str(name) if name is not None else None,
            size=str(size) if size is not None else None,
        )

    async def close(self) -> None:
        """Disconnect from D-Bus."""
        self._bus.close()
        self._rcp_api_version_logged = False


class DBusBorderRouterControlClient(BorderRouterControlClient):
    """Issues wsbrd control commands over D-Bus.

    Command failures are returned as a ``status="failed"`` dict so callers can
    react; they are never silently swallowed.
    """

    def __init__(self, bus: WsbrdBus) -> None:
        self._bus = bus

    async def _iface(self) -> Any:
        return await self._bus.interface()

    async def increment_pan_version(self) -> dict[str, Any]:
        """Insert an empty standard custom IE to bump the PAN Version."""
        try:
            iface = await self._iface()
            # Empty content/frame arrays: no data is broadcast, but the PAN
            # config (and thus PAN Version) is regenerated.
            await iface.call_ie_custom_insert(_PAN_BUMP_FRAME_TYPE, _PAN_BUMP_IE_ID, [], [])
        except Exception as e:  # noqa: BLE001
            log.warning("PAN version increment failed: %s", e)
            return {"status": "failed", "message": str(e)}
        else:
            return {"status": "success", "message": "PAN version increment requested"}

    async def increment_rpl_dodag_version(self) -> dict[str, Any]:
        """Bump the RPL DODAG version to trigger a global routing-tree repair."""
        try:
            iface = await self._iface()
            await iface.call_increment_rpl_dodag_version_number()
        except Exception as e:  # noqa: BLE001
            log.warning("RPL DODAG version increment failed: %s", e)
            return {"status": "failed", "message": str(e)}
        else:
            return {"status": "success", "message": "RPL DODAG version increment requested"}

    async def close(self) -> None:
        """Disconnect from D-Bus."""
        self._bus.close()
