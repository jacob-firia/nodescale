# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Standardized API response models.

Provides consistent response envelope structure for all API endpoints:
- ResponseMeta: Request metadata (request_id, timestamp, api_version)
- ApiResponse[T]: Generic response wrapper
- PaginatedData[T]: Paginated list with cursor-based pagination
- PaginatedList[T]: Page-based paginated list for data tables (re-exported from application layer)
"""

from datetime import UTC, datetime
from typing import Any, Generic, Optional, TypeVar

from pydantic import Field

from src.core.shared.schemas.camel_model import CamelModel
from src.core.shared.schemas.pagination import PaginatedList as PaginatedList  # re-export

T = TypeVar("T")


class ResponseMeta(CamelModel):
    """Metadata included in all API responses."""

    request_id: str = Field(..., description="Unique request identifier for tracing")
    timestamp: datetime = Field(
        default_factory=lambda: datetime.now(UTC),
        description="Response timestamp in UTC",
    )
    api_version: str = Field(default="v1", description="API version")


class ApiResponse(CamelModel, Generic[T]):
    """Standard API response envelope.

    All API responses are wrapped in this envelope to provide
    consistent metadata and structure.

    Example:
        {
            "meta": {
                "request_id": "abc-123",
                "timestamp": "2024-01-15T10:30:00Z",
                "api_version": "v1"
            },
            "data": { ... }
        }
    """

    meta: ResponseMeta
    data: T


class PaginationInfo(CamelModel):
    """Cursor-based pagination metadata."""

    cursor: Optional[str] = Field(None, description="Cursor for next page, null if no more pages")
    has_more: bool = Field(..., description="True if more items exist beyond this page")
    total_count: Optional[int] = Field(None, description="Total count of items (if available)")


class PaginatedData(CamelModel, Generic[T]):
    """Paginated list response with cursor-based pagination.

    Example:
        {
            "items": [...],
            "pagination": {
                "cursor": "eyJsYXN0X2lkIjogIjEyMyIsIC4uLn0=",
                "has_more": true,
                "total_count": 150
            }
        }
    """

    items: list[T]
    pagination: PaginationInfo


def envelope(data: T) -> ApiResponse[T]:
    """Wrap data in standard API response envelope.

    Args:
        data: Response payload to wrap

    Returns:
        ApiResponse with meta and data fields

    Example:
        return envelope(NodeDetail(...))
    """
    from src.infrastructure.server.request_context import get_request_id

    return ApiResponse(
        meta=ResponseMeta(request_id=get_request_id()),
        data=data,
    )


_EMPTY_ITEMS = b'"items":[]'


def paginated_envelope_json(items_json: list[bytes], *, total_count: int, page: int, page_size: int) -> bytes:
    """The JSON of ``envelope(PaginatedList.from_page(...))``, with items already encoded.

    For a list whose items are kept as JSON, so a page costs a join instead of
    an encode per item. The envelope and pagination fields are serialized by
    the same models with an empty item list, and the items are spliced into
    it, so they cannot drift from what ``envelope`` produces. ``"items":[]``
    occurs exactly once in that shell: any other occurrence would have to sit
    inside a JSON string (the request id), where its quotes are escaped.
    """
    from src.infrastructure.server.request_context import get_request_id

    shell: ApiResponse[PaginatedList[Any]] = ApiResponse(
        meta=ResponseMeta(request_id=get_request_id()),
        data=PaginatedList.from_page(items=[], total_count=total_count, page=page, page_size=page_size),
    )
    encoded = shell.__pydantic_serializer__.to_json(shell)
    return encoded.replace(_EMPTY_ITEMS, b'"items":[' + b",".join(items_json) + b"]", 1)
