#!/usr/bin/env python3
# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""
Gateway user manager utility.

Manages a local user database stored in a JSON file.

Examples:
  # Create a new, empty user file
  python -m src.cli.auth.usermgr users.json create

  # Add a new user
  python -m src.cli.auth.usermgr users.json add --user alice --password <password>

  # Add a user with a role: viewer, operator (the default) or owner
  python -m src.cli.auth.usermgr users.json add --user dana --password "Super Secret" --role viewer

  # Add an owner (--admin is the older spelling of --role owner)
  python -m src.cli.auth.usermgr users.json add --user admin --password "Super Secret" --admin

  # Change a user's role; a running gateway applies it from the user's next request
  python -m src.cli.auth.usermgr users.json set-role --user dana --role operator

  # Verify a user's password (exits with 0 on success, 1 on failure)
  python -m src.cli.auth.usermgr users.json verify --user alice --password <password>

  # Delete a user; a running gateway ends their sessions at their next request
  python -m src.cli.auth.usermgr users.json del --user alice

Every write changes the file as it is under the users file's lock, which the
gateway server takes too, so two writers never undo each other's change; the
file is replaced in one rename, so a running gateway never reads half of it.
A change that would leave the gateway without an owner is refused, and so is
any write to a file that does not hold users.
"""

import argparse
import sys
from getpass import getpass
from pathlib import Path
from typing import Any

from src.core.auth.roles import Role, role_of
from src.core.auth.user_changes import LastOwnerError, UsersUnreadableError
from src.infrastructure.auth.auth_rules import load_users_from_file, pwd_context, update_users_file, with_role


class UserNotFoundError(Exception):
    def __init__(self, username: str) -> None:
        super().__init__(f"User '{username}' not found.")


class UserManager:
    """Manages users in a JSON file."""

    def __init__(self, filepath: Path):
        self.filepath = filepath

    def _load_users(self) -> dict[str, Any]:
        """The users the file holds, every record with its role; raises ``UsersUnreadableError`` on a damaged file."""
        return {name: with_role(record) for name, record in load_users_from_file(self.filepath).items()}

    def create_file(self) -> None:
        """Creates a new, empty user file."""

        def empty(_users: dict[str, Any]) -> dict[str, Any]:
            if self.filepath.exists():
                raise FileExistsError(f"File '{self.filepath}' already exists.")
            return {}

        update_users_file(self.filepath, empty)
        print(f"Successfully created user file: '{self.filepath}'")

    def add_user(self, username: str, password: str, role: Role | None) -> None:
        """Adds a user, or sets an existing user's password, and their role when *role* is given.

        A new user is an operator unless *role* says otherwise. An existing
        user keeps everything else in their record (their display name, their
        agent keys); only what was given changes.
        """
        if not username or not password:
            print("Error: Username and password cannot be empty.", file=sys.stderr)
            sys.exit(1)
        hashed_password = pwd_context.hash(password)  # slow on purpose, so made before the file is locked
        existed: list[bool] = []

        def add(users: dict[str, Any]) -> dict[str, Any]:
            record = users.get(username)
            existed.append(record is not None)
            if record is None:
                return {**users, username: {"hash": hashed_password, "role": (role or Role.OPERATOR).value}}
            changed = {**record, "hash": hashed_password}
            if role is not None:
                changed["role"] = role.value
            return {**users, username: changed}

        saved = update_users_file(self.filepath, add)
        verb = "Updated" if existed[0] else "Added"
        print(f"{verb} user '{username}' as {saved[username]['role']}.")

    def set_role(self, username: str, role: Role) -> None:
        """Changes a user's role, keeping their password."""

        def change(users: dict[str, Any]) -> dict[str, Any]:
            if username not in users:
                raise UserNotFoundError(username)
            return {**users, username: {**users[username], "role": role.value}}

        update_users_file(self.filepath, change)
        print(f"User '{username}' is now {role.value}.")

    def delete_user(self, username: str) -> None:
        """Deletes a user from the database."""

        def remove(users: dict[str, Any]) -> dict[str, Any]:
            if username not in users:
                raise UserNotFoundError(username)
            return {name: record for name, record in users.items() if name != username}

        update_users_file(self.filepath, remove)
        print(f"Successfully deleted user '{username}'.")

    def verify_user(self, username: str, password: str) -> bool:
        """Verifies a user's password."""
        user_data = self._load_users().get(username)
        if not user_data:
            return False
        # Passlib's verify function securely compares the plain-text password
        # against the stored hash.
        return bool(pwd_context.verify(password, user_data.get("hash", "")))

    def role(self, username: str) -> Role | None:
        """The user's role, or ``None`` when there is no such user."""
        record = self._load_users().get(username)
        return role_of(record) if record is not None else None

    def is_admin(self, username: str) -> bool:
        """Checks if a user is an owner."""
        return self.role(username) is Role.OWNER


def main(argv: list[str] | None = None) -> None:
    """Main function to parse command-line arguments and execute commands."""
    parser = argparse.ArgumentParser(description="Manage a local user database file.")
    parser.add_argument("filepath", type=Path, help="Path to the user database JSON file.")

    subparsers = parser.add_subparsers(dest="command", required=True, help="Available commands")

    # Create command
    subparsers.add_parser("create", help="Create a new, empty user file.")

    # Add command
    parser_add = subparsers.add_parser("add", help="Add a new user or update an existing one.")
    parser_add.add_argument("-u", "--user", required=True, help="The username.")
    parser_add.add_argument(
        "-p",
        "--password",
        help="The password. If omitted, will be prompted for securely.",
    )
    parser_add.add_argument(
        "--role",
        choices=[role.value for role in Role],
        help="The user's role: viewer reads, operator also acts on the nodes, owner also runs the gateway. "
        "Default operator for a new user; an existing user keeps theirs.",
    )
    parser_add.add_argument("--admin", action="store_true", help="The older spelling of --role owner.")

    # Set-role command
    parser_role = subparsers.add_parser("set-role", help="Change a user's role, keeping their password.")
    parser_role.add_argument("-u", "--user", required=True, help="The username.")
    parser_role.add_argument("--role", required=True, choices=[role.value for role in Role], help="The new role.")

    # Delete command
    parser_del = subparsers.add_parser("del", help="Delete a user.")
    parser_del.add_argument("-u", "--user", required=True, help="The username to delete.")

    # Verify command
    parser_verify = subparsers.add_parser("verify", help="Verify a user's password.")
    parser_verify.add_argument("-u", "--user", required=True, help="The username.")
    parser_verify.add_argument(
        "-p",
        "--password",
        help="The password. If omitted, will be prompted for securely.",
    )

    args = parser.parse_args(argv)
    try:
        _run(parser, args)
    except (LastOwnerError, UsersUnreadableError, UserNotFoundError, FileExistsError) as exc:
        # Each is a refusal the person can act on, and none wrote anything.
        print(f"Error: {exc}", file=sys.stderr)
        sys.exit(1)


def _run(parser: argparse.ArgumentParser, args: argparse.Namespace) -> None:
    manager = UserManager(args.filepath)

    if args.command == "create":
        manager.create_file()

    elif args.command == "add":
        password = args.password or getpass(f"Enter password for user '{args.user}': ")
        if args.admin and args.role not in (None, Role.OWNER.value):
            parser.error("--admin means --role owner; give one or the other")
        role = Role.OWNER if args.admin else (Role(args.role) if args.role else None)
        manager.add_user(args.user, password, role)

    elif args.command == "set-role":
        manager.set_role(args.user, Role(args.role))

    elif args.command == "del":
        manager.delete_user(args.user)

    elif args.command == "verify":
        password = args.password or getpass(f"Enter password for user '{args.user}': ")
        if manager.verify_user(args.user, password):
            print("Password verification successful.")
            sys.exit(0)
        else:
            print("Password verification failed.")
            sys.exit(1)


if __name__ == "__main__":
    main()
