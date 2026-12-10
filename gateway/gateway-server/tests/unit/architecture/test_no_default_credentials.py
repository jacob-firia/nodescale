# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""No default login: the gateway creates no user of its own; the first owner comes from a one-time setup code.

These test the behaviour (setup creates no user and no password) rather than scan the tree
for a default login, because a scan only finds the defaults someone thought to look for.
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import pytest

from src.core.auth.first_owner import CodePurpose, WrongCodeError
from src.infrastructure.auth.file_user_repository import FileUserRepository
from src.infrastructure.auth.setup_code_store import announce_setup_code, first_owner_setup, setup_code_path

if TYPE_CHECKING:
    from pathlib import Path

pytestmark = pytest.mark.unit

ADDRESS = "10.0.0.5"
PASSWORD = "a-long-password"  # noqa: S105 — test-only credential


@pytest.mark.parametrize("login_on", [True, False])
def test_starting_a_gateway_creates_no_user(tmp_path: Path, login_on: bool) -> None:
    users_file = tmp_path / "users.json"
    announce_setup_code(users_file, login_on=login_on)
    announce_setup_code(users_file, login_on=login_on)  # a restart
    assert not users_file.exists()
    assert FileUserRepository(users_file).load() == {}
    assert not first_owner_setup(users_file).claimed()


def test_the_start_issues_no_setup_code(tmp_path: Path) -> None:
    users_file = tmp_path / "users.json"
    announce_setup_code(users_file)
    assert not setup_code_path(users_file).exists()


async def test_without_the_setup_code_no_owner_can_be_made(tmp_path: Path) -> None:
    users_file = tmp_path / "users.json"
    announce_setup_code(users_file)
    setup = first_owner_setup(users_file)
    with pytest.raises(WrongCodeError):
        await setup.claim("", "alice", PASSWORD, ADDRESS)
    setup.issue_code()
    with pytest.raises(WrongCodeError):
        await setup.claim("AAAA-AAAA-AAAA", "alice", PASSWORD, ADDRESS)
    assert not users_file.exists()
    assert not setup.claimed()


async def test_the_setup_code_makes_the_first_owner(tmp_path: Path) -> None:
    users_file = tmp_path / "users.json"
    announce_setup_code(users_file)
    setup = first_owner_setup(users_file)
    purpose, code = setup.issue_code()
    assert purpose is CodePurpose.FIRST_OWNER
    assert (await setup.claim(code, "alice", PASSWORD, ADDRESS)).username == "alice"
    stored = json.loads(users_file.read_text(encoding="utf-8"))
    assert list(stored) == ["alice"]
    assert stored["alice"]["role"] == "owner"
    assert setup.claimed()
