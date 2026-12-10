# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for the Docker RCP manager against a docker-proxy that answers as Docker does.

The reset stops wsbrd and starts it again. Two of Docker's rules matter: stopping
a stopped container answers 304, which is not a failure, so a reset can bring
back a stopped radio; and a container in a restart loop keeps ``State.Running``
true, so the manager reads ``State.Status`` first and a radio that dies on every
start is not reported as reset.

The manager also drives openthread, whose inspect body carries the Thread
network key in its environment, so the docker-socket proxy refuses inspect for
it. The manager reads state from the container list and addresses the
container by name, and never asks for inspect.
"""

from __future__ import annotations

import re
import socket
import threading

import pytest

from src.infrastructure.rcp.docker_rcp import RCPManagerContainer
from tests.unit.infrastructure.rcp.fake_docker_proxy import FakeContainer, FakeDockerProxy

pytestmark = pytest.mark.unit


class _OnePollManager(RCPManagerContainer):
    # One poll is enough to judge the outcome, and keeps the test fast.
    SERVICE_START_TIMEOUT = 1


def _manager(proxy: FakeDockerProxy) -> RCPManagerContainer:
    return _OnePollManager(docker_proxy_url=proxy.url)


@pytest.mark.asyncio
async def test_reset_restarts_a_running_radio() -> None:
    container = FakeContainer(status="running")
    with FakeDockerProxy(container) as proxy:
        result = await _manager(proxy).reset_rcp()

    assert result["status"] == "success"
    assert result["service_status"] == "running"
    assert container.calls == ["stop", "start"]


@pytest.mark.asyncio
async def test_reset_starts_a_stopped_radio() -> None:
    """Docker answers 304 to stopping a stopped container; that is done, not failed."""
    container = FakeContainer(status="exited", exit_code=1)
    with FakeDockerProxy(container) as proxy:
        result = await _manager(proxy).reset_rcp()

    assert result["status"] == "success", result
    assert container.status == "running"


@pytest.mark.asyncio
async def test_reset_reports_a_radio_that_dies_on_every_start() -> None:
    """A restart loop keeps State.Running true; State.Status says restarting."""
    container = FakeContainer(status="running", start_outcome="crash_loop")
    with FakeDockerProxy(container) as proxy:
        result = await _manager(proxy).reset_rcp()

    assert result["status"] == "failed"
    assert result["step"] == "verify"
    assert result["service_status"] == "restarting"


@pytest.mark.asyncio
async def test_reset_with_no_wsbrd_container_fails_at_find() -> None:
    with FakeDockerProxy(None) as proxy:
        result = await _manager(proxy).reset_rcp()

    assert result["status"] == "failed"
    assert result["step"] == "find_container"


@pytest.mark.parametrize(
    ("status", "expected"),
    [
        ("running", "active"),
        ("exited", "inactive"),
        ("created", "inactive"),
        ("dead", "inactive"),
        # Dying on every start is down, whatever State.Running says.
        ("restarting", "inactive"),
    ],
)
def test_get_status_judges_by_state_status(status: str, expected: str) -> None:
    with FakeDockerProxy(FakeContainer(status=status)) as proxy:
        assert _manager(proxy).get_status() == expected


def test_get_status_without_the_container_is_unavailable() -> None:
    with FakeDockerProxy(None) as proxy:
        assert _manager(proxy).get_status() == "unavailable"


class _QuickManager(RCPManagerContainer):
    COMMAND_TIMEOUT = 1


def test_get_status_gives_up_on_a_proxy_that_never_answers() -> None:
    """The status probe runs in a worker thread; a wedged proxy must not hold that thread for good."""
    with socket.socket() as silent:
        silent.bind(("127.0.0.1", 0))
        silent.listen()  # the connection completes in the backlog; nothing ever answers
        manager = _QuickManager(docker_proxy_url=f"http://127.0.0.1:{silent.getsockname()[1]}")
        answers: list[str] = []
        probe = threading.Thread(target=lambda: answers.append(manager.get_status()), daemon=True)
        probe.start()
        probe.join(timeout=5)
    assert answers == ["unavailable"]


_INSPECT = re.compile(r"^/containers/[^/?]+/json")


@pytest.mark.asyncio
async def test_reset_addresses_the_container_by_name_and_never_inspects() -> None:
    container = FakeContainer(name="openthread", status="running")
    with FakeDockerProxy(container) as proxy:
        result = await _OnePollManager(docker_proxy_url=proxy.url, container_name="openthread").reset_rcp()
        assert _OnePollManager(docker_proxy_url=proxy.url, container_name="openthread").get_status() == "active"

    assert result["status"] == "success", result
    assert ("POST", "/containers/openthread/stop") in proxy.requests
    assert ("POST", "/containers/openthread/start") in proxy.requests
    assert not [r for r in proxy.requests if _INSPECT.match(r[1])], proxy.requests


@pytest.mark.asyncio
async def test_a_container_whose_name_only_contains_the_name_is_not_found() -> None:
    """Docker's name filter matches part of a name; a "wsbrd-old" is not wsbrd."""
    with FakeDockerProxy(FakeContainer(name="wsbrd-old")) as proxy:
        result = await _manager(proxy).reset_rcp()
        status = _manager(proxy).get_status()

    assert result["step"] == "find_container"
    assert status == "unavailable"
