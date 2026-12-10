# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for the wsbrd container reader.

The one rule that matters: read ``State.Status`` first. Docker keeps
``State.Running`` true while a container is restarting, so a reader that checks
``Running`` first reports a crash-looping wsbrd as healthy.
"""

from __future__ import annotations

from typing import Any

import httpx
import pytest
import respx

from src.core.gateway.exceptions import RadioControlError
from src.core.gateway.ports import RadioInspection, WsbrdRadioControlPort, WsbrdRadioPort
from src.infrastructure.rcp.docker_wsbrd_radio import DockerWsbrdRadio
from tests.unit.infrastructure.rcp.fake_docker_proxy import FakeContainer, FakeDockerProxy

pytestmark = pytest.mark.unit

PROXY = "http://127.0.0.1:2375"
INSPECT = f"{PROXY}/containers/wsbrd/json"


def _inspect_body(status: str, *, running: bool, restarting: bool = False, restart_count: int = 0) -> dict[str, Any]:
    """The parts of Docker's GET /containers/{id}/json the reader uses."""
    return {
        "Id": "0123456789ab",
        "Name": "/wsbrd",
        "RestartCount": restart_count,
        "State": {
            "Status": status,
            "Running": running,
            "Paused": False,
            "Restarting": restarting,
            "Dead": False,
            "ExitCode": 1 if status in {"exited", "restarting"} else 0,
            "StartedAt": "2026-10-07T09:00:00.123456789Z",
            "FinishedAt": "0001-01-01T00:00:00Z",
        },
    }


@pytest.fixture
def radio() -> DockerWsbrdRadio:
    return DockerWsbrdRadio(proxy_url=PROXY)


def test_satisfies_the_radio_port(radio: DockerWsbrdRadio) -> None:
    assert isinstance(radio, WsbrdRadioPort)
    assert isinstance(radio, WsbrdRadioControlPort)


@respx.mock
@pytest.mark.asyncio
async def test_a_running_container(radio: DockerWsbrdRadio) -> None:
    respx.get(INSPECT).mock(return_value=httpx.Response(200, json=_inspect_body("running", running=True)))
    assert await radio.inspect() == RadioInspection(
        status="running",
        restarting=False,
        restart_count=0,
        started_at="2026-10-07T09:00:00.123456789Z",
        exit_code=0,
    )


@respx.mock
@pytest.mark.asyncio
async def test_restarting_is_read_from_status_even_while_running_is_true(radio: DockerWsbrdRadio) -> None:
    respx.get(INSPECT).mock(
        return_value=httpx.Response(
            200, json=_inspect_body("restarting", running=True, restarting=True, restart_count=7)
        )
    )
    inspection = await radio.inspect()
    assert inspection is not None
    assert inspection.status == "restarting"
    assert inspection.restarting is True
    assert inspection.restart_count == 7


@respx.mock
@pytest.mark.asyncio
@pytest.mark.parametrize("status", ["exited", "created", "dead", "paused"])
async def test_stopped_states_pass_through(radio: DockerWsbrdRadio, status: str) -> None:
    respx.get(INSPECT).mock(return_value=httpx.Response(200, json=_inspect_body(status, running=False)))
    inspection = await radio.inspect()
    assert inspection is not None
    assert inspection.status == status


@respx.mock
@pytest.mark.asyncio
async def test_no_such_container_is_none(radio: DockerWsbrdRadio) -> None:
    respx.get(INSPECT).mock(return_value=httpx.Response(404, json={"message": "No such container: wsbrd"}))
    assert await radio.inspect() is None


@respx.mock
@pytest.mark.asyncio
async def test_proxy_unreachable_is_none(radio: DockerWsbrdRadio) -> None:
    respx.get(INSPECT).mock(side_effect=httpx.ConnectError("connection refused"))
    assert await radio.inspect() is None


@respx.mock
@pytest.mark.asyncio
async def test_a_reply_without_a_state_is_none(radio: DockerWsbrdRadio) -> None:
    respx.get(INSPECT).mock(return_value=httpx.Response(200, json={"Id": "0123456789ab"}))
    assert await radio.inspect() is None


@respx.mock
@pytest.mark.asyncio
async def test_a_reply_that_is_not_json_is_none(radio: DockerWsbrdRadio) -> None:
    respx.get(INSPECT).mock(return_value=httpx.Response(200, text="<html>proxy error</html>"))
    assert await radio.inspect() is None


# ── stop, start, restart, against a docker-proxy that answers as Docker does ──


def _control(proxy: FakeDockerProxy) -> DockerWsbrdRadio:
    return DockerWsbrdRadio(proxy_url=proxy.url)


@pytest.mark.asyncio
async def test_stop_stops_a_running_radio() -> None:
    container = FakeContainer(status="running")
    with FakeDockerProxy(container) as proxy:
        await _control(proxy).stop()
    assert container.status == "exited"
    assert container.calls == ["stop"]


@pytest.mark.asyncio
async def test_stopping_a_stopped_radio_is_done_not_failed() -> None:
    """Docker answers 304 Not Modified: it is already stopped."""
    container = FakeContainer(status="exited")
    with FakeDockerProxy(container) as proxy:
        await _control(proxy).stop()
    assert container.status == "exited"


@pytest.mark.asyncio
async def test_start_starts_a_stopped_radio() -> None:
    container = FakeContainer(status="exited")
    with FakeDockerProxy(container) as proxy:
        await _control(proxy).start()
        inspection = await _control(proxy).inspect()
    assert inspection is not None
    assert inspection.status == "running"
    assert inspection.restart_count == 0


@pytest.mark.asyncio
@pytest.mark.parametrize("status", ["running", "restarting"])
async def test_starting_a_running_or_looping_radio_is_done_not_failed(status: str) -> None:
    """Docker answers 304 to both: a restart loop counts as running."""
    container = FakeContainer(status=status)
    with FakeDockerProxy(container) as proxy:
        await _control(proxy).start()
    assert container.status == status
    assert container.starts == 0


@pytest.mark.asyncio
@pytest.mark.parametrize("status", ["running", "restarting", "exited"])
async def test_restart_leaves_the_radio_started_afresh(status: str) -> None:
    container = FakeContainer(status=status, restart_count=4)
    with FakeDockerProxy(container) as proxy:
        await _control(proxy).restart()
        inspection = await _control(proxy).inspect()
    assert container.calls == ["restart"]
    assert inspection is not None
    assert inspection.status == "running"
    assert inspection.restart_count == 0
    assert inspection.started_at == "2026-10-07T09:00:01.000000000Z"


@pytest.mark.asyncio
@pytest.mark.parametrize("action", ["stop", "start", "restart"])
async def test_no_wsbrd_container_is_an_error_naming_it(action: str) -> None:
    with FakeDockerProxy(None) as proxy, pytest.raises(RadioControlError, match="wsbrd"):
        await getattr(_control(proxy), action)()


@pytest.mark.asyncio
async def test_an_unreachable_proxy_is_an_error() -> None:
    with FakeDockerProxy(FakeContainer()) as proxy:
        url = proxy.url
    with pytest.raises(RadioControlError, match="could not reach"):
        await DockerWsbrdRadio(proxy_url=url).restart()


@respx.mock
@pytest.mark.asyncio
async def test_a_docker_failure_is_an_error_carrying_dockers_message(radio: DockerWsbrdRadio) -> None:
    respx.post(f"{PROXY}/containers/wsbrd/start").mock(
        return_value=httpx.Response(500, json={"message": "error gathering device information: /dev/ttyACM0"})
    )
    with pytest.raises(RadioControlError, match="/dev/ttyACM0"):
        await radio.start()
