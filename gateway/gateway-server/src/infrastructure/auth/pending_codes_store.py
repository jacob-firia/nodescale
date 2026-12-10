# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The pending one-time codes, kept as hashes in one file beside the users file.

``<stem>.codes.json`` maps each person holding a code to its entry (see
``src.core.auth.one_time_codes``). Only the users-file writers change it, and
only inside their change, while ``users_file_lock`` is held: a code issued,
spent or withdrawn is part of the same locked change as the users it goes with.
A write goes through a temporary file and a rename, mode 0600.

A file that cannot be read holds no code that works: every code then fails as a
wrong one, and the next write replaces the file. It never stops the users from
being read or written.
"""

from __future__ import annotations

import contextlib
import json
import logging
import os
import tempfile
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)


def pending_codes_path(users_file: Path | str) -> Path:
    """Where the pending codes of the gateway whose users are in *users_file* are kept."""
    users = Path(users_file)
    return users.with_name(f"{users.stem}.codes.json")


class PendingCodesStore:
    """Read and replace the pending codes. Write only while the users file is locked."""

    def __init__(self, path: Path | str) -> None:
        self._path = Path(path)

    @property
    def path(self) -> Path:
        return self._path

    def read(self) -> dict[str, dict[str, Any]]:
        """Every pending entry; none when the file is absent or cannot be read."""
        try:
            codes = json.loads(self._path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return {}
        except (OSError, ValueError) as exc:
            log.warning("Pending codes file %s could not be read (%s); no code in it works", self._path, exc)
            return {}
        if not isinstance(codes, dict):
            log.warning("Pending codes file %s does not hold an object; no code in it works", self._path)
            return {}
        return {name: entry for name, entry in codes.items() if isinstance(entry, dict)}

    def write(self, codes: dict[str, dict[str, Any]]) -> None:
        """Replace the pending codes with *codes*; the file goes when none are left."""
        if not codes:
            with contextlib.suppress(FileNotFoundError):
                self._path.unlink()
            return
        self._path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=self._path.parent, prefix=f".{self._path.name}.")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(codes, handle, indent=2, sort_keys=True)
                handle.flush()
                os.fsync(handle.fileno())
            Path(tmp).replace(self._path)
        except BaseException:
            with contextlib.suppress(OSError):
                Path(tmp).unlink()
            raise
