# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Tests for the core/site/composition factory."""

from __future__ import annotations

import pytest


@pytest.mark.unit
class TestSiteComposition:
    def test_build_site_returns_get_site_view_model(self):
        from src.core.site.composition import build_site

        result = build_site()
        assert "get_site_view_model" in result
        assert callable(result["get_site_view_model"])

    def test_build_site_get_site_view_model_is_the_use_case(self):
        from src.core.site.composition import build_site
        from src.core.site.use_cases.queries.get_site_view_model import get_site_view_model

        result = build_site()
        assert result["get_site_view_model"] is get_site_view_model
