# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""A Thread node's own report of where it sits in the mesh.

A Thread node that carries the ``thrdnet`` feature set reports, on every poll,
its RLOC16, extended address and role, the neighbour it sends gateway-bound
traffic through, and what it measures over that link (average RSSI, link
margin) and beyond it (path cost). The gateway's ``ot-ctl`` tables only see
links the gateway is itself on, and a sweep is minutes old and costs airtime,
so this report is the freshest word on a node's uplink — and the only one
carrying a link margin. ``ot_topology.build_mesh_graph`` merges it.

The report arrives in the node's twin like any other feature set; this module
turns one twin into a ``NodeUplinkReport``, applying the sentinels the node
uses for readings it does not have.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any, Literal, Protocol

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping

#: The node's Thread device role (``otDeviceRole``).
ThreadRole = Literal["disabled", "detached", "child", "router", "leader"]

#: ``thrdnet.role`` values, as the node encodes them.
_ROLES: dict[int, ThreadRole] = {0: "disabled", 1: "detached", 2: "child", 3: "router", 4: "leader"}
#: The roles in which a node is attached and so has an uplink worth reading.
ATTACHED_ROLES: frozenset[ThreadRole] = frozenset({"child", "router", "leader"})

# The node's sentinels for readings it does not have (``features_core.THRDNET_*``).
_RLOC16_NONE = 0xFFFE
_UNKNOWN = 255
_RSSI_NONE = -255

_HEX16 = re.compile(r"[0-9a-f]{16}")


@dataclass(frozen=True)
class NodeUplinkReport:
    """What one node said about its own place in the mesh.

    Attributes:
        eui64: The node's EUI-64 (16 lowercase hex digits) — the identity it
            registered with.
        rloc16: Its RLOC16 when it reported.
        ext_addr: Its extended address when it reported (16 lowercase hex).
        role: Its device role.
        up_rloc16: Its uplink's RLOC16 — a child's parent, a router's next hop
            toward the border router — or ``None`` when it has none.
        up_ext_addr: The uplink's extended address, when known.
        path_cost: Its route cost to the border router, in Thread's units,
            when known.
        rssi_dbm: Average RSSI it hears from its uplink, when measured.
        link_margin_db: Link margin over its uplink, when measured.
        observed_at: When the gateway last heard from the node — the report is
            as fresh as the last poll that carried it.
    """

    eui64: str
    rloc16: int
    ext_addr: str
    role: ThreadRole
    up_rloc16: int | None
    up_ext_addr: str | None
    path_cost: int | None
    rssi_dbm: float | None
    link_margin_db: float | None
    observed_at: datetime


def eui64_of_device_id(device_id: str) -> str | None:
    """A registry device ID (``18:B4:30:…``, any case or separator) as 16 lowercase hex, else ``None``."""
    digits = re.sub(r"[:\-.]", "", device_id).lower()
    return digits if _HEX16.fullmatch(digits) else None


def _ext(value: object) -> str | None:
    return f"{value:016x}" if isinstance(value, int) and 0 < value < 1 << 64 else None


def _byte(value: object) -> int | None:
    return value if isinstance(value, int) and 0 <= value < _UNKNOWN else None


def uplink_report_from_twin(
    device_id: str,
    thrdnet: Mapping[str, object] | None,
    last_seen_unix_s: float | None,
) -> NodeUplinkReport | None:
    """The node's uplink report, from its twin's ``thrdnet`` properties; ``None`` if it holds none.

    Args:
        device_id: The node's registry ID (its EUI-64, as a MAC string).
        thrdnet: The twin's ``thrdnet`` feature-set values, or ``None`` when the
            node never reported them.
        last_seen_unix_s: When the gateway last heard from the node.
    """
    eui64 = eui64_of_device_id(device_id)
    if eui64 is None or thrdnet is None or last_seen_unix_s is None:
        return None
    rloc16 = thrdnet.get("rloc16")
    ext_addr = _ext(thrdnet.get("extAddr"))
    role_code = thrdnet.get("role")
    role = _ROLES.get(role_code) if isinstance(role_code, int) else None
    if not isinstance(rloc16, int) or rloc16 == _RLOC16_NONE or ext_addr is None or role is None:
        return None
    up_rloc16 = thrdnet.get("upRloc16")
    rssi = thrdnet.get("upRssi")
    margin = _byte(thrdnet.get("upMargin"))
    return NodeUplinkReport(
        eui64=eui64,
        rloc16=rloc16,
        ext_addr=ext_addr,
        role=role,
        up_rloc16=up_rloc16 if isinstance(up_rloc16, int) and up_rloc16 != _RLOC16_NONE else None,
        up_ext_addr=_ext(thrdnet.get("upExtAddr")),
        path_cost=_byte(thrdnet.get("pathCost")),
        rssi_dbm=float(rssi) if isinstance(rssi, int) and _RSSI_NONE < rssi <= 0 else None,
        link_margin_db=float(margin) if margin is not None else None,
        observed_at=datetime.fromtimestamp(last_seen_unix_s, tz=UTC),
    )


class _Connectivity(Protocol):
    last_seen: float | None


class ReportingNode(Protocol):
    """What this module reads of a registered node (``core.devices.node_domain.Node``)."""

    @property
    def device_id(self) -> str: ...

    @property
    def connectivity(self) -> _Connectivity: ...

    def get_feature_data(self, feature_name: str) -> dict[str, Any] | None: ...


def uplink_reports_from_nodes(nodes: Iterable[ReportingNode]) -> tuple[NodeUplinkReport, ...]:
    """The uplink report of every node whose twin holds one; nodes without ``thrdnet`` give none."""
    reports = (
        uplink_report_from_twin(node.device_id, node.get_feature_data("thrdnet"), node.connectivity.last_seen)
        for node in nodes
    )
    return tuple(report for report in reports if report is not None)
