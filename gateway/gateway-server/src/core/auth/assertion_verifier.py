# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Offline verification of cloud-signed gateway session assertions.

The cloud signs a short-lived statement — "<subject> may open a session on
<serial> until <exp>" — and the holder carries it to the gateway themselves,
typically over SSH. Verification here is pure local math against a
public key the gateway already holds, so it works with the cloud proxy down,
which is usually exactly why someone is SSHed in.

**Why this parses JOSE by hand instead of using a JWT library.** The gateway
already ships ``cryptography`` and nothing else; adding a JWT dependency to an
image that runs on customer hardware buys little and costs a supply-chain
surface. More importantly, the classic JWT failure is a verifier that *dispatches
on the header's ``alg``* and so can be talked into ``none`` or into treating a
public key as an HMAC secret. This module never dispatches: Ed25519 is the only
code path that exists, and a header advertising anything else is rejected before
a key is even selected. The bug class is absent rather than defended against.

Verification order is deliberate — signature first, claims second. Every claim is
attacker-controlled until the signature says otherwise; the sole exception is
``kid``, which must be read first to pick a key, and where the worst an attacker
achieves is naming a key we do not have.

**A token with a purpose is scoped to one service; the web login refuses all of
them.** The cloud signs other tokens with the same keys — the Bluetooth setup
console's, for one — and marks each with a ``purpose`` claim. Every service
shares ``verify_signed_claims``; only ``verify_assertion`` opens a web session,
and it refuses a ``purpose`` claim of any value, so a token handed to one
service can never be turned into an admin session on the gateway.
"""

from __future__ import annotations

import base64
import binascii
import json
import logging
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from src.core.auth.exceptions.auth_exceptions import (
    AssertionAudienceException,
    AssertionExpiredException,
    AssertionInvalidException,
)
from src.core.auth.roles import Role

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

    from src.core.auth.ports import TrustAnchor

log = logging.getLogger(__name__)

#: The only accepted signature algorithm. Not a default — the only option.
ASSERTION_ALG = "EdDSA"

#: Tolerance on ``exp`` and ``nbf``, in seconds.
#:
#: Gateways keep time over NTP through a customer's network, which is not always
#: reliable, and a minute of drift must not read as an authentication failure.
#: Applied ONLY to the validity window — never to ``iat``, which is informational
#: here (``exp`` already bounds the token, so gating on ``iat`` would add a second
#: way for a slow clock to lock us out while forbidding nothing new).
DEFAULT_LEEWAY_SECONDS = 60

#: Sanity ceiling on a token's total lifetime. Policy lives in the cloud (one
#: hour); this only refuses the absurd — a stolen signing key minting a
#: decade-long token that an offline gateway could never revoke. Deliberately far
#: above the policy value so raising the cloud-side TTL never requires touching
#: gateways, a coupling this design avoids.
MAX_ASSERTION_LIFETIME_SECONDS = 86_400

#: The ``kind`` of a person's agent key. The one token allowed past the day's
#: ceiling, and only when the gateway itself signed it, under its own agent key:
#: the key is revocable here (its record lives on the account and every request
#: re-reads it), which a token another issuer signs is not.
AGENT_KEY_KIND = "agent-key"

#: The ceiling on an agent key's lifetime: a year, and a day of slack for the clock.
MAX_AGENT_KEY_LIFETIME_SECONDS = 366 * 86_400

@dataclass(frozen=True)
class VerifiedAssertion:
    """A verified assertion's claims. Only ever constructed after the signature checks out."""

    subject: str
    """Lease-style holder id: an email, or ``email:agent-label``."""

    kind: str
    """``human`` or ``agent``: whether a person or an agent holds the session."""

    is_admin: bool
    """The cloud-authorized admin grant. The gateway honours what is signed; it never decides."""

    role: Role
    """The signed ``role`` claim, or without one the role ``is_admin`` implies
    (true is owner, false operator).
    Always consistent with ``is_admin``: ``is_admin == (role is Role.OWNER)``."""

    jti: str
    """Unique token id — what the replay store records so redemption is single-use."""

    expires_at: int
    """Epoch seconds."""

    issued_at: int
    """Epoch seconds. Informational: not used to accept or reject."""

    kid: str
    """Which trust anchor verified it — carried so the audit trail names the key."""

    sid: str | None = None
    """Self-reported agent session id.

    OBSERVABILITY METADATA ONLY, and MUST NEVER be authorization-bearing. It is
    signed, so it is tamper-evident in transit — meaning "the caller claimed this
    session id when the cloud issued the token", NOT "this is genuinely their
    session". Nothing may branch on it.
    """


def _b64url_decode(segment: str) -> bytes:
    padding = "=" * (-len(segment) % 4)
    try:
        return base64.urlsafe_b64decode(segment + padding)
    except (binascii.Error, ValueError) as exc:
        raise AssertionInvalidException("token is not valid base64url") from exc


def _decode_json_segment(segment: str, what: str) -> Mapping[str, Any]:
    try:
        value = json.loads(_b64url_decode(segment))
    except (ValueError, RecursionError) as exc:
        # Junk is a refusal, never a crash: json.loads raises UnicodeDecodeError
        # on a segment that is not UTF-8, a plain ValueError on an integer of
        # thousands of digits, and RecursionError on nesting past the
        # interpreter's limit (JSONDecodeError is a ValueError too).
        raise AssertionInvalidException(f"token {what} is not valid JSON") from exc
    if not isinstance(value, dict):
        raise AssertionInvalidException(f"token {what} is not a JSON object")
    return value


def _require_str(claims: Mapping[str, Any], name: str) -> str:
    value = claims.get(name)
    if not isinstance(value, str) or not value:
        raise AssertionInvalidException(f"token is missing the '{name}' claim")
    return value


def _require_int(claims: Mapping[str, Any], name: str) -> int:
    value = claims.get(name)
    # bool is an int subclass in Python; a boolean timestamp is malformed.
    if isinstance(value, bool) or not isinstance(value, int):
        raise AssertionInvalidException(f"token '{name}' claim is missing or not an integer")
    return value


def _verify_signature(token: str, trusted_keys: Mapping[str, TrustAnchor]) -> tuple[str, Mapping[str, Any]]:
    """Parse the compact JWS and prove the cloud signed it.

    Returns the kid that verified it and the payload claims. Nothing in the
    payload is even decoded until the signature has been checked.
    """
    parts = token.strip().split(".")
    if len(parts) != 3:
        raise AssertionInvalidException("token is not a compact JWS (expected three dot-separated segments)")
    header_b64, payload_b64, signature_b64 = parts

    header = _decode_json_segment(header_b64, "header")

    # Pin the algorithm BEFORE selecting a key. Read as a value to compare, never
    # used to choose a verification routine — 'none' has nowhere to go.
    if header.get("alg") != ASSERTION_ALG:
        raise AssertionInvalidException(f"unsupported alg {header.get('alg')!r} — only {ASSERTION_ALG} is accepted")

    kid = header.get("kid")
    if not isinstance(kid, str) or not kid:
        raise AssertionInvalidException("token header has no kid")

    key = trusted_keys.get(kid)
    if key is None:
        known = ", ".join(sorted(trusted_keys)) or "none"
        raise AssertionInvalidException(f"unknown signing key {kid!r} — this gateway trusts: {known}")

    signature = _b64url_decode(signature_b64)
    # RFC 7515 §5.2: the signing input is the ASCII of "<header>.<payload>".
    try:
        signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
    except UnicodeEncodeError as exc:
        raise AssertionInvalidException("token is not valid base64url") from exc
    if not key.verify(signature, signing_input):
        raise AssertionInvalidException("signature does not verify")

    return kid, _decode_json_segment(payload_b64, "payload")


def _check_validity_window(claims: Mapping[str, Any], now_epoch: int, leeway_seconds: int) -> None:
    """Enforce exp/nbf with leeway, naming the clock when they fail."""
    expires_at = _require_int(claims, "exp")

    if now_epoch > expires_at + leeway_seconds:
        # Name the clock. An expired token and a drifted gateway look identical
        # from the outside, and the drifted one gets misdiagnosed for hours.
        raise AssertionExpiredException(
            f"assertion expired at {_iso(expires_at)}; this gateway's clock reads "
            f"{_iso(now_epoch)} (allowing {leeway_seconds}s skew). If that time looks "
            "wrong, the gateway clock has drifted — check NTP / timedatectl."
        )

    not_before = claims.get("nbf")
    # bool is an int subclass in Python, so exclude it explicitly; the combined
    # condition (rather than a precomputed flag) is what narrows the type.
    if isinstance(not_before, int) and not isinstance(not_before, bool) and now_epoch + leeway_seconds < not_before:
        raise AssertionExpiredException(
            f"assertion is not valid until {_iso(not_before)}; this gateway's clock "
            f"reads {_iso(now_epoch)} (allowing {leeway_seconds}s skew). If that time "
            "looks wrong, the gateway clock has drifted — check NTP / timedatectl."
        )


@dataclass(frozen=True)
class SignedClaims:
    """A token the cloud signed for this gateway, inside its validity window.

    What every cloud-signed token must satisfy, whatever it is for. The caller
    applies its own policy to ``claims`` — the web login one way, a scoped
    service another.
    """

    kid: str
    issuer: str
    """The issuer the verifying key signs for, which the token's ``iss`` matched."""
    subject: str
    jti: str
    expires_at: int
    issued_at: int
    claims: Mapping[str, Any]
    """Every payload claim, verified by signature but not yet by policy."""


def verify_signed_claims(
    token: str,
    trusted_keys: Mapping[str, TrustAnchor],
    expected_audience: str,
    *,
    now: Callable[[], datetime] | None = None,
    leeway_seconds: int = DEFAULT_LEEWAY_SECONDS,
    own_agent_kid: str | None = None,
) -> SignedClaims:
    """Verify signature, issuer, audience, identity claims and lifetime.

    Args:
        token: The compact JWS the caller presented.
        trusted_keys: kid -> trust anchor, from ``load_trust_keyset``. Each key
            names the one issuer it may sign for, and the token's ``iss`` must
            be that issuer: a key trusted for one issuer cannot vouch for
            another's tokens.
        expected_audience: This gateway's serial. The token's ``aud`` must match
            it exactly, so a token minted for one gateway is inert on every
            other — the property that makes handing one out low-stakes.
        now: Clock seam. Injected so expiry boundaries are tested exactly rather
            than by sleeping.
        leeway_seconds: Tolerance on ``exp``/``nbf`` only.
        own_agent_kid: The kid of the gateway's own agent key, when it has one.
            A token of kind ``agent-key`` is honoured only under that kid, and
            only it may live past a day (up to a year); without it, every
            ``agent-key`` token is refused.

    Raises:
        AssertionExpiredException: Outside the validity window — a clock problem,
            reported as one. Its ``kind`` is the token's and its ``issuer`` the
            signing key's (both read after the signature).
        AssertionInvalidException: Anything else.
    """
    clock = now or (lambda: datetime.now(UTC))

    kid, claims = _verify_signature(token, trusted_keys)

    # -- Past this line, and only past this line, the claims are trustworthy. --

    issuer = trusted_keys[kid].issuer
    if claims.get("iss") != issuer:
        raise AssertionInvalidException(
            f"unexpected issuer {claims.get('iss')!r} — key {kid!r} signs only for {issuer!r}"
        )

    audience = claims.get("aud")
    if audience != expected_audience:
        raise AssertionAudienceException(
            f"token is for gateway {audience!r}, but this gateway is {expected_audience!r}"
        )

    subject = _require_str(claims, "sub")
    jti = _require_str(claims, "jti")
    expires_at = _require_int(claims, "exp")
    issued_at = _require_int(claims, "iat")

    kind = claims.get("kind")
    ceiling = MAX_ASSERTION_LIFETIME_SECONDS
    if kind == AGENT_KEY_KIND:
        # Only the gateway's own agent key signs an agent key; a trusted cloud's never does.
        if own_agent_kid is None or kid != own_agent_kid:
            raise AssertionInvalidException(f"an agent key is honoured only under this gateway's own key, not {kid!r}")
        ceiling = MAX_AGENT_KEY_LIFETIME_SECONDS

    if expires_at - issued_at > ceiling:
        raise AssertionInvalidException(f"token lifetime {expires_at - issued_at}s exceeds the {ceiling}s maximum")

    try:
        _check_validity_window(claims, int(clock().timestamp()), leeway_seconds)
    except AssertionExpiredException as expired:
        expired.kind = kind if isinstance(kind, str) else None
        expired.issuer = issuer
        raise

    return SignedClaims(
        kid=kid,
        issuer=issuer,
        subject=subject,
        jti=jti,
        expires_at=expires_at,
        issued_at=issued_at,
        claims=claims,
    )


def verify_assertion(
    token: str,
    trusted_keys: Mapping[str, TrustAnchor],
    expected_audience: str,
    *,
    now: Callable[[], datetime] | None = None,
    leeway_seconds: int = DEFAULT_LEEWAY_SECONDS,
) -> VerifiedAssertion:
    """Verify one compact JWS assertion offline, for a web session.

    ``verify_signed_claims`` checks what every cloud-signed token must satisfy;
    this adds the web login's policy: the holder kind, the admin grant, the
    optional role and the optional session id. Arguments and exceptions are those of
    ``verify_signed_claims``.

    Returns:
        The verified claims.
    """
    signed = verify_signed_claims(token, trusted_keys, expected_audience, now=now, leeway_seconds=leeway_seconds)
    claims = signed.claims

    if "purpose" in claims:
        raise AssertionInvalidException(
            f"token has purpose {claims['purpose']!r} — a scoped token cannot open a web session"
        )

    kind = claims.get("kind")
    if kind not in ("human", "agent"):
        raise AssertionInvalidException(f"token 'kind' claim is {kind!r}, expected human or agent")

    is_admin = claims.get("is_admin")
    if not isinstance(is_admin, bool):
        # No truthiness coercion on a privilege flag: a string "false" is not a
        # grant, and silently reading it as one would be the worst possible bug.
        raise AssertionInvalidException("token 'is_admin' claim is missing or not a boolean")

    role = _role_claim(claims, is_admin=is_admin)

    sid = claims.get("sid")
    if sid is not None and not isinstance(sid, str):
        raise AssertionInvalidException("token 'sid' claim is not a string")

    return VerifiedAssertion(
        subject=signed.subject,
        kind=kind,
        is_admin=role is Role.OWNER,
        role=role,
        jti=signed.jti,
        expires_at=signed.expires_at,
        issued_at=signed.issued_at,
        kid=signed.kid,
        sid=sid,
    )


def _role_claim(claims: Mapping[str, Any], *, is_admin: bool) -> Role:
    """The optional signed ``role`` claim, or the role ``is_admin`` implies.

    A present claim must name one of the three roles exactly. Anything else is
    a malformed token and is refused, rather than read as a lower role: a
    signed token is the cloud's word, and one that says something unreadable
    points at a bug worth seeing, not one to paper over.
    """
    if "role" not in claims:
        return Role.OWNER if is_admin else Role.OPERATOR
    raw = claims["role"]
    if not isinstance(raw, str):
        raise AssertionInvalidException("token 'role' claim is not a string")
    try:
        return Role(raw)
    except ValueError:
        raise AssertionInvalidException(
            f"token 'role' claim is {raw!r}, expected owner, operator or viewer"
        ) from None


def _iso(epoch_seconds: int) -> str:
    """Format an epoch for a human staring at an SSH session."""
    return datetime.fromtimestamp(epoch_seconds, UTC).isoformat(timespec="seconds")
