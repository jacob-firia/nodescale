# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The setup code on disk: only its hash, beside the users file, read on every check."""

from __future__ import annotations

import json
import logging
import re
import stat
from typing import TYPE_CHECKING

import pytest

from src.cli.auth import setup_code as gw_setup_code
from src.composition.reference_catalog import CATALOG as REFERENCE
from src.core.auth.first_owner import ALPHABET, CodePurpose, WrongCodeError, display_code, normalize_code
from src.core.auth.user_changes import UsersUnreadableError
from src.infrastructure.auth.setup_code_store import (
    SetupCodeStore,
    announce_setup_code,
    first_owner_setup,
    no_owner_hint,
    setup_code_path,
)
from src.infrastructure.config import products

if TYPE_CHECKING:
    from pathlib import Path

pytestmark = pytest.mark.unit


def test_the_code_file_sits_beside_the_users_file(tmp_path: Path) -> None:
    assert setup_code_path(tmp_path / "users.json") == tmp_path / "users.setup-code.json"


def test_only_the_hash_is_stored_readable_by_its_owner_alone(tmp_path: Path) -> None:
    store = SetupCodeStore(tmp_path / "code.json")
    code = store.issue(CodePurpose.FIRST_OWNER)
    raw = (tmp_path / "code.json").read_text()
    assert code not in raw
    assert display_code(code) not in raw
    record = json.loads(raw)
    assert set(record) == {"hash", "purpose", "issued_at"}
    assert record["hash"].startswith("$argon2")
    assert record["purpose"] == "first-owner"
    assert stat.S_IMODE((tmp_path / "code.json").stat().st_mode) == 0o600
    assert sorted(p.name for p in tmp_path.iterdir()) == ["code.json"]


def test_the_stored_code_matches_and_nothing_else_does(tmp_path: Path) -> None:
    store = SetupCodeStore(tmp_path / "code.json")
    code = store.issue(CodePurpose.RECOVERY)
    assert store.matches(code) is CodePurpose.RECOVERY
    assert store.matches(code.lower()) is None
    assert store.matches("") is None
    assert store.matches("2222" * 3) is None


def test_a_new_code_replaces_the_old_and_clear_removes_it(tmp_path: Path) -> None:
    store = SetupCodeStore(tmp_path / "code.json")
    old = store.issue(CodePurpose.FIRST_OWNER)
    new = store.issue(CodePurpose.RECOVERY)
    assert store.matches(old) is None
    assert store.matches(new) is CodePurpose.RECOVERY
    store.clear()
    store.clear()
    assert store.purpose() is None
    assert store.matches(new) is None


def test_an_unreadable_code_file_counts_as_no_code(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    (tmp_path / "code.json").write_text("{not json")
    store = SetupCodeStore(tmp_path / "code.json")
    assert store.purpose() is None
    assert store.matches("ABCD") is None
    assert "could not be read" in caplog.text


async def test_a_code_issued_by_the_host_command_counts_without_a_restart(tmp_path: Path) -> None:
    users_file = tmp_path / "users.json"
    setup = first_owner_setup(users_file)
    setup.on_start()
    host_code = SetupCodeStore(setup_code_path(users_file)).issue(CodePurpose.FIRST_OWNER)
    assert (await setup.claim(host_code, "alice", "a-long-password", "10.0.0.5")).username == "alice"
    stored = json.loads(users_file.read_text())
    assert stored["alice"]["role"] == "owner"
    assert stored["alice"]["is_admin"] is True
    assert not setup_code_path(users_file).exists()


def test_a_fresh_gateway_logs_how_to_get_a_code_and_issues_none(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(products, "catalogs", lambda: [REFERENCE])
    monkeypatch.delenv("GATEWAY_PRODUCT", raising=False)
    users_file = tmp_path / "users.json"
    with caplog.at_level(logging.WARNING, logger="src.infrastructure.auth.setup_code_store"):
        announce_setup_code(users_file)
    assert not users_file.exists()
    assert not setup_code_path(users_file).exists()
    assert [r.getMessage() for r in caplog.records] == [no_owner_hint("nodescale-gateway setup-code")]


class _HostCatalog:
    """A product catalog whose one product, ``acme``, runs on a host with its own command."""

    def product_ids(self) -> tuple[str, ...]:
        return ("acme",)

    def packs(self, product: str) -> list[object]:
        return []

    def distribution(self, product: str) -> str | None:
        return "acme-gateway"

    def setup_code_command(self, product: str) -> str | None:
        return "acme-gateway code" if product == "acme" else None


@pytest.mark.parametrize(
    ("product", "named", "unnamed"),
    [
        ("demo", "nodescale-gateway setup-code", ["acme-gateway"]),
        ("acme", "acme-gateway code", ["nodescale-gateway"]),
        ("no-such-product", None, ["nodescale-gateway", "acme-gateway"]),
    ],
)
def test_the_start_names_the_running_products_host_command(
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
    product: str,
    named: str | None,
    unnamed: list[str],
) -> None:
    """The start's line is read at the gateway's host, so it names that host's command.

    The command comes from the running product's catalog, never from the framework, and
    ``gw-setup-code`` (which runs only inside the gateway-server container) is never named. A
    product no catalog knows gets a line that names no command rather than a wrong one.
    """
    monkeypatch.setattr(products, "catalogs", lambda: [_HostCatalog(), REFERENCE])
    monkeypatch.setenv("GATEWAY_PRODUCT", product)
    with caplog.at_level(logging.WARNING, logger="src.infrastructure.auth.setup_code_store"):
        announce_setup_code(tmp_path / "users.json")
    (line,) = [r.getMessage() for r in caplog.records]
    assert line == no_owner_hint(named)
    assert "gw-setup-code" not in line
    assert named is None or f"Run {named} on the gateway" in line
    for other in unnamed:
        assert other not in line


#: A setup code as it could appear in a log: twelve symbols of the code's alphabet, grouped or not.
_CODE_SHAPED = re.compile(rf"(?<![{ALPHABET}])[{ALPHABET}]{{4}}-?[{ALPHABET}]{{4}}-?[{ALPHABET}]{{4}}(?![{ALPHABET}])")


def _logged(caplog: pytest.LogCaptureFixture) -> str:
    return "\n".join(r.getMessage() for r in caplog.records)


async def test_no_log_line_at_any_level_holds_a_setup_code(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, capsys: pytest.CaptureFixture[str]
) -> None:
    """From the start to a recovery, every record of every logger at every level is code-free."""
    users_file = tmp_path / "users.json"
    issued: list[str] = []
    with caplog.at_level(logging.DEBUG):
        # The store logs nothing below WARNING, so the capture proves its level on the logger itself.
        assert logging.getLogger(announce_setup_code.__module__).isEnabledFor(logging.DEBUG)
        announce_setup_code(users_file)
        assert not _CODE_SHAPED.search(_logged(caplog)), "the start logged a setup code"
        assert gw_setup_code.main(["--users-file", str(users_file), "new"]) == 0
        issued.append(capsys.readouterr().out.strip())
        announce_setup_code(users_file)  # a restart before the claim
        setup = first_owner_setup(users_file)
        with pytest.raises(WrongCodeError):
            await setup.claim("2222-2222-2222", "alice", "a-long-password", "10.0.0.5")
        await setup.claim(issued[0], "alice", "a-long-password", "10.0.0.5")
        announce_setup_code(users_file)
        assert gw_setup_code.main(["--users-file", str(users_file), "new"]) == 0
        issued.append(capsys.readouterr().out.strip())
        await setup.claim(issued[1], "alice", "another-password", "10.0.0.5")
    assert caplog.records, "the run logged nothing, so the check proves nothing"
    text = _logged(caplog)
    assert not _CODE_SHAPED.search(text)
    for code in issued:
        assert _CODE_SHAPED.fullmatch(code), code
        for form in (code, normalize_code(code)):
            assert form not in text


def test_with_login_off_no_code_is_issued(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    users_file = tmp_path / "users.json"
    with caplog.at_level(logging.WARNING, logger="src.infrastructure.auth.setup_code_store"):
        announce_setup_code(users_file, login_on=False)
    assert caplog.records == []
    assert list(tmp_path.iterdir()) == []


def test_a_claimed_gateway_prints_no_code(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    users_file = tmp_path / "users.json"
    users_file.write_text(json.dumps({"alice": {"hash": "h", "role": "owner"}}))
    with caplog.at_level(logging.WARNING, logger="src.infrastructure.auth.setup_code_store"):
        announce_setup_code(users_file)
    assert caplog.records == []
    assert not setup_code_path(users_file).exists()


@pytest.mark.parametrize("login_on", [True, False])
def test_a_damaged_users_file_stops_the_start(tmp_path: Path, login_on: bool) -> None:
    """A gateway never starts on a users file it cannot read, which would show it as unclaimed."""
    users_file = tmp_path / "users.json"
    users_file.write_text("{ half a file")
    with pytest.raises(UsersUnreadableError):
        announce_setup_code(users_file, login_on=login_on)
    assert not setup_code_path(users_file).exists()


async def test_a_claim_against_a_damaged_users_file_is_refused_and_keeps_the_code(tmp_path: Path) -> None:
    users_file = tmp_path / "users.json"
    code = display_code(SetupCodeStore(setup_code_path(users_file)).issue(CodePurpose.FIRST_OWNER))
    users_file.write_text("{ half a file")
    with pytest.raises(UsersUnreadableError):
        await first_owner_setup(users_file).claim(code, "mallory", "a-long-password", "10.0.0.5")
    assert users_file.read_text() == "{ half a file"
    assert SetupCodeStore(setup_code_path(users_file)).purpose() is CodePurpose.FIRST_OWNER
