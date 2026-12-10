# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The alarm types that classify as critical: the core's own, and the ones packs register.

An alarm with no threshold magnitude takes its severity from its type: a
hardware or safety fault is ``critical``, any other active alarm a
``warning``. The core names the faults of its own vocabulary here. A pack
names the faults its own boards and site alarms raise
(``PackRegistration.critical_alarm_types``), which ``create_app`` registers,
so the core never lists a type that only one pack's devices raise.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Iterable

__all__ = [
    "CRITICAL_ALARM_TYPES",
    "critical_alarm_types",
    "is_critical_alarm_type",
    "register_critical_alarm_types",
    "reset_critical_alarm_types",
]

CRITICAL_ALARM_TYPES: frozenset[str] = frozenset({"safety_switch", "sensor_failure", "bus_fault"})
"""The core's hardware and safety faults: a tripped safety switch, a failed
sensor and a failed power bus (the core battery board's dead-pack alarm)."""

_registered: frozenset[str] = frozenset()


def register_critical_alarm_types(types: Iterable[str]) -> None:
    """Add the types the composed packs register to the core's, replacing any added before."""
    global _registered
    _registered = frozenset(types)


def reset_critical_alarm_types() -> None:
    """Return to the core's types alone, as a fresh process has."""
    global _registered
    _registered = frozenset()


def critical_alarm_types() -> frozenset[str]:
    """Every type that classifies as critical: the core's and the registered ones."""
    return CRITICAL_ALARM_TYPES | _registered


def is_critical_alarm_type(alarm_type: str) -> bool:
    """Whether an alarm of this type is a hardware or safety fault."""
    return alarm_type in CRITICAL_ALARM_TYPES or alarm_type in _registered
