# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""A network rename's state, its saved record and what the page shows of it.

Pure rule. A rename moves the Wi-SUN network to a new name in two halves. The
first tells every connected node the new name with ``wisun name <new>``; a node
keeps its live link on the old name and uses the new one at its next join. The
second (the switch) moves the gateway itself. Between the two the operator
sees who got the name and decides to switch or cancel; a cancel sends the old
name back.

The rename is a ``BulkJob`` with one ``RenameTask`` per node the gateway knew
when it started, keyed by MAC, commissioned or not. A node online then is sent
the name; one offline is listed at once as not sent. Task status carries the
result:

=========== =================================================================
PENDING     not sent yet ("waiting")
IN_PROGRESS being sent ("sending")
COMPLETED   it replied with exactly the new name ("confirmed")
FAILED      no reply after 2 tries, went offline, or an unexpected reply
SKIPPED     offline when the rename started, so not sent ("offline")
CANCELLED   the rename was cancelled before its turn ("not_sent")
=========== =================================================================

``sent`` is kept apart from the result: a send that timed out may still have
run on the node with only its reply lost, so it counts as sent, and a cancel
sends the old name to every node that was sent the new one, not only to the
confirmed ones.

The record saved after every change (``job_to_record``) holds the ids, both
names, the state and every node with its result, so a gateway-server restart
resumes the rename where it was and a cancel still reaches the nodes.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Literal, Optional, cast, get_args

from src.core.devices.rules.device_classification import kind_label
from src.core.gateway.use_cases.schemas.gateway_schemas import (
    WisunRenameCounts,
    WisunRenameDevice,
    WisunRenameDeviceResult,
    WisunRenameJobView,
    WisunRenameSendBack,
    WisunRenameSendBackResult,
    WisunRenameState,
    WisunRenameTone,
)
from src.core.shared.bulk_jobs.state import BulkJob, BulkTask, JobStatus, TaskStatus

#: Nodes sent to at once. Each send also waits for a poll slot, so this adds
#: nothing to the poll load's ceiling; it bounds how much of it a rename takes.
RENAME_CONCURRENCY = 4

#: How often one node is sent the command when it does not answer.
SEND_TRIES = 2

#: Seconds one node's command takes, at best and at worst in normal use: one
#: round trip on a busy mesh is about 2.5 s typical and 7.5 s slow, plus the
#: wait for the node's poll to finish.
_SECONDS_PER_NODE_LOW = 3.0
_SECONDS_PER_NODE_HIGH = 5.0

#: The states in which a rename holds the radio to itself.
ACTIVE_STATES: frozenset[WisunRenameState] = frozenset({"pushing", "ready_to_switch", "cancelling", "switching"})

#: The states a rename can end in.
END_STATES: frozenset[WisunRenameState] = frozenset({"cancelled", "done", "rolled_back", "rollback_failed"})

MissReason = Literal["no_reply", "went_offline", "unexpected_reply", "offline", "usb_only"]
#: How sending a name to one node went.
SendOutcome = Literal["confirmed", "no_reply", "went_offline", "unexpected_reply", "usb_only"]
# A secure node refuses the name sent back over the mesh as it refuses a new one:
# it keeps the name it has until someone sets it over USB.
SendBackOutcome = Literal["reached", "no_reply", "went_offline", "unexpected_reply", "usb_only"]

RECORD_VERSION = 1

_REASON_TEXT: dict[str, str] = {
    "no_reply": f"No reply after {SEND_TRIES} tries",
    "went_offline": "Went offline",
    "unexpected_reply": "Unexpected reply",
    "usb_only": "Secure build: takes a new name only over USB",
}

#: How many names a result sentence lists before "and N more".
_NAMES_LISTED = 5


@dataclass
class RenameTask(BulkTask):
    """One node in a rename.

    Attributes:
        name: The device's name when it is commissioned, else None.
        device_type: Its registered device kind, else None.
        last_heard: When the gateway last heard from it (epoch seconds), else None.
        sent: The new name may have reached it.
        reason: Why it missed the name; set with FAILED and SKIPPED.
        back: The result of sending the old name back to it; None until then.
    """

    name: Optional[str] = None
    device_type: Optional[str] = None
    last_heard: Optional[float] = None
    sent: bool = False
    reason: Optional[MissReason] = None
    back: Optional[SendBackOutcome] = None

    @property
    def label(self) -> str:
        return self.name or self.target_id


@dataclass
class RenameJob:
    """A network rename: the per-node send job, both names, and where it stands.

    ``push.job_id`` is the rename's id, which is also its command id.
    """

    push: BulkJob
    old_name: str
    new_name: str
    state: WisunRenameState = "pushing"
    actor: Optional[str] = None
    #: The name being sent back to the nodes (a cancel); None before one.
    back_name: Optional[str] = None
    finished_at: Optional[datetime] = None
    tone: Optional[WisunRenameTone] = None
    headline: Optional[str] = None
    detail: Optional[str] = None
    #: Not saved: set when the job was loaded from its record after a restart.
    resumed: bool = field(default=False, compare=False)
    #: Not saved: asks the send loop to stop taking new nodes (a cancel).
    stop_requested: bool = field(default=False, compare=False)

    @property
    def id(self) -> str:
        return self.push.job_id

    @property
    def active(self) -> bool:
        return self.state in ACTIVE_STATES

    def tasks(self) -> list[RenameTask]:
        return [cast("RenameTask", t) for t in self.push.tasks.values()]

    def task(self, mac: str) -> RenameTask:
        return cast("RenameTask", self.push.tasks[mac])

    def sent_tasks(self) -> list[RenameTask]:
        return [t for t in self.tasks() if t.sent]


@dataclass(frozen=True)
class RenameNode:
    """A node the gateway knows when a rename starts."""

    mac: str
    online: bool
    name: Optional[str]
    device_type: Optional[str]
    last_heard: Optional[float]


def new_rename_job(
    job_id: str,
    *,
    old_name: str,
    new_name: str,
    nodes: list[RenameNode],
    actor: Optional[str],
) -> RenameJob:
    """A rename about to send: a task per node, the offline ones already marked not sent.

    With no node online there is nothing to send, so it starts ready to switch.
    """
    tasks: dict[str, BulkTask] = {}
    for node in nodes:
        task = RenameTask(target_id=node.mac, name=node.name, device_type=node.device_type, last_heard=node.last_heard)
        if not node.online:
            task.status = TaskStatus.SKIPPED
            task.reason = "offline"
        tasks[node.mac] = task
    push = BulkJob(job_id=job_id, config={"new_name": new_name}, tasks=tasks, user=actor or "system")
    push.status = JobStatus.IN_PROGRESS
    push.started_at = push.created_at
    online = any(node.online for node in nodes)
    return RenameJob(
        push=push,
        old_name=old_name,
        new_name=new_name,
        state="pushing" if online else "ready_to_switch",
        actor=actor,
    )


# ── Estimates ────────────────────────────────────────────────────────────


def rename_estimate(online: int) -> Optional[str]:
    """How long sending the name to ``online`` nodes takes, e.g. "about 2 to 4 minutes"."""
    if online <= 0:
        return None
    low = max(1, round(online * _SECONDS_PER_NODE_LOW / RENAME_CONCURRENCY / 60))
    high = max(low + 1, math.ceil(online * _SECONDS_PER_NODE_HIGH / RENAME_CONCURRENCY / 60))
    return f"about {low} to {high} minutes"


def _time_left(job: RenameJob, now: datetime) -> Optional[str]:
    """What is left of sending, from the pace so far (or the slow estimate before there is one)."""
    if job.state != "pushing":
        return None
    tasks = job.tasks()
    to_send = sum(1 for t in tasks if t.status in (TaskStatus.PENDING, TaskStatus.IN_PROGRESS))
    done = sum(1 for t in tasks if t.status in (TaskStatus.COMPLETED, TaskStatus.FAILED))
    started = job.push.started_at or job.push.created_at
    elapsed = (now - started).total_seconds()
    if done >= RENAME_CONCURRENCY and elapsed > 0 and not job.resumed:
        seconds = to_send * elapsed / done
    else:
        seconds = to_send * _SECONDS_PER_NODE_HIGH / RENAME_CONCURRENCY
    minutes = round(seconds / 60)
    if minutes < 1:
        return "Less than a minute left."
    return f"About {minutes} minute{'s' if minutes != 1 else ''} left."


# ── What the page shows ──────────────────────────────────────────────────


def _ago(seconds: float) -> str:
    if seconds < 60:
        return "less than a minute ago"
    if seconds < 3600:
        return f"{int(seconds // 60)} min ago"
    if seconds < 86400:
        return f"{int(seconds // 3600)} h ago"
    days = int(seconds // 86400)
    return f"{days} day{'s' if days != 1 else ''} ago"


def _result(task: RenameTask) -> WisunRenameDeviceResult:
    if task.status == TaskStatus.PENDING:
        return "waiting"
    if task.status == TaskStatus.IN_PROGRESS:
        return "sending"
    if task.status == TaskStatus.COMPLETED:
        return "confirmed"
    if task.status == TaskStatus.CANCELLED:
        return "not_sent"
    return task.reason or "no_reply"


def _reason(task: RenameTask, now_epoch: float) -> Optional[str]:
    result = _result(task)
    if result == "offline":
        if task.last_heard is None:
            return "Offline · never heard"
        return f"Offline · last heard {_ago(max(0.0, now_epoch - task.last_heard))}"
    if result == "not_sent":
        return "Not sent"
    return _REASON_TEXT.get(result)


def _missed(task: RenameTask) -> bool:
    return task.status in (TaskStatus.FAILED, TaskStatus.SKIPPED, TaskStatus.CANCELLED)


def device_view(task: RenameTask, now_epoch: float) -> WisunRenameDevice:
    """One node as the page lists it."""
    return WisunRenameDevice(
        id=task.target_id,
        label=task.label,
        type_label=kind_label(task.device_type),
        result=_result(task),
        reason=_reason(task, now_epoch),
        sent=task.sent,
        send_back=_send_back_result(task),
    )


def _send_back_result(task: RenameTask) -> Optional[WisunRenameSendBackResult]:
    if not task.sent:
        return None
    return task.back or "waiting"


def _counts(job: RenameJob) -> WisunRenameCounts:
    tasks = job.tasks()
    return WisunRenameCounts(
        devices=len(tasks),
        confirmed=sum(1 for t in tasks if t.status == TaskStatus.COMPLETED),
        missed=sum(1 for t in tasks if _missed(t)),
        to_send=sum(1 for t in tasks if t.status in (TaskStatus.PENDING, TaskStatus.IN_PROGRESS)),
        sent=sum(1 for t in tasks if t.sent),
        sent_unconfirmed=sum(1 for t in tasks if t.sent and t.status != TaskStatus.COMPLETED),
    )


def _progress(job: RenameJob) -> int:
    targets = [t for t in job.tasks() if t.status != TaskStatus.SKIPPED]
    if not targets or job.state != "pushing":
        return 100
    done = sum(1 for t in targets if t.status in (TaskStatus.COMPLETED, TaskStatus.FAILED, TaskStatus.CANCELLED))
    return round(100 * done / len(targets))


def _send_back_view(job: RenameJob) -> Optional[WisunRenameSendBack]:
    if job.back_name is None:
        return None
    sent = job.sent_tasks()
    reached = sum(1 for t in sent if t.back == "reached")
    missed = sum(1 for t in sent if t.back is not None and t.back != "reached")
    return WisunRenameSendBack(
        name=job.back_name,
        devices=len(sent),
        reached=reached,
        missed=missed,
        to_send=len(sent) - reached - missed,
        progress=100 if not sent else round(100 * (reached + missed) / len(sent)),
    )


def usb_only_tasks(job: RenameJob) -> list[RenameTask]:
    """The nodes that refused the new name over the mesh: secure builds, renamed only over USB."""
    return [t for t in job.tasks() if t.reason == "usb_only"]


def usb_only_note(job: RenameJob) -> Optional[str]:
    """What the switch costs the nodes that refused the new name over the mesh; None if none.

    The switch goes ahead with them, as with offline nodes, behind a confirm
    that names them: each stays on the old name, cut off from the gateway,
    until someone gives it the new name over USB. Refusing the switch instead
    would hold the whole site's rename on a visit to every secure node first.
    """
    usb = usb_only_tasks(job)
    if not usb:
        return None
    names = ", ".join(sorted(t.label for t in usb))
    if len(usb) == 1:
        return (
            f"1 device takes a new name only over USB (a secure build): {names}. "
            f"After the switch it stays offline until it is given {job.new_name} over USB."
        )
    return (
        f"{len(usb)} devices take a new name only over USB (secure builds): {names}. "
        f"After the switch each stays offline until it is given {job.new_name} over USB."
    )


def _note(job: RenameJob) -> Optional[str]:
    if job.state == "pushing":
        return f"Renaming to {job.new_name}: sending the new name to devices."
    if job.state == "ready_to_switch":
        usb = usb_only_note(job)
        if usb:
            return f"Renaming to {job.new_name}: waiting for you to switch. {usb}"
        return f"Renaming to {job.new_name}: waiting for you to switch."
    if job.state == "cancelling":
        return f"Cancelling the rename: sending {job.back_name or job.old_name} back to devices."
    if job.state == "switching":
        return f"Switching to {job.new_name}."
    return None


def build_rename_view(job: RenameJob, *, now: datetime, now_epoch: float) -> WisunRenameJobView:
    """What the page shows of a rename."""
    tasks = sorted(job.tasks(), key=lambda t: t.label)
    return WisunRenameJobView(
        id=job.id,
        old_name=job.old_name,
        new_name=job.new_name,
        state=job.state,
        active=job.active,
        started_at=job.push.started_at or job.push.created_at,
        finished_at=job.finished_at,
        counts=_counts(job),
        progress=_progress(job),
        time_left=_time_left(job, now),
        note=_note(job),
        missed_devices=[device_view(t, now_epoch) for t in tasks if _missed(t)],
        send_back=_send_back_view(job),
        tone=job.tone,
        headline=job.headline,
        detail=job.detail,
    )


# ── The cancel's result ──────────────────────────────────────────────────


def _devices(n: int) -> str:
    return f"{n} device{'s' if n != 1 else ''}"


def _names(labels: list[str]) -> str:
    """ "A", "A and B", "A, B and C", or the first few "and N more"."""
    shown = labels[:_NAMES_LISTED]
    rest = len(labels) - len(shown)
    if rest:
        return f"{', '.join(shown)} and {rest} more"
    if len(shown) == 1:
        return shown[0]
    return f"{', '.join(shown[:-1])} and {shown[-1]}"


def cancelled_result(job: RenameJob) -> tuple[WisunRenameTone, str, str]:
    """The tone, headline and text of a finished cancel, from what the send-back reached."""
    name = job.back_name or job.old_name
    sent = job.sent_tasks()
    if not sent:
        return "success", "Rename cancelled", f"No device had been sent {job.new_name}. Every device still uses {name}."
    unreached = sorted((t for t in sent if t.back != "reached"), key=lambda t: t.label)
    if not unreached:
        if len(sent) == 1:
            return "success", "Rename cancelled", f"The device that was sent the new name is back on {name}."
        return "success", "Rename cancelled", f"All {len(sent)} devices that were sent the new name are back on {name}."
    reached = len(sent) - len(unreached)
    back = f"{reached} of {_devices(len(sent))} {'is' if reached == 1 else 'are'} back on {name}."
    who = _names([t.label for t in unreached])
    if len(unreached) == 1:
        missed = f"{who} did not answer; if it took the new name, it goes offline the next time it reconnects."
    else:
        missed = f"{who} did not answer; if they took the new name, they go offline the next time they reconnect."
    return "warning", "Rename cancelled", f"{back} {missed}"


# ── The saved record ─────────────────────────────────────────────────────


def job_to_record(job: RenameJob) -> dict[str, Any]:
    """The job as the small JSON record kept in the backup folder."""
    return {
        "version": RECORD_VERSION,
        "jobId": job.id,
        "oldName": job.old_name,
        "newName": job.new_name,
        "state": job.state,
        "actor": job.actor,
        "startedAt": (job.push.started_at or job.push.created_at).isoformat(),
        "finishedAt": job.finished_at.isoformat() if job.finished_at else None,
        "backName": job.back_name,
        "tone": job.tone,
        "headline": job.headline,
        "detail": job.detail,
        "devices": [
            {
                "id": t.target_id,
                "name": t.name,
                "type": t.device_type,
                "lastHeard": t.last_heard,
                "status": t.status.value,
                "reason": t.reason,
                "sent": t.sent,
                "back": t.back,
            }
            for t in job.tasks()
        ],
    }


class RenameRecordError(ValueError):
    """A saved record this gateway-server cannot read."""


def _pick(value: Any, allowed: tuple[str, ...], what: str) -> Any:
    if value is not None and value not in allowed:
        raise RenameRecordError(f"unknown {what} {value!r}")
    return value


def job_from_record(record: dict[str, Any]) -> RenameJob:
    """The job a record describes, as it was when the record was written.

    Raises:
        RenameRecordError: The record is not one this version wrote.
    """
    try:
        if record.get("version") != RECORD_VERSION:
            raise RenameRecordError(f"record version {record.get('version')!r}")
        started = datetime.fromisoformat(record["startedAt"])
        tasks: dict[str, BulkTask] = {}
        for d in record["devices"]:
            task = RenameTask(
                target_id=str(d["id"]),
                status=TaskStatus(d["status"]),
                name=d.get("name"),
                device_type=d.get("type"),
                last_heard=d.get("lastHeard"),
                sent=bool(d.get("sent")),
                reason=_pick(d.get("reason"), get_args(MissReason), "reason"),
                back=_pick(d.get("back"), get_args(SendBackOutcome), "send-back result"),
            )
            tasks[task.target_id] = task
        push = BulkJob(job_id=str(record["jobId"]), config={"new_name": record["newName"]}, tasks=tasks)
        push.created_at = started
        push.started_at = started
        push.status = JobStatus.IN_PROGRESS
        finished = record.get("finishedAt")
        return RenameJob(
            push=push,
            old_name=str(record["oldName"]),
            new_name=str(record["newName"]),
            state=_pick(record["state"], get_args(WisunRenameState), "state"),
            actor=record.get("actor"),
            back_name=record.get("backName"),
            finished_at=datetime.fromisoformat(finished) if finished else None,
            tone=_pick(record.get("tone"), get_args(WisunRenameTone), "tone"),
            headline=record.get("headline"),
            detail=record.get("detail"),
        )
    except (KeyError, TypeError, ValueError) as e:
        if isinstance(e, RenameRecordError):
            raise
        raise RenameRecordError(str(e)) from e
