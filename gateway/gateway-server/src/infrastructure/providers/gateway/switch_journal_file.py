# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The journal a change of network name keeps beside wsbrd's backups.

Implements ``SwitchJournalPort`` (``src/core/gateway/ports.py``). Switching
the mesh radio to a new name stops it, rewrites wsbrd.conf, clears wsbrd's
storage and starts it again. Before each step the change writes which one it
is about to take, and it removes the journal when it ends. So a journal found
at start-up means gateway-server stopped partway through, and says where.

It lives in wsbrd's backup folder (``/opt/gateway/wsbrd/backup`` on the
host), beside the backup it would need, and is written with ``atomic_write``
so a power cut leaves the old entry or the new one. 0600, like the rest of
that folder.
"""

from __future__ import annotations

import contextlib
import json
from pathlib import Path
from typing import Any, Optional, Union

from src.core.gateway.exceptions import WsbrdWriteError
from src.infrastructure.providers.gateway.wsbrd_config_writer import BACKUP_MODE, atomic_write

JOURNAL_FILE = "network-switch.json"


class SwitchJournalFile:
    """``network-switch.json`` in the wsbrd backup folder."""

    def __init__(self, backup_dir: Union[str, Path]) -> None:
        self._path = Path(backup_dir) / JOURNAL_FILE

    def load(self) -> Optional[dict[str, Any]]:
        """The journal, or None when no change is in progress."""
        try:
            text = self._path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return None
        try:
            entry = json.loads(text)
        except json.JSONDecodeError as e:
            raise ValueError(f"{self._path} is not valid JSON: {e}") from e
        if not isinstance(entry, dict):
            raise TypeError(f"{self._path} does not hold a JSON object")
        return entry

    def save(self, entry: dict[str, Any]) -> None:
        """Replace the journal, 0600, power-cut safe."""
        data = json.dumps(entry, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        try:
            atomic_write(self._path, data, mode=BACKUP_MODE)
        except OSError as e:
            raise WsbrdWriteError(f"Could not write {self._path}: {e}") from e

    def clear(self) -> None:
        """Remove the journal; none there is done."""
        with contextlib.suppress(FileNotFoundError):
            self._path.unlink()
