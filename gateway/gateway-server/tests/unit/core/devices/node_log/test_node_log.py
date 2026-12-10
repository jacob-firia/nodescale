# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The node log's dictionary and service: strings from a bundle, records kept raw and decoded at read."""

from __future__ import annotations

import hashlib
import struct
from pathlib import Path
from typing import TYPE_CHECKING

import cbor2
import pytest

from src.core.devices.node_log.dictionary import (
    LogDictionary,
    LogFormat,
    core_formats,
    strings_in_bundle,
    strings_in_mpy,
    strings_in_source,
)
from src.core.devices.node_log.service import NodeLogService
from src.mesh.log_record import ERROR, SRC_APP, SRC_CORE, WARNING, encode, token
from src.mesh.node_log_reader import LogBatch

if TYPE_CHECKING:
    from src.core.devices.node_log.ports import StoredLogRecord

pytestmark = pytest.mark.unit

MAC = "00:00:5E:EF:10:00:00:0B"
CORE_JSON = Path(__file__).resolve().parents[5] / "src" / "mesh" / "log_formats_core.json"


# ------------------------------------------------------------------ fakes


class Repo:
    def __init__(self) -> None:
        self.rows: list[StoredLogRecord] = []
        self.fmts: list[LogFormat] = []

    def add_records(self, records: list[StoredLogRecord]) -> int:
        have = {(r.device_id, r.ring_id, r.seq) for r in self.rows}
        new = [r for r in records if (r.device_id, r.ring_id, r.seq) not in have]
        self.rows.extend(new)
        return len(new)

    def records(self, device_id: str, *, limit: int) -> list[StoredLogRecord]:
        return [r for r in reversed(self.rows) if r.device_id == device_id][:limit]

    def resume_point(self, device_id: str) -> tuple[int, int] | None:
        mine = [r for r in self.rows if r.device_id == device_id]
        return (mine[-1].ring_id, mine[-1].seq + 1) if mine else None

    def prune(self, device_id: str, *, keep: int) -> int:
        return 0

    def formats(self) -> list[LogFormat]:
        return list(self.fmts)

    def add_formats(self, formats: list[LogFormat]) -> None:
        self.fmts.extend(formats)


def mpy(qstrs: list[str], objs: list[tuple[int, bytes]]) -> bytes:
    """A .mpy's header and tables, as mpy-cross writes them (the code that follows is not read)."""

    def uint(n: int) -> bytes:
        out = [n & 0x7F]
        n >>= 7
        while n:
            out.append(0x80 | (n & 0x7F))
            n >>= 7
        return bytes(reversed(out))

    body = bytearray(b"M\x06\x00\x1f") + uint(len(qstrs) + 1) + uint(len(objs))
    body += uint((7 << 1) | 1)  # a static qstr, by index: no text
    for q in qstrs:
        body += uint(len(q.encode()) << 1) + q.encode() + b"\0"
    for kind, data in objs:
        body.append(kind)
        if kind in (5, 6):
            body += uint(len(data)) + data + b"\0"
        elif kind == 10:
            body += data  # a tuple's count and items, already encoded
        else:
            body += uint(len(data)) + data
    return bytes(body) + b"\x00code"


def bundle(files: list[tuple[str, bytes]]) -> bytes:
    if "main.py" not in [p for p, _ in files]:
        files = [("main.py", b"import app_main\n"), *files]
    header = cbor2.dumps({"app": "demoapp", "version": "1.0.0", "api": 11, "files": [[p, len(d)] for p, d in files]})
    blob = b"FPK1" + struct.pack("<I", len(header)) + header + b"".join(d for _, d in files)
    return blob + hashlib.sha256(blob).digest()


# ------------------------------------------------------------------ dictionary


def test_the_core_dictionary_ships_beside_the_data_model() -> None:
    formats = core_formats(CORE_JSON.read_text())
    assert len(formats) > 100
    assert all(f.source == SRC_CORE for f in formats)


def test_strings_in_mpy_reads_both_tables_and_skips_static_qstrs() -> None:
    tup = bytes([2]) + bytes([5, 3]) + b"abc\0" + bytes([7, 1]) + b"5"  # ("abc", 5)
    data = mpy(["main", "sample %d out of range"], [(5, b"sensor %s gone"), (7, b"42"), (6, b"\x01\x02"), (10, tup)])
    assert strings_in_mpy(data) == ["main", "sample %d out of range", "sensor %s gone", "abc"]


def test_strings_in_mpy_refuses_another_version() -> None:
    with pytest.raises(ValueError, match="version 6"):
        strings_in_mpy(b"M\x05\x00\x1f\x00\x00")


def test_strings_in_source_skips_fstrings() -> None:
    src = 'from nodescale import sys\nx = 3\nsys.log(sys.WARNING, "t=%.1f", 1.0)\nprint(f"no {x} format")\n'
    found = strings_in_source(src)
    assert "t=%.1f" in found
    assert "no " not in found


def test_strings_in_bundle_takes_every_module() -> None:
    blob = bundle(
        [
            ("app.json", b'{"name": "demoapp"}'),
            ("main.py", b"import app_main\n"),
            ("app_main.mpy", mpy(["envsensor: SHT40 read failed (errno %d)"], [])),
            ("lib/helper.py", b'MSG = "helper: %s"\n'),
        ]
    )
    found = {f.fmt for f in strings_in_bundle(blob, "demoapp-1.0.0.fpk")}
    assert {"envsensor: SHT40 read failed (errno %d)", "helper: %s"} <= found
    assert all(f.source == SRC_APP for f in strings_in_bundle(blob, "x"))


def test_the_dictionary_is_append_only_and_keyed_by_source() -> None:
    d = LogDictionary()
    assert d.add(SRC_APP, "a %d")
    assert not d.add(SRC_APP, "a %d")
    assert d.candidates(SRC_APP, token("a %d")) == ["a %d"]
    assert d.candidates(SRC_CORE, token("a %d")) == []


# ------------------------------------------------------------------ service


def batch(records: bytes, *, start: int = 0, ring: int = 7, uptime_s: int | None = 100, lost: int = 0) -> LogBatch:
    n = 0
    i = 0
    while i < len(records):
        i += 1 + records[i]
        n += 1
    return LogBatch(
        mac=MAC,
        ring_id=ring,
        first=start,
        start=start,
        next=start + n,
        end=start + n,
        lost=lost,
        records=records,
        received_at=10_000.0,
        uptime_s=uptime_s,
    )


def test_a_core_record_decodes_and_is_timed_from_the_uptime() -> None:
    service = NodeLogService(Repo())
    service.load_dictionary(CORE_JSON.read_text())
    fmt = "Coprocessor link: session lost (%s)\n"
    service.ingest(batch(encode(fmt, ["timeout"], level=WARNING, source=SRC_CORE, uptime_ms=40_000)))
    (rec,) = service.read(MAC)
    assert rec.text == "Coprocessor link: session lost (timeout)"
    assert (rec.level, rec.source, rec.seq) == ("WARNING", "core", 0)
    assert rec.time == pytest.approx(10_000.0 - 100 + 40.0)


def test_a_record_without_its_format_shows_its_token_until_the_bundle_arrives() -> None:
    service = NodeLogService(Repo())
    fmt = "envsensor: SHT40 read failed (errno %d)"
    service.ingest(batch(encode(fmt, [19], level=WARNING, source=SRC_APP, uptime_ms=1)))
    (rec,) = service.read(MAC)
    assert rec.text is None
    assert rec.token == f"{token(fmt):08x}"
    assert rec.args_hex
    service.add_bundle(bundle([("app_main.mpy", mpy([fmt], []))]), "demoapp-1.0.0.fpk")
    (rec,) = service.read(MAC)
    assert rec.text == "envsensor: SHT40 read failed (errno 19)"


def test_a_verbatim_record_shows_its_text() -> None:
    service = NodeLogService(Repo())
    service.add_formats([LogFormat(SRC_APP, "100% sure", "t")])
    service.ingest(batch(encode("100% sure", [], level=ERROR, source=SRC_APP, uptime_ms=1, verbatim=True)))
    assert service.read(MAC)[0].text == "100% sure"


def test_a_collision_decodes_with_the_format_whose_arguments_fit() -> None:
    service = NodeLogService(Repo())
    service.add_formats([LogFormat(SRC_APP, "n=%d", "t")])
    # A second format forced onto the same token, whose arguments would not parse.
    service.dictionary._by_token[SRC_APP][token("n=%d")].append("s=%s %s")
    service.ingest(batch(encode("n=%d", [5], level=WARNING, source=SRC_APP, uptime_ms=1)))
    rec = service.read(MAC)[0]
    assert rec.text == "n=5"
    assert rec.alternatives == ()


def test_a_record_read_twice_is_kept_once() -> None:
    repo = Repo()
    service = NodeLogService(repo)
    recs = encode("x", [], level=WARNING, source=SRC_CORE, uptime_ms=1)
    service.ingest(batch(recs))
    service.ingest(batch(recs))
    assert len(repo.rows) == 1
    assert service.resume_point(MAC) == (7, 1)


def test_records_from_before_a_reboot_take_the_earlier_boot() -> None:
    service = NodeLogService(Repo())
    service.ingest(batch(encode("a", [], level=WARNING, source=SRC_CORE, uptime_ms=50_000), uptime_s=100))
    # The node rebooted 30 s ago (boot epoch 9_970); the batch spans the reboot.
    recs = encode("b", [], level=WARNING, source=SRC_CORE, uptime_ms=90_000) + encode(
        "boot", [], level=ERROR, source=SRC_CORE, uptime_ms=2_000
    )
    service.ingest(LogBatch(MAC, 7, 0, 1, 3, 3, 0, recs, 10_000.0, 30))
    boot, before, first = service.read(MAC)
    assert boot.time == pytest.approx(9_970.0 + 2.0)
    assert before.time == pytest.approx(9_900.0 + 90.0)  # the boot that ended
    assert first.time == pytest.approx(9_900.0 + 50.0)


def test_a_record_from_a_boot_never_seen_has_no_time() -> None:
    service = NodeLogService(Repo())
    recs = encode("old", [], level=WARNING, source=SRC_CORE, uptime_ms=500_000)
    service.ingest(batch(recs, uptime_s=10))  # logged at 500 s, the node is up 10 s: an earlier boot
    assert service.read(MAC)[0].time is None
