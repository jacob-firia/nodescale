# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Firmware rollout settings: load and save the settings file.

Reusable outside the HTTP layer: the rollout coordinator reads the settings on
every orchestration tick, and each multicast campaign and update reads its
pacing from them. A read costs one ``stat`` of the file; it is parsed again only
when that file changed (its modification time, size or inode moved), or after a
save here. So a save, or an edit by hand, counts from the next read, and the
5 s tick does not read and parse the file on the event loop each time.

On a gateway the file sits on the gateway-server data volume, so a deploy that
replaces the container keeps it. The save never creates the file's folder: on
a gateway that folder is the volume's mount point, and creating it would turn
a missing mount into settings silently written inside the container.
"""

from __future__ import annotations

import contextlib
import errno
import json
import logging
import os
import tempfile
from pathlib import Path

from src.core.firmware.use_cases.schemas.firmware_responses import FirmwareSettings

log = logging.getLogger(__name__)


DEFAULT_SETTINGS = FirmwareSettings()


class FirmwareSettingsStorageError(Exception):
    """The settings could not be stored; ``cause`` says why in words, without an errno."""

    def __init__(self, settings_path: Path, cause: str) -> None:
        self.settings_path = settings_path
        self.cause = cause
        super().__init__(f"{cause} ({settings_path})")


# What identifies one version of a settings file: a save renames a new file into
# place, so the inode moves even when the size and modification time do not.
_Stamp = tuple[int, int, int]

# The settings each file held when it was last parsed, with that version's stamp.
_parsed: dict[Path, tuple[_Stamp, FirmwareSettings]] = {}


def _stamp(settings_path: Path) -> _Stamp | None:
    try:
        st = settings_path.stat()
    except OSError:
        return None
    return (st.st_mtime_ns, st.st_size, st.st_ino)


def load_firmware_settings(settings_path: Path) -> FirmwareSettings:
    """The settings the file holds, each call a copy of its own; fresh defaults on any error.

    Parsed again only when the file changed since it was last parsed.
    """
    stamp = _stamp(settings_path)
    if stamp is None:
        _parsed.pop(settings_path, None)
        return FirmwareSettings()
    held = _parsed.get(settings_path)
    if held is not None and held[0] == stamp:
        return held[1].model_copy()
    try:
        data = json.loads(settings_path.read_text())
        loaded = FirmwareSettings(**data)
    except Exception as e:  # noqa: BLE001
        log.warning("Failed to load firmware settings from %s: %s", settings_path, e)
        _parsed.pop(settings_path, None)
        return FirmwareSettings()
    _parsed[settings_path] = (stamp, loaded)
    return loaded.model_copy()


def save_firmware_settings(settings_path: Path, fw_settings: FirmwareSettings) -> None:
    """Replace the settings file whole, or leave it as it was.

    The new content is written to a temporary file in the same folder, flushed
    to disk, then renamed over the old file, so a power cut mid-save leaves
    either the old settings or the new ones, never a truncated file that the
    loader would replace with defaults.

    Raises:
        FirmwareSettingsStorageError: the file could not be written; nothing changed.
    """
    folder = settings_path.parent
    tmp_path: Path | None = None
    try:
        fd, tmp_name = tempfile.mkstemp(prefix=f".{settings_path.name}.", suffix=".tmp", dir=folder)
        tmp_path = Path(tmp_name)
        # mkstemp makes the file owner-only; keep the mode a plain write gives.
        os.fchmod(fd, 0o644)
        with os.fdopen(fd, "w", encoding="utf-8") as tmp:
            tmp.write(fw_settings.model_dump_json(indent=2))
            tmp.flush()
            os.fsync(tmp.fileno())
        tmp_path.replace(settings_path)
        tmp_path = None
        _parsed.pop(settings_path, None)
        _fsync_folder(folder)
    except OSError as e:
        raise FirmwareSettingsStorageError(settings_path, _describe(e, folder)) from e
    finally:
        if tmp_path is not None:
            with contextlib.suppress(OSError):
                tmp_path.unlink()


def _fsync_folder(folder: Path) -> None:
    """Make the rename itself durable. Best effort: not every platform can open a folder."""
    try:
        dir_fd = os.open(folder, os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(dir_fd)
    except OSError:
        pass
    finally:
        os.close(dir_fd)


def _describe(e: OSError, folder: Path) -> str:
    """The storage cause in words a support engineer can act on."""
    if e.errno == errno.ENOENT and not folder.is_dir():
        return f"the folder {folder} does not exist"
    if e.errno in (errno.EACCES, errno.EPERM):
        return f"the gateway-server user may not write to {folder}"
    if e.errno in (errno.ENOSPC, errno.EDQUOT):
        return f"no space left on the storage holding {folder}"
    if e.errno == errno.EROFS:
        return f"{folder} is on a read-only filesystem"
    reason = os.strerror(e.errno).lower() if e.errno else (e.strerror or type(e).__name__)
    return f"writing to {folder} failed: {reason}"
