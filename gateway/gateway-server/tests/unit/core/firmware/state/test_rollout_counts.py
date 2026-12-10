# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Tests for RolloutState device counting properties."""

from datetime import UTC, datetime

from src.core.firmware.firmware_state import (
    DeviceRolloutState,
    ProcessorState,
    ProcessorStatus,
    RolloutState,
    RolloutStatus,
)


class TestRolloutStateDeviceCounts:
    """Test device counting properties."""

    def test_devices_completed(self) -> None:
        """Count completed devices."""
        rollout = RolloutState(
            rollout_id="rollout_123",
            node_ids=["WP001", "WP002", "WP003"],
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
                "WP003": DeviceRolloutState(
                    node_id="WP003",
                    stage_number=0,
                    processors={
                        "main": ProcessorState(
                            processor="main",
                            target_version="1.2.0",
                            status=ProcessorStatus.IN_PROGRESS,
                        ),
                    },
                ),
            },
            stages=[],
            created_at=datetime.now(UTC),
            last_update_at=datetime.now(UTC),
        )

        assert rollout.devices_completed == 2

    def test_devices_failed(self) -> None:
        """Count failed devices."""
        rollout = RolloutState(
            rollout_id="rollout_123",
            node_ids=["WP001", "WP002", "WP003"],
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
                            status=ProcessorStatus.FAILED,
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
                "WP003": DeviceRolloutState(
                    node_id="WP003",
                    stage_number=0,
                    processors={
                        "main": ProcessorState(
                            processor="main",
                            target_version="1.2.0",
                            status=ProcessorStatus.IN_PROGRESS,
                        ),
                    },
                ),
            },
            stages=[],
            created_at=datetime.now(UTC),
            last_update_at=datetime.now(UTC),
        )

        assert rollout.devices_failed == 1

    def test_devices_in_progress(self) -> None:
        """Count in-progress devices."""
        rollout = RolloutState(
            rollout_id="rollout_123",
            node_ids=["WP001", "WP002", "WP003", "WP004"],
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
                            status=ProcessorStatus.IN_PROGRESS,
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
                "WP003": DeviceRolloutState(
                    node_id="WP003",
                    stage_number=0,
                    processors={
                        "main": ProcessorState(
                            processor="main",
                            target_version="1.2.0",
                            status=ProcessorStatus.IN_PROGRESS,
                        ),
                    },
                ),
                "WP004": DeviceRolloutState(
                    node_id="WP004",
                    stage_number=0,
                    processors={
                        "main": ProcessorState(
                            processor="main",
                            target_version="1.2.0",
                            status=ProcessorStatus.PENDING,
                        ),
                    },
                ),
            },
            stages=[],
            created_at=datetime.now(UTC),
            last_update_at=datetime.now(UTC),
        )

        assert rollout.devices_in_progress == 2
