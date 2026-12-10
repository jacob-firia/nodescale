# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Rename the Wi-SUN network: tell every node the new name, then wait for the switch.

A node keeps the network name in its own flash and the gateway's radio
(wsbrd) keeps it in wsbrd.conf. Nodes joined under one name cannot reach a
gateway under another, so a rename has two halves:

1. **Send.** Every node online when the rename starts is sent
   ``wisun name <new>`` on its command line, four at a time, each between two
   of its polls. A node keeps its live link on the old name and uses the new
   one only at its next join, so the mesh carries on as before. A node is
   confirmed when it replies that it set exactly the new name; one that does
   not answer is sent once more. Nodes offline at the start are listed, not
   sent. When every node has a result the rename is **ready to switch**.
2. **Switch.** The gateway moves its radio to the new name and nodes follow
   as they rejoin. That is ``begin_switch`` / ``end_switch``: the code that
   restarts the radio drives it, and ``send_name_back`` is its undo.

With the radio stopped no device can be told the new name, so a rename
then skips the send: it starts already switching, with no device listed,
and the switch moves the radio to the new name at once (``attach_switch``).
Every device then needs the operator's own process to move it.

A **cancel** stops sending, waits for the sends in flight, and sends the
name the radio is using back to every node that was sent the new one,
including those whose reply was lost, then ends the rename.

From the first send until it is switched or cancelled the rename holds the
wsbrd gate, so nothing restarts, resets or resizes the radio while nodes are
being renamed, and ``refuse_if_active`` lets a firmware rollout or multicast
FOTA campaign refuse to start.

A small record of the rename is written after every change
(``RenameRecordPort``). On start-up ``restore`` loads it: a rename that was
sending carries on with the nodes that have no result yet, one ready to
switch takes the gate again, and a cancel that was running finishes. Right
after a restart nodes have not re-registered, so for a few minutes a
resumed rename waits for a node to come back rather than marking it missed.
"""

from __future__ import annotations

import asyncio
import logging
from collections import deque
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Optional, Protocol

from src.core.devices.exceptions import (
    MeshNodeNotFoundError,
    MeshNodeOfflineError,
    MeshNodeRpcError,
    MeshServiceUnavailableError,
)
from src.core.gateway.exceptions import NetworkRenameActiveError, WisunPreconditionError
from src.core.gateway.rules.network_rename_job import (
    END_STATES,
    RENAME_CONCURRENCY,
    SEND_TRIES,
    RenameJob,
    RenameNode,
    RenameRecordError,
    RenameTask,
    SendOutcome,
    build_rename_view,
    cancelled_result,
    device_view,
    job_from_record,
    job_to_record,
    new_rename_job,
    rename_estimate,
)
from src.core.gateway.rules.node_name_reply import (
    GET_NAME_COMMAND,
    is_refusal,
    name_in_get_reply,
    name_in_set_reply,
    set_name_command,
)
from src.core.gateway.rules.wsbrd_conf import is_valid_network_name
from src.core.gateway.use_cases.schemas.gateway_schemas import (
    WisunRenameDevice,
    WisunRenameState,
    WisunRenameStatus,
    WisunRenameTone,
)
from src.core.gateway.use_cases.services.wisun_reporting import ERROR_COMPONENT, SEVERITY_HIGH, SEVERITY_MEDIUM
from src.core.shared.bulk_jobs.state import JobStatus, TaskStatus
from src.core.shared.clock import epoch, monotonic, now, sleep

if TYPE_CHECKING:
    from collections.abc import AsyncIterator, Awaitable, Callable, Coroutine

    from src.core.gateway.ports import (
        RenameMeshNode,
        RenameMeshPort,
        RenameRecordPort,
        RunningWisunValues,
        WsbrdConfigWriterPort,
        WsbrdRadioPort,
    )
    from src.core.gateway.use_cases.services.wsbrd_gate import WsbrdGate, WsbrdGateHold
    from src.core.shared.ports import ErrorReportingPort, TaskSpawnerPort

log = logging.getLogger(__name__)

#: What the gate says holds it, completing "The mesh radio is busy with ...".
GATE_HOLDER = "a network rename"

#: Recorded once per rename when its record cannot be written. The rename goes
#: on, but a gateway-server restart would forget it.
ERROR_CODE_RECORD_FAILED = "wisun.rename_record_failed"

#: Recorded when the record on disk cannot be read at start-up, so a rename
#: that was running is not resumed.
ERROR_CODE_RECORD_UNREADABLE = "wisun.rename_record_unreadable"

#: Recorded when sending or a cancel stops on an unexpected error.
ERROR_CODE_STOPPED = "wisun.rename_stopped"

#: How long a rename resumed after a restart waits for a node to re-register
#: before counting it as gone. Nodes re-register on the next advertisement
#: (every 10 s), but one that lost its route can take a few minutes.
RESUME_GRACE_S = 300.0

#: How often a resumed rename looks again for a node that is not back yet.
_NODE_WAIT_S = 5.0

_NOT_SENT = (MeshNodeOfflineError, MeshNodeNotFoundError)


@dataclass(frozen=True)
class RenamePlan:
    """What a rename about to start found: both names and every node it will list.

    ``while_stopped`` is a rename of a stopped radio: no node is listed or sent.
    """

    old_name: str
    new_name: str
    nodes: tuple[RenameNode, ...]
    while_stopped: bool = False

    @property
    def online_macs(self) -> tuple[str, ...]:
        """The nodes it sends the new name to."""
        return tuple(n.mac for n in self.nodes if n.online)


class StoppedRenameSwitch(Protocol):
    """What a rename of a stopped radio needs of the switch (``NetworkSwitch``)."""

    async def check_while_stopped(self, new_name: str) -> str:
        """Check a rename of the stopped radio to ``new_name`` can run; the name devices use now.

        Raises:
            WisunPreconditionError: It cannot; nothing changed.
        """
        ...

    def launch_while_stopped(self, job_id: str, old_name: str, new_name: str) -> None:
        """Start moving the stopped radio to ``new_name`` for rename ``job_id``, in the background."""
        ...


@dataclass(frozen=True)
class SendBackSummary:
    """How sending a name back to the nodes went.

    Attributes:
        name: The name sent back.
        devices: Nodes it was sent to: every one that was sent the new name.
        reached: Of those, how many replied with it.
        unreached: The labels of the rest, sorted.
    """

    name: str
    devices: int
    reached: int
    unreached: tuple[str, ...]


class NetworkRename:
    """Runs one network rename at a time, from the first send to the switch or a cancel."""

    def __init__(
        self,
        *,
        gate: WsbrdGate,
        mesh: RenameMeshPort,
        describe: Callable[[str], tuple[Optional[str], Optional[str]]],
        radio: WsbrdRadioPort,
        read_running: Callable[[], Awaitable[Optional[RunningWisunValues]]],
        writer: WsbrdConfigWriterPort,
        records: RenameRecordPort,
        spawner: TaskSpawnerPort,
        error_reporter: Optional[ErrorReportingPort] = None,
        mesh_id: Optional[str] = None,
        runs_apps: Callable[[str], bool] = lambda _mac: False,
    ) -> None:
        """
        Args:
            describe: A node's name (when commissioned) and registered
                device kind by MAC, either None when unknown.
            mesh_id: The Wi-SUN mesh's id. A gateway can run a second mesh
                (Thread) on its other radio, and a rename reaches only the
                nodes on the Wi-SUN one. None on a gateway with one mesh,
                where every node is on it.
            runs_apps: Whether the node with this MAC reports the ``app``
                feature set, which only current firmware does.
        """
        self._gate = gate
        self._mesh = mesh
        self._describe = describe
        self._radio = radio
        self._read_running = read_running
        self._writer = writer
        self._records = records
        self._spawner = spawner
        self._errors = error_reporter
        self._mesh_id = mesh_id
        self._runs_apps = runs_apps
        self._switch: Optional[StoppedRenameSwitch] = None

        self._job: Optional[RenameJob] = None
        self._hold: Optional[WsbrdGateHold] = None
        self._pending: Optional[tuple[RenamePlan, WsbrdGateHold]] = None
        self._launched = False
        self._push_task: Optional[asyncio.Future[None]] = None
        self._cancel_task: Optional[asyncio.Future[None]] = None
        self._resume_deadline: Optional[float] = None
        self._stopping = False
        self._end_listeners: list[Callable[[str, WisunRenameState], None]] = []

        # The record is rewritten after every change. Writes are serialised
        # (they share one temp file) and coalesced: a writer that waited for
        # the lock writes the latest state and the ones behind it skip.
        self._persist_lock = asyncio.Lock()
        self._version = 0
        self._saved_version = 0
        self._saving: Optional[asyncio.Future[None]] = None
        self._write_failure_reported_for: Optional[str] = None

    # ── What the page and other features read ────────────────────────────

    def status(self) -> WisunRenameStatus:
        """The rename running now or the last one, and what a new one would take."""
        online = sum(1 for n in self._wisun_nodes() if n.online)
        job = self._job
        return WisunRenameStatus(
            job=build_rename_view(job, now=now(), now_epoch=epoch()) if job is not None else None,
            connected_devices=online,
            estimate=rename_estimate(online),
        )

    def devices(self) -> list[WisunRenameDevice]:
        """Every node in the current or last rename, by name; empty before the first."""
        job = self._job
        if job is None:
            return []
        now_epoch = epoch()
        return [device_view(t, now_epoch) for t in sorted(job.tasks(), key=lambda t: t.label)]

    def current_job(self) -> Optional[RenameJob]:
        """The rename running now or the last one; None before the first."""
        return self._job

    def is_active(self) -> bool:
        """Whether a rename is running: from its first send until it is switched or cancelled."""
        return self._job is not None and self._job.active

    def refuse_if_active(self, what: str) -> None:
        """Refuse ``what`` (e.g. "a firmware rollout") while a rename is running.

        Raises:
            NetworkRenameActiveError: A rename is running.
        """
        if self.is_active():
            raise NetworkRenameActiveError(what)

    def attach_switch(self, switch: StoppedRenameSwitch) -> None:
        """Give the rename the switch, which a rename of a stopped radio hands over to at once.

        Separate from the constructor because the switch is built with this
        rename (it ends the rename when it finishes).
        """
        self._switch = switch

    def add_end_listener(self, listener: Callable[[str, WisunRenameState], None]) -> None:
        """Call ``listener(job_id, state)`` when a rename ends (cancelled, done, rolled back...)."""
        self._end_listeners.append(listener)

    # ── Starting ─────────────────────────────────────────────────────────

    @asynccontextmanager
    async def preparing(self, new_name: str, *, while_stopped: bool = False) -> AsyncIterator[RenamePlan]:
        """Take the gate and check a rename to ``new_name`` can start; ``launch_job`` starts it.

        The body runs holding the gate. Unless it calls ``launch_job``, the
        gate is released when it ends, so a refused command changes nothing.

        Args:
            while_stopped: The admin confirmed a rename of a stopped radio,
                which sends no device the name. Refused when the radio is in
                the other state, since the admin confirmed the other dialog.

        Raises:
            WsbrdBusyError: Another radio operation (or rename) is running.
            WisunPreconditionError: Something stands in the way; nothing was sent.
        """
        hold = await self._gate.acquire(GATE_HOLDER)
        self._launched = False
        try:
            plan = await (self._preflight_stopped(new_name) if while_stopped else self._preflight(new_name))
            self._pending = (plan, hold)
            yield plan
        finally:
            self._pending = None
            if not self._launched:
                hold.release()

    def launch_job(self, job_id: str, new_name: str, actor: Optional[str]) -> None:
        """Start the rename prepared by ``preparing``, as job ``job_id``.

        Called by the network-rename command handler, so the rename is a
        command like every other fleet job. Inside ``preparing`` only.
        """
        if self._pending is None or self._pending[0].new_name != new_name:
            raise RuntimeError("launch_job runs only inside preparing(), for the name it checked")
        plan, hold = self._pending
        job = new_rename_job(job_id, old_name=plan.old_name, new_name=new_name, nodes=list(plan.nodes), actor=actor)
        if plan.while_stopped:
            self._launch_stopped(job, plan)
        else:
            self._push_task = self._spawner.spawn(self._run(job), name="wisun-rename")
        self._job = job
        self._hold = hold
        self._resume_deadline = None
        self._write_failure_reported_for = None
        self._launched = True
        log.info(
            "Network rename %s started: %s to %s, %d of %d devices online",
            job_id,
            plan.old_name,
            new_name,
            len(plan.online_macs),
            len(plan.nodes),
        )

    def _launch_stopped(self, job: RenameJob, plan: RenamePlan) -> None:
        if self._switch is None:
            raise RuntimeError("a rename of a stopped radio needs the switch attached")
        job.state = "switching"
        previous = self._job
        self._job = job
        try:
            self._switch.launch_while_stopped(job.id, plan.old_name, plan.new_name)
        except BaseException:
            self._job = previous
            raise

    async def _preflight_stopped(self, new_name: str) -> RenamePlan:
        if not is_valid_network_name(new_name):
            raise WisunPreconditionError(
                "A network name is 1 to 32 characters: letters, numbers, dots (.), dashes (-) or underscores (_)."
            )
        if self._switch is None:
            raise WisunPreconditionError("This gateway cannot rename the network while the mesh radio is stopped.")
        old_name = await self._switch.check_while_stopped(new_name)
        return RenamePlan(old_name=old_name, new_name=new_name, nodes=(), while_stopped=True)

    async def persist(self) -> None:
        """Write the current rename's record now (a rename of a stopped radio, as its switch starts)."""
        if self._job is not None:
            await self._save(self._job)

    async def _preflight(self, new_name: str) -> RenamePlan:
        if not is_valid_network_name(new_name):
            raise WisunPreconditionError(
                "A network name is 1 to 32 characters: letters, numbers, dots (.), dashes (-) or underscores (_)."
            )
        blocked = await asyncio.to_thread(self._writer.folders_not_writable)
        if blocked:
            folders = " and ".join(f"{name} folder" for name in blocked)
            raise WisunPreconditionError(
                f"The gateway server cannot write to the radio's {folders}, so it cannot rename the network. "
                "Run the gateway setup script (setup_part2.sh) again to give it access."
            )
        inspection = await self._radio.inspect()
        if inspection is None:
            raise WisunPreconditionError(
                "The gateway server cannot read the mesh radio's state, so it cannot rename the network now. "
                "Try again in a minute."
            )
        if inspection.status != "running":
            raise WisunPreconditionError(
                "The mesh radio is not running, so devices cannot be sent a new name. Reload the page to rename "
                "the network while the radio is stopped, or start the radio first."
            )
        running = await self._read_running()
        old_name = running.network_name if running is not None else None
        if not old_name:
            raise WisunPreconditionError(
                "The gateway cannot read the name the mesh radio is using, so it cannot rename the network now. "
                "Try again in a minute."
            )
        if old_name == new_name:
            raise WisunPreconditionError(f"The mesh is already using {new_name}.")
        on_mesh = self._wisun_nodes()
        app_nodes = sum(1 for n in on_mesh if self._runs_apps(n.mac))
        if app_nodes:
            # A node running current firmware stores a new name without switching to it and replies
            # in a form the rename does not read, so it never confirms, and
            # after the switch it stays off the mesh until power-cycled.
            who, they = (
                ("1 device on the mesh runs applications", "it")
                if app_nodes == 1
                else (f"{app_nodes} devices on the mesh run applications", "they")
            )
            raise WisunPreconditionError(
                f"{who}, which cannot take a new network name over the mesh yet: after the switch {they} would "
                "stay off the mesh until power-cycled. The network cannot be renamed while a node that runs "
                "applications is on it."
            )
        nodes = tuple(self._node(n) for n in on_mesh)
        return RenamePlan(old_name=old_name, new_name=new_name, nodes=nodes)

    def _wisun_nodes(self) -> list[RenameMeshNode]:
        """The nodes on the Wi-SUN mesh, online or not; every node when there is one mesh."""
        nodes = self._mesh.get_discovered_nodes()
        if self._mesh_id is None:
            return list(nodes)
        return [n for n in nodes if n.mesh_id == self._mesh_id]

    def _node(self, node: Any) -> RenameNode:
        name, device_type = self._describe(node.mac)
        return RenameNode(
            mac=node.mac,
            online=bool(node.online),
            name=name,
            device_type=device_type,
            last_heard=node.last_response_time,
        )

    # ── Sending the new name ─────────────────────────────────────────────

    async def _run(self, job: RenameJob) -> None:
        """Save the new rename, then send until every node has a result."""
        try:
            await self._save(job)
            if job.state == "pushing":
                await self._send_to_all(job)
            if job.state == "pushing" and not job.stop_requested:
                job.state = "ready_to_switch"
                await self._save(job)
                log.info("Network rename %s is ready to switch", job.id)
        except Exception as e:
            log.exception("Network rename %s stopped sending on an unexpected error", job.id)
            self._report(ERROR_CODE_STOPPED, SEVERITY_HIGH, f"The network rename stopped sending: {e!r}", job)
            if job.state == "pushing":
                for task in job.tasks():
                    if task.status in (TaskStatus.PENDING, TaskStatus.IN_PROGRESS):
                        task.sent = task.sent or task.status == TaskStatus.IN_PROGRESS
                        task.mark_failed("stopped")
                        task.reason = "no_reply"
                job.state = "ready_to_switch"
                await self._save(job)

    async def _send_to_all(self, job: RenameJob) -> None:
        queue = deque(t for t in job.tasks() if t.status == TaskStatus.PENDING)

        async def worker() -> None:
            while queue and not job.stop_requested and not self._stopping:
                await self._send_new_name(job, queue.popleft())

        await _run_workers(worker, min(RENAME_CONCURRENCY, len(queue)))

    async def _send_new_name(self, job: RenameJob, task: RenameTask) -> None:
        if not await self._node_is_back(task.target_id):
            task.mark_failed("went_offline")
            task.reason = "went_offline"
            await self._save(job)
            return
        task.mark_started()
        await self._save(job)
        outcome, reached = await self._tell(task.target_id, job.new_name)
        task.sent = task.sent or reached
        if outcome == "confirmed":
            task.mark_completed()
        else:
            task.mark_failed(outcome)
            task.reason = outcome
        await self._save(job)

    async def _tell(self, mac: str, name: str) -> tuple[SendOutcome, bool]:
        """Send ``wisun name <name>`` to one node, twice if it does not answer.

        A secure build refuses the line and changes nothing; the node is then
        asked its name, which it does answer over the mesh: one already renamed
        over USB is confirmed, any other needs the new name over USB.

        Returns:
            The outcome (``confirmed``, ``no_reply``, ``went_offline``,
            ``unexpected_reply`` or ``usb_only``) and whether the command may
            have reached it.
        """
        reached = False
        for _ in range(SEND_TRIES):
            try:
                reply = await self._mesh.send_command_in_poll_slot(mac, set_name_command(name))
            except _NOT_SENT:
                return "went_offline", reached
            except MeshNodeRpcError:
                return "unexpected_reply", True
            except MeshServiceUnavailableError:
                continue
            except Exception as e:  # noqa: BLE001 - a timeout or transport error: the command may have run
                log.debug("wisun name to %s: no reply (%r)", mac, e)
                reached = True
                continue
            if is_refusal(reply):
                return await self._read_back(mac, name), reached
            return ("confirmed" if name_in_set_reply(reply) == name else "unexpected_reply"), True
        return "no_reply", reached

    async def _read_back(self, mac: str, name: str) -> SendOutcome:
        """A secure node refused the new name: ``confirmed`` if it already holds it, else ``usb_only``."""
        try:
            reply = await self._mesh.send_command_in_poll_slot(mac, GET_NAME_COMMAND)
        except _NOT_SENT:
            return "went_offline"
        except Exception as e:  # noqa: BLE001 - it refused the rename either way
            log.debug("wisun name from %s: no reply (%r)", mac, e)
            return "usb_only"
        return "confirmed" if name_in_get_reply(reply) == name else "usb_only"

    async def _node_is_back(self, mac: str) -> bool:
        """Whether the node is online; after a restart, wait a while for it to re-register."""
        while True:
            node = self._mesh.get_node(mac)
            if node is not None and node.online:
                return True
            deadline = self._resume_deadline
            if deadline is None or monotonic() >= deadline or self._stopping:
                return False
            await sleep(_NODE_WAIT_S)

    # ── Cancel ───────────────────────────────────────────────────────────

    def cancel(self, job_id: str) -> None:
        """Stop the rename and send the running name back to every node that was sent the new one.

        Returns at once; the rename shows ``cancelling`` until it ends
        ``cancelled``.

        Raises:
            WisunPreconditionError: No such rename is running, or it can no
                longer be cancelled (it is switching or has ended).
        """
        job = self._job
        if job is None or job.id != job_id or job.state in END_STATES:
            raise WisunPreconditionError("There is no network rename to cancel.")
        if job.state == "cancelling":
            raise WisunPreconditionError("The network rename is already being cancelled.")
        if job.state == "switching":
            raise WisunPreconditionError("The gateway is switching to the new name, so the rename cannot be cancelled.")
        job.state = "cancelling"
        job.stop_requested = True
        self._cancel_task = self._spawner.spawn(self._run_cancel(job), name="wisun-rename-cancel")
        log.info("Network rename %s cancelled; sending the old name back", job.id)

    def request_cancel(self, job_id: str) -> bool:
        """``cancel``, answering whether it started rather than raising."""
        try:
            self.cancel(job_id)
        except WisunPreconditionError:
            return False
        return True

    async def _run_cancel(self, job: RenameJob) -> None:
        try:
            await self._save(job)
            push = self._push_task
            if push is not None and not push.done():
                await asyncio.wait({push})
            for task in job.tasks():
                if task.status in (TaskStatus.PENDING, TaskStatus.IN_PROGRESS):
                    task.status = TaskStatus.CANCELLED
            name = job.back_name or await self._running_name(job)
            await self.send_name_back(name)
            tone, headline, detail = cancelled_result(job)
        except Exception as e:
            log.exception("Cancelling network rename %s stopped on an unexpected error", job.id)
            self._report(ERROR_CODE_STOPPED, SEVERITY_HIGH, f"Cancelling the network rename stopped: {e!r}", job)
            tone, headline = "error", "The cancel did not finish"
            detail = (
                f"The gateway stopped partway through sending {job.back_name or job.old_name} back to devices. "
                f"Devices that did not get it keep {job.new_name} and go offline the next time they reconnect."
            )
        await self._end(job, "cancelled", tone, headline, detail)

    async def _running_name(self, job: RenameJob) -> str:
        """The name the radio is using now, which is the one devices go back to."""
        try:
            running = await self._read_running()
        except Exception:  # noqa: BLE001 - fall back to the name recorded at the start
            log.warning("Could not read the running network name; sending back %s", job.old_name, exc_info=True)
            running = None
        name = running.network_name if running is not None else None
        return name or job.old_name

    async def send_name_back(self, name: str) -> SendBackSummary:
        """Send ``name`` to every node that was sent the new name, and say how many took it.

        A cancel uses it with the running name, and the switch's undo with the
        old one. A node already sent ``name`` (before a restart) is not sent it
        again. Each node's result is kept on its task (``back``) and saved.
        """
        job = self._job
        if job is None:
            raise WisunPreconditionError("There is no network rename.")
        if job.back_name != name:
            for task in job.tasks():
                task.back = None
            job.back_name = name
        await self._save(job)
        queue = deque(t for t in job.sent_tasks() if t.back is None)

        async def worker() -> None:
            while queue and not self._stopping:
                task = queue.popleft()
                outcome: SendOutcome = "went_offline"
                if await self._node_is_back(task.target_id):
                    outcome, _ = await self._tell(task.target_id, name)
                task.back = "reached" if outcome == "confirmed" else outcome
                await self._save(job)

        await _run_workers(worker, min(RENAME_CONCURRENCY, len(queue)))
        sent = job.sent_tasks()
        unreached = tuple(sorted(t.label for t in sent if t.back != "reached"))
        return SendBackSummary(name=name, devices=len(sent), reached=len(sent) - len(unreached), unreached=unreached)

    # ── The switch (driven by the code that moves the radio) ─────────────

    async def begin_switch(self, job_id: str, new_name: str) -> None:
        """Mark a rename that is ready to switch as switching to ``new_name``.

        The rename keeps the gate, so the caller moves the radio under it and
        must end the rename with ``end_switch`` however that goes.

        Raises:
            WisunPreconditionError: No rename to ``new_name`` is ready to switch.

        A secure node that refused the new name does not stop the switch: it
        stays on the old name until it is given the new one over USB, and the
        console's confirm names it, as it names the offline nodes.
        """
        job = self._job
        if job is None or job.id != job_id or job.state != "ready_to_switch" or job.new_name != new_name:
            raise WisunPreconditionError(f"There is no rename to {new_name} waiting to switch.")
        job.state = "switching"
        await self._save(job)

    async def abandon_switch(self, job_id: str) -> None:
        """Put a switching rename back to waiting: the switch stopped before it changed anything.

        The rename keeps the gate, so the operator can switch again or cancel.

        Raises:
            WisunPreconditionError: Rename ``job_id`` is not switching.
        """
        job = self._job
        if job is None or job.id != job_id or job.state != "switching":
            raise WisunPreconditionError("There is no network rename switching.")
        job.state = "ready_to_switch"
        await self._save(job)

    async def end_switch(self, state: WisunRenameState, tone: WisunRenameTone, headline: str, detail: str) -> None:
        """End a switching rename as ``done``, ``rolled_back`` or ``rollback_failed``, and free the gate."""
        job = self._job
        if job is None or job.state != "switching":
            raise WisunPreconditionError("There is no network rename switching.")
        if state not in ("done", "rolled_back", "rollback_failed"):
            raise ValueError(f"A switch cannot end as {state}")
        await self._end(job, state, tone, headline, detail)

    # ── Ending ───────────────────────────────────────────────────────────

    async def _end(
        self, job: RenameJob, state: WisunRenameState, tone: WisunRenameTone, headline: str, detail: str
    ) -> None:
        job.state = state
        job.tone, job.headline, job.detail = tone, headline, detail
        job.finished_at = now()
        job.push.status = {"done": JobStatus.COMPLETED, "cancelled": JobStatus.CANCELLED}.get(state, JobStatus.FAILED)
        job.push.completed_at = job.finished_at
        # Free the gate in the same step that ends the job, before the record
        # write suspends: from here the status reads the rename as over, so a
        # caller that sees that must find the radio free. A crash during the
        # write leaves the record as it was, which a restart resumes either way.
        if self._hold is not None:
            self._hold.release()
            self._hold = None
        await self._save(job)
        log.info("Network rename %s ended %s: %s", job.id, state, detail)
        for listener in self._end_listeners:
            try:
                listener(job.id, state)
            except Exception:
                log.exception("A network rename end listener failed")

    # ── The record ───────────────────────────────────────────────────────

    async def _save(self, job: RenameJob) -> None:
        """Write the record with every change so far; coalesced with other writers."""
        self._version += 1
        await self._persist(job)

    async def _persist(self, job: RenameJob) -> None:
        async with self._persist_lock:
            previous = self._saving
            if previous is not None and not previous.done():
                # A write cut off by a cancellation still runs in its thread.
                await asyncio.wait({previous})
            if self._saved_version == self._version:
                return
            version = self._version
            record = job_to_record(job)
            saving: asyncio.Future[None] = asyncio.ensure_future(asyncio.to_thread(self._records.save, record))
            self._saving = saving
            await asyncio.wait({saving})
            error = saving.exception()
            if error is None:
                self._saved_version = version
                return
            log.error("Could not write the network rename's record: %s", error)
            if self._write_failure_reported_for != job.id:
                self._write_failure_reported_for = job.id
                self._report(
                    ERROR_CODE_RECORD_FAILED,
                    SEVERITY_MEDIUM,
                    f"The network rename's record could not be written, so a restart would forget it: {error}",
                    job,
                )

    async def restore(self) -> None:
        """Load the saved rename at start-up and carry on with it.

        Call before anything else can take the wsbrd gate. A rename that was
        active takes the gate again; one that was sending, or cancelling,
        resumes; one that had ended is shown but holds nothing. A rename that
        was ``switching`` is left switching, holding the gate, for the switch
        to resolve.
        """
        try:
            record = await asyncio.to_thread(self._records.load)
            if record is None:
                return
            job = job_from_record(record)
        except (OSError, ValueError, TypeError, RenameRecordError) as e:
            log.warning("The network rename's record cannot be read, so it is ignored: %s", e)
            self._report(
                ERROR_CODE_RECORD_UNREADABLE,
                SEVERITY_MEDIUM,
                f"The network rename's record cannot be read, so a rename that was running is not resumed: {e}",
                None,
            )
            return
        for task in job.tasks():
            if task.status == TaskStatus.IN_PROGRESS:
                # Cut off mid-send: it may have taken the name. Send it again.
                task.status = TaskStatus.PENDING
                task.sent = True
        self._job = job
        if not job.active:
            return
        job.resumed = True
        self._hold = await self._gate.acquire(GATE_HOLDER)
        self._resume_deadline = monotonic() + RESUME_GRACE_S
        log.info("Network rename %s resumed after a restart in state %s", job.id, job.state)
        if job.state == "pushing":
            self._push_task = self._spawner.spawn(self._run(job), name="wisun-rename")
        elif job.state == "cancelling":
            job.stop_requested = True
            self._cancel_task = self._spawner.spawn(self._run_cancel(job), name="wisun-rename-cancel")

    async def stop(self) -> None:
        """For shutdown: stop sending, and leave the record as things stand so a restart resumes."""
        self._stopping = True
        tasks = {t for t in (self._push_task, self._cancel_task) if t is not None and not t.done()}
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.wait(tasks)
        if self._job is not None:
            await self._persist(self._job)

    def _report(self, code: str, severity: int, message: str, job: Optional[RenameJob]) -> None:
        if self._errors is None:
            return
        context: dict[str, Any] = {"job_id": job.id, "state": job.state} if job is not None else {}
        self._errors.report(
            error_code=code, severity=severity, component=ERROR_COMPONENT, message=message, context=context
        )


async def _run_workers(worker: Callable[[], Coroutine[Any, Any, None]], count: int) -> None:
    """Run ``count`` copies of ``worker`` until all return; cancel the rest if one fails or this is cancelled."""
    if count <= 0:
        return
    workers = {asyncio.ensure_future(worker()) for _ in range(count)}
    try:
        await asyncio.gather(*workers)
    finally:
        for w in workers:
            w.cancel()
        await asyncio.wait(workers)
