# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""A mesh a campaign can send on."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class MulticastMesh:
    """One mesh the multicast sender reaches: its id (its radio's) and its technology."""

    id: str
    technology: str
