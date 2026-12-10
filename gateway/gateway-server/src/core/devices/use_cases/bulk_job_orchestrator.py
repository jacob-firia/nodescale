# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""BulkJobOrchestrator — bulk job lifecycle and background orchestration loop.

Responsibilities:
- Run the background orchestration loop (process jobs, clean up old ones)
- Create, cancel and retry fleet property jobs, and query every job
- Write each task's batch through the canonical write function

A pack whose commands run as bulk jobs of their own kind subclasses the
orchestrator: it queues its jobs with ``_enqueue``, runs their tasks in
``_execute_task``, recreates a retried one in ``_retry_job`` and does any
per-pass work of its own in ``_on_pass``, and names the device kind its jobs'
targets are in ``target_kind``, so a task whose device is gone says what is
gone in the kind's words (``DeviceKind.label``). Every job, whatever its kind,
shares the one registry, so the job routes list, cancel and retry them alike.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import uuid
from typing import TYPE_CHECKING, Any, Optional

from src.core.devices.use_cases.commands.command_status_port import (
    CommandStatusPort,
    NoopCommandStatusPort,
)
from src.core.observability.use_cases.event_kind import CommandStatus
from src.core.shared.bulk_jobs import BulkJob, JobRegistry
from src.core.shared.bulk_jobs.state import JobStatus, TaskStatus
from src.core.shared.clock import now, sleep

if TYPE_CHECKING:
    from uuid import UUID

log = logging.getLogger(__name__)

# Maximum tasks to process per orchestration cycle
MAX_TASKS_PER_CYCLE = 5

_JOB_TTL_HOURS = 24  # Keep terminal jobs for 24 hours (in-memory, no flash writes)

_JOB_TO_CMD_STATUS: dict[JobStatus, CommandStatus] = {
    JobStatus.COMPLETED: CommandStatus.COMPLETED,
    JobStatus.PARTIAL: CommandStatus.PARTIAL,
    JobStatus.FAILED: CommandStatus.FAILED,
    JobStatus.CANCELLED: CommandStatus.CANCELLED,
}

# What a fleet-wide set_properties job may write.
#
# A rule decides it, not a list of names, and the rule is the one its own
# invariant test states: **only RW_NV is coherent at fleet scale.** A fleet
# write reaches devices that are offline right now. An RW_NV target is recorded
# and delivered when they come back, and the job's status says how many are
# still converging. A volatile property cannot be queued (a one-shot gets
# its verdict within a poll and is never parked), so a fleet job carrying one
# would quietly mean "everything that happened to be awake", with no way to tell
# which rows took it.
#
# So the rule is enforced structurally instead of remembered:
#   1. the property must exist in the registry,
#   2. its access must be RW_NV — persistent, therefore queueable,
#   3. it must not be owned by something that composes it with others.
#
# (3) covers two families. ORCHESTRATION_OWNED (fw*set, fwMainCmt, do_id, app.set) belongs
# to the rollout coordinator and the identify handler. The other is a pack's: a
# property that is one part of a whole the pack composes (written together with
# others, or only by a job of the pack's own) is listed in the fleet refusals
# of the pack's write policy, and a generic fleet write of it would half-set
# that whole.


def fleet_write_refusal(feature_set: str, prop_name: str) -> str | None:
    """Why this property may not be written fleet-wide, or None if it may."""
    from src.core.devices.constants.commissioned_property import COMMISSIONED_FEATURE_SET, COMMISSIONED_PROPERTY
    from src.core.devices.rules.write_policies import WRITE_POLICIES
    from src.core.devices.use_cases.commands.commands_domain import is_orchestration_owned
    from src.mesh.feature_encoder import PropAccess
    from src.mesh.features_desc import get_registry

    fs = get_registry().features.get(feature_set)
    if fs is None:
        return f"{feature_set}.{prop_name}: unknown feature set"
    prop = fs.get_prop_by_name(prop_name)
    if prop is None:
        return f"{feature_set}.{prop_name}: unknown property"
    if (feature_set, prop_name) == (COMMISSIONED_FEATURE_SET, COMMISSIONED_PROPERTY):
        return (
            f"{feature_set}.{prop_name}: the service state, which only PATCH "
            f"/nodes/{{id}}/commissioned changes, one node at a time with who and why recorded"
        )
    if is_orchestration_owned(feature_set, prop_name):
        return (
            f"{feature_set}.{prop_name}: owned by an external coordinator "
            f"(firmware rollout / identify), so a fleet job would fight its owner"
        )
    if (pack_reason := WRITE_POLICIES.fleet_refusal(feature_set, prop_name)) is not None:
        return f"{feature_set}.{prop_name}: {pack_reason}"
    if prop.access != PropAccess.RW_NV:
        return (
            f"{feature_set}.{prop_name}: access is {prop.access.name}, not RW_NV. "
            f"A fleet write reaches devices that are offline right now; only a "
            f"persistent property can be queued for them, so this job would "
            f"silently cover only the reachable subset"
        )
    return None


class BulkJobOrchestrator:
    """Manages bulk job lifecycle and background orchestration loop.

    This class owns:
    - The background asyncio task running the orchestration loop
    - Property job creation, and every job's cancellation, retry and query
    - Task execution via mesh (set_device_properties)

    A pack's subclass adds its own job kinds through the hooks the module
    docstring names.
    """

    #: The component the loop's supervised task reports a crash under.
    task_component = "bulk_jobs"

    #: The device kind the jobs' targets are. A task whose device is gone is
    #: failed in the kind's label ("Soil probe N-9 not found"), or as a
    #: "Device" when the kind is unset or has no label.
    target_kind: str | None = None

    def __init__(
        self,
        store: Any,
        mesh_service: Any,
        job_registry: Any = None,
        status_port: CommandStatusPort | None = None,
    ) -> None:
        """Initialize orchestrator with dependencies.

        Args:
            store: StorePort instance for node config and node data lookups
            mesh_service: MeshServicePort for mesh node access and property writes
            job_registry: JobRegistry for job storage (optional, creates default)
            status_port: CommandStatusPort for status transitions (optional, Noop default)
        """
        self._store = store
        self._mesh_service = mesh_service
        self._job_registry = job_registry or JobRegistry(ttl_hours=_JOB_TTL_HOURS)
        self._status: CommandStatusPort = status_port or NoopCommandStatusPort()
        self._task: Optional[asyncio.Task[Any]] = None
        # Checked at the top of every orchestration pass. Cancellation is the
        # request to stop; this flag is the guarantee, and the loop needs both.
        self._stopping = False
        # Set by _enqueue, as each job is created, to cut the orchestration
        # loop's sleep short, so a new job reaches its first processing pass in
        # milliseconds instead of waiting out the remainder of the poll interval.
        self._wake: asyncio.Event = asyncio.Event()

    # =====================================================================
    # Lifecycle
    # =====================================================================

    def start(self) -> None:
        """Start the background orchestration loop."""
        from src.infrastructure.tasks.supervised_task import create_supervised_task

        self._task = create_supervised_task(
            self._orchestration_loop(),
            component=self.task_component,
            name="bulk-job-orchestration",
        )
        log.info("BulkJobOrchestrator started")

    async def stop(self) -> None:
        """Stop the orchestration loop gracefully.

        The flag is set before the cancel and is what actually ends the loop.
        Cancellation alone is not a guarantee: a coroutine can consume a
        CancelledError and carry on, and when that happens the awaiting stop
        never returns. Checking a flag at the top of each pass means the loop
        ends on the next iteration whether or not the cancel is honoured.
        """
        self._stopping = True
        if self._task:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
        log.info("BulkJobOrchestrator stopped")

    # =====================================================================
    # Background Loop
    # =====================================================================

    async def _orchestration_loop(self) -> None:
        """Background loop: process the jobs, drop old ones, run the subclass's pass."""
        poll_interval = 10  # seconds

        while not self._stopping:
            try:
                await self._process_bulk_jobs()
                self._cleanup_old_jobs()
                self._on_pass()
            except Exception as e:
                log.error("Error in bulk job orchestration loop: %s", e, exc_info=True)

            await self._sleep_or_wake(poll_interval)

    async def _sleep_or_wake(self, seconds: float) -> None:
        """Sleep between passes, but return early when a job is created.

        A freshly created job must not wait out the remainder of the sleep:
        until its first processing pass records the operator's desired value
        in the PropertySyncManager, every view-model recompute still carries
        the pre-write target, so any view-model push in that window walks the
        UI back to the stale value. Waking the loop on job creation
        shrinks that window from up to a full poll interval to milliseconds.

        Races the shared clock's ``sleep`` (so TestClock-driven runs keep
        their semantics) against the wake event; whichever finishes first
        wins, and the loser is cancelled.
        """
        sleep_task = asyncio.ensure_future(sleep(seconds))
        wake_task = asyncio.ensure_future(self._wake.wait())
        try:
            await asyncio.wait({sleep_task, wake_task}, return_when=asyncio.FIRST_COMPLETED)
        finally:
            sleep_task.cancel()
            wake_task.cancel()
            # Reaping the losers with asyncio.wait, not by awaiting each one
            # under suppress(CancelledError). Awaiting them here runs inside
            # this coroutine, so a cancellation aimed at the *loop* arrives at
            # that await and the suppress eats it — the loop then continues and
            # the caller in stop() waits forever on a task that will not end.
            # asyncio.wait neither raises the helpers' cancellation nor consumes
            # this coroutine's own.
            await asyncio.wait({sleep_task, wake_task})
            # A wake landing between the race settling and this clear is not
            # lost: the loop runs a full processing pass immediately after
            # this method returns, which picks that job up anyway.
            self._wake.clear()

    # =====================================================================
    # Job Processing
    # =====================================================================

    async def _process_bulk_jobs(self) -> None:
        """Process pending bulk jobs.

        Processes up to MAX_TASKS_PER_CYCLE pending tasks per call.
        Jobs transition from QUEUED -> IN_PROGRESS -> COMPLETED/FAILED.
        """
        tasks_processed = 0

        for job in self._job_registry.list_active():
            # Start the job if it's queued
            if job.status == JobStatus.QUEUED:
                job.status = JobStatus.IN_PROGRESS
                job.started_at = now()
                log.info("Started bulk job %s: %d tasks", job.job_id, job.total_count)

            # Process pending tasks
            for target_id, task in job.tasks.items():
                if tasks_processed >= MAX_TASKS_PER_CYCLE:
                    return

                if task.status != TaskStatus.PENDING:
                    continue

                await self._execute_task(job, target_id)
                tasks_processed += 1

            # Check if job is complete -- delegate to shared compute_final_status
            if job.is_complete:
                job.status = job.compute_final_status()
                job.completed_at = now()
                log.info(
                    "Bulk job %s finished: %d completed, %d failed",
                    job.job_id,
                    job.completed_count,
                    job.failed_count,
                )
                if job.status in _JOB_TO_CMD_STATUS:
                    with contextlib.suppress(ValueError, KeyError):
                        self._status.transition(
                            command_id=uuid.UUID(job.job_id),
                            new_status=_JOB_TO_CMD_STATUS[job.status],
                            finished_at=job.completed_at,
                        )

    def _cleanup_old_jobs(self) -> None:
        """Clean up terminal bulk jobs older than the registry TTL."""
        removed = self._job_registry.cleanup()
        if removed:
            log.debug("Cleaned up %d old bulk job(s)", removed)

    def _on_pass(self) -> None:
        """Work a subclass does once per loop pass, after the jobs (none here)."""

    async def _execute_task(self, job: BulkJob, target_id: str) -> None:
        """Run one pending task of a job, by the job's operation.

        A subclass that adds a job kind handles its operation and passes the
        rest to this method.
        """
        operation = job.config.get("operation")
        if operation == "set_properties":
            await self._execute_property_task(job=job, target_id=target_id)
            return
        task = job.tasks.get(target_id)
        if task is not None:
            task.mark_failed(f"No runner for bulk job operation {operation!r}")

    def _retry_job(self, original: BulkJob, failed_ids: list[str]) -> Optional[BulkJob]:
        """A new job of the original's kind for the failed targets, or None for a kind this class does not run."""
        if original.config.get("operation") == "set_properties":
            return self.create_property_job(
                target_ids=failed_ids,
                properties=original.config["properties"],
            )
        return None

    def _enqueue(self, job: BulkJob) -> None:
        """Queue a created job and wake the loop to run its first pass now.

        The wake matters: until that first pass records the desired values in
        the PropertySyncManager, every view-model recompute still carries the
        pre-write target, so the job's first pass runs now, not up to a poll
        interval from now.
        """
        job.status = JobStatus.QUEUED
        self._job_registry.add(job)
        self._wake.set()

    # =====================================================================
    # Job Management (called by routes)
    # =====================================================================

    def create_property_job(
        self,
        target_ids: list[str],
        properties: dict[str, dict[str, Any]],
        command_id: UUID | None = None,
    ) -> BulkJob:
        """Create a new bulk set-properties job.

        Writes the same allowlisted property batch to every target device.
        Both allowlisted properties are RW_NV, so offline devices queue the
        write and receive it on reconnect, so the task completes on
        accept.

        Args:
            target_ids: Node ids of the devices to update
            properties: ``{feature_set: {prop_name: value}}`` batch; every
                property must satisfy fleet_write_refusal — known, RW_NV, and
                not orchestration-owned
            command_id: Reuse Command.command_id as job_id when provided

        Returns:
            BulkJob representing the created job

        Raises:
            ValueError: If any property is not fleet-writable
        """
        # Defense in depth: the route checks this too, and this is the guard that
        # holds for every other caller.
        refusals = sorted(
            reason
            for fs_name, props in properties.items()
            for prop_name in props
            if (reason := fleet_write_refusal(fs_name, prop_name)) is not None
        )
        if refusals:
            raise ValueError("Properties not allowed for fleet bulk write: " + "; ".join(refusals))
        if not any(props for props in properties.values()):
            raise ValueError("Property job requires at least one property to write")

        job_id = str(command_id) if command_id is not None else str(uuid.uuid4())

        config: dict[str, Any] = {
            "operation": "set_properties",
            "properties": properties,
        }

        job = BulkJob.create(
            job_id=job_id,
            target_ids=target_ids,
            config=config,
        )
        self._enqueue(job)

        prop_names = [f"{fs}.{p}" for fs, props in properties.items() for p in props]
        log.info(f"Created bulk property job {job_id}: properties={prop_names}, targets={len(target_ids)}")

        return job

    def retry_failed_tasks(self, job_id: str) -> Optional[BulkJob]:
        """Create a new job targeting only the failed tasks from a completed job.

        Returns the new job, or None if the original job doesn't exist
        or has no failed tasks.
        """
        original = self._job_registry.get(job_id)
        if not original:
            return None

        # Collect the failed targets
        failed_ids = [tid for tid, task in original.tasks.items() if task.status == TaskStatus.FAILED]
        if not failed_ids:
            return None

        # A new job of the same kind, targeting only the failed ones.
        return self._retry_job(original, failed_ids)

    def cancel_bulk_job(self, job_id: str) -> bool:
        """Cancel an active bulk job.

        Marks the job as CANCELLED and all pending/in-progress tasks
        as CANCELLED. Already completed or failed tasks are left unchanged.

        Args:
            job_id: The job ID to cancel

        Returns:
            True if job was found and cancelled, False if not found or
            already in a terminal state
        """
        result = self._job_registry.cancel(job_id)
        if result is None:
            return False

        log.info(
            f"Cancelled bulk job {job_id}: {result.completed_count} completed, "
            f"{result.failed_count} failed before cancellation"
        )

        return True

    def get_bulk_job(self, job_id: str) -> Optional[BulkJob]:
        """Get a bulk job by ID.

        Args:
            job_id: The job ID to look up

        Returns:
            BulkJob if found, None otherwise
        """
        return self._job_registry.get(job_id)

    def get_active_jobs(self) -> list[BulkJob]:
        """Get all non-completed bulk jobs.

        Returns:
            List of BulkJob for jobs not in a terminal state
        """
        return self._job_registry.list_active()

    def get_all_jobs(self) -> list[BulkJob]:
        """Get all bulk jobs (including completed, failed, cancelled).

        Returns all jobs still in the retention window (24h), sorted by
        created_at descending (most recent first).
        """
        return self._job_registry.list_all()

    # =====================================================================
    # Task Execution
    # =====================================================================

    def _target_noun(self) -> str:
        """What a job's target is called in a sentence: its kind's label, or "Device"."""
        from src.core.devices.rules.device_classification import kind_label

        return kind_label(self.target_kind) or "Device"

    async def _execute_property_task(self, job: BulkJob, target_id: str) -> None:
        """Execute a single set-properties task within a bulk job.

        Writes the job's property batch to the device through the canonical
        write function. Offline devices queue all-RW_NV batches,
        which counts as success here — delivery happens on reconnect.
        """
        task = job.tasks.get(target_id)
        if not task:
            log.warning("Cannot execute task: device %s not in job %s", target_id, job.job_id)
            return

        task.mark_started()

        try:
            from src.core.devices.node_queries import (
                get_config,
                get_config_by_device_id,
            )
            from src.core.devices.use_cases.commands.set_device_properties import set_device_properties
            from src.core.observability.use_cases.source_taxonomy import (
                SourceKind,
                SourceSubsystem,
            )

            config = get_config(self._store, target_id) or get_config_by_device_id(self._store, target_id)
            if not config:
                task.mark_failed(f"{self._target_noun()} {target_id} not found")
                return

            response = set_device_properties(
                self._store,
                self._mesh_service,
                config.node_id,
                job.config["properties"],
                source=(SourceKind.SYSTEM, SourceSubsystem.BULK_JOB_ORCHESTRATOR),
                request_id=f"cmd:{job.job_id}",
            )
            # Anything short of a whole-batch "queued" fails the task, including
            # the "partial" mixed-batch outcome. A bulk job the operator
            # started to change N properties has not done its work when one of
            # them was refused, and the per-property messages below say which.
            if response.status != "queued":
                errors = [msg for messages in (response.failed_properties or {}).values() for msg in messages]
                task.mark_failed("; ".join(errors) or f"Property write {response.status}")
                return
            task.mark_completed()
            log.debug("Property task completed: job=%s, device=%s", job.job_id, target_id)

        except Exception as e:
            task.mark_failed(str(e))
            log.error(
                "Property task error: job=%s, device=%s, error=%s",
                job.job_id,
                target_id,
                e,
                exc_info=True,
            )
