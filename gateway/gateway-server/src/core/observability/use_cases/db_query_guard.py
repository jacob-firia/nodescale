# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Read-only SQL guard for the ``db-query`` diagnostic.

The ``db-query`` catalog command runs an inline read-only sqlite reader over
``docker exec`` on the gateway. This module is the importable, testable SPEC of
the two pre-execution gates that inline body enforces (the inline body repeats
this logic verbatim, since a ``python3 -c`` one-liner cannot import
gateway-server internals):

  1. PREFIX gate  — only ``SELECT`` / ``WITH`` / ``PRAGMA`` queries are allowed
     (a read cannot mutate the mode=ro sqlite connection anyway; this refuses
     obviously-wrong input up front).
  2. SECRET-COLUMN denylist — reject any query whose text references a
     credential-class column (``api_key`` / ``mqtt_password`` / ``password`` /
     ``secret`` / ``token`` / ``private_key`` / ``credential``).

Both gates run BEFORE any DB is opened, so a blocked query never touches sqlite.
The function is pure (a string in, an error dict or ``None`` out) and JSON-safe.
"""

from __future__ import annotations

import re

# The credential-class column tokens the guard blocks. Kept in lockstep with the
# inline body's regex.
_SECRET_COLUMN_RE = re.compile(
    r"\b(api_key|mqtt_password|password|passwd|secret|token|private_key|credential)\b",
    re.IGNORECASE,
)

# Error messages — byte-identical to the strings the shipped inline body prints,
# so a test that pins one pins both.
PREFIX_ERROR = "Only SELECT, WITH, and PRAGMA queries are allowed"
DENYLIST_ERROR = "Query references a restricted credential column and was blocked"


def check_db_query(sql: str) -> dict[str, str] | None:
    """Validate a db-query SQL string against the read-only gates.

    Returns a ``{"error": <message>}`` dict when the query is rejected (a
    non-read prefix, or a reference to a denylisted credential column), or
    ``None`` when the query is allowed to proceed to execution. A ``None`` or
    empty input is treated as an empty query and rejected by the prefix gate.
    """
    text = (sql or "").strip()
    stripped = text.upper().lstrip()
    if not stripped.startswith(("SELECT", "PRAGMA", "WITH")):
        return {"error": PREFIX_ERROR}
    if _SECRET_COLUMN_RE.search(text):
        return {"error": DENYLIST_ERROR}
    return None
