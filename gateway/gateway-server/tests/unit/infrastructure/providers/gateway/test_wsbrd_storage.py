# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for wsbrd's storage folder and the backup a name change takes.

wsbrd refuses to start on storage saved under another network name, so a
rename clears the folder, and an undo must put back exactly what was there:
the network keys, each node's keys and routes, and br-info. A damaged backup
must be found before anything is deleted.
"""

from __future__ import annotations

import json
import os
import stat
from typing import TYPE_CHECKING

import pytest

from src.core.gateway.exceptions import WsbrdWriteError
from src.core.gateway.ports import WsbrdStoragePort
from src.infrastructure.providers.gateway.wsbrd_storage import BACKUP_FOLDER, MANIFEST_FILE, WsbrdStorage

if TYPE_CHECKING:
    from pathlib import Path

pytestmark = pytest.mark.unit

CONF = "network_name = Lab-Net-3\r\nsize = MEDIUM\r\n"

FILES = {
    "br-info": b"pan_id = 0x1a2b\nnetwork_name = Lab\\x2dNet\\x2d3\n",
    "network-keys": b"gtk[0] = 00112233\n",
    "supp-0011223344556677": b"pmk = aa\n",
    "rpl-config": b"\x00\x01binary\xff",
}


def _rig(tmp_path: Path) -> tuple[WsbrdStorage, Path, Path]:
    storage = tmp_path / "storage"
    backup = tmp_path / "backup"
    storage.mkdir()
    backup.mkdir()
    for name, data in FILES.items():
        (storage / name).write_bytes(data)
    (storage / "network-keys").chmod(0o600)
    return WsbrdStorage(storage, backup), storage, backup


def _contents(folder: Path) -> dict[str, bytes]:
    return {p.name: p.read_bytes() for p in folder.iterdir()}


def test_it_is_a_storage_port(tmp_path: Path) -> None:
    storage, _, _ = _rig(tmp_path)
    assert isinstance(storage, WsbrdStoragePort)


def test_back_up_copies_the_config_and_every_file_with_a_manifest(tmp_path: Path) -> None:
    storage, _, backup = _rig(tmp_path)

    result = storage.back_up(CONF)

    folder = backup / BACKUP_FOLDER
    assert result.location == str(folder)
    assert result.files == len(FILES)
    assert _contents(folder / "storage") == FILES
    assert (folder / "wsbrd.conf").read_bytes() == CONF.encode()
    manifest = json.loads((folder / MANIFEST_FILE).read_text())
    assert sorted(f["path"] for f in manifest["files"]) == sorted(FILES)
    assert all(len(f["sha256"]) == 64 for f in manifest["files"])
    assert len(manifest["config"]["sha256"]) == 64
    # Every network key is in here: private to gateway-server.
    assert stat.S_IMODE(folder.stat().st_mode) == 0o700
    assert stat.S_IMODE((folder / "storage" / "br-info").stat().st_mode) == 0o600
    assert storage.backed_up_config() == CONF


def test_a_second_backup_replaces_the_first(tmp_path: Path) -> None:
    storage, store, backup = _rig(tmp_path)
    storage.back_up(CONF)
    (store / "neighbor-01").write_bytes(b"n\n")
    (store / "br-info").unlink()

    storage.back_up("network_name = Lab-Net-4\n")

    assert set(_contents(backup / BACKUP_FOLDER / "storage")) == (set(FILES) - {"br-info"}) | {"neighbor-01"}
    assert storage.backed_up_config() == "network_name = Lab-Net-4\n"
    assert sorted(p.name for p in backup.iterdir()) == [BACKUP_FOLDER]


def test_clear_deletes_every_entry(tmp_path: Path) -> None:
    storage, store, _ = _rig(tmp_path)
    (store / "sub").mkdir()
    (store / "sub" / "x").write_bytes(b"x")

    storage.clear()

    assert list(store.iterdir()) == []


def test_restore_puts_back_exactly_what_was_backed_up(tmp_path: Path) -> None:
    storage, store, _ = _rig(tmp_path)
    storage.back_up(CONF)
    storage.clear()
    (store / "br-info").write_bytes(b"network_name = Lab\\x2dNet\\x2d4\n")
    (store / "network-keys").write_bytes(b"new keys\n")

    storage.restore()

    assert _contents(store) == FILES
    assert stat.S_IMODE((store / "network-keys").stat().st_mode) == 0o600


def test_restore_refuses_a_damaged_backup_and_changes_nothing(tmp_path: Path) -> None:
    storage, store, backup = _rig(tmp_path)
    storage.back_up(CONF)
    (backup / BACKUP_FOLDER / "storage" / "network-keys").write_bytes(b"tampered\n")
    storage.clear()
    (store / "br-info").write_bytes(b"network_name = New\n")

    with pytest.raises(WsbrdWriteError, match="network-keys"):
        storage.restore()

    assert _contents(store) == {"br-info": b"network_name = New\n"}


def test_restore_and_the_config_need_a_backup(tmp_path: Path) -> None:
    storage, store, _ = _rig(tmp_path)

    with pytest.raises(WsbrdWriteError):
        storage.restore()
    with pytest.raises(WsbrdWriteError):
        storage.backed_up_config()
    assert _contents(store) == FILES


def test_a_damaged_config_copy_is_refused(tmp_path: Path) -> None:
    storage, _, backup = _rig(tmp_path)
    storage.back_up(CONF)
    (backup / BACKUP_FOLDER / "wsbrd.conf").write_bytes(b"network_name = X\n")

    with pytest.raises(WsbrdWriteError, match="wsbrd.conf"):
        storage.backed_up_config()


def test_an_empty_storage_folder_backs_up_and_restores_as_empty(tmp_path: Path) -> None:
    storage, store, _ = _rig(tmp_path)
    storage.clear()

    assert storage.back_up(CONF).files == 0
    (store / "br-info").write_bytes(b"x")
    storage.restore()

    assert list(store.iterdir()) == []


@pytest.mark.skipif(hasattr(os, "geteuid") and os.geteuid() == 0, reason="root ignores folder permissions")
def test_a_failed_backup_keeps_the_last_one(tmp_path: Path) -> None:
    storage, store, backup = _rig(tmp_path)
    storage.back_up(CONF)
    (store / "network-keys").chmod(0o000)
    try:
        with pytest.raises(WsbrdWriteError, match="network-keys"):
            storage.back_up("network_name = Lab-Net-4\n")
    finally:
        (store / "network-keys").chmod(0o600)

    assert storage.backed_up_config() == CONF
    assert sorted(p.name for p in backup.iterdir()) == [BACKUP_FOLDER]


@pytest.mark.skipif(hasattr(os, "geteuid") and os.geteuid() == 0, reason="root ignores folder permissions")
def test_storage_writable(tmp_path: Path) -> None:
    storage, store, _ = _rig(tmp_path)
    assert storage.storage_writable()
    store.chmod(0o500)
    try:
        assert not storage.storage_writable()
    finally:
        store.chmod(0o700)


def test_a_missing_storage_folder_is_not_writable(tmp_path: Path) -> None:
    assert not WsbrdStorage(tmp_path / "missing", tmp_path / "backup").storage_writable()
