# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""gw-setup-code: a new code for an unclaimed gateway, a recovery code for a claimed one."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import pytest

from src.cli.auth import setup_code
from src.core.auth.first_owner import CodePurpose
from src.infrastructure.auth.setup_code_store import SetupCodeStore, first_owner_setup, setup_code_path

if TYPE_CHECKING:
    from pathlib import Path

pytestmark = pytest.mark.unit


def _new(users_file: Path, capsys: pytest.CaptureFixture[str]) -> tuple[str, str]:
    assert setup_code.main(["--users-file", str(users_file), "new"]) == 0
    out = capsys.readouterr()
    return out.out.strip(), out.err


async def test_new_on_an_unclaimed_gateway_prints_a_first_owner_code(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    users_file = tmp_path / "users.json"
    code, note = _new(users_file, capsys)
    assert len(code) == 14
    assert code.count("-") == 2
    assert "Setup code" in note
    assert SetupCodeStore(setup_code_path(users_file)).purpose() is CodePurpose.FIRST_OWNER
    assert (await first_owner_setup(users_file).claim(code, "alice", "a-long-password", "10.0.0.5")).recovered is False


async def test_new_on_a_claimed_gateway_prints_a_recovery_code(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    users_file = tmp_path / "users.json"
    users_file.write_text(json.dumps({"alice": {"hash": "h", "role": "owner"}, "op": {"hash": "h2"}}))
    code, note = _new(users_file, capsys)
    assert "Recovery code" in note
    assert (await first_owner_setup(users_file).claim(code, "alice", "a-long-password", "10.0.0.5")).recovered is True
    stored = json.loads(users_file.read_text())
    assert set(stored) == {"alice", "op"}


def test_the_users_file_comes_from_the_environment_as_the_servers_does(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    users_file = tmp_path / "data" / "users.json"
    monkeypatch.setenv("AUTH_USERS_FILE", str(users_file))
    assert setup_code.main(["new"]) == 0
    capsys.readouterr()
    assert setup_code_path(users_file).exists()


def test_status_says_whether_there_is_an_owner_and_a_waiting_code(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    users_file = tmp_path / "users.json"
    assert setup_code.main(["--users-file", str(users_file), "status"]) == 0
    assert capsys.readouterr().out.splitlines() == ["owner: none yet", "code waiting: none"]
    _new(users_file, capsys)
    assert setup_code.main(["--users-file", str(users_file), "status"]) == 0
    assert capsys.readouterr().out.splitlines() == ["owner: none yet", "code waiting: first-owner"]


@pytest.mark.parametrize("command", ["new", "status"])
def test_a_damaged_users_file_issues_no_code(tmp_path: Path, capsys: pytest.CaptureFixture[str], command: str) -> None:
    """A users file that does not parse never reads as "no owner yet", which would print a first-owner code."""
    users_file = tmp_path / "users.json"
    users_file.write_text("{ half a file")
    assert setup_code.main(["--users-file", str(users_file), command]) == 1
    assert "could not be read" in capsys.readouterr().err
    assert not setup_code_path(users_file).exists()
    assert users_file.read_text() == "{ half a file"
