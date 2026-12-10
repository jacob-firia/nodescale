# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Whether the gateway can currently read a device's node data.

One question, asked by both halves of the orchestration tick.

``sync_device_state`` refuses to act on a device it cannot read — five early
returns covering node-not-found, offline, unregistered, poll-suppressed,
and no ``node`` data. ``trigger_next_processor`` runs ten lines later on the
same device in the same tick, and must draw the same conclusion: judged on
its own, it would fail the device ``DEVICE_OFFLINE`` and write a firmware
target at it.

A gateway-server restart makes the
unreadable case universal — ``NodeRegistry`` is filled only by poll ingest and
has no database hydration, so at boot every device is unread while its mesh
twin already reports online — but the startup window is not special. A node
inside an expected-down window and a node that never registered are the same
case, and only the restart is time-bounded.

The rule both callers share: **if we cannot read it, say nothing this
tick.** The orchestration loop runs every few seconds and will ask again. What
stops that becoming an indefinite wait for a device that is genuinely gone is
the hold deadline in ``rollout_orchestration``, not this predicate — this one
only reports what can be seen.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Any

from src.mesh.features_desc import NODE_SET


class UnreadableReason(str, Enum):
    """Why a device's node data cannot be trusted this tick."""

    #: No node config in the store — the device is not commissioned here.
    NODE_NOT_FOUND = "node_not_found"
    #: The mesh transport twin does not report the device reachable.
    OFFLINE = "offline"
    #: Reachable, but no poll has ever landed, so the registry has no Node.
    #: This is the state every device is in immediately after a restart.
    NOT_REGISTERED = "not_registered"
    #: Deliberately not being polled (an expected-down window), so
    #: every value on hand predates the reboot that opened the window.
    POLL_SUPPRESSED = "poll_suppressed"
    #: Registered and polled, but the ``node`` feature set is not populated.
    NO_FEATURE_DATA = "no_feature_data"


@dataclass(frozen=True)
class DeviceReading:
    """What the gateway can see of one device right now.

    ``readable`` is the single question callers ask. When it is True,
    ``snapshot``, ``node`` and ``node_data`` are all non-None, so a caller that
    has checked it does not need to repeat the lookups.
    """

    node_id: str
    snapshot: Any | None = None
    node: Any | None = None
    node_data: dict[str, Any] | None = None
    unreadable_because: UnreadableReason | None = None

    @property
    def readable(self) -> bool:
        return self.unreadable_because is None


#: Reasons that mean "the gateway holds no usable picture of this device yet".
#: The trigger path waits these out rather than acting: a device it has never
#: read is not evidence of a device that needs an update, and one inside an
#: expected-down window is mid-reboot and must not be re-triggered.
HOLD_REASONS: frozenset[UnreadableReason] = frozenset(
    {
        UnreadableReason.NOT_REGISTERED,
        UnreadableReason.NO_FEATURE_DATA,
        UnreadableReason.POLL_SUPPRESSED,
    }
)


def read_device_node_data(
    node_id: str,
    node_adapter: Any,
    node_registry: Any,
) -> DeviceReading:
    """Resolve *node_id* to the device data the gateway currently holds.

    Never raises and never writes. Returns a reading whose ``readable`` is False
    — carrying the reason — for any of the five conditions under which the
    gateway's picture of the device is absent or stale.

    Absence outranks staleness: a device the gateway has no data for reports
    ``NOT_REGISTERED``/``NO_FEATURE_DATA`` even when its transport twin also
    says offline. That ordering is what keeps the two cases apart downstream —
    "never read it" is a reason to wait, "read it before and it has since gone
    quiet" is a reason to tell the operator.

    A missing ``node_adapter`` or ``node_registry`` reads as unreadable
    rather than as an error: callers pass them optionally, and "no way to look"
    is operationally the same as "nothing to see".
    """
    if node_adapter is None:
        return DeviceReading(node_id, unreadable_because=UnreadableReason.NODE_NOT_FOUND)

    snapshot = node_adapter.get_node_by_id(node_id)
    if snapshot is None:
        return DeviceReading(node_id, unreadable_because=UnreadableReason.NODE_NOT_FOUND)

    node = node_registry.get(snapshot.device_id) if node_registry is not None else None
    if node is None:
        return DeviceReading(node_id, snapshot=snapshot, unreadable_because=UnreadableReason.NOT_REGISTERED)

    node_data = node.get_feature_data(NODE_SET)
    if not node_data:
        return DeviceReading(
            node_id,
            snapshot=snapshot,
            node=node,
            unreadable_because=UnreadableReason.NO_FEATURE_DATA,
        )

    # From here the gateway *has* a picture of the device; the remaining two
    # conditions say it must not be acted on right now.
    if not snapshot.online:
        return DeviceReading(
            node_id,
            snapshot=snapshot,
            node=node,
            node_data=node_data,
            unreadable_because=UnreadableReason.OFFLINE,
        )

    if node.is_poll_suppressed():
        return DeviceReading(
            node_id,
            snapshot=snapshot,
            node=node,
            node_data=node_data,
            unreadable_because=UnreadableReason.POLL_SUPPRESSED,
        )

    return DeviceReading(node_id, snapshot=snapshot, node=node, node_data=node_data)
