# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Alarm domain entities: the alarms context's own value objects.

Importers use ``from src.core.alarms.entities import X`` for the canonical
names.
"""

from .alarm_events import AlarmEvent as AlarmEvent
from .alarm_state import AlarmState as AlarmState

__all__ = [
    "AlarmEvent",
    "AlarmState",
]
