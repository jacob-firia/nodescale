# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Pure functions for the mesh map: joining the mesh onto nodes, and banding links.

No I/O, no external dependencies — safe to unit test in isolation.

Two shapes are built here. ``build_topology_links`` is the original one line per
node to its first parent, coloured by the node's own ``meshRssi``.
``build_mesh_map`` serves the generic graph instead — every node and every edge
of any stack's ``MeshGraph``, each edge banded by ``link_band`` and aged — so
one renderer draws Wi-SUN and Thread alike.
"""

from __future__ import annotations

import logging
import re
from ipaddress import IPv6Address
from typing import TYPE_CHECKING, Any, Literal, Optional, Protocol

from src.core.devices.entities.node_entity import normalize_rssi, rssi_to_percent

if TYPE_CHECKING:
    from collections.abc import Sequence
    from datetime import datetime

log = logging.getLogger(__name__)


class _GraphNode(Protocol):
    """A node of the border router's ``MeshGraph`` (``src.mesh.border_router.contract.NodeRecord``)."""

    @property
    def key(self) -> str: ...
    @property
    def role(self) -> str: ...
    @property
    def addresses(self) -> tuple[str, ...]: ...
    @property
    def eui64(self) -> str | None: ...


class _GraphEdge(Protocol):
    """An edge of the border router's ``MeshGraph`` (``contract.Edge``)."""

    @property
    def src(self) -> str: ...
    @property
    def dst(self) -> str: ...
    @property
    def kind(self) -> str: ...
    @property
    def preference(self) -> int: ...
    @property
    def observed_at(self) -> datetime: ...
    @property
    def source(self) -> str: ...
    @property
    def lq_out(self) -> int | None: ...
    @property
    def lq_in(self) -> int | None: ...
    @property
    def link_margin_db(self) -> float | None: ...
    @property
    def rssi_dbm(self) -> float | None: ...
    @property
    def rssi_out_dbm(self) -> float | None: ...
    @property
    def rssi_in_dbm(self) -> float | None: ...
    @property
    def path_cost(self) -> int | None: ...


class MeshGraphView(Protocol):
    """What the map reads of a ``MeshGraph``.

    Structural, so this rules module needs nothing from the mesh slice: the
    firmware context reads ``_canonicalize_ipv6`` from here, and a runtime
    edge to the border-router contract would put another bounded context on
    its import path.
    """

    @property
    def nodes(self) -> Sequence[_GraphNode]: ...
    @property
    def edges(self) -> Sequence[_GraphEdge]: ...
    @property
    def as_of(self) -> datetime: ...


#: The edge kinds that carry a node's traffic toward the border router
#: (``contract.UPLINK_KINDS``).
_UPLINK_KINDS = frozenset({"parent", "route"})


def _canonicalize_ipv6(addr: str) -> str:
    """Normalize an IPv6 address string to its canonical compressed form.

    Returns the original string unchanged if it is not a valid IPv6 address
    (e.g. a MAC address used in mock mode).
    """
    try:
        return str(IPv6Address(addr))
    except ValueError:
        return addr


GOOD_SIGNAL_PCT = 60
FAIR_SIGNAL_PCT = 35


def classify_rssi(rssi: Optional[int]) -> str:
    """Classify RSSI signal strength into a quality category.

    Bands are percentages of the :func:`rssi_to_percent` curve — 60 and 35 —
    not raw dBm breaks, so this agrees with every console surface, which bands
    the same percent curve. Banding dBm on its own (-65/-80, say) would
    disagree with them by about 13 dB at the boundary that matters, and a node
    at -70 dBm would read "medium" here and green on the map.

    Args:
        rssi: Signal strength in dBm (negative), or None if unavailable.
            The -255 no-reading sentinel is treated as unavailable.

    Returns:
        One of 'good', 'medium', 'poor', or 'unknown'.
    """
    pct = rssi_to_percent(rssi)
    if pct is None:
        return "unknown"
    if pct >= GOOD_SIGNAL_PCT:
        return "good"
    if pct >= FAIR_SIGNAL_PCT:
        return "medium"
    return "poor"


def build_topology_links(
    topology_entries: list[Any],
    nodes: list[Any],
    gateway_position: tuple[Optional[float], Optional[float]],
) -> list[dict[str, Any]]:
    """Join routing graph with node positions and RSSI data.

    Resolves IPv6 addresses to node MAC addresses by extracting
    the MAC-derived portion of the node URI from the node's
    IP address.  All IPv6 addresses are canonicalized before comparison
    to avoid mismatches between compressed and expanded forms.

    Args:
        topology_entries: List of TopologyEntry from topology client.
        nodes: List of node-like objects with attributes:
            device_id (MAC), lat, lng, ip_address, mesh_rssi.
        gateway_position: Tuple of (lat, lng) for the gateway.

    Returns:
        List of dicts representing topology links with positions
        and RSSI data. A topology entry is skipped only when its node
        IPv6 has no matching node; node and parent positions may be
        None and are passed through unchanged.
    """
    # Build lookup: IPv6 → node info (also index by MAC for mock mode)
    ipv6_to_node: dict[str, dict[str, Any]] = {}
    for record in nodes:
        wp_info = {
            "id": getattr(record, "node_id", ""),
            "mac": getattr(record, "device_id", ""),
            "lat": getattr(record, "lat", None),
            "lng": getattr(record, "lng", None),
            "mesh_rssi": getattr(record, "mesh_rssi", None),
        }
        ip = getattr(record, "ip_address", None)
        if ip:
            ipv6_to_node[_canonicalize_ipv6(ip)] = wp_info
        mac = getattr(record, "device_id", None)
        if mac:
            ipv6_to_node[mac] = wp_info

    gw_lat, gw_lng = gateway_position

    if topology_entries:
        log.debug(
            "Topology join: %d entries, %d lookup keys. " "Entry IPv6s: %s | Lookup keys: %s",
            len(topology_entries),
            len(ipv6_to_node),
            [e.node_ipv6 for e in topology_entries[:10]],
            list(ipv6_to_node.keys())[:10],
        )

    links = []
    for entry in topology_entries:
        canon_ipv6 = _canonicalize_ipv6(entry.node_ipv6)
        node_info = ipv6_to_node.get(canon_ipv6)
        if not node_info:
            log.debug(
                "Topology: no node match for node %s (canonical: %s)",
                entry.node_ipv6,
                canon_ipv6,
            )
            continue

        node_lat = node_info["lat"]
        node_lng = node_info["lng"]

        # Determine parent from the PREFERRED (first) parent only.
        #
        # In RPL/Wi-SUN, parent_ipv6_addrs is ordered by preference.
        # The first entry is the primary routing parent; subsequent entries
        # are backup routes.  If the primary parent is the border router
        # (not a commissioned node), the node connects directly to the
        # gateway — we must NOT fall through to backup parents, because
        # those are alternative routes, not the actual mesh hop.
        parent_info = None
        if entry.parent_ipv6_addrs:
            first_parent = _canonicalize_ipv6(entry.parent_ipv6_addrs[0])
            parent_info = ipv6_to_node.get(first_parent)

        if parent_info:
            parent_id = parent_info["id"]
            parent_mac = parent_info["mac"]
            parent_lat = parent_info["lat"]
            parent_lng = parent_info["lng"]
        else:
            # No known node parent — node connects to gateway
            parent_id = None
            parent_mac = None
            parent_lat = gw_lat
            parent_lng = gw_lng

        mesh_rssi = node_info["mesh_rssi"]

        links.append(
            {
                "node_id": node_info["id"],
                "node_mac": node_info["mac"],
                "node_lat": node_lat,
                "node_lng": node_lng,
                "parent_id": parent_id,
                "parent_mac": parent_mac,
                "parent_lat": parent_lat,
                "parent_lng": parent_lng,
                "mesh_rssi": mesh_rssi,
                "rssi_quality": classify_rssi(mesh_rssi),
            }
        )

    return links


# ── The generic mesh map ─────────────────────────────────────────────────────

LinkBand = Literal["good", "fair", "weak", "unknown"]
LinkBandBasis = Literal["margin", "rssi", "lq", "none"]

#: Link-margin band floors, in dB. OpenThread grades a link from its margin the
#: same way — link quality 3 above 20 dB, 2 above 10 dB (``link_quality.cpp``) —
#: so a margin band and a link-quality band say the same thing.
GOOD_MARGIN_DB = 20.0
FAIR_MARGIN_DB = 10.0

#: An edge older than this is drawn as stale. A Thread sweep is reused for up to
#: five minutes and a cached read takes a new one once it is older, so an edge
#: past two sweep intervals is one the mesh has stopped confirming. A Wi-SUN
#: edge is read live and is always zero seconds old.
STALE_EDGE_AFTER_S = 600

_RSSI_BAND: dict[str, LinkBand] = {"good": "good", "medium": "fair", "poor": "weak"}


def link_band(
    *,
    link_margin_db: float | None,
    rssi_dbm: float | None,
    lq_out: int | None,
    lq_in: int | None,
    rssi_calibrated: bool = True,
) -> tuple[LinkBand, LinkBandBasis]:
    """Band a link good / fair / weak from the best measure it carries, and say which.

    Link margin first: it is signal above the receiver's own noise floor, so it
    means the same on a 915 MHz Wi-SUN radio and a 2.4 GHz Thread one. Then
    RSSI, banded on the percent curve — which is how every Wi-SUN link is
    coloured, since its only reading is the node's
    ``meshRssi``. Then link quality (0-3), taking the worse direction. A link with
    none of them is ``unknown``: unmeasured, not weak.

    The percent curve is a 915 MHz calibration. ``rssi_calibrated=False`` says
    the RSSI came from a radio it was not calibrated for (Thread, 2.4 GHz):
    the step is skipped, and the band falls to link quality, which OpenThread
    derives from link margin against the radio's own noise floor.
    """
    if link_margin_db is not None:
        if link_margin_db > GOOD_MARGIN_DB:
            return "good", "margin"
        return ("fair" if link_margin_db > FAIR_MARGIN_DB else "weak"), "margin"
    usable = rssi_dbm if rssi_calibrated else None
    rssi_class = classify_rssi(normalize_rssi(int(usable)) if usable is not None else None)
    if rssi_class != "unknown":
        return _RSSI_BAND[rssi_class], "rssi"
    known = [q for q in (lq_out, lq_in) if q is not None]
    if known:
        worst = min(known)
        return ("good" if worst >= 3 else "fair" if worst == 2 else "weak"), "lq"
    return "unknown", "none"


_NOT_HEX = re.compile(r"[^0-9a-f]")


def _eui64_of_device_id(device_id: str) -> str | None:
    """A device id written as an EUI-64 (any separators), as 16 lowercase hex digits."""
    digits = _NOT_HEX.sub("", device_id.lower())
    return digits if len(digits) == 16 else None


class _NodeIndex:
    """Nodes by canonical IPv6, by device id (the mock keys nodes by MAC) and by EUI-64.

    A node's EUI-64s are its device id's and its link MAC's: a node on
    Thread is known to the mesh by its coprocessor's EUI-64, not its device id
    (``src/mesh/device_links.py``).
    """

    def __init__(self, nodes: list[Any]) -> None:
        self.by_key: dict[str, Any] = {}
        self.by_eui64: dict[str, Any] = {}
        for record in nodes:
            ip = getattr(record, "ip_address", None)
            if ip:
                self.by_key[_canonicalize_ipv6(ip)] = record
            device_id = getattr(record, "device_id", None)
            if device_id:
                self.by_key[device_id] = record
            for mac in (device_id, getattr(record, "link_mac", None)):
                eui64 = _eui64_of_device_id(mac) if mac else None
                if eui64 is not None:
                    self.by_eui64[eui64] = record

    def find(self, node: _GraphNode) -> Any | None:
        for candidate in (*node.addresses, node.key):
            found = self.by_key.get(_canonicalize_ipv6(candidate))
            if found is not None:
                return found
        return self.by_eui64.get(node.eui64) if node.eui64 else None


def build_mesh_map(
    graph: MeshGraphView,
    records: list[Any],
    gateway_position: tuple[Optional[float], Optional[float]],
    *,
    technology: Optional[str],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Serve a ``MeshGraph`` to the map: every node placed, every edge banded and aged.

    Each graph node joins a node record by any of its addresses, its key, or
    its EUI-64 against a device id; the border router sits on the gateway. A graph
    node that joins nothing is still served, unplaced, so an edge to it is not lost
    silently — the map simply cannot draw it.

    An edge is an ``uplink`` when it is its node's preferred route toward the
    border router (a ``parent`` or ``route`` edge of preference 0). An uplink
    takes its node's own ``meshRssi`` when the node has measured one: the node's
    reading of its own uplink, carried in every poll, is both the freshest and
    — per wsbrd, whose routing graph has none — often the only reading there is.

    Each edge also carries RSSI per direction when the stack can tell which end
    heard what (``rssi_out_dbm``: ``dst`` hearing ``src``; ``rssi_in_dbm``:
    ``src`` hearing ``dst``). A Wi-SUN node's ``meshRssi`` is the average of both
    directions, so it fills ``rssi_dbm`` only.

    Args:
        graph: The border router's graph.
        records: Node records with ``node_id``, ``device_id``,
            ``ip_address``, ``lat``, ``lng`` and ``mesh_rssi``.
        gateway_position: The gateway's (lat, lng).
        technology: The mesh stack. On ``"thread"`` an RSSI is served but
            not banded, since the only RSSI curve is Wi-SUN's (see ``link_band``).

    Returns:
        ``(nodes, edges)`` as dicts matching ``MeshMapNode`` / ``MeshMapEdge``.
    """
    index = _NodeIndex(records)
    rssi_calibrated = technology != "thread"
    gw_lat, gw_lng = gateway_position
    joined: dict[str, Any] = {}
    nodes: list[dict[str, Any]] = []
    for node in graph.nodes:
        record = None if node.role == "border_router" else index.find(node)
        joined[node.key] = record
        if node.role == "border_router":
            lat, lng = gw_lat, gw_lng
        else:
            lat, lng = (
                (getattr(record, "lat", None), getattr(record, "lng", None)) if record is not None else (None, None)
            )
        nodes.append(
            {
                "key": node.key,
                "role": node.role,
                "node_id": getattr(record, "node_id", None) if record is not None else None,
                "mac": getattr(record, "device_id", None) if record is not None else None,
                "lat": lat,
                "lng": lng,
            }
        )

    edges: list[dict[str, Any]] = []
    for edge in graph.edges:
        uplink = edge.kind in _UPLINK_KINDS and edge.preference == 0
        rssi = edge.rssi_dbm
        record = joined.get(edge.src)
        # normalize_rssi turns the firmware's -255 "never measured" sentinel
        # into None, so a node that has not measured leaves the border
        # router's reading standing instead of overwriting it with -255.
        own = normalize_rssi(getattr(record, "mesh_rssi", None)) if uplink and record is not None else None
        rssi_in = edge.rssi_in_dbm
        if own is not None:
            rssi = float(own)
            # On Thread the node's meshRssi is its upRssi: how it hears its
            # uplink. On Wi-SUN it averages both directions, so it says
            # nothing about either one.
            if technology == "thread" and rssi_in is None:
                rssi_in = rssi
        band, basis = link_band(
            link_margin_db=edge.link_margin_db,
            rssi_dbm=rssi,
            lq_out=edge.lq_out,
            lq_in=edge.lq_in,
            rssi_calibrated=rssi_calibrated,
        )
        age_s = max(0, int((graph.as_of - edge.observed_at).total_seconds()))
        edges.append(
            {
                "src": edge.src,
                "dst": edge.dst,
                "kind": edge.kind,
                "uplink": uplink,
                "source": edge.source,
                "observed_at": edge.observed_at,
                "age_s": age_s,
                "stale": age_s > STALE_EDGE_AFTER_S,
                "lq_out": edge.lq_out,
                "lq_in": edge.lq_in,
                "link_margin_db": edge.link_margin_db,
                "rssi_dbm": rssi,
                "rssi_out_dbm": edge.rssi_out_dbm,
                "rssi_in_dbm": rssi_in,
                "path_cost": edge.path_cost,
                "quality": band,
                "quality_basis": basis,
            }
        )
    return nodes, edges
