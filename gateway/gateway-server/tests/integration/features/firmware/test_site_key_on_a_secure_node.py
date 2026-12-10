# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""A secure node runs what the owner uploads, and refuses a bundle the gateway did not sign.

Boots the reference application on the E2E harness with the learned-app
scenario, whose tst_node-1 runs the climate application once its bundle is in
the gateway's firmware library. The node is made a secure build and given the
site key the owner reads from ``GET /api/v1/firmware/site-key``, as the owner
would type it at the node's USB console. An upload through the API then
reaches it signed, and the node runs the bundle: its learned set decodes, so
the gateway knows the signed form the node installed. A bundle copied into
the library by hand has no signed form, and the node refuses it as unsigned.
"""

from __future__ import annotations

import stat
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

from src.api.dependencies.assertion_deps import keys_folder
from src.core.firmware.site_key import SITE_KEY_PURPOSE
from src.infrastructure.config import get_settings
from src.simulation.mock.core import secure_node
from src.simulation.mock.scenarios.factory import NodeFactory
from tests.e2e._harness import E2EHarness
from tests.fixtures.app_schemas import climate_bundle

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]

NODE = "tst_node-1"  # learned_app's node running climate 0.1.0


@pytest.fixture
async def learned_harness() -> AsyncIterator[E2EHarness]:
    import src.composition.demo

    NodeFactory.compose(packs=[])
    try:
        harness = E2EHarness(use_test_clock=True, scenario="learned_app", app_factory=src.composition.demo.create_app)
        await harness.start()
        try:
            yield harness
        finally:
            await harness.shutdown()
    finally:
        NodeFactory.reset_templates()


async def _secure_node_with_the_site_key(harness: E2EHarness) -> str:
    resp = await harness.client.get("/api/v1/firmware/site-key")
    assert resp.status_code == 200, resp.text
    body = resp.json()["data"]
    assert body["joinLine"] == f"site key {body['point']}"
    assert set(body) == {"point", "fingerprint", "joinLine"}  # the public half only
    assert stat.S_IMODE((keys_folder() / f"{SITE_KEY_PURPOSE}.key").stat().st_mode) == 0o600
    node = harness.nodes[NODE]  # the mock node itself, not its control handle
    secure_node.make_secure(node)
    secure_node.give_site_key(node, bytes.fromhex(body["point"]))
    return str(body["point"])


async def _app_and_climate(harness: E2EHarness) -> tuple[dict[str, object], dict[str, object] | None]:
    await harness.advertise()
    await harness.poll()
    await harness.poll()
    resp = await harness.client.get(f"/api/v1/nodes/{harness.node_id_for(NODE)}/advanced/values")
    assert resp.status_code == 200, resp.text
    values = resp.json()["data"]["values"]
    return values["app"], values.get("climate")


async def test_an_uploaded_app_runs_on_a_secure_node(learned_harness: E2EHarness) -> None:
    harness = learned_harness
    await _secure_node_with_the_site_key(harness)
    upload = await harness.client.post(
        "/api/v1/firmware/upload",
        files={"file": ("climate-0.1.0.fpk", climate_bundle(), "application/octet-stream")},
    )
    assert upload.status_code in (200, 201), upload.text

    app, climate = await _app_and_climate(harness)
    assert app["cur"]["reported"] == "climate@0.1.0"
    assert app["err"]["reported"] in (None, 0)
    assert climate is not None  # the learned set decodes: the gateway knows the signed form's hash
    assert climate["temp_high"]["reported"] is not None


async def test_a_bundle_the_gateway_did_not_sign_is_refused(learned_harness: E2EHarness) -> None:
    harness = learned_harness
    await _secure_node_with_the_site_key(harness)
    library = Path(get_settings().FIRMWARE_TFTP_ROOT)
    library.mkdir(parents=True, exist_ok=True)
    (library / "climate-0.1.0.fpk").write_bytes(climate_bundle())  # copied in, never uploaded

    app, climate = await _app_and_climate(harness)
    assert app["err"]["reported"] == secure_node.APP_ERR_UNSIGNED
    assert app["cur"]["reported"] in (None, "")
    assert climate is None


async def test_a_site_key_whose_private_half_is_public_is_never_shared(learned_harness: E2EHarness) -> None:
    """A gateway whose key store holds the bundle vectors' key, derived from repository text, refuses it."""
    import hashlib

    from cryptography.hazmat.primitives.asymmetric import ec

    from src.core import signing

    folder = keys_folder()
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    key_file = folder / f"{SITE_KEY_PURPOSE}.key"
    scalar = int.from_bytes(hashlib.sha256(b"nodescale bundle vectors: site key").digest(), "big")
    key_file.write_bytes(signing.private_key_pem(ec.derive_private_key(scalar, ec.SECP256R1())))
    key_file.chmod(0o600)

    resp = await learned_harness.client.get("/api/v1/firmware/site-key")
    assert resp.status_code == 409, resp.text
    assert "private half is public" in resp.json()["detail"]
