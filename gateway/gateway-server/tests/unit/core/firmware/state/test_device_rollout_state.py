# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Tests for DeviceRolloutState dataclass."""

from src.core.firmware.firmware_state import (
    DeviceRolloutState,
    ProcessorState,
    ProcessorStatus,
)


class TestDeviceRolloutState:
    """Test DeviceRolloutState dataclass."""

    def test_create_device_state(self) -> None:
        """Create device rollout state."""
        processors = {
            "main": ProcessorState(
                processor="main",
                target_version="1.2.0",
                status=ProcessorStatus.PENDING,
            ),
            "coproc": ProcessorState(
                processor="coproc",
                target_version="2.0.0",
                status=ProcessorStatus.PENDING,
            ),
        }

        state = DeviceRolloutState(
            node_id="WP001",
            stage_number=0,
            processors=processors,
        )

        assert state.node_id == "WP001"
        assert state.stage_number == 0
        assert len(state.processors) == 2

    def test_current_processor_in_progress(self) -> None:
        """Get processor currently being updated."""
        processors = {
            "coproc": ProcessorState(
                processor="coproc",
                target_version="2.0.0",
                status=ProcessorStatus.COMPLETED,
            ),
            "main": ProcessorState(
                processor="main",
                target_version="1.2.0",
                status=ProcessorStatus.IN_PROGRESS,
            ),
        }

        state = DeviceRolloutState(
            node_id="WP001",
            stage_number=0,
            processors=processors,
        )

        current = state.current_processor
        assert current is not None
        assert current.processor == "main"
        assert current.status == ProcessorStatus.IN_PROGRESS

    def test_current_processor_none(self) -> None:
        """Return None when no processor is in progress."""
        processors = {
            "main": ProcessorState(
                processor="main",
                target_version="1.2.0",
                status=ProcessorStatus.COMPLETED,
            ),
            "coproc": ProcessorState(
                processor="coproc",
                target_version="2.0.0",
                status=ProcessorStatus.PENDING,
            ),
        }

        state = DeviceRolloutState(
            node_id="WP001",
            stage_number=0,
            processors=processors,
        )

        assert state.current_processor is None

    def test_overall_status_failed(self) -> None:
        """Overall status is FAILED if any processor failed."""
        processors = {
            "coproc": ProcessorState(
                processor="coproc",
                target_version="2.0.0",
                status=ProcessorStatus.COMPLETED,
            ),
            "main": ProcessorState(
                processor="main",
                target_version="1.2.0",
                status=ProcessorStatus.FAILED,
            ),
        }

        state = DeviceRolloutState(
            node_id="WP001",
            stage_number=0,
            processors=processors,
        )

        assert state.overall_status == ProcessorStatus.FAILED

    def test_overall_status_completed(self) -> None:
        """Overall status is COMPLETED if all processors completed."""
        processors = {
            "main": ProcessorState(
                processor="main",
                target_version="1.2.0",
                status=ProcessorStatus.COMPLETED,
            ),
            "coproc": ProcessorState(
                processor="coproc",
                target_version="2.0.0",
                status=ProcessorStatus.COMPLETED,
            ),
        }

        state = DeviceRolloutState(
            node_id="WP001",
            stage_number=0,
            processors=processors,
        )

        assert state.overall_status == ProcessorStatus.COMPLETED

    def test_overall_status_in_progress(self) -> None:
        """Overall status is IN_PROGRESS if any processor is in progress."""
        processors = {
            "coproc": ProcessorState(
                processor="coproc",
                target_version="2.0.0",
                status=ProcessorStatus.COMPLETED,
            ),
            "main": ProcessorState(
                processor="main",
                target_version="1.2.0",
                status=ProcessorStatus.IN_PROGRESS,
            ),
        }

        state = DeviceRolloutState(
            node_id="WP001",
            stage_number=0,
            processors=processors,
        )

        assert state.overall_status == ProcessorStatus.IN_PROGRESS

    def test_overall_status_pending(self) -> None:
        """Overall status is PENDING if all processors are pending."""
        processors = {
            "main": ProcessorState(
                processor="main",
                target_version="1.2.0",
                status=ProcessorStatus.PENDING,
            ),
            "coproc": ProcessorState(
                processor="coproc",
                target_version="2.0.0",
                status=ProcessorStatus.PENDING,
            ),
        }

        state = DeviceRolloutState(
            node_id="WP001",
            stage_number=0,
            processors=processors,
        )

        assert state.overall_status == ProcessorStatus.PENDING

    def test_overall_status_in_progress_when_failed_retryable_with_retries_left(self) -> None:
        """A retryable FAILED processor with retries left is awaiting retry, not terminal."""
        processors = {
            "main": ProcessorState(
                processor="main",
                target_version="1.2.0",
                status=ProcessorStatus.PENDING,
            ),
            "coproc": ProcessorState(
                processor="coproc",
                target_version="2.0.0",
                status=ProcessorStatus.FAILED,
                failure_type="retryable",
                retry_count=0,
                error_code="bootloader_wedge",
            ),
        }

        state = DeviceRolloutState(
            node_id="WP001",
            stage_number=0,
            processors=processors,
            max_retries=3,
        )

        # While retries remain, the device is awaiting retry, not terminal.
        # The orchestrator's `_is_rollout_complete` keys off this — returning FAILED
        # here causes the rollout to finalize before the auto_retry_delay_sec window.
        assert state.overall_status == ProcessorStatus.IN_PROGRESS

    def test_overall_status_in_progress_when_timed_out_retryable_with_retries_left(self) -> None:
        """A retryable TIMED_OUT processor with retries left is awaiting retry, not terminal."""
        processors = {
            "main": ProcessorState(
                processor="main",
                target_version="1.2.0",
                status=ProcessorStatus.PENDING,
            ),
            "coproc": ProcessorState(
                processor="coproc",
                target_version="2.0.0",
                status=ProcessorStatus.TIMED_OUT,
                failure_type="retryable",
                retry_count=1,
                error_code="timeout_stall",
            ),
        }

        state = DeviceRolloutState(
            node_id="WP001",
            stage_number=0,
            processors=processors,
            max_retries=3,
        )

        assert state.overall_status == ProcessorStatus.IN_PROGRESS

    def test_overall_status_failed_when_retries_exhausted(self) -> None:
        """A retryable FAILED processor is terminal once retry_count == max_retries."""
        processors = {
            "main": ProcessorState(
                processor="main",
                target_version="1.2.0",
                status=ProcessorStatus.PENDING,
            ),
            "coproc": ProcessorState(
                processor="coproc",
                target_version="2.0.0",
                status=ProcessorStatus.FAILED,
                failure_type="retryable",
                retry_count=3,
                error_code="bootloader_wedge",
            ),
        }

        state = DeviceRolloutState(
            node_id="WP001",
            stage_number=0,
            processors=processors,
            max_retries=3,
        )

        assert state.overall_status == ProcessorStatus.FAILED

    def test_overall_status_failed_when_non_retryable(self) -> None:
        """A non_retryable FAILED processor is immediately terminal regardless of retry_count."""
        processors = {
            "main": ProcessorState(
                processor="main",
                target_version="1.2.0",
                status=ProcessorStatus.PENDING,
            ),
            "coproc": ProcessorState(
                processor="coproc",
                target_version="2.0.0",
                status=ProcessorStatus.FAILED,
                failure_type="non_retryable",
                retry_count=0,
                error_code="cascade_failure",
            ),
        }

        state = DeviceRolloutState(
            node_id="WP001",
            stage_number=0,
            processors=processors,
            max_retries=3,
        )

        assert state.overall_status == ProcessorStatus.FAILED

    def test_overall_status_failed_when_max_retries_zero(self) -> None:
        """A retryable FAILED processor is terminal when the rollout's max_retries is 0."""
        processors = {
            "main": ProcessorState(
                processor="main",
                target_version="1.2.0",
                status=ProcessorStatus.PENDING,
            ),
            "coproc": ProcessorState(
                processor="coproc",
                target_version="2.0.0",
                status=ProcessorStatus.FAILED,
                failure_type="retryable",
                retry_count=0,
                error_code="bootloader_wedge",
            ),
        }

        state = DeviceRolloutState(
            node_id="WP001",
            stage_number=0,
            processors=processors,
            max_retries=0,
        )

        assert state.overall_status == ProcessorStatus.FAILED

    def test_overall_progress_zero(self) -> None:
        """Overall progress is 0 for pending processors."""
        processors = {
            "main": ProcessorState(
                processor="main",
                target_version="1.2.0",
                status=ProcessorStatus.PENDING,
                progress_percent=0,
            ),
            "coproc": ProcessorState(
                processor="coproc",
                target_version="2.0.0",
                status=ProcessorStatus.PENDING,
                progress_percent=0,
            ),
        }

        state = DeviceRolloutState(
            node_id="WP001",
            stage_number=0,
            processors=processors,
        )

        assert state.overall_progress == 0

    def test_overall_progress_partial(self) -> None:
        """Overall progress is weighted average."""
        processors = {
            "main": ProcessorState(
                processor="main",
                target_version="1.2.0",
                status=ProcessorStatus.COMPLETED,
                progress_percent=100,
            ),
            "coproc": ProcessorState(
                processor="coproc",
                target_version="2.0.0",
                status=ProcessorStatus.IN_PROGRESS,
                progress_percent=50,
            ),
        }

        state = DeviceRolloutState(
            node_id="WP001",
            stage_number=0,
            processors=processors,
        )

        # (100 + 50) / 2 = 75
        assert state.overall_progress == 75

    def test_overall_progress_complete(self) -> None:
        """Overall progress is 100 when all complete."""
        processors = {
            "main": ProcessorState(
                processor="main",
                target_version="1.2.0",
                status=ProcessorStatus.COMPLETED,
                progress_percent=100,
            ),
            "coproc": ProcessorState(
                processor="coproc",
                target_version="2.0.0",
                status=ProcessorStatus.COMPLETED,
                progress_percent=100,
            ),
        }

        state = DeviceRolloutState(
            node_id="WP001",
            stage_number=0,
            processors=processors,
        )

        assert state.overall_progress == 100
