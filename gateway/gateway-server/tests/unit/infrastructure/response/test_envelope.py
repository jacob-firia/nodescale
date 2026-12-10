# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for PaginatedList response model."""

import json

import pytest

from src.core.shared.schemas.camel_model import CamelModel
from src.infrastructure.response.envelope import PaginatedList


class ItemSchema(CamelModel):
    """Test item for generic parameterization."""

    item_id: int
    item_name: str


class TestPaginatedListConstruction:
    """Test basic PaginatedList construction."""

    @pytest.mark.unit
    def test_basic_construction(self) -> None:
        result = PaginatedList[ItemSchema](
            items=[ItemSchema(item_id=1, item_name="A")],
            total_count=10,
            has_more=True,
            page=1,
            page_size=5,
        )
        assert len(result.items) == 1
        assert result.total_count == 10
        assert result.has_more is True
        assert result.page == 1
        assert result.page_size == 5
        assert result.filter_counts is None

    @pytest.mark.unit
    def test_with_filter_counts(self) -> None:
        counts = {"status": {"online": 3, "offline": 7}}
        result = PaginatedList[ItemSchema](
            items=[],
            total_count=10,
            has_more=False,
            page=1,
            page_size=25,
            filter_counts=counts,
        )
        assert result.filter_counts == counts

    @pytest.mark.unit
    def test_empty_items(self) -> None:
        result = PaginatedList[ItemSchema](
            items=[],
            total_count=0,
            has_more=False,
            page=1,
            page_size=25,
        )
        assert result.items == []
        assert result.total_count == 0


class TestPaginatedListSerialization:
    """Test camelCase JSON serialization via CamelModel."""

    @pytest.mark.unit
    def test_camel_case_keys(self) -> None:
        result = PaginatedList[ItemSchema](
            items=[ItemSchema(item_id=1, item_name="A")],
            total_count=10,
            has_more=True,
            page=1,
            page_size=5,
        )
        data = result.model_dump(by_alias=True)
        assert "totalCount" in data
        assert "hasMore" in data
        assert "pageSize" in data
        assert "filterCounts" in data
        # snake_case keys must NOT appear
        assert "total_count" not in data
        assert "has_more" not in data
        assert "page_size" not in data
        assert "filter_counts" not in data

    @pytest.mark.unit
    def test_nested_items_camel_case(self) -> None:
        result = PaginatedList[ItemSchema](
            items=[ItemSchema(item_id=1, item_name="Hello")],
            total_count=1,
            has_more=False,
            page=1,
            page_size=25,
        )
        data = result.model_dump(by_alias=True)
        item = data["items"][0]
        assert "itemId" in item
        assert "itemName" in item
        assert "item_id" not in item
        assert "item_name" not in item

    @pytest.mark.unit
    def test_filter_counts_serialized(self) -> None:
        counts = {"status": {"online": 3, "offline": 7}}
        result = PaginatedList[ItemSchema](
            items=[],
            total_count=10,
            has_more=False,
            page=1,
            page_size=25,
            filter_counts=counts,
        )
        data = result.model_dump(by_alias=True)
        assert data["filterCounts"] == counts


class TestFromOffset:
    """Test from_offset classmethod computes page from offset/limit."""

    @pytest.mark.unit
    def test_offset_zero(self) -> None:
        result = PaginatedList[ItemSchema].from_offset(
            items=[ItemSchema(item_id=1, item_name="A")],
            total_count=50,
            offset=0,
            limit=10,
        )
        assert result.page == 1
        assert result.page_size == 10
        assert result.has_more is True

    @pytest.mark.unit
    def test_offset_mid_page(self) -> None:
        result = PaginatedList[ItemSchema].from_offset(
            items=[ItemSchema(item_id=i, item_name=f"N{i}") for i in range(10)],
            total_count=50,
            offset=20,
            limit=10,
        )
        assert result.page == 3  # offset 20 / limit 10 = page 3
        assert result.has_more is True

    @pytest.mark.unit
    def test_offset_last_page(self) -> None:
        result = PaginatedList[ItemSchema].from_offset(
            items=[ItemSchema(item_id=1, item_name="Last")],
            total_count=21,
            offset=20,
            limit=10,
        )
        assert result.page == 3
        assert result.has_more is False

    @pytest.mark.unit
    def test_offset_with_filter_counts(self) -> None:
        counts = {"type": {"sensor": 5}}
        result = PaginatedList[ItemSchema].from_offset(
            items=[],
            total_count=5,
            offset=0,
            limit=25,
            filter_counts=counts,
        )
        assert result.filter_counts == counts


class TestFromPage:
    """Test from_page classmethod computes has_more from page/page_size/total_count."""

    @pytest.mark.unit
    def test_first_page_has_more(self) -> None:
        result = PaginatedList[ItemSchema].from_page(
            items=[ItemSchema(item_id=i, item_name=f"N{i}") for i in range(10)],
            total_count=50,
            page=1,
            page_size=10,
        )
        assert result.has_more is True
        assert result.page == 1
        assert result.page_size == 10

    @pytest.mark.unit
    def test_last_page_no_more(self) -> None:
        result = PaginatedList[ItemSchema].from_page(
            items=[ItemSchema(item_id=1, item_name="Last")],
            total_count=11,
            page=2,
            page_size=10,
        )
        assert result.has_more is False

    @pytest.mark.unit
    def test_exact_boundary(self) -> None:
        """When total_count == page * page_size, has_more should be False."""
        result = PaginatedList[ItemSchema].from_page(
            items=[ItemSchema(item_id=i, item_name=f"N{i}") for i in range(10)],
            total_count=20,
            page=2,
            page_size=10,
        )
        assert result.has_more is False

    @pytest.mark.unit
    def test_with_filter_counts(self) -> None:
        counts = {"severity": {"high": 2, "low": 8}}
        result = PaginatedList[ItemSchema].from_page(
            items=[],
            total_count=10,
            page=1,
            page_size=25,
            filter_counts=counts,
        )
        assert result.filter_counts == counts


class TestPaginatedEnvelopeJson:
    """A page joined from items already encoded is the envelope ``envelope()`` makes."""

    @staticmethod
    def _items(n: int) -> list[ItemSchema]:
        return [ItemSchema(item_id=i, item_name=f"item {i}") for i in range(n)]

    @pytest.mark.unit
    @pytest.mark.parametrize(
        ("n", "total", "page", "page_size"), [(3, 3, 1, 5), (2, 7, 2, 2), (0, 4, 9, 2), (0, 0, 1, 50)]
    )
    def test_parses_equal_to_the_envelope(self, n: int, total: int, page: int, page_size: int) -> None:
        from src.infrastructure.response.envelope import envelope, paginated_envelope_json

        items = self._items(n)
        joined = json.loads(
            paginated_envelope_json(
                [i.model_dump_json().encode() for i in items], total_count=total, page=page, page_size=page_size
            )
        )
        expected = envelope(
            PaginatedList.from_page(items=items, total_count=total, page=page, page_size=page_size)
        ).model_dump(mode="json")

        assert joined["meta"]["timestamp"].endswith("Z")
        joined["meta"], expected["meta"] = {}, {}
        assert joined == expected

    @pytest.mark.unit
    def test_a_request_id_cannot_inject_items(self) -> None:
        from src.infrastructure.response.envelope import paginated_envelope_json
        from src.infrastructure.server.request_context import request_id_var

        token = request_id_var.set('"items":[]')
        try:
            body = paginated_envelope_json([b'{"itemId":1}'], total_count=1, page=1, page_size=5)
        finally:
            request_id_var.reset(token)
        parsed = json.loads(body)
        assert parsed["meta"]["requestId"] == '"items":[]'
        assert parsed["data"]["items"] == [{"itemId": 1}]
