# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for the wsbrd file reader.

Deploy and update tooling can keep the compose file already on the
gateway, so new gateway-server code can run without the wsbrd folder mounts.
That has to read as "not mounted" -- a state the card can explain -- and never
as a crash or as a missing file.
"""

from __future__ import annotations

import os
from typing import TYPE_CHECKING

import pytest

from src.core.gateway.ports import WsbrdConfigRead, WsbrdFilesPort
from src.infrastructure.config.settings import Settings
from src.infrastructure.providers.gateway.wsbrd_files import WsbrdFileReader

if TYPE_CHECKING:
    from pathlib import Path

pytestmark = pytest.mark.unit


@pytest.fixture
def folders(tmp_path: Path) -> tuple[Path, Path]:
    config = tmp_path / "config"
    storage = tmp_path / "storage"
    config.mkdir()
    storage.mkdir()
    return config, storage


def test_satisfies_the_files_port(folders: tuple[Path, Path]) -> None:
    config, storage = folders
    assert isinstance(WsbrdFileReader(config, storage), WsbrdFilesPort)


def test_reads_the_config_text(folders: tuple[Path, Path]) -> None:
    config, storage = folders
    (config / "wsbrd.conf").write_text("network_name = Lab-Net-3\r\nsize = MEDIUM\r\n")
    assert WsbrdFileReader(config, storage).read_config() == WsbrdConfigRead(
        status="ok", text="network_name = Lab-Net-3\r\nsize = MEDIUM\r\n"
    )


def test_bytes_that_are_not_utf8_do_not_break_the_read(folders: tuple[Path, Path]) -> None:
    config, storage = folders
    (config / "wsbrd.conf").write_bytes(b"network_name = Lab\xffNet\n")
    read = WsbrdFileReader(config, storage).read_config()
    assert read.status == "ok"
    assert read.text is not None
    assert read.text.startswith("network_name = Lab")


def test_no_config_folder_is_not_mounted(tmp_path: Path) -> None:
    reader = WsbrdFileReader(tmp_path / "absent-config", tmp_path / "absent-storage")
    assert reader.read_config() == WsbrdConfigRead(status="not_mounted")


def test_no_file_in_the_folder_is_missing(folders: tuple[Path, Path]) -> None:
    config, storage = folders
    assert WsbrdFileReader(config, storage).read_config() == WsbrdConfigRead(status="missing")


@pytest.mark.skipif(os.geteuid() == 0, reason="root reads files whatever their mode")
def test_a_file_it_may_not_read_is_unreadable(folders: tuple[Path, Path]) -> None:
    config, storage = folders
    conf = config / "wsbrd.conf"
    conf.write_text("network_name = Lab-Net-3\n")
    conf.chmod(0o000)
    try:
        assert WsbrdFileReader(config, storage).read_config() == WsbrdConfigRead(status="unreadable")
    finally:
        conf.chmod(0o644)


def test_a_folder_where_the_file_should_be_is_unreadable(folders: tuple[Path, Path]) -> None:
    config, storage = folders
    (config / "wsbrd.conf").mkdir()
    assert WsbrdFileReader(config, storage).read_config() == WsbrdConfigRead(status="unreadable")


def test_reads_br_info(folders: tuple[Path, Path]) -> None:
    config, storage = folders
    (storage / "br-info").write_text("network_name = Lab\\x2dNet\\x2d3\n")
    assert WsbrdFileReader(config, storage).read_br_info() == "network_name = Lab\\x2dNet\\x2d3\n"


def test_no_br_info_is_none(folders: tuple[Path, Path]) -> None:
    config, storage = folders
    assert WsbrdFileReader(config, storage).read_br_info() is None


def test_no_storage_folder_is_none(tmp_path: Path) -> None:
    (tmp_path / "config").mkdir()
    assert WsbrdFileReader(tmp_path / "config", tmp_path / "absent").read_br_info() is None


def test_settings_point_at_the_container_mounts() -> None:
    """The defaults are where deploy/compose.yml mounts the folders."""
    settings = Settings(_env_file=None)  # type: ignore[call-arg]
    assert settings.WSBRD_CONFIG_DIR == "/wsbrd/config"
    assert settings.WSBRD_STORAGE_DIR == "/wsbrd/storage"
    assert settings.WSBRD_BACKUP_DIR == "/wsbrd/backup"
