# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The node logs the gateway keeps: records stored raw, decoded when read.

The mesh slice's :class:`src.mesh.node_log_reader.NodeLogReader` reads a node's
ring with ``lget`` and hands each batch here (this is its ``LogSink``). Records
are stored as the node sent them, with their place in the ring and the time the
gateway puts on them, and decoded against the dictionary when they are read, so
a dictionary that arrives after its records (a bundle uploaded late) decodes
them retroactively. A token the gateway cannot decode shows as the token and the
raw arguments. Each record also goes to the gateway's own log, decoded as well
as the dictionary allows at that moment, so the cloud log pipeline sees it.

**Time.** A record's uptime is the node's, in ms since its boot. The gateway
maps the current boot's records to UTC from the ``node.uptime`` of the poll
that carried ``logSeq`` (the boot's epoch is that poll's time less the uptime),
and an earlier boot's from the epoch it held for that boot before it ended. A
record whose boot the gateway never saw has no time, only its uptime.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from src.core.devices.node_log.dictionary import LogDictionary, LogFormat, core_formats, strings_in_bundle
from src.mesh.log_record import LEVEL_NAMES, SOURCE_NAMES, Record, decode_args, render, split

if TYPE_CHECKING:
    from src.core.devices.node_log.ports import NodeLogRepoPort, StoredLogRecord
    from src.mesh.node_log_reader import LogBatch

log = logging.getLogger(__name__)
#: The gateway's own log of node records: one line each, decoded.
node_log = logging.getLogger("node_log")

#: Records kept per device; older ones are pruned.
DEFAULT_RETENTION = 5000
#: A boot's epoch moves this far, in seconds, before the gateway calls it a new boot.
BOOT_EPOCH_TOLERANCE_SEC = 10.0


@dataclass
class _Boots:
    current: float
    previous: float | None = None


@dataclass(frozen=True)
class DecodedRecord:
    """One record as the API shows it."""

    ring_id: int
    seq: int
    level: str
    source: str
    uptime_ms: int
    time: float | None  # epoch seconds, or None for a boot the gateway did not see
    received_at: float
    text: str | None  # None: no format for the token
    token: str  # 8 hex digits
    args_hex: str | None  # the raw arguments, when undecoded
    truncated: bool
    lost_before: int  # records overwritten before this one was read
    alternatives: tuple[str, ...]  # other texts, when the token's formats collide


class NodeLogService:
    """Keeps node log records, the dictionary they decode with, and decodes them."""

    def __init__(
        self,
        repo: NodeLogRepoPort,
        *,
        dictionary: LogDictionary | None = None,
        retention: int = DEFAULT_RETENTION,
    ) -> None:
        self._repo = repo
        self.dictionary = dictionary or LogDictionary()
        self._retention = retention
        self._boots: dict[str, _Boots] = {}
        self._ingests = 0

    # ----- The dictionary -----

    def load_dictionary(self, core_document: str | None) -> None:
        """The core's formats (``log_formats_core.json``'s text) and every format stored before."""
        if core_document is not None:
            self.dictionary.add_all(core_formats(core_document))
        self.dictionary.add_all(self._repo.formats())
        log.info("node log: dictionary of %d formats", len(self.dictionary))

    def add_formats(self, formats: list[LogFormat]) -> int:
        """Add formats, keeping the new ones; returns how many were new."""
        new = self.dictionary.add_all(formats)
        if new:
            self._repo.add_formats(new)
        return len(new)

    def add_bundle(self, blob: bytes, origin: str) -> int:
        """An application bundle's strings (at upload, or from the library at startup)."""
        n = self.add_formats(strings_in_bundle(blob, origin))
        if n:
            log.info("node log: %d new formats from %s", n, origin)
        return n

    # ----- LogSink -----

    def resume_point(self, mac: str) -> tuple[int, int] | None:
        return self._repo.resume_point(mac)

    def ingest(self, batch: LogBatch) -> None:
        try:
            self._ingest(batch)
        except Exception:
            log.exception("node log: could not keep %s's records %d..%d", batch.mac, batch.start, batch.next)

    def _ingest(self, batch: LogBatch) -> None:
        from src.core.devices.node_log.ports import StoredLogRecord

        records = list(split(batch.records))
        epochs = self._boot_epochs(batch, records)
        rows = []
        for i, (rec, boot) in enumerate(zip(records, epochs, strict=True)):
            raw = _record_bytes(batch.records, i)
            rows.append(
                StoredLogRecord(
                    device_id=batch.mac,
                    ring_id=batch.ring_id,
                    seq=batch.start + i,
                    record=raw,
                    level=rec.level,
                    source=rec.source,
                    uptime_ms=rec.uptime_ms,
                    boot_epoch=boot,
                    received_at=batch.received_at,
                    lost_before=batch.lost if i == 0 else 0,
                )
            )
        added = self._repo.add_records(rows)
        if batch.lost:
            node_log.info(
                "node %s: %d log records were overwritten before the gateway read them", batch.mac, batch.lost
            )
        for row in rows[len(rows) - added :] if added else []:
            d = self.decode(row)
            node_log.info(
                "node %s %s %s: %s", batch.mac, d.source, d.level, d.text if d.text is not None else _undecoded(d)
            )
        self._ingests += 1
        if self._ingests % 50 == 0:
            self._repo.prune(batch.mac, keep=self._retention)

    def _boot_epochs(self, batch: LogBatch, records: list[Record]) -> list[float | None]:
        """Each record's boot epoch, walking back from the newest.

        The newest records are the current boot's while their uptime is no later
        than the node's uptime now; going back, an uptime that rises is a boot
        boundary, and the records before it are the previous boot's, then
        unknown.
        """
        boots = self._boots.get(batch.mac)
        if batch.uptime_s is not None:
            epoch_now = batch.received_at - batch.uptime_s
            if boots is None:
                boots = self._boots[batch.mac] = _Boots(current=epoch_now)
            elif abs(epoch_now - boots.current) > BOOT_EPOCH_TOLERANCE_SEC:
                boots.previous, boots.current = boots.current, epoch_now
        chain: list[float | None] = [boots.current, boots.previous] if boots is not None else []
        if batch.uptime_s is None:
            chain = []  # the node's uptime now is unknown: so is which boot a record is
        limit = (batch.uptime_s + 2) * 1000 if batch.uptime_s is not None else None
        out: list[float | None] = [None] * len(records)
        which = 0
        later: int | None = None
        for i in range(len(records) - 1, -1, -1):
            up = records[i].uptime_ms
            if (later is None and limit is not None and up > limit) or (later is not None and up > later):
                which += 1  # this record was logged before a reboot
            later = up
            out[i] = chain[which] if which < len(chain) else None
        return out

    # ----- Reading -----

    def read(self, mac: str, *, limit: int = 200) -> list[DecodedRecord]:
        """This device's newest records, newest first."""
        return [self.decode(r) for r in self._repo.records(mac, limit=limit)]

    def decode(self, row: StoredLogRecord) -> DecodedRecord:
        rec = next(split(row.record))
        texts: list[str] = []
        for fmt in self.dictionary.candidates(rec.source, rec.token):
            if rec.verbatim:
                texts.append(render(fmt, (), verbatim=True))
                continue
            try:
                args = decode_args(fmt, rec.args)
            except ValueError:
                continue  # not this format: a collision, or a damaged record
            texts.append(render(fmt, args, truncated=rec.truncated, source=rec.source))
        return DecodedRecord(
            ring_id=row.ring_id,
            seq=row.seq,
            level=LEVEL_NAMES[rec.level] if rec.level < len(LEVEL_NAMES) else str(rec.level),
            source=SOURCE_NAMES[rec.source] if rec.source < len(SOURCE_NAMES) else str(rec.source),
            uptime_ms=rec.uptime_ms,
            time=None if row.boot_epoch is None else row.boot_epoch + rec.uptime_ms / 1000.0,
            received_at=row.received_at,
            text=texts[0] if texts else None,
            token=f"{rec.token:08x}",
            args_hex=None if texts else rec.args.hex(),
            truncated=rec.truncated,
            lost_before=row.lost_before,
            alternatives=tuple(texts[1:]),
        )

    def summary(self) -> dict[str, Any]:
        from src.mesh.log_record import SRC_APP, SRC_COPROC, SRC_CORE

        return {
            "formats": len(self.dictionary),
            "core": self.dictionary.count(SRC_CORE),
            "coproc": self.dictionary.count(SRC_COPROC),
            "app": self.dictionary.count(SRC_APP),
        }


def _record_bytes(data: bytes, index: int) -> bytes:
    """The @p index'th record of a batch, its length byte included."""
    i = 0
    for _ in range(index):
        i += 1 + data[i]
    return data[i : i + 1 + data[i]]


def _undecoded(d: DecodedRecord) -> str:
    return f"token {d.token} args {d.args_hex or '-'}"
