# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for compute_quality (the server-side freshness tier)."""

from __future__ import annotations

import pytest

from src.core.devices.rules.freshness import STALE_THRESHOLD_SEC, compute_quality

pytestmark = pytest.mark.unit


class TestComputeQuality:
    def test_offline_is_bad(self) -> None:
        assert compute_quality(is_online=False, seconds_since_last_heard=0) == "bad"
        assert compute_quality(is_online=False, seconds_since_last_heard=None) == "bad"

    def test_never_heard_is_bad(self) -> None:
        assert compute_quality(is_online=True, seconds_since_last_heard=None) == "bad"

    def test_online_recent_is_good(self) -> None:
        assert compute_quality(is_online=True, seconds_since_last_heard=0) == "good"
        assert compute_quality(is_online=True, seconds_since_last_heard=STALE_THRESHOLD_SEC) == "good"

    def test_online_aged_is_stale(self) -> None:
        assert compute_quality(is_online=True, seconds_since_last_heard=STALE_THRESHOLD_SEC + 1) == "stale"

    def test_threshold_default_is_60(self) -> None:
        assert STALE_THRESHOLD_SEC == 60
