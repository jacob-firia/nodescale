# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""An app bundle the owner uploads is stored as sent and also signed by the gateway's site key.

Boots the reference application on the E2E harness and uploads a bundle through
the API. The signed form (``.sfpk``) beside it must verify against the site key
in the gateway's own key store, which is made on that first upload and readable
by the gateway alone.
"""

from __future__ import annotations

import stat
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

from src.api.dependencies.assertion_deps import keys_folder
from src.core import signing
from src.core.firmware.rules.bundle_rules import parse_bundle
from src.core.firmware.site_key import SITE_KEY_PURPOSE
from src.infrastructure.config import get_settings
from src.simulation.mock.scenarios.factory import NodeFactory
from tests.e2e._harness import E2EHarness
from tests.fixtures.app_schemas import climate_bundle

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]


@pytest.fixture
async def demo_harness() -> AsyncIterator[E2EHarness]:
    import src.composition.demo

    NodeFactory.compose(packs=[])
    try:
        harness = E2EHarness(use_test_clock=True, scenario="demo_default", app_factory=src.composition.demo.create_app)
        await harness.start()
        try:
            yield harness
        finally:
            await harness.shutdown()
    finally:
        NodeFactory.reset_templates()


async def test_an_upload_is_signed_by_the_site_key(demo_harness: E2EHarness) -> None:
    harness = demo_harness
    key_file = keys_folder() / f"{SITE_KEY_PURPOSE}.key"
    assert not key_file.exists()

    blob = climate_bundle()
    resp = await harness.client.post(
        "/api/v1/firmware/upload", files={"file": ("climate-0.1.0.fpk", blob, "application/octet-stream")}
    )
    assert resp.status_code in (200, 201), resp.text

    library = Path(get_settings().FIRMWARE_TFTP_ROOT)
    assert (library / "climate-0.1.0.fpk").read_bytes() == blob
    signed = parse_bundle((library / "climate-0.1.0.sfpk").read_bytes())
    point = harness.app.state.key_store.signing_key(SITE_KEY_PURPOSE).public_bytes()[1:]
    assert signing.verify_digest(point, bytes.fromhex(signed.sha256), signed.signature)
    assert stat.S_IMODE(key_file.stat().st_mode) == 0o600
