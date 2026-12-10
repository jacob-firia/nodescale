# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for the stand-in wsbrd used in mock mode.

The fake has to start the way wsbrd does -- refusing a config it cannot read
and storage saved under another name -- or the card would show notices on a
laptop that a gateway never produces.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from src.core.gateway.ports import WsbrdRadioControlPort, WsbrdRadioPort
from src.core.gateway.rules.wsbrd_conf import parse_br_info
from src.infrastructure.providers.gateway.wsbrd_files import WsbrdFileReader
from src.infrastructure.rcp.fake_wsbrd_radio import FakeWsbrdRadio
from src.mesh.border_router.wsbrd_dbus import WisunRunningValues

if TYPE_CHECKING:
    from pathlib import Path

pytestmark = pytest.mark.unit


@pytest.fixture
def folders(tmp_path: Path) -> tuple[Path, Path]:
    config = tmp_path / "config"
    storage = tmp_path / "storage"
    config.mkdir()
    storage.mkdir()
    (config / "wsbrd.conf").write_text("network_name = Lab-Net-3\nsize = MEDIUM\n")
    return config, storage


def _fake(folders: tuple[Path, Path]) -> FakeWsbrdRadio:
    config, storage = folders
    return FakeWsbrdRadio(WsbrdFileReader(config, storage), storage)


def test_satisfies_the_radio_port(folders: tuple[Path, Path]) -> None:
    assert isinstance(_fake(folders), WsbrdRadioPort)
    assert isinstance(_fake(folders), WsbrdRadioControlPort)


@pytest.mark.asyncio
async def test_starts_on_the_config_and_stores_the_name(folders: tuple[Path, Path]) -> None:
    _, storage = folders
    fake = _fake(folders)
    fake.start_from_config()
    inspection = await fake.inspect()
    assert inspection is not None
    assert inspection.status == "running"
    assert await fake.read_running() == WisunRunningValues(network_name="Lab-Net-3", size="MEDIUM")
    assert (storage / "br-info").read_text().splitlines()[-1] == "network_name = Lab\\x2dNet\\x2d3"
    assert parse_br_info((storage / "br-info").read_text()) == "Lab-Net-3"


@pytest.mark.asyncio
async def test_refuses_storage_saved_under_another_name(folders: tuple[Path, Path]) -> None:
    config, _ = folders
    fake = _fake(folders)
    fake.start_from_config()
    (config / "wsbrd.conf").write_text("network_name = Lab-Net-5\nsize = MEDIUM\n")
    fake.start_from_config()
    inspection = await fake.inspect()
    assert inspection is not None
    assert inspection.status == "restarting"
    assert inspection.restart_count == 1
    assert await fake.read_running() is None
    assert fake.stored_name() == "Lab-Net-3"


@pytest.mark.asyncio
async def test_refuses_a_config_it_cannot_read(folders: tuple[Path, Path]) -> None:
    config, _ = folders
    (config / "wsbrd.conf").write_text("network_name = Lab Net 5\n")
    fake = _fake(folders)
    fake.start_from_config()
    inspection = await fake.inspect()
    assert inspection is not None
    assert inspection.status == "restarting"
    assert await fake.read_running() is None


@pytest.mark.asyncio
async def test_set_state_overrides_each_value(folders: tuple[Path, Path]) -> None:
    fake = _fake(folders)
    fake.start_from_config()
    fake.set_state(status="exited")
    assert await fake.read_running() is None
    fake.set_state(status="running", running_size="LARGE", restart_count=4)
    assert await fake.read_running() == WisunRunningValues(network_name="Lab-Net-3", size="LARGE")
    inspection = await fake.inspect()
    assert inspection is not None
    assert inspection.restart_count == 4
    fake.set_state(dbus=False)
    assert await fake.read_running() is None


def test_stored_name_can_be_written_and_removed(folders: tuple[Path, Path]) -> None:
    _, storage = folders
    fake = _fake(folders)
    fake.write_stored_name("Site_1.mesh")
    assert fake.stored_name() == "Site_1.mesh"
    assert "network_name = Site\\x5f1\\x2emesh" in (storage / "br-info").read_text()
    fake.write_stored_name(None)
    assert not (storage / "br-info").exists()
    assert fake.stored_name() is None


def test_snapshot_reports_every_value(folders: tuple[Path, Path]) -> None:
    fake = _fake(folders)
    fake.start_from_config()
    assert fake.snapshot() == {
        "status": "running",
        "dbus": True,
        "running_name": "Lab-Net-3",
        "running_size": "MEDIUM",
        "restart_count": 0,
        "stored_name": "Lab-Net-3",
        "refuse_size": None,
        "refuse_name": None,
    }


# ── stop, start, restart: Docker's verbs, with wsbrd's start rules ──


@pytest.mark.asyncio
async def test_stop_takes_the_radio_down(folders: tuple[Path, Path]) -> None:
    fake = _fake(folders)
    fake.start_from_config()
    await fake.stop()
    inspection = await fake.inspect()
    assert inspection is not None
    assert inspection.status == "exited"
    assert await fake.read_running() is None
    # Stopping a stopped radio is done, as Docker's 304 says.
    await fake.stop()
    assert fake.status == "exited"


@pytest.mark.asyncio
async def test_start_runs_on_the_current_config(folders: tuple[Path, Path]) -> None:
    config, _ = folders
    fake = _fake(folders)
    fake.start_from_config()
    await fake.stop()
    (config / "wsbrd.conf").write_text("network_name = Lab-Net-3\nsize = LARGE\n")
    await fake.start()
    assert await fake.read_running() == WisunRunningValues(network_name="Lab-Net-3", size="LARGE")


@pytest.mark.asyncio
async def test_start_on_a_running_radio_changes_nothing(folders: tuple[Path, Path]) -> None:
    config, _ = folders
    fake = _fake(folders)
    fake.start_from_config()
    started_at = fake.started_at
    (config / "wsbrd.conf").write_text("network_name = Lab-Net-3\nsize = LARGE\n")
    await fake.start()
    assert await fake.read_running() == WisunRunningValues(network_name="Lab-Net-3", size="MEDIUM")
    assert fake.started_at == started_at


@pytest.mark.asyncio
async def test_restart_applies_a_hand_edited_size(folders: tuple[Path, Path]) -> None:
    config, _ = folders
    fake = _fake(folders)
    fake.start_from_config()
    (config / "wsbrd.conf").write_text("network_name = Lab-Net-3\nsize = SMALL\n")
    await fake.restart()
    assert await fake.read_running() == WisunRunningValues(network_name="Lab-Net-3", size="SMALL")


@pytest.mark.asyncio
async def test_restart_refuses_storage_saved_under_another_name(folders: tuple[Path, Path]) -> None:
    """A rename by hand without clearing storage: wsbrd will not start, and loops."""
    config, _ = folders
    fake = _fake(folders)
    fake.start_from_config()
    (config / "wsbrd.conf").write_text("network_name = Lab-Net-5\nsize = MEDIUM\n")
    await fake.restart()
    inspection = await fake.inspect()
    assert inspection is not None
    assert inspection.status == "restarting"
    assert await fake.read_running() is None


@pytest.mark.asyncio
async def test_refuse_size_makes_a_start_on_that_size_loop(folders: tuple[Path, Path]) -> None:
    config, _ = folders
    fake = _fake(folders)
    fake.start_from_config()
    fake.set_state(refuse_size="LARGE")
    (config / "wsbrd.conf").write_text("network_name = Lab-Net-3\nsize = LARGE\n")
    await fake.restart()
    inspection = await fake.inspect()
    assert inspection is not None
    assert inspection.status == "restarting"
    (config / "wsbrd.conf").write_text("network_name = Lab-Net-3\nsize = MEDIUM\n")
    await fake.restart()
    assert await fake.read_running() == WisunRunningValues(network_name="Lab-Net-3", size="MEDIUM")


@pytest.mark.asyncio
async def test_refuse_name_makes_a_start_under_that_name_loop(folders: tuple[Path, Path]) -> None:
    """So the undo of a rename's switch can be tried on a laptop."""
    config, storage = folders
    fake = _fake(folders)
    fake.set_state(refuse_name="Lab-Net-4")
    (config / "wsbrd.conf").write_text("network_name = Lab-Net-4\nsize = MEDIUM\n")
    fake.start_from_config()
    inspection = await fake.inspect()
    assert inspection is not None
    assert inspection.status == "restarting"
    assert inspection.restart_count == 1
    assert not (storage / "br-info").exists(), "wsbrd saves the name only once it is up"
    (config / "wsbrd.conf").write_text("network_name = Lab-Net-3\nsize = MEDIUM\n")
    await fake.restart()
    assert await fake.read_running() == WisunRunningValues(network_name="Lab-Net-3", size="MEDIUM")
