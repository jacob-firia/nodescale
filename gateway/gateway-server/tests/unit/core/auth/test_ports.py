# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Tests for src/core/auth/ports.py — the auth port definitions.

Each test verifies the protocol's expected method signatures by
constructing a stub implementation and checking isinstance() against
the protocol.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

if TYPE_CHECKING:
    from pathlib import Path

# ---------------------------------------------------------------------------
# PasswordHasherPort
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_password_hasher_port_exists():
    """PasswordHasherPort is defined in src.core.auth.ports."""
    from src.core.auth.ports import PasswordHasherPort

    assert PasswordHasherPort is not None


@pytest.mark.unit
def test_password_hasher_port_satisfied_by_minimal_impl():
    """A minimal stub satisfies PasswordHasherPort structurally."""
    from src.core.auth.ports import PasswordHasherPort

    class Stub:
        def verify(self, plain: str, hashed: str) -> bool:
            return False

        def hash(self, plain: str) -> str:
            return ""

    assert isinstance(Stub(), PasswordHasherPort)


# ---------------------------------------------------------------------------
# UserRepositoryPort
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_user_repository_port_exists():
    """UserRepositoryPort is defined in src.core.auth.ports."""
    from src.core.auth.ports import UserRepositoryPort

    assert UserRepositoryPort is not None


@pytest.mark.unit
def test_user_repository_port_satisfied_by_minimal_impl():
    """A minimal stub satisfies UserRepositoryPort structurally."""
    from src.core.auth.ports import UserRepositoryPort

    class Stub:
        def load(self) -> dict:
            return {}

        def get(self, username: str) -> dict | None:
            return None

        def update(self, change: object) -> dict:
            return {}

    assert isinstance(Stub(), UserRepositoryPort)


# ---------------------------------------------------------------------------
# SessionStorePort
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_session_store_port_exists():
    """SessionStorePort is defined in src.core.auth.ports."""
    from src.core.auth.ports import SessionStorePort

    assert SessionStorePort is not None


@pytest.mark.unit
def test_session_store_port_satisfied_by_minimal_impl():
    """A minimal stub satisfies SessionStorePort structurally."""
    from src.core.auth.ports import SessionStorePort

    class Stub:
        def create_session(self, user_data: dict, ttl_hours: int = 24, *, expires_at=None) -> str:
            return ""

        def find_session(self, matches):
            return None

        def delete_sessions(self, matches) -> int:
            return 0

        def get_session(self, session_id: str):
            return None

        def delete_session(self, session_id: str) -> None:
            pass

        def cleanup_expired(self) -> int:
            return 0

    assert isinstance(Stub(), SessionStorePort)


# ---------------------------------------------------------------------------
# Concrete adapter satisfaction tests
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_pwd_context_satisfies_port():
    from src.core.auth.ports import PasswordHasherPort
    from src.infrastructure.auth.auth_rules import pwd_context

    assert isinstance(pwd_context, PasswordHasherPort)


@pytest.mark.unit
def test_file_user_repository_satisfies_port(tmp_path: Path) -> None:
    from src.core.auth.ports import UserRepositoryPort
    from src.infrastructure.auth.file_user_repository import FileUserRepository

    users_file = tmp_path / "users.json"
    assert isinstance(FileUserRepository(users_file=users_file), UserRepositoryPort)


@pytest.mark.unit
def test_session_store_satisfies_port():
    from src.core.auth.ports import SessionStorePort
    from src.infrastructure.auth.session_store import SessionStore

    assert isinstance(SessionStore(), SessionStorePort)
