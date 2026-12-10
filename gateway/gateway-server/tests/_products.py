# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The packs a test composes when it names no product.

Tests build for the reference application. Tests that need its models or
mock-node templates without booting its app take its packs from here. Built
once per test process: building a registration constructs the pack's routers,
and the result is only read.
"""

from __future__ import annotations

import functools
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from src.composition.contract import PackRegistration


@functools.cache
def default_test_packs() -> tuple[PackRegistration, ...]:
    """The reference application's packs."""
    from src.composition.demo import packs

    return tuple(packs())
