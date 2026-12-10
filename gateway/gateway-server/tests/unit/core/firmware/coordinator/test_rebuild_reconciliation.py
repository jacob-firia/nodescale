# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Reconstructing a restarted rollout's progress from what the fleet reports.

A restart rebuilds every device as PENDING regardless of what it carries:
``NodeRegistry`` is filled only by poll ingest and has no database hydration, so
at ``_load_active_rollouts`` there is no fleet data to rebuild *from*, and a
rollout that was 90% done would reappear at stage 0, 0%.

So the reconstruction runs where the data actually exists — the first tick
the gateway can read the device — and applies it only to processors the process
has not itself touched.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import pytest

from src.core.firmware.constants import FwOtaState
from src.core.firmware.firmware_state import (
    DeviceRolloutState,
    MainPhase,
    ProcessorState,
    ProcessorStatus,
    RolloutState,
    RolloutStatus,
)
from src.core.firmware.use_cases.device_readability import DeviceReading, UnreadableReason
from src.core.firmware.use_cases.rollout_orchestration import reconcile_from_report
from src.core.firmware.use_cases.rollout_state_builder import rebuild_fed_status, rebuild_processor_state
from src.core.shared.bulk_jobs.event_log import EventLog

pytestmark = pytest.mark.unit


def _rollout(targets: dict[str, str], processors: dict[str, ProcessorState]) -> tuple[RolloutState, DeviceRolloutState]:
    device = DeviceRolloutState(node_id="wp1", stage_number=0, processors=processors)
    rollout = RolloutState(
        rollout_id="rollout-restored",
        node_ids=["wp1"],
        firmware_targets=targets,
        stage_percentages=[100],
        auto_advance_stages=False,
        auto_pause_threshold=None,
        scheduled_for=None,
        status=RolloutStatus.ACTIVE,
        devices={"wp1": device},
        stages=[],
        created_at=datetime.now(UTC),
        last_update_at=datetime.now(UTC),
    )
    return rollout, device


def _as_rebuilt(processor: str, target: str) -> ProcessorState:
    """A processor exactly as a restart leaves it: PENDING, untouched."""
    return ProcessorState(processor=processor, target_version=target, status=ProcessorStatus.PENDING)


def _reading(node_data: dict[str, Any]) -> DeviceReading:
    return DeviceReading(node_id="wp1", snapshot=object(), node=object(), node_data=node_data)


class TestTheCoprocProgressLandmine:
    """``fwCoprocPct`` rests at 100 between updates — it is not evidence of work."""

    def test_an_idle_up_to_date_coproc_is_not_rebuilt_as_in_progress(self) -> None:
        """The firmware sets fwCoprocPct=100 at DFU completion and never clears it.

        So 100 is the *resting* value of a healthy coproc, not a signal. Inferring
        progress from it would rebuild an idle processor into a phase, and every
        release path out of ARMED is gated on ``processor == "main"`` — a coproc
        put there could never leave.
        """
        status, main_phase = rebuild_processor_state("coproc", {"fwCoprocCur": 2.5, "fwCoprocPct": 100}, 2.5)

        assert status is ProcessorStatus.COMPLETED, "on target is on target, whatever the percentage says"
        assert main_phase is None, "coproc has no phase; MainPhase is main-only"

    def test_a_behind_coproc_resting_at_100_percent_rebuilds_pending(self) -> None:
        """The dangerous shape: stale 100% from the *previous* update, old version."""
        status, main_phase = rebuild_processor_state("coproc", {"fwCoprocCur": 2.0, "fwCoprocPct": 100}, 2.5)

        assert status is ProcessorStatus.PENDING, "100% from a past update must not read as in-flight"
        assert main_phase is None

    def test_coproc_never_carries_a_phase_even_mid_download(self) -> None:
        status, main_phase = rebuild_processor_state(
            "coproc", {"fwCoprocCur": 2.0, "fwCoprocPct": 40, "fwCoprocSta": int(FwOtaState.DOWNLOADING)}, 2.5
        )

        assert status is ProcessorStatus.IN_PROGRESS
        assert main_phase is None

    def test_a_silent_coproc_rebuilds_pending_rather_than_guessing(self) -> None:
        """No state report and no version match: re-trigger, which is safe.

        The update gate requires a version difference, so re-triggering a device
        that is in fact already fine is inert.
        """
        assert rebuild_fed_status(2.0, 2.5, None) is ProcessorStatus.PENDING

    def test_a_committing_coproc_is_waited_out_not_restarted(self) -> None:
        assert rebuild_fed_status(2.0, 2.5, int(FwOtaState.COMMITTING)) is ProcessorStatus.IN_PROGRESS


class TestReconcilingOnTheFirstReadableTick:
    def test_a_device_already_on_target_completes_without_a_trigger(self) -> None:
        rollout, device = _rollout({"main": "1.5"}, {"main": _as_rebuilt("main", "1.5")})
        events = EventLog()

        reconcile_from_report(rollout, device, _reading({"fwMainCur": 1.5, "fwMainPct": 100}), event_log=events)

        proc = device.processors["main"]
        assert proc.status is ProcessorStatus.COMPLETED
        assert proc.progress_percent == 100
        assert proc.completed_at is not None

    def test_both_processors_are_reconciled_in_one_pass(self) -> None:
        rollout, device = _rollout(
            {"main": "1.5", "coproc": "2.5"},
            {"main": _as_rebuilt("main", "1.5"), "coproc": _as_rebuilt("coproc", "2.5")},
        )

        reconcile_from_report(rollout, device, _reading({"fwMainCur": 1.5, "fwCoprocCur": 2.5}))

        assert device.processors["main"].status is ProcessorStatus.COMPLETED
        assert device.processors["coproc"].status is ProcessorStatus.COMPLETED

    def test_a_held_main_image_is_recognised_rather_than_re_downloaded(self) -> None:
        """A node holding the armed image refuses to re-download it.

        Rebuilding it PENDING strands it: the re-trigger writes a target the node
        already has, and nothing releases the hold.
        """
        rollout, device = _rollout({"main": "1.5"}, {"main": _as_rebuilt("main", "1.5")})

        reconcile_from_report(
            rollout, device, _reading({"fwMainCur": 1.0, "fwMainArm": 1.5, "fwMainSta": int(FwOtaState.ARMED)})
        )

        proc = device.processors["main"]
        assert proc.status is ProcessorStatus.IN_PROGRESS
        assert proc.main_phase is MainPhase.ARMED

    def test_a_reconstructed_in_progress_processor_gets_a_timeout_reference(self) -> None:
        """Otherwise a device that never finishes waits on an inferred phase forever."""
        rollout, device = _rollout({"main": "1.5"}, {"main": _as_rebuilt("main", "1.5")})

        reconcile_from_report(
            rollout, device, _reading({"fwMainCur": 1.0, "fwMainPct": 40, "fwMainSta": int(FwOtaState.DOWNLOADING)})
        )

        proc = device.processors["main"]
        assert proc.status is ProcessorStatus.IN_PROGRESS
        assert proc.started_at is not None, "no start time means the stall clock never runs"
        assert proc.last_progress_at is not None

    def test_a_genuinely_pending_device_is_left_pending(self) -> None:
        rollout, device = _rollout({"main": "1.5"}, {"main": _as_rebuilt("main", "1.5")})

        reconcile_from_report(rollout, device, _reading({"fwMainCur": 1.0, "fwMainPct": 0}))

        assert device.processors["main"].status is ProcessorStatus.PENDING
        assert device.processors["main"].completed_at is None

    def test_a_completion_uses_the_established_completion_event(self) -> None:
        """Anything counting finished devices off the feed must not miss this one.

        A reconstruction-specific event would make a device's completion
        invisible to every existing consumer of ``device_completed``, purely
        because a restart is what noticed it. The reconstruction is recorded in
        the details instead.
        """
        rollout, device = _rollout({"main": "1.5"}, {"main": _as_rebuilt("main", "1.5")})
        events = EventLog()

        reconcile_from_report(rollout, device, _reading({"fwMainCur": 1.5}), event_log=events)

        recorded = [e for e in events.get_events("rollout-restored") if e.event_type == "device_completed"]
        assert len(recorded) == 1
        assert recorded[0].details["reconstructed"] is True
        assert recorded[0].details["final_version"] == "1.5"

    def test_a_reconstructed_in_flight_processor_gets_its_own_event(self) -> None:
        """Nothing else announces "we inferred this phase from a report"."""
        rollout, device = _rollout({"main": "1.5"}, {"main": _as_rebuilt("main", "1.5")})
        events = EventLog()

        reconcile_from_report(
            rollout,
            device,
            _reading({"fwMainCur": 1.0, "fwMainArm": 1.5, "fwMainSta": int(FwOtaState.ARMED)}),
            event_log=events,
        )

        recorded = [e for e in events.get_events("rollout-restored") if e.event_type == "device_state_reconstructed"]
        assert len(recorded) == 1
        assert recorded[0].details["main_phase"] == MainPhase.ARMED.value


class TestWhatItRefusesToOverwrite:
    """Live state outranks a report. Only as-rebuilt processors are touched."""

    def test_a_processor_this_process_triggered_is_not_rewritten(self) -> None:
        """IN_PROGRESS means we sent the write; a stale report must not undo it."""
        in_flight = ProcessorState(
            processor="main",
            target_version="1.5",
            status=ProcessorStatus.IN_PROGRESS,
            main_phase=MainPhase.DOWNLOADING,
        )
        rollout, device = _rollout({"main": "1.5"}, {"main": in_flight})

        reconcile_from_report(rollout, device, _reading({"fwMainCur": 1.5}))

        assert device.processors["main"].status is ProcessorStatus.IN_PROGRESS
        assert device.processors["main"].completed_at is None

    def test_a_failed_processor_is_not_resurrected(self) -> None:
        failed = ProcessorState(
            processor="main", target_version="1.5", status=ProcessorStatus.FAILED, failure_type="non_retryable"
        )
        rollout, device = _rollout({"main": "1.5"}, {"main": failed})

        reconcile_from_report(rollout, device, _reading({"fwMainCur": 1.5}))

        assert device.processors["main"].status is ProcessorStatus.FAILED

    def test_a_retried_processor_is_left_alone(self) -> None:
        """retry_count > 0 is this process's own judgement, not a rebuild artefact."""
        retried = ProcessorState(processor="main", target_version="1.5", status=ProcessorStatus.PENDING, retry_count=1)
        rollout, device = _rollout({"main": "1.5"}, {"main": retried})

        reconcile_from_report(rollout, device, _reading({"fwMainCur": 1.0, "fwMainArm": 1.5}))

        assert device.processors["main"].status is ProcessorStatus.PENDING
        assert device.processors["main"].main_phase is None

    def test_a_processor_outside_the_rollout_targets_is_ignored(self) -> None:
        rollout, device = _rollout(
            {"main": "1.5"},
            {"main": _as_rebuilt("main", "1.5"), "coproc": _as_rebuilt("coproc", "2.5")},
        )

        reconcile_from_report(rollout, device, _reading({"fwMainCur": 1.5, "fwCoprocCur": 2.5}))

        assert device.processors["coproc"].status is ProcessorStatus.PENDING


class TestItRunsExactlyOnce:
    def test_a_second_tick_does_not_reconcile_again(self) -> None:
        """Once folded in, live state owns the device — a later report cannot re-rebuild it."""
        rollout, device = _rollout({"main": "1.5"}, {"main": _as_rebuilt("main", "1.5")})

        reconcile_from_report(rollout, device, _reading({"fwMainCur": 1.0, "fwMainPct": 0}))
        assert device.report_reconciled is True

        # The device now reports the target — but reconstruction is over; the
        # normal state-sync path is what completes it from here.
        device.processors["main"].status = ProcessorStatus.IN_PROGRESS
        reconcile_from_report(rollout, device, _reading({"fwMainCur": 1.5}))

        assert device.processors["main"].status is ProcessorStatus.IN_PROGRESS

    def test_an_unreadable_device_is_not_marked_reconciled(self) -> None:
        """It has said nothing yet; the fold must still be waiting for it."""
        rollout, device = _rollout({"main": "1.5"}, {"main": _as_rebuilt("main", "1.5")})

        reconcile_from_report(
            rollout,
            device,
            DeviceReading(node_id="wp1", unreadable_because=UnreadableReason.NOT_REGISTERED),
        )

        assert device.report_reconciled is False
        assert device.processors["main"].status is ProcessorStatus.PENDING
