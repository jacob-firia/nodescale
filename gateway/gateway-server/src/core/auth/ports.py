# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Port interfaces for the auth bounded context."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Optional, Protocol, runtime_checkable

if TYPE_CHECKING:
    from collections.abc import Callable
    from datetime import datetime


@runtime_checkable
class PasswordHasherPort(Protocol):
    """Hash and verify user passwords.

    Concrete: passlib's CryptContext (``pwd_context`` in
    src/infrastructure/auth/auth_rules.py, Argon2 by default).
    """

    def verify(self, plain: str, hashed: str) -> bool: ...

    def hash(self, plain: str) -> str: ...


@runtime_checkable
class UserRepositoryPort(Protocol):
    """Load and persist user records.

    The repository encapsulates its backing store (path, DB handle, etc.)
    at construction time so that callers do not need to know where users
    are persisted, and the port's signatures carry no paths.

    Concrete: src/infrastructure/auth/file_user_repository.py over the
    users file. ``update`` applies a change to the users as they are when it
    runs, never to a copy read earlier, so two writers cannot undo each other.
    """

    def load(self) -> dict[str, Any]: ...

    def get(self, username: str) -> dict[str, Any] | None:
        """A copy of *username*'s record, or ``None`` when there is none."""
        ...

    def update(self, change: Callable[[dict[str, Any]], dict[str, Any]]) -> dict[str, Any]: ...


@runtime_checkable
class PendingCodesPort(Protocol):
    """The pending one-time codes, one entry per person (``src.core.auth.one_time_codes``).

    Written only inside a users-file change, while that file is locked.
    Concrete: src/infrastructure/auth/pending_codes_store.py.
    """

    def read(self) -> dict[str, dict[str, Any]]: ...

    def write(self, codes: dict[str, dict[str, Any]]) -> None: ...


@runtime_checkable
class SessionStorePort(Protocol):
    """Create, retrieve, and expire user sessions.

    Concrete: src/infrastructure/auth/session_store.py::SessionStore.
    """

    def create_session(
        self, user_data: dict[str, Any], ttl_hours: int = 24, *, expires_at: Optional[datetime] = None
    ) -> str: ...

    def find_session(self, matches: Callable[[dict[str, Any]], bool]) -> Optional[str]: ...

    def delete_sessions(self, matches: Callable[[dict[str, Any]], bool], *, keep: Optional[str] = None) -> int: ...

    def get_session(self, session_id: str) -> Optional[dict[str, Any]]: ...

    def delete_session(self, session_id: str) -> None: ...

    def cleanup_expired(self) -> int: ...


@runtime_checkable
class AssertionReplayPort(Protocol):
    """Record redeemed assertion ids so each one is spendable exactly once.

    A verified assertion is a bearer token and an offline gateway cannot ask the
    cloud whether one was revoked, so single use is the only bound on a token
    that leaks into a log or a shell history.

    Concrete: src/infrastructure/auth/assertion_replay_store.py.
    """

    def claim(self, jti: str, expires_at: datetime, leeway_seconds: int = 0) -> bool:
        """Return True on first redemption, False if already spent."""
        ...

    def evict_expired(self) -> int: ...


class TrustAnchor(Protocol):
    """One public key a gateway trusts, and the one issuer it may sign for.

    Concrete: src/infrastructure/auth/trust_keyset.py::TrustedKey.
    """

    @property
    def kid(self) -> str: ...

    @property
    def issuer(self) -> str: ...

    def verify(self, signature: bytes, message: bytes) -> bool:
        """True when *signature* is this key's over *message*; never raises."""
        ...


class AgentTokenRegistryPort(Protocol):
    """The agent tokens and signing keys revoked before their tokens expire.

    Concrete: src/infrastructure/auth/agent_token_registry.py.
    """

    def revoke_key(self, kid: str) -> None:
        """Revoke every token one key signed."""
        ...

    def is_revoked(self, jti: str, kid: str) -> bool: ...
