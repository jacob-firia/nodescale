# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Repository for the tokenized log's records and dictionary.

Holds a session_factory; each call opens a short-lived session, as
``DeviceNoteRepository`` does. Reads are detached core values
(``src.core.devices.node_log.ports``). Implements ``NodeLogRepoPort``.
"""

from __future__ import annotations

from collections.abc import Callable  # noqa: TC003
from typing import TYPE_CHECKING

from src.core.devices.node_log.dictionary import LogFormat
from src.core.devices.node_log.ports import StoredLogRecord

if TYPE_CHECKING:
    from sqlalchemy.orm import Session


class NodeLogRepository:
    """Reads and writes ``node_log_records`` and ``log_formats``."""

    def __init__(self, session_factory: Callable[[], Session]) -> None:
        self._session_factory = session_factory

    def add_records(self, records: list[StoredLogRecord]) -> int:
        from sqlalchemy.dialects.sqlite import insert

        from src.infrastructure.persistence.models.node_log_model import NodeLogRecordModel

        if not records:
            return 0
        rows = [
            {
                "device_id": r.device_id,
                "ring_id": r.ring_id,
                "seq": r.seq,
                "record": r.record,
                "level": r.level,
                "source": r.source,
                "uptime_ms": r.uptime_ms,
                "boot_epoch": r.boot_epoch,
                "received_at": r.received_at,
                "lost_before": r.lost_before,
            }
            for r in records
        ]
        session = self._session_factory()
        try:
            result = session.execute(
                insert(NodeLogRecordModel)
                .values(rows)
                .on_conflict_do_nothing(index_elements=["device_id", "ring_id", "seq"])
            )
            session.commit()
            return int(result.rowcount or 0)
        finally:
            session.close()

    def records(self, device_id: str, *, limit: int) -> list[StoredLogRecord]:
        from src.infrastructure.persistence.models.node_log_model import NodeLogRecordModel

        session = self._session_factory()
        try:
            rows = (
                session.query(NodeLogRecordModel)
                .filter(NodeLogRecordModel.device_id == device_id)
                .order_by(NodeLogRecordModel.id.desc())
                .limit(limit)
                .all()
            )
            return [
                StoredLogRecord(
                    device_id=row.device_id,
                    ring_id=row.ring_id,
                    seq=row.seq,
                    record=bytes(row.record),
                    level=row.level,
                    source=row.source,
                    uptime_ms=row.uptime_ms,
                    boot_epoch=row.boot_epoch,
                    received_at=row.received_at,
                    lost_before=row.lost_before,
                )
                for row in rows
            ]
        finally:
            session.close()

    def resume_point(self, device_id: str) -> tuple[int, int] | None:
        from src.infrastructure.persistence.models.node_log_model import NodeLogRecordModel

        session = self._session_factory()
        try:
            row = (
                session.query(NodeLogRecordModel.ring_id, NodeLogRecordModel.seq)
                .filter(NodeLogRecordModel.device_id == device_id)
                .order_by(NodeLogRecordModel.id.desc())
                .first()
            )
            return None if row is None else (int(row[0]), int(row[1]) + 1)
        finally:
            session.close()

    def prune(self, device_id: str, *, keep: int) -> int:
        from src.infrastructure.persistence.models.node_log_model import NodeLogRecordModel

        session = self._session_factory()
        try:
            cutoff = (
                session.query(NodeLogRecordModel.id)
                .filter(NodeLogRecordModel.device_id == device_id)
                .order_by(NodeLogRecordModel.id.desc())
                .offset(keep)
                .limit(1)
                .scalar()
            )
            if cutoff is None:
                return 0
            n = (
                session.query(NodeLogRecordModel)
                .filter(NodeLogRecordModel.device_id == device_id, NodeLogRecordModel.id <= cutoff)
                .delete(synchronize_session=False)
            )
            session.commit()
            return int(n)
        finally:
            session.close()

    def formats(self) -> list[LogFormat]:
        from src.infrastructure.persistence.models.node_log_model import LogFormatModel

        session = self._session_factory()
        try:
            return [
                LogFormat(source=row.source, fmt=row.fmt, origin=row.origin)
                for row in session.query(LogFormatModel).order_by(LogFormatModel.id).all()
            ]
        finally:
            session.close()

    def add_formats(self, formats: list[LogFormat]) -> None:
        from sqlalchemy.dialects.sqlite import insert

        from src.infrastructure.persistence.models.node_log_model import LogFormatModel

        if not formats:
            return
        session = self._session_factory()
        try:
            for i in range(0, len(formats), 200):
                chunk = formats[i : i + 200]
                session.execute(
                    insert(LogFormatModel)
                    .values([{"source": f.source, "fmt": f.fmt, "origin": f.origin} for f in chunk])
                    .on_conflict_do_nothing(index_elements=["source", "fmt"])
                )
            session.commit()
        finally:
            session.close()
