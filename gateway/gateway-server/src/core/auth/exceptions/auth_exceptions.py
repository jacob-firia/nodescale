# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Authentication domain exceptions.

Plain Exception subclasses — no HTTP awareness. Translation to HTTP responses
lives in src/infrastructure/errors/handler_registrations.py.
"""


class InvalidCredentialsException(Exception):  # noqa: N818
    """Raised when login credentials are invalid."""

    DETAIL = "Invalid username or password"

    def __init__(self) -> None:
        super().__init__(self.DETAIL)


class SessionNotFoundException(Exception):  # noqa: N818
    """Raised when session is not found or expired."""

    DETAIL = "Session not found or expired"

    def __init__(self) -> None:
        super().__init__(self.DETAIL)


class ForbiddenException(Exception):  # noqa: N818
    """Raised when an authenticated user lacks the required privilege.

    Distinct from SessionNotFoundException: the caller *is* authenticated,
    they are simply not permitted. Conflating the two produced the misleading
    "Session not found or expired" that an operator saw when a permissions
    check failed.

    Role-aware: a refusal by
    a role check carries the caller's ``role`` and the route's
    ``required_role``, which the HTTP handler adds to the problem body so the
    web app can say why. Both are plain strings (the ``Role`` values), keeping
    this module free of any import. A bare ``ForbiddenException()`` from an
    older caller still works and answers with the legacy detail and no role
    fields.
    """

    DETAIL = "Administrator access required"

    def __init__(
        self,
        detail: str | None = None,
        *,
        role: str | None = None,
        required_role: str | None = None,
    ) -> None:
        self.role = role
        self.required_role = required_role
        if detail is None:
            detail = self._default_detail(role, required_role)
        self.detail = detail
        super().__init__(detail)

    @classmethod
    def _default_detail(cls, role: str | None, required_role: str | None) -> str:
        if required_role is None:
            return cls.DETAIL
        if required_role == "owner":
            need = "This needs the owner role."
        else:
            need = f"This needs the {required_role} role or higher."
        if role is None:
            return need
        return f"{need} You are signed in as {role}."


class AssertionInvalidException(Exception):  # noqa: N818
    """Raised when a cloud-signed assertion fails verification.

    Covers every *cryptographic or structural* rejection — bad signature,
    malformed token, unknown key id, wrong audience, wrong issuer. Deliberately
    carries a caller-visible reason: this path is used by developers debugging
    access to a gateway they may only reach over a slow SSH session, and a bare
    "invalid" turns a five-second fix into an afternoon. Nothing in the reason
    is secret — the token was presented by the caller and the keyset is public.
    """

    def __init__(self, reason: str) -> None:
        self.reason = reason
        super().__init__(reason)


class AssertionAudienceException(AssertionInvalidException):
    """Raised when a verified assertion was minted for another gateway.

    A subclass, so every handler of ``AssertionInvalidException`` still catches
    it. A service that answers with its own refusal codes needs to tell this
    case apart from a bad signature without matching on message text.
    """


class AssertionExpiredException(Exception):  # noqa: N818
    """Raised when an assertion is outside its validity window.

    Kept distinct from AssertionInvalidException on purpose. An expired token
    and a forged one are the same HTTP status but completely different problems,
    and the more common one in practice is a gateway whose clock has
    drifted — which, reported as a generic auth failure, gets debugged as a key
    or signature problem for hours. The message names the clock explicitly.

    ``kind`` is the token's ``kind`` claim and ``issuer`` the issuer its key signs
    for, both set only once its signature checked: an expired agent key, or an
    expired token this gateway once minted, is told so in words its person can
    act on.
    """

    def __init__(self, reason: str) -> None:
        self.reason = reason
        self.kind: str | None = None
        self.issuer: str | None = None
        super().__init__(reason)


class AssertionReplayedException(Exception):  # noqa: N818
    """Raised when an assertion's jti has already been redeemed.

    A verified assertion is a bearer token: whoever holds it can spend it. It
    cannot be revoked on an offline gateway, so single use is what bounds the
    damage of one leaking into a log or a shell history.
    """

    DETAIL = "This assertion has already been redeemed"

    def __init__(self) -> None:
        super().__init__(self.DETAIL)
