# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Raise and return to normal the alarms of a node's learned sets, each poll.

The alarm handler calls :func:`raise_learned_alarms` after its compiled
boards. The sets come from the bundle the node runs (its ``app`` set names
it); each set's alarm block, read by ``core.alarms.learned_alarms``, says
which properties hold the active and RTN bits and what each bit is called.
The events go to the node's alarm manager like any board's, with the device
id on them, since a learned bit's severity and ack property are per device.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from src.core.alarms.catalog import DEFAULT_ALARM_CATALOG
from src.core.alarms.entities.alarm_events import AlarmEvent
from src.core.alarms.learned_alarms import LEARNED_ALARMS, learned_alarm_events

if TYPE_CHECKING:
    from collections.abc import Callable, Collection, Mapping, Sequence

    from src.core.alarms.learned_alarms import LearnedSetLike
    from src.core.alarms.use_cases.alarm_manager import AlarmManager

    #: The learned sets of the bundle a node runs, from its ``app`` set.
    NodeSets = Callable[[Mapping[str, Any]], Sequence[LearnedSetLike]]

__all__ = ["raise_learned_alarms"]


def raise_learned_alarms(
    alarm_mgr: AlarmManager,
    node_id: str,
    device_id: str,
    node: Any,
    node_sets: NodeSets | None,
    boards_with_code: Collection[str],
) -> None:
    """Feed the node's learned alarm bits to *alarm_mgr*; a set named like a compiled board is skipped."""
    if node is None or node_sets is None:
        return
    app_state = node.get_feature_data("app")
    sets = node_sets(app_state) if app_state else ()
    compiled = {*DEFAULT_ALARM_CATALOG.feature_sets(), *boards_with_code}
    data = {s.feature_set.name: node.get_feature_data(s.feature_set.name) for s in sets}
    events = [
        AlarmEvent(
            node_id=node_id,
            device_id=device_id,
            alarm_id=e.alarm_id,
            is_active=e.is_active,
            causality="binary",
            event_type="alarm_active" if e.is_active else "alarm_rtn",
            feature_set=e.feature_set,
            message=e.message,
        )
        for e in learned_alarm_events(device_id, data, sets, compiled, LEARNED_ALARMS)
    ]
    if events:
        alarm_mgr.process_alarm_events(events)
