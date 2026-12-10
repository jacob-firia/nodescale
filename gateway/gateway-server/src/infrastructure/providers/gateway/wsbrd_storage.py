# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""wsbrd's storage folder, and the backup a change of network name takes of it.

Implements ``WsbrdStoragePort`` (``src/core/gateway/ports.py``). The folders
are the host's ``/opt/gateway/wsbrd/storage`` and ``/opt/gateway/wsbrd/backup``,
bind-mounted into gateway-server by ``deploy/compose.yml``. The
deploy script makes gateway-server's user (uid 1000) the owner of both
folders, so it may delete and create entries in storage even though wsbrd,
as root, wrote them.

wsbrd stores its network state there: br-info (the network name and PAN it
belongs to), network-keys, and a supp-, neighbor- and rpl- file per node.
wsbrd refuses to start when br-info names another network, so a rename must
clear the folder; nothing in it is any use under a new name. The deploy
script clears a rename the same way, deleting every entry rather than
wsbrd's own file patterns, which also covers a file a later wsbrd adds.

The backup is one folder, ``network-backup``, holding wsbrd.conf, a copy of
every storage file, and a manifest with each file's size, mode and sha256.
It is built beside the old one and swapped in only when complete, so a
failed backup leaves the last good one; and an undo checks every sha256
before it deletes anything, so a damaged backup changes nothing. Everything
in it is 0600 in a 0700 folder: it holds the network keys.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import logging
import os
import shutil
from pathlib import Path
from typing import Any, Union

from src.core.gateway.exceptions import WsbrdWriteError
from src.core.gateway.ports import NetworkBackup
from src.core.shared.clock import now

log = logging.getLogger(__name__)

#: The one backup a change of network name keeps, in the backup folder.
BACKUP_FOLDER = "network-backup"
MANIFEST_FILE = "manifest.json"
CONFIG_COPY = "wsbrd.conf"
STORAGE_COPY = "storage"

MANIFEST_VERSION = 1

_FOLDER_MODE = 0o700
_FILE_MODE = 0o600

# The text the reader gives is decoded this way, so encoding it back the same
# way gives the same bytes, including any that are not UTF-8.
_ENCODING = "utf-8"
_ERRORS = "surrogateescape"


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _write_file(path: Path, data: bytes, mode: int) -> None:
    """Create ``path`` with ``data`` and ``mode`` (not the umask's), flushed to disk."""
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, mode)
    try:
        os.fchmod(fd, mode)
        view = memoryview(data)
        while view:
            view = view[os.write(fd, view) :]
        os.fsync(fd)
    finally:
        os.close(fd)


def _fsync_folder(folder: Path) -> None:
    fd = os.open(folder, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


class WsbrdStorage:
    """wsbrd's storage folder and its backup in the backup folder."""

    def __init__(self, storage_dir: Union[str, Path], backup_dir: Union[str, Path]) -> None:
        self._storage = Path(storage_dir)
        self._backup_dir = Path(backup_dir)
        self._backup = self._backup_dir / BACKUP_FOLDER

    def storage_writable(self) -> bool:
        """Whether gateway-server can delete and create entries in the storage folder."""
        return self._storage.is_dir() and os.access(self._storage, os.W_OK | os.X_OK)

    def backup_location(self) -> str:
        """The backup folder, as gateway-server sees it."""
        return str(self._backup)

    # ── Back up ──────────────────────────────────────────────────────────

    def back_up(self, config_text: str) -> NetworkBackup:
        """Copy ``config_text`` and every storage file into a new backup, replacing the last one."""
        building = self._backup_dir / f".{BACKUP_FOLDER}.tmp"
        try:
            self._remove(building)
            files = self._build(building, config_text.encode(_ENCODING, _ERRORS))
            self._swap_in(building)
        except OSError as e:
            with contextlib.suppress(OSError):
                self._remove(building)
            raise WsbrdWriteError(f"Could not back up wsbrd's network data into {self._backup}: {e}") from e
        log.info("wsbrd storage backed up: %d files in %s", files, self._backup)
        return NetworkBackup(location=str(self._backup), files=files)

    def _build(self, folder: Path, config: bytes) -> int:
        folder.mkdir(mode=_FOLDER_MODE)
        folder.chmod(_FOLDER_MODE)
        copy = folder / STORAGE_COPY
        copy.mkdir(mode=_FOLDER_MODE)
        _write_file(folder / CONFIG_COPY, config, _FILE_MODE)
        entries: list[dict[str, Any]] = []
        for source in self._storage_files():
            relative = source.relative_to(self._storage)
            data = source.read_bytes()
            target = copy / relative
            target.parent.mkdir(mode=_FOLDER_MODE, parents=True, exist_ok=True)
            _write_file(target, data, _FILE_MODE)
            if _sha256(target.read_bytes()) != _sha256(data):
                raise OSError(f"the copy of {relative} does not match it")
            entries.append(
                {
                    "path": relative.as_posix(),
                    "size": len(data),
                    "mode": source.stat().st_mode & 0o777,
                    "sha256": _sha256(data),
                }
            )
        manifest = {
            "version": MANIFEST_VERSION,
            "createdAt": now().isoformat(),
            "config": {"path": CONFIG_COPY, "size": len(config), "sha256": _sha256(config)},
            "files": entries,
        }
        _write_file(folder / MANIFEST_FILE, json.dumps(manifest, indent=1).encode(), _FILE_MODE)
        _fsync_folder(copy)
        _fsync_folder(folder)
        return len(entries)

    def _storage_files(self) -> list[Path]:
        """Every file under the storage folder, sorted; refuses anything a copy could not restore."""
        files: list[Path] = []
        for path in sorted(self._storage.rglob("*")):
            if path.is_symlink() or not (path.is_file() or path.is_dir()):
                raise OSError(f"{path.relative_to(self._storage)} in wsbrd's storage is not a plain file")
            if path.is_file():
                files.append(path)
        return files

    def _swap_in(self, building: Path) -> None:
        """Make ``building`` the backup; the old one goes only once the new one is in place."""
        old = self._backup_dir / f".{BACKUP_FOLDER}.old"
        self._remove(old)
        if self._backup.exists():
            self._backup.rename(old)
        building.rename(self._backup)
        _fsync_folder(self._backup_dir)
        self._remove(old)

    # ── Read the backup ──────────────────────────────────────────────────

    def _manifest(self) -> dict[str, Any]:
        try:
            manifest = json.loads((self._backup / MANIFEST_FILE).read_text())
        except FileNotFoundError as e:
            raise WsbrdWriteError(f"There is no backup of wsbrd's network data in {self._backup}") from e
        except (OSError, ValueError) as e:
            raise WsbrdWriteError(f"The backup's manifest in {self._backup} cannot be read: {e}") from e
        if not isinstance(manifest, dict) or manifest.get("version") != MANIFEST_VERSION:
            raise WsbrdWriteError(f"The backup's manifest in {self._backup} is not one this gateway wrote")
        return manifest

    def _checked(self, path: Path, entry: dict[str, Any], name: str) -> bytes:
        try:
            data = path.read_bytes()
        except OSError as e:
            raise WsbrdWriteError(f"The backup's copy of {name} in {self._backup} cannot be read: {e}") from e
        if _sha256(data) != entry.get("sha256"):
            raise WsbrdWriteError(f"The backup's copy of {name} in {self._backup} does not match its checksum")
        return data

    def backed_up_config(self) -> str:
        """The text of wsbrd.conf in the backup, checked against its sha256."""
        manifest = self._manifest()
        data = self._checked(self._backup / CONFIG_COPY, manifest["config"], CONFIG_COPY)
        return data.decode(_ENCODING, _ERRORS)

    # ── Clear and restore ────────────────────────────────────────────────

    def clear(self) -> None:
        """Delete every entry in the storage folder."""
        try:
            for entry in list(self._storage.iterdir()):
                self._remove(entry)
            _fsync_folder(self._storage)
        except OSError as e:
            raise WsbrdWriteError(f"Could not clear wsbrd's network data in {self._storage}: {e}") from e
        log.info("wsbrd storage cleared")

    def restore(self) -> None:
        """Make the storage folder exactly what the backup holds; check the backup first."""
        manifest = self._manifest()
        files: list[tuple[str, bytes, int]] = []
        for entry in manifest.get("files", []):
            relative = str(entry["path"])
            if Path(relative).is_absolute() or ".." in Path(relative).parts:
                raise WsbrdWriteError(f"The backup in {self._backup} names a file outside storage: {relative}")
            data = self._checked(self._backup / STORAGE_COPY / relative, entry, relative)
            files.append((relative, data, int(entry.get("mode", _FILE_MODE))))
        self.clear()
        try:
            for relative, data, mode in files:
                target = self._storage / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                _write_file(target, data, mode)
            _fsync_folder(self._storage)
        except OSError as e:
            raise WsbrdWriteError(
                f"Could not put wsbrd's network data back into {self._storage} from {self._backup}: {e}"
            ) from e
        log.info("wsbrd storage restored: %d files from %s", len(files), self._backup)

    @staticmethod
    def _remove(path: Path) -> None:
        if path.is_dir() and not path.is_symlink():
            shutil.rmtree(path)
        elif path.exists() or path.is_symlink():
            path.unlink()
