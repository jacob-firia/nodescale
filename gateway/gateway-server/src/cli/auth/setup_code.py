# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""gw-setup-code: print a new setup code for this gateway.

    gw-setup-code new                  # uses AUTH_USERS_FILE, as the server does
    gw-setup-code --users-file /data/users.json new
    gw-setup-code status

With no owner yet, the code claims the gateway in its console; a new code
replaces any earlier one, and the server never logs one. With an owner present
it is a recovery code: claimed in the console's setup form, it makes the named
user an owner with the new password (creating them if needed), keeps every
other user and ends every session. Only the code's hash is stored, so the
code is printed once, here.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from src.core.auth.first_owner import CodePurpose, display_code
from src.core.auth.user_changes import UsersUnreadableError
from src.infrastructure.auth.setup_code_store import SetupCodeStore, first_owner_setup, setup_code_path

DEFAULT_USERS_FILE = "users.json"


def _users_file(arg: Path | None) -> Path:
    return arg if arg is not None else Path(os.environ.get("AUTH_USERS_FILE", DEFAULT_USERS_FILE))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="gw-setup-code", description="Print a new setup code for this gateway.")
    parser.add_argument(
        "--users-file", type=Path, help="The gateway's users file (default: $AUTH_USERS_FILE, else users.json)."
    )
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("new", help="Issue a new code and print it; it replaces any earlier code.")
    sub.add_parser("status", help="Say whether the gateway has an owner and whether a code waits to be used.")
    args = parser.parse_args(argv)

    users_file = _users_file(args.users_file)
    setup = first_owner_setup(users_file)
    store = SetupCodeStore(setup_code_path(users_file))
    try:
        claimed = setup.claimed()
    except UsersUnreadableError as exc:
        # A damaged file must never read as "no owner yet": that would issue a
        # first-owner code to whoever reads this output.
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    if args.command == "status":
        pending = store.purpose()
        print(f"owner: {'yes' if claimed else 'none yet'}")
        print(f"code waiting: {pending.value if pending else 'none'}")
        return 0

    purpose, code = setup.issue_code()
    print(display_code(code))
    if purpose is CodePurpose.RECOVERY:
        print(
            "Recovery code. In the console's setup form, name the user to make an owner and give a new password; "
            "every session ends when it is used.",
            file=sys.stderr,
        )
    else:
        print("Setup code. Open the gateway's console and claim it with this code.", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
