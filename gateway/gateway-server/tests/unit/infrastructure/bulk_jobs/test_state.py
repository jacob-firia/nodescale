# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Tests for shared bulk job state models.

Pure dataclass tests -- no mocks needed.
"""

from datetime import UTC, datetime

import pytest

from src.core.shared.bulk_jobs.state import (
    TERMINAL_JOB_STATUSES,
    TERMINAL_TASK_STATUSES,
    BulkJob,
    BulkTask,
    JobStatus,
    TaskStatus,
)

pytestmark = pytest.mark.unit


# ---------------------------------------------------------------------------
# BulkTask
# ---------------------------------------------------------------------------


class TestBulkTaskCreation:
    """BulkTask creation and defaults."""

    def test_creation_with_required_fields(self) -> None:
        """BulkTask can be created with just target_id."""
        task = BulkTask(target_id="node-001")

        assert task.target_id == "node-001"
        assert task.status == TaskStatus.PENDING
        assert task.started_at is None
        assert task.completed_at is None
        assert task.error_message is None

    def test_creation_with_all_fields(self) -> None:
        """BulkTask can be created with all fields."""
        now = datetime.now(UTC)
        task = BulkTask(
            target_id="node-002",
            status=TaskStatus.FAILED,
            started_at=now,
            completed_at=now,
            error_message="Connection timeout",
        )

        assert task.target_id == "node-002"
        assert task.status == TaskStatus.FAILED
        assert task.started_at == now
        assert task.completed_at == now
        assert task.error_message == "Connection timeout"


class TestBulkTaskIsTerminal:
    """BulkTask.is_terminal for each status."""

    def test_pending_is_not_terminal(self) -> None:
        task = BulkTask(target_id="t1", status=TaskStatus.PENDING)
        assert task.is_terminal is False

    def test_in_progress_is_not_terminal(self) -> None:
        task = BulkTask(target_id="t1", status=TaskStatus.IN_PROGRESS)
        assert task.is_terminal is False

    def test_completed_is_terminal(self) -> None:
        task = BulkTask(target_id="t1", status=TaskStatus.COMPLETED)
        assert task.is_terminal is True

    def test_failed_is_terminal(self) -> None:
        task = BulkTask(target_id="t1", status=TaskStatus.FAILED)
        assert task.is_terminal is True

    def test_skipped_is_terminal(self) -> None:
        task = BulkTask(target_id="t1", status=TaskStatus.SKIPPED)
        assert task.is_terminal is True

    def test_cancelled_is_terminal(self) -> None:
        task = BulkTask(target_id="t1", status=TaskStatus.CANCELLED)
        assert task.is_terminal is True


class TestBulkTaskMarkMethods:
    """BulkTask mark_started, mark_completed, mark_failed."""

    def test_mark_started_sets_status_and_timestamp(self) -> None:
        task = BulkTask(target_id="t1")
        task.mark_started()

        assert task.status == TaskStatus.IN_PROGRESS
        assert task.started_at is not None
        assert task.started_at.tzinfo == UTC

    def test_mark_completed_sets_status_and_timestamp(self) -> None:
        task = BulkTask(target_id="t1", status=TaskStatus.IN_PROGRESS)
        task.mark_completed()

        assert task.status == TaskStatus.COMPLETED
        assert task.completed_at is not None
        assert task.completed_at.tzinfo == UTC

    def test_mark_failed_sets_status_message_and_timestamp(self) -> None:
        task = BulkTask(target_id="t1", status=TaskStatus.IN_PROGRESS)
        task.mark_failed("Connection refused")

        assert task.status == TaskStatus.FAILED
        assert task.error_message == "Connection refused"
        assert task.completed_at is not None
        assert task.completed_at.tzinfo == UTC


# ---------------------------------------------------------------------------
# Terminal status frozensets
# ---------------------------------------------------------------------------


class TestTerminalStatuses:
    """Verify the terminal status frozensets."""

    def test_terminal_task_statuses(self) -> None:
        assert (
            frozenset(
                {
                    TaskStatus.COMPLETED,
                    TaskStatus.FAILED,
                    TaskStatus.SKIPPED,
                    TaskStatus.CANCELLED,
                }
            )
            == TERMINAL_TASK_STATUSES
        )

    def test_terminal_job_statuses(self) -> None:
        assert (
            frozenset(
                {
                    JobStatus.COMPLETED,
                    JobStatus.PARTIAL,
                    JobStatus.FAILED,
                    JobStatus.CANCELLED,
                }
            )
            == TERMINAL_JOB_STATUSES
        )


# ---------------------------------------------------------------------------
# BulkJob.create factory
# ---------------------------------------------------------------------------


class TestBulkJobCreate:
    """BulkJob.create class method."""

    def test_create_builds_job_with_tasks(self) -> None:
        job = BulkJob.create(
            job_id="job-1",
            target_ids=["node-001", "node-002", "node-003"],
            config={"mode": "hold"},
            timeout_seconds=600,
            user="admin",
        )

        assert job.job_id == "job-1"
        assert job.status == JobStatus.PENDING
        assert job.config == {"mode": "hold"}
        assert job.timeout_seconds == 600
        assert job.user == "admin"
        assert len(job.tasks) == 3
        assert "node-001" in job.tasks
        assert "node-002" in job.tasks
        assert "node-003" in job.tasks

    def test_create_tasks_are_pending(self) -> None:
        job = BulkJob.create(
            job_id="job-2",
            target_ids=["node-001"],
            config={},
        )

        task = job.tasks["node-001"]
        assert task.target_id == "node-001"
        assert task.status == TaskStatus.PENDING

    def test_create_sets_created_at_utc(self) -> None:
        job = BulkJob.create(
            job_id="job-3",
            target_ids=["node-001"],
            config={},
        )

        assert job.created_at is not None
        assert job.created_at.tzinfo == UTC

    def test_create_defaults_timeout_and_user(self) -> None:
        job = BulkJob.create(
            job_id="job-4",
            target_ids=["node-001"],
            config={},
        )

        assert job.timeout_seconds is None
        assert job.user == "system"

    def test_create_started_and_completed_are_none(self) -> None:
        job = BulkJob.create(
            job_id="job-5",
            target_ids=["node-001"],
            config={},
        )

        assert job.started_at is None
        assert job.completed_at is None

    def test_config_stores_domain_data(self) -> None:
        """Config dict preserves arbitrary domain-specific payload."""
        config = {
            "firmware_version": "2.1.0",
            "processor": "main",
            "force": True,
            "nested": {"key": "value"},
        }
        job = BulkJob.create(
            job_id="job-cfg",
            target_ids=["node-001"],
            config=config,
        )

        assert job.config == config
        assert job.config["nested"]["key"] == "value"


# ---------------------------------------------------------------------------
# BulkJob count properties
# ---------------------------------------------------------------------------


class TestBulkJobCountProperties:
    """BulkJob count and progress properties."""

    def _make_job(self, statuses: dict[str, TaskStatus]) -> BulkJob:
        """Helper to build a job with specific task statuses."""
        job = BulkJob.create(
            job_id="test-job",
            target_ids=list(statuses.keys()),
            config={},
        )
        for target_id, status in statuses.items():
            job.tasks[target_id].status = status
        return job

    def test_total_count(self) -> None:
        job = self._make_job({"a": TaskStatus.PENDING, "b": TaskStatus.COMPLETED})
        assert job.total_count == 2

    def test_total_count_empty(self) -> None:
        job = BulkJob.create(job_id="empty", target_ids=[], config={})
        assert job.total_count == 0

    def test_pending_count(self) -> None:
        job = self._make_job(
            {
                "a": TaskStatus.PENDING,
                "b": TaskStatus.PENDING,
                "c": TaskStatus.COMPLETED,
            }
        )
        assert job.pending_count == 2

    def test_in_progress_count(self) -> None:
        job = self._make_job(
            {
                "a": TaskStatus.IN_PROGRESS,
                "b": TaskStatus.IN_PROGRESS,
                "c": TaskStatus.PENDING,
            }
        )
        assert job.in_progress_count == 2

    def test_completed_count(self) -> None:
        job = self._make_job(
            {
                "a": TaskStatus.COMPLETED,
                "b": TaskStatus.COMPLETED,
                "c": TaskStatus.FAILED,
            }
        )
        assert job.completed_count == 2

    def test_failed_count(self) -> None:
        job = self._make_job(
            {
                "a": TaskStatus.FAILED,
                "b": TaskStatus.FAILED,
                "c": TaskStatus.COMPLETED,
            }
        )
        assert job.failed_count == 2

    def test_skipped_count(self) -> None:
        job = self._make_job(
            {
                "a": TaskStatus.SKIPPED,
                "b": TaskStatus.COMPLETED,
                "c": TaskStatus.SKIPPED,
            }
        )
        assert job.skipped_count == 2

    def test_cancelled_count(self) -> None:
        job = self._make_job(
            {
                "a": TaskStatus.CANCELLED,
                "b": TaskStatus.CANCELLED,
                "c": TaskStatus.COMPLETED,
            }
        )
        assert job.cancelled_count == 2

    def test_all_counts_sum_to_total(self) -> None:
        job = self._make_job(
            {
                "a": TaskStatus.PENDING,
                "b": TaskStatus.IN_PROGRESS,
                "c": TaskStatus.COMPLETED,
                "d": TaskStatus.FAILED,
                "e": TaskStatus.SKIPPED,
                "f": TaskStatus.CANCELLED,
            }
        )

        total_from_counts = (
            job.pending_count
            + job.in_progress_count
            + job.completed_count
            + job.failed_count
            + job.skipped_count
            + job.cancelled_count
        )
        assert total_from_counts == job.total_count
        assert job.total_count == 6


# ---------------------------------------------------------------------------
# BulkJob.is_complete
# ---------------------------------------------------------------------------


class TestBulkJobIsComplete:
    """BulkJob.is_complete property."""

    def _make_job(self, statuses: dict[str, TaskStatus]) -> BulkJob:
        job = BulkJob.create(job_id="test", target_ids=list(statuses.keys()), config={})
        for target_id, status in statuses.items():
            job.tasks[target_id].status = status
        return job

    def test_empty_job_is_complete(self) -> None:
        """Vacuous truth: no tasks means all tasks are terminal."""
        job = BulkJob.create(job_id="empty", target_ids=[], config={})
        assert job.is_complete is True

    def test_all_completed_is_complete(self) -> None:
        job = self._make_job({"a": TaskStatus.COMPLETED, "b": TaskStatus.COMPLETED})
        assert job.is_complete is True

    def test_all_failed_is_complete(self) -> None:
        job = self._make_job({"a": TaskStatus.FAILED, "b": TaskStatus.FAILED})
        assert job.is_complete is True

    def test_mixed_terminal_is_complete(self) -> None:
        job = self._make_job(
            {
                "a": TaskStatus.COMPLETED,
                "b": TaskStatus.FAILED,
                "c": TaskStatus.SKIPPED,
                "d": TaskStatus.CANCELLED,
            }
        )
        assert job.is_complete is True

    def test_pending_tasks_not_complete(self) -> None:
        job = self._make_job(
            {
                "a": TaskStatus.COMPLETED,
                "b": TaskStatus.PENDING,
            }
        )
        assert job.is_complete is False

    def test_in_progress_tasks_not_complete(self) -> None:
        job = self._make_job(
            {
                "a": TaskStatus.COMPLETED,
                "b": TaskStatus.IN_PROGRESS,
            }
        )
        assert job.is_complete is False


# ---------------------------------------------------------------------------
# BulkJob.progress_percent
# ---------------------------------------------------------------------------


class TestBulkJobProgressPercent:
    """BulkJob.progress_percent calculation."""

    def _make_job(self, statuses: dict[str, TaskStatus]) -> BulkJob:
        job = BulkJob.create(job_id="test", target_ids=list(statuses.keys()), config={})
        for target_id, status in statuses.items():
            job.tasks[target_id].status = status
        return job

    def test_no_tasks_returns_100(self) -> None:
        job = BulkJob.create(job_id="empty", target_ids=[], config={})
        assert job.progress_percent == 100.0

    def test_all_pending_returns_0(self) -> None:
        job = self._make_job({"a": TaskStatus.PENDING, "b": TaskStatus.PENDING})
        assert job.progress_percent == 0.0

    def test_all_completed_returns_100(self) -> None:
        job = self._make_job({"a": TaskStatus.COMPLETED, "b": TaskStatus.COMPLETED})
        assert job.progress_percent == 100.0

    def test_half_completed_returns_50(self) -> None:
        job = self._make_job(
            {
                "a": TaskStatus.COMPLETED,
                "b": TaskStatus.PENDING,
            }
        )
        assert job.progress_percent == 50.0

    def test_terminal_mix_counts_all(self) -> None:
        """All terminal statuses count toward progress."""
        job = self._make_job(
            {
                "a": TaskStatus.COMPLETED,
                "b": TaskStatus.FAILED,
                "c": TaskStatus.SKIPPED,
                "d": TaskStatus.CANCELLED,
            }
        )
        assert job.progress_percent == 100.0

    def test_partial_progress(self) -> None:
        """2 of 4 terminal = 50%."""
        job = self._make_job(
            {
                "a": TaskStatus.COMPLETED,
                "b": TaskStatus.FAILED,
                "c": TaskStatus.PENDING,
                "d": TaskStatus.IN_PROGRESS,
            }
        )
        assert job.progress_percent == 50.0


# ---------------------------------------------------------------------------
# BulkJob.cancel
# ---------------------------------------------------------------------------


class TestBulkJobCancel:
    """BulkJob.cancel() method."""

    def _make_job(self, statuses: dict[str, TaskStatus]) -> BulkJob:
        job = BulkJob.create(job_id="test", target_ids=list(statuses.keys()), config={})
        for target_id, status in statuses.items():
            job.tasks[target_id].status = status
        return job

    def test_cancel_marks_pending_tasks(self) -> None:
        job = self._make_job(
            {
                "a": TaskStatus.PENDING,
                "b": TaskStatus.PENDING,
            }
        )
        cancelled = job.cancel()

        assert cancelled == 2
        assert job.tasks["a"].status == TaskStatus.CANCELLED
        assert job.tasks["b"].status == TaskStatus.CANCELLED

    def test_cancel_leaves_completed_alone(self) -> None:
        job = self._make_job(
            {
                "a": TaskStatus.COMPLETED,
                "b": TaskStatus.PENDING,
            }
        )
        cancelled = job.cancel()

        assert cancelled == 1
        assert job.tasks["a"].status == TaskStatus.COMPLETED
        assert job.tasks["b"].status == TaskStatus.CANCELLED

    def test_cancel_leaves_failed_alone(self) -> None:
        job = self._make_job(
            {
                "a": TaskStatus.FAILED,
                "b": TaskStatus.PENDING,
            }
        )
        cancelled = job.cancel()

        assert cancelled == 1
        assert job.tasks["a"].status == TaskStatus.FAILED

    def test_cancel_marks_in_progress_tasks(self) -> None:
        job = self._make_job(
            {
                "a": TaskStatus.IN_PROGRESS,
                "b": TaskStatus.PENDING,
            }
        )
        cancelled = job.cancel()

        assert cancelled == 2
        assert job.tasks["a"].status == TaskStatus.CANCELLED
        assert job.tasks["b"].status == TaskStatus.CANCELLED

    def test_cancel_sets_job_status_and_completed_at(self) -> None:
        job = self._make_job({"a": TaskStatus.PENDING})
        job.cancel()

        assert job.status == JobStatus.CANCELLED
        assert job.completed_at is not None
        assert job.completed_at.tzinfo == UTC

    def test_cancel_returns_zero_when_all_terminal(self) -> None:
        job = self._make_job(
            {
                "a": TaskStatus.COMPLETED,
                "b": TaskStatus.FAILED,
            }
        )
        cancelled = job.cancel()

        assert cancelled == 0
        assert job.status == JobStatus.CANCELLED


# ---------------------------------------------------------------------------
# BulkJob.compute_final_status
# ---------------------------------------------------------------------------


class TestBulkJobComputeFinalStatus:
    """BulkJob.compute_final_status() method."""

    def _make_job(self, statuses: dict[str, TaskStatus]) -> BulkJob:
        job = BulkJob.create(job_id="test", target_ids=list(statuses.keys()), config={})
        for target_id, status in statuses.items():
            job.tasks[target_id].status = status
        return job

    def test_all_completed_returns_completed(self) -> None:
        job = self._make_job({"a": TaskStatus.COMPLETED, "b": TaskStatus.COMPLETED})
        assert job.compute_final_status() == JobStatus.COMPLETED

    def test_all_failed_returns_failed(self) -> None:
        job = self._make_job({"a": TaskStatus.FAILED, "b": TaskStatus.FAILED})
        assert job.compute_final_status() == JobStatus.FAILED

    def test_mixed_completed_and_failed_returns_partial(self) -> None:
        job = self._make_job({"a": TaskStatus.COMPLETED, "b": TaskStatus.FAILED})
        assert job.compute_final_status() == JobStatus.PARTIAL

    def test_all_cancelled_returns_cancelled(self) -> None:
        job = self._make_job({"a": TaskStatus.CANCELLED, "b": TaskStatus.CANCELLED})
        assert job.compute_final_status() == JobStatus.CANCELLED

    def test_completed_with_skipped_returns_completed(self) -> None:
        """Skipped tasks don't count as failures."""
        job = self._make_job({"a": TaskStatus.COMPLETED, "b": TaskStatus.SKIPPED})
        assert job.compute_final_status() == JobStatus.COMPLETED

    def test_failed_with_skipped_returns_failed(self) -> None:
        """All non-skipped tasks failed."""
        job = self._make_job({"a": TaskStatus.FAILED, "b": TaskStatus.SKIPPED})
        assert job.compute_final_status() == JobStatus.FAILED

    def test_completed_failed_skipped_returns_partial(self) -> None:
        job = self._make_job(
            {
                "a": TaskStatus.COMPLETED,
                "b": TaskStatus.FAILED,
                "c": TaskStatus.SKIPPED,
            }
        )
        assert job.compute_final_status() == JobStatus.PARTIAL

    def test_empty_job_returns_completed(self) -> None:
        job = BulkJob.create(job_id="empty", target_ids=[], config={})
        assert job.compute_final_status() == JobStatus.COMPLETED

    def test_not_complete_returns_in_progress(self) -> None:
        """If tasks are still running, status is IN_PROGRESS."""
        job = self._make_job(
            {
                "a": TaskStatus.COMPLETED,
                "b": TaskStatus.IN_PROGRESS,
            }
        )
        assert job.compute_final_status() == JobStatus.IN_PROGRESS

    def test_cancelled_with_completed_returns_partial(self) -> None:
        """Some completed before cancellation."""
        job = self._make_job(
            {
                "a": TaskStatus.COMPLETED,
                "b": TaskStatus.CANCELLED,
            }
        )
        assert job.compute_final_status() == JobStatus.PARTIAL
