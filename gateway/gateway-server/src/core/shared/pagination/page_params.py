# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Pure pagination value objects.

Provides domain-level pagination primitives with no framework dependencies.
"""

from __future__ import annotations

from dataclasses import dataclass

MAX_PAGE_SIZE: int = 9999
DEFAULT_PAGE_SIZE: int = 25


@dataclass(frozen=True)
class PageParams:
    """Validated page-based pagination parameters.

    Immutable value object produced by ``validate_page_params`` or the
    ``page_params_dependency`` FastAPI Depends factory.
    """

    page: int
    page_size: int
    sort: str | None
    order: str  # "asc" | "desc"

    @property
    def offset(self) -> int:
        """Row offset for SQL OFFSET clause."""
        return (self.page - 1) * self.page_size

    @property
    def limit(self) -> int:
        """Row limit for SQL LIMIT clause (alias for page_size)."""
        return self.page_size


def validate_page_params(
    page: int = 1,
    page_size: int = DEFAULT_PAGE_SIZE,
    sort: str | None = None,
    order: str = "asc",
) -> PageParams:
    """Clamp raw pagination values and return an immutable ``PageParams``.

    - ``page`` is clamped to a minimum of 1.
    - ``page_size`` is clamped to [1, MAX_PAGE_SIZE].
    - ``sort`` and ``order`` are passed through as-is.
    """
    return PageParams(
        page=max(1, page),
        page_size=max(1, min(page_size, MAX_PAGE_SIZE)),
        sort=sort,
        order=order,
    )
