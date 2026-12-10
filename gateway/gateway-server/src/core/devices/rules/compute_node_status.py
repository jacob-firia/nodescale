# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Node status computation rule.

Determines the aggregate status of a node from alarm counts and
connectivity state. Pure function — no external dependencies.
"""

from __future__ import annotations

from src.core.devices import (
    Acknowledged,
    Alarm,
    NodeStatusVariant,
    Offline,
    Online,
    Pending,
)


def compute_node_status(
    *,
    is_online: bool,
    active_unacknowledged: int,
    active_acknowledged: int,
    rtn: int,  # noqa: ARG001 -- see the note by the return
    sensors_all_offline: bool,
    setup_incomplete: bool = False,
) -> NodeStatusVariant:
    """Compute the aggregate node status from alarm counts.

    Priority chain (highest to lowest):
        offline > sensors_all_offline > active_unack > active_ack
        > setup_incomplete > online

    Args:
        is_online: Whether the device is currently responding to mesh polls.
        active_unacknowledged: Count of active alarms not yet acknowledged.
        active_acknowledged: Count of active alarms that have been acknowledged.
        rtn: Count of alarms that returned to normal but await acknowledgment.
            Taken and not consulted -- see the note by the return. Kept in the
            signature so the callers keep supplying it and the restore is a
            change here rather than at six call sites.
        sensors_all_offline: Every sensor this device reports on has failed,
            whether or not any alarm bit was raised. A kind whose
            status rests on its sensors passes True; every other kind passes False.

            Required rather than defaulted on purpose. This codebase derives
            node status at six separate sites, and when one of them
            ignores a signal the others use, a device with every sensor dead
            reads as healthy. A default would
            let a seventh site be added, or an existing one missed, with no
            symptom until an operator reads a dead device as Normal.
            An explicit False from a kind whose status does not rest on its
            sensors is a claim, not a shrug.
        setup_incomplete: The node's commissioning checklist is not complete:
            it still lacks a chosen name, a setting its spec marks
            ``commission``, or its service state. Passed only by a product
            whose packs turn on the setup status option
            (``SETUP_STATUS_RUNG``); the caller asks the checklist, never
            decides it. Defaulted, unlike ``sensors_all_offline``, because the
            default is the off position of a product option: a product that
            never turns it on derives exactly the status it derived before.
            Below every alarm rung, so a node still being set up that raises
            an alarm reads as in alarm.

    Returns:
        The highest-priority NodeStatusVariant variant.
    """
    if not is_online:
        return Offline()
    # Above the alarm counts on purpose. The case this covers is a station
    # with zero alarms and no working sensors: if this sat below the counts it
    # would never be reached in the case it exists for.
    if sensors_all_offline:
        return Alarm()
    if active_unacknowledged > 0:
        return Alarm()
    if active_acknowledged > 0:
        return Acknowledged()
    if setup_incomplete:
        return Pending()
    # No rung for `rtn`, on purpose. An alarm that returned to normal is a
    # record of something that happened, not a condition an operator has to act
    # on, so a device whose only alarms have recovered reads as online here. The
    # record stays reachable on the device's own pages and under the
    # returned-to-normal filter.
    #
    # ReturnedToNormal stays in the NodeStatusVariant union deliberately: firmware
    # reports no alarm severity, and a firmware that does would want a
    # high-severity alarm that recovered without an acknowledgement to
    # annunciate again. That is this rung coming back plus the annunciation
    # rule reading severity -- not a status the type system has to be
    # re-taught. Do not delete the variant as unreachable.
    return Online()
