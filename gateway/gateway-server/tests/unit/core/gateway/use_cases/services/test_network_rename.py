# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for the network rename's first half: send, summary, cancel, restart.

The mesh is a fake that answers ``wisun name`` as firmware does unless a test
scripts something else for a node; the record is kept in memory, so a second
service built on it is a gateway-server restart.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any, Optional, cast

import pytest

from src.core.devices.exceptions import (
    MeshCommandTimeoutError,
    MeshNodeOfflineError,
    MeshNodeRpcError,
    MeshTransportError,
)
from src.core.gateway.exceptions import NetworkRenameActiveError, WisunPreconditionError, WsbrdBusyError
from src.core.gateway.ports import RadioInspection
from src.core.gateway.use_cases.services.network_rename import (
    ERROR_CODE_RECORD_FAILED,
    NetworkRename,
)
from src.core.gateway.use_cases.services.wsbrd_gate import WsbrdGate
from src.core.shared.clock import TestClock, reset_clock, set_clock

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable, Iterator

    from src.core.gateway.ports import WsbrdConfigWriterPort

pytestmark = pytest.mark.unit

NOW = datetime(2026, 10, 7, 12, 0, tzinfo=UTC).timestamp()


def _set_reply(name: str) -> str:
    return f'Network name set to "{name}" (saved to NVM3, reboot to apply)\r\n'


@pytest.fixture(autouse=True)
def clock() -> Iterator[TestClock]:
    test_clock = TestClock(start=NOW)
    set_clock(test_clock)
    yield test_clock
    reset_clock()


class _Node:
    def __init__(self, mac: str, *, online: bool = True, mesh_id: str = "subghz") -> None:
        self.mac = mac
        self.online = online
        self.last_response_time: Optional[float] = NOW - 600
        self.network_name = "Lab-Net-3"
        self.mesh_id = mesh_id


class _Mesh:
    """Answers `wisun name` as firmware does, or as a test scripts it per node."""

    def __init__(self, nodes: list[_Node]) -> None:
        self.nodes = {n.mac: n for n in nodes}
        self.script: dict[str, list[Any]] = {}
        self.hold: dict[str, asyncio.Event] = {}
        self.calls: list[tuple[str, str]] = []
        self.in_flight = 0
        self.most_in_flight = 0

    def get_discovered_nodes(self) -> list[_Node]:
        return list(self.nodes.values())

    def get_node(self, device_id: str) -> Optional[_Node]:
        return self.nodes.get(device_id)

    async def send_command_in_poll_slot(self, device_id: str, command: str) -> str:
        self.calls.append((device_id, command))
        self.in_flight += 1
        self.most_in_flight = max(self.most_in_flight, self.in_flight)
        try:
            if device_id in self.hold:
                await self.hold[device_id].wait()
            await asyncio.sleep(0)
            node = self.nodes[device_id]
            script = self.script.get(device_id)
            outcome = script.pop(0) if script else "firmware"
            if outcome == "firmware":
                if not node.online:
                    raise MeshNodeOfflineError(device_id)
                node.network_name = command.split()[2]
                return _set_reply(node.network_name)
            if isinstance(outcome, BaseException):
                raise outcome
            return str(outcome)
        finally:
            self.in_flight -= 1

    def names_sent(self, device_id: str) -> list[str]:
        return [cmd.split()[2] for mac, cmd in self.calls if mac == device_id]


@dataclass
class _Running:
    network_name: Optional[str]
    size: Optional[str] = "MEDIUM"


class _Radio:
    def __init__(self) -> None:
        self.status = "running"

    async def inspect(self) -> RadioInspection:
        return RadioInspection(status=self.status, restarting=False, restart_count=0, started_at=None, exit_code=0)


class _Writer:
    def __init__(self) -> None:
        self.blocked: list[str] = []

    def folders_not_writable(self) -> list[str]:
        return self.blocked


class _Records:
    def __init__(self) -> None:
        self.record: Optional[dict[str, Any]] = None
        self.saves: list[dict[str, Any]] = []
        self.fail = False

    def load(self) -> Optional[dict[str, Any]]:
        return self.record

    def save(self, record: dict[str, Any]) -> None:
        from src.core.gateway.exceptions import WsbrdWriteError

        if self.fail:
            raise WsbrdWriteError("Could not write network-rename.json: disk full")
        self.record = record
        self.saves.append(record)


class _Spawner:
    def __init__(self) -> None:
        self.tasks: list[asyncio.Task[Any]] = []

    def spawn(self, coro: Awaitable[Any], *, name: str) -> asyncio.Task[Any]:
        task = asyncio.ensure_future(coro)
        task.set_name(name)
        self.tasks.append(task)
        return task

    async def settle(self) -> None:
        """Wait for every task spawned so far, and any they spawn; raise what one raised."""
        while pending := [t for t in self.tasks if not t.done()]:
            await asyncio.wait(pending, timeout=5)
        for task in self.tasks:
            if not task.cancelled() and task.exception() is not None:
                raise task.exception()  # type: ignore[misc]


async def _until(condition: Callable[[], bool], what: str) -> None:
    """Let the rename run (records are written from a thread) until ``condition`` holds."""
    for _ in range(2000):
        if condition():
            return
        await asyncio.sleep(0.001)
    raise AssertionError(f"timed out waiting until {what}")


def _record_results(rig: _Rig) -> dict[str, str]:
    record = rig.records.record or {"devices": []}
    return {d["id"]: d["status"] for d in record["devices"]}


class _Errors:
    def __init__(self) -> None:
        self.reports: list[dict[str, Any]] = []

    def report(self, **kwargs: Any) -> None:
        self.reports.append(kwargs)


class _Rig:
    def __init__(
        self,
        nodes: list[_Node],
        *,
        records: Optional[_Records] = None,
        mesh_id: Optional[str] = None,
        wp2: frozenset[str] = frozenset(),
    ) -> None:
        self.mesh_id = mesh_id
        self.wp2 = wp2
        self.gate = WsbrdGate()
        self.mesh = _Mesh(nodes)
        self.radio = _Radio()
        self.running: Optional[_Running] = _Running("Lab-Net-3")
        self.writer = _Writer()
        self.records = records or _Records()
        self.spawner = _Spawner()
        self.errors = _Errors()
        self.ended: list[tuple[str, str]] = []
        self.service = self.build()

    def build(self) -> NetworkRename:
        service = NetworkRename(
            gate=self.gate,
            mesh=self.mesh,
            describe=lambda mac: (f"R-{mac}", "env_sensor"),
            radio=self.radio,
            read_running=self._read_running,
            writer=cast("WsbrdConfigWriterPort", self.writer),
            records=self.records,
            spawner=self.spawner,
            error_reporter=self.errors,
            mesh_id=self.mesh_id,
            runs_apps=lambda mac: mac in self.wp2,
        )
        service.add_end_listener(lambda job_id, state: self.ended.append((job_id, state)))
        return service

    async def _read_running(self) -> Optional[_Running]:
        return self.running

    async def start(self, new_name: str = "Lab-Net-4", job_id: str = "job-1") -> None:
        async with self.service.preparing(new_name) as plan:
            assert plan.new_name == new_name
            self.service.launch_job(job_id, new_name, "admin")

    def job(self) -> Any:
        status = self.service.status()
        assert status.job is not None
        return status.job

    def device(self, mac: str) -> Any:
        return next(d for d in self.service.devices() if d.id == mac)


def _nodes(*macs: str) -> list[_Node]:
    return [_Node(mac) for mac in macs]


# ── Sending ──────────────────────────────────────────────────────────────


async def test_every_online_node_confirms_and_the_rename_waits_for_the_switch() -> None:
    rig = _Rig(_nodes("aa", "bb", "cc"))
    await rig.start()
    assert rig.job().state == "pushing"
    await rig.spawner.settle()

    job = rig.job()
    assert job.state == "ready_to_switch"
    assert (job.counts.confirmed, job.counts.missed, job.counts.to_send) == (3, 0, 0)
    assert job.note == "Renaming to Lab-Net-4: waiting for you to switch."
    assert all(n.network_name == "Lab-Net-4" for n in rig.mesh.nodes.values())
    assert rig.mesh.calls == [(mac, "wisun name Lab-Net-4") for mac in ("aa", "bb", "cc")]
    assert rig.gate.holder == "a network rename", "the rename keeps the radio until it is switched or cancelled"
    assert rig.records.record is not None
    assert rig.records.record["state"] == "ready_to_switch"


async def test_offline_nodes_are_not_sent_and_are_listed() -> None:
    nodes = _nodes("aa", "bb")
    nodes[1].online = False
    rig = _Rig(nodes)
    await rig.start()
    await rig.spawner.settle()

    assert rig.mesh.names_sent("bb") == []
    device = rig.device("bb")
    assert (device.result, device.reason, device.sent) == ("offline", "Offline · last heard 10 min ago", False)
    assert rig.job().counts.missed == 1


async def test_a_timeout_is_sent_once_more() -> None:
    rig = _Rig(_nodes("aa"))
    rig.mesh.script["aa"] = [MeshCommandTimeoutError("wisun name Lab-Net-4"), "firmware"]
    await rig.start()
    await rig.spawner.settle()
    assert rig.mesh.names_sent("aa") == ["Lab-Net-4", "Lab-Net-4"]
    assert (rig.device("aa").result, rig.device("aa").sent) == ("confirmed", True)


async def test_two_failed_tries_miss_the_name_but_count_as_sent() -> None:
    rig = _Rig(_nodes("aa"))
    rig.mesh.script["aa"] = [MeshCommandTimeoutError("x"), MeshTransportError("unreachable")]
    await rig.start()
    await rig.spawner.settle()
    device = rig.device("aa")
    assert (device.result, device.reason, device.sent) == ("no_reply", "No reply after 2 tries", True)
    assert rig.job().counts.sent_unconfirmed == 1


async def test_a_node_that_went_offline_was_not_sent() -> None:
    nodes = _nodes("aa")
    rig = _Rig(nodes)
    rig.mesh.script["aa"] = [MeshNodeOfflineError("aa")]
    await rig.start()
    await rig.spawner.settle()
    device = rig.device("aa")
    assert (device.result, device.reason, device.sent) == ("went_offline", "Went offline", False)
    assert rig.mesh.names_sent("aa") == ["Lab-Net-4"], "not tried again: it is offline"


@pytest.mark.parametrize(
    "reply",
    [
        _set_reply("LAB-NET-4"),  # another name: case matters
        "Network Name: Lab-Net-4\r\n",
        "MOCK: wisun name Lab-Net-4",
        MeshNodeRpcError(132, "4.04 Not Found", b"", "coap://[::1]/cmd", "cmd"),
    ],
)
async def test_an_unexpected_reply_is_not_confirmed(reply: Any) -> None:
    rig = _Rig(_nodes("aa"))
    rig.mesh.script["aa"] = [reply]
    await rig.start()
    await rig.spawner.settle()
    device = rig.device("aa")
    assert (device.result, device.reason, device.sent) == ("unexpected_reply", "Unexpected reply", True)
    assert rig.mesh.names_sent("aa") == ["Lab-Net-4"], "a node that answered is not asked again"


async def test_sends_to_at_most_four_nodes_at_once() -> None:
    macs = [f"n{i}" for i in range(12)]
    rig = _Rig(_nodes(*macs))
    for mac in macs:
        rig.mesh.hold[mac] = asyncio.Event()
    await rig.start()
    await _until(lambda: rig.mesh.in_flight == 4, "four sends are in flight")
    await asyncio.sleep(0.02)
    assert rig.mesh.in_flight == 4, "no fifth send while four are unanswered"
    for event in rig.mesh.hold.values():
        event.set()
    await rig.spawner.settle()
    assert rig.mesh.most_in_flight == 4
    assert rig.job().counts.confirmed == 12


async def test_with_no_node_online_it_is_ready_to_switch_with_nothing_sent() -> None:
    rig = _Rig([_Node("aa", online=False)])
    await rig.start()
    await rig.spawner.settle()
    assert rig.job().state == "ready_to_switch"
    assert rig.mesh.calls == []
    assert rig.gate.is_held()


async def test_the_record_is_written_after_every_change() -> None:
    rig = _Rig(_nodes("aa", "bb"))
    rig.mesh.hold["bb"] = asyncio.Event()
    await rig.start()
    await _until(
        lambda: _record_results(rig) == {"aa": "completed", "bb": "in_progress"},
        "the record shows aa confirmed and bb being sent",
    )
    assert rig.records.saves[0]["state"] == "pushing"
    assert {d["status"] for d in rig.records.saves[0]["devices"]} == {"pending"}
    assert rig.records.record is not None
    assert rig.records.record["state"] == "pushing"

    rig.mesh.hold["bb"].set()
    await rig.spawner.settle()
    assert rig.records.record["state"] == "ready_to_switch"
    assert _record_results(rig) == {"aa": "completed", "bb": "completed"}


async def test_a_record_that_cannot_be_written_is_reported_once_and_the_rename_goes_on() -> None:
    rig = _Rig(_nodes("aa", "bb"))
    rig.records.fail = True
    await rig.start()
    await rig.spawner.settle()
    assert rig.job().state == "ready_to_switch"
    assert [r["error_code"] for r in rig.errors.reports] == [ERROR_CODE_RECORD_FAILED]


# ── Before it starts ─────────────────────────────────────────────────────


async def test_the_gate_refuses_a_rename_while_the_radio_is_busy() -> None:
    rig = _Rig(_nodes("aa"))
    hold = await rig.gate.acquire("a network size change")
    with pytest.raises(WsbrdBusyError):
        await rig.start()
    hold.release()


async def test_a_rename_holds_the_gate_against_every_other_radio_change() -> None:
    rig = _Rig(_nodes("aa"))
    await rig.start()
    await rig.spawner.settle()
    with pytest.raises(WsbrdBusyError, match="network rename"):
        await rig.gate.acquire("a mesh radio restart")


async def test_a_prepared_rename_that_is_not_launched_gives_the_gate_back() -> None:
    rig = _Rig(_nodes("aa"))
    with pytest.raises(RuntimeError):
        async with rig.service.preparing("Lab-Net-4"):
            raise RuntimeError("the command was refused")
    assert not rig.gate.is_held()
    assert rig.service.status().job is None


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (lambda rig: setattr(rig.radio, "status", "exited"), "not running"),
        (lambda rig: setattr(rig, "running", None), "cannot read the name"),
        (lambda rig: setattr(rig, "running", _Running("Lab-Net-4")), "already using Lab-Net-4"),
        (lambda rig: rig.writer.blocked.append("backup"), "backup folder"),
    ],
)
async def test_checks_before_anything_is_sent(change: Any, message: str) -> None:
    rig = _Rig(_nodes("aa"))
    change(rig)
    with pytest.raises(WisunPreconditionError, match=message):
        await rig.start()
    assert rig.mesh.calls == []
    assert not rig.gate.is_held()


async def test_a_rename_reaches_only_the_wisun_meshs_nodes() -> None:
    """A Thread mesh on the other radio is not renamed, nor counted."""
    nodes = [_Node("aa"), _Node("bb"), _Node("th", mesh_id="2p4ghz")]
    rig = _Rig(nodes, mesh_id="subghz")
    assert rig.service.status().connected_devices == 2
    await rig.start()
    await rig.spawner.settle()
    assert sorted({mac for mac, _ in rig.mesh.calls}) == ["aa", "bb"]


async def test_refuses_while_a_wp2_node_is_on_the_wisun_mesh() -> None:
    nodes = [_Node("aa"), _Node("wp2"), _Node("wp2-off", online=False)]
    rig = _Rig(nodes, mesh_id="subghz", wp2=frozenset({"wp2", "wp2-off"}))
    with pytest.raises(WisunPreconditionError, match="2 devices on the mesh run applications"):
        await rig.start()
    assert rig.mesh.calls == []
    assert not rig.gate.is_held()


async def test_a_wp2_node_on_the_thread_mesh_does_not_stop_a_rename() -> None:
    nodes = [_Node("aa"), _Node("wp2", mesh_id="2p4ghz")]
    rig = _Rig(nodes, mesh_id="subghz", wp2=frozenset({"wp2"}))
    await rig.start()
    await rig.spawner.settle()
    assert {mac for mac, _ in rig.mesh.calls} == {"aa"}


async def test_status_says_how_many_devices_a_new_rename_would_reach() -> None:
    nodes = _nodes(*[f"n{i}" for i in range(150)])
    nodes[0].online = False
    status = _Rig(nodes).service.status()
    assert status.job is None
    assert status.connected_devices == 149
    assert status.estimate == "about 2 to 4 minutes"


# ── Cancel ───────────────────────────────────────────────────────────────


async def test_cancel_sends_the_running_name_to_every_node_that_was_sent_the_new_one() -> None:
    nodes = _nodes("ok", "lost", "odd", "gone", "off")
    nodes[4].online = False
    rig = _Rig(nodes)
    rig.mesh.script["lost"] = [MeshCommandTimeoutError("x"), MeshCommandTimeoutError("x")]
    rig.mesh.script["odd"] = ["Network Name: Lab-Net-4\r\n"]
    rig.mesh.script["gone"] = [MeshNodeOfflineError("gone")]
    await rig.start()
    await rig.spawner.settle()
    assert rig.job().counts.sent == 3

    # The running name, read from the radio now, is what devices are on.
    rig.running = _Running("Lab-Net-3a")
    rig.service.cancel("job-1")
    assert rig.job().state == "cancelling"
    await rig.spawner.settle()

    assert rig.mesh.names_sent("ok") == ["Lab-Net-4", "Lab-Net-3a"]
    assert rig.mesh.names_sent("lost") == ["Lab-Net-4", "Lab-Net-4", "Lab-Net-3a"]
    assert rig.mesh.names_sent("odd") == ["Lab-Net-4", "Lab-Net-3a"]
    assert rig.mesh.names_sent("gone") == ["Lab-Net-4"]
    assert rig.mesh.names_sent("off") == []

    job = rig.job()
    assert job.state == "cancelled"
    assert job.active is False
    assert job.send_back is not None
    assert (job.send_back.name, job.send_back.devices, job.send_back.reached) == ("Lab-Net-3a", 3, 3)
    assert (job.tone, job.headline) == ("success", "Rename cancelled")
    assert job.detail == "All 3 devices that were sent the new name are back on Lab-Net-3a."
    assert not rig.gate.is_held()
    assert rig.ended == [("job-1", "cancelled")]
    assert rig.records.record is not None
    assert rig.records.record["state"] == "cancelled"


async def test_cancel_names_the_devices_it_could_not_reach() -> None:
    rig = _Rig(_nodes("aa", "bb"))
    await rig.start()
    await rig.spawner.settle()
    rig.mesh.script["bb"] = [MeshCommandTimeoutError("x"), MeshCommandTimeoutError("x")]
    rig.service.cancel("job-1")
    await rig.spawner.settle()
    job = rig.job()
    assert job.tone == "warning"
    assert job.detail == (
        "1 of 2 devices is back on Lab-Net-3. R-bb did not answer; if it took the new name, it goes offline "
        "the next time it reconnects."
    )
    assert rig.device("bb").send_back == "no_reply"


async def test_cancel_while_sending_stops_sending_and_waits_for_the_sends_in_flight() -> None:
    rig = _Rig(_nodes(*[f"n{i}" for i in range(8)]))
    for i in range(4):
        rig.mesh.hold[f"n{i}"] = asyncio.Event()
    await rig.start()
    await _until(lambda: rig.mesh.in_flight == 4, "four sends are in flight")

    rig.service.cancel("job-1")
    for i in range(4):
        rig.mesh.hold.pop(f"n{i}").set()
    await rig.spawner.settle()

    for i in range(4):
        assert rig.mesh.names_sent(f"n{i}") == ["Lab-Net-4", "Lab-Net-3"], "in flight: finished, then sent back"
    for i in range(4, 8):
        assert rig.mesh.names_sent(f"n{i}") == [], "never sent once cancelled"
        assert rig.device(f"n{i}").result == "not_sent"
    assert rig.job().state == "cancelled"


async def test_cancel_uses_the_recorded_old_name_when_the_radio_cannot_be_read() -> None:
    rig = _Rig(_nodes("aa"))
    await rig.start()
    await rig.spawner.settle()
    rig.running = None
    rig.service.cancel("job-1")
    await rig.spawner.settle()
    assert rig.mesh.names_sent("aa") == ["Lab-Net-4", "Lab-Net-3"]


async def test_cancel_is_refused_when_there_is_nothing_to_cancel() -> None:
    rig = _Rig(_nodes("aa"))
    with pytest.raises(WisunPreconditionError):
        rig.service.cancel("job-1")
    await rig.start()
    await rig.spawner.settle()
    with pytest.raises(WisunPreconditionError):
        rig.service.cancel("another-job")
    rig.service.cancel("job-1")
    with pytest.raises(WisunPreconditionError, match="already being cancelled"):
        rig.service.cancel("job-1")
    assert rig.service.request_cancel("job-1") is False
    await rig.spawner.settle()


# ── A gateway-server restart ─────────────────────────────────────────────


async def test_a_restart_mid_send_resumes_from_the_record_and_finishes() -> None:
    rig = _Rig(_nodes("aa", "bb", "cc", "dd", "ee"))
    rig.mesh.hold["ee"] = asyncio.Event()
    await rig.start()
    await _until(
        lambda: _record_results(rig).get("ee") == "in_progress"
        and list(_record_results(rig).values()).count("completed") == 4,
        "the record shows four confirmed and ee being sent",
    )
    await rig.service.stop()  # gateway-server shuts down mid-send

    # A new process: a new gate and a new service on the same record.
    rig.mesh.hold.clear()
    rig.mesh.calls.clear()
    rig.gate = WsbrdGate()
    rig.service = rig.build()
    await rig.service.restore()
    assert rig.gate.holder == "a network rename"
    await rig.spawner.settle()

    assert [mac for mac, _ in rig.mesh.calls] == ["ee"], "only the node with no result is sent again"
    job = rig.job()
    assert job.state == "ready_to_switch"
    assert job.counts.confirmed == 5


async def test_a_resumed_rename_waits_for_nodes_to_come_back_after_the_restart(clock: TestClock) -> None:
    records = _Records()
    rig = _Rig(_nodes("aa", "bb"), records=records)
    rig.mesh.hold["bb"] = asyncio.Event()
    await rig.start()
    await _until(lambda: _record_results(rig).get("bb") == "in_progress", "bb is being sent")
    await rig.service.stop()

    rig.mesh.hold.clear()
    rig.mesh.nodes["bb"].online = False  # not re-registered yet
    rig.gate = WsbrdGate()
    rig.service = rig.build()
    await rig.service.restore()
    for _ in range(50):
        await asyncio.sleep(0.001)
    assert rig.job().state == "pushing"
    assert rig.device("bb").result == "waiting"
    rig.mesh.nodes["bb"].online = True
    await rig.spawner.settle()
    assert rig.device("bb").result == "confirmed"


async def test_a_node_that_does_not_come_back_after_a_restart_misses_the_name(clock: TestClock) -> None:
    rig = _Rig(_nodes("aa", "bb"))
    rig.mesh.hold["bb"] = asyncio.Event()
    await rig.start()
    await _until(lambda: _record_results(rig).get("bb") == "in_progress", "bb is being sent")
    await rig.service.stop()

    rig.mesh.hold.clear()
    rig.mesh.nodes["bb"].online = False
    rig.gate = WsbrdGate()
    rig.service = rig.build()
    await rig.service.restore()
    clock.advance(600)
    await rig.spawner.settle()
    assert rig.device("bb").result == "went_offline"
    assert rig.job().state == "ready_to_switch"


async def test_cancel_after_a_restart_reaches_the_recorded_nodes() -> None:
    rig = _Rig(_nodes("aa", "bb", "cc"))
    rig.mesh.script["cc"] = [MeshCommandTimeoutError("x"), MeshCommandTimeoutError("x")]
    await rig.start()
    await rig.spawner.settle()
    await rig.service.stop()

    rig.mesh.calls.clear()
    rig.gate = WsbrdGate()
    rig.service = rig.build()
    await rig.service.restore()
    assert rig.job().state == "ready_to_switch"
    assert rig.gate.is_held()

    rig.service.cancel("job-1")
    await rig.spawner.settle()
    assert sorted(rig.mesh.calls) == [(mac, "wisun name Lab-Net-3") for mac in ("aa", "bb", "cc")]
    assert rig.job().state == "cancelled"
    assert not rig.gate.is_held()


async def test_a_restart_mid_cancel_finishes_the_cancel() -> None:
    rig = _Rig(_nodes("aa", "bb"))
    await rig.start()
    await rig.spawner.settle()
    rig.mesh.hold["bb"] = asyncio.Event()
    rig.service.cancel("job-1")
    await _until(lambda: rig.device("aa").send_back == "reached", "aa is back on the old name")
    await rig.service.stop()

    rig.mesh.hold.clear()
    rig.mesh.calls.clear()
    rig.gate = WsbrdGate()
    rig.service = rig.build()
    await rig.service.restore()
    await rig.spawner.settle()
    assert rig.mesh.calls == [("bb", "wisun name Lab-Net-3")]
    assert rig.job().state == "cancelled"
    assert not rig.gate.is_held()


async def test_a_finished_rename_is_shown_after_a_restart_but_holds_nothing() -> None:
    rig = _Rig(_nodes("aa"))
    await rig.start()
    await rig.spawner.settle()
    rig.service.cancel("job-1")
    await rig.spawner.settle()

    rig.gate = WsbrdGate()
    rig.service = rig.build()
    await rig.service.restore()
    assert rig.job().state == "cancelled"
    assert not rig.gate.is_held()
    assert not rig.service.is_active()


async def test_an_unreadable_record_is_reported_and_ignored() -> None:
    rig = _Rig(_nodes("aa"))
    rig.records.record = {"version": 99}
    await rig.service.restore()
    assert rig.service.status().job is None
    assert not rig.gate.is_held()


# ── What other features ask of it ────────────────────────────────────────


async def test_other_mesh_jobs_are_refused_while_a_rename_is_active() -> None:
    rig = _Rig(_nodes("aa"))
    rig.service.refuse_if_active("a firmware update")
    await rig.start()
    await rig.spawner.settle()
    assert rig.service.is_active()
    with pytest.raises(NetworkRenameActiveError, match="a firmware update"):
        rig.service.refuse_if_active("a firmware update")
    rig.service.cancel("job-1")
    await rig.spawner.settle()
    rig.service.refuse_if_active("a firmware update")


async def test_the_switch_takes_over_a_ready_rename_and_ends_it() -> None:
    rig = _Rig(_nodes("aa"))
    await rig.start()
    await rig.spawner.settle()
    with pytest.raises(WisunPreconditionError):
        await rig.service.begin_switch("job-1", "Lab-Net-5")

    await rig.service.begin_switch("job-1", "Lab-Net-4")
    assert rig.job().state == "switching"
    assert rig.records.record is not None
    assert rig.records.record["state"] == "switching"
    with pytest.raises(WisunPreconditionError):
        rig.service.cancel("job-1")

    await rig.service.end_switch("done", "success", "Network renamed to Lab-Net-4", "Devices are logging in again.")
    job = rig.job()
    assert (job.state, job.headline) == ("done", "Network renamed to Lab-Net-4")
    assert not rig.gate.is_held()
    assert rig.ended == [("job-1", "done")]


async def test_the_gate_is_free_once_the_rename_reads_ended() -> None:
    """A screen that sees the rename end can take the radio at once.

    The ended record is written from a thread, which suspends. Freeing the
    gate after that write left a window, as long as the write, in which the
    status already said the rename was over while the radio stayed held, and
    a restart pressed in it was refused as busy.
    """
    rig = _Rig(_nodes("aa"))
    held_while_ending: list[bool] = []
    save = rig.records.save

    def save_watching_the_gate(record: dict[str, Any]) -> None:
        if record["state"] == "done":
            held_while_ending.append(rig.gate.is_held())
        save(record)

    rig.records.save = save_watching_the_gate  # type: ignore[method-assign]
    await rig.start()
    await rig.spawner.settle()
    await rig.service.begin_switch("job-1", "Lab-Net-4")

    await rig.service.end_switch("done", "success", "Network renamed to Lab-Net-4", "Devices are logging in again.")

    assert held_while_ending == [False]


async def test_a_switch_that_could_not_start_goes_back_to_waiting() -> None:
    """Nothing changed on the gateway: the operator can switch again or cancel."""
    rig = _Rig(_nodes("aa"))
    await rig.start()
    await rig.spawner.settle()
    await rig.service.begin_switch("job-1", "Lab-Net-4")
    current = rig.service.current_job()
    assert current is not None
    assert (current.id, current.state) == ("job-1", "switching")

    await rig.service.abandon_switch("job-1")

    assert rig.job().state == "ready_to_switch"
    assert rig.records.record is not None
    assert rig.records.record["state"] == "ready_to_switch"
    assert rig.gate.holder == "a network rename", "the rename keeps the radio"
    with pytest.raises(WisunPreconditionError):
        await rig.service.abandon_switch("job-1")


async def test_the_undo_can_send_the_old_name_back_during_the_switch() -> None:
    rig = _Rig(_nodes("aa", "bb"))
    await rig.start()
    await rig.spawner.settle()
    await rig.service.begin_switch("job-1", "Lab-Net-4")
    rig.mesh.nodes["bb"].online = False

    outcome = await rig.service.send_name_back("Lab-Net-3")
    assert (outcome.reached, outcome.devices, outcome.unreached) == (1, 2, ("R-bb",))
    assert rig.job().state == "switching", "the switch decides how it ends"


# ── Secure nodes ─────────────────────────────────────────────────────────

_REFUSAL = "refused: USB only in a secure build"


async def test_a_secure_node_that_refuses_needs_the_name_over_usb_and_the_switch_names_it() -> None:
    rig = _Rig(_nodes("aa", "bb", "cc"))
    rig.mesh.script["bb"] = [_REFUSAL, "Network Name: Lab-Net-3\r\n"]
    await rig.start()
    await rig.spawner.settle()

    job = rig.job()
    assert job.state == "ready_to_switch"
    assert (job.counts.confirmed, job.counts.missed) == (2, 1)
    device = rig.device("bb")
    assert (device.result, device.reason, device.sent) == (
        "usb_only",
        "Secure build: takes a new name only over USB",
        False,
    )
    assert rig.mesh.calls.count(("bb", "wisun name")) == 1, "asked its name once, after the refusal"
    assert job.note == (
        "Renaming to Lab-Net-4: waiting for you to switch. "
        "1 device takes a new name only over USB (a secure build): R-bb. "
        "After the switch it stays offline until it is given Lab-Net-4 over USB."
    )

    # The switch goes ahead, as with an offline node: the console's confirm names R-bb.
    await rig.service.begin_switch("job-1", "Lab-Net-4")
    assert rig.job().state == "switching"
    assert rig.gate.holder == "a network rename"


async def test_a_secure_node_renamed_over_usb_first_is_confirmed() -> None:
    rig = _Rig(_nodes("aa", "bb"))
    rig.mesh.script["bb"] = [_REFUSAL, "Network Name: Lab-Net-4\r\n"]
    await rig.start()
    await rig.spawner.settle()

    assert rig.device("bb").result == "confirmed"
    await rig.service.begin_switch("job-1", "Lab-Net-4")
    assert rig.job().state == "switching"


async def test_a_secure_node_that_does_not_answer_the_read_still_needs_usb() -> None:
    rig = _Rig(_nodes("aa"))
    rig.mesh.script["aa"] = [_REFUSAL, MeshCommandTimeoutError("wisun name")]
    await rig.start()
    await rig.spawner.settle()
    assert rig.device("aa").result == "usb_only"


async def test_a_secure_node_that_went_offline_before_the_read_went_offline() -> None:
    rig = _Rig(_nodes("aa"))
    rig.mesh.script["aa"] = [_REFUSAL, MeshNodeOfflineError("aa")]
    await rig.start()
    await rig.spawner.settle()
    assert rig.device("aa").result == "went_offline"


async def test_the_usb_only_result_survives_a_restart() -> None:
    rig = _Rig(_nodes("aa", "bb"))
    rig.mesh.script["bb"] = [_REFUSAL, "Network Name: Lab-Net-3\r\n"]
    await rig.start()
    await rig.spawner.settle()

    restarted = _Rig(_nodes("aa", "bb"), records=rig.records)
    await restarted.service.restore()
    assert restarted.device("bb").result == "usb_only"
    assert "R-bb" in (restarted.job().note or ""), "the switch still names it after a restart"


async def test_a_secure_node_that_refuses_the_name_sent_back_needs_it_over_usb() -> None:
    """It took the new name over the mesh, then came back a secure build (reflashed over USB):
    the cancel's send-back is refused as a new name would be, and it keeps the new name."""
    rig = _Rig(_nodes("aa", "bb"))
    await rig.start()
    await rig.spawner.settle()
    assert rig.device("bb").sent
    rig.mesh.script["bb"] = [_REFUSAL, "Network Name: Lab-Net-4\r\n"]

    outcome = await rig.service.send_name_back("Lab-Net-3")
    assert (outcome.reached, outcome.devices, outcome.unreached) == (1, 2, ("R-bb",))
    assert rig.device("bb").send_back == "usb_only"

    restarted = _Rig(_nodes("aa", "bb"), records=rig.records)
    await restarted.service.restore()
    assert restarted.device("bb").send_back == "usb_only", "kept, so a restart does not send it again"


class _MockNodeMesh(_Mesh):
    """Sends each line to a real mock node's console handler, secure or not."""

    def __init__(self, nodes: list[_Node], mock_nodes: dict[str, Any]) -> None:
        super().__init__(nodes)
        self.mock_nodes = mock_nodes

    async def send_command_in_poll_slot(self, device_id: str, command: str) -> str:
        self.calls.append((device_id, command))
        return await self.mock_nodes[device_id].handle_cmd(None, [command])


async def test_the_rename_names_the_secure_mock_nodes_before_the_switch() -> None:
    from src.simulation.mock.core import secure_node
    from src.simulation.mock.scenarios.factory import NodeFactory

    NodeFactory.compose(packs=[])
    try:
        mock_nodes = {}
        for mac, secure in (("aa", False), ("bb", True), ("cc", False), ("dd", True)):
            node = NodeFactory.create_node(f"tst-{mac}", "firmware_update", {})
            node.network_name = "Lab-Net-3"
            if secure:
                secure_node.make_secure(node)
            mock_nodes[mac] = node
    finally:
        NodeFactory.reset_templates()
    rig = _Rig(_nodes(*mock_nodes))
    rig.mesh = _MockNodeMesh(_nodes(*mock_nodes), mock_nodes)
    rig.service = rig.build()
    await rig.start()
    await rig.spawner.settle()

    assert {mac: rig.device(mac).result for mac in mock_nodes} == {
        "aa": "confirmed",
        "bb": "usb_only",
        "cc": "confirmed",
        "dd": "usb_only",
    }
    assert {mac: n.network_name for mac, n in mock_nodes.items()} == {
        "aa": "Lab-Net-4",
        "bb": "Lab-Net-3",
        "cc": "Lab-Net-4",
        "dd": "Lab-Net-3",
    }
    assert "2 devices take a new name only over USB (secure builds): R-bb, R-dd." in (rig.job().note or "")

    # Once renamed over USB, a secure node reads back the new name, so a send confirms it.
    mock_nodes["bb"].network_name = "Lab-Net-4"
    outcome, _ = await rig.service._tell("bb", "Lab-Net-4")
    assert outcome == "confirmed"
