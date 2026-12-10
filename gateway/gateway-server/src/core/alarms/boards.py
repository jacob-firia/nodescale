# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""How the alarm engine reads a board whose alarms a slot scan cannot.

Most boards need only their catalog entry: each poll the engine scans the
entry's ``count`` alarm slots in the board's ``alarms_active`` and
``alarms_rtn`` masks, and labels each alarm from the entry's messages. A board
whose alarms carry more than that gives its entry an :class:`AlarmBoard`
(``AlarmCatalogEntry.board``), and the engine asks the board instead: for its
events, for the live readings its threshold alarms are measured against, for
whether its masks are the whole truth about its alarms, for the message of an
alarm first seen already recovered, and for whether every sensor it watches
has gone silent.

The engine reads the boards in a fixed order each poll, and publishes every
alarm transition in that order:

1. the live readings of every threshold board, so the peaks of alarms already
   active move before new events arrive;
2. the events of each board with an ``AlarmBoard``, in catalog order;
3. the slot scan of each board with none, in catalog order;
4. the alarms of the node's learned sets;
5. the events of each board whose ``after_learned`` is set, in catalog order;
6. node, the core's own board;
7. reconciliation of the boards whose masks are the whole truth, then node's.

A product without the pack that registers a board reads none of its alarms.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from src.core.alarms.catalog import DEFAULT_ALARM_CATALOG
from src.core.alarms.entities.alarm_events import AlarmEvent
from src.core.shared.clock import now

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

    from src.core.alarms.use_cases.alarm_manager import AlarmManager

    FeatureData = Callable[[str], Mapping[str, Any] | None]

__all__ = [
    "AlarmBoard",
    "board_for",
    "follow_board_readings",
    "raise_board_alarms",
    "raise_catalog_alarms",
    "reconcile_boards",
    "rtn_not_active",
    "sensors_all_offline",
    "threshold_readings",
    "uses_threshold_rules",
]


class AlarmBoard:
    """One board's alarm codec; each default is what the engine does for a board without one.

    Attributes:
        after_learned: read this board after the node's learned sets rather
            than before the slot scans.
        reconciles: the board's masks are the whole truth about its alarms, so
            an alarm on neither mask is stale and is archived.
        threshold_rules: the board's alarm ids are the rules of the node's
            alarm thresholds: its alarms take their thresholds and sensor
            names from the pack's threshold source
            (``src.core.alarms.threshold_source``), and their peaks follow
            :meth:`readings`.
    """

    after_learned: bool = False
    reconciles: bool = False
    threshold_rules: bool = False

    def parse(self, data: Mapping[str, Any], *, node_id: str, device_id: str) -> list[AlarmEvent]:  # noqa: ARG002
        """The board's alarm events from its feature-set data, in the order they are published."""
        return []

    def readings(self, data: Mapping[str, Any]) -> list[Any] | None:  # noqa: ARG002
        """The live channel values the board's threshold alarms are measured against, or None."""
        return None

    def recovered_message(self, alarm_id: int) -> str | None:  # noqa: ARG002
        """The message of an alarm first seen already returned to normal, when its event carried none."""
        return None

    def sensors_offline(self, data: Mapping[str, Any]) -> bool:  # noqa: ARG002
        """Whether every sensor the board reports on has failed."""
        return False


def rtn_not_active(active: int, data: Mapping[str, Any]) -> int:
    """The RTN mask with every still-active bit removed: active trumps RTN.

    Some firmware sets a board's RTN bit when an alarm clears and drops it
    only on an acknowledgement, so an unacknowledged alarm that raises again
    reports both bits. Emitting both would flip the gateway's alarm to RTN and
    back every poll: a "retrip" each cycle, with the occurrence count climbing.
    """
    return int(data.get("alarms_rtn", 0)) & ~active


def _boards() -> list[tuple[str, AlarmBoard]]:
    found: list[tuple[str, AlarmBoard]] = []
    for feature_set in DEFAULT_ALARM_CATALOG.feature_sets():
        entry = DEFAULT_ALARM_CATALOG.entry_for(feature_set)
        if entry is not None and entry.board is not None:
            found.append((feature_set, entry.board))
    return found


def board_for(feature_set: str | None) -> AlarmBoard | None:
    """The codec registered for a board, or None."""
    entry = DEFAULT_ALARM_CATALOG.entry_for(feature_set) if feature_set is not None else None
    return entry.board if entry is not None else None


def uses_threshold_rules(feature_set: str | None) -> bool:
    """Whether a board's alarm ids are the rules of the node's alarm thresholds."""
    board = board_for(feature_set)
    return board is not None and board.threshold_rules


def threshold_readings(feature_data: FeatureData) -> list[Any] | None:
    """The live readings of the node's threshold board, or None."""
    for feature_set, board in _boards():
        if board.threshold_rules:
            data = feature_data(feature_set)
            return board.readings(data) if data else None
    return None


def sensors_all_offline(feature_data: FeatureData | None) -> bool:
    """Whether a board on the node reports every sensor it watches as failed."""
    if feature_data is None:
        return False
    for feature_set, board in _boards():
        data = feature_data(feature_set)
        if data is not None and board.sensors_offline(data):
            return True
    return False


def follow_board_readings(alarm_mgr: AlarmManager, node: Any, node_id: str) -> None:
    """Move the peaks of the active threshold alarms to the node's live readings."""
    if node is None:
        return
    for feature_set, board in _boards():
        if not board.threshold_rules:
            continue
        data = node.get_feature_data(feature_set)
        values = board.readings(data) if data else None
        if values:
            alarm_mgr.update_active_alarm_peaks(node_id, values, now())


def raise_board_alarms(
    alarm_mgr: AlarmManager, node: Any, node_id: str, device_id: str, *, after_learned: bool
) -> None:
    """Hand the alarm manager the events of every codec board read at this point of the poll."""
    if node is None:
        return
    for feature_set, board in _boards():
        if board.after_learned != after_learned:
            continue
        data = node.get_feature_data(feature_set)
        if not data:
            continue
        events = board.parse(data, node_id=node_id, device_id=device_id)
        if events:
            alarm_mgr.process_alarm_events(events)


def raise_catalog_alarms(alarm_mgr: AlarmManager, node: Any, node_id: str) -> None:
    """Scan the alarm slots of every catalog board without a codec.

    A full scan of the entry's ``count`` slots: causality "binary" for a slot
    that classifies as sensor_offline and "threshold" otherwise, the label
    from its messages. These boards are never reconciled away; their RTN
    re-derives from this per-poll bit scan.
    """
    if node is None:
        return
    for feature_set in DEFAULT_ALARM_CATALOG.feature_sets():
        entry = DEFAULT_ALARM_CATALOG.entry_for(feature_set)
        if entry is None or entry.board is not None or entry.count is None:
            continue
        accumulated = node.get_feature_data(feature_set)
        if not accumulated:
            continue
        board_active = int(accumulated.get("alarms_active", 0))
        board_rtn = int(accumulated.get("alarms_rtn", 0))
        events: list[AlarmEvent] = []
        for alarm_id in range(entry.count):
            bit_mask = 1 << alarm_id
            causality = "binary" if entry.type_map.get(alarm_id) == "sensor_offline" else "threshold"
            label = entry.messages.get(alarm_id)
            message = label if label is not None else f"{entry.label or feature_set} alarm {alarm_id}"
            if board_active & bit_mask:
                events.append(
                    AlarmEvent(
                        node_id=node_id,
                        alarm_id=alarm_id,
                        is_active=True,
                        causality=causality,
                        event_type="alarm_active",
                        feature_set=feature_set,
                        message=message,
                    )
                )
            if board_rtn & bit_mask:
                events.append(
                    AlarmEvent(
                        node_id=node_id,
                        alarm_id=alarm_id,
                        is_active=False,
                        causality=causality,
                        event_type="alarm_rtn",
                        feature_set=feature_set,
                        message=message,
                    )
                )
        if events:
            alarm_mgr.process_alarm_events(events)


def reconcile_boards(alarm_mgr: AlarmManager, node: Any, node_id: str) -> None:
    """Archive the alarms the reconciling boards no longer report on either mask.

    Runs when the node carries any reconciling board; a reconciling board the
    node lacks then reports no alarm, so its alarms are archived too.
    """
    if node is None:
        return
    reconciled = [(fs, node.get_feature_data(fs)) for fs, board in _boards() if board.reconciles]
    if not any(data for _, data in reconciled):
        return
    reported = {
        fs: (int(data.get("alarms_active", 0)) | int(data.get("alarms_rtn", 0))) if data else 0
        for fs, data in reconciled
    }
    alarm_mgr.reconcile_with_firmware(node_id, reported)
