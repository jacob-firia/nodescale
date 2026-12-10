# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Shared fixtures for the devices-context unit tests."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from src.core.shared.clock import TestClock, reset_clock, set_clock

if TYPE_CHECKING:
    from collections.abc import Iterator


@pytest.fixture
def frozen_clock() -> Iterator[TestClock]:
    """Install a TestClock so every clock read is deterministic.

    Time stands still until the test calls ``advance()`` /
    ``advance_by()`` explicitly. Covers ``now()``, ``epoch()``, and
    ``monotonic()`` — all three delegate to the active clock, so
    timeout/backoff code under test sees one consistent timeline.
    """
    clock = TestClock()
    set_clock(clock)
    yield clock
    reset_clock()
