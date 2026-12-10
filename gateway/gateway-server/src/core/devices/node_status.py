# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0
"""Node status discriminated union.

Frozen dataclasses representing each possible device state, combined into
a ``NodeStatusVariant`` union type with exhaustive ``status_label`` dispatch.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, Union, assert_never


@dataclass(frozen=True)
class Pending:
    """Device discovered but not yet reporting data."""

    type: Literal["Pending"] = "Pending"


@dataclass(frozen=True)
class Online:
    """Device actively reporting sensor data."""

    type: Literal["Online"] = "Online"


@dataclass(frozen=True)
class Offline:
    """Device has stopped responding to mesh polls."""

    type: Literal["Offline"] = "Offline"


@dataclass(frozen=True)
class Alarm:
    """Device has one or more active, unacknowledged alarms."""

    type: Literal["Alarm"] = "Alarm"


@dataclass(frozen=True)
class Acknowledged:
    """All active alarms have been acknowledged by an operator."""

    type: Literal["Acknowledged"] = "Acknowledged"


@dataclass(frozen=True)
class ReturnedToNormal:
    """Alarms have cleared but await operator acknowledgment."""

    type: Literal["RTN"] = "RTN"


NodeStatusVariant = Union[Pending, Online, Offline, Alarm, Acknowledged, ReturnedToNormal]


def status_label(status: NodeStatusVariant) -> str:
    """Human-readable label for a NodeStatusVariant variant.

    Uses match/case with assert_never for exhaustiveness checking.

    Args:
        status: A NodeStatusVariant variant.

    Returns:
        Display label string.
    """
    match status.type:
        case "Pending":
            return "Pending"
        case "Online":
            return "Online"
        case "Offline":
            return "Offline"
        case "Alarm":
            return "Alarm"
        case "Acknowledged":
            return "Acknowledged"
        case "RTN":
            return "RTN"
        case _ as unreachable:
            assert_never(unreachable)
