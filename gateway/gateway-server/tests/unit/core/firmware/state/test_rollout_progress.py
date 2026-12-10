# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Tests for RolloutState progress calculations."""

from datetime import UTC, datetime

from src.core.firmware.firmware_state import (
    DeviceRolloutState,
    ProcessorState,
    ProcessorStatus,
    RolloutState,
    RolloutStatus,
)


class TestRolloutStateProgress:
    """Test progress calculations."""

    def test_overall_progress_zero(self) -> None:
        """Overall progress is 0 for pending devices."""
        rollout = RolloutState(
            rollout_id="rollout_123",
            node_ids=["WP001", "WP002"],
            firmware_targets={"main": "1.2.0"},
            stage_percentages=[100],
            auto_advance_stages=True,
            auto_pause_threshold=None,
            scheduled_for=None,
            status=RolloutStatus.ACTIVE,
            devices={
                "WP001": DeviceRolloutState(
                    node_id="WP001",
                    stage_number=0,
                    processors={
                        "main": ProcessorState(
                            processor="main",
                            target_version="1.2.0",
                            status=ProcessorStatus.PENDING,
                            progress_percent=0,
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
                            status=ProcessorStatus.PENDING,
                            progress_percent=0,
                        ),
                    },
                ),
            },
            stages=[],
            created_at=datetime.now(UTC),
            last_update_at=datetime.now(UTC),
        )

        assert rollout.overall_progress == 0

    def test_overall_progress_partial(self) -> None:
        """Overall progress is average of device progress."""
        rollout = RolloutState(
            rollout_id="rollout_123",
            node_ids=["WP001", "WP002"],
            firmware_targets={"main": "1.2.0"},
            stage_percentages=[100],
            auto_advance_stages=True,
            auto_pause_threshold=None,
            scheduled_for=None,
            status=RolloutStatus.ACTIVE,
            devices={
                "WP001": DeviceRolloutState(
                    node_id="WP001",
                    stage_number=0,
                    processors={
                        "main": ProcessorState(
                            processor="main",
                            target_version="1.2.0",
                            status=ProcessorStatus.COMPLETED,
                            progress_percent=100,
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
                            progress_percent=50,
                        ),
                    },
                ),
            },
            stages=[],
            created_at=datetime.now(UTC),
            last_update_at=datetime.now(UTC),
        )

        # (100 + 50) / 2 = 75
        assert rollout.overall_progress == 75

    def test_overall_progress_excludes_skipped_processors(self) -> None:
        """SKIPPED processors are excluded from device.overall_progress so a
        rollout that targets only one of N known processors can reach 100%
        on completion. Pre-fix, a 1-targeted-processor rollout on a
        2-processor device capped at 50%.
        """
        rollout = RolloutState(
            rollout_id="rollout_skipped",
            node_ids=["WP001"],
            firmware_targets={"coproc": "1.5"},
            stage_percentages=[100],
            auto_advance_stages=True,
            auto_pause_threshold=None,
            scheduled_for=None,
            status=RolloutStatus.ACTIVE,
            devices={
                "WP001": DeviceRolloutState(
                    node_id="WP001",
                    stage_number=0,
                    processors={
                        "coproc": ProcessorState(
                            processor="coproc",
                            target_version="1.5",
                            status=ProcessorStatus.COMPLETED,
                            progress_percent=100,
                        ),
                        # main is auto-created as SKIPPED by create_device_state
                        # because it isn't in firmware_targets. Without the
                        # exclusion, this drags overall_progress down to 50.
                        "main": ProcessorState(
                            processor="main",
                            target_version="",
                            status=ProcessorStatus.SKIPPED,
                            progress_percent=0,
                        ),
                    },
                ),
            },
            stages=[],
            created_at=datetime.now(UTC),
            last_update_at=datetime.now(UTC),
        )

        # Only the targeted coproc counts; SKIPPED main is filtered out.
        assert rollout.overall_progress == 100
