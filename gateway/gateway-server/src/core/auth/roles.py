# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The gateway's three roles, in order, and how a signed-in user gets one.

A role is one of ``viewer < operator < owner``. A viewer reads; an operator
also acts on the nodes (property writes, commands, identify, alarm
acknowledgements, names and notes, starting firmware rollouts); an owner also
runs the gateway itself (users, gateway settings, firmware upload and delete,
diagnostics, updates). A higher role can do everything a lower one can.

Records and tokens written before roles existed carry only a boolean
``is_admin``. ``role_of`` reads those as owner (true) or operator (false):
before roles, any signed-in user could write to every node, so a plain user
keeps exactly what it could do.
"""

from __future__ import annotations

from enum import StrEnum
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Mapping


class Role(StrEnum):
    """A gateway role. Compare with ``at_least``; the string value is what is stored and served."""

    VIEWER = "viewer"
    OPERATOR = "operator"
    OWNER = "owner"

    @property
    def rank(self) -> int:
        """0 for viewer, 1 for operator, 2 for owner."""
        return _RANK[self]

    def at_least(self, minimum: Role) -> bool:
        """True when this role may do what *minimum* may."""
        return self.rank >= minimum.rank


_RANK: dict[Role, int] = {Role.VIEWER: 0, Role.OPERATOR: 1, Role.OWNER: 2}


def parse_role(value: object) -> Role | None:
    """*value* as a role, or ``None`` when it names none."""
    if isinstance(value, Role):
        return value
    if isinstance(value, str):
        try:
            return Role(value.strip().lower())
        except ValueError:
            return None
    return None


def role_of(user: Mapping[str, Any]) -> Role:
    """The role a signed-in user holds.

    A ``role`` field wins. A record or token with only the legacy ``is_admin``
    is read as owner (true) or operator (false). A ``role`` that names no role
    is ignored rather than trusted, and the legacy flag decides.
    """
    role = parse_role(user.get("role"))
    if role is not None:
        return role
    return Role.OWNER if user.get("is_admin") else Role.OPERATOR
