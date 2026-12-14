# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""``/api/v1/system/version`` tells a client what the gateway can do before it calls anything else."""

from __future__ import annotations

import re
import tomllib
from importlib import metadata
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

from src.api.routers.system_routes import FRAMEWORK_DISTRIBUTION
from src.composition.contract import PACK_API_VERSION
from src.infrastructure.config import products
from src.simulation.mock.scenarios.factory import NodeFactory
from tests.e2e._harness import E2EHarness

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]

FRAMEWORK = Path(__file__).resolve().parents[6]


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


async def test_the_version_probe_names_the_core_the_contract_and_the_packs(demo_harness: E2EHarness) -> None:
    resp = await demo_harness.client.get("/api/v1/system/version")
    assert resp.status_code == 200, resp.text
    data = resp.json()["data"]
    assert data["coreVersion"] == metadata.version(FRAMEWORK_DISTRIBUTION)
    assert data["packContract"] == PACK_API_VERSION
    assert [p["id"] for p in data["packs"]] == ["demo", "zigbee"]
    assert all(p["version"] == data["version"] for p in data["packs"])


def test_the_core_version_is_the_frameworks_one_version() -> None:
    assert metadata.version(FRAMEWORK_DISTRIBUTION) == (FRAMEWORK / "VERSION").read_text(encoding="utf-8").strip()


def test_the_core_version_is_read_from_the_nodescale_gateway_distribution() -> None:
    pyproject = tomllib.loads(
        (FRAMEWORK / "gateway" / "gateway-server" / "pyproject.toml").read_text(encoding="utf-8")
    )
    assert FRAMEWORK_DISTRIBUTION == products.FRAMEWORK_DISTRIBUTION == pyproject["project"]["name"]
    assert metadata.distribution(FRAMEWORK_DISTRIBUTION).name == "nodescale-gateway"


def test_the_pack_contract_is_the_one_the_sdk_checks_manifests_against() -> None:
    sdk = (FRAMEWORK / "firmware" / "python" / "sdk" / "src" / "nodescale_sdk" / "pack.py").read_text(encoding="utf-8")
    match = re.search(r'^API_VERSION = "([^"]+)"$', sdk, re.MULTILINE)
    assert match is not None
    assert match.group(1) == PACK_API_VERSION
