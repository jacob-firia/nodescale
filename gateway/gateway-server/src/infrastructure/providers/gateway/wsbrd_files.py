# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Read wsbrd's config file and stored network name from their folders.

Implements ``WsbrdFilesPort`` (``src/core/gateway/ports.py``). The folders are
the host's ``/opt/gateway/wsbrd/config`` and ``/opt/gateway/wsbrd/storage``,
bind-mounted into gateway-server (``deploy/compose.yml``). Both
are read fresh on every call, so a hand edit shows on the next page load.

Deploy and update tooling can keep the compose file already on a
gateway, so this code can run where the mounts were never added. The config
folder is then simply absent inside the container, which reads as
``not_mounted`` -- a state the caller can explain -- rather than an error.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Optional, Union

from src.core.gateway.ports import WsbrdConfigRead

log = logging.getLogger(__name__)

CONFIG_FILE = "wsbrd.conf"

# wsbrd's storage prefix is its folder, so the file is <storage>/br-info.
BR_INFO_FILE = "br-info"


class WsbrdFileReader:
    """wsbrd.conf and br-info, read from their mounted folders."""

    def __init__(self, config_dir: Union[str, Path], storage_dir: Union[str, Path]) -> None:
        self._config_dir = Path(config_dir)
        self._storage_dir = Path(storage_dir)

    def read_config(self) -> WsbrdConfigRead:
        """Read wsbrd.conf, or say why it could not be read."""
        if not self._config_dir.is_dir():
            return WsbrdConfigRead(status="not_mounted")
        try:
            raw = (self._config_dir / CONFIG_FILE).read_bytes()
        except FileNotFoundError:
            return WsbrdConfigRead(status="missing")
        except OSError as e:
            log.warning("wsbrd.conf could not be read: %s", e)
            return WsbrdConfigRead(status="unreadable")
        # surrogateescape keeps any byte that is not UTF-8, so the parser sees
        # the name exactly as wsbrd does instead of the read failing.
        return WsbrdConfigRead(status="ok", text=raw.decode("utf-8", errors="surrogateescape"))

    def read_br_info(self) -> Optional[str]:
        """The text of br-info, or None when there is none to read."""
        try:
            raw = (self._storage_dir / BR_INFO_FILE).read_bytes()
        except FileNotFoundError:
            return None
        except OSError as e:
            log.debug("wsbrd br-info could not be read: %s", e)
            return None
        return raw.decode("utf-8", errors="surrogateescape")
