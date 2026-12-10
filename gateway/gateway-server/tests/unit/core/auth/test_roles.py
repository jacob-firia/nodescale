# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The role order and the legacy ``is_admin`` mapping."""

from __future__ import annotations

import pytest

from src.core.auth.roles import Role, parse_role, role_of


def test_roles_are_ordered_viewer_operator_owner() -> None:
    assert Role.OWNER.at_least(Role.OPERATOR)
    assert Role.OPERATOR.at_least(Role.VIEWER)
    assert Role.VIEWER.at_least(Role.VIEWER)
    assert not Role.VIEWER.at_least(Role.OPERATOR)
    assert not Role.OPERATOR.at_least(Role.OWNER)


@pytest.mark.parametrize(
    ("user", "expected"),
    [
        ({"is_admin": True}, Role.OWNER),
        ({"is_admin": False}, Role.OPERATOR),
        ({}, Role.OPERATOR),
        ({"role": "viewer", "is_admin": True}, Role.VIEWER),
        ({"role": "owner"}, Role.OWNER),
        ({"role": "Operator"}, Role.OPERATOR),
        ({"role": "superuser", "is_admin": False}, Role.OPERATOR),
        ({"role": "superuser", "is_admin": True}, Role.OWNER),
    ],
)
def test_role_of(user: dict[str, object], expected: Role) -> None:
    """A role field wins; without a valid one, legacy is_admin true is owner and false operator."""
    assert role_of(user) is expected


def test_parse_role_refuses_what_names_no_role() -> None:
    assert parse_role("viewer") is Role.VIEWER
    assert parse_role(Role.OWNER) is Role.OWNER
    assert parse_role("") is None
    assert parse_role(None) is None
    assert parse_role(2) is None
