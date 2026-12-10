# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for replacing wsbrd.conf and keeping backups of it.

A gateway in the field loses power without warning, so the config must be
either the old file or the new one after a cut, never half of each; wsbrd
reads a truncated file as a different network. And the deploy script reads
the file without sudo, so its mode stays 0644 whatever the umask says.
"""

from __future__ import annotations

import os
import stat
from datetime import UTC, datetime
from typing import TYPE_CHECKING

import pytest

from src.core.gateway.exceptions import WsbrdWriteError
from src.core.gateway.ports import WsbrdConfigWriterPort
from src.core.shared.clock import TestClock, reset_clock, set_clock
from src.infrastructure.providers.gateway.wsbrd_config_writer import (
    BACKUPS_KEPT,
    WsbrdConfigWriter,
    atomic_write,
)

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

pytestmark = pytest.mark.unit

ORIGINAL = "network_name = Lab-Net-3\r\nsize = MEDIUM\r\n"


@pytest.fixture
def clock() -> Iterator[TestClock]:
    test_clock = TestClock(start=datetime(2026, 10, 7, 9, 30, 0, tzinfo=UTC).timestamp())
    set_clock(test_clock)
    yield test_clock
    reset_clock()


@pytest.fixture
def folders(tmp_path: Path) -> tuple[Path, Path]:
    config = tmp_path / "config"
    backup = tmp_path / "backup"
    config.mkdir()
    backup.mkdir()
    (config / "wsbrd.conf").write_bytes(ORIGINAL.encode())
    (config / "wsbrd.conf").chmod(0o600)
    return config, backup


def _mode(path: Path) -> int:
    return stat.S_IMODE(path.stat().st_mode)


def test_satisfies_the_writer_port(folders: tuple[Path, Path]) -> None:
    assert isinstance(WsbrdConfigWriter(*folders), WsbrdConfigWriterPort)


def test_write_replaces_the_file_byte_for_byte_at_0644(folders: tuple[Path, Path]) -> None:
    config, backup = folders
    old_umask = os.umask(0o077)
    try:
        WsbrdConfigWriter(config, backup).write_config("network_name = Lab-Net-3\r\nsize = LARGE\r\n")
    finally:
        os.umask(old_umask)
    path = config / "wsbrd.conf"
    assert path.read_bytes() == b"network_name = Lab-Net-3\r\nsize = LARGE\r\n"
    assert _mode(path) == 0o644
    assert sorted(p.name for p in config.iterdir()) == ["wsbrd.conf"]


def test_write_keeps_bytes_that_are_not_utf8(folders: tuple[Path, Path]) -> None:
    """The reader decodes with surrogateescape; writing must give back the same bytes."""
    config, backup = folders
    text = b"network_name = caf\xe9\nsize = LARGE\n".decode("utf-8", errors="surrogateescape")
    WsbrdConfigWriter(config, backup).write_config(text)
    assert (config / "wsbrd.conf").read_bytes() == b"network_name = caf\xe9\nsize = LARGE\n"


def test_a_stale_temp_file_is_replaced(folders: tuple[Path, Path]) -> None:
    """A temp file left by a power cut mid-write does not block the next write."""
    config, backup = folders
    (config / ".wsbrd.conf.tmp").write_text("half a fi")
    WsbrdConfigWriter(config, backup).write_config("size = SMALL\n")
    assert (config / "wsbrd.conf").read_text() == "size = SMALL\n"
    assert not (config / ".wsbrd.conf.tmp").exists()


def test_a_failed_write_leaves_the_original(folders: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch) -> None:
    config, backup = folders

    def no_space(*_: object) -> None:
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(os, "fsync", no_space)
    with pytest.raises(WsbrdWriteError, match="No space left"):
        WsbrdConfigWriter(config, backup).write_config("size = LARGE\n")
    assert (config / "wsbrd.conf").read_bytes() == ORIGINAL.encode()
    assert sorted(p.name for p in config.iterdir()) == ["wsbrd.conf"]


@pytest.mark.skipif(hasattr(os, "geteuid") and os.geteuid() == 0, reason="root ignores folder permissions")
def test_a_folder_it_cannot_write_is_an_error(folders: tuple[Path, Path]) -> None:
    config, backup = folders
    config.chmod(0o555)
    try:
        with pytest.raises(WsbrdWriteError):
            WsbrdConfigWriter(config, backup).write_config("size = LARGE\n")
    finally:
        config.chmod(0o755)
    assert (config / "wsbrd.conf").read_bytes() == ORIGINAL.encode()


def test_backup_copies_the_text_into_a_dated_private_file(folders: tuple[Path, Path], clock: TestClock) -> None:
    del clock
    config, backup = folders
    name = WsbrdConfigWriter(config, backup).back_up_config(ORIGINAL)
    assert name == "wsbrd.conf.20261007T093000000000Z.bak"
    copy = backup / name
    assert copy.read_bytes() == ORIGINAL.encode()
    # The backup folder also holds wsbrd's network keys; nothing in it is for others.
    assert _mode(copy) == 0o600


def test_backups_keep_the_newest_five(folders: tuple[Path, Path], clock: TestClock) -> None:
    config, backup = folders
    (backup / "br-info.20261001T000000000000Z.bak").write_text("not a config backup")
    writer = WsbrdConfigWriter(config, backup)
    names = []
    for minute in range(BACKUPS_KEPT + 2):
        clock.set_time(datetime(2026, 10, 7, 9, minute, 0, tzinfo=UTC))
        names.append(writer.back_up_config(f"size = {minute}\n"))
    kept = sorted(p.name for p in backup.glob("wsbrd.conf.*.bak"))
    assert kept == names[-BACKUPS_KEPT:]
    # Pruning touches only config backups.
    assert (backup / "br-info.20261001T000000000000Z.bak").exists()


def test_two_backups_in_the_same_instant_both_survive(folders: tuple[Path, Path], clock: TestClock) -> None:
    del clock
    config, backup = folders
    writer = WsbrdConfigWriter(config, backup)
    first = writer.back_up_config("size = SMALL\n")
    second = writer.back_up_config("size = LARGE\n")
    assert first != second
    assert (backup / first).read_text() == "size = SMALL\n"
    assert (backup / second).read_text() == "size = LARGE\n"


def test_backup_into_a_missing_folder_is_an_error(tmp_path: Path) -> None:
    config = tmp_path / "config"
    config.mkdir()
    with pytest.raises(WsbrdWriteError, match="backup"):
        WsbrdConfigWriter(config, tmp_path / "absent").back_up_config(ORIGINAL)


def test_read_backup_returns_the_saved_text(folders: tuple[Path, Path], clock: TestClock) -> None:
    del clock
    config, backup = folders
    writer = WsbrdConfigWriter(config, backup)
    name = writer.back_up_config(ORIGINAL)
    assert writer.read_backup(name) == ORIGINAL


@pytest.mark.skipif(hasattr(os, "geteuid") and os.geteuid() == 0, reason="root ignores folder permissions")
def test_folders_not_writable_names_each(folders: tuple[Path, Path], tmp_path: Path) -> None:
    config, backup = folders
    assert WsbrdConfigWriter(config, backup).folders_not_writable() == []
    config.chmod(0o555)
    try:
        assert WsbrdConfigWriter(config, tmp_path / "absent").folders_not_writable() == ["config", "backup"]
    finally:
        config.chmod(0o755)


def test_atomic_write_creates_a_new_file(tmp_path: Path) -> None:
    target = tmp_path / "br-info"
    atomic_write(target, b"network_name = WP\n", mode=0o600)
    assert target.read_bytes() == b"network_name = WP\n"
    assert _mode(target) == 0o600
