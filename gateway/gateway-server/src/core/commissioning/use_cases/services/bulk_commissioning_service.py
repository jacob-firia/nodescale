# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Bulk commissioning service for batch node configuration."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import uuid
from typing import TYPE_CHECKING, Any, Optional

from src.core.commissioning.use_cases.commands.commissioned_hooks import run_commissioned_hooks
from src.core.commissioning.use_cases.schemas import (
    BulkCommissioningJobState,
    BulkCommissioningTaskState,
    JobStatus,
    TaskStatus,
)
from src.core.devices.node_queries import get_config
from src.core.devices.use_cases.commands.set_commissioned import set_commissioned
from src.core.devices.use_cases.commands.set_device_properties import set_device_properties
from src.core.observability.use_cases.event_kind import CommandStatus
from src.core.observability.use_cases.source_taxonomy import SourceKind, SourceSubsystem
from src.core.shared.clock import now, sleep

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence
    from datetime import datetime
    from uuid import UUID

    from src.core.devices.ports import AuditLogRepoPort, MeshServicePort, StorePort
    from src.core.devices.use_cases.commands.command_status_port import CommandStatusPort
    from src.core.shared.ports import TaskSpawnerPort

log = logging.getLogger(__name__)

_JOB_TO_CMD_STATUS: dict[JobStatus, CommandStatus] = {
    JobStatus.COMPLETED: CommandStatus.COMPLETED,
    JobStatus.FAILED: CommandStatus.FAILED,
    JobStatus.CANCELLED: CommandStatus.CANCELLED,
}


class BulkCommissioningService:
    """Service for managing batch bulk commissioning jobs.

    Handles:
    - Creating bulk install parameter jobs
    - Orchestrating property application across multiple nodes
    - Tracking job and task progress
    - Triggering expedited polls for immediate sync
    """

    def __init__(
        self,
        store: StorePort,
        mesh_service: MeshServicePort,
        spawner: TaskSpawnerPort,
        status_port: CommandStatusPort | None = None,
        audit_log_repo: AuditLogRepoPort | None = None,
        on_commissioned: Sequence[Callable[[str, datetime], None]] = (),
        install_feature_set: str | None = None,
    ):
        """Initialize bulk commissioning service.

        Args:
            store: Central data StorePort for NodeConfig lookups and updates
            mesh_service: MeshServicePort for node lookups and property setting
            spawner: Starts the orchestration loop as a supervised task
            status_port: CommandStatusPort for lifecycle transitions (optional, Noop default)
            audit_log_repo: Audit sink for the commissioning rows this service
                produces. Optional so tests and offline callers can skip it,
                but every wired path passes one — a fleet commissioning that
                leaves no record of who ran it is the defect this replaced.
            on_commissioned: What the packs start when a device is commissioned
                (``PackServices.on_device_commissioned``), called once each
                node is in service.
            install_feature_set: The feature set an install job's parameters
                are written to (``PackRegistration.install_feature_set``). Without
                one, an install job's tasks fail and say so.
        """
        from src.core.devices.use_cases.commands.command_status_port import NoopCommandStatusPort

        self._store = store
        self._mesh_service = mesh_service
        self._spawner = spawner
        self._audit_log_repo = audit_log_repo
        self._on_commissioned = tuple(on_commissioned)
        self._install_feature_set = install_feature_set
        self._jobs: dict[str, BulkCommissioningJobState] = {}
        self._orchestration_task: Optional[asyncio.Task[Any]] = None
        self._running = False
        self._poll_interval = 5  # seconds between orchestration checks
        self._status = status_port or NoopCommandStatusPort()

    def start(self) -> None:
        """Start the bulk commissioning service orchestration loop."""
        if self._running:
            log.warning("BulkCommissioningService already running")
            return

        self._running = True
        self._orchestration_task = self._spawner.spawn(self._orchestration_loop(), name="bulk-commissioning")
        log.info("BulkCommissioningService started")

    async def stop(self) -> None:
        """Stop the bulk commissioning service."""
        self._running = False
        if self._orchestration_task:
            self._orchestration_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._orchestration_task
        log.info("BulkCommissioningService stopped")

    async def _orchestration_loop(self) -> None:
        """Background loop to process bulk commissioning jobs."""
        while self._running:
            try:
                await sleep(self._poll_interval)

                # Process active jobs
                for job_id, job in list(self._jobs.items()):
                    if job.status == JobStatus.PENDING:
                        job.status = JobStatus.IN_PROGRESS
                        job.started_at = now()
                        log.info("Started bulk commissioning job %s", job_id)

                    if job.status == JobStatus.IN_PROGRESS:
                        await self._process_job(job)

                        # Check if job is complete
                        if job.completed_tasks == job.total_tasks:
                            job.status = JobStatus.COMPLETED if job.failed_tasks == 0 else JobStatus.FAILED
                            job.completed_at = now()
                            log.info(
                                "Bulk commissioning job %s %s: %d/%d succeeded",
                                job_id,
                                job.status.value,
                                job.completed_tasks - job.failed_tasks,
                                job.total_tasks,
                            )
                            if job.status in _JOB_TO_CMD_STATUS:
                                with contextlib.suppress(ValueError, KeyError):
                                    self._status.transition(
                                        command_id=uuid.UUID(job.job_id),
                                        new_status=_JOB_TO_CMD_STATUS[job.status],
                                        finished_at=job.completed_at,
                                    )

                        # Check timeout
                        elif job.started_at:
                            elapsed = (now() - job.started_at).total_seconds()
                            if elapsed > job.timeout_seconds:
                                job.status = JobStatus.FAILED
                                job.completed_at = now()
                                log.warning(f"Bulk commissioning job {job_id} timed out after {elapsed:.0f}s")
                                with contextlib.suppress(ValueError, KeyError):
                                    self._status.transition(
                                        command_id=uuid.UUID(job.job_id),
                                        new_status=CommandStatus.FAILED,
                                        finished_at=job.completed_at,
                                    )

            except asyncio.CancelledError:
                break
            except Exception:
                log.exception("Error in bulk commissioning orchestration loop")

    async def _process_job(self, job: BulkCommissioningJobState) -> None:
        """Process pending tasks in a job.

        Args:
            job: The bulk commissioning job to process
        """
        for task in job.tasks:
            if task.status != TaskStatus.PENDING:
                continue

            await self._execute_task(job, task)

    def _fail_task(self, task: BulkCommissioningTaskState, message: str) -> None:
        """Mark a task as failed with a message.

        Args:
            task: Task to mark as failed
            message: Error description
        """
        task.status = TaskStatus.FAILED
        task.error_message = message
        task.completed_at = now()
        log.warning("Task failed: %s", message)

    async def _execute_task(self, job: BulkCommissioningJobState, task: BulkCommissioningTaskState) -> None:
        """Execute a single bulk commissioning task.

        Args:
            job: Parent job
            task: Task to execute
        """
        task.status = TaskStatus.IN_PROGRESS
        task.started_at = now()

        if self._install_feature_set is None:
            self._fail_task(task, "No installed pack names a feature set for install parameters")
            return

        try:
            # Check node exists in StorePort
            config = get_config(self._store, task.node_id)
            if not config:
                self._fail_task(task, f"Node {task.node_id} not found")
                return

            # Check node is online via MeshServicePort
            node = self._mesh_service.get_node(config.device_id)
            if not node:
                self._fail_task(task, f"Node {task.node_id} is not on the mesh")
                return

            from src.mesh import ConnectionStatus

            if node.status != ConnectionStatus.ONLINE:
                self._fail_task(task, f"Node {task.node_id} is offline")
                return

            # Attribution: tag each bulk-commissioning write with the
            # orchestrator's typed source plus a request_id tying the install
            # property change back to the job ID.
            #
            # Apply properties via set_device_properties use case
            properties = {self._install_feature_set: job.install_params}
            result = set_device_properties(
                self._store,
                self._mesh_service,
                task.node_id,
                properties,
                source=(SourceKind.SYSTEM, SourceSubsystem.BULK_COMMISSIONING),
                request_id=f"cmd:{job.job_id}",
            )

            if result.status == "queued":
                # Properties queued, expedited poll will trigger sync
                # Mark as completed - the expedited poll mechanism handles the rest
                task.status = TaskStatus.COMPLETED
                task.completed_at = now()

                # Mark node as commissioned
                self._mark_node_commissioned(
                    task.node_id,
                    actor=job.actor,
                    request_id=f"cmd:{job.job_id}",
                )

                log.info("Bulk commissioning task for %s queued for sync", task.node_id)
            elif result.status == "invalid":
                self._fail_task(task, f"Invalid properties: {result.failed_properties}")
            else:
                # "failed" or the "partial" mixed-batch outcome. Commissioning
                # is all-or-nothing for the device: a half-applied install config
                # is not a commissioned device.
                self._fail_task(task, f"Properties {result.status}: {result.failed_properties}")

        except Exception as e:
            task.status = TaskStatus.FAILED
            task.error_message = str(e)
            task.completed_at = now()
            log.exception("Error executing bulk commissioning task for %s", task.node_id)

    def _mark_node_commissioned(self, node_id: str, *, actor: str, request_id: str | None = None) -> None:
        """Put a node into service, then tell the packs.

        Delegates the state change to ``set_commissioned`` — the one audited
        path — rather than writing the row itself, so a fleet commissioning
        leaves an audit row and the ``commissioned_at``/``commissioned_by``
        stamp, and the device is told. A raw ORM write would be redundant
        besides: the Store's persistence callback flushes the same row.

        Args:
            node_id: The node ID to put into service
            actor: Who is responsible, carried from the job's originating command
            request_id: Ties the device write back to the job

        Failures are logged rather than raised: the task's install properties are
        already queued, and losing the whole task over the bookkeeping half would
        leave a configured device that no longer reports as being commissioned.
        """
        try:
            set_commissioned(
                self._store,
                self._mesh_service,
                node_id,
                commissioned=True,
                actor=actor,
                source=(SourceKind.SYSTEM, SourceSubsystem.BULK_COMMISSIONING),
                audit_log=self._audit_log_repo,
                request_id=request_id,
            )
            log.info("Marked node %s as commissioned (record + device)", node_id)
        except Exception:
            log.exception("Failed to mark %s as commissioned", node_id)
            return
        run_commissioned_hooks(self._on_commissioned, node_id, now())

    def create_install_params_job(
        self,
        node_ids: list[str],
        install_params: dict[str, Any],
        timeout_seconds: int = 1800,
        job_id: UUID | None = None,
        actor: str = "unknown",
    ) -> BulkCommissioningJobState:
        """Create a new bulk install parameters job.

        Args:
            node_ids: List of node IDs to configure
            install_params: Install parameters to apply
            timeout_seconds: Job timeout in seconds
            job_id: Optional UUID to use as the job identifier; auto-generated if None
            actor: Who asked for the job. Each node it commissions is
                attributed to this actor on its audit row.

        Returns:
            Created job state
        """
        _job_id = str(job_id) if job_id is not None else f"BULK-{uuid.uuid4().hex[:8].upper()}"

        tasks = [BulkCommissioningTaskState(node_id=wp_id) for wp_id in node_ids]

        job = BulkCommissioningJobState(
            job_id=_job_id,
            status=JobStatus.PENDING,
            created_at=now(),
            install_params=install_params,
            tasks=tasks,
            timeout_seconds=timeout_seconds,
            actor=actor,
        )

        self._jobs[_job_id] = job
        log.info(
            "Created bulk commissioning job %s with %d tasks: params=%s",
            _job_id,
            len(tasks),
            list(install_params.keys()),
        )

        return job

    def get_job(self, job_id: str) -> Optional[BulkCommissioningJobState]:
        """Get a bulk commissioning job by ID.

        Args:
            job_id: Job identifier

        Returns:
            Job state or None if not found
        """
        return self._jobs.get(job_id)

    def cancel_job(self, job_id: str) -> Optional[BulkCommissioningJobState]:
        """Cancel a bulk commissioning job.

        Args:
            job_id: Job identifier

        Returns:
            Cancelled job state or None if not found
        """
        job = self._jobs.get(job_id)
        if not job:
            return None

        if job.status in [JobStatus.PENDING, JobStatus.IN_PROGRESS]:
            job.status = JobStatus.CANCELLED
            job.completed_at = now()

            # Mark pending tasks as skipped
            for task in job.tasks:
                if task.status == TaskStatus.PENDING:
                    task.status = TaskStatus.SKIPPED
                    task.completed_at = now()

            log.info("Cancelled bulk commissioning job %s", job_id)
            with contextlib.suppress(ValueError, KeyError):
                self._status.transition(
                    command_id=uuid.UUID(job.job_id),
                    new_status=CommandStatus.CANCELLED,
                    finished_at=job.completed_at,
                )

        return job

    def get_active_jobs(self) -> list[BulkCommissioningJobState]:
        """Get all active (pending or in-progress) jobs.

        Returns:
            List of active jobs
        """
        return [job for job in self._jobs.values() if job.status in [JobStatus.PENDING, JobStatus.IN_PROGRESS]]

    def get_all_jobs(self) -> list[BulkCommissioningJobState]:
        """Get all jobs.

        Returns:
            List of all jobs
        """
        return list(self._jobs.values())
