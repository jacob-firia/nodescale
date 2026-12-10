# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Change the network size, start or restart the mesh radio, in the background.

wsbrd is the mesh radio. These operations stop it, rewrite its config or start
it, then wait to see it come up, and an undo can double that: a size change
that fails takes 60-120 s. The cloud proxy cuts every request at 30 s, so the
HTTP request only checks and starts the work; the work runs as a supervised
background task and the page follows it through ``current()``, which
``GET /api/v1/gateway/meshes/{radio}/network`` returns as ``operation``.

Each ``start_*`` method:

1. takes the wsbrd gate, or raises ``WsbrdBusyError`` (409) -- nothing else
   may touch wsbrd until the job ends, and the job releases it however it
   ends;
2. checks everything it can before changing anything, raising
   ``WisunPreconditionError`` (409) with text for the operator, or returns
   None when there is nothing to do (200);
3. starts the job and returns its first snapshot (202).

**Size change.** Back up wsbrd.conf, write the edited file, restart the radio
(or start it, if it was stopped: the change is then also how it starts), and
check it came up on the new size (``check_radio_comes_up``). On any failure
after the write, undo: write the backup's text back, then restart and check
the old size -- or, if the radio was stopped before, stop it again, as it was.
Results: ``applied``; ``rolled_back`` (the old size is in use again);
``rollback_failed`` (the old file is back, but the radio did not come up on
it); ``restore_failed`` (the old file could not be written back -- the text
names the backup); ``failed`` (the backup or the write failed, so nothing
changed). Nothing is stored about it: after a gateway-server restart the
card's live facts say where things stand.

**Start and restart.** Start a stopped radio, or restart a running one, on
the config as it is, and check it comes up on the saved size; a restart is
how a size edited by hand takes effect. The config is the operator's, so
there is nothing to undo: ``applied`` or ``failed``.

Every start or restart tells Ring 3 (the automatic wsbrd restart) that wsbrd
was just restarted, so it holds off for the mesh's re-form as it does after
an operator's RCP reset.

File reads and writes run off the event loop: an SD card can stall, and every
write is flushed to disk.
"""

from __future__ import annotations

import asyncio
import logging
import uuid
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Literal, Optional

from src.core.gateway.exceptions import RadioControlError, WisunPreconditionError, WsbrdWriteError
from src.core.gateway.rules.build_wisun_network_view import OFFERED_SIZES, size_word
from src.core.gateway.rules.wsbrd_conf import WISUN_SIZES, normalize_size, parse_br_info, parse_wsbrd_conf
from src.core.gateway.rules.wsbrd_size_edit import SizeEditError, set_wsbrd_size
from src.core.gateway.use_cases.schemas.gateway_schemas import (
    WisunOperationKind,
    WisunOperationResult,
    WisunOperationStep,
    WisunOperationTone,
    WisunOperationView,
)
from src.core.gateway.use_cases.services.wisun_reporting import ERROR_COMPONENT, SEVERITY_HIGH, SEVERITY_MEDIUM
from src.core.gateway.use_cases.services.wsbrd_radio_check import RadioCheck, check_radio_comes_up
from src.core.shared.clock import now

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable, Coroutine
    from datetime import datetime

    from src.core.gateway.ports import (
        RunningWisunValues,
        WsbrdConfigWriterPort,
        WsbrdFilesPort,
        WsbrdRadioControlPort,
    )
    from src.core.gateway.rules.wsbrd_conf import WsbrdConf
    from src.core.gateway.use_cases.services.wsbrd_gate import WsbrdGate, WsbrdGateHold
    from src.core.shared.ports import ErrorReportingPort, TaskSpawnerPort

log = logging.getLogger(__name__)

#: Recorded once when an operation ends without its change in use and the
#: mesh is not back as it was (failed, rollback_failed, restore_failed).
ERROR_CODE_FAILED = "wisun.operation_failed"

#: Recorded once when a size change failed and was undone (rolled_back).
ERROR_CODE_UNDONE = "wisun.change_undone"

# Kinds started here; a rename's switch runs under the rename's own hold.
_GATE_HOLDER: dict[WisunOperationKind, str] = {
    "size_change": "a network size change",
    "radio_start": "a mesh radio start",
    "radio_restart": "a mesh radio restart",
}

StepState = Literal["pending", "active", "done", "failed"]

_RESULT_TONE: dict[WisunOperationResult, WisunOperationTone] = {
    "applied": "success",
    "rolled_back": "warning",
    "rollback_failed": "error",
    "restore_failed": "error",
    "failed": "error",
}


@dataclass
class Step:
    """One step of an operation: the text while it runs, and once done."""

    id: str
    doing: str
    done: str
    state: StepState = "pending"

    def view(self) -> WisunOperationStep:
        label = self.done if self.state == "done" else self.doing
        return WisunOperationStep(id=self.id, label=label, state=self.state)


@dataclass
class Operation:
    """The live state of one operation; ``view()`` is what the page reads."""

    kind: WisunOperationKind
    steps: list[Step]
    #: The network name it moves the radio to, when it moves it to one.
    name: Optional[str] = None
    id: str = field(default_factory=lambda: uuid.uuid4().hex)
    started_at: datetime = field(default_factory=now)
    finished_at: Optional[datetime] = None
    result: Optional[WisunOperationResult] = None
    headline: Optional[str] = None
    detail: Optional[str] = None
    error: Optional[str] = None
    tone: Optional[WisunOperationTone] = None

    def step(self, step_id: str) -> Step:
        return next(s for s in self.steps if s.id == step_id)

    def begin(self, step_id: str) -> None:
        self.step(step_id).state = "active"

    def complete(self, step_id: str) -> None:
        self.step(step_id).state = "done"

    def fail_active(self) -> None:
        for s in self.steps:
            if s.state == "active":
                s.state = "failed"

    def add(self, *steps: Step) -> None:
        self.steps.extend(steps)

    def finish(
        self,
        result: WisunOperationResult,
        headline: str,
        detail: str,
        error: Optional[str] = None,
        *,
        tone: Optional[WisunOperationTone] = None,
    ) -> None:
        """End the operation. ``tone`` overrides the result's own, e.g. a success with a caveat."""
        self.fail_active()
        self.result = result
        self.tone = tone
        self.headline = headline
        self.detail = detail
        self.error = error
        self.finished_at = now()

    @property
    def finished(self) -> bool:
        return self.result is not None

    def view(self) -> WisunOperationView:
        active = next((s.id for s in self.steps if s.state == "active"), None)
        done = sum(1 for s in self.steps if s.state == "done")
        progress = 100 if self.finished else round(100 * done / max(len(self.steps), 1))
        return WisunOperationView(
            id=self.id,
            kind=self.kind,
            name=self.name,
            step=None if self.finished else active,
            steps=[s.view() for s in self.steps],
            progress=progress,
            started_at=self.started_at,
            finished_at=self.finished_at,
            result=self.result,
            tone=(self.tone or _RESULT_TONE[self.result]) if self.result is not None else None,
            headline=self.headline,
            detail=self.detail,
            error=self.error,
        )


@dataclass(frozen=True)
class _Plan:
    """What preflight found, for the job to act on."""

    text: str
    conf: WsbrdConf
    was_running: bool


# An operation ready to show, and the job that will run it.
_Prepared = tuple[Operation, "Coroutine[Any, Any, None]"]


class WisunOperations:
    """Runs the Wi-SUN card's size change, radio start and radio restart, one at a time."""

    def __init__(
        self,
        *,
        gate: WsbrdGate,
        files: WsbrdFilesPort,
        writer: WsbrdConfigWriterPort,
        radio: WsbrdRadioControlPort,
        read_running: Callable[[], Awaitable[Optional[RunningWisunValues]]],
        spawner: TaskSpawnerPort,
        error_reporter: Optional[ErrorReportingPort] = None,
        on_radio_restarted: Optional[Callable[[], None]] = None,
        check: Callable[..., Awaitable[RadioCheck]] = check_radio_comes_up,
    ) -> None:
        self._gate = gate
        self._files = files
        self._writer = writer
        self._radio = radio
        self._read_running = read_running
        self._spawner = spawner
        self._errors = error_reporter
        self._on_radio_restarted = on_radio_restarted
        self._check = check
        self._operation: Optional[Operation] = None
        self._task: Optional[asyncio.Future[None]] = None

    # ── What the page reads ──────────────────────────────────────────────

    def current(self) -> Optional[WisunOperationView]:
        """The running operation, or the last one to finish; None before the first."""
        return self._operation.view() if self._operation is not None else None

    # ── Starting operations ──────────────────────────────────────────────

    async def start_size_change(self, size: str) -> Optional[WisunOperationView]:
        """Check, then change the network size in the background.

        Args:
            size: One of ``OFFERED_SIZES``.

        Returns:
            The operation's first snapshot, or None when the network already
            has that size saved and in use.

        Raises:
            WsbrdBusyError: Another operation on wsbrd is running.
            WisunPreconditionError: Something stands in the way; nothing changed.
        """
        if size not in OFFERED_SIZES:
            raise WisunPreconditionError(f"{size} is not a size this page offers.")
        return await self._run_held("size_change", lambda: self._prepare_size_change(size))

    async def start_radio(self) -> Optional[WisunOperationView]:
        """Check, then start the stopped radio in the background.

        Raises:
            WsbrdBusyError: Another operation on wsbrd is running.
            WisunPreconditionError: The radio is not stopped, or would refuse to start.
        """
        return await self._run_held("radio_start", lambda: self._prepare_radio("radio_start"))

    async def restart_radio(self) -> Optional[WisunOperationView]:
        """Check, then restart the radio in the background, so it uses the saved size.

        Raises:
            WsbrdBusyError: Another operation on wsbrd is running.
            WisunPreconditionError: The radio would refuse to start.
        """
        return await self._run_held("radio_restart", lambda: self._prepare_radio("radio_restart"))

    async def _run_held(
        self,
        kind: WisunOperationKind,
        prepare: Callable[[], Awaitable[Optional[_Prepared]]],
    ) -> Optional[WisunOperationView]:
        """Take the gate, prepare under it, and launch the job; the gate is released on every other path."""
        hold = await self._gate.acquire(_GATE_HOLDER[kind])
        launched = False
        try:
            prepared = await prepare()
            if prepared is None:
                return None
            op, job = prepared
            view = self.launch(op, job, hold=hold)
            launched = True
            return view
        finally:
            # Once launched, the job owns the gate and releases it as it ends.
            if not launched:
                hold.release()

    def launch(
        self, op: Operation, job: Coroutine[Any, Any, None], *, hold: Optional[WsbrdGateHold]
    ) -> WisunOperationView:
        """Run ``job`` in the background as the operation the page follows; its first snapshot.

        For the operations here, and for another service's jobs on wsbrd (a
        rename's switch, the recovery of a radio that cannot start), so that
        the card follows them all the same way. The job finishes ``op``
        itself; if it raises, or is cancelled at shutdown, it is finished as
        failed. ``hold`` is released when the job ends; pass None when the
        caller owns the hold and releases it (a rename holds the gate from
        its first send to its end).
        """
        try:
            self._task = self._spawner.spawn(self._supervise(op, hold, job), name=f"wisun-{op.kind}")
        except BaseException:
            job.close()
            raise
        self._operation = op
        return op.view()

    async def _prepare_size_change(self, size: str) -> Optional[_Prepared]:
        plan = await self._preflight(for_write=True)
        running = await self._running_size()
        if plan.conf.size == size and (not plan.was_running or running == size):
            return None
        word = size_word(size)
        op = Operation(
            kind="size_change",
            steps=[
                Step(
                    "save",
                    f"Saving {word} in the gateway settings",
                    f"Saved {word} in the gateway settings (backup kept)",
                ),
                _restart_step(restart=plan.was_running),
                Step("check", f"Checking that the mesh is using {word}", f"The mesh is using {word}"),
            ],
        )
        return op, self._size_change(op, plan, size)

    async def _prepare_radio(self, kind: WisunOperationKind) -> _Prepared:
        plan = await self._preflight(for_write=False)
        if kind == "radio_start" and plan.was_running:
            raise WisunPreconditionError("The mesh radio is already running.")
        size = plan.conf.size
        if size is None:  # _preflight refuses a size wsbrd refuses; kept for the type.
            raise WisunPreconditionError("The saved network size is not one the mesh radio accepts.")
        restart = kind == "radio_restart"
        word = size_word(size)
        op = Operation(
            kind=kind,
            steps=[
                _restart_step(restart=restart),
                Step("check", f"Checking that the mesh is using {word}", f"The mesh is using {word}"),
            ],
        )
        return op, self._radio_job(op, size, restart=restart)

    async def _supervise(self, op: Operation, hold: Optional[WsbrdGateHold], job: Coroutine[Any, Any, None]) -> None:
        """Run the job; whatever happens, finish the operation and release the gate."""
        try:
            await job
        except Exception as e:
            log.exception("Wi-SUN %s stopped on an unexpected error", op.kind)
            if not op.finished:
                self._finish(
                    op,
                    "failed",
                    "The change stopped on an unexpected error",
                    "The gateway stopped partway through. Check the card for the mesh radio's state now.",
                    error=repr(e),
                )
        finally:
            if not op.finished:
                # Cancelled: gateway-server is shutting down.
                op.finish(
                    "failed",
                    "The change was interrupted",
                    "The gateway server stopped partway through. Check the card for the mesh radio's state now.",
                )
            if hold is not None:
                hold.release()

    async def stop(self) -> None:
        """Cancel a running job, for shutdown. The gate is released as it ends."""
        task = self._task
        if task is None or task.done():
            return
        task.cancel()
        await asyncio.wait({task})

    # ── Preflight ────────────────────────────────────────────────────────

    async def _preflight(self, *, for_write: bool) -> _Plan:
        """Everything that can be checked before changing anything; raises WisunPreconditionError."""
        if for_write:
            blocked = await asyncio.to_thread(self._writer.folders_not_writable)
            if blocked:
                folders = " and ".join(f"{name} folder" for name in blocked)
                raise WisunPreconditionError(
                    f"The gateway server cannot write to the radio's {folders}, so it cannot change the size. "
                    "Run the gateway setup script (setup_part2.sh) again to give it access."
                )
        read = await asyncio.to_thread(self._files.read_config)
        if read.status != "ok" or read.text is None:
            raise WisunPreconditionError(
                "The gateway server cannot read the radio's settings file, so it cannot change them safely."
            )
        conf = parse_wsbrd_conf(read.text)
        name_problems = [p for p in conf.problems if p.kind != "size_invalid"]
        if name_problems or conf.network_name is None:
            raise WisunPreconditionError(
                "The saved network name is not one the mesh radio accepts, so it could not start. "
                "Fix the name first; the notice on this card says how."
            )
        if not for_write and conf.size is None:
            raise WisunPreconditionError(
                "The saved network size is not one the mesh radio accepts, so it could not start. "
                "Pick a size on this card first."
            )
        stored = parse_br_info(await asyncio.to_thread(self._files.read_br_info))
        if stored is not None and stored != conf.network_name:
            raise WisunPreconditionError(
                f"The saved network name is {conf.network_name}, but the gateway's saved network data belongs "
                f"to {stored}, so the mesh radio would refuse to start. Resolve the name first; the notice on "
                "this card says how."
            )
        inspection = await self._radio.inspect()
        if inspection is None:
            raise WisunPreconditionError(
                "The gateway server cannot read the mesh radio's state, so it cannot restart it safely. "
                "Try again in a minute."
            )
        was_running = inspection.running
        if was_running:
            running = await self._read_running()
            if running is not None and running.network_name is not None and running.network_name != conf.network_name:
                raise WisunPreconditionError(
                    f"The network name was changed outside this page: the mesh is using {running.network_name} "
                    f"and the settings say {conf.network_name}. A restart would fail, so resolve the name first."
                )
        return _Plan(text=read.text, conf=conf, was_running=was_running)

    async def _running_size(self) -> Optional[str]:
        running = await self._read_running()
        return normalize_size(running.size) if running is not None and running.size else None

    # ── The jobs ─────────────────────────────────────────────────────────

    async def _size_change(self, op: Operation, plan: _Plan, size: str) -> None:
        word = size_word(size)
        previous = plan.conf.size
        old_word = size_word(previous) if previous in WISUN_SIZES else "the old size"

        op.begin("save")
        try:
            new_text = set_wsbrd_size(plan.text, size)
            backup = await asyncio.to_thread(self._writer.back_up_config, plan.text)
            await asyncio.to_thread(self._writer.write_config, new_text)
        except (SizeEditError, WsbrdWriteError) as e:
            self._finish(
                op,
                "failed",
                "The size was not changed",
                f"The gateway could not save {word} in its settings, so nothing was changed. The mesh is still "
                f"using {old_word}.",
                error=str(e),
            )
            return
        op.complete("save")

        failure = await self._bring_up(op, size, restart=plan.was_running)
        if failure is None:
            self._finish(
                op,
                "applied",
                f"Network size changed to {word}",
                "Devices reconnect on their own. Update device firmware to match.",
            )
            return
        await self._undo(op, plan, backup, word, old_word, previous, cause=failure)

    async def _undo(
        self,
        op: Operation,
        plan: _Plan,
        backup: str,
        word: str,
        old_word: str,
        previous: Optional[str],
        *,
        cause: str,
    ) -> None:
        """Put the old file back, then the radio as it was; finish with the result."""
        op.add(
            Step(
                "undo_save",
                f"Putting {old_word} back in the gateway settings",
                f"Put {old_word} back in the gateway settings",
            )
        )
        if plan.was_running:
            op.add(
                Step("undo_restart", "Restarting the mesh radio", "Restarted the mesh radio"),
                Step("undo_check", f"Checking that the mesh is using {old_word}", f"The mesh is using {old_word}"),
            )
        else:
            op.add(Step("undo_stop", "Stopping the mesh radio again", "Stopped the mesh radio again"))
        failed_to_start = f"The mesh radio did not start with {word}. {cause}"

        op.begin("undo_save")
        try:
            old_text = await asyncio.to_thread(self._writer.read_backup, backup)
            await asyncio.to_thread(self._writer.write_config, old_text)
        except WsbrdWriteError as e:
            self._finish(
                op,
                "restore_failed",
                "The size change did not work, and the old size could not be put back",
                f"{failed_to_start} The gateway could not put {old_word} back: its settings still say {word}. "
                f"The old settings are saved on the gateway as {backup}. Contact support.",
                error=f"{cause}; restoring: {e}",
            )
            return
        op.complete("undo_save")

        if not plan.was_running:
            op.begin("undo_stop")
            try:
                await self._radio.stop()
            except RadioControlError as e:
                self._finish(
                    op,
                    "rollback_failed",
                    "The size change did not work, and the mesh radio could not be stopped again",
                    f"{failed_to_start} The gateway put {old_word} back, but could not stop the radio as it was "
                    "before. Check the card for its state now.",
                    error=f"{cause}; stopping: {e}",
                )
                return
            op.complete("undo_stop")
            self._finish(
                op,
                "rolled_back",
                "The size change did not work, so it was undone",
                f"{failed_to_start} The gateway put {old_word} back and stopped the radio again, as it was before.",
                error=cause,
            )
            return

        undo_failure = await self._bring_up(op, previous, restart=True, step="undo_restart", check="undo_check")
        if undo_failure is None:
            self._finish(
                op,
                "rolled_back",
                "The size change did not work, so it was undone",
                f"{failed_to_start} The gateway put {old_word} back and restarted the radio. The mesh is using "
                f"{old_word}.",
                error=cause,
            )
            return
        self._finish(
            op,
            "rollback_failed",
            "The size change did not work, and the mesh radio is not running",
            f"{failed_to_start} The gateway put {old_word} back, but the radio did not start with it either. "
            f"{undo_failure} No device can reach the gateway until it does. Check the radio hardware, or contact "
            "support.",
            error=f"{cause}; undoing: {undo_failure}",
        )

    async def _radio_job(self, op: Operation, size: str, *, restart: bool) -> None:
        failure = await self._bring_up(op, size, restart=restart)
        verb = "restarted" if restart else "started"
        if failure is None:
            self._finish(
                op,
                "applied",
                f"Mesh radio {verb}",
                f"The mesh is using {size_word(size)}. Devices reconnect on their own, usually within a few "
                "seconds to about 20 minutes.",
            )
            return
        self._finish(
            op,
            "failed",
            f"The mesh radio did not {'restart' if restart else 'start'} properly",
            f"{failure} Check the card for the radio's state now.",
            error=failure,
        )

    async def _bring_up(
        self,
        op: Operation,
        size: Optional[str],
        *,
        restart: bool,
        step: str = "restart",
        check: str = "check",
    ) -> Optional[str]:
        """Restart (or start) the radio and check it runs ``size``; a sentence saying why not, or None."""
        op.begin(step)
        try:
            if restart:
                await self._radio.restart()
            else:
                await self._radio.start()
        except RadioControlError as e:
            # Marked now, not at the finish: an undo runs after this, and the
            # page shows the steps live.
            op.fail_active()
            return f"{e}"
        finally:
            if self._on_radio_restarted is not None:
                self._on_radio_restarted()
        op.complete(step)
        if size is None:
            return "The saved size is not one the mesh radio accepts."
        op.begin(check)
        result = await self._check(self._radio, self._read_running, size)
        if result.ok:
            op.complete(check)
            return None
        op.fail_active()
        return _check_failure_text(result, size)

    def _finish(
        self,
        op: Operation,
        result: WisunOperationResult,
        headline: str,
        detail: str,
        *,
        error: Optional[str] = None,
    ) -> None:
        op.finish(result, headline, detail, error)
        log.info("Wi-SUN %s finished: %s%s", op.kind, result, f" ({error})" if error else "")
        if result == "applied" or self._errors is None:
            return
        message = f"{headline}. {error or detail}"
        context = {"kind": op.kind, "result": result, "operation_id": op.id}
        # Two calls, each naming its code, so the registry check can see both.
        if result == "rolled_back":
            self._errors.report(
                error_code=ERROR_CODE_UNDONE,
                severity=SEVERITY_MEDIUM,
                component=ERROR_COMPONENT,
                message=message,
                context=context,
            )
        else:
            self._errors.report(
                error_code=ERROR_CODE_FAILED,
                severity=SEVERITY_HIGH,
                component=ERROR_COMPONENT,
                message=message,
                context=context,
            )


def _restart_step(*, restart: bool) -> Step:
    if restart:
        return Step("restart", "Restarting the mesh radio", "Restarted the mesh radio")
    return Step("restart", "Starting the mesh radio", "Started the mesh radio")


def _check_failure_text(result: RadioCheck, size: str) -> str:
    """One sentence saying how the radio failed to come up on ``size``."""
    if result.outcome == "exited":
        code = f" (exit code {result.exit_code})" if result.exit_code is not None else ""
        return f"It stopped within seconds of starting{code}."
    if result.outcome == "crash_loop":
        return "It stopped within seconds each time it started."
    if result.outcome == "wrong_size":
        actual = size_word(result.running_size) if result.running_size in WISUN_SIZES else result.running_size
        return f"It started with {actual} instead of {size_word(size)}."
    if result.outcome == "no_dbus":
        return "It started, but the radio did not answer within 45 seconds."
    return "The gateway could not confirm it started within 45 seconds."
