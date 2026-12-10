# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""A fake ``ot-daemon``: a synthetic Thread mesh, answered as ot-ctl text.

Output is rendered in the formats the captured fixtures pin
(``ot_fixtures/``), so an adapter driven by it goes through the real parsers.

The mesh: the gateway is the leader, router 61 (``0xf400``). Routers 1..R form
two chains out of it — routers 1 and 2 hear the gateway directly, router ``i``
hears router ``i - 2`` — and the remaining nodes are children, dealt round the
gateway and the routers in turn.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import threading

GATEWAY_ID = 61
GATEWAY_RLOC = GATEWAY_ID << 10
GATEWAY_EUI64 = "18b4300000000000"
PREFIX = "fdde:ad00:beef:0"
GATEWAY_MLEID = f"{PREFIX}:1:2:3:0"


#: An active dataset in ``dataset active -x`` form; its network key is OpenThread's documented example.
DATASET_TLVS = (
    "0e080000000000010000000300001235060004001fffe00208dead00beef00cafe0708fddead00beef0000"
    "051000112233445566778899aabbccddeeff030a4f70656e546872656164"
)


def _row(*cells: object) -> str:
    """A table row as ``Utils::OutputTableHeader`` lays one out; the parser ignores padding."""
    return "| " + " | ".join(str(cell) for cell in cells) + " |"


def eui64(index: int) -> str:
    return f"18b43000{index:08x}"


def ext_addr(index: int) -> str:
    return f"aa00{index:012x}"


def ml_eid(index: int) -> str:
    return f"{PREFIX}:1:2:3:{index:x}"


def rloc_address(rloc16: int) -> str:
    return f"{PREFIX}:0:ff:fe00:{rloc16:x}"


@dataclass
class _Node:
    index: int
    rloc16: int
    parent_id: int | None = None  # children only


@dataclass
class FakeOtMesh:
    """``size`` nodes besides the gateway: a quarter routers (at least one), the rest children."""

    size: int
    state: str = "leader"
    meshdiag_error: str | None = None
    #: Router IDs that do not answer meshdiag (their block is left out, and it ends in a timeout).
    silent_routers: frozenset[int] = frozenset()
    log: list[str] = field(default_factory=list)
    #: Set to hold ``meshdiag`` until released (single-flight tests).
    meshdiag_gate: threading.Event | None = None
    #: What ``dataset active -x`` prints; ``None`` answers as a daemon with no active dataset.
    dataset_tlvs: str | None = DATASET_TLVS

    def __post_init__(self) -> None:
        router_count = max(1, self.size // 4) if self.size else 0
        self.routers = [_Node(i, i << 10) for i in range(1, router_count + 1)]
        self.children: list[_Node] = []
        parents = [GATEWAY_ID, *(r.index for r in self.routers)]
        per_parent: dict[int, int] = {}
        for n in range(self.size - router_count):
            parent = parents[n % len(parents)]
            per_parent[parent] = per_parent.get(parent, 0) + 1
            self.children.append(_Node(100 + n, (parent << 10) | per_parent[parent], parent))

    # -- mesh shape --------------------------------------------------------

    def links_of(self, router_id: int) -> dict[int, int]:
        """Router IDs heard by ``router_id`` → link quality."""
        links: dict[int, int] = {}
        for r in self.routers:
            if r.index <= 2:
                if router_id == GATEWAY_ID:
                    links[r.index] = 3
                if router_id == r.index:
                    links[GATEWAY_ID] = 3
            else:
                if router_id == r.index - 2:
                    links[r.index] = 2
                if router_id == r.index:
                    links[r.index - 2] = 2
        return links

    def uplink_of(self, router_id: int) -> int:
        return GATEWAY_ID if router_id <= 2 else router_id - 2

    def cost_to_gateway(self, router_id: int) -> int:
        cost = 0
        while router_id != GATEWAY_ID:
            cost += 1 if router_id <= 2 else 2
            router_id = self.uplink_of(router_id)
        return cost

    def children_of(self, router_id: int) -> list[_Node]:
        return [c for c in self.children if c.parent_id == router_id]

    # -- ot-ctl ------------------------------------------------------------

    def answer(self, command: str) -> str:
        self.log.append(command)
        handler = {
            "state": lambda: self.state,
            "rloc16": lambda: f"{GATEWAY_RLOC:04x}",
            "extaddr": lambda: ext_addr(0),
            "eui64": lambda: GATEWAY_EUI64,
            "ipaddr mleid": lambda: GATEWAY_MLEID,
            "router table": self._router_table,
            "child table": self._child_table,
            "neighbor table": self._neighbor_table,
            "meshdiag topology ip6-addrs children": self._meshdiag,
            "networkdiagnostic get ff03::1 0 1 8 23 37": self._netdiag,
            "dataset active -x": lambda: self.dataset_tlvs or "Error 23: NotFound\r\n",
        }.get(command)
        if handler is None:
            return "Error 35: InvalidCommand\r\n"
        body = handler()
        if body.startswith("Error "):
            return body
        return f"{body}\r\nDone\r\n" if body else "Done\r\n"

    def _router_table(self) -> str:
        rows = [
            "| ID | RLOC16 | Next Hop | Path Cost | LQ In | LQ Out | Age | Extended MAC     | Link |",
            "+----+--------+----------+-----------+-------+--------+-----+------------------+------+",
        ]
        heard = self.links_of(GATEWAY_ID)
        entries = [(GATEWAY_ID, GATEWAY_RLOC, 0), *((r.index, r.rloc16, r.index) for r in self.routers)]
        for rid, rloc, index in sorted(entries):
            if rid == GATEWAY_ID:
                next_hop, cost, lq, link = 63, 0, 0, 0
            else:
                first = rid
                while self.uplink_of(first) != GATEWAY_ID:
                    first = self.uplink_of(first)
                next_hop, cost = (63, 0) if rid in heard else (first, self.cost_to_gateway(rid) - 1)
                lq, link = (heard[rid], 1) if rid in heard else (0, 0)
            rows.append(_row(rid, f"0x{rloc:04x}", next_hop, cost, lq, lq, 1, ext_addr(index), link))
        return "\r\n".join(rows)

    def _child_table(self) -> str:
        header = (
            "| ID  | RLOC16 | Timeout    | Age        | LQ In | C_VN |R|D|N|Ver|CSL|QMsgCnt|Suprvsn| Extended MAC     |"
        )
        rows = [header, "+" + "-" * (len(header) - 2) + "+"]
        rows.extend(
            _row(c.rloc16 & 0x1FF, f"0x{c.rloc16:04x}", 240, 5, 3, 22, 1, 1, 1, 5, 0, 0, 0, ext_addr(c.index))
            for c in self.children_of(GATEWAY_ID)
        )
        return "\r\n".join(rows)

    def _neighbor_table(self) -> str:
        rows = [
            "| Role | RLOC16 | Age | Avg RSSI | Last RSSI | LQ In |R|D|N| Extended MAC     | Version |",
            "+------+--------+-----+----------+-----------+-------+-+-+-+------------------+---------+",
        ]
        rows.extend(
            _row("C", f"0x{c.rloc16:04x}", 5, -40, -40, 3, 1, 1, 1, ext_addr(c.index), 5)
            for c in self.children_of(GATEWAY_ID)
        )
        rows.extend(
            _row("R", f"0x{rid << 10:04x}", 5, -40, -40, 3, 1, 1, 1, ext_addr(rid), 5)
            for rid in sorted(self.links_of(GATEWAY_ID))
        )
        return "\r\n".join(rows)

    def _meshdiag(self) -> str:
        if self.meshdiag_gate is not None:
            self.meshdiag_gate.wait(5.0)
        if self.meshdiag_error is not None:
            return f"{self.meshdiag_error}\r\n"
        lines: list[str] = []
        blocks = [(GATEWAY_ID, GATEWAY_RLOC, 0), *((r.index, r.rloc16, r.index) for r in self.routers)]
        for rid, rloc, index in blocks:
            if rid in self.silent_routers:
                continue
            flags = " - me - leader" if rid == GATEWAY_ID else ""
            lines.append(f"id:{rid:02} rloc16:0x{rloc:04x} ext-addr:{ext_addr(index)} ver:5{flags}")
            by_quality: dict[int, list[int]] = {}
            for other, quality in self.links_of(rid).items():
                by_quality.setdefault(quality, []).append(other)
            for quality in (3, 2, 1):
                if quality in by_quality:
                    ids = " ".join(f"{i:02}" for i in sorted(by_quality[quality]))
                    lines.append(f"    {quality}-links:{{ {ids} }}")
            lines.append("    ip6-addrs:")
            lines.append(f"        {rloc_address(rloc)}")
            lines.append(f"        {GATEWAY_MLEID if rid == GATEWAY_ID else ml_eid(index)}")
            kids = self.children_of(rid)
            if kids:
                lines.append("    children:")
                lines.extend(f"        rloc16:0x{c.rloc16:04x} lq:3, mode:rdn" for c in kids)
            else:
                lines.append("    children: none")
        body = "\r\n".join(lines)
        if self.silent_routers:
            return f"{body}\r\nError 28: ResponseTimeout\r\n"
        return body

    def _netdiag(self) -> str:
        lines: list[str] = []
        nodes = [
            (GATEWAY_RLOC, 0),
            *((r.rloc16, r.index) for r in self.routers),
            *((c.rloc16, c.index) for c in self.children),
        ]
        for rloc, index in nodes:
            is_gateway = rloc == GATEWAY_RLOC
            lines.append(f"DIAG_GET.rsp/ans from {rloc_address(rloc)}: 00")
            lines.append(f"Ext Address: {ext_addr(index)}")
            lines.append(f"Rloc16: 0x{rloc:04x}")
            lines.append("IP6 Address List:")
            lines.append(f"    - {rloc_address(rloc)}")
            lines.append(f"    - {GATEWAY_MLEID if is_gateway else ml_eid(index)}")
            lines.append(f"EUI64: {GATEWAY_EUI64 if is_gateway else eui64(index)}")
            if (rloc & 0x1FF) == 0 and not is_gateway:
                lines.append("EnhRoute:")
                lines.extend(self._enh_route(rloc >> 10))
        return "\r\n".join(lines)

    def _enh_route(self, rid: int) -> list[str]:
        links = self.links_of(rid)
        out = []
        for other in sorted([GATEWAY_ID, *(r.index for r in self.routers)]):
            if other == rid:
                out.append(f"    - RouterId:{other:<2} The queried device")
            elif other in links:
                lq = links[other]
                out.append(
                    f"    - RouterId:{other:<2} HasLink:yes LinkQualityOut:{lq} LinkQualityIn:{lq} "
                    "NextHop:na NextHopCost:na"
                )
            elif other == GATEWAY_ID:
                hop = self.uplink_of(rid)
                out.append(
                    f"    - RouterId:{other:<2} HasLink:no  LinkQualityOut:0 LinkQualityIn:0 "
                    f"NextHop:{hop:<2} NextHopCost:{self.cost_to_gateway(hop)}"
                )
        return out


class FakeDaemonSession:
    """One ot-ctl session on a ``FakeOtMesh``, satisfying ``ot_ctl.Connection``."""

    def __init__(self, mesh: FakeOtMesh) -> None:
        self._mesh = mesh
        self._pending = b""
        self.closed = False

    def settimeout(self, value: float | None, /) -> None:
        pass

    def sendall(self, data: bytes, /) -> None:
        self._pending = self._mesh.answer(data.decode().rstrip("\n")).encode()

    def recv(self, bufsize: int, /) -> bytes:
        chunk, self._pending = self._pending[:bufsize], self._pending[bufsize:]
        if not chunk:
            raise TimeoutError
        return chunk

    def close(self) -> None:
        self.closed = True


def unreachable() -> FakeDaemonSession:
    """A connector for a daemon that is not running."""
    raise ConnectionRefusedError("no ot-daemon")
