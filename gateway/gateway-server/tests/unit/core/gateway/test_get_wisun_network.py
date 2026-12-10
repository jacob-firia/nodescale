# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for the Wi-SUN network query.

The query reads the four facts and hands them to the pure rule; these tests
pin that it reads each one fresh and passes each through unchanged.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

import pytest

from src.core.gateway.ports import RadioInspection, WsbrdConfigRead
from src.core.gateway.use_cases.queries.get_wisun_network import WisunNetworkSources, get_wisun_network

pytestmark = pytest.mark.unit


@dataclass
class _Files:
    config: WsbrdConfigRead = field(
        default_factory=lambda: WsbrdConfigRead(status="ok", text="network_name = Lab-Net-3\nsize = LARGE\n")
    )
    br_info: Optional[str] = "network_name = Lab\\x2dNet\\x2d3\n"
    reads: int = 0

    def read_config(self) -> WsbrdConfigRead:
        self.reads += 1
        return self.config

    def read_br_info(self) -> Optional[str]:
        return self.br_info


@dataclass
class _Radio:
    inspection: Optional[RadioInspection] = field(
        default_factory=lambda: RadioInspection(
            status="running", restarting=False, restart_count=0, started_at=None, exit_code=0
        )
    )

    async def inspect(self) -> Optional[RadioInspection]:
        return self.inspection


@dataclass(frozen=True)
class _Running:
    network_name: Optional[str] = "Lab-Net-3"
    size: Optional[str] = "MEDIUM"


def _sources(files: _Files, radio: _Radio, running: Optional[_Running]) -> WisunNetworkSources:
    async def read_running() -> Optional[_Running]:
        return running

    return WisunNetworkSources(files=files, radio=radio, read_running=read_running)


@pytest.mark.asyncio
async def test_combines_the_four_facts() -> None:
    view = await get_wisun_network(
        _sources(_Files(), _Radio(), _Running()), can_edit=True, offered_actions=frozenset({"restart_radio"})
    )
    assert view.radio == "running"
    assert view.notice.verdict == "restart_needed_size"
    assert [a.id for a in view.notice.actions] == ["restart_radio"]
    assert view.name.stored == "Lab-Net-3"
    assert view.can_edit is True


@pytest.mark.asyncio
async def test_reads_the_file_fresh_each_time() -> None:
    files = _Files()
    sources = _sources(files, _Radio(), _Running())
    first = await get_wisun_network(sources, can_edit=False, offered_actions=frozenset())
    files.config = WsbrdConfigRead(status="ok", text="network_name = Lab-Net-3\nsize = MEDIUM\n")
    second = await get_wisun_network(sources, can_edit=False, offered_actions=frozenset())
    assert files.reads == 2
    assert first.notice.verdict == "restart_needed_size"
    assert second.notice.verdict == "none"


@pytest.mark.asyncio
async def test_no_dbus_and_no_docker_is_unknown() -> None:
    view = await get_wisun_network(
        _sources(_Files(), _Radio(inspection=None), None), can_edit=False, offered_actions=frozenset()
    )
    assert view.radio == "unknown"
    assert view.notice.verdict == "radio_state_unknown"


@pytest.mark.asyncio
async def test_a_missing_mount_is_not_available() -> None:
    files = _Files(config=WsbrdConfigRead(status="not_mounted"), br_info=None)
    view = await get_wisun_network(_sources(files, _Radio(), _Running()), can_edit=True, offered_actions=frozenset())
    assert view.available is False
    assert view.unavailable_reason == "config_not_mounted"


@pytest.mark.asyncio
async def test_a_running_rename_takes_the_buttons_away() -> None:
    # A rename holds the radio until it is switched or cancelled, so every
    # button would be refused as busy.
    view = await get_wisun_network(
        _sources(_Files(), _Radio(), _Running()),
        can_edit=True,
        offered_actions=frozenset({"restart_radio"}),
        rename_active=True,
    )
    assert view.notice.verdict == "restart_needed_size"
    assert view.notice.actions == []
