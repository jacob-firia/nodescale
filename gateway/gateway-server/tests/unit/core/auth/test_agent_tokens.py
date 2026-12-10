# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Agent tokens: a trusted cloud's, verified by the shared verifier, then the agent lane's policy.

The gateway mints none of its own now. One it minted before agent keys replaced
them is refused with the "old" reason once its signature checks, expired or
not; anything that fails the signature is refused as any bad token is.
"""

from __future__ import annotations

import base64
import json
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any

import pytest

from src.core.auth.agent_keys import AgentKeyRefused
from src.core.auth.agent_tokens import (
    AUTH_SOURCE_CLOUD_AGENT,
    GATEWAY_ISSUER,
    MCP_PURPOSE,
    VerifiedAgentToken,
    verify_agent_credential,
)
from src.core.auth.assertion_verifier import verify_assertion
from src.core.auth.exceptions.auth_exceptions import (
    AssertionAudienceException,
    AssertionExpiredException,
    AssertionInvalidException,
)
from src.core.auth.roles import Role
from src.infrastructure.auth.key_store import KeyStore, SigningKey

if TYPE_CHECKING:
    from pathlib import Path

SERIAL = "gw-serial-1"
CLOUD = "example-cloud"
NOW = datetime(2026, 11, 12, 12, 0, tzinfo=UTC)
EIGHT_HOURS = 8 * 60 * 60


def _at(when: datetime):
    return lambda: when


@pytest.fixture
def cloud(tmp_path: Path) -> SigningKey:
    return KeyStore(tmp_path / "cloud", CLOUD).signing_key("agent")


@pytest.fixture
def gateway(tmp_path: Path) -> SigningKey:
    """The gateway's own agent key, which once signed its 8-hour tokens and signs agent keys now."""
    return KeyStore(tmp_path / "gateway", GATEWAY_ISSUER).signing_key("agent")


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def _sign(key: SigningKey, **changes: Any) -> str:
    """An agent token signed by *key*, as its issuer mints them, with *changes* (None drops a claim)."""
    iat = int(NOW.timestamp())
    claims: dict[str, Any] = {
        "iss": key.issuer,
        "aud": SERIAL,
        "sub": "agent:bot",
        "jti": "jti-1",
        "iat": iat,
        "exp": iat + EIGHT_HOURS,
        "purpose": MCP_PURPOSE,
        "kind": "agent",
        "role": "operator",
        "label": "bot",
    }
    claims = {k: v for k, v in {**claims, **changes}.items() if v is not None}
    header = _b64(json.dumps({"alg": "EdDSA", "kid": key.kid, "typ": "JWT"}).encode())
    payload = _b64(json.dumps(claims).encode())
    return f"{header}.{payload}.{_b64(key.sign(f'{header}.{payload}'.encode()))}"


def _verify(token: str, *keys: SigningKey, when: datetime = NOW, audience: str = SERIAL, own: str | None = None):
    return verify_agent_credential(token, {k.kid: k.anchor for k in keys}, audience, own_kid=own, now=_at(when))


def _token(token: str, *keys: SigningKey) -> VerifiedAgentToken:
    verified = _verify(token, *keys)
    assert isinstance(verified, VerifiedAgentToken)
    return verified


# -- A trusted cloud's token: the lane's policy ---------------------------------


def test_a_cloud_token_verifies_as_the_clouds_agent(cloud: SigningKey) -> None:
    verified = _token(_sign(cloud), cloud)
    assert verified.role is Role.OPERATOR
    assert verified.jti == "jti-1"
    assert verified.issuer == CLOUD
    assert verified.auth_source == AUTH_SOURCE_CLOUD_AGENT
    assert verified.subject == "agent:bot"


def test_an_owner_role_is_refused(cloud: SigningKey) -> None:
    with pytest.raises(AssertionInvalidException, match="viewer or operator"):
        _verify(_sign(cloud, role="owner"), cloud)


def test_a_token_with_no_role_is_a_viewers(cloud: SigningKey) -> None:
    assert _token(_sign(cloud, role=None), cloud).role is Role.VIEWER


@pytest.mark.parametrize("purpose", ["ble-console", None, ""])
def test_a_token_of_another_purpose_is_refused(cloud: SigningKey, purpose: str | None) -> None:
    with pytest.raises(AssertionInvalidException, match="purpose"):
        _verify(_sign(cloud, purpose=purpose), cloud)


def test_a_human_kind_is_refused(cloud: SigningKey) -> None:
    with pytest.raises(AssertionInvalidException, match="kind"):
        _verify(_sign(cloud, kind="human"), cloud)


def test_a_clouds_agent_key_is_refused(cloud: SigningKey) -> None:
    # Only the gateway's own agent key signs an agent key; a cloud's never opens one.
    with pytest.raises(AssertionInvalidException, match="only under this gateway's own key"):
        _verify(_sign(cloud, kind="agent-key", role=None), cloud)


def test_the_wrong_gateway_is_refused(cloud: SigningKey) -> None:
    with pytest.raises(AssertionAudienceException):
        _verify(_sign(cloud), cloud, audience="another-gateway")


def test_an_expired_cloud_token_is_told_the_clock(cloud: SigningKey) -> None:
    with pytest.raises(AssertionExpiredException, match="clock"):
        _verify(_sign(cloud), cloud, when=NOW + timedelta(seconds=EIGHT_HOURS + 120))


def test_an_unknown_key_is_refused(cloud: SigningKey, tmp_path: Path) -> None:
    other = KeyStore(tmp_path / "other", CLOUD).signing_key("agent")
    with pytest.raises(AssertionInvalidException, match="unknown signing key"):
        _verify(_sign(cloud), other)


def test_an_unknown_issuer_is_refused(cloud: SigningKey) -> None:
    with pytest.raises(AssertionInvalidException, match="unexpected issuer"):
        _verify(_sign(cloud, iss="somebody-else"), cloud)


def test_an_act_claim_names_who_acts_for_the_subject(cloud: SigningKey) -> None:
    verified = _token(_sign(cloud, act={"sub": "example-cloud"}), cloud)
    assert verified.act == "example-cloud"
    assert verified.actor == "agent:bot via example-cloud"


def test_without_an_act_claim_the_actor_is_the_subject(cloud: SigningKey) -> None:
    verified = _token(_sign(cloud), cloud)
    assert verified.act is None
    assert verified.actor == "agent:bot"


@pytest.mark.parametrize(
    "act",
    ["example-cloud", {"sub": 3}, {"sub": ""}, {"sub": "a\nforged log line"}, {"sub": "x" * 129}, {}],
    ids=["not an object", "sub not text", "empty", "control character", "too long", "no sub"],
)
def test_a_malformed_act_claim_is_refused(cloud: SigningKey, act: object) -> None:
    with pytest.raises(AssertionInvalidException, match="'act' claim"):
        _verify(_sign(cloud, act=act), cloud)


def test_an_agent_token_never_opens_a_web_session(cloud: SigningKey) -> None:
    with pytest.raises(AssertionInvalidException, match="scoped token cannot open a web session"):
        verify_assertion(_sign(cloud), {cloud.kid: cloud.anchor}, SERIAL, now=_at(NOW))


# -- A token the gateway itself minted: refused as old ---------------------------


@pytest.mark.parametrize("role", ["viewer", "operator"])
def test_a_token_the_gateway_minted_is_refused_as_old(gateway: SigningKey, role: str) -> None:
    with pytest.raises(AgentKeyRefused) as refused:
        _verify(_sign(gateway, role=role), gateway, own=gateway.kid)
    assert refused.value.reason == "old"


def test_an_expired_token_the_gateway_minted_is_refused_as_old_not_as_a_clock(gateway: SigningKey) -> None:
    # By the time anyone pastes an old line again it is past its eight hours.
    with pytest.raises(AgentKeyRefused) as refused:
        _verify(_sign(gateway), gateway, when=NOW + timedelta(days=30), own=gateway.kid)
    assert refused.value.reason == "old"


def test_the_old_refusal_comes_only_after_the_signature(gateway: SigningKey) -> None:
    token = _sign(gateway)
    header, payload, signature = token.split(".")
    forged = f"{header}.{payload}.{signature[:-4]}AAAA"
    with pytest.raises(AssertionInvalidException, match="signature"):
        _verify(forged, gateway, own=gateway.kid)


def test_an_old_token_under_a_key_the_gateway_no_longer_trusts_is_refused_as_unknown(
    gateway: SigningKey, cloud: SigningKey
) -> None:
    # After its agent key is rotated, an old token's key is simply unknown.
    with pytest.raises(AssertionInvalidException, match="unknown signing key"):
        _verify(_sign(gateway), cloud)


def test_a_cloud_cannot_pass_its_token_off_as_the_gateways(cloud: SigningKey) -> None:
    # The issuer is the signing key's, never the token's say: a cloud's key signs only for the cloud.
    with pytest.raises(AssertionInvalidException, match="unexpected issuer"):
        _verify(_sign(cloud, iss=GATEWAY_ISSUER), cloud)
