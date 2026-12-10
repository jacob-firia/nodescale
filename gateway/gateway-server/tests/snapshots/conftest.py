# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Shared fixtures for tests/snapshots/.

The OpenAPI spec snapshot and response-shape snapshots boot a minimal
gateway with mocked CoAP/UDP. They reuse the same env overrides as the
E2E harness so spec drift mirrors what production callers see.
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING
from unittest.mock import patch

import pytest
from asgi_lifespan import LifespanManager
from httpx import ASGITransport, AsyncClient

from src.infrastructure.config.settings import reset_settings
from src.infrastructure.database.session import reset_database
from src.simulation.mock.mesh_bus import InMemoryMeshBus, MockCoAPRPC, MockUDP6RPC
from tests.snapshots._helpers import ENV_OVERRIDES, PRODUCT_APPS

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

    from fastapi import FastAPI


@pytest.fixture
async def snapshot_client(request: pytest.FixtureRequest) -> AsyncIterator[AsyncClient]:
    """Boot a product's FastAPI app with mock mesh and yield an AsyncClient.

    Mirrors the e2e harness env overrides but does NOT advertise/poll any
    mock nodes — the response shapes captured here represent an empty fleet.

    The product is selected by a ``product`` parametrize value on the test
    (``PRODUCT_APPS`` picks the composition-root builder); a test that doesn't
    parametrize it boots the reference application (``demo``).
    """
    product = request.getfixturevalue("product") if "product" in request.fixturenames else "demo"
    build_app = PRODUCT_APPS[product]

    import os as _os

    original_env: dict[str, str | None] = {}
    for k, v in ENV_OVERRIDES.items():
        original_env[k] = _os.environ.get(k)
        _os.environ[k] = v
    reset_settings()
    # The engine and sessionmaker are module-level singletons built on first
    # use, so overriding DB_URL is not enough on its own: any earlier test that
    # opened a session (directly, or through a get_db dependency on a bare
    # FastAPI app) has already pinned them to the developer's on-disk gateway
    # database, and create_app would quietly reuse it. That is not a subtle
    # difference — the snapshot below asserts an *empty* fleet, so a dev
    # database's nodes turn this into a failure whose message points at
    # response-shape drift rather than at the leak.
    reset_database()
    InMemoryMeshBus.reset()

    # Ensure uploads/ directory exists (StaticFiles mount fails without it).
    # src/app.py mounts uploads/ via StaticFiles at create_app() time; the path
    # is resolved relative to the test runner's working directory (CWD must be
    # gateway-server/ when running pytest).
    Path("uploads").mkdir(parents=True, exist_ok=True)

    try:
        # Build inside the env-overridden + patched block so the composition
        # root (which imports src.app lazily) sees the patched settings on
        # first import.
        with (
            patch("src.mesh.transport_factory._coap_override", MockCoAPRPC),
            patch("src.mesh.transport_factory._udp6_override", MockUDP6RPC),
        ):
            app: FastAPI = build_app()

            async with LifespanManager(app) as manager:
                transport = ASGITransport(app=manager.app)
                async with AsyncClient(transport=transport, base_url="http://test") as client:
                    yield client
    finally:
        for key, orig in original_env.items():
            if orig is None:
                _os.environ.pop(key, None)
            else:
                _os.environ[key] = orig
        reset_settings()
        InMemoryMeshBus.reset()
