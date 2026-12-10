# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for overlay_rules — pure utility functions."""

from __future__ import annotations

import pytest

from src.core.overlays.rules.overlay_rules import generate_overlay_url

pytestmark = pytest.mark.unit


class TestGenerateOverlayUrl:
    """Tests for generate_overlay_url."""

    def test_points_at_the_image_endpoint(self) -> None:
        """URL is the image endpoint with the id as a cache-buster."""
        assert generate_overlay_url(7) == "/api/v1/overlays/image?v=7"

    def test_different_ids_give_different_urls(self) -> None:
        """A replaced overlay (new row, new id) gets a new URL, so a browser
        that cached the old URL never shows the old image."""
        assert generate_overlay_url(1) != generate_overlay_url(2)
