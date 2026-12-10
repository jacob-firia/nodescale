# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Authentication service layer.

Pure business logic: the users, the pending codes, the password hasher and the
first-owner rules arrive as ports, built where the application is assembled.
"""

import asyncio
import secrets
from functools import cached_property
from typing import Any

from src.core.auth.exceptions import InvalidCredentialsException
from src.core.auth.first_owner import FirstOwnerSetup
from src.core.auth.one_time_codes import WrongCodeLimiter
from src.core.auth.people import PeopleError
from src.core.auth.ports import PasswordHasherPort, PendingCodesPort, UserRepositoryPort
from src.core.auth.roles import Role, role_of
from src.core.auth.use_cases.agent_key_service import AgentKeyService
from src.core.auth.use_cases.people_service import PeopleService


class TooManyWrongPasswordsError(PeopleError):
    """An address sent ``MAX_WRONG_CODES`` wrong passwords inside the minute: refused before any hash is checked."""

    status = 429
    title = "Too many wrong passwords"
    problem = "too-many-passwords"

    def __init__(self) -> None:
        super().__init__("Wait a minute and try again.")


class AuthManager:
    """Manages user authentication and password verification.

    Users are read through the repository on each call, so a user that
    ``gw-usermgr`` adds, changes or removes counts from the next sign-in or
    request on, without a restart.
    """

    def __init__(
        self,
        *,
        users: UserRepositoryPort,
        pending_codes: PendingCodesPort,
        hasher: PasswordHasherPort,
        setup: FirstOwnerSetup,
    ) -> None:
        """Initialize AuthManager.

        Args:
            users: The user records, read again on every call
            pending_codes: The people's one-time codes, written inside a users change
            hasher: Hashes and checks passwords
            setup: The first owner and owner recovery
        """
        self._repository = users
        self._hasher = hasher
        # One instance, so its wrong-code count is the server's.
        self.setup = setup
        # The Users page, one-time codes and password changes; one instance, so its wrong-code count is the server's.
        self.people = PeopleService(users, pending_codes, hasher)
        # Each person's agent key, over the same users and their lock.
        self.agent_keys = AgentKeyService(users)
        # Wrong passwords at sign-in, per client address; one instance, so its count is the server's.
        self.sign_in_limiter = WrongCodeLimiter()

    @cached_property
    def _unknown_user_hash(self) -> str:
        """A hash no password matches, checked for a name with no password, so its answer takes as long as a wrong one."""
        return str(self._hasher.hash(secrets.token_urlsafe(32)))

    @property
    def users(self) -> dict[str, Any]:
        """Every user record, each with its role, as stored now."""
        return self._repository.load()

    def current_record(self, username: str) -> dict[str, Any] | None:
        """*username*'s record as stored now, or ``None`` when the user is gone."""
        return self._repository.get(username)

    def verify_credentials(self, username: str, password: str) -> dict[str, Any]:
        """Verify user credentials.

        Args:
            username: Username to verify
            password: Password to verify

        Returns:
            User data dict if valid

        Raises:
            InvalidCredentialsException: If credentials are invalid
        """
        user = self.users.get(username)
        password_hash = user.get("hash") if user else None
        if user is None or not password_hash:
            # The same Argon2 work as a wrong password, so the answer's time
            # does not tell a name that exists from one that does not.
            self._hasher.verify(password, self._unknown_user_hash)
            raise InvalidCredentialsException()

        try:
            verified = self._hasher.verify(password, password_hash)
        except (ValueError, TypeError) as exc:
            raise InvalidCredentialsException() from exc
        if not verified:
            raise InvalidCredentialsException()

        return self.session_user(username, user)

    async def sign_in(self, username: str, password: str, address: str) -> dict[str, Any]:
        """Verify a sign-in from *address*; the session user.

        From an address that has sent ``MAX_WRONG_CODES`` wrong passwords in the
        last minute even the right password is refused, before any hash is
        checked. The Argon2 check runs in a worker thread, so a stream of
        sign-ins never stalls the event loop that serves every other request.
        The count is read and written here, on the event loop, never in the
        thread.

        Raises:
            TooManyWrongPasswordsError: If *address* is over the limit
            InvalidCredentialsException: If the credentials are wrong
        """
        if self.sign_in_limiter.blocked(address):
            raise TooManyWrongPasswordsError
        try:
            return await asyncio.to_thread(self.verify_credentials, username, password)
        except InvalidCredentialsException:
            self.sign_in_limiter.wrong(address)
            raise

    def session_user(self, username: str, user: dict[str, Any] | None = None) -> dict[str, Any]:
        """The user a password session of *username* carries, from their record now.

        Raises:
            InvalidCredentialsException: If no such user exists
        """
        user = user if user is not None else self.current_record(username)
        if user is None:
            raise InvalidCredentialsException()
        role = role_of(user)
        return {
            "username": username,
            "role": role.value,
            "is_admin": role is Role.OWNER,
            "display_name": user.get("display_name", username),
            # A password session: the auth middleware re-reads this user's
            # record on every request, so a removal or a role change counts
            # at once rather than when the session expires.
            "auth_source": "session",
        }
