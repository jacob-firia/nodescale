# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Pure value type representing one feature set's accumulated data."""

from __future__ import annotations

from typing import Any


class FeatureSet:
    """Accumulated state for a single feature set on a single device.

    Pure dictionary wrapper. No I/O. The mesh transport layer holds many of
    these per node, keyed by feature set name (`node`, `pwr`, `envsns`, …).
    """

    __slots__ = ("data", "name")

    def __init__(self, name: str, initial_data: dict[str, Any] | None = None) -> None:
        self.name = name
        self.data: dict[str, Any] = initial_data or {}

    def update(self, new_data: dict[str, Any]) -> None:
        """Merge `new_data` into the current dict (last write wins).

        Sparse-delta wire forms are resolved upstream at the codec boundary;
        this method receives only canonical Python types.
        """
        self.data.update(new_data)

    def get_data(self) -> dict[str, Any]:
        """Return a shallow copy of the current data."""
        return self.data.copy()

    def __str__(self) -> str:
        return f"{self.name}: {self.data}"
