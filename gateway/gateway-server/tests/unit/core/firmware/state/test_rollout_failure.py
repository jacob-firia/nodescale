# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Tests for RolloutState failure rate and auto-pause."""

from datetime import UTC, datetime

from src.core.firmware.firmware_state import (
    DeviceRolloutState,
    ProcessorState,
    ProcessorStatus,
    RolloutState,
    RolloutStatus,
)


class TestRolloutStateFailureRate:
    """Test failure rate calculations."""

    def test_failure_rate_zero(self) -> None:
        """Failure rate is 0 when no devices failed."""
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
            },
            stages=[],
            created_at=datetime.now(UTC),
            last_update_at=datetime.now(UTC),
        )

        assert rollout.failure_rate == 0.0

    def test_failure_rate_partial(self) -> None:
        """Failure rate is calculated correctly."""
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
                            status=ProcessorStatus.COMPLETED,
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
                            status=ProcessorStatus.IN_PROGRESS,
                        ),
                    },
                ),
            },
            stages=[],
            created_at=datetime.now(UTC),
            last_update_at=datetime.now(UTC),
        )

        # 1 failed out of 4 total = 0.25
        assert rollout.failure_rate == 0.25


class TestRolloutStateAutoPause:
    """Test auto-pause logic."""

    def test_should_auto_pause_false_no_threshold(self) -> None:
        """Should not auto-pause if no threshold is set."""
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
            },
            stages=[],
            created_at=datetime.now(UTC),
            last_update_at=datetime.now(UTC),
        )

        assert rollout.should_auto_pause() is False

    def test_should_auto_pause_false_below_threshold(self) -> None:
        """Should not auto-pause if failure rate is below threshold."""
        rollout = RolloutState(
            rollout_id="rollout_123",
            node_ids=["WP001", "WP002", "WP003", "WP004"],
            firmware_targets={"main": "1.2.0"},
            stage_percentages=[100],
            auto_advance_stages=True,
            auto_pause_threshold=30,  # 30%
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
                            status=ProcessorStatus.COMPLETED,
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
                            status=ProcessorStatus.COMPLETED,
                        ),
                    },
                ),
            },
            stages=[],
            created_at=datetime.now(UTC),
            last_update_at=datetime.now(UTC),
        )

        # Failure rate is 25% (1/4), threshold is 30%
        assert rollout.should_auto_pause() is False

    def test_should_auto_pause_true_exceeds_threshold(self) -> None:
        """Should auto-pause if failure rate exceeds threshold."""
        rollout = RolloutState(
            rollout_id="rollout_123",
            node_ids=["WP001", "WP002", "WP003", "WP004"],
            firmware_targets={"main": "1.2.0"},
            stage_percentages=[100],
            auto_advance_stages=True,
            auto_pause_threshold=20,  # 20%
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
                            status=ProcessorStatus.COMPLETED,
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
                            status=ProcessorStatus.COMPLETED,
                        ),
                    },
                ),
            },
            stages=[],
            created_at=datetime.now(UTC),
            last_update_at=datetime.now(UTC),
        )

        # Failure rate is 25% (1/4), threshold is 20%
        assert rollout.should_auto_pause() is True
