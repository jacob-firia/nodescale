# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for asset-tag freshness classification."""

import pytest

from src.core.asset_tags.constants import (
    LOST_THRESHOLD_MIN,
    STALE_THRESHOLD_MIN,
    AssetTagFreshness,
    compute_freshness,
)


@pytest.mark.unit
class TestComputeFreshness:
    def test_zero_seconds_is_live(self):
        assert compute_freshness(0) == AssetTagFreshness.LIVE

    def test_under_one_minute_is_live(self):
        assert compute_freshness(59) == AssetTagFreshness.LIVE

    def test_exactly_one_minute_is_recent(self):
        # Boundary: ≤ 1 min is LIVE; > 1 min is RECENT
        assert compute_freshness(60) == AssetTagFreshness.RECENT

    def test_under_five_minutes_is_recent(self):
        assert compute_freshness(STALE_THRESHOLD_MIN * 60 - 1) == AssetTagFreshness.RECENT

    def test_exactly_five_minutes_is_stale(self):
        # Boundary matches the legacy FE behavior (>= 5 min → 'stale').
        assert compute_freshness(STALE_THRESHOLD_MIN * 60) == AssetTagFreshness.STALE

    def test_under_sixty_minutes_is_stale(self):
        assert compute_freshness(LOST_THRESHOLD_MIN * 60 - 1) == AssetTagFreshness.STALE

    def test_exactly_sixty_minutes_is_lost(self):
        assert compute_freshness(LOST_THRESHOLD_MIN * 60) == AssetTagFreshness.LOST

    def test_far_past_is_lost(self):
        assert compute_freshness(86_400) == AssetTagFreshness.LOST  # 1 day

    def test_negative_age_is_live(self):
        """Clock-skew tolerance: a negative age (gateway clock behind tag clock)
        is classified as LIVE, not raised as an error. Matches the rule's
        docstring contract.
        """
        assert compute_freshness(-1) == AssetTagFreshness.LIVE
        assert compute_freshness(-30) == AssetTagFreshness.LIVE
        assert compute_freshness(-3600) == AssetTagFreshness.LIVE


@pytest.mark.unit
class TestThresholdConstants:
    def test_stale_threshold_matches_legacy_fe(self):
        assert STALE_THRESHOLD_MIN == 5

    def test_lost_threshold_matches_legacy_fe(self):
        assert LOST_THRESHOLD_MIN == 60


@pytest.mark.unit
class TestAssetTagFreshnessEnum:
    def test_enum_values_are_lowercase_strings(self):
        # The wire form is camelCase via CamelModel; the enum's str values must
        # match the schema's Literal type ('live' | 'recent' | 'stale' | 'lost').
        assert AssetTagFreshness.LIVE.value == "live"
        assert AssetTagFreshness.RECENT.value == "recent"
        assert AssetTagFreshness.STALE.value == "stale"
        assert AssetTagFreshness.LOST.value == "lost"
