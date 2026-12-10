# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Paginated list response schema.

Provides the PaginatedList response model for offset/page-based pagination
used by data table endpoints.
"""

from typing import Generic, Optional, TypeVar

from pydantic import Field

from src.core.shared.schemas.camel_model import CamelModel

T = TypeVar("T")


class PaginatedList(CamelModel, Generic[T]):
    """Page-based paginated list response.

    A flat, self-contained pagination model where all metadata lives at the
    top level alongside the items list. Designed for offset/page-based
    pagination used by data tables.

    Use the ``from_offset`` or ``from_page`` classmethods to construct
    instances with computed fields.

    Example (serialized JSON)::

        {
            "items": [...],
            "totalCount": 150,
            "hasMore": true,
            "page": 2,
            "pageSize": 25,
            "filterCounts": {"status": {"online": 80, "offline": 70}}
        }
    """

    items: list[T]
    total_count: int = Field(..., ge=0, description="Total number of items across all pages")
    has_more: bool = Field(..., description="True if more pages exist after the current page")
    page: int = Field(..., ge=1, description="Current page number (1-indexed)")
    page_size: int = Field(..., ge=1, description="Number of items per page")
    filter_counts: Optional[dict[str, dict[str, int]]] = Field(
        default=None,
        description="Optional faceted counts keyed by filter field, then by value",
    )

    @classmethod
    def from_offset(
        cls,
        *,
        items: list[T],
        total_count: int,
        offset: int,
        limit: int,
        filter_counts: Optional[dict[str, dict[str, int]]] = None,
    ) -> "PaginatedList[T]":
        """Construct from offset/limit parameters.

        Computes ``page`` and ``has_more`` from the raw offset and limit.

        Args:
            items: The items for the current page.
            total_count: Total number of matching items across all pages.
            offset: Zero-based offset used in the query.
            limit: Maximum items per page (page_size).
            filter_counts: Optional faceted filter counts.
        """
        if limit <= 0:
            raise ValueError("limit must be positive")
        page = (offset // limit) + 1
        has_more = (offset + limit) < total_count
        return cls(
            items=items,
            total_count=total_count,
            has_more=has_more,
            page=page,
            page_size=limit,
            filter_counts=filter_counts,
        )

    @classmethod
    def from_page(
        cls,
        *,
        items: list[T],
        total_count: int,
        page: int,
        page_size: int,
        filter_counts: Optional[dict[str, dict[str, int]]] = None,
    ) -> "PaginatedList[T]":
        """Construct from page/page_size parameters.

        Computes ``has_more`` from the page number, page size, and total count.

        Args:
            items: The items for the current page.
            total_count: Total number of matching items across all pages.
            page: Current page number (1-indexed).
            page_size: Number of items per page.
            filter_counts: Optional faceted filter counts.
        """
        has_more = (page * page_size) < total_count
        return cls(
            items=items,
            total_count=total_count,
            has_more=has_more,
            page=page,
            page_size=page_size,
            filter_counts=filter_counts,
        )
