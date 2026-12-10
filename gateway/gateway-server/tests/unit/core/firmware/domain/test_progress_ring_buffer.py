# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Tests for ProcessorState progress ring buffer."""

from datetime import UTC, datetime

import pytest

from src.core.firmware.firmware_state import ProcessorState, ProcessorStatus
from src.core.shared.ring_buffer import RingBuffer


@pytest.mark.unit
def test_progress_samples_defaults_to_empty_ring_buffer() -> None:
    """New ProcessorState has empty progress_samples."""
    proc = ProcessorState(
        processor="main",
        target_version="0.1",
        status=ProcessorStatus.PENDING,
    )
    assert isinstance(proc.progress_samples, RingBuffer)
    assert len(proc.progress_samples) == 0


@pytest.mark.unit
def test_progress_samples_capped_at_30() -> None:
    """Ring buffer is capped at 30 entries."""
    proc = ProcessorState(
        processor="main",
        target_version="0.1",
        status=ProcessorStatus.IN_PROGRESS,
    )
    now = datetime.now(UTC)
    for i in range(50):
        proc.progress_samples.append((now, i))

    assert len(proc.progress_samples) == 30
    # Oldest entries evicted — first entry should be i=20
    assert proc.progress_samples.get_all()[0][1] == 20


@pytest.mark.unit
def test_progress_samples_cleared_on_retry() -> None:
    """When retry_count increases, samples should be manually cleared."""
    proc = ProcessorState(
        processor="main",
        target_version="0.1",
        status=ProcessorStatus.IN_PROGRESS,
    )
    now = datetime.now(UTC)
    proc.progress_samples.append((now, 50))
    assert len(proc.progress_samples) == 1

    # Simulate retry: clear samples
    proc.progress_samples.clear()
    assert len(proc.progress_samples) == 0
