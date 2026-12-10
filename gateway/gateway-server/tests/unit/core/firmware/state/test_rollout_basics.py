# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Tests for RolloutState basic properties."""

from datetime import UTC, datetime

from src.core.firmware.firmware_state import (
    DeviceRolloutState,
    RolloutState,
    RolloutStatus,
)


class TestRolloutStateBasics:
    """Test basic RolloutState creation and properties."""

    def test_create_rollout(self) -> None:
        """Create rollout state."""
        now = datetime.now(UTC)
        rollout = RolloutState(
            rollout_id="rollout_123",
            node_ids=["WP001", "WP002"],
            firmware_targets={"main": "1.2.0", "coproc": "2.0.0"},
            stage_percentages=[10, 50, 100],
            auto_advance_stages=True,
            auto_pause_threshold=20,
            scheduled_for=None,
            status=RolloutStatus.ACTIVE,
            devices={},
            stages=[],
            created_at=now,
            last_update_at=now,
        )

        assert rollout.rollout_id == "rollout_123"
        assert rollout.node_ids == ["WP001", "WP002"]
        assert rollout.firmware_targets == {"main": "1.2.0", "coproc": "2.0.0"}
        assert rollout.stage_percentages == [10, 50, 100]
        assert rollout.auto_advance_stages is True
        assert rollout.auto_pause_threshold == 20
        assert rollout.status == RolloutStatus.ACTIVE
        assert rollout.current_stage == 0

    def test_total_devices(self) -> None:
        """Count total devices."""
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
                    processors={},
                ),
                "WP002": DeviceRolloutState(
                    node_id="WP002",
                    stage_number=0,
                    processors={},
                ),
                "WP003": DeviceRolloutState(
                    node_id="WP003",
                    stage_number=0,
                    processors={},
                ),
            },
            stages=[],
            created_at=datetime.now(UTC),
            last_update_at=datetime.now(UTC),
        )

        assert rollout.total_devices == 3
