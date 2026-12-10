# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""API schemas for per-device operator notes.

Notes are a log, not a field: many per device, newest first, each with its own
author and timestamp. What makes one trustworthy months later is mostly *who*
and *when*, so both are server-derived and neither is accepted from the client.

The create request therefore carries a body and nothing else. A client-supplied
author would make every note a claim about its own authorship, which is exactly
the property that would stop an operator relying on one.
"""

from __future__ import annotations

from datetime import datetime

from pydantic import Field

from src.core.shared.schemas.camel_model import CamelModel

#: Notes one device's card shows, and the number its footer states out loud
#: ("Showing 100 most recent"). Not a retention limit — older notes stay in the
#: table.
NOTE_VISIBLE_CAP = 100

#: Longest note the API accepts, and the number the card counts down from
#: ("0 / 500"). Sized for one finding — "sensor reads high in the
#: afternoon, moved it out of the sun, check again next visit" — not
#: for a document; the site-notes blob is the place for something longer.
#:
#: A generous cap would also cost the card its shape: six notes fit the
#: fixed-height list only because a note is a sentence or two.
MAX_NOTE_LENGTH = 500


class DeviceNote(CamelModel):
    """One note as the card renders it."""

    id: int
    body: str
    author: str | None = Field(
        default=None,
        description=(
            "Who wrote it, derived server-side from the authenticated user. "
            "Null for a note written by an unauthenticated local session; the "
            "card renders that as 'system'."
        ),
    )
    created_at: datetime


class DeviceNotesResponse(CamelModel):
    """A device's notes, newest first."""

    notes: list[DeviceNote]
    visible_cap: int = Field(
        default=NOTE_VISIBLE_CAP,
        description=(
            "How many notes this endpoint returns. Sent rather than hardcoded "
            "in the UI so the card's footer and the API can never disagree "
            "about what the operator is being shown."
        ),
    )


class DeviceNoteCreateRequest(CamelModel):
    """Body only. Author and timestamp are the server's to decide."""

    body: str = Field(
        ...,
        min_length=1,
        max_length=MAX_NOTE_LENGTH,
        description="The note. Free text; phones and URLs are linkified on render, not parsed here.",
    )


class DeviceNoteDeleteResponse(CamelModel):
    """What was removed.

    Echoes the note back because the delete is hard — after this response the
    audit row is the only remaining record, and a caller that wanted to show
    "deleted: <body>" has no second chance to read it.
    """

    status: str
    deleted: DeviceNote
