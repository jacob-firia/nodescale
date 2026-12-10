# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for rollout processor timeout rules."""

from datetime import UTC, datetime, timedelta

import pytest

from src.core.firmware.rules.firmware_rules import is_processor_timed_out


@pytest.mark.unit
class TestProcessorTimeout:
    def test_no_timeout_when_pending(self) -> None:
        assert not is_processor_timed_out(
            status="pending",
            started_at=None,
            last_progress_at=None,
            trigger_timeout_sec=10,
            stall_timeout_sec=300,
        )

    def test_stall_timeout_when_progress_stops(self) -> None:
        stale = datetime.now(UTC) - timedelta(seconds=400)
        assert is_processor_timed_out(
            status="in_progress",
            started_at=stale,
            last_progress_at=stale,
            trigger_timeout_sec=10,
            stall_timeout_sec=300,
        )

    def test_no_stall_when_recent_progress(self) -> None:
        recent = datetime.now(UTC) - timedelta(seconds=10)
        started = datetime.now(UTC) - timedelta(seconds=600)
        assert not is_processor_timed_out(
            status="in_progress",
            started_at=started,
            last_progress_at=recent,
            trigger_timeout_sec=10,
            stall_timeout_sec=300,
        )

    def test_trigger_timeout_no_progress_ever(self) -> None:
        old_start = datetime.now(UTC) - timedelta(seconds=60)
        assert is_processor_timed_out(
            status="in_progress",
            started_at=old_start,
            last_progress_at=None,
            trigger_timeout_sec=30,
            stall_timeout_sec=300,
        )

    def test_no_trigger_timeout_when_progress_exists(self) -> None:
        old_start = datetime.now(UTC) - timedelta(seconds=60)
        recent = datetime.now(UTC) - timedelta(seconds=5)
        assert not is_processor_timed_out(
            status="in_progress",
            started_at=old_start,
            last_progress_at=recent,
            trigger_timeout_sec=30,
            stall_timeout_sec=300,
        )

    def test_completed_never_times_out(self) -> None:
        stale = datetime.now(UTC) - timedelta(seconds=9999)
        assert not is_processor_timed_out(
            status="completed",
            started_at=stale,
            last_progress_at=stale,
            trigger_timeout_sec=10,
            stall_timeout_sec=300,
        )

    def test_failed_never_times_out(self) -> None:
        stale = datetime.now(UTC) - timedelta(seconds=9999)
        assert not is_processor_timed_out(
            status="failed",
            started_at=stale,
            last_progress_at=stale,
            trigger_timeout_sec=10,
            stall_timeout_sec=300,
        )
