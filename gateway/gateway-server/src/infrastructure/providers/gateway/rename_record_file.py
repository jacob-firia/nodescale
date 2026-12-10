# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The network rename's record, kept beside wsbrd's backups.

Implements ``RenameRecordPort`` (``src/core/gateway/ports.py``). A rename
writes a small JSON record after every change: its id, the old and new
names, its state, and every node with its result. On start-up gateway-server
loads it and carries on, so a rename survives a gateway-server restart and a
cancel still reaches every node that was sent the new name.

The record lives in wsbrd's backup folder (``/opt/gateway/wsbrd/backup`` on
the host), which gateway-server owns and which outlives its container. Each
write goes through ``atomic_write``: a power cut leaves the old record or the
new one. It is 0600 like the rest of that folder, which also holds copies of
wsbrd's network keys.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any, Optional, Union

from src.core.gateway.exceptions import WsbrdWriteError
from src.infrastructure.providers.gateway.wsbrd_config_writer import BACKUP_MODE, atomic_write

log = logging.getLogger(__name__)

RECORD_FILE = "network-rename.json"


class RenameRecordFile:
    """``network-rename.json`` in the wsbrd backup folder."""

    def __init__(self, backup_dir: Union[str, Path]) -> None:
        self._path = Path(backup_dir) / RECORD_FILE

    def load(self) -> Optional[dict[str, Any]]:
        """The saved record, or None when there is none."""
        try:
            text = self._path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return None
        try:
            record = json.loads(text)
        except json.JSONDecodeError as e:
            raise ValueError(f"{self._path} is not valid JSON: {e}") from e
        if not isinstance(record, dict):
            raise TypeError(f"{self._path} does not hold a JSON object")
        return record

    def save(self, record: dict[str, Any]) -> None:
        """Replace the record, 0600, power-cut safe."""
        data = json.dumps(record, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        try:
            atomic_write(self._path, data, mode=BACKUP_MODE)
        except OSError as e:
            raise WsbrdWriteError(f"Could not write {self._path}: {e}") from e
