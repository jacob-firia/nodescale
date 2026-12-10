# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The gateway's setup code, kept as a hash in a file beside the users file.

The file holds ``{"hash", "purpose", "issued_at"}``: the Argon2 hash of the
code and whether it claims a gateway with no owner or recovers one. The
gateway server and ``gw-setup-code`` both write it, so a write goes through a
temporary file and a rename, mode 0600. It is read on every check, so a code
the host command issues counts without a restart.
"""

from __future__ import annotations

import contextlib
import json
import logging
import os
import tempfile
from datetime import UTC, datetime
from pathlib import Path

from src.core.auth.first_owner import CodePurpose, FirstOwnerSetup, new_code
from src.core.auth.one_time_codes import WrongCodeLimiter
from src.infrastructure.auth.auth_rules import load_users_from_file, pwd_context
from src.infrastructure.auth.file_user_repository import FileUserRepository
from src.infrastructure.config.products import product_setup_code_command

log = logging.getLogger(__name__)


def setup_code_path(users_file: Path | str) -> Path:
    """Where the setup code of the gateway whose users are in *users_file* is kept."""
    users = Path(users_file)
    return users.with_name(f"{users.stem}.setup-code.json")


class SetupCodeStore:
    def __init__(self, path: Path | str) -> None:
        self._path = Path(path)

    def issue(self, purpose: CodePurpose) -> str:
        """A new code for *purpose*; it replaces any earlier one."""
        code = new_code()
        record = {
            "hash": pwd_context.hash(code),
            "purpose": purpose.value,
            "issued_at": datetime.now(UTC).isoformat(timespec="seconds"),
        }
        self._path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=self._path.parent, prefix=f".{self._path.name}.")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(record, handle)
                handle.flush()
                os.fsync(handle.fileno())
            Path(tmp).replace(self._path)
        except BaseException:
            with contextlib.suppress(OSError):
                Path(tmp).unlink()
            raise
        return code

    def _record(self) -> dict[str, str] | None:
        try:
            record = json.loads(self._path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return None
        except (OSError, ValueError) as exc:
            log.warning("Setup code file %s could not be read (%s); treating it as absent", self._path, exc)
            return None
        return record if isinstance(record, dict) and isinstance(record.get("hash"), str) else None

    def purpose(self) -> CodePurpose | None:
        record = self._record()
        if record is None:
            return None
        try:
            return CodePurpose(record.get("purpose"))
        except ValueError:
            return None

    def matches(self, code: str) -> CodePurpose | None:
        """The purpose of the stored code when *code* is it, else ``None``."""
        record = self._record()
        if record is None or not code:
            return None
        try:
            ok = pwd_context.verify(code, record["hash"])
        except (ValueError, TypeError):
            return None
        return self.purpose() if ok else None

    def clear(self) -> None:
        with contextlib.suppress(FileNotFoundError):
            self._path.unlink()


def first_owner_setup(users_file: Path | str) -> FirstOwnerSetup:
    """The first-owner and recovery rules over the users file and its setup code.

    Its wrong-code count is its own, per client address, apart from the
    welcome route's and sign-in's.
    """
    return FirstOwnerSetup(
        FileUserRepository(users_file),
        SetupCodeStore(setup_code_path(users_file)),
        pwd_context.hash,
        WrongCodeLimiter(),
    )


def no_owner_hint(command: str | None) -> str:
    """The start's line while the gateway has no owner: how to get a code, never a code.

    It is read at the gateway's host, so it names ``command``, the host's own (the running
    product's catalog answers it). With no command known it names none rather than a wrong one.
    """
    how = f"Run {command} on the gateway" if command else "Get one on the gateway itself"
    return f"This gateway has no owner yet. {how} for a setup code, then claim it on the console's sign-in page."


def announce_setup_code(users_file: Path | str, *, login_on: bool = True) -> None:
    """At start, while the gateway has no owner: log how to get a setup code.

    No code is issued here and none is logged (see ``first_owner``): the
    person with the box runs the command, which prints one.

    A users file that does not hold users stops the start first, with
    ``UsersUnreadableError`` naming the file: the gateway does not run on a
    file it would have to read as "no users", whatever the login setting.
    With login off (development only) no one signs in, so no code is issued.
    """
    load_users_from_file(Path(users_file))
    if not login_on:
        return
    if first_owner_setup(users_file).on_start():
        log.warning(no_owner_hint(product_setup_code_command()))
