# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""In-memory pagination helper for ring-buffer-backed observability surfaces.

Consolidates the sort + slice + has_more pattern that appeared duplicated in
multiple per-logger ``get_entries`` implementations. Filtering happens in the
caller so domain-specific predicates stay close to the data; this helper only
sorts and paginates whatever the caller hands it.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, TypeVar

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence
    from typing import Any

T = TypeVar("T")


def paginate_in_memory(
    items: Sequence[T],
    *,
    limit: int | None,
    offset: int,
    order: str = "desc",
    sort_key: Callable[[T], Any] | None = None,
) -> tuple[list[T], int, bool]:
    """Sort (optionally) and paginate an in-memory sequence.

    Args:
        items: Pre-filtered items in any order.
        limit: Page size. ``None`` returns everything past ``offset`` and
            forces ``has_more=False``.
        offset: How many items to skip after sorting.
        order: ``"asc"`` or ``"desc"`` — only consulted if ``sort_key`` is set.
        sort_key: Function selecting the field to sort by. Without it, input
            order is preserved.

    Returns:
        ``(page, total, has_more)`` where ``total`` is the size of the input
        sequence and ``has_more`` is True iff entries past the returned page
        still exist.
    """
    sorted_items = list(items) if sort_key is None else sorted(items, key=sort_key, reverse=order == "desc")

    total = len(sorted_items)

    if limit is None:
        return sorted_items[offset:], total, False

    page = sorted_items[offset : offset + limit]
    has_more = (offset + limit) < total
    return page, total, has_more
