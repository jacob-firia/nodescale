# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Parsers for OpenThread CLI output, as ``ot-ctl`` returns it.

Each function takes the output lines of one command (``OtCtlResponse.lines``:
no prompt, no line endings, no closing ``Done``) and returns plain data. They
are pure, so the fixtures under ``tests/unit/mesh/border_router/ot_fixtures/``
(output captured from a running ``ot-daemon``) pin them.

The formats come from OpenThread's CLI sources, cited per function against the
pinned release (``src/cli/cli.cpp``, ``cli_mesh_diag.cpp``, ``cli_dataset.cpp``,
``cli_utils.cpp``). Tables are read by their header titles rather than by
column position: the columns have changed across releases (the child table
gained ``Suprvsn``, the neighbor table ``LQ In`` and ``Version``), and a
header-keyed reader survives that where a positional one silently shifts.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable

#: A Thread router ID is the top six bits of its RLOC16; 63 means "none".
INVALID_ROUTER_ID = 63

_HEX16 = re.compile(r"^[0-9a-fA-F]{16}$")
_HEX_BYTES = re.compile(r"^(?:[0-9a-fA-F]{2})+$")


class OtParseError(ValueError):
    """The output was not in the shape the command produces."""


def router_id_of(rloc16: int) -> int:
    """The router ID an RLOC16 belongs to (its own for a router, its parent's for a child)."""
    return rloc16 >> 10


def is_router_rloc16(rloc16: int) -> bool:
    """A router's RLOC16 has a zero child ID."""
    return (rloc16 & 0x1FF) == 0


def _single(lines: tuple[str, ...] | list[str], what: str) -> str:
    values = [line.strip() for line in lines if line.strip()]
    if len(values) != 1:
        raise OtParseError(f"{what}: expected one line, got {values!r}")
    return values[0]


def _hex64(value: str, what: str) -> str:
    value = value.strip()
    if not _HEX16.match(value):
        raise OtParseError(f"{what}: not 16 hex digits: {value!r}")
    return value.lower()


def parse_state(lines: tuple[str, ...] | list[str]) -> str:
    """``state``: one of disabled, detached, child, router, leader."""
    return _single(lines, "state")


def parse_rloc16(lines: tuple[str, ...] | list[str]) -> int:
    """``rloc16``: printed as four hex digits (``cli.cpp``, ``%04x``)."""
    value = _single(lines, "rloc16")
    try:
        return int(value, 16)
    except ValueError as exc:
        raise OtParseError(f"rloc16: not hex: {value!r}") from exc


def parse_hex64(lines: tuple[str, ...] | list[str], what: str) -> str:
    """``extaddr`` / ``eui64``: 16 hex digits, lower-cased here."""
    return _hex64(_single(lines, what), what)


def parse_ipaddrs(lines: tuple[str, ...] | list[str]) -> list[str]:
    """``ipaddr`` / ``ipaddr mleid``: one address per line."""
    return [line.strip() for line in lines if line.strip()]


#: Dataset keys that are secrets. They are dropped at parse time so they can
#: never reach a log line, an API response or a status page.
_DATASET_SECRETS = frozenset({"Network Key", "PSKc"})


def parse_dataset(lines: tuple[str, ...] | list[str]) -> dict[str, str]:
    """``dataset active``: ``Title: value`` lines (``cli_dataset.cpp``), secrets removed."""
    dataset: dict[str, str] = {}
    for line in lines:
        title, sep, value = line.partition(":")
        if not sep:
            continue
        title = title.strip()
        if title in _DATASET_SECRETS:
            continue
        dataset[title] = value.strip()
    return dataset


def parse_table(lines: tuple[str, ...] | list[str]) -> list[dict[str, str]]:
    """A CLI table (``Utils::OutputTableHeader`` in ``cli_utils.cpp``) as rows keyed by title.

    The first ``|``-line is the header, a ``+``-line separates it, every later
    ``|``-line is a row.
    """
    header: list[str] | None = None
    rows: list[dict[str, str]] = []
    for line in lines:
        text = line.strip()
        if not text.startswith("|"):
            continue
        cells = [cell.strip() for cell in text.strip("|").split("|")]
        if header is None:
            header = cells
            continue
        if len(cells) != len(header):
            raise OtParseError(f"table row has {len(cells)} cells, header has {len(header)}: {line!r}")
        rows.append(dict(zip(header, cells, strict=True)))
    return rows


def _int(row: dict[str, str], key: str, *, base: int = 10) -> int:
    try:
        return int(row[key], base)
    except KeyError as exc:
        raise OtParseError(f"table has no {key!r} column: {sorted(row)}") from exc
    except ValueError as exc:
        raise OtParseError(f"{key}: not a number: {row[key]!r}") from exc


def _flag(row: dict[str, str], key: str) -> bool:
    return row.get(key, "0").strip() == "1"


@dataclass(frozen=True)
class RouterRow:
    """One row of ``router table`` — this device's view of a router (``cli.cpp``).

    ``next_hop`` is the router ID of the next hop toward it, ``None`` when there
    is no multi-hop route (it is this device, a direct neighbour, or
    unreachable). ``link`` is whether this device has a direct link to it.
    """

    router_id: int
    rloc16: int
    next_hop: int | None
    path_cost: int
    lq_in: int
    lq_out: int
    age: int
    ext_addr: str
    link: bool


def parse_router_table(lines: tuple[str, ...] | list[str]) -> list[RouterRow]:
    rows = []
    for row in parse_table(lines):
        next_hop = _int(row, "Next Hop")
        rows.append(
            RouterRow(
                router_id=_int(row, "ID"),
                rloc16=_int(row, "RLOC16", base=16),
                next_hop=None if next_hop == INVALID_ROUTER_ID else next_hop,
                path_cost=_int(row, "Path Cost"),
                lq_in=_int(row, "LQ In"),
                lq_out=_int(row, "LQ Out"),
                age=_int(row, "Age"),
                ext_addr=_hex64(row["Extended MAC"], "router ext addr"),
                link=_flag(row, "Link"),
            )
        )
    return rows


@dataclass(frozen=True)
class ChildRow:
    """One row of ``child table`` — a child attached to this device (``cli.cpp``)."""

    child_id: int
    rloc16: int
    timeout: int
    age: int
    lq_in: int
    rx_on_when_idle: bool
    full_thread_device: bool
    ext_addr: str


def parse_child_table(lines: tuple[str, ...] | list[str]) -> list[ChildRow]:
    return [
        ChildRow(
            child_id=_int(row, "ID"),
            rloc16=_int(row, "RLOC16", base=16),
            timeout=_int(row, "Timeout"),
            age=_int(row, "Age"),
            lq_in=_int(row, "LQ In"),
            rx_on_when_idle=_flag(row, "R"),
            full_thread_device=_flag(row, "D"),
            ext_addr=_hex64(row["Extended MAC"], "child ext addr"),
        )
        for row in parse_table(lines)
    ]


@dataclass(frozen=True)
class NeighborRow:
    """One row of ``neighbor table`` (``cli.cpp``): a router (``R``) or child (``C``) this device hears."""

    is_child: bool
    rloc16: int
    age: int
    avg_rssi: int
    last_rssi: int
    ext_addr: str


def parse_neighbor_table(lines: tuple[str, ...] | list[str]) -> list[NeighborRow]:
    return [
        NeighborRow(
            is_child=row.get("Role", "").strip() == "C",
            rloc16=_int(row, "RLOC16", base=16),
            age=_int(row, "Age"),
            avg_rssi=_int(row, "Avg RSSI"),
            last_rssi=_int(row, "Last RSSI"),
            ext_addr=_hex64(row["Extended MAC"], "neighbor ext addr"),
        )
        for row in parse_table(lines)
    ]


@dataclass(frozen=True)
class MeshDiagChild:
    """A child in ``meshdiag topology children`` (``cli_mesh_diag.cpp``).

    ``lq`` is the parent's incoming link quality from it, 0 when unknown.
    ``mode`` holds ``r`` (radio always on), ``d`` (full Thread device) and
    ``n`` (full network data), or ``-``.
    """

    rloc16: int
    lq: int
    mode: str
    is_self: bool = False


@dataclass(frozen=True)
class MeshDiagRouter:
    """A router in ``meshdiag topology`` (``cli_mesh_diag.cpp``).

    ``links`` maps each router ID this router hears to the link quality (1-3)
    of that incoming link.
    """

    router_id: int
    rloc16: int
    ext_addr: str
    version: int | None
    is_self: bool
    is_leader: bool
    is_border_router: bool
    links: dict[int, int] = field(default_factory=dict)
    ip6_addrs: tuple[str, ...] = ()
    children: tuple[MeshDiagChild, ...] = ()


_MD_ROUTER = re.compile(r"^id:(\d+) rloc16:0x([0-9a-fA-F]{4}) ext-addr:([0-9a-fA-F]{16})(?: ver:(\d+))?(.*)$")
_MD_LINKS = re.compile(r"^([123])-links:\{([\d ]*)\}$")
_MD_CHILD = re.compile(r"^rloc16:0x([0-9a-fA-F]{4}) lq:(\d+), mode:(\S+)(.*)$")


class _MeshDiagBuilder:
    """Accumulates one router block of ``meshdiag topology`` at a time."""

    def __init__(self) -> None:
        self.routers: list[MeshDiagRouter] = []
        self._router: dict[str, object] | None = None
        self._links: dict[int, int] = {}
        self._ip6: list[str] = []
        self._children: list[MeshDiagChild] = []
        self._section: str | None = None

    def flush(self) -> None:
        if self._router is not None:
            self.routers.append(
                MeshDiagRouter(
                    **self._router,
                    links=self._links,
                    ip6_addrs=tuple(self._ip6),
                    children=tuple(self._children),
                )
            )
        self._router = None
        self._links, self._ip6, self._children, self._section = {}, [], [], None

    def start(self, head: re.Match[str]) -> None:
        self.flush()
        flags = head.group(5)
        self._router = {
            "router_id": int(head.group(1)),
            "rloc16": int(head.group(2), 16),
            "ext_addr": head.group(3).lower(),
            "version": int(head.group(4)) if head.group(4) else None,
            "is_self": "- me" in flags,
            "is_leader": "- leader" in flags,
            "is_border_router": "- br" in flags,
        }

    def add(self, line: str) -> None:
        if self._router is None:
            raise OtParseError(f"meshdiag: output before the first router: {line!r}")
        links = _MD_LINKS.match(line)
        if links is not None:
            for router_id in links.group(2).split():
                self._links[int(router_id)] = int(links.group(1))
            return
        if line == "ip6-addrs:":
            self._section = "ip6"
            return
        if line.startswith("children:"):
            self._section = "children"
            return
        if self._section == "ip6":
            self._ip6.append(line)
            return
        child = _MD_CHILD.match(line)
        if self._section != "children" or child is None:
            raise OtParseError(f"meshdiag: unexpected line {line!r}")
        self._children.append(
            MeshDiagChild(
                rloc16=int(child.group(1), 16),
                lq=int(child.group(2)),
                mode=child.group(3),
                is_self="- me" in child.group(4),
            )
        )


def parse_meshdiag_topology(lines: tuple[str, ...] | list[str]) -> list[MeshDiagRouter]:
    """``meshdiag topology [ip6-addrs] [children]`` — one block per router.

    Only the routers that answered appear; when some did not, the command
    ends in ``Error 28: ResponseTimeout`` and the caller sees that on the
    response, not here.
    """
    builder = _MeshDiagBuilder()
    for raw in lines:
        line = raw.strip()
        if not line:
            continue
        head = _MD_ROUTER.match(line)
        if head is not None:
            builder.start(head)
        else:
            builder.add(line)
    builder.flush()
    return builder.routers


@dataclass(frozen=True)
class EnhancedRoute:
    """One entry of network-diagnostic TLV 37, Enhanced Route (``cli.cpp`` ``OutputEnhRoute``).

    The reporting router's view of router ``router_id``: whether it has a
    direct link and at what link quality each way, and the next hop of its
    multi-hop route with that hop's cost to the destination (``None`` when it
    has none). ``is_self`` marks the reporting router's own entry.
    """

    router_id: int
    is_self: bool
    has_link: bool = False
    lq_out: int = 0
    lq_in: int = 0
    next_hop: int | None = None
    next_hop_cost: int | None = None


@dataclass(frozen=True)
class DiagResponse:
    """One ``DIAG_GET.rsp/ans`` block of ``networkdiagnostic get`` (``cli.cpp``)."""

    source: str
    ext_addr: str | None = None
    rloc16: int | None = None
    eui64: str | None = None
    ip6_addrs: tuple[str, ...] = ()
    enhanced_route: tuple[EnhancedRoute, ...] = ()


_DIAG_HEAD = re.compile(r"^DIAG_GET\.(?:rsp|ans)(?:/ans)? from (\S+): [0-9a-fA-F]*$")
_ENH_SELF = re.compile(r"^- RouterId:(\d+)\s+The queried device$")
_ENH_ENTRY = re.compile(
    r"^- RouterId:(\d+)\s+HasLink:(yes|no)\s+LinkQualityOut:(\d)\s+LinkQualityIn:(\d)\s+"
    r"NextHop:(na|\d+)\s+NextHopCost:(na|\d+)$"
)


class _DiagBuilder:
    """Accumulates one ``DIAG_GET`` answer at a time."""

    def __init__(self) -> None:
        self.responses: list[DiagResponse] = []
        self._fields: dict[str, object] | None = None
        self._ip6: list[str] = []
        self._routes: list[EnhancedRoute] = []
        self._section: str | None = None

    def flush(self) -> None:
        if self._fields is not None:
            self.responses.append(
                DiagResponse(
                    **self._fields,
                    ip6_addrs=tuple(self._ip6),
                    enhanced_route=tuple(self._routes),
                )
            )
        self._fields, self._ip6, self._routes, self._section = None, [], [], None

    def start(self, source: str) -> None:
        self.flush()
        self._fields = {"source": source}

    def add(self, raw: str) -> None:
        if self._fields is None:
            return
        line = raw.strip()
        if raw.startswith(" "):
            if self._section == "ip6" and line.startswith("- "):
                self._ip6.append(line[2:].strip())
            elif self._section == "enh":
                self._routes.append(_parse_enh_entry(line))
            return
        title, _, value = line.partition(":")
        self._section = {"IP6 Address List": "ip6", "EnhRoute": "enh"}.get(title)
        parse = _DIAG_SCALARS.get(title)
        if parse is not None:
            name, convert = parse
            self._fields[name] = convert(value.strip())


_DIAG_SCALARS: dict[str, tuple[str, Callable[[str], object]]] = {
    "Ext Address": ("ext_addr", lambda v: _hex64(v, "diag ext addr")),
    "Rloc16": ("rloc16", lambda v: int(v, 16)),
    "EUI64": ("eui64", lambda v: _hex64(v, "diag eui64")),
}


def parse_netdiag(lines: tuple[str, ...] | list[str]) -> list[DiagResponse]:
    """``networkdiagnostic get <addr> <tlv...>`` — every answer received.

    Reads the TLVs the gateway asks for — 0 (Ext Address), 1 (Rloc16), 8 (IP6
    Address List), 23 (EUI64), 37 (Enhanced Route) — and skips any other
    section a newer daemon adds, indented lines included.
    """
    builder = _DiagBuilder()
    for raw in lines:
        if not raw.strip():
            continue
        head = _DIAG_HEAD.match(raw.strip())
        if head is not None:
            builder.start(head.group(1))
        else:
            builder.add(raw)
    builder.flush()
    return builder.responses


def _parse_enh_entry(line: str) -> EnhancedRoute:
    own = _ENH_SELF.match(line)
    if own is not None:
        return EnhancedRoute(router_id=int(own.group(1)), is_self=True)
    entry = _ENH_ENTRY.match(line)
    if entry is None:
        raise OtParseError(f"EnhRoute: unexpected entry {line!r}")
    next_hop = entry.group(5)
    cost = entry.group(6)
    return EnhancedRoute(
        router_id=int(entry.group(1)),
        is_self=False,
        has_link=entry.group(2) == "yes",
        lq_out=int(entry.group(3)),
        lq_in=int(entry.group(4)),
        next_hop=None if next_hop == "na" else int(next_hop),
        next_hop_cost=None if cost == "na" else int(cost),
    )


def parse_dataset_tlvs(lines: tuple[str, ...] | list[str]) -> str:
    """``dataset active -x``: the active dataset as one hex string (``cli_dataset.cpp``), lower-cased.

    This is the one parser that returns a secret: the string holds the network
    key, and a node joins with it (``thread join <hex>``). The error never
    quotes the output, so the key cannot reach a log through it.
    """
    values = [line.strip() for line in lines if line.strip()]
    if len(values) != 1 or not _HEX_BYTES.match(values[0]):
        raise OtParseError(f"dataset active -x: expected one line of hex bytes, got {len(values)} line(s)")
    return values[0].lower()
