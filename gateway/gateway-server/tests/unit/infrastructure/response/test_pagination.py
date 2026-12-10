# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for page-based pagination utilities."""

import pytest

from src.core.shared.pagination import DEFAULT_PAGE_SIZE, MAX_PAGE_SIZE, validate_page_params


@pytest.mark.unit
class TestPageParamsDefaults:
    """PageParams with default values."""

    def test_defaults(self) -> None:
        params = validate_page_params()
        assert params.page == 1
        assert params.page_size == DEFAULT_PAGE_SIZE
        assert params.sort is None
        assert params.order == "asc"

    def test_default_offset_is_zero(self) -> None:
        params = validate_page_params()
        assert params.offset == 0

    def test_default_limit_equals_page_size(self) -> None:
        params = validate_page_params()
        assert params.limit == DEFAULT_PAGE_SIZE


@pytest.mark.unit
class TestPageParamsCustomValues:
    """PageParams with custom page/page_size values."""

    def test_page_2_offset(self) -> None:
        params = validate_page_params(page=2, page_size=25)
        assert params.offset == 25

    def test_page_3_offset(self) -> None:
        params = validate_page_params(page=3, page_size=10)
        assert params.offset == 20

    def test_page_1_offset_is_zero(self) -> None:
        params = validate_page_params(page=1, page_size=50)
        assert params.offset == 0

    def test_limit_returns_page_size(self) -> None:
        params = validate_page_params(page=1, page_size=42)
        assert params.limit == 42


@pytest.mark.unit
class TestPageParamsClamping:
    """Clamping of out-of-range values."""

    def test_page_size_clamped_to_max(self) -> None:
        params = validate_page_params(page_size=MAX_PAGE_SIZE + 1)
        assert params.page_size == MAX_PAGE_SIZE

    def test_page_size_at_max_is_kept(self) -> None:
        params = validate_page_params(page_size=MAX_PAGE_SIZE)
        assert params.page_size == MAX_PAGE_SIZE

    def test_page_clamped_to_min_1(self) -> None:
        params = validate_page_params(page=0)
        assert params.page == 1

    def test_negative_page_clamped_to_1(self) -> None:
        params = validate_page_params(page=-5)
        assert params.page == 1

    def test_page_size_clamped_to_min_1(self) -> None:
        params = validate_page_params(page_size=0)
        assert params.page_size == 1

    def test_negative_page_size_clamped_to_1(self) -> None:
        params = validate_page_params(page_size=-3)
        assert params.page_size == 1


@pytest.mark.unit
class TestPageParamsSorting:
    """Sort field and order parameters."""

    def test_sort_field_passed_through(self) -> None:
        params = validate_page_params(sort="name")
        assert params.sort == "name"

    def test_sort_defaults_to_none(self) -> None:
        params = validate_page_params()
        assert params.sort is None

    def test_order_defaults_to_asc(self) -> None:
        params = validate_page_params()
        assert params.order == "asc"

    def test_order_desc(self) -> None:
        params = validate_page_params(order="desc")
        assert params.order == "desc"

    def test_order_asc(self) -> None:
        params = validate_page_params(order="asc")
        assert params.order == "asc"


@pytest.mark.unit
class TestPageParamsFrozen:
    """PageParams is immutable."""

    def test_cannot_set_page(self) -> None:
        params = validate_page_params()
        with pytest.raises(AttributeError):
            params.page = 5  # type: ignore[misc]

    def test_cannot_set_page_size(self) -> None:
        params = validate_page_params()
        with pytest.raises(AttributeError):
            params.page_size = 10  # type: ignore[misc]


@pytest.mark.unit
class TestConstants:
    """Pagination constants."""

    def test_max_page_size(self) -> None:
        assert MAX_PAGE_SIZE == 9999

    def test_default_page_size(self) -> None:
        assert DEFAULT_PAGE_SIZE == 25
