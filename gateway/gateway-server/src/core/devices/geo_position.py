# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0
"""Geographic position value object.

Immutable coordinate pair for node installation sites.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class GeoPosition:
    """Geographic coordinates for a node installation site."""

    lat: float
    lng: float
