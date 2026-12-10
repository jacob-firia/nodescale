# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Rules every change to the gateway's users keeps, whoever makes it.

The users are changed from the console, from ``gw-usermgr`` on the host and by
the setup-code claim. Each change is a function from the users as they are to
the users as they will be, run while the users file is locked, so these rules
are checked against what is really there, never against a copy read earlier.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any

from src.core.auth.roles import Role, role_of

# A change: the users as they are, to the users as they will be.
UsersChange = Callable[[dict[str, Any]], dict[str, Any]]


class LastOwnerError(Exception):
    """A change that would leave a gateway that has an owner with none.

    The message names the owner as people know them: their display name, or
    their username when they have none.
    """

    def __init__(self, username: str, name: str | None = None) -> None:
        self.username = username
        self.name = name or username
        super().__init__(
            f"{self.name} is the only owner. Make another owner first; if you are locked out, use gw-setup-code."
        )


class UsersUnreadableError(Exception):
    """The users file exists but does not hold users, so nothing may be decided from it or written to it."""

    def __init__(self, where: str, reason: str) -> None:
        self.where = where
        self.reason = reason
        super().__init__(
            f"The users file {where} could not be read ({reason}). Fix it or restore it from a backup; "
            "nothing was written to it."
        )


def owners(users: Mapping[str, Mapping[str, Any]]) -> list[str]:
    """The names of the users who are owners, in file order."""
    return [name for name, record in users.items() if role_of(record) is Role.OWNER]


def check_an_owner_remains(before: Mapping[str, Mapping[str, Any]], after: Mapping[str, Mapping[str, Any]]) -> None:
    """Refuse a change that takes a gateway from having an owner to having none.

    A gateway with no owner yet may stay without one (it is claimed with a
    setup code), and any change that leaves at least one owner is allowed.
    """
    was = owners(before)
    if was and not owners(after):
        raise LastOwnerError(was[0], before[was[0]].get("display_name"))
