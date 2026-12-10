# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Tests for RolloutCoordinator.on_node_recovered and its helpers."""

import logging
from datetime import UTC, datetime
from typing import Any

from src.core.devices.records import NodeConfig
from src.core.firmware.firmware_state import (
    DeviceRolloutState,
    ProcessorState,
    ProcessorStatus,
    RolloutState,
    RolloutStatus,
    StageState,
)


def _make_proc(
    *,
    status: ProcessorStatus = ProcessorStatus.FAILED,
    error_code: str | None = "device_offline",
    retry_count: int = 0,
) -> ProcessorState:
    return ProcessorState(
        processor="main",
        target_version="1.5",
        status=status,
        error_code=error_code,
        retry_count=retry_count,
    )


class TestIsOfflineCausedFailure:
    def test_failed_with_device_offline_is_offline_caused(self, coordinator: Any) -> None:
        proc = _make_proc(status=ProcessorStatus.FAILED, error_code="device_offline")
        assert coordinator._is_offline_caused_failure(proc) is True

    def test_timed_out_with_device_offline_is_offline_caused(self, coordinator: Any) -> None:
        proc = _make_proc(status=ProcessorStatus.TIMED_OUT, error_code="device_offline")
        assert coordinator._is_offline_caused_failure(proc) is True

    def test_failed_with_different_error_code_is_not_offline_caused(self, coordinator: Any) -> None:
        proc = _make_proc(status=ProcessorStatus.FAILED, error_code="cascade_failure")
        assert coordinator._is_offline_caused_failure(proc) is False

    def test_pending_with_device_offline_is_not_offline_caused(self, coordinator: Any) -> None:
        proc = _make_proc(status=ProcessorStatus.PENDING, error_code="device_offline")
        assert coordinator._is_offline_caused_failure(proc) is False

    def test_in_progress_is_not_offline_caused(self, coordinator: Any) -> None:
        proc = _make_proc(status=ProcessorStatus.IN_PROGRESS, error_code=None)
        assert coordinator._is_offline_caused_failure(proc) is False

    def test_failed_with_none_error_code_is_not_offline_caused(self, coordinator: Any) -> None:
        proc = _make_proc(status=ProcessorStatus.FAILED, error_code=None)
        assert coordinator._is_offline_caused_failure(proc) is False


class TestResetProcessorToPending:
    def test_resets_all_non_retry_fields(self, coordinator: Any) -> None:
        proc = ProcessorState(
            processor="main",
            target_version="1.5",
            status=ProcessorStatus.FAILED,
            batch_id="batch-abc",
            error_code="device_offline",
            error_message="Device is offline",
            failure_type="retryable",
            progress_percent=42,
            started_at=datetime.now(UTC),
            completed_at=datetime.now(UTC),
            last_progress_at=datetime.now(UTC),
            retry_count=1,
            target_acked=True,
        )

        coordinator._reset_processor_to_pending(proc)

        assert proc.status == ProcessorStatus.PENDING
        assert proc.error_code is None
        assert proc.error_message is None
        assert proc.failure_type is None
        assert proc.started_at is None
        assert proc.last_progress_at is None
        assert proc.progress_percent == 0
        assert proc.target_acked is False
        assert proc.batch_id is None
        assert proc.completed_at is None

    def test_does_not_increment_retry_count(self, coordinator: Any) -> None:
        """Critical invariant: recovery resets must NOT consume retry slots.
        An OFFLINE→ONLINE transition is a transport-level signal, not a
        processor-level failure."""
        proc = ProcessorState(
            processor="main",
            target_version="1.5",
            status=ProcessorStatus.FAILED,
            error_code="device_offline",
            failure_type="retryable",
            retry_count=2,
        )

        coordinator._reset_processor_to_pending(proc)

        assert proc.retry_count == 2  # unchanged

    def test_clears_progress_samples(self, coordinator: Any) -> None:
        proc = ProcessorState(
            processor="main",
            target_version="1.5",
            status=ProcessorStatus.FAILED,
            error_code="device_offline",
        )
        proc.progress_samples.append({"progress": 50})

        coordinator._reset_processor_to_pending(proc)

        assert proc.progress_samples.get_all() == []


class TestNodeIdForMac:
    def test_returns_node_id_when_config_exists(self, coordinator: Any, mock_store: Any) -> None:
        # mock_store uses node_id as device_id — so looking up by MAC == node_id
        # should yield the same value. Pre-populate via the fixture's side_effect.
        mock_store.get(NodeConfig, "wp1")  # primes the cache
        mock_store.get_all = lambda _record_type: [
            NodeConfig(node_id="wp1", device_id="wp1", name="wp1"),
            NodeConfig(node_id="wp2", device_id="AA:BB", name="wp2"),
        ]

        assert coordinator._node_id_for_mac("AA:BB") == "wp2"
        assert coordinator._node_id_for_mac("wp1") == "wp1"

    def test_returns_none_for_unknown_mac(self, coordinator: Any, mock_store: Any) -> None:
        mock_store.get_all = lambda _record_type: []
        assert coordinator._node_id_for_mac("ZZ:ZZ") is None


def _seed_active_rollout(
    coordinator: Any,
    *,
    rollout_id: str = "rollout-1",
    node_id: str = "wp1",
    processor: str = "main",
    status: ProcessorStatus = ProcessorStatus.FAILED,
    error_code: str | None = "device_offline",
    failure_type: str | None = "retryable",
    retry_count: int = 1,
    rollout_status: RolloutStatus = RolloutStatus.ACTIVE,
) -> tuple[RolloutState, ProcessorState]:
    """Build a minimal RolloutState with one device + one processor and
    register it in coordinator._active_rollouts."""
    from src.core.shared.clock import now as _now

    proc = ProcessorState(
        processor=processor,
        target_version="1.5",
        status=status,
        error_code=error_code,
        failure_type=failure_type,
        retry_count=retry_count,
    )
    device = DeviceRolloutState(
        node_id=node_id,
        stage_number=0,
        processors={processor: proc},
    )
    stage = StageState(stage_number=0, target_percentage=100, device_ids={node_id})
    rollout = RolloutState(
        rollout_id=rollout_id,
        node_ids=[node_id],
        firmware_targets={processor: "1.5"},
        stage_percentages=[100],
        auto_advance_stages=False,
        auto_pause_threshold=None,
        scheduled_for=None,
        status=rollout_status,
        devices={node_id: device},
        stages=[stage],
        created_at=_now(),
        last_update_at=_now(),
    )
    coordinator._active_rollouts[rollout_id] = rollout
    return rollout, proc


class TestOnNodeRecovered:
    def test_resets_offline_failed_processor(self, coordinator: Any, monkeypatch: Any) -> None:
        _, proc = _seed_active_rollout(coordinator, node_id="wp1")
        monkeypatch.setattr(coordinator, "_node_id_for_mac", lambda mac: "wp1")

        coordinator.on_node_recovered("AA:BB:CC:DD:EE:01")

        assert proc.status == ProcessorStatus.PENDING
        assert proc.error_code is None
        assert proc.failure_type is None

    def test_does_not_increment_retry_count(self, coordinator: Any, monkeypatch: Any) -> None:
        _, proc = _seed_active_rollout(coordinator, node_id="wp1", retry_count=2)
        monkeypatch.setattr(coordinator, "_node_id_for_mac", lambda mac: "wp1")

        coordinator.on_node_recovered("AA:BB:CC:DD:EE:01")

        assert proc.retry_count == 2

    def test_skips_non_offline_failures(self, coordinator: Any, monkeypatch: Any) -> None:
        """A CASCADE_FAILURE-marked processor must stay FAILED."""
        _, proc = _seed_active_rollout(
            coordinator,
            node_id="wp1",
            error_code="cascade_failure",
            failure_type="non_retryable",
        )
        monkeypatch.setattr(coordinator, "_node_id_for_mac", lambda mac: "wp1")

        coordinator.on_node_recovered("AA:BB:CC:DD:EE:01")

        assert proc.status == ProcessorStatus.FAILED
        assert proc.error_code == "cascade_failure"

    def test_writes_event_log_entry(self, coordinator: Any, monkeypatch: Any) -> None:
        """Verify the recovery event is written to the coordinator's event log.

        NOTE: We access the event log via ``coordinator._event_log`` rather than
        the ``mock_event_log`` fixture so the test is unambiguous — even though
        the conftest fixtures today pass the same real ``EventLog()`` instance
        into the coordinator, reading from the coordinator's own attribute
        guarantees we're inspecting what the coordinator actually wrote to.
        """
        rollout, _ = _seed_active_rollout(coordinator, node_id="wp1")
        monkeypatch.setattr(coordinator, "_node_id_for_mac", lambda mac: "wp1")

        coordinator.on_node_recovered("AA:BB:CC:DD:EE:01")

        events = coordinator._event_log.get_events(rollout.rollout_id)
        recovery_events = [e for e in events if e.event_type == "device_recovered_and_requeued"]
        assert len(recovery_events) == 1
        ev = recovery_events[0]
        assert ev.details == {
            "node_id": "wp1",
            "processor": "main",
            "target_version": "1.5",
        }

    def test_logs_info_with_reset_count(
        self,
        coordinator: Any,
        monkeypatch: Any,
        caplog: Any,
    ) -> None:
        _seed_active_rollout(coordinator, node_id="wp1")
        monkeypatch.setattr(coordinator, "_node_id_for_mac", lambda mac: "wp1")

        with caplog.at_level(logging.INFO, logger="src.core.firmware.use_cases.rollout_coordinator"):
            coordinator.on_node_recovered("AA:BB:CC:DD:EE:01")

        matching = [r for r in caplog.records if "reset" in r.getMessage().lower()]
        assert any("AA:BB:CC:DD:EE:01" in r.getMessage() for r in matching)
        assert any("1" in r.getMessage() for r in matching)  # reset_count

    def test_noop_for_unknown_mac(self, coordinator: Any, monkeypatch: Any) -> None:
        _, proc = _seed_active_rollout(coordinator, node_id="wp1")
        monkeypatch.setattr(coordinator, "_node_id_for_mac", lambda mac: None)

        # Must not raise and must not mutate the seeded processor
        coordinator.on_node_recovered("ZZ:ZZ:ZZ:ZZ:ZZ:ZZ")

        assert proc.status == ProcessorStatus.FAILED
        assert proc.error_code == "device_offline"

    def test_skips_non_active_rollouts(self, coordinator: Any, monkeypatch: Any) -> None:
        """CANCELLED or COMPLETED rollouts must not be touched."""
        _, proc_cancelled = _seed_active_rollout(
            coordinator,
            rollout_id="rollout-cancelled",
            node_id="wp1",
            rollout_status=RolloutStatus.CANCELLED,
        )
        _, proc_completed = _seed_active_rollout(
            coordinator,
            rollout_id="rollout-completed",
            node_id="wp2",
            rollout_status=RolloutStatus.COMPLETED,
        )
        monkeypatch.setattr(coordinator, "_node_id_for_mac", lambda mac: "wp1" if mac == "M1" else "wp2")

        coordinator.on_node_recovered("M1")
        coordinator.on_node_recovered("M2")

        assert proc_cancelled.status == ProcessorStatus.FAILED
        assert proc_completed.status == ProcessorStatus.FAILED


def test_reset_processor_to_pending_clears_reboot_and_retry_fields(coordinator: Any) -> None:
    """_reset_processor_to_pending clears is_rebooting/reboot_grace_entered_at/
    next_retry_at but leaves retry_count untouched (transport-issue recovery)."""
    from datetime import datetime

    now = datetime.now(UTC)
    proc = ProcessorState(
        processor="main",
        target_version="1.5",
        status=ProcessorStatus.TIMED_OUT,
        retry_count=2,
        is_rebooting=True,
        reboot_grace_entered_at=now,
        next_retry_at=now,
    )
    coordinator._reset_processor_to_pending(proc)
    assert proc.status == ProcessorStatus.PENDING
    assert proc.is_rebooting is False
    assert proc.reboot_grace_entered_at is None
    assert proc.next_retry_at is None
    assert proc.retry_count == 2  # intentionally NOT modified
