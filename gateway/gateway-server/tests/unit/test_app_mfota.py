# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Multicast FOTA has a sender for every mesh the gateway runs.

A campaign sends on the mesh the operator picks, so each mesh gets a socket that
leaves by its own interface. Only a border router that keeps a transmit
counter (wsbrd) reports a transmit time.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import TYPE_CHECKING, Any
from unittest.mock import AsyncMock, MagicMock

import pytest

import src.core.mfota.composition as composition
import src.mesh.mfota_sender as mfota_sender
from src.app import _holds_site_key, _init_mfota
from src.core.firmware.site_key import KEY_ALGORITHMS, SITE_KEY_PURPOSE
from src.infrastructure.auth.key_store import KeyStore
from src.infrastructure.config.settings import reset_settings
from src.infrastructure.tasks.service_registry import ServiceRegistry
from src.packs.demo.registration import WP2_FIRST_RECEIVER

if TYPE_CHECKING:
    from pathlib import Path

pytestmark = pytest.mark.unit


def _mesh(radio: str, kind: str, technology: str, tx_duration: int | None = None, interface: str | None = None) -> Any:
    """A mesh whose border router reads ``tx_duration`` as its transmit time, or keeps no counter (None)."""
    counter = AsyncMock(return_value=tx_duration) if tx_duration is not None else None
    return SimpleNamespace(
        id=radio,
        technology=technology,
        adapter=SimpleNamespace(kind=kind, tx_counter=counter, interface=interface),
    )


WSBRD = _mesh("subghz", "wsbrd", "wisun", tx_duration=5, interface="tun0")
OPENTHREAD = _mesh("2p4ghz", "openthread", "thread", interface="wpan0")
MOCK_WISUN = _mesh("subghz", "mock", "wisun", tx_duration=0)
MOCK_THREAD = _mesh("2p4ghz", "mock", "thread")


def _init(meshes: list[Any], services: ServiceRegistry) -> Any:
    return _init_mfota(
        store=None,
        mesh_service=MagicMock(),
        node_registry=None,
        firmware_provider=object(),
        rollout_coordinator=MagicMock(),
        session_factory=MagicMock(),
        services=services,
        receiver_roles={"env_sensor": WP2_FIRST_RECEIVER},
        meshes=meshes,
    )


@pytest.fixture
def builds(monkeypatch: pytest.MonkeyPatch) -> MagicMock:
    built = MagicMock()
    monkeypatch.setattr(composition, "build_mfota", MagicMock(return_value=built))
    monkeypatch.setattr(mfota_sender, "MfotaSender", MagicMock())
    return built


def test_without_a_mesh_multicast_fota_is_skipped() -> None:
    services = ServiceRegistry()
    assert _init([], services) is None
    assert "mfota" in services.skipped
    assert "mfota" not in services.started


@pytest.mark.parametrize(
    "meshes",
    [[WSBRD], [MOCK_WISUN], [OPENTHREAD], [MOCK_THREAD], [WSBRD, OPENTHREAD]],
    ids=["wsbrd", "mock", "openthread", "mock-thread", "wsbrd-and-openthread"],
)
def test_any_mesh_starts_multicast_fota(builds: MagicMock, meshes: list[Any]) -> None:
    services = ServiceRegistry()
    assert _init(meshes, services) is builds
    assert "mfota" in services.started


@pytest.mark.usefixtures("builds")
async def test_only_a_mesh_with_a_transmit_counter_reports_a_transmit_time() -> None:
    """OpenThread keeps no TxDuration; a Thread campaign guards on its poll success alone."""
    _init([OPENTHREAD, WSBRD], ServiceRegistry())
    link_health = composition.build_mfota.call_args.kwargs["link_health"]
    assert await link_health.tx_duration("subghz") == 5
    assert await link_health.tx_duration("2p4ghz") is None


@pytest.mark.usefixtures("builds")
def test_each_mesh_sends_by_its_own_interface() -> None:
    """The fragments leave by the campaign mesh's interface, not the kernel's choice."""
    _init([OPENTHREAD, WSBRD], ServiceRegistry())
    interfaces = [c.kwargs["interface"] for c in mfota_sender.MfotaSender.call_args_list]
    assert interfaces == ["wpan0", "tun0"]
    transport = composition.build_mfota.call_args.kwargs["transport"]
    assert [(m.id, m.technology) for m in transport.meshes()] == [("2p4ghz", "thread"), ("subghz", "wisun")]


def test_the_gateway_signs_bundles_once_it_has_made_its_site_key(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The campaign's ``signs_bundles``: no site key, no signing, so a bundle may go out unsigned."""
    keys = tmp_path / "keys"
    monkeypatch.setenv("AUTH_KEYS_DIR", str(keys))
    reset_settings()
    try:
        assert not _holds_site_key()
        KeyStore(keys, "test", algorithms=KEY_ALGORITHMS).signing_key(SITE_KEY_PURPOSE)
        assert _holds_site_key()
        (keys / f"{SITE_KEY_PURPOSE}.key").chmod(0o644)  # a key the gateway will not use still counts
        assert _holds_site_key()
    finally:
        monkeypatch.delenv("AUTH_KEYS_DIR")
        reset_settings()
