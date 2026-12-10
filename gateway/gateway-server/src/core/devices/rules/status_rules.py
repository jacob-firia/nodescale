# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Node status computation from alarm counts.

Pure function — no external dependencies. Used by chain handlers and
query use cases to derive a status string from alarm count dictionaries.
"""

from __future__ import annotations

from typing import Any


def compute_node_status(
    alarm_counts: dict[str, Any],
    *,
    sensors_all_offline: bool = False,
    setup_incomplete: bool = False,
) -> str:
    """Compute a status string from alarm counts.

    Priority chain (highest to lowest):
        sensors_all_offline > active_unacknowledged > active_acknowledged
        > setup_incomplete > normal

    Args:
        alarm_counts: Dict with keys ``active_unacknowledged``,
            ``active_acknowledged``, ``rtn``. Missing keys are treated as 0.
        sensors_all_offline: Every sensor this device reports on has failed,
            whether or not any alarm bit was raised. Sits above the
            counts because the case it exists for is precisely a station with
            no alarms and no working sensors — below them it would never be
            reached. Defaults False, so every other kind is
            byte-identical to before.
        setup_incomplete: The node's commissioning checklist is not complete.
            Only a product that turns on the setup status option passes it;
            the same rung as the typed rule's, in the same place.

    Returns:
        One of ``"alarm"``, ``"acknowledged"``, ``"pending"`` or ``"normal"``.
    """
    if sensors_all_offline:
        return "alarm"
    if alarm_counts.get("active_unacknowledged", 0) > 0:
        return "alarm"
    # `rtn` is not a rung. A recovered alarm is a record, not a state to report
    # on a roster; see the sibling rule in compute_node_status.py, which
    # carries the full reasoning and the note about restoring it when firmware
    # reports severity. The two rules disagreed about where this sat relative to
    # `acknowledged` for as long as both existed.
    if alarm_counts.get("active_acknowledged", 0) > 0:
        return "acknowledged"
    if setup_incomplete:
        return "pending"
    return "normal"
