# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for retry rules."""

from datetime import UTC, datetime, timedelta

import pytest

from src.core.firmware.rules.firmware_rules import should_retry_processor


@pytest.mark.unit
class TestRetryEligibility:
    def test_retryable_failure_below_max(self) -> None:
        assert should_retry_processor(
            status="timed_out",
            failure_type="retryable",
            retry_count=0,
            max_retries=3,
            auto_retry_enabled=True,
            auto_retry_delay_sec=0,
            completed_at=None,
            now=datetime.now(UTC),
        )

    def test_no_retry_at_max(self) -> None:
        assert not should_retry_processor(
            status="timed_out",
            failure_type="retryable",
            retry_count=3,
            max_retries=3,
            auto_retry_enabled=True,
            auto_retry_delay_sec=0,
            completed_at=None,
            now=datetime.now(UTC),
        )

    def test_no_retry_for_non_retryable(self) -> None:
        assert not should_retry_processor(
            status="failed",
            failure_type="non_retryable",
            retry_count=0,
            max_retries=3,
            auto_retry_enabled=True,
            auto_retry_delay_sec=0,
            completed_at=None,
            now=datetime.now(UTC),
        )

    def test_no_retry_when_auto_retry_disabled(self) -> None:
        assert not should_retry_processor(
            status="failed",
            failure_type="retryable",
            retry_count=0,
            max_retries=3,
            auto_retry_enabled=False,
            auto_retry_delay_sec=300,
            completed_at=datetime.now(UTC),
            now=datetime.now(UTC),
        )

    def test_no_retry_before_delay_elapsed(self) -> None:
        failed_at = datetime(2026, 4, 23, 12, 0, 0, tzinfo=UTC)
        current = failed_at + timedelta(seconds=60)  # 60s elapsed; delay is 300s

        assert not should_retry_processor(
            status="failed",
            failure_type="retryable",
            retry_count=0,
            max_retries=3,
            auto_retry_enabled=True,
            auto_retry_delay_sec=300,
            completed_at=failed_at,
            now=current,
        )

    def test_retry_eligible_after_delay_elapsed(self) -> None:
        failed_at = datetime(2026, 4, 23, 12, 0, 0, tzinfo=UTC)
        current = failed_at + timedelta(seconds=301)

        assert should_retry_processor(
            status="failed",
            failure_type="retryable",
            retry_count=0,
            max_retries=3,
            auto_retry_enabled=True,
            auto_retry_delay_sec=300,
            completed_at=failed_at,
            now=current,
        )

    def test_retry_eligible_immediately_when_completed_at_none(self) -> None:
        """Defensive: if completed_at is None we treat the failure as instantly eligible."""
        assert should_retry_processor(
            status="failed",
            failure_type="retryable",
            retry_count=0,
            max_retries=3,
            auto_retry_enabled=True,
            auto_retry_delay_sec=300,
            completed_at=None,
            now=datetime.now(UTC),
        )
