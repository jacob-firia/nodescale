# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for the Wi-SUN card's background operations.

Each test runs the real file reader and writer on ``tmp_path`` and the
mock-mode radio, which starts the way wsbrd does: it refuses storage saved
under another name and, when told, a size. The test clock makes the 45 s
check instant.
"""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING, Any, Optional

import pytest

from src.core.gateway.exceptions import WisunPreconditionError, WsbrdBusyError, WsbrdWriteError
from src.core.gateway.use_cases.services.wisun_operations import (
    ERROR_CODE_FAILED,
    ERROR_CODE_UNDONE,
    Operation,
    Step,
    WisunOperations,
)
from src.core.gateway.use_cases.services.wsbrd_gate import WsbrdGate
from src.core.gateway.use_cases.services.wsbrd_radio_check import RadioCheck
from src.core.shared.clock import TestClock, reset_clock, set_clock
from src.infrastructure.providers.gateway.wsbrd_config_writer import WsbrdConfigWriter
from src.infrastructure.providers.gateway.wsbrd_files import WsbrdFileReader
from src.infrastructure.rcp.fake_wsbrd_radio import FakeWsbrdRadio

if TYPE_CHECKING:
    from collections.abc import Awaitable, Iterator
    from pathlib import Path

    from src.core.gateway.use_cases.schemas.gateway_schemas import WisunOperationView

pytestmark = pytest.mark.unit

CONF = "# site config\r\nnetwork_name = Lab-Net-3\r\nsize = MEDIUM # set at deploy\r\ndomain = NA\r\n"


class _Spawner:
    def __init__(self) -> None:
        self.tasks: list[asyncio.Task[Any]] = []

    def spawn(self, coro: Awaitable[Any], *, name: str) -> asyncio.Task[Any]:
        task = asyncio.ensure_future(coro)
        task.set_name(name)
        self.tasks.append(task)
        return task


class _Errors:
    def __init__(self) -> None:
        self.reports: list[dict[str, Any]] = []

    def report(self, **kwargs: Any) -> None:
        self.reports.append(kwargs)


class _Rig:
    """Everything one test needs, on real files in ``tmp_path``."""

    def __init__(self, tmp_path: Path, **ops_kwargs: Any) -> None:
        self.config = tmp_path / "config"
        self.storage = tmp_path / "storage"
        self.backup = tmp_path / "backup"
        for folder in (self.config, self.storage, self.backup):
            folder.mkdir()
        (self.config / "wsbrd.conf").write_bytes(CONF.encode())
        self.files = WsbrdFileReader(self.config, self.storage)
        self.writer = ops_kwargs.pop("writer", None) or WsbrdConfigWriter(self.config, self.backup)
        self.radio = FakeWsbrdRadio(self.files, self.storage)
        self.radio.start_from_config()
        self.gate = WsbrdGate()
        self.spawner = _Spawner()
        self.errors = _Errors()
        self.restarts = 0
        self.ops = WisunOperations(
            gate=self.gate,
            files=self.files,
            writer=self.writer,
            radio=self.radio,
            read_running=self.radio.read_running,
            spawner=self.spawner,
            error_reporter=self.errors,
            on_radio_restarted=self._restarted,
            **ops_kwargs,
        )

    def _restarted(self) -> None:
        self.restarts += 1

    def conf_text(self) -> str:
        return (self.config / "wsbrd.conf").read_bytes().decode()

    async def finish(self) -> WisunOperationView:
        await asyncio.wait({self.spawner.tasks[-1]})
        view = self.ops.current()
        assert view is not None
        return view


@pytest.fixture(autouse=True)
def clock() -> Iterator[TestClock]:
    test_clock = TestClock(auto_advance_sleep=True)
    set_clock(test_clock)
    yield test_clock
    reset_clock()


def _states(view: WisunOperationView) -> dict[str, str]:
    return {s.id: s.state for s in view.steps}


# ── Size change ──────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_a_size_change_saves_restarts_and_checks(tmp_path: Path) -> None:
    rig = _Rig(tmp_path)

    first = await rig.ops.start_size_change("LARGE")

    assert first is not None
    assert first.kind == "size_change"
    assert first.result is None
    assert [s.id for s in first.steps] == ["save", "restart", "check"]
    assert rig.gate.holder == "a network size change"

    view = await rig.finish()
    assert view.result == "applied"
    assert view.tone == "success"
    assert view.headline == "Network size changed to Large"
    assert view.detail == "Devices reconnect on their own. Update device firmware to match."
    assert view.progress == 100
    assert view.step is None
    assert _states(view) == {"save": "done", "restart": "done", "check": "done"}
    assert view.steps[0].label == "Saved Large in the gateway settings (backup kept)"
    # One line changed; comments, CRLF and the rest kept.
    assert rig.conf_text() == CONF.replace("size = MEDIUM", "size = LARGE")
    backups = list(rig.backup.glob("wsbrd.conf.*.bak"))
    assert len(backups) == 1
    assert backups[0].read_bytes() == CONF.encode()
    assert rig.radio.running_size == "LARGE"
    assert not rig.gate.is_held()
    assert rig.restarts == 1
    assert rig.errors.reports == []


@pytest.mark.asyncio
async def test_a_failed_start_is_undone(tmp_path: Path) -> None:
    rig = _Rig(tmp_path)
    rig.radio.refuse_size = "LARGE"

    await rig.ops.start_size_change("LARGE")
    view = await rig.finish()

    assert view.result == "rolled_back"
    assert view.tone == "warning"
    assert view.headline == "The size change did not work, so it was undone"
    assert view.detail is not None
    assert "did not start with Large" in view.detail
    assert view.detail.endswith("The mesh is using Medium.")
    assert _states(view) == {
        "save": "done",
        "restart": "done",
        "check": "failed",
        "undo_save": "done",
        "undo_restart": "done",
        "undo_check": "done",
    }
    assert rig.conf_text() == CONF
    assert rig.radio.running_size == "MEDIUM"
    assert not rig.gate.is_held()
    assert rig.restarts == 2
    assert [r["error_code"] for r in rig.errors.reports] == [ERROR_CODE_UNDONE]


@pytest.mark.asyncio
async def test_a_stopped_radio_is_started_on_the_new_size(tmp_path: Path) -> None:
    rig = _Rig(tmp_path)
    await rig.radio.stop()

    first = await rig.ops.start_size_change("SMALL")
    assert first is not None
    assert first.steps[1].label == "Starting the mesh radio"
    view = await rig.finish()

    assert view.result == "applied"
    assert rig.radio.status == "running"
    assert rig.radio.running_size == "SMALL"


@pytest.mark.asyncio
async def test_a_stopped_radio_is_left_stopped_when_the_change_is_undone(tmp_path: Path) -> None:
    rig = _Rig(tmp_path)
    await rig.radio.stop()
    rig.radio.refuse_size = "SMALL"

    await rig.ops.start_size_change("SMALL")
    view = await rig.finish()

    assert view.result == "rolled_back"
    assert view.detail is not None
    assert "stopped the radio again, as it was before" in view.detail
    assert _states(view)["undo_stop"] == "done"
    assert rig.conf_text() == CONF
    assert rig.radio.status == "exited"


@pytest.mark.asyncio
async def test_an_undo_that_does_not_come_up_is_rollback_failed(tmp_path: Path) -> None:
    async def never_comes_up(*_: object) -> RadioCheck:
        return RadioCheck("no_dbus")

    rig = _Rig(tmp_path, check=never_comes_up)

    await rig.ops.start_size_change("LARGE")
    view = await rig.finish()

    assert view.result == "rollback_failed"
    assert view.tone == "error"
    assert view.headline == "The size change did not work, and the mesh radio is not running"
    assert rig.conf_text() == CONF
    assert _states(view)["undo_check"] == "failed"
    assert [r["error_code"] for r in rig.errors.reports] == [ERROR_CODE_FAILED]


class _WriterThatCannotRestore(WsbrdConfigWriter):
    def __init__(self, *args: Any) -> None:
        super().__init__(*args)
        self.writes = 0

    def write_config(self, text: str) -> None:
        self.writes += 1
        if self.writes > 1:
            raise WsbrdWriteError("Could not write wsbrd.conf: [Errno 30] Read-only file system")
        super().write_config(text)


@pytest.mark.asyncio
async def test_a_backup_that_cannot_be_put_back_is_restore_failed(tmp_path: Path) -> None:
    writer = _WriterThatCannotRestore(tmp_path / "config", tmp_path / "backup")
    rig = _Rig(tmp_path, writer=writer)
    rig.radio.refuse_size = "LARGE"

    await rig.ops.start_size_change("LARGE")
    view = await rig.finish()

    assert view.result == "restore_failed"
    assert view.detail is not None
    backup = next(rig.backup.glob("wsbrd.conf.*.bak")).name
    assert backup in view.detail
    assert "still say Large" in view.detail
    assert _states(view)["undo_save"] == "failed"
    assert not rig.gate.is_held()


class _WriterThatCannotWrite(WsbrdConfigWriter):
    def write_config(self, text: str) -> None:
        del text
        raise WsbrdWriteError("Could not write wsbrd.conf: [Errno 28] No space left on device")


@pytest.mark.asyncio
async def test_a_write_that_fails_changes_nothing(tmp_path: Path) -> None:
    rig = _Rig(tmp_path, writer=_WriterThatCannotWrite(tmp_path / "config", tmp_path / "backup"))
    started_at = rig.radio.started_at

    await rig.ops.start_size_change("LARGE")
    view = await rig.finish()

    assert view.result == "failed"
    assert view.headline == "The size was not changed"
    assert view.error is not None
    assert "No space left" in view.error
    assert _states(view) == {"save": "failed", "restart": "pending", "check": "pending"}
    assert rig.conf_text() == CONF
    assert rig.radio.started_at == started_at
    assert rig.restarts == 0


@pytest.mark.asyncio
async def test_the_size_already_saved_and_in_use_is_nothing_to_do(tmp_path: Path) -> None:
    rig = _Rig(tmp_path)
    assert await rig.ops.start_size_change("MEDIUM") is None
    assert not rig.gate.is_held()
    assert rig.spawner.tasks == []
    assert not list(rig.backup.iterdir())


@pytest.mark.asyncio
async def test_a_saved_size_not_yet_in_use_is_applied(tmp_path: Path) -> None:
    """The file says LARGE (a hand edit), the radio runs MEDIUM: picking LARGE restarts it."""
    rig = _Rig(tmp_path)
    (rig.config / "wsbrd.conf").write_text("network_name = Lab-Net-3\nsize = LARGE\n")

    assert await rig.ops.start_size_change("LARGE") is not None
    view = await rig.finish()
    assert view.result == "applied"
    assert rig.radio.running_size == "LARGE"


@pytest.mark.asyncio
async def test_a_size_not_offered_is_refused(tmp_path: Path) -> None:
    rig = _Rig(tmp_path)
    with pytest.raises(WisunPreconditionError):
        await rig.ops.start_size_change("XLARGE")
    assert not rig.gate.is_held()


@pytest.mark.asyncio
async def test_a_held_gate_refuses_and_changes_nothing(tmp_path: Path) -> None:
    rig = _Rig(tmp_path)
    hold = await rig.gate.acquire("an RCP network reset")

    with pytest.raises(WsbrdBusyError, match="an RCP network reset"):
        await rig.ops.start_size_change("LARGE")

    assert rig.conf_text() == CONF
    assert rig.gate.holder == "an RCP network reset"
    hold.release()


@pytest.mark.asyncio
async def test_a_second_operation_is_refused_while_one_runs(tmp_path: Path) -> None:
    rig = _Rig(tmp_path)
    await rig.ops.start_size_change("LARGE")
    with pytest.raises(WsbrdBusyError, match="a network size change"):
        await rig.ops.restart_radio()
    await rig.finish()


@pytest.mark.asyncio
async def test_a_folder_it_cannot_write_is_refused_before_anything_changes(tmp_path: Path) -> None:
    rig = _Rig(tmp_path)
    rig.backup.rmdir()
    with pytest.raises(WisunPreconditionError, match="setup_part2.sh"):
        await rig.ops.start_size_change("LARGE")
    assert rig.conf_text() == CONF
    assert not rig.gate.is_held()


@pytest.mark.asyncio
async def test_storage_under_another_name_is_refused(tmp_path: Path) -> None:
    rig = _Rig(tmp_path)
    rig.radio.write_stored_name("Lab-Net-9")
    with pytest.raises(WisunPreconditionError, match="Lab-Net-9"):
        await rig.ops.start_size_change("LARGE")
    assert not rig.gate.is_held()


@pytest.mark.asyncio
async def test_a_name_changed_by_hand_is_refused(tmp_path: Path) -> None:
    """Running Lab-Net-3, file says Lab-Net-5, storage not yet rewritten: a restart would loop."""
    rig = _Rig(tmp_path)
    (rig.config / "wsbrd.conf").write_text("network_name = Lab-Net-5\nsize = MEDIUM\n")
    rig.radio.write_stored_name(None)
    with pytest.raises(WisunPreconditionError, match="changed outside this page"):
        await rig.ops.start_size_change("LARGE")


@pytest.mark.asyncio
async def test_a_name_the_radio_refuses_is_refused(tmp_path: Path) -> None:
    rig = _Rig(tmp_path)
    (rig.config / "wsbrd.conf").write_text("network_name = Lab Net 3\nsize = MEDIUM\n")
    with pytest.raises(WisunPreconditionError, match="name"):
        await rig.ops.start_size_change("LARGE")


@pytest.mark.asyncio
async def test_an_unreadable_radio_is_refused(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    rig = _Rig(tmp_path)

    async def unreadable() -> Optional[object]:
        return None

    monkeypatch.setattr(rig.radio, "inspect", unreadable)
    with pytest.raises(WisunPreconditionError, match="cannot read the mesh radio"):
        await rig.ops.start_size_change("LARGE")


# ── Start and restart ────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_start_starts_a_stopped_radio(tmp_path: Path) -> None:
    rig = _Rig(tmp_path)
    await rig.radio.stop()

    first = await rig.ops.start_radio()
    assert first is not None
    assert first.kind == "radio_start"
    view = await rig.finish()

    assert view.result == "applied"
    assert view.headline == "Mesh radio started"
    assert rig.radio.status == "running"
    assert rig.restarts == 1


@pytest.mark.asyncio
async def test_start_refuses_a_running_radio(tmp_path: Path) -> None:
    rig = _Rig(tmp_path)
    with pytest.raises(WisunPreconditionError, match="already running"):
        await rig.ops.start_radio()
    assert not rig.gate.is_held()


@pytest.mark.asyncio
async def test_restart_applies_a_size_edited_by_hand(tmp_path: Path) -> None:
    rig = _Rig(tmp_path)
    (rig.config / "wsbrd.conf").write_text("network_name = Lab-Net-3\nsize = SMALL\n")

    await rig.ops.restart_radio()
    view = await rig.finish()

    assert view.result == "applied"
    assert view.headline == "Mesh radio restarted"
    assert view.detail is not None
    assert view.detail.startswith("The mesh is using Small.")
    assert rig.radio.running_size == "SMALL"


@pytest.mark.asyncio
async def test_a_failed_step_shows_failed_while_the_undo_runs(tmp_path: Path) -> None:
    # The page shows the steps live; a check that failed must not still look
    # in progress while the gateway puts the old size back.
    seen: list[dict[str, str]] = []
    rig: Optional[_Rig] = None

    async def check(radio: Any, read_running: Any, size: str) -> RadioCheck:
        assert rig is not None
        view = rig.ops.current()
        assert view is not None
        seen.append(_states(view))
        if size == "LARGE":
            return RadioCheck(outcome="exited", running_size=None, exit_code=1, restart_count=0)
        return RadioCheck(outcome="ready", running_size=size, exit_code=None, restart_count=0)

    rig = _Rig(tmp_path, check=check)
    await rig.ops.start_size_change("LARGE")
    await rig.finish()

    assert seen[-1] == {
        "save": "done",
        "restart": "done",
        "check": "failed",
        "undo_save": "done",
        "undo_restart": "done",
        "undo_check": "active",
    }


@pytest.mark.asyncio
async def test_the_reason_reads_as_its_own_sentence(tmp_path: Path) -> None:
    rig = _Rig(tmp_path)
    rig.radio.refuse_size = "LARGE"

    await rig.ops.start_size_change("LARGE")
    view = await rig.finish()

    assert view.detail is not None
    assert view.detail.startswith("The mesh radio did not start with Large. It stopped within seconds")


@pytest.mark.asyncio
async def test_a_restart_that_fails_is_reported_and_not_undone(tmp_path: Path) -> None:
    rig = _Rig(tmp_path)
    (rig.config / "wsbrd.conf").write_text("network_name = Lab-Net-3\nsize = SMALL\n")
    rig.radio.refuse_size = "SMALL"

    await rig.ops.restart_radio()
    view = await rig.finish()

    assert view.result == "failed"
    assert view.headline == "The mesh radio did not restart properly"
    assert view.detail is not None
    assert "stopped within seconds each time" in view.detail
    # A hand edit is the operator's file: nothing is written back.
    assert rig.conf_text() == "network_name = Lab-Net-3\nsize = SMALL\n"
    assert not list(rig.backup.iterdir())
    assert [r["error_code"] for r in rig.errors.reports] == [ERROR_CODE_FAILED]


# ── Jobs run for another service ─────────────────────────────────────────


@pytest.mark.asyncio
async def test_launch_shows_another_services_job_and_leaves_its_hold_alone(tmp_path: Path) -> None:
    """A rename's switch runs under the rename's own hold; the page follows it here like any other."""
    rig = _Rig(tmp_path)
    hold = await rig.gate.acquire("a network rename")
    op = Operation(kind="size_change", steps=[Step("one", "Doing one", "Did one")])

    async def job() -> None:
        op.begin("one")
        op.complete("one")
        op.finish("applied", "Done", "All done.", tone="warning")

    first = rig.ops.launch(op, job(), hold=None)

    assert first.id == op.id
    view = await rig.finish()
    assert view.result == "applied"
    assert view.tone == "warning", "a result may say success with a caveat"
    assert rig.gate.holder == "a network rename", "the caller still owns its hold"
    hold.release()


@pytest.mark.asyncio
async def test_launch_releases_a_hold_it_is_given(tmp_path: Path) -> None:
    rig = _Rig(tmp_path)
    hold = await rig.gate.acquire("a mesh radio recovery")
    op = Operation(kind="radio_start", steps=[Step("one", "Doing one", "Did one")])

    async def job() -> None:
        op.finish("applied", "Done", "All done.")

    rig.ops.launch(op, job(), hold=hold)

    view = await rig.finish()
    assert view.tone == "success"
    assert not rig.gate.is_held()


# ── Shutdown ─────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_stop_interrupts_a_running_job_and_frees_the_gate(tmp_path: Path) -> None:
    release = asyncio.Event()

    async def slow_check(*_: object) -> RadioCheck:
        await release.wait()
        return RadioCheck("ready")

    rig = _Rig(tmp_path, check=slow_check)
    await rig.ops.start_size_change("LARGE")
    await asyncio.sleep(0)
    assert rig.gate.is_held()

    await rig.ops.stop()

    view = rig.ops.current()
    assert view is not None
    assert view.result == "failed"
    assert view.headline == "The change was interrupted"
    assert not rig.gate.is_held()
