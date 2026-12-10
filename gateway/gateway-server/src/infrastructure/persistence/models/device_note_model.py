# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""SQLAlchemy model for per-device field notes.

One row per note, many per device. Notes accrete rather than replace: the value
is that the third person to visit a row reads what the first two found, so the
table is a log and the UI shows it newest-first.

**Why not a column on ``NodeModel``.** A single ``notes`` column would make
every note an overwrite of the last one — the second visitor's finding erasing
the first's — and would carry no author or timestamp, which are most of what
makes a field note trustworthy months later.

**No tombstone column.** Deleting a note is a supported operator action (a wrong
note is worse than no note), and the audit row written by the delete path is the
record of what was removed, body included. A ``deleted`` flag would instead put a
filter in front of every read that someone eventually forgets, and would keep
field text alive in a table whose UI cannot show it.

The site-wide note is deliberately *not* here: it is one editable paragraph, not
a log, and lives as ``GatewaySettingsModel.site_notes``.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from src.infrastructure.database import Base


class DeviceNoteModel(Base):
    """A note somebody left on one device."""

    __tablename__ = "device_notes"
    __table_args__ = (Index("ix_device_notes_node_created", "node_id", "created_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    node_id: Mapped[str] = mapped_column(
        String,
        ForeignKey("nodes.node_id", ondelete="CASCADE"),
        nullable=False,
    )

    #: The note itself. Free text — phones, URLs and part numbers all end up in
    #: here, and the card linkifies on render rather than parsing on write.
    body: Mapped[str] = mapped_column(String, nullable=False)

    #: Who wrote it, derived on the server from the authenticated user and never
    #: accepted from the client: a note whose author the reader cannot trust is
    #: a rumour. Nullable because a note written by an unauthenticated local
    #: session is still worth keeping.
    author: Mapped[str | None] = mapped_column(String, nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
