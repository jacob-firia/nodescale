# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""A stand-in for the wsbrd container and its D-Bus values, for mock mode.

Development machines have no radio, no wsbrd and no Docker proxy, so in mock
mode (``DEV_ENABLE_DEV_ENDPOINTS``) this one object plays both: it answers
``WsbrdRadioPort.inspect`` as the container and ``read_running`` as wsbrd's
D-Bus properties. ``POST /api/v1/dev/wsbrd`` drives it.

``start_from_config`` starts it the way wsbrd starts: it refuses a config it
cannot read and storage saved under another network name -- and Docker's
``unless-stopped`` policy then keeps restarting it -- and otherwise runs on the
config and writes the name into br-info. So a hand edit to the dev copy of
wsbrd.conf followed by a start produces the same notice a gateway would.

``stop``, ``start`` and ``restart`` follow Docker: stopping a stopped radio or
starting a running one (a restart loop counts as running) changes nothing, and
every real start goes through ``start_from_config``. So the Wi-SUN card's size
change, start and restart behave here as they do against Docker, including a
start that wsbrd refuses.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any, Optional, Union

from src.core.gateway.ports import RadioInspection
from src.core.gateway.rules.wsbrd_conf import parse_br_info, parse_wsbrd_conf
from src.mesh.border_router.wsbrd_dbus import WisunRunningValues

if TYPE_CHECKING:
    from src.core.gateway.ports import WsbrdFilesPort

log = logging.getLogger(__name__)

BR_INFO_FILE = "br-info"

# Docker's State.Running is true for these, so start answers 304 on them.
_RUNNING_STATUSES = frozenset({"running", "restarting", "paused"})

# Marks an argument of set_state that was not passed, since None is a value.
_KEEP: Any = object()


def _escape_br_info_name(name: str) -> str:
    """Write a name as wsbrd does in br-info: every byte but a letter or digit as ``\\xNN``."""
    return "".join(chr(b) if chr(b).isascii() and chr(b).isalnum() else f"\\x{b:02x}" for b in name.encode("utf-8"))


class FakeWsbrdRadio:
    """The wsbrd container and its D-Bus values, simulated in memory."""

    def __init__(self, files: WsbrdFilesPort, storage_dir: Union[str, Path]) -> None:
        self._files = files
        self._storage_dir = Path(storage_dir)
        self.status = "running"
        self.dbus = True
        self.running_name: Optional[str] = None
        self.running_size: Optional[str] = None
        self.restart_count = 0
        self.started_at: Optional[str] = None
        # A size this radio will not start with, so the undo of a size change
        # can be tried on a laptop. wsbrd itself takes all six; a real radio
        # fails this way when its RCP firmware does not match.
        self.refuse_size: Optional[str] = None
        # A network name this radio will not start under, so the undo of a
        # rename's switch can be tried on a laptop. It fails as a radio whose
        # RCP stops answering does: after the name check, before br-info is
        # written.
        self.refuse_name: Optional[str] = None

    async def inspect(self) -> Optional[RadioInspection]:
        """The container's state, as Docker would report it."""
        return RadioInspection(
            status=self.status,
            restarting=self.status == "restarting",
            restart_count=self.restart_count,
            started_at=self.started_at,
            exit_code=1 if self.status in {"restarting", "exited"} else 0,
        )

    async def read_running(self, timeout_s: float = 2.0) -> Optional[WisunRunningValues]:
        """wsbrd's D-Bus values: only while it runs and answers."""
        del timeout_s
        if self.status != "running" or not self.dbus:
            return None
        return WisunRunningValues(network_name=self.running_name, size=self.running_size)

    async def stop(self) -> None:
        """Stop the radio; already stopped is done, as Docker's 304."""
        if self.status not in _RUNNING_STATUSES:
            return
        self.status = "exited"
        self.dbus = False
        self.running_name = None
        self.running_size = None
        log.info("Fake wsbrd: stopped")

    async def start(self) -> None:
        """Start on the current config; running or restarting already is done."""
        if self.status in _RUNNING_STATUSES:
            return
        self.start_from_config()

    async def restart(self) -> None:
        """Stop if running, then start on the current config."""
        await self.stop()
        self.start_from_config()

    def start_from_config(self) -> None:
        """Start as wsbrd would on the current wsbrd.conf and br-info."""
        config_read = self._files.read_config()
        if config_read.status != "ok" or config_read.text is None:
            # Nothing to read here means nothing to start on; in mock mode
            # with no folder at all, the card reports the settings unavailable
            # whatever the radio does, so leave it as it is.
            log.info("Fake wsbrd: config %s, start skipped", config_read.status)
            return
        conf = parse_wsbrd_conf(config_read.text)
        stored = self.stored_name()
        if conf.problems or conf.network_name is None:
            self._refuse(f"config refused: {[p.kind for p in conf.problems]}")
            return
        if stored is not None and stored != conf.network_name:
            self._refuse(f"storage belongs to {stored!r}, config names {conf.network_name!r}")
            return
        if self.refuse_size is not None and conf.size == self.refuse_size:
            self._refuse(f"set to refuse size {self.refuse_size}")
            return
        if self.refuse_name is not None and conf.network_name == self.refuse_name:
            self._refuse(f"set to refuse the name {self.refuse_name}")
            return
        self.status = "running"
        self.dbus = True
        self.running_name = conf.network_name
        self.running_size = conf.size
        # Docker's RestartCount counts restarts since the last deliberate start.
        self.restart_count = 0
        self.started_at = datetime.now(UTC).isoformat().replace("+00:00", "Z")
        self.write_stored_name(conf.network_name)
        log.info("Fake wsbrd: running as %s, size %s", self.running_name, self.running_size)

    def _refuse(self, reason: str) -> None:
        self.status = "restarting"
        self.dbus = False
        self.running_name = None
        self.running_size = None
        self.restart_count += 1
        log.info("Fake wsbrd: will not start (%s)", reason)

    def set_state(
        self,
        *,
        status: Any = _KEEP,
        dbus: Any = _KEEP,
        running_name: Any = _KEEP,
        running_size: Any = _KEEP,
        restart_count: Any = _KEEP,
        refuse_size: Any = _KEEP,
        refuse_name: Any = _KEEP,
    ) -> None:
        """Override any of the values directly; those not passed are kept."""
        if status is not _KEEP:
            self.status = status
        if dbus is not _KEEP:
            self.dbus = dbus
        if running_name is not _KEEP:
            self.running_name = running_name
        if running_size is not _KEEP:
            self.running_size = running_size
        if restart_count is not _KEEP:
            self.restart_count = restart_count
        if refuse_size is not _KEEP:
            self.refuse_size = refuse_size
        if refuse_name is not _KEEP:
            self.refuse_name = refuse_name

    def stored_name(self) -> Optional[str]:
        """The name in br-info, as the card reads it."""
        return parse_br_info(self._files.read_br_info())

    def write_stored_name(self, name: Optional[str]) -> None:
        """Write br-info with this name, or remove it for None or an empty name."""
        path = self._storage_dir / BR_INFO_FILE
        if not name:
            path.unlink(missing_ok=True)
            return
        self._storage_dir.mkdir(parents=True, exist_ok=True)
        path.write_text(f"pan_id = 0x1a2b\nnetwork_name = {_escape_br_info_name(name)}\n")

    def snapshot(self) -> dict[str, Any]:
        """Every value the dev route can set, as they stand now."""
        return {
            "status": self.status,
            "dbus": self.dbus,
            "running_name": self.running_name,
            "running_size": self.running_size,
            "restart_count": self.restart_count,
            "stored_name": self.stored_name(),
            "refuse_size": self.refuse_size,
            "refuse_name": self.refuse_name,
        }
