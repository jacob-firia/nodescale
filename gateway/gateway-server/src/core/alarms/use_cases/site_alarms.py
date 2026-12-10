# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The gateway's site alarms: alarms about the whole site rather than one device.

A context that holds the whole site in some state (a pack's automatic action on
every device, say) says which of its alarms should be up now, and this raises the
missing ones and returns the rest to normal. Each alarm lives under
``SITE_NODE_ID`` and the caller's feature set, so it flows through the
alarm registry like any other: its transitions reach the cloud as
``alarm_event`` lines, and it counts toward the site (``alarm_scope``).

Level-triggered: the caller states the whole set on every change, so a missed
call is repaired by the next one. A site alarm is the gateway's own, like the
offline alarm: it returns to normal and is archived in one step when its
condition ends, and nothing is written to a node.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from src.core.alarms.entities.alarm_events import AlarmEvent
from src.core.alarms.use_cases.alarm_domain import SITE_NODE_ID

if TYPE_CHECKING:
    from collections.abc import Mapping

    from src.core.alarms.use_cases.alarm_manager import AlarmRegistry

log = logging.getLogger(__name__)


class SiteAlarms:
    """Raise and return to normal the site alarms of one or more feature sets."""

    def __init__(self, alarm_registry: AlarmRegistry) -> None:
        self._registry = alarm_registry

    def hold(self, feature_set: str, alarms: Mapping[int, str]) -> None:
        """Make ``alarms`` (alarm id to label) the active site alarms of ``feature_set``.

        Raises each listed alarm that is not active, and returns to normal each
        active alarm of the feature set that is not listed. A listed alarm that
        is already active keeps its label.
        """
        manager = self._registry.get_or_create(SITE_NODE_ID)
        for alarm_id, message in alarms.items():
            if manager.is_alarm_active(SITE_NODE_ID, feature_set, alarm_id):
                continue
            manager.process_alarm_events(
                [
                    AlarmEvent(
                        node_id=SITE_NODE_ID,
                        alarm_id=alarm_id,
                        is_active=True,
                        causality="binary",
                        event_type="alarm_active",
                        feature_set=feature_set,
                        message=message,
                    )
                ]
            )
            log.warning("Site alarm raised: %s", message)
        ended = [
            alarm
            for (_node_id, alarm_set, alarm_id), alarm in manager.active_alarms.items()
            if alarm_set == feature_set and alarm_id not in alarms
        ]
        for alarm in ended:
            manager.auto_clear_alarm(SITE_NODE_ID, feature_set, alarm.alarm_id, reason="system:site_released")
            log.info("Site alarm returned to normal: %s", alarm.message)
