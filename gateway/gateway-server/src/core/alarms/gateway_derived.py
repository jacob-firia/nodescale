# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The alarms the gateway raises itself, with no alarm bit on the node.

A gateway-derived alarm is the gateway's alone: acknowledging it writes
nothing to the node (``commands/_helpers.py``), and the node's alarm masks
never clear it (``AlarmManager`` reconciliation), so it stays until the
handler that raised it returns it to normal.

The core derives every alarm of the ``app`` set. A pack names single alarms
it derives inside a set whose other bits are the firmware's, by feature set
and alarm id (``PackRegistration.gateway_derived_alarms``), which
``create_app`` registers here.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Iterable

__all__ = [
    "GATEWAY_DERIVED_ALARM_SETS",
    "gateway_derived_alarms",
    "is_gateway_derived_alarm",
    "register_gateway_derived_alarms",
    "reset_gateway_derived_alarms",
]

GATEWAY_DERIVED_ALARM_SETS: frozenset[str] = frozenset({"app"})
"""Feature sets whose every alarm the gateway derives: ``app`` carries no alarm bits and no ack."""

_registered: frozenset[tuple[str, int]] = frozenset()


def register_gateway_derived_alarms(alarms: Iterable[tuple[str, int]]) -> None:
    """Set the single alarms the composed packs derive, replacing any registered before.

    Raises ``ValueError`` on an alarm id outside the 64 slots an alarm mask has.
    """
    global _registered
    pairs = frozenset((str(feature_set), int(alarm_id)) for feature_set, alarm_id in alarms)
    for feature_set, alarm_id in sorted(pairs):
        if not 0 <= alarm_id <= 63:
            raise ValueError(f"gateway-derived alarm {feature_set}/{alarm_id}: an alarm id is 0 to 63")
    _registered = pairs


def reset_gateway_derived_alarms() -> None:
    """Return to the core's derived sets alone, as a fresh process has."""
    global _registered
    _registered = frozenset()


def gateway_derived_alarms() -> frozenset[tuple[str, int]]:
    """The single alarms the composed packs derive, by feature set and alarm id."""
    return _registered


def is_gateway_derived_alarm(feature_set: str, alarm_id: int) -> bool:
    """Whether the gateway raises this alarm itself, with no bit on the node to ack or clear it."""
    return feature_set in GATEWAY_DERIVED_ALARM_SETS or (feature_set, alarm_id) in _registered
