# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for the network rename's saved record.

A rename that is sending names, or waiting for the switch, must survive a
gateway-server restart: the record says which nodes were sent the new name,
so a cancel can still send them the old one. It is written after every
change, power-cut safe, into the backup folder, which also holds copies of
wsbrd's network keys and so stays private to gateway-server.
"""

from __future__ import annotations

import json
import stat
from typing import TYPE_CHECKING

import pytest

from src.core.gateway.exceptions import WsbrdWriteError
from src.core.gateway.ports import RenameRecordPort
from src.infrastructure.providers.gateway.rename_record_file import RECORD_FILE, RenameRecordFile

if TYPE_CHECKING:
    from pathlib import Path

pytestmark = pytest.mark.unit


def test_is_the_port() -> None:
    assert isinstance(RenameRecordFile("/nowhere"), RenameRecordPort)


def test_no_record_before_the_first_rename(tmp_path: Path) -> None:
    assert RenameRecordFile(tmp_path).load() is None


def test_saves_and_loads_the_record(tmp_path: Path) -> None:
    records = RenameRecordFile(tmp_path)
    records.save({"jobId": "a", "state": "pushing"})
    records.save({"jobId": "a", "state": "ready_to_switch"})
    assert records.load() == {"jobId": "a", "state": "ready_to_switch"}
    assert json.loads((tmp_path / RECORD_FILE).read_text())["state"] == "ready_to_switch"
    assert stat.S_IMODE((tmp_path / RECORD_FILE).stat().st_mode) == 0o600
    assert sorted(p.name for p in tmp_path.iterdir()) == [RECORD_FILE], "no temp file is left behind"


def test_a_save_that_cannot_be_written_says_so(tmp_path: Path) -> None:
    with pytest.raises(WsbrdWriteError, match="network-rename.json"):
        RenameRecordFile(tmp_path / "absent").save({"jobId": "a"})


def test_a_record_that_is_not_json_is_an_error_not_an_empty_record(tmp_path: Path) -> None:
    (tmp_path / RECORD_FILE).write_text("{not json")
    with pytest.raises(ValueError, match="network-rename.json"):
        RenameRecordFile(tmp_path).load()
