# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Repository for per-device field notes.

Holds a session_factory (not a long-lived session). Each call opens a new
short-lived session, commits where it writes, and closes — the same shape as
``AuditLogRepository``.

Reads are detached: the caller gets ``core.devices.device_note.DeviceNote``
values rather than ORM instances, because the session is closed before the
router sees them and a lazily-loaded attribute on a detached instance raises at
render time rather than here. The value type lives in core so the port that
names it does not drag persistence into every module that mentions a note.
"""

from __future__ import annotations

from collections.abc import Callable  # noqa: TC003
from datetime import UTC, datetime
from typing import TYPE_CHECKING

from src.core.devices.device_note import DeviceNote

if TYPE_CHECKING:
    from sqlalchemy.orm import Session


#: Notes returned by a list read, and the number the card's footer promises.
#: Not a storage limit — older notes stay in the table; this is what one
#: device's card shows. See ``NOTE_VISIBLE_CAP`` in the schema module for the
#: copy that states it to the operator.
DEFAULT_NOTE_LIMIT = 100


class DeviceNoteRepository:
    """Reads and writes rows in ``device_notes``.

    Implements ``src.core.devices.ports.DeviceNoteRepoPort``.
    """

    def __init__(self, session_factory: Callable[[], Session]) -> None:
        self._session_factory = session_factory

    def list_for_node(self, node_id: str, *, limit: int = DEFAULT_NOTE_LIMIT) -> list[DeviceNote]:
        """This device's notes, newest first.

        Ordered by ``created_at`` then ``id``: two notes written inside the same
        clock tick would otherwise come back in an arbitrary order, and the id
        is monotonic, so it settles the tie the way a reader expects.
        """
        from src.infrastructure.persistence.models.device_note_model import DeviceNoteModel

        session = self._session_factory()
        try:
            rows = (
                session.query(DeviceNoteModel)
                .filter(DeviceNoteModel.node_id == node_id)
                .order_by(DeviceNoteModel.created_at.desc(), DeviceNoteModel.id.desc())
                .limit(limit)
                .all()
            )
            return [
                DeviceNote(
                    id=row.id,
                    node_id=row.node_id,
                    body=row.body,
                    author=row.author,
                    created_at=row.created_at,
                )
                for row in rows
            ]
        finally:
            session.close()

    def add(self, node_id: str, *, body: str, author: str | None) -> DeviceNote:
        """Write a note and return it, including the id the delete path needs.

        ``author`` is whatever the server resolved, never what the client sent —
        a note whose author the reader cannot trust is a rumour. ``None`` is a
        legitimate value: an unauthenticated local session's note is still worth
        keeping, and the card renders it as "system".
        """
        from src.infrastructure.persistence.models.device_note_model import DeviceNoteModel

        created_at = datetime.now(UTC).replace(tzinfo=None)
        session = self._session_factory()
        try:
            row = DeviceNoteModel(
                node_id=node_id,
                body=body,
                author=author,
                created_at=created_at,
            )
            session.add(row)
            session.commit()
            session.refresh(row)
            return DeviceNote(
                id=row.id,
                node_id=row.node_id,
                body=row.body,
                author=row.author,
                created_at=row.created_at,
            )
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()

    def get(self, note_id: int) -> DeviceNote | None:
        """One note by id, or None. The delete path reads before it removes so
        the audit row can carry the body text that is about to stop existing."""
        from src.infrastructure.persistence.models.device_note_model import DeviceNoteModel

        session = self._session_factory()
        try:
            row = session.get(DeviceNoteModel, note_id)
            if row is None:
                return None
            return DeviceNote(
                id=row.id,
                node_id=row.node_id,
                body=row.body,
                author=row.author,
                created_at=row.created_at,
            )
        finally:
            session.close()

    def delete(self, note_id: int) -> bool:
        """Remove a note. Returns whether there was one to remove.

        A hard delete, deliberately: the audit row written by the caller is the
        record of what was removed, body included. A tombstone column would put
        a filter in front of every read that someone eventually forgets, and
        would keep field text alive in a table whose UI cannot show it.
        """
        from src.infrastructure.persistence.models.device_note_model import DeviceNoteModel

        session = self._session_factory()
        try:
            row = session.get(DeviceNoteModel, note_id)
            if row is None:
                return False
            session.delete(row)
            session.commit()
        except Exception:
            session.rollback()
            raise
        else:
            return True
        finally:
            session.close()
