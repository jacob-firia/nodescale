# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Pagination primitives — both SQL (PageParams) and in-memory (paginate_in_memory)."""

from src.core.shared.pagination.in_memory import paginate_in_memory
from src.core.shared.pagination.page_params import (
    DEFAULT_PAGE_SIZE,
    MAX_PAGE_SIZE,
    PageParams,
    validate_page_params,
)

__all__ = [
    "DEFAULT_PAGE_SIZE",
    "MAX_PAGE_SIZE",
    "PageParams",
    "paginate_in_memory",
    "validate_page_params",
]
