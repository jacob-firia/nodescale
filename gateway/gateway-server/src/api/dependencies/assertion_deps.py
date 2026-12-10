# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Dependencies for the cloud-signed assertion lane.

Deliberately a module of its own rather than more functions in ``auth_deps``.
Several routers import ``src.api.dependencies.auth_deps`` *directly*, so anything
placed there is pulled into every one of them — and these factories touch
``infrastructure.persistence`` and ``infrastructure.providers``, which the
``api_no_infra_bypass`` import contract forbids routers from reaching. Reached
only through the ``src.api.dependencies`` package (the same route as
``overlay_deps``), the wiring stays where the contract
expects it.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import Depends, Request

from src.core.auth.agent_tokens import AGENT_KEY_PURPOSE, GATEWAY_ISSUER
from src.core.auth.ports import AgentTokenRegistryPort, AssertionReplayPort  # noqa: TC001
from src.infrastructure.config import get_settings
from src.infrastructure.database.session import get_db


def get_trust_keyset(request: Request) -> dict[str, Any]:
    """Assertion trust anchors, loaded once and cached on app state.

    Parsing Ed25519 keys per request would be wasted work, but the stronger
    reason to cache is predictability: the set of keys a gateway trusts should
    not change under it because someone dropped a file on the host mid-request.
    A restart is the deliberate moment it can change, and startup logs which keys
    loaded and from where.
    """
    settings = get_settings()
    if not settings.AUTH_ASSERTION_ENABLED:
        return {}
    cached = getattr(request.app.state, "assertion_trust_keys", None)
    if cached is None:
        from src.infrastructure.auth.trust_keyset import load_trust_keyset

        cached = load_trust_keyset(
            image_keyset=settings.AUTH_ASSERTION_IMAGE_KEYSET_FILE or None,
            override=settings.AUTH_ASSERTION_KEYSET_FILE or None,
            issuer=settings.AUTH_ASSERTION_ISSUER or None,
        )
        request.app.state.assertion_trust_keys = cached
    return dict(cached)


def get_assertion_replay_store(db: Any = Depends(get_db)) -> AssertionReplayPort:
    """The redeemed-assertion store, bound to this request's DB session."""
    from src.infrastructure.auth.assertion_replay_store import AssertionReplayStore

    return AssertionReplayStore(db)


def get_gateway_serial_id(settings: Any = Depends(get_settings)) -> str:
    """This gateway's own serial — the audience an assertion must be bound to.

    Derived locally from ``/etc/machine-id`` (or ``DEV_GATEWAY_SITE_NAME``),
    never from the cloud: a gateway cut off from the tunnel still has to know who
    it is, which is the entire premise of the offline lane.
    """
    from src.infrastructure.providers.gateway.hardware_id import get_gateway_serial

    return get_gateway_serial(dev_override=settings.DEV_GATEWAY_SITE_NAME or None)


def keys_folder() -> Path:
    """Where the gateway's own keys and revocations live: AUTH_KEYS_DIR, or ``keys/`` beside the users file."""
    settings = get_settings()
    if settings.AUTH_KEYS_DIR:
        return Path(settings.AUTH_KEYS_DIR)
    return Path(settings.AUTH_USERS_FILE).resolve().parent / "keys"


def get_key_store(request: Request) -> Any:
    """The gateway's own signing keys, one store per app."""
    store = getattr(request.app.state, "key_store", None)
    if store is None:
        from src.core.firmware.site_key import KEY_ALGORITHMS
        from src.infrastructure.auth.key_store import KeyStore

        store = KeyStore(keys_folder(), GATEWAY_ISSUER, algorithms=KEY_ALGORITHMS)
        request.app.state.key_store = store
    return store


def get_agent_token_registry(request: Request) -> AgentTokenRegistryPort:
    """The agent token and signing key revocations, one registry per app."""
    registry = getattr(request.app.state, "agent_token_registry", None)
    if registry is None:
        from src.infrastructure.auth.agent_token_registry import AgentTokenRegistry

        registry = AgentTokenRegistry(keys_folder() / "agent_tokens.json")
        request.app.state.agent_token_registry = registry
    return registry


def get_agent_trust_keys(
    outside: dict[str, Any] = Depends(get_trust_keyset),
    store: Any = Depends(get_key_store),
) -> dict[str, Any]:
    """The keys an agent credential may be signed with: a trusted cloud's, and the gateway's own agent key once made."""
    own = store.existing_key(AGENT_KEY_PURPOSE)
    return {**outside, own.kid: own.anchor} if own is not None else outside
