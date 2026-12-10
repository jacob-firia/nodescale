# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Derive `(active_alarm_count, node_status)` for one node.

Single source of truth for the alarm-count + status derivation that several
call sites need: the stateless device-VM query, the per-poll view-model
cache handler, and the desired-property write recompute handler. Without
this helper, each site open-codes the same six-line registry walk plus the
`compute_node_status → NodeStatusEnum` conversion — a setup that
already produced one mirror bug (the cache path never derived these fields
at all, leaving every device permanently NORMAL / 0 alarms in the UI).

The count it returns is the *live* alarm count, not the size of the
registry: an alarm that has returned to normal stays in the registry so it
can still be acknowledged and read back, and counting those kept a recovered
device reading as alarmed. `annunciation` in the alarm domain owns that judgment.

Pure rule: takes a registry as data, returns plain values. Returns
`(0, False, NORMAL)` when the registry or node id are missing, or
`(0, False, OFFLINE)` when the device is offline regardless of alarm state.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from src.core.alarms.boards import sensors_all_offline
from src.core.alarms.use_cases.alarm_domain import count_annunciated, is_annunciated_alarm
from src.core.devices import Online, status_label
from src.core.devices.enums import NodeStatusEnum
from src.core.devices.rules.compute_node_status import compute_node_status

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

    from src.core.alarms.use_cases.alarm_manager import AlarmRegistry


def derive_node_alarm_summary(
    *,
    alarm_registry: AlarmRegistry | None,
    node_id: str | None,
    is_online: bool,
    feature_data: Callable[[str], Mapping[str, Any] | None] | None = None,
    setup_incomplete: bool = False,
) -> tuple[int, bool, NodeStatusEnum]:
    """Return ``(active_alarm_count, has_unacknowledged, node_status)`` for one node.

    The same priority chain as `compute_node_status`: offline overrides
    everything; then all-sensors-dead; otherwise unacknowledged >
    acknowledged > rtn > online.

    Args:
        alarm_registry: Where the per-node alarm managers live.
        node_id: The node whose alarms to count.
        is_online: Whether the device is answering mesh polls.
        feature_data: The device's feature-set data by set name
            (``node.get_feature_data``). Passed as data rather than a
            precomputed flag so the sensor-health derivation stays in one
            place, its alarm board's codec: the mirror bug this module exists
            to prevent came from two call sites deriving the same thing
            differently. A device with no such board gives no opinion, so no
            role check is needed at the call sites.
        setup_incomplete: The node's commissioning checklist is incomplete, for
            a product that turns on the setup status option; the status then
            reads ``pending`` below every alarm rung.
    """
    count = unack = ack = rtn = 0
    if alarm_registry is not None and node_id is not None:
        mgr: Any = alarm_registry.get(node_id)
        if mgr is not None:
            alarms = mgr.active_alarms
            # The registry holds recovered alarms too, so they can be
            # acknowledged and read back. Counting them here is what made a
            # device that fixed itself report as a device in alarm.
            count = count_annunciated(alarms.values())
            unack = sum(1 for a in alarms.values() if is_annunciated_alarm(a) and not a.acknowledged)
            ack = sum(1 for a in alarms.values() if a.acknowledged and not a.returned_to_normal)
            rtn = sum(1 for a in alarms.values() if a.returned_to_normal)
    status = compute_node_status(
        is_online=is_online,
        active_unacknowledged=unack,
        active_acknowledged=ack,
        rtn=rtn,
        sensors_all_offline=sensors_all_offline(feature_data),
        setup_incomplete=setup_incomplete,
    )
    enum = NodeStatusEnum("normal" if isinstance(status, Online) else status_label(status).lower())
    return count, unack > 0, enum
