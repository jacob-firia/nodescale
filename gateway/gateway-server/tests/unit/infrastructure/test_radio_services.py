# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Restarting a radio service, and gateway-server itself, to apply a mesh change."""

from __future__ import annotations

import asyncio
from typing import Any, ClassVar

import pytest

from src.core.gateway.exceptions.gateway_exceptions import RadioServiceRestartError
from src.infrastructure.radio import radio_services
from src.infrastructure.radio.radio_services import DockerRadioServices

pytestmark = pytest.mark.unit


class _Container:
    restarted: ClassVar[list[str]] = []
    result: ClassVar[dict[str, Any]] = {"status": "success"}

    def __init__(self, container_name: str) -> None:
        self.name = container_name

    async def reset_rcp(self) -> dict[str, Any]:
        _Container.restarted.append(self.name)
        return _Container.result


@pytest.fixture
def containers(monkeypatch: pytest.MonkeyPatch) -> type[_Container]:
    _Container.restarted = []
    _Container.result = {"status": "success"}
    monkeypatch.setattr(radio_services, "RCPManagerContainer", _Container)
    return _Container


async def test_each_protocol_restarts_its_own_container(containers: type[_Container]) -> None:
    services = DockerRadioServices({"wisun": "wsbrd", "thread": "openthread"})
    await services.restart("thread")
    await services.restart("wisun")
    assert containers.restarted == ["openthread", "wsbrd"]


async def test_a_container_that_does_not_come_back_is_an_error(containers: type[_Container]) -> None:
    containers.result = {"status": "failed", "error": "Container 'openthread' not found"}
    with pytest.raises(RadioServiceRestartError, match="openthread.*not found"):
        await DockerRadioServices({"thread": "openthread"}).restart("thread")


async def test_the_gateway_restarts_after_the_reply_has_gone(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(radio_services, "GATEWAY_RESTART_DELAY_S", 0.01)
    ended: list[bool] = []
    services = DockerRadioServices({}, terminate=lambda: ended.append(True))
    services.restart_gateway()
    assert ended == [], "not before the reply"
    await asyncio.sleep(0.05)
    assert ended == [True]
