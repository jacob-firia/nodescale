# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The error a composition with clashing packs raises, in a module that imports nothing.

Kept apart from ``src.composition.conflicts`` so the mock fleet, which may not
import the pack contract's web and alarm types, can raise it too.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Iterable


class PackConflictError(ValueError):
    """Two or more composed packs claim the same thing; ``clashes`` names each one."""

    def __init__(self, clashes: Iterable[str]) -> None:
        self.clashes = tuple(clashes)
        super().__init__("the composed packs conflict:\n" + "\n".join(f"  - {c}" for c in self.clashes))
