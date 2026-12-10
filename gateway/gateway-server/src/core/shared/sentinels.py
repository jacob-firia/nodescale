# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Shared sentinel for sparse updates.

``UNSET`` distinguishes "the caller did not supply this field" from an
explicit ``None``. For a *nullable* column, ``None`` is a real value
("clear it"), so a sparse-update parameter that defaults to ``None``
cannot tell "leave unchanged" apart from "set to null" — the two
collapse. Default such a parameter to ``UNSET`` instead and apply it
only when ``value is not UNSET``; ``None`` then unambiguously clears.

This is the single-member-``Enum`` typed-sentinel pattern recommended by
PEP 484: ``UnsetType`` narrows cleanly, so ``x is not UNSET`` reduces
``float | None | UnsetType`` to ``float | None`` for the type checker —
which a bare ``object()`` sentinel cannot do.
"""

from __future__ import annotations

import enum
from typing import Final, Literal


class _Unset(enum.Enum):
    """Single-member enum backing the ``UNSET`` sentinel singleton."""

    UNSET = enum.auto()


UNSET: Final = _Unset.UNSET
"""Sentinel value: a sparse-update field the caller did not supply."""

UnsetType = Literal[_Unset.UNSET]
"""Type of :data:`UNSET` — use in unions, e.g. ``float | None | UnsetType``."""
