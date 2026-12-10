# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Tests for ProcessorState dataclass."""

from datetime import UTC, datetime

from src.core.firmware.firmware_state import ProcessorState, ProcessorStatus


class TestProcessorState:
    """Test ProcessorState dataclass."""

    def test_create_minimal(self) -> None:
        """Create processor state with minimal fields."""
        state = ProcessorState(
            processor="main",
            target_version="1.2.0",
            status=ProcessorStatus.PENDING,
        )

        assert state.processor == "main"
        assert state.target_version == "1.2.0"
        assert state.status == ProcessorStatus.PENDING
        assert state.batch_id is None
        assert state.current_version is None
        assert state.progress_percent == 0
        assert state.error_code is None
        assert state.error_message is None
        assert state.started_at is None
        assert state.completed_at is None

    def test_create_complete(self) -> None:
        """Create processor state with all fields."""
        now = datetime.now(UTC)
        state = ProcessorState(
            processor="coproc",
            target_version="2.0.0",
            status=ProcessorStatus.IN_PROGRESS,
            batch_id="batch_123",
            current_version="1.9.0",
            progress_percent=50,
            error_code=None,
            error_message=None,
            started_at=now,
            completed_at=None,
        )

        assert state.processor == "coproc"
        assert state.target_version == "2.0.0"
        assert state.status == ProcessorStatus.IN_PROGRESS
        assert state.batch_id == "batch_123"
        assert state.current_version == "1.9.0"
        assert state.progress_percent == 50
        assert state.started_at == now
