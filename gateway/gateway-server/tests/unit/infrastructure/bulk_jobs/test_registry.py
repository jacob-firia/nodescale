# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for JobRegistry."""

from datetime import UTC, datetime, timedelta

import pytest

from src.core.shared.bulk_jobs.registry import JobRegistry
from src.core.shared.bulk_jobs.state import BulkJob, JobStatus


def _make_job(
    job_id: str = "job-1",
    target_ids: list[str] | None = None,
    status: JobStatus = JobStatus.PENDING,
    created_at: datetime | None = None,
) -> BulkJob:
    """Helper to create a BulkJob with optional overrides."""
    job = BulkJob.create(
        job_id=job_id,
        target_ids=target_ids or ["t1"],
        config={},
    )
    job.status = status
    if created_at is not None:
        job.created_at = created_at
    return job


# -- add / get ----------------------------------------------------------------


@pytest.mark.unit
def test_add_and_get() -> None:
    registry = JobRegistry()
    job = _make_job("job-1")
    registry.add(job)

    result = registry.get("job-1")
    assert result is job


@pytest.mark.unit
def test_get_returns_none_for_missing() -> None:
    registry = JobRegistry()

    assert registry.get("nonexistent") is None


# -- list_active ---------------------------------------------------------------


@pytest.mark.unit
def test_list_active_filters_out_terminal_jobs() -> None:
    registry = JobRegistry()
    active = _make_job("active", status=JobStatus.IN_PROGRESS)
    completed = _make_job("done", status=JobStatus.COMPLETED)
    failed = _make_job("fail", status=JobStatus.FAILED)
    partial = _make_job("partial", status=JobStatus.PARTIAL)
    cancelled = _make_job("cancel", status=JobStatus.CANCELLED)

    for job in [active, completed, failed, partial, cancelled]:
        registry.add(job)

    result = registry.list_active()
    assert len(result) == 1
    assert result[0].job_id == "active"


# -- list_all ------------------------------------------------------------------


@pytest.mark.unit
def test_list_all_returns_all_sorted_by_created_at_desc() -> None:
    registry = JobRegistry()
    now = datetime.now(UTC)

    old = _make_job("old", created_at=now - timedelta(hours=2))
    mid = _make_job("mid", created_at=now - timedelta(hours=1))
    new = _make_job("new", created_at=now)

    # Add in non-sorted order
    for job in [mid, old, new]:
        registry.add(job)

    result = registry.list_all()
    assert [j.job_id for j in result] == ["new", "mid", "old"]


# -- cancel --------------------------------------------------------------------


@pytest.mark.unit
def test_cancel_returns_cancelled_job() -> None:
    registry = JobRegistry()
    job = _make_job("job-1", status=JobStatus.IN_PROGRESS)
    registry.add(job)

    result = registry.cancel("job-1")
    assert result is not None
    assert result.status == JobStatus.CANCELLED


@pytest.mark.unit
def test_cancel_returns_none_for_missing() -> None:
    registry = JobRegistry()

    assert registry.cancel("nonexistent") is None


@pytest.mark.unit
def test_cancel_returns_none_for_already_terminal_job() -> None:
    registry = JobRegistry()
    job = _make_job("job-1", status=JobStatus.COMPLETED)
    registry.add(job)

    assert registry.cancel("job-1") is None


# -- cleanup -------------------------------------------------------------------


@pytest.mark.unit
def test_cleanup_removes_expired_terminal_jobs() -> None:
    registry = JobRegistry(ttl_hours=1)
    now = datetime.now(UTC)

    expired = _make_job(
        "expired",
        status=JobStatus.COMPLETED,
        created_at=now - timedelta(hours=2),
    )
    registry.add(expired)

    removed = registry.cleanup()
    assert removed == 1
    assert registry.get("expired") is None


@pytest.mark.unit
def test_cleanup_keeps_recent_terminal_jobs() -> None:
    registry = JobRegistry(ttl_hours=24)
    now = datetime.now(UTC)

    recent = _make_job(
        "recent",
        status=JobStatus.COMPLETED,
        created_at=now - timedelta(hours=1),
    )
    registry.add(recent)

    removed = registry.cleanup()
    assert removed == 0
    assert registry.get("recent") is not None


@pytest.mark.unit
def test_cleanup_keeps_active_jobs_even_if_old() -> None:
    registry = JobRegistry(ttl_hours=1)
    now = datetime.now(UTC)

    active_old = _make_job(
        "active-old",
        status=JobStatus.IN_PROGRESS,
        created_at=now - timedelta(hours=48),
    )
    registry.add(active_old)

    removed = registry.cleanup()
    assert removed == 0
    assert registry.get("active-old") is not None
