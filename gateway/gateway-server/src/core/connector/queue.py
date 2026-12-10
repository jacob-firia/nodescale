# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The connector's queue: events waiting for the receiver, on disk, bounded, in order.

Two files beside each other on the data volume:

- ``<name>.jsonl``: one event per line, appended (and fsynced) before the event joins the
  queue in memory, so an event queued while the receiver is down survives a restart of the
  gateway. Several events are appended with one write and one fsync.
- ``<name>.state``: ``{"delivered": <seq>, "schema": <payload schema>}``: the last sequence number
  the queue is done with (the receiver accepted it, or the queue discarded it at an upgrade) and
  the payload schema its events are written in. It is rewritten atomically after each delivery.
  Lines at or below ``delivered`` are skipped on load, and the JSONL file is rewritten without
  them once enough have piled up, so a delivery costs one small write rather than a rewrite of
  the backlog.

Events are queued in the shape of the payload schema of the build that queued them. A queue whose
state names another schema, or none, was written by an earlier build: at load its events are
discarded, ``discarded`` counts them and ``delivered`` moves past them, so the next event's
``seq`` leaves the gap a receiver uses to notice that events were lost.

Every event has a ``seq`` one above the last, continued across restarts from the two files. The
queue is bounded by count and by bytes: when full, the oldest heartbeat goes first (a newer one
carries the same kind of news), else the oldest event, and ``dropped`` counts what was lost so the
next heartbeat can say so. A dropped event leaves its line in the file until the next compaction,
which waits, as after deliveries, for ``COMPACT_AFTER`` lines that are no longer queued: a full
queue rewrites its file once per ``COMPACT_AFTER`` events dropped, not once per event, so the file
holds at most that many lines beyond the queue. A line that cannot be read back (a write cut
short by power loss) is skipped. At a restart, the dropped lines still in the file are read back
with the rest, and the same bounds and the same order of dropping apply to them all.

Every method here does its file work in the calling thread. The connector service calls the
writing ones from a worker thread, one at a time, and reads the queue on the event loop only
while none runs.
"""

from __future__ import annotations

import collections
import contextlib
import json
import os
import tempfile
from pathlib import Path
from typing import Any

from src.core.connector.payload import SCHEMA_ID

MAX_EVENTS = 10_000
MAX_BYTES = 16 * 1024 * 1024
COMPACT_AFTER = 500


class EventQueue:
    def __init__(
        self,
        path: Path,
        *,
        max_events: int = MAX_EVENTS,
        max_bytes: int = MAX_BYTES,
        schema: str = SCHEMA_ID,
    ) -> None:
        self.path = path
        self.state_path = path.with_suffix(".state")
        self.max_events = max_events
        self.max_bytes = max_bytes
        self.schema = schema
        self.dropped = 0
        #: Events an earlier build queued in another payload schema, discarded at load.
        self.discarded = 0
        self._events: collections.deque[tuple[dict[str, Any], int]] = collections.deque()
        self._bytes = 0
        self._delivered = 0
        self._last_seq = 0
        self._stale_lines = 0
        self._schema_recorded = False
        self._load()

    # ---- reading ------------------------------------------------------------------------

    def __len__(self) -> int:
        return len(self._events)

    @property
    def size_bytes(self) -> int:
        return self._bytes

    def peek(self, n: int, max_bytes: int) -> list[dict[str, Any]]:
        """Up to ``n`` events from the head, in order, at most ``max_bytes`` of them (at least one)."""
        out: list[dict[str, Any]] = []
        total = 0
        for event, size in self._events:
            if out and (len(out) >= n or total + size > max_bytes):
                break
            out.append(event)
            total += size
        return out

    def next_seq(self) -> int:
        return self._last_seq + 1

    # ---- writing ------------------------------------------------------------------------

    def append(self, event: dict[str, Any]) -> None:
        """Add ``event`` (which carries the ``seq`` from ``next_seq``) at the tail, on disk first."""
        self.append_many([event])

    def append_many(self, events: list[dict[str, Any]]) -> None:
        """Add ``events``, in order, at the tail: on disk first, in one write and one fsync."""
        lines = [json.dumps(event, separators=(",", ":"), sort_keys=True) + "\n" for event in events]
        if not self._schema_recorded:
            # A new queue names its schema before its first event, so a restart keeps the event.
            self._write_state()
        with self._open_append() as f:
            f.write("".join(lines))
            f.flush()
            os.fsync(f.fileno())
        for event, line in zip(events, lines, strict=True):
            size = len(line.encode())
            self._events.append((event, size))
            self._bytes += size
            self._last_seq = max(self._last_seq, int(event["seq"]))
        if len(self._events) > self.max_events or self._bytes > self.max_bytes:
            self._shed()

    def drop_through(self, seq: int) -> None:
        """The receiver accepted every event up to ``seq``: remove them, and record it."""
        while self._events and int(self._events[0][0]["seq"]) <= seq:
            _, size = self._events.popleft()
            self._bytes -= size
            self._stale_lines += 1
        self._delivered = max(self._delivered, seq)
        self._write_state()
        if not self._events or self._stale_lines >= COMPACT_AFTER:
            self._rewrite()

    # ---- internals ----------------------------------------------------------------------

    def _open_append(self) -> Any:
        fd = os.open(self.path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
        return os.fdopen(fd, "a")

    def _shed(self) -> None:
        while self._events and (len(self._events) > self.max_events or self._bytes > self.max_bytes):
            victim = next((i for i, (e, _) in enumerate(self._events) if e.get("kind") == "heartbeat"), 0)
            _, size = self._events[victim]
            del self._events[victim]
            self._bytes -= size
            self.dropped += 1
            self._stale_lines += 1
        if self._stale_lines >= COMPACT_AFTER:
            self._rewrite()

    def _load(self) -> None:
        stored_schema = None
        with contextlib.suppress(OSError, ValueError, TypeError, AttributeError):
            state = json.loads(self.state_path.read_text())
            self._delivered = int(state.get("delivered", 0))
            stored_schema = state.get("schema")
        self._last_seq = self._delivered
        self._read_lines()
        if stored_schema != self.schema:
            if self.path.exists() or self.state_path.exists():
                self._discard_all()
            return
        self._schema_recorded = True
        if len(self._events) > self.max_events or self._bytes > self.max_bytes:
            self._shed()

    def _read_lines(self) -> None:
        try:
            lines = self.path.read_text().splitlines()
        except OSError:
            return
        for line in lines:
            try:
                event = json.loads(line)
                seq = int(event["seq"])
            except (ValueError, TypeError, KeyError):
                continue
            self._last_seq = max(self._last_seq, seq)
            if seq <= self._delivered:
                self._stale_lines += 1
                continue
            size = len(line.encode()) + 1
            self._events.append((event, size))
            self._bytes += size

    def _discard_all(self) -> None:
        """Discard every queued event (another schema's), move past them and record this schema."""
        self.discarded = len(self._events)
        self._events.clear()
        self._bytes = 0
        self._delivered = self._last_seq
        self._write_state()
        if self.path.exists():
            self._rewrite()

    def _write_state(self) -> None:
        state = {"delivered": self._delivered, "schema": self.schema}
        self._atomic_write(self.state_path, json.dumps(state) + "\n")
        self._schema_recorded = True

    def _rewrite(self) -> None:
        body = "".join(json.dumps(e, separators=(",", ":"), sort_keys=True) + "\n" for e, _ in self._events)
        self._atomic_write(self.path, body)
        self._stale_lines = 0

    @staticmethod
    def _atomic_write(path: Path, text: str) -> None:
        fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
        try:
            os.fchmod(fd, 0o600)
            with os.fdopen(fd, "w") as f:
                f.write(text)
                f.flush()
                os.fsync(f.fileno())
            Path(tmp).replace(path)
        except BaseException:
            with contextlib.suppress(OSError):
                Path(tmp).unlink()
            raise
