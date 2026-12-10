# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Agent tokens over HTTP: a trusted cloud's opens a session, an old gateway token is told what to do.

The gateway mints no agent tokens of its own now; a person's agent key replaced
them (``test_agent_key_routes.py``). What stays is a trusted cloud's token, the
owner's revoke-key, and the refusal an old gateway token gets, proven on tokens
the former minting code signed and saved as a fixture before it was deleted.

The auth middleware runs live (``DEV_DISABLE_AUTH=false``): with the default, every
request gets a synthetic dev user and a broken agent lane would still pass.
"""

from __future__ import annotations

import base64
import json
import logging
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi import FastAPI
from fastapi.testclient import TestClient

from src.api.authz import Role, min_role
from src.api.middleware.auth import AuthMiddleware
from src.api.routers.agent_token_routes import router as agent_token_router
from src.api.routers.auth_routes import router as auth_router
from src.cli.auth.usermgr import UserManager
from src.core.auth.agent_keys import refusal_text
from src.core.auth.agent_tokens import AGENT_KEY_PURPOSE, GATEWAY_ISSUER
from src.core.firmware.site_key import KEY_ALGORITHMS
from src.core.shared.clock import TestClock, reset_clock, set_clock
from src.infrastructure.auth.key_store import KeyStore
from src.infrastructure.auth.session_store import SessionStore
from src.infrastructure.auth.trust_keyset import load_keyset_file
from src.infrastructure.auth.users_file_auth import users_file_auth
from src.infrastructure.config import reset_settings
from src.infrastructure.errors.handler_registrations import register_domain_exception_handlers
from src.infrastructure.server.request_context import get_actor, get_auth_source

if TYPE_CHECKING:
    from collections.abc import Iterator

pytestmark = pytest.mark.unit

SERIAL = "agent-test-gateway"
TOKENS = "/api/v1/agent-tokens"
EXCHANGE = "/api/v1/auth/agent-session"
CLOUD_KID = "cloud-key"
HOST = "gw-fixture-host"

FIXTURE = json.loads(
    (Path(__file__).parents[2] / "core" / "auth" / "fixtures" / "agent_token_upgrade_fixture.json").read_text(
        encoding="utf-8"
    )
)
#: When the fixture's tokens were signed: the gateway's lives eight hours from here, the cloud's fifteen minutes.
SIGNED_AT = FIXTURE["fixedClockEpochSeconds"]


def _joined(parts: dict[str, str]) -> str:
    return ".".join((parts["protected"], parts["body"], parts["sig"]))


OLD_TOKEN = _joined(FIXTURE["gatewaySigned"])
FIXTURE_CLOUD_TOKEN = _joined(FIXTURE["cloudSigned"])


def _b64u(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


class Cloud:
    """Stands in for a cloud that signs agent tokens with its own key."""

    def __init__(self) -> None:
        self._key = Ed25519PrivateKey.generate()

    def keyset(self) -> dict[str, Any]:
        raw = self._key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
        return {"keys": [{"kid": CLOUD_KID, "kty": "OKP", "crv": "Ed25519", "x": _b64u(raw)}]}

    def token(self, **overrides: Any) -> str:
        iat = int(datetime.now(UTC).timestamp())
        claims: dict[str, Any] = {
            "iss": "a-cloud",
            "sub": "someone@example.com:assistant",
            "aud": SERIAL,
            "iat": iat,
            "exp": iat + 3600,
            "jti": "cloud-jti-1",
            "kind": "agent",
            "purpose": "mcp",
        }
        claims.update(overrides)
        claims = {k: v for k, v in claims.items() if v is not None}
        header = _b64u(json.dumps({"alg": "EdDSA", "kid": CLOUD_KID}).encode())
        payload = _b64u(json.dumps(claims).encode())
        signature = self._key.sign(f"{header}.{payload}".encode("ascii"))
        return f"{header}.{payload}.{_b64u(signature)}"


def _app(tmp_path: Path) -> FastAPI:
    app = FastAPI()
    register_domain_exception_handlers(app)
    app.add_middleware(AuthMiddleware)
    app.state.session_store = SessionStore()
    app.state.auth_manager = users_file_auth(tmp_path / "users.json")
    app.include_router(auth_router)
    app.include_router(agent_token_router)

    @app.get("/api/v1/whoami", dependencies=[min_role(Role.VIEWER)])
    async def whoami() -> dict[str, Any]:
        # What every write's audit line and event-ring record are stamped with.
        return {"actor": get_actor(), "auth_source": get_auth_source()}

    @app.post("/api/v1/write", dependencies=[min_role(Role.OPERATOR)])
    async def write() -> dict[str, Any]:
        return {"actor": get_actor(), "auth_source": get_auth_source()}

    _ = (whoami, write)
    return app


@pytest.fixture
def env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    monkeypatch.setenv("DEV_DISABLE_AUTH", "false")
    monkeypatch.setenv("AUTH_USERS_FILE", str(tmp_path / "users.json"))
    monkeypatch.setenv("AUTH_KEYS_DIR", str(tmp_path / "keys"))
    monkeypatch.setenv("DEV_GATEWAY_SITE_NAME", SERIAL)
    for name in ("AUTH_ASSERTION_IMAGE_KEYSET_FILE", "AUTH_ASSERTION_KEYSET_FILE", "AUTH_ASSERTION_ISSUER"):
        monkeypatch.delenv(name, raising=False)
    reset_settings()
    users = UserManager(tmp_path / "users.json")
    users.add_user("olive", "owner-pw", Role.OWNER)
    users.add_user("otto", "operator-pw", Role.OPERATOR)
    yield tmp_path
    reset_settings()


@pytest.fixture
def gateway(env: Path) -> FastAPI:
    return _app(env)


def _signed_in(app: FastAPI, username: str, password: str) -> TestClient:
    client = TestClient(app)
    response = client.post("/api/v1/auth/login", json={"username": username, "password": password})
    assert response.status_code == 200, response.text
    return client


def _agent(app: FastAPI, token: str) -> TestClient:
    """A client holding only the session its token is exchanged for, as an agent's host would."""
    client = TestClient(app)
    response = client.post(EXCHANGE, headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 200, response.text
    return client


def _exchange_status(app: FastAPI, token: str) -> int:
    return TestClient(app).post(EXCHANGE, headers={"Authorization": f"Bearer {token}"}).status_code


# -- Removed: the gateway mints, lists and revokes no tokens of its own --------------


@pytest.mark.parametrize(
    ("method", "path"),
    [("POST", TOKENS), ("GET", TOKENS), ("DELETE", f"{TOKENS}/mP8kDG2NmcV5RYZvaEbazA")],
    ids=["mint", "list", "revoke one"],
)
def test_the_removed_operations_answer_404_even_to_an_owner(gateway: FastAPI, method: str, path: str) -> None:
    owner = _signed_in(gateway, "olive", "owner-pw")
    assert owner.request(method, path, json={"label": "assistant", "role": "operator"}).status_code == 404


def test_only_an_owner_may_revoke_a_key(gateway: FastAPI) -> None:
    operator = _signed_in(gateway, "otto", "operator-pw")
    assert operator.post(f"{TOKENS}/revoke-key", json={"kid": "agent-x"}).status_code == 403
    assert TestClient(gateway).post(f"{TOKENS}/revoke-key", json={"kid": "agent-x"}).status_code == 401


def test_revoking_the_gateways_own_key_replaces_it(gateway: FastAPI, env: Path) -> None:
    gateway.state.key_store = KeyStore(env / "keys", GATEWAY_ISSUER, algorithms=KEY_ALGORITHMS)
    kid = gateway.state.key_store.signing_key(AGENT_KEY_PURPOSE).kid
    result = _signed_in(gateway, "olive", "owner-pw").post(f"{TOKENS}/revoke-key", json={"kid": kid}).json()["data"]
    assert result["endedJtis"] == []
    assert result["newKid"] not in (None, kid)
    assert gateway.state.key_store.existing_key(AGENT_KEY_PURPOSE).kid == result["newKid"]


# -- An old token the gateway minted ----------------------------------------------


class _FixtureKeyStore:
    """The key store of a gateway that minted the fixture's token: its agent key is the fixture's public half."""

    def __init__(self, tmp_path: Path) -> None:
        keyset = tmp_path / "fixture-gateway-key.json"
        keyset.write_text(json.dumps({"keys": [{**FIXTURE["gatewayKey"], "iss": GATEWAY_ISSUER}]}), encoding="utf-8")
        trusted = load_keyset_file(keyset)
        assert trusted is not None
        self.anchor = trusted[FIXTURE["gatewayKey"]["kid"]]
        self.kid = self.anchor.kid

    def existing_key(self, purpose: str) -> _FixtureKeyStore | None:
        return self if purpose == AGENT_KEY_PURPOSE else None


@pytest.fixture
def upgraded(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[FastAPI]:
    """A gateway upgraded from one that minted the fixture's token, still holding that key and that registry file."""
    monkeypatch.setenv("DEV_DISABLE_AUTH", "false")
    monkeypatch.setenv("AUTH_USERS_FILE", str(tmp_path / "users.json"))
    monkeypatch.setenv("AUTH_KEYS_DIR", str(tmp_path / "keys"))
    monkeypatch.setenv("DEV_GATEWAY_SITE_NAME", FIXTURE["audience"])
    for name in ("AUTH_ASSERTION_IMAGE_KEYSET_FILE", "AUTH_ASSERTION_KEYSET_FILE", "AUTH_ASSERTION_ISSUER"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr("src.api.dependencies.site_label.socket.gethostname", lambda: HOST)
    (tmp_path / "keys").mkdir()
    (tmp_path / "keys" / "agent_tokens.json").write_text(json.dumps(FIXTURE["registry"]), encoding="utf-8")
    reset_settings()
    UserManager(tmp_path / "users.json").add_user("olive", "owner-pw", Role.OWNER)
    app = _app(tmp_path)
    app.state.key_store = _FixtureKeyStore(tmp_path)
    yield app
    reset_clock()
    reset_settings()


OLD_TEXT = f"Old agent token. Make a key on Connect an Agent at {HOST} or ask olive."


@pytest.mark.parametrize(
    "now",
    [SIGNED_AT + 60, SIGNED_AT + 8 * 3600 + 3600, None],
    ids=["within its eight hours", "an hour past them", "today"],
)
def test_an_old_gateway_token_is_told_to_make_a_key(upgraded: FastAPI, now: int | None) -> None:
    if now is not None:
        set_clock(TestClock(float(now)))
    response = TestClient(upgraded).post(EXCHANGE, headers={"Authorization": f"Bearer {OLD_TOKEN}"})
    body = response.json()
    assert response.status_code == 401
    assert body["detail"] == OLD_TEXT == refusal_text("old", HOST, "olive")
    assert len(body["detail"]) <= 110
    assert "session" not in response.cookies
    assert upgraded.state.session_store.find_session(lambda _user: True) is None


def test_an_old_token_opens_nothing_on_any_route(upgraded: FastAPI) -> None:
    set_clock(TestClock(float(SIGNED_AT + 60)))
    bearer = {"Authorization": f"Bearer {OLD_TOKEN}"}
    client = TestClient(upgraded)
    assert client.get("/api/v1/whoami", headers=bearer).status_code == 401
    assert client.post("/api/v1/write", headers=bearer).status_code == 401
    assert client.post("/api/v1/auth/assert", json={"assertion": OLD_TOKEN}).status_code == 401


def test_a_tampered_old_token_gets_no_old_token_text(upgraded: FastAPI) -> None:
    # The old-token words come only after the signature checks: a forged token learns nothing.
    set_clock(TestClock(float(SIGNED_AT + 60)))
    parts = dict(FIXTURE["gatewaySigned"])
    parts["sig"] = parts["sig"][:-4] + ("AAAA" if not parts["sig"].endswith("AAAA") else "BBBB")
    response = TestClient(upgraded).post(EXCHANGE, headers={"Authorization": f"Bearer {_joined(parts)}"})
    assert response.status_code == 401
    assert "Old agent token" not in response.text


class _NoAgentKey:
    """A key store whose agent key was rotated away: the old token's key is trusted no more."""

    def existing_key(self, _purpose: str) -> None:
        return None


def test_after_the_key_is_rotated_an_old_token_is_an_unknown_one(upgraded: FastAPI) -> None:
    set_clock(TestClock(float(SIGNED_AT + 60)))
    upgraded.state.key_store = _NoAgentKey()
    response = TestClient(upgraded).post(EXCHANGE, headers={"Authorization": f"Bearer {OLD_TOKEN}"})
    assert response.status_code == 401
    assert "Old agent token" not in response.text


# -- A trusted cloud's token, saved before the gateway's minting was removed -------


def _trusting_fixture_cloud(upgraded: FastAPI, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> FastAPI:
    keyset = tmp_path / "fixture-cloud.json"
    keyset.write_text(json.dumps({"keys": [FIXTURE["cloudKey"]]}), encoding="utf-8")
    monkeypatch.setenv("AUTH_ASSERTION_KEYSET_FILE", str(keyset))
    monkeypatch.setenv("AUTH_ASSERTION_ISSUER", FIXTURE["cloudIssuer"])
    reset_settings()
    app = _app(tmp_path)
    app.state.key_store = upgraded.state.key_store
    return app


def test_the_saved_cloud_token_still_opens_a_session_with_no_account(
    upgraded: FastAPI, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = _trusting_fixture_cloud(upgraded, tmp_path, monkeypatch)
    set_clock(TestClock(float(SIGNED_AT + 60)))
    agent = _agent(app, FIXTURE_CLOUD_TOKEN)
    # ada@example.com has no account on this gateway: a cloud's token needs none.
    assert "ada@example.com" not in json.loads((tmp_path / "users.json").read_text(encoding="utf-8"))
    assert agent.post("/api/v1/write").json() == {
        "actor": "ada@example.com via fixture-cloud",
        "auth_source": "cloud-assert-agent",
    }


def test_a_clouds_agent_key_is_refused(gateway: FastAPI, env: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    cloud = Cloud()
    keyset = env / "cloud.json"
    keyset.write_text(json.dumps(cloud.keyset()), encoding="utf-8")
    monkeypatch.setenv("AUTH_ASSERTION_KEYSET_FILE", str(keyset))
    monkeypatch.setenv("AUTH_ASSERTION_ISSUER", "a-cloud")
    reset_settings()
    app = _app(env)
    # Only the gateway's own agent key signs an agent key; a trusted cloud's never does.
    assert _exchange_status(app, cloud.token(kind="agent-key", sub="olive")) == 401
    assert _exchange_status(app, cloud.token(kind="agent-key", sub="olive", iss=GATEWAY_ISSUER)) == 401


# -- Refusals -----------------------------------------------------------------------


def test_no_bearer_token_is_refused(gateway: FastAPI) -> None:
    assert TestClient(gateway).post(EXCHANGE).status_code == 401
    assert TestClient(gateway).post(EXCHANGE, headers={"Authorization": "Basic abc"}).status_code == 401


def _trusting(env: Path, monkeypatch: pytest.MonkeyPatch, cloud: Cloud) -> FastAPI:
    keyset = env / "cloud.json"
    keyset.write_text(json.dumps(cloud.keyset()), encoding="utf-8")
    monkeypatch.setenv("AUTH_ASSERTION_KEYSET_FILE", str(keyset))
    monkeypatch.setenv("AUTH_ASSERTION_ISSUER", "a-cloud")
    reset_settings()
    return _app(env)


def test_a_token_for_another_gateway_is_refused(env: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    cloud = Cloud()
    assert _exchange_status(_trusting(env, monkeypatch, cloud), cloud.token(aud="another-gateway")) == 401


def test_an_expired_token_is_refused(env: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    cloud = Cloud()
    an_hour_ago = int(datetime.now(UTC).timestamp()) - 3600
    stale = cloud.token(iat=an_hour_ago - 600, exp=an_hour_ago)
    assert _exchange_status(_trusting(env, monkeypatch, cloud), stale) == 401


def test_a_web_session_token_is_not_an_agent_token(
    gateway: FastAPI, env: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cloud = Cloud()
    keyset = env / "cloud.json"
    keyset.write_text(json.dumps(cloud.keyset()), encoding="utf-8")
    monkeypatch.setenv("AUTH_ASSERTION_KEYSET_FILE", str(keyset))
    monkeypatch.setenv("AUTH_ASSERTION_ISSUER", "a-cloud")
    reset_settings()
    app = _app(env)
    assert _exchange_status(app, cloud.token(purpose=None)) == 401
    assert _exchange_status(app, cloud.token(purpose="gateway-shell")) == 401
    assert _exchange_status(app, cloud.token(kind="human")) == 401
    assert _exchange_status(app, cloud.token(role="owner")) == 401


def test_an_agent_token_cannot_open_a_web_session(env: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    cloud = Cloud()
    app = _trusting(env, monkeypatch, cloud)
    assert TestClient(app).post("/api/v1/auth/assert", json={"assertion": cloud.token()}).status_code == 401


# -- Outside issuers ----------------------------------------------------------------


def test_the_open_default_trusts_no_cloud(gateway: FastAPI) -> None:
    assert _exchange_status(gateway, Cloud().token()) == 401


def test_a_trusted_clouds_agent_token_opens_a_viewer_session_until_revoked(
    env: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cloud = Cloud()
    keyset = env / "cloud.json"
    keyset.write_text(json.dumps(cloud.keyset()), encoding="utf-8")
    monkeypatch.setenv("AUTH_ASSERTION_KEYSET_FILE", str(keyset))
    monkeypatch.setenv("AUTH_ASSERTION_ISSUER", "a-cloud")
    reset_settings()
    app = _app(env)

    agent = _agent(app, cloud.token())
    assert agent.get("/api/v1/whoami").json() == {
        "actor": "someone@example.com:assistant",
        "auth_source": "cloud-assert-agent",
    }
    assert agent.post("/api/v1/write").status_code == 403

    # A cloud's token claiming the gateway's own issuer is refused: each key signs for one issuer.
    assert _exchange_status(app, cloud.token(iss=GATEWAY_ISSUER, jti="cloud-jti-2")) == 401

    owner = _signed_in(app, "olive", "owner-pw")
    revoked = owner.post(f"{TOKENS}/revoke-key", json={"kid": CLOUD_KID}).json()["data"]
    assert revoked == {"kid": CLOUD_KID, "endedJtis": [], "sessionsEnded": 1, "newKid": None}
    assert agent.get("/api/v1/whoami").status_code == 401
    assert _exchange_status(app, cloud.token(jti="cloud-jti-3")) == 401


def test_a_cloud_acting_for_a_person_is_named_on_every_audit_line(
    env: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """A cloud that reaches the gateway for a person says so in ``act``; the audit reads person via cloud."""
    cloud = Cloud()
    keyset = env / "cloud.json"
    keyset.write_text(json.dumps(cloud.keyset()), encoding="utf-8")
    monkeypatch.setenv("AUTH_ASSERTION_KEYSET_FILE", str(keyset))
    monkeypatch.setenv("AUTH_ASSERTION_ISSUER", "a-cloud")
    reset_settings()
    app = _app(env)
    caplog.set_level(logging.INFO)

    agent = _agent(app, cloud.token(sub="ada@example.com", role="operator", act={"sub": "a-cloud"}))
    assert agent.post("/api/v1/write").json() == {
        "actor": "ada@example.com via a-cloud",
        "auth_source": "cloud-assert-agent",
    }
    assert "subject=ada@example.com act=a-cloud" in caplog.text
    assert _exchange_status(app, cloud.token(jti="cloud-jti-2", act={"sub": "a\nforged"})) == 401
