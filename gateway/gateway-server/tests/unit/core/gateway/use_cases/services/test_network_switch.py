# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for switching the mesh radio to a rename's new name, and undoing it.

Everything below the service is real except the radio and the mesh: the
config reader and writer, the storage backup and the journal run on
``tmp_path``, and the radio is the mock-mode stand-in, which starts the way
wsbrd does -- it refuses storage saved under another name, writes br-info
escaped, and counts a restart each time it refuses. The test clock makes the
90 s check instant.
"""

from __future__ import annotations

import asyncio
import os
from typing import TYPE_CHECKING, Any, Optional

import pytest

from src.core.gateway.exceptions import RadioControlError, WisunPreconditionError, WsbrdBusyError, WsbrdWriteError
from src.core.gateway.rules.wsbrd_conf import parse_br_info
from src.core.gateway.use_cases.services.network_rename import NetworkRename
from src.core.gateway.use_cases.services.network_switch import (
    ERROR_CODE_RECOVERY_FAILED,
    ERROR_CODE_SWITCH_FAILED,
    ERROR_CODE_SWITCH_INTERRUPTED,
    ERROR_CODE_SWITCH_UNCONFIRMED,
    ERROR_CODE_SWITCH_UNDONE,
    NetworkSwitch,
)
from src.core.gateway.use_cases.services.wisun_operations import WisunOperations
from src.core.gateway.use_cases.services.wsbrd_gate import WsbrdGate
from src.core.shared.clock import TestClock, reset_clock, set_clock
from src.infrastructure.providers.gateway.rename_record_file import RenameRecordFile
from src.infrastructure.providers.gateway.switch_journal_file import JOURNAL_FILE, SwitchJournalFile
from src.infrastructure.providers.gateway.wsbrd_config_writer import WsbrdConfigWriter
from src.infrastructure.providers.gateway.wsbrd_files import WsbrdFileReader
from src.infrastructure.providers.gateway.wsbrd_storage import BACKUP_FOLDER, WsbrdStorage
from src.infrastructure.rcp.fake_wsbrd_radio import FakeWsbrdRadio

if TYPE_CHECKING:
    from collections.abc import Awaitable, Iterator
    from pathlib import Path

    from src.core.gateway.use_cases.schemas.gateway_schemas import WisunOperationView
    from src.core.gateway.use_cases.services.wsbrd_radio_check import NameCheck

pytestmark = pytest.mark.unit

CONF = "# site config\r\nnetwork_name = Lab-Net-3  # set at deploy\r\nsize = MEDIUM\r\ndomain = NA\r\n"

STORAGE = {
    "network-keys": b"gtk[0] = 00112233\n",
    "supp-0011223344556677": b"pmk = aa\n",
    "rpl-config": b"\x00\x01binary\xff",
}


def _set_reply(name: str) -> str:
    return f'Network name set to "{name}" (saved to NVM3, reboot to apply)\r\n'


class _Node:
    def __init__(self, mac: str, *, online: bool = True) -> None:
        self.mac = mac
        self.online = online
        self.last_response_time: Optional[float] = None
        self.network_name = "Lab-Net-3"


class _Mesh:
    """Answers ``wisun name`` as firmware does."""

    def __init__(self, macs: tuple[str, ...]) -> None:
        self.nodes = {mac: _Node(mac) for mac in macs}
        self.calls: list[tuple[str, str]] = []

    def get_discovered_nodes(self) -> list[_Node]:
        return list(self.nodes.values())

    def get_node(self, device_id: str) -> Optional[_Node]:
        return self.nodes.get(device_id)

    async def send_command_in_poll_slot(self, device_id: str, command: str) -> str:
        from src.core.devices.exceptions import MeshNodeOfflineError

        self.calls.append((device_id, command))
        await asyncio.sleep(0)
        node = self.nodes[device_id]
        if not node.online:
            raise MeshNodeOfflineError(device_id)
        node.network_name = command.split()[2]
        return _set_reply(node.network_name)

    def names_sent(self, mac: str) -> list[str]:
        return [cmd.split()[2] for m, cmd in self.calls if m == mac]


class _Spawner:
    def __init__(self) -> None:
        self.tasks: list[asyncio.Task[Any]] = []

    def spawn(self, coro: Awaitable[Any], *, name: str) -> asyncio.Task[Any]:
        task = asyncio.ensure_future(coro)
        task.set_name(name)
        self.tasks.append(task)
        return task

    async def settle(self) -> None:
        while pending := [t for t in self.tasks if not t.done()]:
            await asyncio.wait(pending, timeout=5)
        for task in self.tasks:
            if not task.cancelled() and task.exception() is not None:
                raise task.exception()  # type: ignore[misc]


class _Errors:
    def __init__(self) -> None:
        self.reports: list[dict[str, Any]] = []

    def report(self, **kwargs: Any) -> None:
        self.reports.append(kwargs)

    def codes(self) -> list[str]:
        return [r["error_code"] for r in self.reports]


class _Storage(WsbrdStorage):
    """The real storage folder, with hooks a test can set to act in the middle of a step."""

    def __init__(self, *args: Any) -> None:
        super().__init__(*args)
        self.before_back_up: list[Any] = []
        self.before_clear: list[Any] = []
        self.restore_error: Optional[str] = None
        self.backups = 0

    def back_up(self, config_text: str) -> Any:
        if self.before_back_up:
            self.before_back_up.pop(0)()
        self.backups += 1
        return super().back_up(config_text)

    def clear(self) -> None:
        if self.before_clear:
            self.before_clear.pop(0)()
        super().clear()

    def restore(self) -> None:
        if self.restore_error is not None:
            raise WsbrdWriteError(self.restore_error)
        super().restore()


class _Radio(FakeWsbrdRadio):
    """The stand-in radio, counting stops, with D-Bus that can stay silent after a start."""

    def __init__(self, *args: Any) -> None:
        super().__init__(*args)
        self.stops = 0
        self.silent_dbus = False
        self.stop_error: Optional[str] = None

    async def stop(self) -> None:
        self.stops += 1
        if self.stop_error is not None:
            raise RadioControlError(self.stop_error)
        await super().stop()

    def start_from_config(self) -> None:
        super().start_from_config()
        if self.silent_dbus and self.status == "running":
            self.dbus = False


class _Rig:
    """A gateway running Lab-Net-3 with nodes aa and bb, its files on ``tmp_path``."""

    def __init__(self, tmp_path: Path, **switch_kwargs: Any) -> None:
        self.config = tmp_path / "config"
        self.storage_dir = tmp_path / "storage"
        self.backup = tmp_path / "backup"
        for folder in (self.config, self.storage_dir, self.backup):
            folder.mkdir()
        (self.config / "wsbrd.conf").write_bytes(CONF.encode())
        for name, data in STORAGE.items():
            (self.storage_dir / name).write_bytes(data)
        self.files = WsbrdFileReader(self.config, self.storage_dir)
        self.writer = WsbrdConfigWriter(self.config, self.backup)
        self.storage = _Storage(self.storage_dir, self.backup)
        self.journal = SwitchJournalFile(self.backup)
        self.records = RenameRecordFile(self.backup)
        self.radio = _Radio(self.files, self.storage_dir)
        self.radio.start_from_config()
        self.storage_before = self.storage_files()
        self.mesh = _Mesh(("aa", "bb"))
        self.gate = WsbrdGate()
        self.spawner = _Spawner()
        self.errors = _Errors()
        self.restarts = 0
        self.switch_kwargs = switch_kwargs
        self.rename, self.operations, self.switch = self.build()

    def build(self) -> tuple[NetworkRename, WisunOperations, NetworkSwitch]:
        rename = NetworkRename(
            gate=self.gate,
            mesh=self.mesh,
            describe=lambda mac: (f"R-{mac}", "env_sensor"),
            radio=self.radio,
            read_running=self.radio.read_running,
            writer=self.writer,
            records=self.records,
            spawner=self.spawner,
            error_reporter=self.errors,
        )
        operations = WisunOperations(
            gate=self.gate,
            files=self.files,
            writer=self.writer,
            radio=self.radio,
            read_running=self.radio.read_running,
            spawner=self.spawner,
            error_reporter=self.errors,
        )
        switch = NetworkSwitch(
            gate=self.gate,
            files=self.files,
            writer=self.writer,
            storage=self.storage,
            journal=self.journal,
            radio=self.radio,
            read_running=self.radio.read_running,
            rename=rename,
            operations=operations,
            error_reporter=self.errors,
            on_radio_restarted=self._restarted,
            **self.switch_kwargs,
        )
        return rename, operations, switch

    def _restarted(self) -> None:
        self.restarts += 1

    def storage_files(self) -> dict[str, bytes]:
        return {p.name: p.read_bytes() for p in sorted(self.storage_dir.iterdir())}

    def conf_text(self) -> str:
        return (self.config / "wsbrd.conf").read_bytes().decode()

    async def ready(self, new_name: str = "Lab-Net-4") -> None:
        async with self.rename.preparing(new_name) as plan:
            self.rename.launch_job("job-1", plan.new_name, "admin")
        await self.spawner.settle()
        assert self.job().state == "ready_to_switch"

    async def finish(self) -> WisunOperationView:
        await self.spawner.settle()
        view = self.operations.current()
        assert view is not None
        return view

    def job(self) -> Any:
        job = self.rename.status().job
        assert job is not None
        return job


@pytest.fixture(autouse=True)
def clock() -> Iterator[TestClock]:
    test_clock = TestClock(auto_advance_sleep=True)
    set_clock(test_clock)
    yield test_clock
    reset_clock()


def _states(view: WisunOperationView) -> dict[str, str]:
    return {s.id: s.state for s in view.steps}


# ── A switch that works ──────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_the_switch_stops_backs_up_saves_clears_starts_and_checks(tmp_path: Path) -> None:
    rig = _Rig(tmp_path)
    await rig.ready()

    first = await rig.switch.start_rename_switch("Lab-Net-4")

    assert (first.kind, first.name) == ("rename_switch", "Lab-Net-4")
    assert [s.id for s in first.steps] == ["stop", "backup", "save", "clear", "start", "check"]
    assert rig.job().state == "switching"
    view = await rig.finish()
    assert (view.result, view.tone) == ("applied", "success")
    assert _states(view) == dict.fromkeys(("stop", "backup", "save", "clear", "start", "check"), "done")
    assert [s.label for s in view.steps][1:4] == [
        "Backed up the gateway network settings",
        "Saved the new name Lab-Net-4",
        "Cleared the gateway's saved network data",
    ]
    job = rig.job()
    assert (job.state, job.tone, job.headline, job.detail) == (
        "done",
        "success",
        "Network renamed to Lab-Net-4",
        "Devices are logging in again.",
    )
    # Only the name changed in the file; the old storage is gone and wsbrd wrote its own.
    assert rig.conf_text() == CONF.replace("Lab-Net-3", "Lab-Net-4")
    assert rig.radio.running_name == "Lab-Net-4"
    assert parse_br_info((rig.storage_dir / "br-info").read_text()) == "Lab-Net-4"
    assert not (rig.storage_dir / "network-keys").exists()
    # The backup holds what was there, for an engineer, until the next change.
    assert {p.name for p in (rig.backup / BACKUP_FOLDER / "storage").iterdir()} == set(rig.storage_before)
    assert rig.storage.backed_up_config() == CONF
    assert not (rig.backup / JOURNAL_FILE).exists()
    assert not rig.gate.is_held()
    assert rig.restarts == 1
    assert rig.errors.codes() == []


@pytest.mark.asyncio
async def test_a_switch_while_sending_or_to_another_name_is_refused(tmp_path: Path) -> None:
    rig = _Rig(tmp_path)
    with pytest.raises(WisunPreconditionError, match="no rename to Lab-Net-4 waiting"):
        await rig.switch.start_rename_switch("Lab-Net-4")
    await rig.ready()
    with pytest.raises(WisunPreconditionError, match="no rename to LAB-NET-4 waiting"):
        await rig.switch.start_rename_switch("LAB-NET-4")
    assert rig.job().state == "ready_to_switch"


@pytest.mark.asyncio
async def test_a_second_switch_is_refused(tmp_path: Path) -> None:
    rig = _Rig(tmp_path)
    await rig.ready()
    await rig.switch.start_rename_switch("Lab-Net-4")
    with pytest.raises(WisunPreconditionError):
        await rig.switch.start_rename_switch("Lab-Net-4")
    assert (await rig.finish()).result == "applied"


@pytest.mark.asyncio
async def test_a_name_changed_outside_the_page_is_refused_before_anything_changes(tmp_path: Path) -> None:
    rig = _Rig(tmp_path)
    await rig.ready()
    (rig.config / "wsbrd.conf").write_text("network_name = Lab-Net-9\nsize = MEDIUM\n")
    with pytest.raises(WisunPreconditionError, match="changed outside this page"):
        await rig.switch.start_rename_switch("Lab-Net-4")
    assert rig.job().state == "ready_to_switch"
    assert rig.radio.stops == 0


@pytest.mark.asyncio
async def test_a_radio_not_answering_on_dbus_is_refused(tmp_path: Path) -> None:
    """The check could never pass, so the switch would always be undone."""
    rig = _Rig(tmp_path)
    await rig.ready()
    rig.radio.dbus = False
    with pytest.raises(WisunPreconditionError, match="not answering"):
        await rig.switch.start_rename_switch("Lab-Net-4")
    assert rig.radio.stops == 0


@pytest.mark.asyncio
@pytest.mark.skipif(hasattr(os, "geteuid") and os.geteuid() == 0, reason="root ignores folder permissions")
async def test_a_storage_folder_it_cannot_write_is_refused(tmp_path: Path) -> None:
    rig = _Rig(tmp_path)
    await rig.ready()
    rig.storage_dir.chmod(0o500)
    try:
        with pytest.raises(WisunPreconditionError, match="storage folder"):
            await rig.switch.start_rename_switch("Lab-Net-4")
    finally:
        rig.storage_dir.chmod(0o700)
    assert rig.radio.stops == 0


# ── A switch that fails is undone ────────────────────────────────────────


@pytest.mark.asyncio
async def test_a_crash_loop_is_undone_and_the_old_name_sent_back(tmp_path: Path) -> None:
    rig = _Rig(tmp_path)
    await rig.ready()
    rig.radio.refuse_name = "Lab-Net-4"
    rig.mesh.nodes["bb"].online = False  # dropped off during the attempt

    await rig.switch.start_rename_switch("Lab-Net-4")
    view = await rig.finish()

    assert view.result == "rolled_back"
    assert view.tone == "error"
    assert view.error == "It stopped within seconds each time it started."
    states = _states(view)
    assert states["check"] == "failed"
    assert [s for s in states if s.startswith("undo")] == [
        "undo_stop",
        "undo_restore",
        "undo_start",
        "undo_check",
        "undo_send",
    ]
    assert all(states[s] == "done" for s in states if s.startswith("undo"))
    job = rig.job()
    assert (job.state, job.tone, job.headline) == ("rolled_back", "error", "The rename did not work, so it was undone")
    assert job.detail == (
        "The mesh radio did not start under Lab-Net-4. The gateway restored Lab-Net-3 and its saved network data, "
        "then sent Lab-Net-3 back to the devices it could still reach: 1 of the 2 that were sent the new name. "
        "The other 1 may have dropped off during the attempt and may need your team."
    )
    # Exactly as before: the file, the storage, the running name, and aa's name.
    assert rig.conf_text() == CONF
    assert rig.storage_files() == {**rig.storage_before, "br-info": rig.storage_before["br-info"]}
    assert rig.radio.running_name == "Lab-Net-3"
    assert rig.mesh.names_sent("aa") == ["Lab-Net-4", "Lab-Net-3"]
    assert not (rig.backup / JOURNAL_FILE).exists()
    assert not rig.gate.is_held()
    assert rig.errors.codes() == [ERROR_CODE_SWITCH_UNDONE]


@pytest.mark.asyncio
async def test_an_undo_whose_start_fails_sends_no_names_and_leaves_docker_restarting(tmp_path: Path) -> None:
    rig = _Rig(tmp_path)
    await rig.ready()
    rig.radio.refuse_size = "MEDIUM"  # the radio will not start at all

    await rig.switch.start_rename_switch("Lab-Net-4")
    view = await rig.finish()

    assert view.result == "rollback_failed"
    job = rig.job()
    assert (job.state, job.headline) == (
        "rollback_failed",
        "The rename did not work, and the mesh radio did not come back",
    )
    assert "2 devices took Lab-Net-4 and may need your team" in job.detail
    assert rig.mesh.names_sent("aa") == ["Lab-Net-4"], "no device can hear the gateway, so none is sent a name"
    assert rig.radio.status == "restarting", "a passing fault may still clear itself"
    assert rig.conf_text() == CONF
    assert rig.storage_files() == rig.storage_before
    assert not rig.gate.is_held()
    assert rig.errors.codes() == [ERROR_CODE_SWITCH_FAILED]


@pytest.mark.asyncio
async def test_an_undo_that_cannot_put_the_files_back_leaves_the_radio_stopped(tmp_path: Path) -> None:
    rig = _Rig(tmp_path)
    await rig.ready()
    rig.radio.refuse_name = "Lab-Net-4"
    rig.storage.restore_error = "Could not put wsbrd's network data back: disk full"

    await rig.switch.start_rename_switch("Lab-Net-4")
    view = await rig.finish()

    assert view.result == "restore_failed"
    job = rig.job()
    assert job.state == "rollback_failed"
    assert job.headline == "The rename did not work, and the gateway could not put its saved settings back"
    assert str(rig.backup / BACKUP_FOLDER) in job.detail
    assert rig.radio.status == "exited"
    assert rig.mesh.names_sent("aa") == ["Lab-Net-4"]
    assert rig.errors.codes() == [ERROR_CODE_SWITCH_FAILED]


@pytest.mark.asyncio
async def test_a_stop_that_fails_changes_nothing_and_the_rename_waits_again(tmp_path: Path) -> None:
    rig = _Rig(tmp_path)
    await rig.ready()
    rig.radio.stop_error = "Could not stop the mesh radio: the docker-socket proxy did not answer"

    await rig.switch.start_rename_switch("Lab-Net-4")
    view = await rig.finish()

    assert view.result == "failed"
    assert view.headline == "The switch did not start"
    assert "The mesh is using Lab-Net-3" in (view.detail or "")
    assert rig.job().state == "ready_to_switch"
    assert rig.gate.holder == "a network rename"
    assert rig.conf_text() == CONF
    assert rig.radio.running_name == "Lab-Net-3"
    assert not (rig.backup / JOURNAL_FILE).exists()
    assert rig.errors.codes() == [], "the mesh is as it was"


@pytest.mark.asyncio
async def test_a_backup_that_fails_starts_the_radio_again_and_the_rename_waits(tmp_path: Path) -> None:
    rig = _Rig(tmp_path)
    await rig.ready()

    def disk_full() -> None:
        raise WsbrdWriteError("Could not back up wsbrd's network data: disk full")

    rig.storage.before_back_up.append(disk_full)

    await rig.switch.start_rename_switch("Lab-Net-4")
    view = await rig.finish()

    assert view.result == "failed"
    assert _states(view) == {
        "stop": "done",
        "backup": "failed",
        "save": "pending",
        "clear": "pending",
        "start": "pending",
        "check": "pending",
        "undo_start": "done",
        "undo_check": "done",
    }
    assert rig.radio.running_name == "Lab-Net-3"
    assert rig.job().state == "ready_to_switch"
    assert rig.storage_files() == rig.storage_before


@pytest.mark.asyncio
async def test_an_unexpected_error_ends_the_rename_and_frees_the_gate(tmp_path: Path) -> None:
    async def broken_check(*_: object) -> NameCheck:
        raise RuntimeError("boom")

    rig = _Rig(tmp_path, check=broken_check)
    await rig.ready()
    await rig.switch.start_rename_switch("Lab-Net-4")
    view = await rig.finish()

    assert view.result == "failed"
    assert view.error == "RuntimeError('boom')"
    assert rig.job().state == "rollback_failed"
    assert not rig.gate.is_held()
    assert not (rig.backup / JOURNAL_FILE).exists()
    assert rig.errors.codes() == [ERROR_CODE_SWITCH_FAILED]


# ── Someone else starts the radio ────────────────────────────────────────


@pytest.mark.asyncio
async def test_an_outside_start_before_the_start_is_stopped_again(tmp_path: Path) -> None:
    """A management sidecar or the cloud restarted wsbrd after the new name was saved: it crash-loops until stopped."""
    rig = _Rig(tmp_path)
    await rig.ready()
    rig.storage.before_clear.append(rig.radio.start_from_config)

    await rig.switch.start_rename_switch("Lab-Net-4")
    view = await rig.finish()

    assert view.result == "applied"
    assert rig.radio.restart_count == 0
    assert rig.radio.running_name == "Lab-Net-4"
    assert rig.radio.stops == 2


@pytest.mark.asyncio
async def test_an_outside_start_during_the_backup_takes_the_backup_again(tmp_path: Path) -> None:
    """A copy taken while wsbrd runs is not consistent: it rewrites its keys as it goes."""
    rig = _Rig(tmp_path)
    await rig.ready()
    rig.storage.before_back_up.append(rig.radio.start_from_config)

    await rig.switch.start_rename_switch("Lab-Net-4")
    view = await rig.finish()

    assert view.result == "applied"
    assert rig.storage.backups == 2
    assert rig.radio.stops == 2


# ── Running, but D-Bus never says so ─────────────────────────────────────


@pytest.mark.asyncio
async def test_dbus_silent_but_stable_is_not_undone(tmp_path: Path) -> None:
    """wsbrd passed its name check and saved the name; devices may already be joining."""
    rig = _Rig(tmp_path)
    await rig.ready()
    rig.radio.silent_dbus = True

    await rig.switch.start_rename_switch("Lab-Net-4")
    view = await rig.finish()

    assert (view.result, view.tone) == ("applied", "warning")
    job = rig.job()
    assert (job.state, job.tone) == ("done", "warning")
    assert job.headline == "Network renamed to Lab-Net-4, but not confirmed"
    assert rig.conf_text() == CONF.replace("Lab-Net-3", "Lab-Net-4")
    assert rig.errors.codes() == [ERROR_CODE_SWITCH_UNCONFIRMED]


# ── A gateway-server restart in the middle ───────────────────────────────


@pytest.mark.asyncio
async def test_a_restart_mid_switch_is_reported_as_interrupted(tmp_path: Path) -> None:
    started = asyncio.Event()

    async def hanging_check(*_: object) -> NameCheck:
        started.set()
        await asyncio.Event().wait()
        raise AssertionError("unreachable")

    rig = _Rig(tmp_path, check=hanging_check)
    await rig.ready()
    await rig.switch.start_rename_switch("Lab-Net-4")
    await started.wait()

    # Shutdown, in the order the app stops them.
    await rig.operations.stop()
    await rig.rename.stop()
    assert (rig.backup / JOURNAL_FILE).exists()

    rig.gate = WsbrdGate()
    rig.switch_kwargs = {}
    rig.rename, rig.operations, rig.switch = rig.build()
    await rig.rename.restore()
    assert rig.gate.holder == "a network rename"
    await rig.switch.resolve_interrupted()

    job = rig.job()
    assert (job.state, job.tone, job.headline) == ("rollback_failed", "error", "A rename was interrupted")
    assert "(it was checking that the mesh is using Lab-Net-4)" in job.detail
    assert not rig.gate.is_held()
    assert not (rig.backup / JOURNAL_FILE).exists()
    assert rig.errors.codes()[-1] == ERROR_CODE_SWITCH_INTERRUPTED


@pytest.mark.asyncio
async def test_nothing_to_resolve_after_a_clean_start(tmp_path: Path) -> None:
    rig = _Rig(tmp_path)
    await rig.switch.resolve_interrupted()
    assert rig.errors.codes() == []


# ── A rename while the radio is stopped ──────────────────────────────────


async def _rename_stopped(rig: _Rig, new_name: str = "Lab-Net-4") -> None:
    async with rig.rename.preparing(new_name, while_stopped=True) as plan:
        assert (plan.while_stopped, plan.nodes) == (True, ())
        rig.rename.launch_job("job-2", plan.new_name, "admin")


@pytest.mark.asyncio
async def test_a_rename_while_stopped_sends_nothing_and_switches_at_once(tmp_path: Path) -> None:
    rig = _Rig(tmp_path)
    rig.rename.attach_switch(rig.switch)
    await rig.radio.stop()

    await _rename_stopped(rig)

    job = rig.job()
    assert (job.state, job.old_name, job.counts.devices) == ("switching", "Lab-Net-3", 0)
    view = await rig.finish()
    assert (view.kind, view.name, view.result) == ("rename_switch", "Lab-Net-4", "applied")
    job = rig.job()
    assert (job.state, job.headline) == ("done", "Network renamed to Lab-Net-4")
    assert job.detail == (
        "The mesh radio started with the new name. Every device needs your team to move it to Lab-Net-4; "
        "devices that are moved log in again, which can take from a few minutes to over an hour."
    )
    assert rig.mesh.calls == []
    assert rig.radio.running_name == "Lab-Net-4"
    assert not rig.gate.is_held()


@pytest.mark.asyncio
async def test_a_rename_while_stopped_fixes_a_name_the_radio_cannot_read(tmp_path: Path) -> None:
    """The hand edit that stopped the radio is replaced, and the old network data cleared."""
    rig = _Rig(tmp_path)
    rig.rename.attach_switch(rig.switch)
    (rig.config / "wsbrd.conf").write_text("network_name = Lab Net 5\nsize = MEDIUM\n")
    await rig.radio.restart()
    assert rig.radio.status == "restarting"

    await _rename_stopped(rig, "Lab-Net-6")

    assert rig.job().old_name == "Lab-Net-3", "the name the devices use, from the saved network data"
    assert (await rig.finish()).result == "applied"
    assert rig.conf_text() == "network_name = Lab-Net-6\nsize = MEDIUM\n"
    assert rig.radio.running_name == "Lab-Net-6"


@pytest.mark.asyncio
async def test_a_rename_while_stopped_that_fails_is_undone_and_left_stopped(tmp_path: Path) -> None:
    rig = _Rig(tmp_path)
    rig.rename.attach_switch(rig.switch)
    await rig.radio.stop()
    rig.radio.refuse_name = "Lab-Net-4"

    await _rename_stopped(rig)
    view = await rig.finish()

    assert view.result == "rolled_back"
    assert [s.id for s in view.steps if s.id.startswith("undo")] == ["undo_stop", "undo_restore"]
    job = rig.job()
    assert (job.state, job.headline) == ("rolled_back", "The rename did not work, so it was undone")
    assert job.detail == (
        "The mesh radio did not start under Lab-Net-4. It stopped within seconds each time it started. The gateway "
        "put its saved settings and network data back and left the mesh radio stopped, as it was before."
    )
    assert rig.radio.status == "exited"
    assert rig.conf_text() == CONF
    assert rig.storage_files() == rig.storage_before


@pytest.mark.asyncio
async def test_a_rename_while_stopped_is_refused_when_the_radio_runs(tmp_path: Path) -> None:
    rig = _Rig(tmp_path)
    rig.rename.attach_switch(rig.switch)
    with pytest.raises(WisunPreconditionError, match="running now"):
        await _rename_stopped(rig)
    assert rig.rename.current_job() is None
    assert not rig.gate.is_held()


@pytest.mark.asyncio
async def test_a_rename_while_stopped_to_the_name_in_use_is_refused(tmp_path: Path) -> None:
    rig = _Rig(tmp_path)
    rig.rename.attach_switch(rig.switch)
    await rig.radio.stop()
    with pytest.raises(WisunPreconditionError, match="already named Lab-Net-3"):
        await _rename_stopped(rig, "Lab-Net-3")


@pytest.mark.asyncio
async def test_a_rename_while_running_is_refused_when_the_radio_stopped(tmp_path: Path) -> None:
    rig = _Rig(tmp_path)
    rig.rename.attach_switch(rig.switch)
    await rig.radio.stop()
    with pytest.raises(WisunPreconditionError, match="not running"):
        async with rig.rename.preparing("Lab-Net-4"):
            pass


# ── Recovery of a radio that cannot start on its saved name ──────────────

HAND_EDITED = CONF.replace("Lab-Net-3", "Lab-Net-5")


async def _hand_edit(rig: _Rig, text: str = HAND_EDITED, *, restart: bool = True) -> None:
    """Edit wsbrd.conf as someone over SSH would; with ``restart``, Docker then restarts wsbrd into a loop."""
    (rig.config / "wsbrd.conf").write_bytes(text.encode())
    if restart:
        await rig.radio.restart()
        assert rig.radio.status == "restarting"


def _backups(rig: _Rig) -> list[str]:
    return sorted(p.name for p in rig.backup.glob("wsbrd.conf.*"))


@pytest.mark.asyncio
async def test_use_the_saved_name_clears_the_old_data_and_starts_on_it(tmp_path: Path) -> None:
    rig = _Rig(tmp_path)
    await _hand_edit(rig)

    first = await rig.switch.use_saved_name_and_start("Lab-Net-5")

    assert (first.kind, first.name) == ("use_saved_name", "Lab-Net-5")
    assert [s.id for s in first.steps] == ["stop", "backup", "clear", "start", "check"]
    assert rig.gate.holder == "a mesh radio recovery"
    view = await rig.finish()
    assert (view.result, view.tone, view.headline) == ("applied", "success", "The mesh radio started as Lab-Net-5")
    assert view.detail == (
        "The mesh radio is running as Lab-Net-5. Every device still uses Lab-Net-3 and needs your team to move it to "
        "Lab-Net-5; devices that are moved log in again, which can take from a few minutes to over an hour."
    )
    assert rig.radio.running_name == "Lab-Net-5"
    assert parse_br_info((rig.storage_dir / "br-info").read_text()) == "Lab-Net-5"
    assert set(rig.storage_files()) == {"br-info"}, "the data saved under Lab-Net-3 was cleared"
    assert rig.conf_text() == HAND_EDITED
    assert (rig.backup / BACKUP_FOLDER / "storage" / "network-keys").exists()
    assert rig.errors.reports == []
    assert not (rig.backup / JOURNAL_FILE).exists()
    assert not rig.gate.is_held()


@pytest.mark.asyncio
async def test_use_the_saved_name_that_fails_puts_the_data_back_and_leaves_the_radio_stopped(tmp_path: Path) -> None:
    rig = _Rig(tmp_path)
    await _hand_edit(rig)
    before = rig.storage_files()
    rig.radio.refuse_name = "Lab-Net-5"

    await rig.switch.use_saved_name_and_start("Lab-Net-5")
    view = await rig.finish()

    assert (view.result, view.tone, view.headline) == (
        "rolled_back",
        "error",
        "The mesh radio did not start as Lab-Net-5",
    )
    assert view.detail == (
        "The mesh radio did not start as Lab-Net-5. It stopped within seconds each time it started. The gateway put "
        "its saved network data for Lab-Net-3 back and left the mesh radio stopped."
    )
    assert [s.id for s in view.steps][-2:] == ["undo_stop", "undo_restore"]
    assert rig.radio.status == "exited", "stopped, not looping"
    assert rig.storage_files() == before
    assert rig.errors.codes() == [ERROR_CODE_RECOVERY_FAILED]
    assert not rig.gate.is_held()


@pytest.mark.asyncio
async def test_use_the_saved_name_whose_data_cannot_go_back_names_the_backup(tmp_path: Path) -> None:
    rig = _Rig(tmp_path)
    await _hand_edit(rig)
    rig.radio.refuse_name = "Lab-Net-5"
    rig.storage.restore_error = "disk full"

    await rig.switch.use_saved_name_and_start("Lab-Net-5")
    view = await rig.finish()

    assert view.result == "restore_failed"
    assert f"The backup is on the gateway in {rig.backup / BACKUP_FOLDER}." in (view.detail or "")
    assert rig.radio.status == "exited"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("setup", "name", "refusal"),
    [
        ("running", "Lab-Net-3", "is running"),
        ("unreadable", "Lab Net 5", "not a name the mesh radio can start with"),
        ("no_br_info", "Lab-Net-5", "does not belong to another name"),
        ("edited_again", "Lab-Net-5", "no longer Lab-Net-5"),
    ],
)
async def test_use_the_saved_name_is_refused_when_it_does_not_apply(
    tmp_path: Path, setup: str, name: str, refusal: str
) -> None:
    rig = _Rig(tmp_path)
    if setup == "running":
        await _hand_edit(rig, CONF.replace("size = MEDIUM", "size = LARGE"), restart=False)
        rig.radio.write_stored_name("Lab-Net-2")
    elif setup == "unreadable":
        await _hand_edit(rig, CONF.replace("Lab-Net-3", "Lab Net 5"))
    elif setup == "no_br_info":
        await _hand_edit(rig)
        (rig.storage_dir / "br-info").unlink()
    else:
        await _hand_edit(rig)
        (rig.config / "wsbrd.conf").write_bytes(CONF.replace("Lab-Net-3", "Lab-Net-6").encode())

    with pytest.raises(WisunPreconditionError, match=refusal):
        await rig.switch.use_saved_name_and_start(name)

    assert rig.operations.current() is None
    assert not rig.gate.is_held()
    assert rig.radio.stops == (1 if setup != "running" else 0), "only the hand edit's restart stopped it"


@pytest.mark.asyncio
async def test_put_the_stored_name_back_saves_it_and_starts_without_clearing(tmp_path: Path) -> None:
    rig = _Rig(tmp_path)
    await _hand_edit(rig)
    before = rig.storage_files()

    first = await rig.switch.restore_stored_name_and_start("Lab-Net-3")

    assert (first.kind, first.name) == ("restore_stored_name", "Lab-Net-3")
    assert [s.id for s in first.steps] == ["stop", "put_back", "start", "check"]
    view = await rig.finish()
    assert (view.result, view.tone, view.headline) == ("applied", "success", "The mesh radio started with Lab-Net-3")
    assert view.detail == (
        "The saved name is Lab-Net-3 again and the mesh radio is running. Devices reconnect without logging in again."
    )
    assert view.steps[1].label == "Put Lab-Net-3 back in the gateway settings (backup kept)"
    assert rig.conf_text() == CONF
    assert rig.storage_files() == before, "nothing cleared"
    assert rig.radio.running_name == "Lab-Net-3"
    assert len(_backups(rig)) == 1
    assert (rig.backup / _backups(rig)[0]).read_bytes().decode() == HAND_EDITED
    assert not rig.gate.is_held()


@pytest.mark.asyncio
async def test_put_back_writes_a_stored_name_with_any_bytes_exactly(tmp_path: Path) -> None:
    """A name stored as ``Lab\\x20Net\\x203`` goes back escaped, so wsbrd reads the same bytes."""
    rig = _Rig(tmp_path)
    rig.radio.write_stored_name("Lab Net 3")
    await _hand_edit(rig, CONF.replace("Lab-Net-3", "Lab Net 5"))

    await rig.switch.restore_stored_name_and_start("Lab Net 3")
    view = await rig.finish()

    assert view.result == "applied"
    assert "network_name = Lab\\x20Net\\x203  # set at deploy" in rig.conf_text()
    assert rig.radio.running_name == "Lab Net 3"


@pytest.mark.asyncio
async def test_put_back_stops_a_running_radio_first(tmp_path: Path) -> None:
    """A name wsbrd cannot read, saved while it runs: it would not start again, so put the name back now."""
    rig = _Rig(tmp_path)
    await _hand_edit(rig, CONF.replace("Lab-Net-3", "Lab Net 5"), restart=False)
    assert rig.radio.status == "running"

    await rig.switch.restore_stored_name_and_start("Lab-Net-3")
    view = await rig.finish()

    assert view.result == "applied"
    assert rig.radio.stops == 1
    assert rig.conf_text() == CONF


@pytest.mark.asyncio
async def test_put_back_that_does_not_start_reports_it_and_keeps_the_matching_pair(tmp_path: Path) -> None:
    rig = _Rig(tmp_path)
    await _hand_edit(rig)
    rig.radio.refuse_name = "Lab-Net-3"

    await rig.switch.restore_stored_name_and_start("Lab-Net-3")
    view = await rig.finish()

    assert (view.result, view.headline) == ("failed", "The mesh radio did not start with Lab-Net-3")
    assert view.detail == (
        "The saved name is Lab-Net-3 again, matching its saved network data, but the mesh radio did not start. It "
        "stopped within seconds each time it started. This is not a setting this page can fix. Check the radio "
        "hardware, or contact support."
    )
    assert rig.conf_text() == CONF
    assert rig.errors.codes() == [ERROR_CODE_RECOVERY_FAILED]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("setup", "name", "refusal"),
    [
        ("no_br_info", "Lab-Net-3", "no saved network data with a name"),
        ("other_stored", "Lab-Net-3", "no longer belongs to Lab-Net-3"),
        ("already", "Lab-Net-3", "already Lab-Net-3"),
    ],
)
async def test_put_back_is_refused_when_it_does_not_apply(tmp_path: Path, setup: str, name: str, refusal: str) -> None:
    rig = _Rig(tmp_path)
    if setup == "no_br_info":
        await _hand_edit(rig)
        (rig.storage_dir / "br-info").unlink()
    elif setup == "other_stored":
        await _hand_edit(rig)
        rig.radio.write_stored_name("Lab-Net-2")

    with pytest.raises(WisunPreconditionError, match=refusal):
        await rig.switch.restore_stored_name_and_start(name)
    assert not rig.gate.is_held()
    assert _backups(rig) == []


@pytest.mark.asyncio
async def test_a_recovery_is_refused_while_the_gate_is_held(tmp_path: Path) -> None:
    rig = _Rig(tmp_path)
    await _hand_edit(rig)
    async with rig.gate.hold("a network size change"):
        with pytest.raises(WsbrdBusyError, match="a network size change"):
            await rig.switch.restore_stored_name_and_start("Lab-Net-3")


@pytest.mark.asyncio
async def test_a_recovery_cut_off_by_a_restart_is_reported_as_one(tmp_path: Path) -> None:
    rig = _Rig(tmp_path)
    rig.journal.save(
        {"kind": "use_saved_name", "jobId": None, "step": "clear", "oldName": "Lab-Net-3", "newName": "Lab-Net-5"}
    )

    await rig.switch.resolve_interrupted()

    report = rig.errors.reports[0]
    assert report["error_code"] == ERROR_CODE_SWITCH_INTERRUPTED
    assert report["message"] == (
        "A mesh radio recovery was interrupted. The gateway server stopped partway through starting the mesh radio "
        "with Lab-Net-5 (it was clearing the gateway's saved network data). Check the card for the mesh radio's state "
        "now; its notice says what to do."
    )
    assert not (rig.backup / JOURNAL_FILE).exists()
