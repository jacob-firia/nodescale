# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The core's idea of a device note.

Lives here rather than beside the SQLAlchemy model because the port that reads
and writes notes is a core concept, and a port whose signatures name an
infrastructure type would drag persistence into every module that mentions it —
which is exactly what the ``src.api routers must not bypass core`` contract
forbids.

Not in ``records.py``: that file holds record types for the in-memory Store, and
a note is never in the Store. It is read from the database when a card asks for
it and not otherwise.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime  # noqa: TC003


@dataclass(frozen=True, slots=True)
class DeviceNote:
    """One note somebody left on one device, detached from any session."""

    id: int
    node_id: str
    body: str

    #: Who wrote it, derived server-side. ``None`` means nobody was
    #: authenticated — a legitimate value, rendered as "system", not an error.
    author: str | None

    created_at: datetime
