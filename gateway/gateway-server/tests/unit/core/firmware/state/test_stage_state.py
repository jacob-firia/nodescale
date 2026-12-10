# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Tests for StageState dataclass."""

from datetime import UTC, datetime

from src.core.firmware.firmware_state import (
    DeviceRolloutState,
    ProcessorState,
    ProcessorStatus,
    StageState,
)


class TestStageState:
    """Test StageState dataclass."""

    def test_create_stage(self) -> None:
        """Create stage state."""
        now = datetime.now(UTC)
        stage = StageState(
            stage_number=0,
            target_percentage=10,
            device_ids={"WP001", "WP002"},
            started_at=now,
            approved_at=None,
        )

        assert stage.stage_number == 0
        assert stage.target_percentage == 10
        assert stage.device_ids == {"WP001", "WP002"}
        assert stage.started_at == now
        assert stage.approved_at is None

    def test_is_complete_true(self) -> None:
        """Stage is complete when all devices are done."""
        stage = StageState(
            stage_number=0,
            target_percentage=10,
            device_ids={"WP001", "WP002"},
        )

        devices = {
            "WP001": DeviceRolloutState(
                node_id="WP001",
                stage_number=0,
                processors={
                    "main": ProcessorState(
                        processor="main",
                        target_version="1.2.0",
                        status=ProcessorStatus.COMPLETED,
                    ),
                },
            ),
            "WP002": DeviceRolloutState(
                node_id="WP002",
                stage_number=0,
                processors={
                    "main": ProcessorState(
                        processor="main",
                        target_version="1.2.0",
                        status=ProcessorStatus.COMPLETED,
                    ),
                },
            ),
        }

        assert stage.is_complete(devices) is True

    def test_is_complete_false_in_progress(self) -> None:
        """Stage is not complete when devices are in progress."""
        stage = StageState(
            stage_number=0,
            target_percentage=10,
            device_ids={"WP001", "WP002"},
        )

        devices = {
            "WP001": DeviceRolloutState(
                node_id="WP001",
                stage_number=0,
                processors={
                    "main": ProcessorState(
                        processor="main",
                        target_version="1.2.0",
                        status=ProcessorStatus.COMPLETED,
                    ),
                },
            ),
            "WP002": DeviceRolloutState(
                node_id="WP002",
                stage_number=0,
                processors={
                    "main": ProcessorState(
                        processor="main",
                        target_version="1.2.0",
                        status=ProcessorStatus.IN_PROGRESS,
                    ),
                },
            ),
        }

        assert stage.is_complete(devices) is False

    def test_is_complete_false_pending(self) -> None:
        """Stage is not complete when devices are pending."""
        stage = StageState(
            stage_number=0,
            target_percentage=10,
            device_ids={"WP001"},
        )

        devices = {
            "WP001": DeviceRolloutState(
                node_id="WP001",
                stage_number=0,
                processors={
                    "main": ProcessorState(
                        processor="main",
                        target_version="1.2.0",
                        status=ProcessorStatus.PENDING,
                    ),
                },
            ),
        }

        assert stage.is_complete(devices) is False

    def test_is_complete_with_failed(self) -> None:
        """Stage is complete even if some devices failed."""
        stage = StageState(
            stage_number=0,
            target_percentage=10,
            device_ids={"WP001", "WP002"},
        )

        devices = {
            "WP001": DeviceRolloutState(
                node_id="WP001",
                stage_number=0,
                processors={
                    "main": ProcessorState(
                        processor="main",
                        target_version="1.2.0",
                        status=ProcessorStatus.COMPLETED,
                    ),
                },
            ),
            "WP002": DeviceRolloutState(
                node_id="WP002",
                stage_number=0,
                processors={
                    "main": ProcessorState(
                        processor="main",
                        target_version="1.2.0",
                        status=ProcessorStatus.FAILED,
                    ),
                },
            ),
        }

        assert stage.is_complete(devices) is True
