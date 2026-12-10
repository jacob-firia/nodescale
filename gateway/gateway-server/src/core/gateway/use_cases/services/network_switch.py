# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Switch the mesh radio to a rename's new network name, and undo it if it fails.

A rename first sends every device the new name (``NetworkRename``). This is
its second half: moving the gateway's radio (wsbrd) to the name. wsbrd keeps
its network data -- the name it belongs to, the network keys, each node's
keys and routes -- in a storage folder, and refuses to start when that data
belongs to another name: it exits at once, and Docker's ``unless-stopped``
policy restarts it into the same refusal, resetting the RCP each time. So
the switch cannot just write the name and restart. In order:

1. **stop** wsbrd, and wait until Docker reports it stopped. It rewrites its
   keys file on every frame-counter update, so a copy taken while it runs is
   not consistent, and a clear while it runs leaves half the old data;
2. **back up** wsbrd.conf and every storage file, with a sha256 each
   (``WsbrdStoragePort``);
3. **save** the new name in wsbrd.conf, read back as wsbrd reads it;
4. **clear** storage: nothing in it is any use under a new name;
5. **start** wsbrd;
6. **check** it came up on the name (``check_radio_runs_name``).

If it fails from step 3 on, the switch is undone: stop, put wsbrd.conf and
the storage files back, start, check the old name, then send the old name
back to every device that was sent the new one. Restored storage brings back
the old network and keys, so a device that kept its link carries on; one
that dropped off during the attempt now holds the new name and cannot hear
the old network, which is why the result says the old name went back to the
devices the gateway "could still reach". If the files cannot be put back,
wsbrd is left stopped and the result names the backup folder. If wsbrd does
not start on the old name either, no names are sent (no device can hear the
gateway) and Docker's restart policy is left on, so a passing fault clears
itself. If it fails at step 1 or 2 nothing has changed: wsbrd is started
again if it was stopped, and the rename goes back to waiting for the switch.

The same steps make the two recovery actions the card offers when wsbrd
cannot start because its saved name and its stored network data disagree
(someone edited the name by hand). Both take the wsbrd gate and stop the
container first, which also ends Docker's restart loop:

- **use the saved name** (``use_saved_name_and_start``): back up, clear
  storage, start, check the saved name. Every device must then be moved to
  it by the operator's team. On failure the storage goes back and wsbrd is
  left stopped, not looping;
- **put the stored name back** (``restore_stored_name_and_start``): save the
  name the storage belongs to, exactly as stored, then start with no clear.
  Devices reconnect without logging in again.

One outcome is not undone: wsbrd running and stable with the new name saved
in br-info, but silent on D-Bus. It passed its name check, and devices may
already be joining, so the switch reports it renamed but not confirmed.

Anyone else can start wsbrd while this runs (a management sidecar, the cloud, an SSH
restart), and gateway-server cannot stop them. So before the backup is kept
and again before the start, the container is read and, if it was started,
stopped again (and the backup taken again).

Before each step the switch writes a small journal (``SwitchJournalPort``)
beside the backup, and removes it when it ends. One found at start-up means
gateway-server stopped partway through; ``resolve_interrupted`` ends the
rename saying so. The card's live notices then describe whatever state the
files were left in, and offer the way out.

The switch runs under the rename's hold on the wsbrd gate, and through
``WisunOperations`` so the card follows it like any other radio operation.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Optional

from src.core.gateway.exceptions import RadioControlError, WisunPreconditionError, WsbrdWriteError
from src.core.gateway.rules.wsbrd_conf import (
    is_valid_network_name,
    parse_br_info,
    parse_wsbrd_conf,
    stored_network_name_bytes,
)
from src.core.gateway.rules.wsbrd_name_edit import NameEditError, set_wsbrd_network_name
from src.core.gateway.use_cases.services.wisun_operations import Operation, Step
from src.core.gateway.use_cases.services.wisun_reporting import ERROR_COMPONENT, SEVERITY_HIGH, SEVERITY_MEDIUM
from src.core.gateway.use_cases.services.wsbrd_radio_check import check_radio_runs_name
from src.core.shared.bulk_jobs.state import TaskStatus
from src.core.shared.clock import now, sleep

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable, Coroutine

    from src.core.gateway.ports import (
        RunningWisunValues,
        SwitchJournalPort,
        WsbrdConfigWriterPort,
        WsbrdFilesPort,
        WsbrdRadioControlPort,
        WsbrdStoragePort,
    )
    from src.core.gateway.rules.network_rename_job import RenameJob
    from src.core.gateway.rules.wsbrd_conf import WsbrdConf
    from src.core.gateway.use_cases.schemas.gateway_schemas import (
        WisunOperationKind,
        WisunOperationResult,
        WisunOperationTone,
        WisunOperationView,
        WisunRenameState,
        WisunRenameTone,
    )
    from src.core.gateway.use_cases.services.network_rename import NetworkRename, SendBackSummary
    from src.core.gateway.use_cases.services.wisun_operations import WisunOperations
    from src.core.gateway.use_cases.services.wsbrd_gate import WsbrdGate
    from src.core.gateway.use_cases.services.wsbrd_radio_check import NameCheck
    from src.core.shared.ports import ErrorReportingPort

log = logging.getLogger(__name__)

#: Recorded once when a switch to a new name ends without it in use and the
#: radio not back as it was: the undo failed, or the switch stopped on an
#: unexpected error.
ERROR_CODE_SWITCH_FAILED = "wisun.switch_failed"

#: Recorded once when a switch failed and the old name is in use again.
ERROR_CODE_SWITCH_UNDONE = "wisun.switch_undone"

#: Recorded once when wsbrd runs with the new name saved but never reported it.
ERROR_CODE_SWITCH_UNCONFIRMED = "wisun.switch_unconfirmed"

#: Recorded at start-up when a switch's journal shows gateway-server stopped mid-switch.
ERROR_CODE_SWITCH_INTERRUPTED = "wisun.switch_interrupted"

#: Recorded once when a recovery action (use the saved name, or put the stored
#: name back) ends without the mesh radio running on the name.
ERROR_CODE_RECOVERY_FAILED = "wisun.recovery_failed"

#: What holds the gate during a recovery action, completing "The mesh radio is busy with ...".
RECOVERY_HOLDER = "a mesh radio recovery"

_RECOVERY_KINDS = frozenset({"use_saved_name", "restore_stored_name"})

#: How many times, a second apart, the container is read after a stop before
#: the stop counts as failed. Docker's stop returns once the process exits,
#: so the first read normally settles it.
_STOP_READS = 10


@dataclass(frozen=True)
class _Switch:
    """What preflight found, for the job to act on."""

    kind: WisunOperationKind
    job_id: Optional[str]
    old_name: str
    new_name: str
    #: wsbrd.conf as it was read, before any change.
    text: str
    #: Whether the radio was running before: a stopped one is left stopped by an undo.
    was_running: bool = True


class _StepFailedError(Exception):
    """A step failed; the message is a sentence saying why."""


class NetworkSwitch:
    """Moves the mesh radio to a new network name, and undoes the move when it fails."""

    def __init__(
        self,
        *,
        gate: WsbrdGate,
        files: WsbrdFilesPort,
        writer: WsbrdConfigWriterPort,
        storage: WsbrdStoragePort,
        journal: SwitchJournalPort,
        radio: WsbrdRadioControlPort,
        read_running: Callable[[], Awaitable[Optional[RunningWisunValues]]],
        rename: NetworkRename,
        operations: WisunOperations,
        error_reporter: Optional[ErrorReportingPort] = None,
        on_radio_restarted: Optional[Callable[[], None]] = None,
        check: Callable[..., Awaitable[NameCheck]] = check_radio_runs_name,
    ) -> None:
        self._gate = gate
        self._files = files
        self._writer = writer
        self._storage = storage
        self._journal = journal
        self._radio = radio
        self._read_running = read_running
        self._rename = rename
        self._operations = operations
        self._errors = error_reporter
        self._on_radio_restarted = on_radio_restarted
        self._check = check

    # ── The rename's switch ──────────────────────────────────────────────

    async def start_rename_switch(self, new_name: str) -> WisunOperationView:
        """Check, then switch the radio to the waiting rename's new name, in the background.

        Returns:
            The switch's first snapshot; the page follows it as ``operation``.

        Raises:
            WisunPreconditionError: No rename to ``new_name`` is waiting to
                switch, or something stands in the way; nothing changed.
        """
        job = self._rename.current_job()
        if job is None or job.state != "ready_to_switch" or job.new_name != new_name:
            raise WisunPreconditionError(f"There is no rename to {new_name} waiting to switch.")
        plan = await self._preflight_running(job.id, new_name)
        await self._rename.begin_switch(job.id, new_name)
        op = Operation(kind="rename_switch", name=new_name, steps=_switch_steps(new_name))
        return self._operations.launch(op, self._run_rename_switch(op, plan), hold=None)

    # ── A rename while the radio is stopped ──────────────────────────────

    async def check_while_stopped(self, new_name: str) -> str:
        """Check the stopped radio can be renamed to ``new_name``; the name the devices use now.

        For ``NetworkRename``, inside its ``preparing``, so under its gate.
        The name the devices use is the one wsbrd's saved network data
        belongs to; with none saved, the one in wsbrd.conf.

        Raises:
            WisunPreconditionError: Something stands in the way; nothing changed.
        """
        await self._require_writable("rename the network")
        _, conf = await self._read_config()
        inspection = await self._radio.inspect()
        if inspection is None:
            raise WisunPreconditionError(
                "The gateway server cannot read the mesh radio's state, so it cannot rename the network now. "
                "Try again in a minute."
            )
        if inspection.status == "running":
            raise WisunPreconditionError(
                "The mesh radio is running now, so the rename sends the new name to devices first. Reload the page "
                "and start the rename again."
            )
        if conf.size is None:
            raise WisunPreconditionError(
                "The saved network size is not one the mesh radio accepts, so it could not start after the rename. "
                "Pick a size on this card first."
            )
        stored = await self._read_stored()
        old_name = stored or conf.network_name or conf.network_name_text or ""
        if old_name == new_name and (stored is None or conf.network_name == new_name):
            raise WisunPreconditionError(f"The network is already named {new_name}. Start the mesh radio instead.")
        if stored == new_name:
            raise WisunPreconditionError(
                f"The gateway's saved network data already belongs to {new_name}. Use Put {new_name} back and "
                "start instead."
            )
        return old_name

    def launch_while_stopped(self, job_id: str, old_name: str, new_name: str) -> None:
        """Move the stopped radio to ``new_name`` for rename ``job_id``, in the background.

        For ``NetworkRename.launch_job``, which has marked the rename
        switching and holds the gate for it.
        """
        op = Operation(kind="rename_switch", name=new_name, steps=_switch_steps(new_name))
        self._operations.launch(op, self._run_stopped_rename(op, job_id, old_name, new_name), hold=None)

    async def _run_stopped_rename(self, op: Operation, job_id: str, old_name: str, new_name: str) -> None:
        plan = _Switch(kind="rename_switch", job_id=job_id, old_name=old_name, new_name=new_name, text="")
        try:
            await self._rename.persist()
            text, _ = await self._read_config()
        except Exception as e:  # noqa: BLE001 - logged with its traceback, and the switch ended saying so
            await self._stopped_on_error(op, plan, e)
            return
        plan = _Switch(
            kind="rename_switch", job_id=job_id, old_name=old_name, new_name=new_name, text=text, was_running=False
        )
        await self._run_rename_switch(op, plan)

    # ── The rename's switch, continued ───────────────────────────────────

    async def _preflight_running(self, job_id: str, new_name: str) -> _Switch:
        await self._require_writable("rename the network")
        text, conf = await self._read_config()
        if conf.network_name is None or [p for p in conf.problems if p.kind != "size_invalid"]:
            raise WisunPreconditionError(
                "The saved network name is not one the mesh radio accepts, so the gateway cannot switch safely. "
                "Cancel the rename, then fix the name; the notice on this card says how."
            )
        if conf.size is None:
            raise WisunPreconditionError(
                "The saved network size is not one the mesh radio accepts, so it could not start after the "
                "switch. Cancel the rename and pick a size first."
            )
        inspection = await self._radio.inspect()
        if inspection is None or inspection.status != "running":
            raise WisunPreconditionError(
                "The mesh radio is not running steadily, so the gateway cannot switch it safely now. "
                "Try again in a minute."
            )
        running = await self._read_running()
        if running is None or not running.network_name:
            raise WisunPreconditionError(
                "The mesh radio is not answering, so the gateway could not check that the switch worked. "
                "Try again in a minute."
            )
        stored = await self._read_stored()
        old_name = running.network_name
        if conf.network_name != old_name or (stored is not None and stored != old_name):
            raise WisunPreconditionError(
                f"The network name was changed outside this page: the mesh is using {old_name} and the settings "
                f"say {conf.network_name}. Cancel the rename, then resolve the name first."
            )
        return _Switch(kind="rename_switch", job_id=job_id, old_name=old_name, new_name=new_name, text=text)

    async def _run_rename_switch(self, op: Operation, plan: _Switch) -> None:
        try:
            await self._switch(op, plan)
        except Exception as e:  # noqa: BLE001 - logged with its traceback, and the switch ended saying so
            await self._stopped_on_error(op, plan, e)

    async def _stopped_on_error(self, op: Operation, plan: _Switch, e: Exception) -> None:
        """End a switch that raised: the operation, the rename and the journal."""
        log.error("The switch to %s stopped on an unexpected error", plan.new_name, exc_info=e)
        headline = "The switch stopped on an unexpected error"
        detail = (
            f"The gateway stopped partway through switching to {plan.new_name}. Check the card for the mesh "
            "radio's state now; its notice says what to do."
        )
        op.finish("failed", headline, detail, repr(e))
        self._report(op, plan)
        await self._end_rename(plan, "rollback_failed", "error", headline, detail)
        await self._forget()

    async def _switch(self, op: Operation, plan: _Switch) -> None:
        new = plan.new_name

        # 1-2. Stop and back up. A failure here changes nothing.
        try:
            await self._step(op, plan, "stop", self._stop())
            backup_location = await self._step(op, plan, "backup", self._back_up(plan.text))
        except _StepFailedError as e:
            await self._nothing_changed(op, plan, str(e))
            return

        # 3-6. Save, clear, start, check. A failure here is undone.
        try:
            await self._step(op, plan, "save", self._save_name(plan.text, new.encode()))
            await self._step(op, plan, "clear", self._clear())
            await self._step(op, plan, "start", self._start())
            await self._note(plan, "check")
            op.begin("check")
            result = await self._check(self._radio, self._read_running, self._read_stored, new)
        except _StepFailedError as e:
            await self._undo(op, plan, str(e), backup_location)
            return
        if result.ok:
            op.complete("check")
            detail = (
                "Devices are logging in again."
                if plan.was_running
                else f"The mesh radio started with the new name. Every device needs your team to move it to {new}; "
                "devices that are moved log in again, which can take from a few minutes to over an hour."
            )
            await self._finish(op, plan, "applied", "success", f"Network renamed to {new}", detail)
            return
        if result.runs_name:
            op.complete("check")
            await self._finish(
                op,
                plan,
                "applied",
                "warning",
                f"Network renamed to {new}, but not confirmed",
                f"The mesh radio is running and has saved {new}, but it did not report the name it is using. "
                f"Devices are logging in again. If the card does not show {new} in use within a few minutes, "
                "contact support.",
            )
            return
        op.fail_active()
        await self._undo(op, plan, _name_check_text(result, new), backup_location)

    async def _nothing_changed(self, op: Operation, plan: _Switch, cause: str) -> None:
        """Steps 1-2 failed: start the radio again if it stopped, and let the rename wait again.

        A radio that was stopped before is left stopped, and its rename ends:
        it never had a send to go back to.
        """
        new, old = plan.new_name, plan.old_name
        if not plan.was_running:
            headline = "The rename did not start"
            detail = f"{cause} Nothing was changed; the mesh radio is stopped, as it was before."
            op.finish("failed", headline, detail, cause)
            await self._end_rename(plan, "rolled_back", "error", headline, detail)
            await self._forget()
            return
        inspection = await self._radio.inspect()
        if inspection is None or not inspection.running:
            op.add(
                Step("undo_start", "Starting the mesh radio again", "Started the mesh radio again"),
                Step("undo_check", f"Checking that the mesh is using {old}", f"The mesh is using {old}"),
            )
            failure = await self._bring_back(op, plan)
            if failure is not None:
                headline = "The switch did not start, and the mesh radio did not come back"
                detail = (
                    f"{cause} Nothing was changed, but the mesh radio did not start again with {old}. {failure} "
                    "No device can reach the gateway until it does. Check the radio hardware, or contact support."
                )
                op.finish("rollback_failed", headline, detail, f"{cause}; starting again: {failure}")
                self._report(op, plan)
                await self._end_rename(plan, "rollback_failed", "error", headline, detail)
                await self._forget()
                return
        op.finish(
            "failed",
            "The switch did not start",
            f"{cause} Nothing was changed. The mesh is using {old}, and the rename is still waiting to switch "
            f"to {new}.",
            cause,
        )
        if plan.job_id is not None:
            await self._rename.abandon_switch(plan.job_id)
        await self._forget()

    async def _undo(self, op: Operation, plan: _Switch, cause: str, backup_location: str) -> None:
        """Put the old name and its storage back, start, check, and send the old name back."""
        new, old = plan.new_name, plan.old_name
        job = self._rename.current_job()
        sent = len(job.sent_tasks()) if job is not None else 0
        op.add(
            Step("undo_stop", "Stopping the mesh radio", "Stopped the mesh radio"),
            Step(
                "undo_restore",
                f"Putting {old} and its saved network data back",
                f"Put {old} and its saved network data back",
            ),
        )
        if plan.was_running:
            op.add(
                Step("undo_start", "Starting the mesh radio", "Started the mesh radio"),
                Step("undo_check", f"Checking that the mesh is using {old}", f"The mesh is using {old}"),
            )
        if sent:
            op.add(Step("undo_send", f"Sending {old} back to devices", f"Sent {old} back to devices"))
        did_not_start = f"The mesh radio did not start under {new}."

        try:
            await self._step(op, plan, "undo_stop", self._stop())
            await self._step(op, plan, "undo_restore", self._restore())
        except _StepFailedError as e:
            headline = "The rename did not work, and the gateway could not put its saved settings back"
            detail = (
                f"{did_not_start} The gateway could not put its saved settings back, so it left the mesh radio "
                f"stopped. The backup is on the gateway in {backup_location}. Contact support."
            )
            op.finish("restore_failed", headline, detail, f"{cause}; undoing: {e}")
            self._report(op, plan)
            await self._end_rename(plan, "rollback_failed", "error", headline, detail)
            await self._forget()
            return

        if not plan.was_running:
            headline = "The rename did not work, so it was undone"
            detail = (
                f"{did_not_start} {cause} The gateway put its saved settings and network data back and left the "
                "mesh radio stopped, as it was before."
            )
            op.finish("rolled_back", headline, detail, cause, tone="error")
            self._report(op, plan)
            await self._end_rename(plan, "rolled_back", "error", headline, detail)
            await self._forget()
            return

        failure = await self._bring_back(op, plan)
        if failure is not None:
            took = _took(job, new)
            headline = "The rename did not work, and the mesh radio did not come back"
            detail = (
                f"{did_not_start} The gateway put {old} and its saved network data back, but the radio did not "
                f"start with them either. {failure} {took}Check the radio hardware, or contact support."
            )
            op.finish("rollback_failed", headline, detail, f"{cause}; undoing: {failure}")
            self._report(op, plan)
            await self._end_rename(plan, "rollback_failed", "error", headline, detail)
            await self._forget()
            return

        restored = f"{did_not_start} The gateway restored {old} and its saved network data"
        if sent:
            await self._note(plan, "undo_send")
            op.begin("undo_send")
            back = await self._rename.send_name_back(old)
            op.complete("undo_send")
            detail = f"{restored}, then sent {old} back to the devices it could still reach: {_reached(back)}"
        else:
            detail = f"{restored}. No device had been sent the new name."
        headline = "The rename did not work, so it was undone"
        op.finish("rolled_back", headline, detail, cause, tone="error")
        self._report(op, plan)
        await self._end_rename(plan, "rolled_back", "error", headline, detail)
        await self._forget()

    async def _bring_back(self, op: Operation, plan: _Switch) -> Optional[str]:
        """Start the radio and check it runs the old name; a sentence saying why not, or None."""
        try:
            await self._step(op, plan, "undo_start", self._start())
        except _StepFailedError as e:
            return str(e)
        await self._note(plan, "undo_check")
        op.begin("undo_check")
        result = await self._check(self._radio, self._read_running, self._read_stored, plan.old_name)
        if not result.runs_name:
            op.fail_active()
            return _name_check_text(result, plan.old_name)
        op.complete("undo_check")
        return None

    async def _finish(
        self,
        op: Operation,
        plan: _Switch,
        result: WisunOperationResult,
        tone: WisunOperationTone,
        headline: str,
        detail: str,
    ) -> None:
        op.finish(result, headline, detail, tone=tone)
        self._report(op, plan)
        await self._end_rename(plan, "done", tone, headline, detail)
        await self._forget()

    # ── Recovery of a radio that cannot start on its saved name ─────────

    async def use_saved_name_and_start(self, name: str) -> WisunOperationView:
        """Start the radio on the name saved in wsbrd.conf, clearing storage saved under another.

        Args:
            name: The saved name, as the admin confirmed it; refused if the
                file now says something else.

        Raises:
            WsbrdBusyError: Another operation on wsbrd is running.
            WisunPreconditionError: Something stands in the way; nothing changed.
        """
        return await self._run_recovery(lambda: self._prepare_use_saved(name))

    async def restore_stored_name_and_start(self, name: str) -> WisunOperationView:
        """Save the name wsbrd's stored network data belongs to, then start the radio.

        Args:
            name: The stored name as the card shows it; refused if the stored
                data now belongs to another.

        Raises:
            WsbrdBusyError: Another operation on wsbrd is running.
            WisunPreconditionError: Something stands in the way; nothing changed.
        """
        return await self._run_recovery(lambda: self._prepare_restore_stored(name))

    async def _run_recovery(
        self, prepare: Callable[[], Awaitable[tuple[Operation, Coroutine[Any, Any, None]]]]
    ) -> WisunOperationView:
        """Take the gate, check under it, and launch; the gate is released on every other path."""
        hold = await self._gate.acquire(RECOVERY_HOLDER)
        launched = False
        try:
            op, job = await prepare()
            view = self._operations.launch(op, job, hold=hold)
            launched = True
            return view
        finally:
            # Once launched, the job owns the gate and releases it as it ends.
            if not launched:
                hold.release()

    async def _recovery_preflight(self, what: str) -> tuple[str, WsbrdConf, Optional[str]]:
        """The settings text, its parse and the stored name, once the folders are writable."""
        await self._require_writable(what)
        text, conf = await self._read_config()
        if conf.size is None:
            raise WisunPreconditionError(
                "The saved network size is not one the mesh radio accepts, so it would not start. "
                "Pick a size on this card first."
            )
        if await self._radio.inspect() is None:
            raise WisunPreconditionError(
                "The gateway server cannot read the mesh radio's state, so it cannot start it safely now. "
                "Try again in a minute."
            )
        return text, conf, await self._read_stored()

    async def _prepare_use_saved(self, name: str) -> tuple[Operation, Coroutine[Any, Any, None]]:
        text, conf, stored = await self._recovery_preflight("start the radio with the saved name")
        if (conf.network_name or conf.network_name_text) != name:
            raise WisunPreconditionError(
                f"The saved network name is no longer {name}. Reload the page to see the name saved now."
            )
        if not is_valid_network_name(name) or any(p.kind != "size_invalid" for p in conf.problems):
            raise WisunPreconditionError(
                f"{name} is not a name the mesh radio can start with. Put the stored name back, or use Rename "
                "network to pick another."
            )
        if stored is None or stored == name:
            raise WisunPreconditionError(
                "The gateway's saved network data does not belong to another name, so there is nothing to clear. "
                "Reload the page to see what the mesh radio needs now."
            )
        inspection = await self._radio.inspect()
        if inspection is not None and inspection.status == "running":
            raise WisunPreconditionError("The mesh radio is running. Use Rename network to change its name safely.")
        plan = _Switch(kind="use_saved_name", job_id=None, old_name=stored, new_name=name, text=text, was_running=False)
        op = Operation(kind="use_saved_name", name=name, steps=_use_saved_steps(name))
        return op, self._use_saved(op, plan)

    async def _prepare_restore_stored(self, name: str) -> tuple[Operation, Coroutine[Any, Any, None]]:
        text, conf, stored = await self._recovery_preflight("put the stored name back")
        stored_bytes = stored_network_name_bytes(await asyncio.to_thread(self._files.read_br_info))
        if stored is None or stored_bytes is None:
            raise WisunPreconditionError(
                "The gateway has no saved network data with a name, so there is no name to put back. "
                "Use Rename network instead."
            )
        if stored != name:
            raise WisunPreconditionError(
                f"The gateway's saved network data no longer belongs to {name}. Reload the page to see it now."
            )
        name_problem = any(p.kind != "size_invalid" for p in conf.problems)
        if conf.network_name == stored and not name_problem:
            raise WisunPreconditionError(f"The saved network name is already {stored}. Start the mesh radio instead.")
        saved = conf.network_name or conf.network_name_text or ""
        plan = _Switch(kind="restore_stored_name", job_id=None, old_name=saved, new_name=stored, text=text)
        op = Operation(kind="restore_stored_name", name=stored, steps=_restore_stored_steps(stored))
        return op, self._restore_stored(op, plan, stored_bytes)

    async def _use_saved(self, op: Operation, plan: _Switch) -> None:
        name, stored = plan.new_name, plan.old_name
        try:
            await self._step(op, plan, "stop", self._stop())
            backup_location = await self._step(op, plan, "backup", self._back_up(plan.text))
        except _StepFailedError as e:
            await self._recovery_ended(
                op, plan, "failed", "The mesh radio was not started", f"{e} Nothing was changed.", str(e)
            )
            return
        try:
            await self._step(op, plan, "clear", self._clear())
            await self._step(op, plan, "start", self._start())
            await self._note(plan, "check")
            op.begin("check")
            result = await self._check(self._radio, self._read_running, self._read_stored, name)
        except _StepFailedError as e:
            await self._use_saved_undo(op, plan, str(e), backup_location)
            return
        if result.ok or result.runs_name:
            op.complete("check")
            confirmed = "" if result.ok else ", but it did not report the name it is using"
            await self._recovery_ended(
                op,
                plan,
                "applied",
                f"The mesh radio started as {name}",
                f"The mesh radio is running as {name}{confirmed}. Every device still uses {stored} and needs your "
                f"team to move it to {name}; devices that are moved log in again, which can take from a few "
                "minutes to over an hour.",
                tone="success" if result.ok else "warning",
            )
            return
        op.fail_active()
        await self._use_saved_undo(op, plan, _name_check_text(result, name), backup_location)

    async def _use_saved_undo(self, op: Operation, plan: _Switch, cause: str, backup_location: str) -> None:
        """Stop, and put the storage back, leaving the radio stopped as it was."""
        name, stored = plan.new_name, plan.old_name
        op.add(
            Step("undo_stop", "Stopping the mesh radio", "Stopped the mesh radio"),
            Step(
                "undo_restore",
                f"Putting the saved network data for {stored} back",
                f"Put the saved network data for {stored} back",
            ),
        )
        did_not_start = f"The mesh radio did not start as {name}. {cause}"
        try:
            await self._step(op, plan, "undo_stop", self._stop())
            await self._step(op, plan, "undo_restore", self._restore())
        except _StepFailedError as e:
            await self._recovery_ended(
                op,
                plan,
                "restore_failed",
                f"The mesh radio did not start as {name}, and the gateway could not put its saved network data back",
                f"{did_not_start} The gateway could not put its saved network data back, so it left the mesh radio "
                f"stopped. The backup is on the gateway in {backup_location}. Contact support.",
                f"{cause}; undoing: {e}",
            )
            return
        await self._recovery_ended(
            op,
            plan,
            "rolled_back",
            f"The mesh radio did not start as {name}",
            f"{did_not_start} The gateway put its saved network data for {stored} back and left the mesh radio "
            "stopped.",
            cause,
            tone="error",
        )

    async def _restore_stored(self, op: Operation, plan: _Switch, stored_bytes: bytes) -> None:
        name = plan.new_name
        try:
            await self._step(op, plan, "stop", self._stop())
        except _StepFailedError as e:
            await self._recovery_ended(
                op, plan, "failed", "The mesh radio was not started", f"{e} Nothing was changed.", str(e)
            )
            return
        try:
            await self._step(op, plan, "put_back", self._put_back(plan.text, stored_bytes))
            await self._step(op, plan, "start", self._start())
            await self._note(plan, "check")
            op.begin("check")
            result = await self._check(self._radio, self._read_running, self._read_stored, name)
        except _StepFailedError as e:
            await self._recovery_ended(
                op,
                plan,
                "failed",
                f"The mesh radio did not start with {name}",
                f"{e} The mesh radio is stopped.",
                str(e),
            )
            return
        if result.ok or result.runs_name:
            op.complete("check")
            confirmed = "" if result.ok else ", but it did not report the name it is using"
            await self._recovery_ended(
                op,
                plan,
                "applied",
                f"The mesh radio started with {name}",
                f"The saved name is {name} again and the mesh radio is running{confirmed}. Devices reconnect "
                "without logging in again.",
                tone="success" if result.ok else "warning",
            )
            return
        op.fail_active()
        cause = _name_check_text(result, name)
        await self._recovery_ended(
            op,
            plan,
            "failed",
            f"The mesh radio did not start with {name}",
            f"The saved name is {name} again, matching its saved network data, but the mesh radio did not start. "
            f"{cause} This is not a setting this page can fix. Check the radio hardware, or contact support.",
            cause,
        )

    async def _put_back(self, text: str, name: bytes) -> None:
        """Keep a dated copy of wsbrd.conf, then save ``name`` in it exactly as stored."""
        try:
            await asyncio.to_thread(self._writer.back_up_config, text)
        except WsbrdWriteError as e:
            raise _StepFailedError(f"The gateway could not back up its network settings: {e}") from e
        await self._save_name(text, name)

    async def _recovery_ended(
        self,
        op: Operation,
        plan: _Switch,
        result: WisunOperationResult,
        headline: str,
        detail: str,
        error: Optional[str] = None,
        *,
        tone: Optional[WisunOperationTone] = None,
    ) -> None:
        op.finish(result, headline, detail, error, tone=tone)
        log.info(
            "Mesh radio recovery (%s, %s) finished: %s%s",
            op.kind,
            plan.new_name,
            result,
            f" ({error})" if error else "",
        )
        if self._errors is not None and result != "applied":
            self._errors.report(
                error_code=ERROR_CODE_RECOVERY_FAILED,
                severity=SEVERITY_HIGH,
                component=ERROR_COMPONENT,
                message=f"{headline}. {error or detail}",
                context={"kind": op.kind, "result": result, "operation_id": op.id},
            )
        await self._forget()

    # ── Start-up ─────────────────────────────────────────────────────────

    async def resolve_interrupted(self) -> None:
        """At start-up, end a switch that gateway-server stopped in the middle of.

        Call after ``NetworkRename.restore``, which leaves a rename that was
        switching holding the gate for this to resolve. Nothing is undone:
        the card's notices describe the files as they were left, and offer
        the way out.
        """
        try:
            entry = await asyncio.to_thread(self._journal.load)
        except (OSError, ValueError, TypeError) as e:
            log.warning("The network switch journal cannot be read: %s", e)
            entry = {}
        job = self._rename.current_job()
        switching = job is not None and job.state == "switching"
        if entry is None and not switching:
            return
        entry = entry or {}
        new_name = str(entry.get("newName") or (job.new_name if job is not None else "the new name"))
        words = _STEP_WORDS.get(str(entry.get("step")))
        old_name = str(entry.get("oldName") or "the old name")
        doing = f" (it was {words.format(new=new_name, old=old_name)})" if words is not None else ""
        if entry.get("kind") in _RECOVERY_KINDS:
            headline = "A mesh radio recovery was interrupted"
            what = f"starting the mesh radio with {new_name}"
        else:
            headline = "A rename was interrupted"
            what = f"switching to {new_name}"
        detail = (
            f"The gateway server stopped partway through {what}{doing}. Check the card for the mesh "
            "radio's state now; its notice says what to do."
        )
        log.warning("%s: %s", headline, detail)
        if self._errors is not None:
            self._errors.report(
                error_code=ERROR_CODE_SWITCH_INTERRUPTED,
                severity=SEVERITY_HIGH,
                component=ERROR_COMPONENT,
                message=f"{headline}. {detail}",
                context={"job_id": entry.get("jobId"), "kind": entry.get("kind"), "step": entry.get("step")},
            )
        if switching:
            await self._rename.end_switch("rollback_failed", "error", headline, detail)
        await self._forget()

    # ── Steps ────────────────────────────────────────────────────────────

    async def _step(self, op: Operation, plan: _Switch, step_id: str, work: Awaitable[Any]) -> Any:
        """Journal the step, run it, and mark it; a failure marks it failed and raises ``_StepFailedError``."""
        try:
            await self._note(plan, step_id)
        except BaseException:
            _close(work)
            raise
        op.begin(step_id)
        try:
            result = await work
        except _StepFailedError:
            op.fail_active()
            raise
        op.complete(step_id)
        return result

    async def _stop(self) -> None:
        """Stop wsbrd and wait until Docker reports it stopped."""
        try:
            await self._radio.stop()
        except RadioControlError as e:
            raise _StepFailedError(f"The gateway could not stop the mesh radio: {e}") from e
        for attempt in range(_STOP_READS):
            inspection = await self._radio.inspect()
            if inspection is not None and not inspection.running:
                return
            if attempt + 1 < _STOP_READS:
                await sleep(1.0)
        raise _StepFailedError("The mesh radio was still running after the gateway stopped it.")

    async def _stop_if_started(self) -> bool:
        """Stop wsbrd again if someone started it; whether they had."""
        inspection = await self._radio.inspect()
        if inspection is None or not inspection.running:
            return False
        log.warning("wsbrd was started from outside gateway-server during a network switch; stopping it again")
        await self._stop()
        return True

    async def _back_up(self, text: str) -> str:
        """Back up wsbrd.conf and storage, taken again if wsbrd was started meanwhile; the backup folder."""
        for _ in range(2):
            await self._stop_if_started()
            before = await self._radio.inspect()
            try:
                backup = await asyncio.to_thread(self._storage.back_up, text)
            except WsbrdWriteError as e:
                raise _StepFailedError(f"The gateway could not back up its network settings: {e}") from e
            after = await self._radio.inspect()
            started = after is not None and (
                after.running or (before is not None and after.started_at != before.started_at)
            )
            if not started:
                return backup.location
        raise _StepFailedError("The mesh radio kept being started from outside the gateway server during the backup.")

    async def _save_name(self, text: str, name: bytes) -> None:
        try:
            edited = set_wsbrd_network_name(text, name)
            await asyncio.to_thread(self._writer.write_config, edited)
            read = await asyncio.to_thread(self._files.read_config)
        except (NameEditError, WsbrdWriteError) as e:
            raise _StepFailedError(f"The gateway could not save the new name: {e}") from e
        if read.status != "ok" or read.text != edited:
            raise _StepFailedError(
                "The gateway saved the new name, but the settings file did not read back as written."
            )

    async def _clear(self) -> None:
        try:
            await asyncio.to_thread(self._storage.clear)
        except WsbrdWriteError as e:
            raise _StepFailedError(f"The gateway could not clear its saved network data: {e}") from e

    async def _start(self) -> None:
        """Start wsbrd; stop it first if it was started from outside, so RestartCount starts at 0."""
        await self._stop_if_started()
        try:
            await self._radio.start()
        except RadioControlError as e:
            raise _StepFailedError(f"The gateway could not start the mesh radio: {e}") from e
        finally:
            if self._on_radio_restarted is not None:
                self._on_radio_restarted()

    async def _restore(self) -> None:
        """Put wsbrd.conf and the storage files back from the backup."""
        try:
            text = await asyncio.to_thread(self._storage.backed_up_config)
            await asyncio.to_thread(self._writer.write_config, text)
            await asyncio.to_thread(self._storage.restore)
        except WsbrdWriteError as e:
            raise _StepFailedError(str(e)) from e

    # ── Reads ────────────────────────────────────────────────────────────

    async def _read_config(self) -> tuple[str, WsbrdConf]:
        read = await asyncio.to_thread(self._files.read_config)
        if read.status != "ok" or read.text is None:
            raise WisunPreconditionError(
                "The gateway server cannot read the radio's settings file, so it cannot change them safely."
            )
        return read.text, parse_wsbrd_conf(read.text)

    async def _read_stored(self) -> Optional[str]:
        return parse_br_info(await asyncio.to_thread(self._files.read_br_info))

    async def _require_writable(self, what: str) -> None:
        blocked: list[str] = list(await asyncio.to_thread(self._writer.folders_not_writable))
        if not await asyncio.to_thread(self._storage.storage_writable):
            blocked.append("storage")
        if blocked:
            folders = " and ".join(f"{name} folder" for name in blocked)
            raise WisunPreconditionError(
                f"The gateway server cannot write to the radio's {folders}, so it cannot {what}. "
                "Run the gateway setup script (setup_part2.sh) again to give it access."
            )

    # ── The journal, the rename, the error store ─────────────────────────

    async def _note(self, plan: _Switch, step: str) -> None:
        entry = {
            "kind": plan.kind,
            "jobId": plan.job_id,
            "step": step,
            "oldName": plan.old_name,
            "newName": plan.new_name,
            "at": now().isoformat(),
        }
        try:
            await asyncio.to_thread(self._journal.save, entry)
        except WsbrdWriteError as e:
            # The backup step needs the same folder and says so if it is gone.
            log.warning("Could not write the network switch journal: %s", e)

    async def _forget(self) -> None:
        try:
            await asyncio.to_thread(self._journal.clear)
        except OSError as e:
            log.warning("Could not remove the network switch journal: %s", e)

    async def _end_rename(
        self, plan: _Switch, state: WisunRenameState, tone: WisunRenameTone, headline: str, detail: str
    ) -> None:
        if plan.job_id is None:
            return
        try:
            await self._rename.end_switch(state, tone, headline, detail)
        except WisunPreconditionError:
            log.warning("Network rename %s was no longer switching when the switch ended", plan.job_id)

    def _report(self, op: Operation, plan: _Switch) -> None:
        """Log how a switch ended, and record it unless it worked.

        Not called for a switch that stopped before it changed anything and
        left the mesh as it was.
        """
        log.info("Network switch to %s finished: %s%s", plan.new_name, op.result, f" ({op.error})" if op.error else "")
        if self._errors is None or (op.result == "applied" and op.tone != "warning"):
            return
        message = f"{op.headline}. {op.error or op.detail}"
        context = {"kind": op.kind, "result": op.result, "operation_id": op.id, "job_id": plan.job_id}
        # One call per code, each naming it, so the registry check can see them.
        if op.result == "applied":
            self._errors.report(
                error_code=ERROR_CODE_SWITCH_UNCONFIRMED,
                severity=SEVERITY_MEDIUM,
                component=ERROR_COMPONENT,
                message=message,
                context=context,
            )
        elif op.result == "rolled_back":
            self._errors.report(
                error_code=ERROR_CODE_SWITCH_UNDONE,
                severity=SEVERITY_MEDIUM,
                component=ERROR_COMPONENT,
                message=message,
                context=context,
            )
        else:
            self._errors.report(
                error_code=ERROR_CODE_SWITCH_FAILED,
                severity=SEVERITY_HIGH,
                component=ERROR_COMPONENT,
                message=message,
                context=context,
            )


def _use_saved_steps(name: str) -> list[Step]:
    return [
        Step("stop", "Stopping the mesh radio", "Stopped the mesh radio"),
        Step("backup", "Backing up the gateway network settings", "Backed up the gateway network settings"),
        Step("clear", "Clearing the gateway's saved network data", "Cleared the gateway's saved network data"),
        Step("start", "Starting the mesh radio", "Started the mesh radio"),
        Step("check", f"Checking that the mesh is using {name}", f"The mesh is using {name}"),
    ]


def _restore_stored_steps(name: str) -> list[Step]:
    return [
        Step("stop", "Stopping the mesh radio", "Stopped the mesh radio"),
        Step(
            "put_back",
            f"Putting {name} back in the gateway settings",
            f"Put {name} back in the gateway settings (backup kept)",
        ),
        Step("start", "Starting the mesh radio", "Started the mesh radio"),
        Step("check", f"Checking that the mesh is using {name}", f"The mesh is using {name}"),
    ]


def _switch_steps(new_name: str) -> list[Step]:
    return [
        Step("stop", "Stopping the mesh radio", "Stopped the mesh radio"),
        Step("backup", "Backing up the gateway network settings", "Backed up the gateway network settings"),
        Step("save", f"Saving the new name {new_name}", f"Saved the new name {new_name}"),
        Step("clear", "Clearing the gateway's saved network data", "Cleared the gateway's saved network data"),
        Step("start", "Starting the mesh radio", "Started the mesh radio"),
        Step("check", f"Checking that the mesh is using {new_name}", f"The mesh is using {new_name}"),
    ]


#: What each journalled step was doing, for the "interrupted" text.
_STEP_WORDS: dict[str, str] = {
    "stop": "stopping the mesh radio",
    "backup": "backing up the gateway network settings",
    "save": "saving the new name {new}",
    "put_back": "putting {new} back in the gateway settings",
    "clear": "clearing the gateway's saved network data",
    "start": "starting the mesh radio",
    "check": "checking that the mesh is using {new}",
    "undo_stop": "stopping the mesh radio to undo the switch",
    "undo_restore": "putting {old} and its saved network data back",
    "undo_start": "starting the mesh radio to undo the switch",
    "undo_check": "checking that the mesh is using {old}",
    "undo_send": "sending {old} back to devices",
}


def _close(work: Awaitable[Any]) -> None:
    close = getattr(work, "close", None)
    if close is not None:
        close()


def _name_check_text(result: NameCheck, name: str) -> str:
    """One sentence saying how the radio failed to come up on ``name``."""
    if result.outcome == "exited":
        code = f" (exit code {result.exit_code})" if result.exit_code is not None else ""
        return f"It stopped within seconds of starting{code}."
    if result.outcome == "crash_loop":
        return "It stopped within seconds each time it started."
    if result.outcome == "wrong_name":
        return f"It started as {result.running_name} instead of {name}."
    if result.outcome == "no_dbus":
        return "It started, but the radio did not answer within 90 seconds."
    return "The gateway could not confirm it started within 90 seconds."


def _reached(back: SendBackSummary) -> str:
    """ "1 of the 2 that were sent the new name. The other 1 may have ..." from a send-back summary."""
    if back.reached == back.devices:
        if back.devices == 1:
            return "the 1 that was sent the new name."
        return f"all {back.devices} that were sent the new name."
    others = back.devices - back.reached
    return (
        f"{back.reached} of the {back.devices} that were sent the new name. The other {others} may have dropped "
        "off during the attempt and may need your team."
    )


def _took(job: Optional[RenameJob], new_name: str) -> str:
    """ "N devices took <new> and may need your team. " for the devices that confirmed it, or nothing."""
    if job is None:
        return ""
    confirmed = sum(1 for t in job.tasks() if t.status == TaskStatus.COMPLETED)
    if confirmed == 0:
        return ""
    noun = "device" if confirmed == 1 else "devices"
    return f"{confirmed} {noun} took {new_name} and may need your team. "
