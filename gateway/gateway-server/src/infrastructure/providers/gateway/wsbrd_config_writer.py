# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Replace wsbrd.conf without ever leaving half a file, and keep backups of it.

Implements ``WsbrdConfigWriterPort`` (``src/core/gateway/ports.py``). The
folders are the host's ``/opt/gateway/wsbrd/config`` and
``/opt/gateway/wsbrd/backup``, bind-mounted into gateway-server by
``deploy/compose.yml``. The deploy script makes gateway-server's
user (uid 1000) their owner; wsbrd, as root, reads the file whoever owns it.

Gateways run on remote sites and lose power without warning, so a write is a
new file beside the old one, flushed to disk, then renamed over it, and the
folder flushed so the rename itself survives a cut (``atomic_write``). The
rename happens inside the mounted folder, which is why the whole folder is
mounted rather than the one file: renaming over a single-file bind mount
fails.

The config is written 0644 whatever the process umask: the deploy script
reads it without sudo. Backups are 0600 in a 0700 folder, because the same
folder holds copies of wsbrd's network keys.
"""

from __future__ import annotations

import contextlib
import logging
import os
from pathlib import Path
from typing import TYPE_CHECKING, Union

from src.core.gateway.exceptions import WsbrdWriteError
from src.core.shared.clock import now

if TYPE_CHECKING:
    from src.core.gateway.ports import WsbrdFolder

log = logging.getLogger(__name__)

CONFIG_FILE = "wsbrd.conf"

#: How many config backups to keep; each change adds one.
BACKUPS_KEPT = 5

CONFIG_MODE = 0o644
BACKUP_MODE = 0o600

# The text the reader gives is decoded this way, so encoding it back the same
# way gives the same bytes, including any that are not UTF-8.
_ENCODING = "utf-8"
_ERRORS = "surrogateescape"


def atomic_write(path: Path, data: bytes, *, mode: int) -> None:
    """Replace ``path`` with ``data`` so that a power cut leaves the old file or the new one.

    Writes ``.<name>.tmp`` in the same folder (removing one a cut left
    behind), sets ``mode`` (not the umask's), flushes it, renames it over
    ``path``, then flushes the folder so the rename is on disk too.

    Raises:
        OSError: The file is left as it was; the temp file is removed.
    """
    folder = path.parent
    tmp = folder / f".{path.name}.tmp"
    with contextlib.suppress(FileNotFoundError):
        tmp.unlink()
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, mode)
    try:
        try:
            os.fchmod(fd, mode)
            _write_all(fd, data)
            os.fsync(fd)
        finally:
            os.close(fd)
        tmp.replace(path)
    except BaseException:
        with contextlib.suppress(OSError):
            tmp.unlink()
        raise
    _fsync_folder(folder)


def _write_all(fd: int, data: bytes) -> None:
    """``os.write`` until every byte is out; one call may write fewer."""
    view = memoryview(data)
    while view:
        view = view[os.write(fd, view) :]


def _fsync_folder(folder: Path) -> None:
    """Flush a folder's entries, so a rename inside it survives a power cut."""
    fd = os.open(folder, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


class WsbrdConfigWriter:
    """wsbrd.conf in its config folder, and dated copies of it in the backup folder."""

    def __init__(self, config_dir: Union[str, Path], backup_dir: Union[str, Path]) -> None:
        self._config_dir = Path(config_dir)
        self._backup_dir = Path(backup_dir)

    def folders_not_writable(self) -> list[WsbrdFolder]:
        """The folders gateway-server cannot write into, config first."""
        missing: list[WsbrdFolder] = []
        if not _writable_folder(self._config_dir):
            missing.append("config")
        if not _writable_folder(self._backup_dir):
            missing.append("backup")
        return missing

    def back_up_config(self, text: str) -> str:
        """Save ``text`` as ``wsbrd.conf.<UTC time>Z.bak`` and keep the newest few."""
        stamp = now().strftime("%Y%m%dT%H%M%S%fZ")
        data = text.encode(_ENCODING, _ERRORS)
        for attempt in range(100):
            suffix = "" if attempt == 0 else f"-{attempt}"
            name = f"{CONFIG_FILE}.{stamp}{suffix}.bak"
            try:
                fd = os.open(self._backup_dir / name, os.O_WRONLY | os.O_CREAT | os.O_EXCL, BACKUP_MODE)
            except FileExistsError:
                continue
            except OSError as e:
                raise WsbrdWriteError(f"Could not write a backup of wsbrd.conf in {self._backup_dir}: {e}") from e
            try:
                self._fill_backup(fd, name, data)
            finally:
                os.close(fd)
            self._prune_backups()
            log.info("wsbrd.conf backed up as %s", name)
            return name
        raise WsbrdWriteError(f"Could not name a new backup of wsbrd.conf in {self._backup_dir}")

    def _fill_backup(self, fd: int, name: str, data: bytes) -> None:
        try:
            os.fchmod(fd, BACKUP_MODE)
            _write_all(fd, data)
            os.fsync(fd)
        except OSError as e:
            with contextlib.suppress(OSError):
                (self._backup_dir / name).unlink()
            raise WsbrdWriteError(f"Could not write the backup {self._backup_dir / name}: {e}") from e

    def _prune_backups(self) -> None:
        """Delete all but the newest ``BACKUPS_KEPT`` config backups; the names sort by time."""
        backups = sorted(self._backup_dir.glob(f"{CONFIG_FILE}.*.bak"))
        for old in backups[:-BACKUPS_KEPT]:
            try:
                old.unlink()
            except OSError as e:
                # An extra old backup costs a few hundred bytes; not worth failing a change over.
                log.warning("Could not delete the old wsbrd.conf backup %s: %s", old, e)

    def read_backup(self, name: str) -> str:
        """The text of a backup this writer made."""
        try:
            return (self._backup_dir / Path(name).name).read_bytes().decode(_ENCODING, _ERRORS)
        except OSError as e:
            raise WsbrdWriteError(f"Could not read the backup {self._backup_dir / name}: {e}") from e

    def write_config(self, text: str) -> None:
        """Replace wsbrd.conf with ``text``, 0644, power-cut safe."""
        path = self._config_dir / CONFIG_FILE
        try:
            atomic_write(path, text.encode(_ENCODING, _ERRORS), mode=CONFIG_MODE)
        except OSError as e:
            raise WsbrdWriteError(f"Could not write {path}: {e}") from e
        log.info("wsbrd.conf written (%d bytes)", len(text))


def _writable_folder(folder: Path) -> bool:
    return folder.is_dir() and os.access(folder, os.W_OK | os.X_OK)
