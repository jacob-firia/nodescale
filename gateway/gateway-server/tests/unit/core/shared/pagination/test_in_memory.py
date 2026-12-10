# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Tests for paginate_in_memory."""

from __future__ import annotations

import pytest

from src.core.shared.pagination import paginate_in_memory

pytestmark = pytest.mark.unit


class TestPaginateInMemory:
    def test_empty_input(self) -> None:
        page, total, has_more = paginate_in_memory([], limit=10, offset=0)
        assert page == []
        assert total == 0
        assert has_more is False

    def test_returns_all_when_no_limit(self) -> None:
        items = [1, 2, 3, 4, 5]
        page, total, has_more = paginate_in_memory(items, limit=None, offset=0)
        assert page == [1, 2, 3, 4, 5]
        assert total == 5
        assert has_more is False

    def test_limit_truncates_and_sets_has_more(self) -> None:
        items = list(range(10))
        page, total, has_more = paginate_in_memory(items, limit=3, offset=0)
        assert page == [0, 1, 2]
        assert total == 10
        assert has_more is True

    def test_offset_skips_items(self) -> None:
        items = list(range(10))
        page, total, has_more = paginate_in_memory(items, limit=3, offset=5)
        assert page == [5, 6, 7]
        assert total == 10
        assert has_more is True

    def test_offset_past_end_returns_empty_but_total_intact(self) -> None:
        items = list(range(5))
        page, total, has_more = paginate_in_memory(items, limit=10, offset=100)
        assert page == []
        assert total == 5
        assert has_more is False

    def test_last_page_has_more_false(self) -> None:
        items = list(range(10))
        page, total, has_more = paginate_in_memory(items, limit=5, offset=5)
        assert page == [5, 6, 7, 8, 9]
        assert total == 10
        assert has_more is False

    def test_sort_key_desc(self) -> None:
        items = [{"ts": "2026-01-01"}, {"ts": "2026-03-01"}, {"ts": "2026-02-01"}]
        page, _, _ = paginate_in_memory(items, limit=None, offset=0, order="desc", sort_key=lambda x: x["ts"])
        assert [x["ts"] for x in page] == ["2026-03-01", "2026-02-01", "2026-01-01"]

    def test_sort_key_asc(self) -> None:
        items = [{"ts": "2026-01-01"}, {"ts": "2026-03-01"}, {"ts": "2026-02-01"}]
        page, _, _ = paginate_in_memory(items, limit=None, offset=0, order="asc", sort_key=lambda x: x["ts"])
        assert [x["ts"] for x in page] == ["2026-01-01", "2026-02-01", "2026-03-01"]

    def test_no_sort_key_preserves_input_order(self) -> None:
        items = [3, 1, 4, 1, 5, 9, 2, 6]
        page, _, _ = paginate_in_memory(items, limit=None, offset=0)
        assert page == [3, 1, 4, 1, 5, 9, 2, 6]

    def test_does_not_mutate_input(self) -> None:
        items = [3, 1, 2]
        original = list(items)
        paginate_in_memory(items, limit=None, offset=0, order="asc", sort_key=lambda x: x)
        assert items == original
