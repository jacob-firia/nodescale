# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Where the Wi-SUN card runs, and what its services read.

It runs where wsbrd.conf configures the mesh: a gateway without radio files
whose mesh's adapter reads the running Wi-SUN name and size (wsbrd), or a mock
Wi-SUN mesh with dev endpoints, where a fake radio plays wsbrd.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import TYPE_CHECKING, Any
from unittest.mock import MagicMock

import pytest

from src.core.gateway.use_cases.services.wsbrd_gate import WsbrdGate
from src.infrastructure.providers.gateway.wisun_card import build_wisun_card
from src.infrastructure.rcp.fake_wsbrd_radio import FakeWsbrdRadio
from src.mesh.border_router.mock import MockBorderRouterAdapter
from src.mesh.border_router.radios import Mesh
from src.mesh.border_router.wsbrd import WsbrdBorderRouterAdapter

if TYPE_CHECKING:
    from pathlib import Path

pytestmark = pytest.mark.unit


def _settings(tmp_path: Path, *, radio_dir: str = "", dev: bool = False) -> Any:
    folders = {name: tmp_path / name for name in ("config", "storage", "backup")}
    for folder in folders.values():
        folder.mkdir()
    return SimpleNamespace(
        RADIO_DIR=radio_dir,
        DEV_ENABLE_DEV_ENDPOINTS=dev,
        WSBRD_CONFIG_DIR=str(folders["config"]),
        WSBRD_STORAGE_DIR=str(folders["storage"]),
        WSBRD_BACKUP_DIR=str(folders["backup"]),
    )


def _build(settings: Any, *meshes: Mesh) -> Any:
    return build_wisun_card(
        settings=settings,
        meshes=meshes,
        gate=WsbrdGate(),
        mesh_service=MagicMock(),
        store=None,
        node_registry=None,
        error_store=MagicMock(),
    )


def test_a_wsbrd_mesh_runs_the_card_on_its_adapters_running_values(tmp_path: Path) -> None:
    adapter = WsbrdBorderRouterAdapter()
    card = _build(_settings(tmp_path), Mesh("subghz", adapter))
    assert card is not None
    assert card.sources.read_running == adapter.running_values
    assert card.fake_radio is None


def test_with_radio_files_the_radio_file_owns_the_name_and_there_is_no_card(tmp_path: Path) -> None:
    assert _build(_settings(tmp_path, radio_dir="/radios"), Mesh("subghz", WsbrdBorderRouterAdapter())) is None


def test_a_mock_wisun_mesh_runs_the_card_on_a_fake_radio_with_dev_endpoints(tmp_path: Path) -> None:
    card = _build(_settings(tmp_path, dev=True), Mesh("subghz", MockBorderRouterAdapter()))
    assert card is not None
    assert isinstance(card.fake_radio, FakeWsbrdRadio)
    assert card.sources.radio is card.fake_radio


@pytest.mark.parametrize("dev", [False, True])
def test_a_thread_mesh_has_no_card(tmp_path: Path, dev: bool) -> None:
    assert _build(_settings(tmp_path, dev=dev), Mesh("2p4ghz", MockBorderRouterAdapter(technology="thread"))) is None


def test_a_mock_wisun_mesh_without_dev_endpoints_has_no_card(tmp_path: Path) -> None:
    assert _build(_settings(tmp_path), Mesh("subghz", MockBorderRouterAdapter())) is None
