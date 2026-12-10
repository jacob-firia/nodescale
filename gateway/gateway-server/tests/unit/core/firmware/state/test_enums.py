# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Tests for state enums."""

from src.core.firmware.firmware_state import ProcessorStatus, RolloutStatus


class TestProcessorStatus:
    """Test ProcessorStatus enum."""

    def test_enum_values(self) -> None:
        """Verify all expected status values exist."""
        assert ProcessorStatus.PENDING.value == "pending"
        assert ProcessorStatus.IN_PROGRESS.value == "in_progress"
        assert ProcessorStatus.COMPLETED.value == "completed"
        assert ProcessorStatus.FAILED.value == "failed"
        assert ProcessorStatus.SKIPPED.value == "skipped"


class TestRolloutStatus:
    """Test RolloutStatus enum."""

    def test_enum_values(self) -> None:
        """Verify all expected status values exist."""
        assert RolloutStatus.ACTIVE.value == "active"
        assert RolloutStatus.PAUSED.value == "paused"
        assert RolloutStatus.COMPLETED.value == "completed"
        assert RolloutStatus.FAILED.value == "failed"
        assert RolloutStatus.CANCELLED.value == "cancelled"
