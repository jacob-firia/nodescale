# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The FastAPI dependency that reads page-based pagination from the query string.

The value object it builds, ``PageParams``, lives in ``src.core.shared.pagination``.
"""

from __future__ import annotations

from typing import Optional

from fastapi import Query

from src.core.shared.pagination import (
    DEFAULT_PAGE_SIZE,
    MAX_PAGE_SIZE,
    PageParams,
    validate_page_params,
)


async def page_params_dependency(
    page: int = Query(default=1, ge=1, description="Page number (1-indexed)"),
    page_size: int = Query(
        default=DEFAULT_PAGE_SIZE,
        ge=1,
        le=MAX_PAGE_SIZE,
        alias="pageSize",
        description="Items per page",
    ),
    sort: Optional[str] = Query(default=None, description="Field to sort by"),
    order: str = Query(
        default="asc",
        pattern="^(asc|desc)$",
        description="Sort direction",
    ),
) -> PageParams:
    """FastAPI Depends() factory for page-based pagination.

    Usage::

        @router.get("/items")
        async def list_items(pagination: PageParams = Depends(page_params_dependency)):
            offset = pagination.offset
            limit = pagination.limit
            ...

    Query parameters are validated by FastAPI (ge/le/pattern) and then
    clamped by ``validate_page_params`` for defence-in-depth.
    """
    return validate_page_params(
        page=page,
        page_size=page_size,
        sort=sort,
        order=order,
    )
