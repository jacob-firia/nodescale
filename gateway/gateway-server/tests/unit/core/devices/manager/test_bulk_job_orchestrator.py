# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for BulkJobOrchestrator — bulk job lifecycle and the fleet property job.

Tests use pytest markers:
    @pytest.mark.unit — fast, no external deps
"""

from __future__ import annotations

import asyncio
from typing import Any
from unittest.mock import MagicMock

import pytest

from src.core.shared.bulk_jobs import BulkJob, JobRegistry, JobStatus, TaskStatus
from src.mesh.features_desc import NODE_SET

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_store_and_mesh() -> Any:
    """Create mock store and mesh_service."""
    store = MagicMock()
    mesh_service = MagicMock()
    return store, mesh_service


#: A fleet-writable batch, for the tests about a job's lifecycle rather than its writes.
_PROPS = {NODE_SET: {"coprocAnt": 1}}


# ---------------------------------------------------------------------------
# Construction
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestBulkJobOrchestratorConstruction:
    """Basic construction tests."""

    def test_construction_minimal(self) -> None:
        """BulkJobOrchestrator can be constructed with store and mesh_service."""
        from src.core.devices.use_cases.bulk_job_orchestrator import BulkJobOrchestrator

        store, mesh = _make_store_and_mesh()
        orchestrator = BulkJobOrchestrator(store, mesh)

        assert orchestrator._store is store
        assert orchestrator._mesh_service is mesh
        assert orchestrator._task is None
        assert orchestrator.task_component == "bulk_jobs"
        assert isinstance(orchestrator._job_registry, JobRegistry)

    def test_construction_with_registry(self) -> None:
        """BulkJobOrchestrator accepts an optional job_registry."""
        from src.core.devices.use_cases.bulk_job_orchestrator import BulkJobOrchestrator

        store, mesh = _make_store_and_mesh()
        registry = JobRegistry(ttl_hours=12)

        orchestrator = BulkJobOrchestrator(store, mesh, job_registry=registry)

        assert orchestrator._job_registry is registry


# ---------------------------------------------------------------------------
# cancel_bulk_job
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestCancelBulkJob:
    """Tests for cancel_bulk_job."""

    def test_cancel_active_job_returns_true(self) -> None:
        """Cancelling an active job returns True."""
        from src.core.devices.use_cases.bulk_job_orchestrator import BulkJobOrchestrator

        store, mesh = _make_store_and_mesh()
        orchestrator = BulkJobOrchestrator(store, mesh)

        job = orchestrator.create_property_job(
            target_ids=["t-001", "t-002"],
            properties=_PROPS,
        )

        result = orchestrator.cancel_bulk_job(job.job_id)
        assert result is True

        # Job should be cancelled
        cancelled = orchestrator.get_bulk_job(job.job_id)
        assert cancelled is not None
        assert cancelled.status == JobStatus.CANCELLED

    def test_cancel_unknown_job_returns_false(self) -> None:
        """Cancelling a nonexistent job returns False."""
        from src.core.devices.use_cases.bulk_job_orchestrator import BulkJobOrchestrator

        store, mesh = _make_store_and_mesh()
        orchestrator = BulkJobOrchestrator(store, mesh)

        result = orchestrator.cancel_bulk_job("nonexistent-job-id")
        assert result is False

    def test_cancel_already_terminal_returns_false(self) -> None:
        """Cancelling an already-completed job returns False."""
        from src.core.devices.use_cases.bulk_job_orchestrator import BulkJobOrchestrator

        store, mesh = _make_store_and_mesh()
        orchestrator = BulkJobOrchestrator(store, mesh)

        job = orchestrator.create_property_job(
            target_ids=["t-001"],
            properties=_PROPS,
        )
        # Force job to completed state
        job.status = JobStatus.COMPLETED

        result = orchestrator.cancel_bulk_job(job.job_id)
        assert result is False


# ---------------------------------------------------------------------------
# get_all_jobs
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestGetAllJobs:
    """Tests for get_all_jobs."""

    def test_returns_newest_first(self) -> None:
        """get_all_jobs returns jobs sorted by created_at descending."""
        from datetime import UTC, datetime

        from src.core.devices.use_cases.bulk_job_orchestrator import BulkJobOrchestrator

        store, mesh = _make_store_and_mesh()
        orchestrator = BulkJobOrchestrator(store, mesh)

        job1 = orchestrator.create_property_job(
            target_ids=["t-001"],
            properties=_PROPS,
        )
        job2 = orchestrator.create_property_job(
            target_ids=["t-002"],
            properties=_PROPS,
        )

        # Ensure different creation times
        job1.created_at = datetime(2025, 1, 1, tzinfo=UTC)
        job2.created_at = datetime(2025, 1, 2, tzinfo=UTC)

        all_jobs = orchestrator.get_all_jobs()
        assert len(all_jobs) == 2
        assert all_jobs[0].job_id == job2.job_id  # newest first
        assert all_jobs[1].job_id == job1.job_id

    def test_returns_empty_when_no_jobs(self) -> None:
        """get_all_jobs returns empty list when no jobs exist."""
        from src.core.devices.use_cases.bulk_job_orchestrator import BulkJobOrchestrator

        store, mesh = _make_store_and_mesh()
        orchestrator = BulkJobOrchestrator(store, mesh)

        assert orchestrator.get_all_jobs() == []


# ---------------------------------------------------------------------------
# get_active_jobs
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestGetActiveJobs:
    """Tests for get_active_jobs."""

    def test_returns_only_non_terminal_jobs(self) -> None:
        """get_active_jobs filters out completed/failed/cancelled jobs."""
        from src.core.devices.use_cases.bulk_job_orchestrator import BulkJobOrchestrator

        store, mesh = _make_store_and_mesh()
        orchestrator = BulkJobOrchestrator(store, mesh)

        active_job = orchestrator.create_property_job(
            target_ids=["t-001"],
            properties=_PROPS,
        )
        completed_job = orchestrator.create_property_job(
            target_ids=["t-002"],
            properties=_PROPS,
        )
        completed_job.status = JobStatus.COMPLETED

        active = orchestrator.get_active_jobs()
        assert len(active) == 1
        assert active[0].job_id == active_job.job_id


# ---------------------------------------------------------------------------
# retry_failed_tasks
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestRetryFailedTasks:
    """Tests for retry_failed_tasks."""

    def test_creates_new_job_for_failures_only(self) -> None:
        """retry_failed_tasks creates a new job targeting only failed tasks."""
        from src.core.devices.use_cases.bulk_job_orchestrator import BulkJobOrchestrator

        store, mesh = _make_store_and_mesh()
        orchestrator = BulkJobOrchestrator(store, mesh)

        job = orchestrator.create_property_job(
            target_ids=["t-001", "t-002", "t-003"],
            properties=_PROPS,
        )

        # Simulate: t-001 completed, t-002 failed, t-003 completed
        job.tasks["t-001"].mark_completed()
        job.tasks["t-002"].mark_failed("mesh timeout")
        job.tasks["t-003"].mark_completed()
        job.status = JobStatus.PARTIAL

        retry_job = orchestrator.retry_failed_tasks(job.job_id)

        assert retry_job is not None
        assert retry_job.job_id != job.job_id
        assert retry_job.total_count == 1
        assert "t-002" in retry_job.tasks
        assert retry_job.status == JobStatus.QUEUED

    def test_returns_none_for_unknown_job(self) -> None:
        """retry_failed_tasks returns None if original job doesn't exist."""
        from src.core.devices.use_cases.bulk_job_orchestrator import BulkJobOrchestrator

        store, mesh = _make_store_and_mesh()
        orchestrator = BulkJobOrchestrator(store, mesh)

        result = orchestrator.retry_failed_tasks("nonexistent")
        assert result is None

    def test_returns_none_when_no_failures(self) -> None:
        """retry_failed_tasks returns None if no tasks failed."""
        from src.core.devices.use_cases.bulk_job_orchestrator import BulkJobOrchestrator

        store, mesh = _make_store_and_mesh()
        orchestrator = BulkJobOrchestrator(store, mesh)

        job = orchestrator.create_property_job(
            target_ids=["t-001"],
            properties=_PROPS,
        )
        job.tasks["t-001"].mark_completed()
        job.status = JobStatus.COMPLETED

        result = orchestrator.retry_failed_tasks(job.job_id)
        assert result is None


# ---------------------------------------------------------------------------
# get_bulk_job
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestGetBulkJob:
    """Tests for get_bulk_job."""

    def test_returns_none_for_unknown_id(self) -> None:
        """get_bulk_job returns None for unknown job ID."""
        from src.core.devices.use_cases.bulk_job_orchestrator import BulkJobOrchestrator

        store, mesh = _make_store_and_mesh()
        orchestrator = BulkJobOrchestrator(store, mesh)

        assert orchestrator.get_bulk_job("does-not-exist") is None


# ---------------------------------------------------------------------------
# create_property_job
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestCreatePropertyJob:
    """Tests for create_property_job (fleet set-properties jobs)."""

    def test_creates_queued_job_with_property_config(self) -> None:
        """create_property_job creates a QUEUED job storing the property batch."""
        from src.core.devices.use_cases.bulk_job_orchestrator import BulkJobOrchestrator

        store, mesh = _make_store_and_mesh()
        orchestrator = BulkJobOrchestrator(store, mesh)

        job = orchestrator.create_property_job(
            target_ids=["t-001", "t-002"],
            properties={"tagctl": {"scan_en": True}},
        )

        assert job.status == JobStatus.QUEUED
        assert job.total_count == 2
        assert job.config["operation"] == "set_properties"
        assert job.config["properties"] == {"tagctl": {"scan_en": True}}
        assert "target_mode" not in job.config
        for task in job.tasks.values():
            assert task.status == TaskStatus.PENDING
        assert orchestrator.get_bulk_job(job.job_id) is job

    def test_reuses_command_id_as_job_id(self) -> None:
        """create_property_job uses the provided command_id as job_id."""
        from uuid import uuid4

        from src.core.devices.use_cases.bulk_job_orchestrator import BulkJobOrchestrator

        store, mesh = _make_store_and_mesh()
        orchestrator = BulkJobOrchestrator(store, mesh)
        command_id = uuid4()

        job = orchestrator.create_property_job(
            target_ids=["t-001"],
            properties={NODE_SET: {"coprocAnt": 1}},
            command_id=command_id,
        )

        assert job.job_id == str(command_id)

    def test_rejects_a_property_a_packs_write_policy_refuses(self) -> None:
        """A pack that composes a property with others refuses it fleet-wide, by name and with its reason."""
        from src.composition.contract import PackRegistration
        from src.composition.pack_registries import reset_to
        from src.core.devices.rules.write_policies import WritePolicy
        from src.core.devices.use_cases.bulk_job_orchestrator import BulkJobOrchestrator

        reason = "the heater pack sets each node's mode from its own schedule"
        policy = WritePolicy(fleet_refusals={"htrMode": reason})
        reset_to([PackRegistration(id="heater", write_policies={"pwr": policy})])
        store, mesh = _make_store_and_mesh()
        orchestrator = BulkJobOrchestrator(store, mesh)

        with pytest.raises(ValueError, match=f"pwr.htrMode: {reason}"):
            orchestrator.create_property_job(
                target_ids=["t-001"],
                properties={"pwr": {"htrMode": 2}},
            )

        # Nothing registered
        assert orchestrator.get_all_jobs() == []

    def test_rejects_mixed_batch_with_disallowed_property(self) -> None:
        """One bad property poisons the whole batch — nothing is created.

        `scan_en` is fleet-writable and `uptime` is READ, so this is the mixed
        case: the job must not quietly create itself carrying only the half that
        passed, leaving the operator to discover the omission later.
        """
        from src.core.devices.use_cases.bulk_job_orchestrator import BulkJobOrchestrator

        store, mesh = _make_store_and_mesh()
        orchestrator = BulkJobOrchestrator(store, mesh)

        with pytest.raises(ValueError, match="node.uptime"):
            orchestrator.create_property_job(
                target_ids=["t-001"],
                properties={"tagctl": {"scan_en": True}, NODE_SET: {"uptime": 1}},
            )

        assert orchestrator.get_all_jobs() == []

    def test_accepts_a_property_the_old_allowlist_would_have_refused(self) -> None:
        """`tagctl.rssi_thresh` is RW_NV and owned by nobody, so the
        fleet path is coherent for it — it was only refused because it was not
        on a two-entry list. Site-wide configuration work is the whole point of
        the job."""
        from src.core.devices.use_cases.bulk_job_orchestrator import BulkJobOrchestrator

        store, mesh = _make_store_and_mesh()
        orchestrator = BulkJobOrchestrator(store, mesh)

        job = orchestrator.create_property_job(
            target_ids=["t-001"],
            properties={"tagctl": {"rssi_thresh": -60}},
        )

        assert job is not None
        assert orchestrator.get_all_jobs()

    def test_rejects_empty_property_batch(self) -> None:
        """A job with no properties to write is rejected."""
        from src.core.devices.use_cases.bulk_job_orchestrator import BulkJobOrchestrator

        store, mesh = _make_store_and_mesh()
        orchestrator = BulkJobOrchestrator(store, mesh)

        with pytest.raises(ValueError, match="at least one property"):
            orchestrator.create_property_job(
                target_ids=["t-001"],
                properties={"tagctl": {}},
            )


# ---------------------------------------------------------------------------
# Property job execution
# ---------------------------------------------------------------------------


def _patch_property_write(
    monkeypatch: pytest.MonkeyPatch,
    *,
    configs: dict[str, Any],
    # "queued" is the canonical write's success status -- the only one the
    # orchestrator counts as the write having gone through. The double returns
    # the real response's status, so the orchestrator's requirement of the
    # success status (rather than a list of failure statuses) is exercised.
    response_status: str = "queued",
    failed_properties: dict[str, list[str]] | None = None,
) -> list[dict[str, Any]]:
    """Patch the call-time imports used by _execute_property_task.

    Returns a list that records each set_device_properties call's kwargs.
    """
    from types import SimpleNamespace

    calls: list[dict[str, Any]] = []

    def fake_get_config(store: Any, target_id: str) -> Any:
        return configs.get(target_id)

    def fake_get_config_by_device_id(store: Any, target_id: str) -> Any:
        return None

    def fake_set_device_properties(store: Any, mesh: Any, node_id: str, properties: Any, **kwargs: Any) -> Any:
        calls.append({"node_id": node_id, "properties": properties, **kwargs})
        return SimpleNamespace(status=response_status, failed_properties=failed_properties or {})

    monkeypatch.setattr("src.core.devices.node_queries.get_config", fake_get_config)
    monkeypatch.setattr("src.core.devices.node_queries.get_config_by_device_id", fake_get_config_by_device_id)
    monkeypatch.setattr(
        "src.core.devices.use_cases.commands.set_device_properties.set_device_properties",
        fake_set_device_properties,
    )
    return calls


@pytest.mark.unit
class TestPropertyJobExecution:
    """Tests for _process_bulk_jobs dispatching set_properties jobs."""

    async def test_fans_out_property_writes_and_completes(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """A set_properties job writes the exact batch to every target and completes."""
        from types import SimpleNamespace
        from uuid import uuid4

        from src.core.devices.use_cases.bulk_job_orchestrator import BulkJobOrchestrator
        from src.core.observability.use_cases.event_kind import CommandStatus
        from src.testing.command_status_port import RecordingCommandStatusPort

        store, mesh = _make_store_and_mesh()
        status_port = RecordingCommandStatusPort()
        orchestrator = BulkJobOrchestrator(store, mesh, status_port=status_port)
        calls = _patch_property_write(
            monkeypatch,
            configs={
                "t-001": SimpleNamespace(node_id="t-001"),
                "t-002": SimpleNamespace(node_id="t-002"),
            },
        )

        command_id = uuid4()
        job = orchestrator.create_property_job(
            target_ids=["t-001", "t-002"],
            properties={"tagctl": {"scan_en": True}},
            command_id=command_id,
        )

        await orchestrator._process_bulk_jobs()

        assert job.status == JobStatus.COMPLETED
        assert len(calls) == 2
        for call in calls:
            assert call["properties"] == {"tagctl": {"scan_en": True}}
            assert call["request_id"] == f"cmd:{job.job_id}"
        assert {c["node_id"] for c in calls} == {"t-001", "t-002"}
        assert any(
            t["command_id"] == command_id and t["new_status"] == CommandStatus.COMPLETED
            for t in status_port.transitions
        )

    async def test_missing_device_yields_partial_job(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """A target missing from the store fails its task; job lands PARTIAL."""
        from types import SimpleNamespace
        from uuid import uuid4

        from src.core.devices.use_cases.bulk_job_orchestrator import BulkJobOrchestrator
        from src.core.observability.use_cases.event_kind import CommandStatus
        from src.testing.command_status_port import RecordingCommandStatusPort

        store, mesh = _make_store_and_mesh()
        status_port = RecordingCommandStatusPort()
        orchestrator = BulkJobOrchestrator(store, mesh, status_port=status_port)
        _patch_property_write(
            monkeypatch,
            configs={"t-001": SimpleNamespace(node_id="t-001")},  # t-404 unresolvable
        )

        command_id = uuid4()
        job = orchestrator.create_property_job(
            target_ids=["t-001", "t-404"],
            properties={NODE_SET: {"coprocAnt": 0}},
            command_id=command_id,
        )

        await orchestrator._process_bulk_jobs()

        assert job.status == JobStatus.PARTIAL
        assert job.tasks["t-001"].status == TaskStatus.COMPLETED
        assert job.tasks["t-404"].status == TaskStatus.FAILED
        assert job.tasks["t-404"].error_message == "Device t-404 not found"
        assert any(
            t["command_id"] == command_id and t["new_status"] == CommandStatus.PARTIAL for t in status_port.transitions
        )

    async def test_a_missing_target_is_named_by_the_jobs_kind(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """An orchestrator whose targets are one kind names a gone device by the kind's label."""
        from src.composition.contract import PackRegistration
        from src.composition.pack_registries import reset_to
        from src.core.devices.rules.device_classification import DeviceKind
        from src.core.devices.use_cases.bulk_job_orchestrator import BulkJobOrchestrator

        reset_to([PackRegistration(id="pumps", device_kinds=(DeviceKind("pump", "pump", 61, label="Pump"),))])

        class _PumpJobs(BulkJobOrchestrator):
            target_kind = "pump"

        store, mesh = _make_store_and_mesh()
        orchestrator = _PumpJobs(store, mesh)
        _patch_property_write(monkeypatch, configs={})

        job = orchestrator.create_property_job(target_ids=["P-9"], properties={NODE_SET: {"coprocAnt": 0}})
        await orchestrator._process_bulk_jobs()

        assert job.tasks["P-9"].error_message == "Pump P-9 not found"

    async def test_failed_write_response_fails_task(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """A failed/invalid canonical-write response marks the task FAILED."""
        from types import SimpleNamespace

        from src.core.devices.use_cases.bulk_job_orchestrator import BulkJobOrchestrator

        store, mesh = _make_store_and_mesh()
        orchestrator = BulkJobOrchestrator(store, mesh)
        _patch_property_write(
            monkeypatch,
            configs={"t-001": SimpleNamespace(node_id="t-001")},
            response_status="failed",
            failed_properties={"_node": ["node rejected write"]},
        )

        job = orchestrator.create_property_job(
            target_ids=["t-001"],
            properties={"tagctl": {"scan_en": False}},
        )

        await orchestrator._process_bulk_jobs()

        assert job.status == JobStatus.FAILED
        assert job.tasks["t-001"].error_message == "node rejected write"


# ---------------------------------------------------------------------------
# retry_failed_tasks — property jobs
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestRetryFailedPropertyTasks:
    """retry_failed_tasks recreates property jobs as property jobs."""

    def test_retry_recreates_property_job(self) -> None:
        """A retried set_properties job carries the same property batch."""
        from src.core.devices.use_cases.bulk_job_orchestrator import BulkJobOrchestrator

        store, mesh = _make_store_and_mesh()
        orchestrator = BulkJobOrchestrator(store, mesh)

        job = orchestrator.create_property_job(
            target_ids=["t-001", "t-002"],
            properties={NODE_SET: {"coprocAnt": 1}},
        )
        job.tasks["t-001"].mark_completed()
        job.tasks["t-002"].mark_failed("mesh timeout")
        job.status = JobStatus.PARTIAL

        retry_job = orchestrator.retry_failed_tasks(job.job_id)

        assert retry_job is not None
        assert retry_job.job_id != job.job_id
        assert retry_job.config["operation"] == "set_properties"
        assert retry_job.config["properties"] == {NODE_SET: {"coprocAnt": 1}}
        assert set(retry_job.tasks.keys()) == {"t-002"}
        assert retry_job.status == JobStatus.QUEUED


# ---------------------------------------------------------------------------
# The job-kind hooks a pack's subclass overrides
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestJobKindHooks:
    """The core runs only property jobs; any other operation is a subclass's."""

    async def test_a_job_of_an_operation_with_no_runner_fails_its_tasks(self) -> None:
        from src.core.devices.use_cases.bulk_job_orchestrator import BulkJobOrchestrator

        store, mesh = _make_store_and_mesh()
        orchestrator = BulkJobOrchestrator(store, mesh)
        job = BulkJob.create("job-x", ["t-001"], {"operation": "unheard_of"}, None)
        orchestrator._enqueue(job)

        await orchestrator._process_bulk_jobs()

        assert job.tasks["t-001"].status == TaskStatus.FAILED
        assert "unheard_of" in (job.tasks["t-001"].error_message or "")
        assert job.status == JobStatus.FAILED

    def test_a_job_of_an_operation_with_no_runner_is_not_retried(self) -> None:
        from src.core.devices.use_cases.bulk_job_orchestrator import BulkJobOrchestrator

        store, mesh = _make_store_and_mesh()
        orchestrator = BulkJobOrchestrator(store, mesh)
        job = BulkJob.create("job-x", ["t-001"], {"operation": "unheard_of"}, None)
        orchestrator._enqueue(job)
        job.tasks["t-001"].mark_failed("no runner")
        job.status = JobStatus.FAILED

        assert orchestrator.retry_failed_tasks(job.job_id) is None
        assert [j.job_id for j in orchestrator.get_all_jobs()] == ["job-x"]

    def test_enqueue_queues_registers_and_wakes(self) -> None:
        from src.core.devices.use_cases.bulk_job_orchestrator import BulkJobOrchestrator

        store, mesh = _make_store_and_mesh()
        orchestrator = BulkJobOrchestrator(store, mesh)
        job = BulkJob.create("job-y", ["t-001"], {"operation": "set_properties", "properties": _PROPS}, None)

        orchestrator._enqueue(job)

        assert job.status == JobStatus.QUEUED
        assert orchestrator.get_bulk_job("job-y") is job
        assert orchestrator._wake.is_set()

    def test_the_pass_hook_does_nothing_in_the_core(self) -> None:
        from src.core.devices.use_cases.bulk_job_orchestrator import BulkJobOrchestrator

        store, mesh = _make_store_and_mesh()
        BulkJobOrchestrator(store, mesh)._on_pass()

        assert store.method_calls == []
        assert mesh.method_calls == []


# ---------------------------------------------------------------------------
# Wake-on-create
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestWakeOnCreate:
    """Job creation wakes the orchestration loop instead of waiting out the sleep.

    Until a job's first processing pass records the desired value in the
    PropertySyncManager, every view-model recompute still carries the
    pre-write target, so any view-model push in that window walks the UI
    selection back to the stale value. The wake collapses that window from
    up to a poll interval to milliseconds.
    """

    def test_create_property_job_sets_wake(self) -> None:
        """A new set-properties job flags the loop the same way."""
        from src.core.devices.use_cases.bulk_job_orchestrator import BulkJobOrchestrator

        store, mesh = _make_store_and_mesh()
        orchestrator = BulkJobOrchestrator(store, mesh)
        assert not orchestrator._wake.is_set()

        orchestrator.create_property_job(
            target_ids=["t-001"],
            properties={NODE_SET: {"coprocAnt": 1}},
        )

        assert orchestrator._wake.is_set()

    async def test_sleep_or_wake_returns_early_when_wake_already_set(self) -> None:
        """A pre-set wake skips the sleep entirely and is consumed."""
        import asyncio

        from src.core.devices.use_cases.bulk_job_orchestrator import BulkJobOrchestrator

        store, mesh = _make_store_and_mesh()
        orchestrator = BulkJobOrchestrator(store, mesh)
        orchestrator._wake.set()

        # 60s nominal sleep; the wake must cut it to ~0 or wait_for trips.
        await asyncio.wait_for(orchestrator._sleep_or_wake(60.0), timeout=1.0)

        assert not orchestrator._wake.is_set()

    async def test_sleep_or_wake_wakes_mid_sleep(self) -> None:
        """A wake landing while the loop sleeps ends the sleep immediately."""
        import asyncio

        from src.core.devices.use_cases.bulk_job_orchestrator import BulkJobOrchestrator

        store, mesh = _make_store_and_mesh()
        orchestrator = BulkJobOrchestrator(store, mesh)

        sleeper = asyncio.ensure_future(orchestrator._sleep_or_wake(60.0))
        await asyncio.sleep(0.05)
        assert not sleeper.done()

        orchestrator._wake.set()
        await asyncio.wait_for(sleeper, timeout=1.0)


# ---------------------------------------------------------------------------
# Shutdown — the loop must always be stoppable
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestBulkJobOrchestratorStops:
    """stop() must return, every time, however the loop is suspended.

    The orchestration loop races a clock sleep against the wake event and
    reaps the loser in a ``finally``. Reaping it by awaiting the cancelled
    helper under ``suppress(CancelledError)`` ran that await inside the loop's
    own coroutine, so a cancellation aimed at the *loop* landed there and was
    swallowed: the loop carried on and ``stop()`` waited forever on it.

    Under the injectable TestClock every sleep returns immediately, so the loop
    spends nearly all its suspended time in exactly that window — which is why
    the failure showed up in the e2e suite (a hung teardown, roughly one test
    in four) and never in production, where the loop is parked in a real
    ten-second sleep instead.

    A single stop proves nothing against a defect with those odds, so the first
    test below stops the loop a hundred times. On the pre-fix code the chance of
    that passing is about 0.76 ** 100.
    """

    async def _stop_bounded(self, orchestrator: Any) -> None:
        """Stop a running loop, failing loudly instead of hanging."""
        stop_task = asyncio.ensure_future(orchestrator.stop())
        # asyncio.wait, not wait_for: wait_for cancels the inner task on timeout
        # and then awaits it, which deadlocks on a task that ignores its cancel
        # — the very failure being tested for.
        _, pending = await asyncio.wait({stop_task}, timeout=5)
        if pending:
            stop_task.cancel()
            raise AssertionError(
                "BulkJobOrchestrator.stop() did not return within 5s — the loop "
                "swallowed its cancellation and is still running"
            )
        stop_task.result()

    async def test_stop_returns_every_time_under_the_test_clock(self) -> None:
        """A hundred start/stop cycles on the hot clock, all of which must end."""
        from src.core.devices.use_cases.bulk_job_orchestrator import BulkJobOrchestrator
        from src.core.shared.clock import TestClock, reset_clock, set_clock

        set_clock(TestClock())
        try:
            for cycle in range(100):
                store, mesh = _make_store_and_mesh()
                store.get_all_nodes.return_value = []
                orchestrator = BulkJobOrchestrator(store, mesh)
                orchestrator.start()
                # Vary how far the loop has turned when the cancel lands; the
                # pre-fix defect only bit at some of these positions.
                for _ in range(cycle % 7):
                    await asyncio.sleep(0)
                await self._stop_bounded(orchestrator)
                assert orchestrator._task is not None
                assert orchestrator._task.done(), f"loop still alive after cycle {cycle}"
        finally:
            reset_clock()

    async def test_stop_returns_when_the_loop_is_parked_in_a_real_sleep(self) -> None:
        """The production shape: the loop suspended in an actual timed sleep."""
        from src.core.devices.use_cases.bulk_job_orchestrator import BulkJobOrchestrator

        store, mesh = _make_store_and_mesh()
        store.get_all_nodes.return_value = []
        orchestrator = BulkJobOrchestrator(store, mesh)

        orchestrator.start()
        await asyncio.sleep(0.05)  # let it reach the ten-second sleep
        await self._stop_bounded(orchestrator)
        assert orchestrator._task is not None
        assert orchestrator._task.done()

    async def test_stopping_flag_ends_the_loop_even_if_the_cancel_is_lost(self) -> None:
        """Belt and braces: the flag alone must be enough to end the loop.

        Cancellation is the request; the flag is the guarantee. If some future
        change makes a cancel go missing again, the loop still has to notice
        that it was told to stop.
        """
        from src.core.devices.use_cases.bulk_job_orchestrator import BulkJobOrchestrator
        from src.core.shared.clock import TestClock, reset_clock, set_clock

        set_clock(TestClock())
        try:
            store, mesh = _make_store_and_mesh()
            store.get_all_nodes.return_value = []
            orchestrator = BulkJobOrchestrator(store, mesh)
            orchestrator.start()
            await asyncio.sleep(0)

            # Set the flag and wake the loop, but never cancel it.
            orchestrator._stopping = True
            orchestrator._wake.set()

            task = orchestrator._task
            assert task is not None
            _, pending = await asyncio.wait({task}, timeout=5)
            assert not pending, "the loop ignored its stopping flag"
        finally:
            reset_clock()
