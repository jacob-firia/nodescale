# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The agent token revocations, in one file on the data volume.

A file rather than a table, so the agent lane needs no database migration. It
holds the key ids revoked (every token a revoked key signed is refused), and
the token ids revoked one by one before they expire. Token ids past their
expiry are dropped on each write, so the file stays the size of what is live.

Gateways that minted their own agent tokens kept each one's record here, under
``tokens``. The gateway mints none now, and refuses those tokens anyway, so
those records are dropped at the next write; the revocations stay, since
a trusted cloud's tokens still answer to them.
"""

from __future__ import annotations

import json
import logging
import threading
import time
from typing import TYPE_CHECKING, Any

from src.infrastructure.providers.gateway.wsbrd_config_writer import atomic_write

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

log = logging.getLogger(__name__)

FILE_MODE = 0o600


class AgentTokenRegistry:
    """Revocations, read once and written through on each change."""

    def __init__(self, path: Path, *, clock: Callable[[], float] = time.time) -> None:
        self._path = path
        self._clock = clock
        self._lock = threading.Lock()
        self._revoked: dict[str, int] = {}
        self._revoked_kids: set[str] = set()
        self._load()

    def _load(self) -> None:
        try:
            document = json.loads(self._path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return
        except (OSError, ValueError):
            # Refusing every agent is safer than trusting a file we cannot read:
            # a revocation lost to corruption would reopen a revoked token.
            log.exception("Could not read the agent token file %s; every agent token is refused", self._path)
            self._revoked_kids.add("*")
            return
        self._revoked = {str(k): int(v) for k, v in document.get("revoked", {}).items()}
        self._revoked_kids = {str(k) for k in document.get("revoked_kids", [])}

    def _save(self) -> None:
        now = int(self._clock())
        self._revoked = {j: exp for j, exp in self._revoked.items() if exp > now}
        document: dict[str, Any] = {
            "version": 1,
            "revoked": self._revoked,
            "revoked_kids": sorted(self._revoked_kids - {"*"}),
        }
        self._path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        atomic_write(self._path, (json.dumps(document, indent=2) + "\n").encode("utf-8"), mode=FILE_MODE)

    def _is_revoked(self, jti: str, kid: str) -> bool:
        return jti in self._revoked or kid in self._revoked_kids or "*" in self._revoked_kids

    def revoke_key(self, kid: str) -> None:
        with self._lock:
            self._revoked_kids.add(kid)
            self._save()

    def is_revoked(self, jti: str, kid: str) -> bool:
        with self._lock:
            return self._is_revoked(jti, kid)
