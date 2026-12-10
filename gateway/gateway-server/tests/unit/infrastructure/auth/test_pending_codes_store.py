# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The pending codes file: beside the users file, readable by its owner only, and never fatal when damaged."""

from __future__ import annotations

import stat
from typing import TYPE_CHECKING

import pytest

from src.infrastructure.auth.pending_codes_store import PendingCodesStore, pending_codes_path

if TYPE_CHECKING:
    from pathlib import Path

pytestmark = pytest.mark.unit

ENTRY = {"hash": "h", "purpose": "invite", "issued_at": "a", "expires_at": "b"}


def test_the_file_sits_beside_the_users_file(tmp_path: Path) -> None:
    assert pending_codes_path(tmp_path / "users.json") == tmp_path / "users.codes.json"


def test_a_write_is_read_back_and_only_its_owner_may_read_it(tmp_path: Path) -> None:
    store = PendingCodesStore(tmp_path / "users.codes.json")
    store.write({"priya.shah": ENTRY})
    assert store.read() == {"priya.shah": ENTRY}
    assert stat.S_IMODE((tmp_path / "users.codes.json").stat().st_mode) == 0o600
    assert [p.name for p in tmp_path.iterdir()] == ["users.codes.json"], "a temporary file was left behind"


def test_writing_no_codes_removes_the_file(tmp_path: Path) -> None:
    store = PendingCodesStore(tmp_path / "users.codes.json")
    store.write({"priya.shah": ENTRY})
    store.write({})
    assert not (tmp_path / "users.codes.json").exists()
    store.write({})
    assert store.read() == {}


@pytest.mark.parametrize("text", ["{not json", "[1, 2]", '{"a": "not an entry"}'])
def test_a_damaged_file_holds_no_working_code_and_the_next_write_replaces_it(tmp_path: Path, text: str) -> None:
    path = tmp_path / "users.codes.json"
    path.write_text(text)
    store = PendingCodesStore(path)
    assert store.read() == {}
    store.write({"priya.shah": ENTRY})
    assert store.read() == {"priya.shah": ENTRY}
