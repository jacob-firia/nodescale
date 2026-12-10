# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The one place a property's read surface is judged.

Every endpoint that shows a property shows the same two facts — what the device
runs versus what was asked, and whether it is reachable — plus the derived
verdict built on them (STUCK). Two endpoints serve that today and a third
arrives with the fleet read, so the judgment is computed here once and the
endpoints differ only in which properties they walk.

The alternative, which this replaces, is each builder deriving its own answer
from the raw sync state. That is how the same property came to read one way on
the device page and another in the bulk-job rollup: not because either was
wrong, but because "unconverged" was spelled out independently in each place and
the spellings drifted. A shared verdict cannot drift.

Access resolution lives here for the same reason. Whether a property is
persistent decides both what an offline write does and whether STUCK can apply
to it, so a surface that answers one without the other can contradict itself.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import cache
from typing import TYPE_CHECKING, Any

from src.core.devices.enums import SyncStatusEnum
from src.core.devices.rules.property_stuck import StuckReason, compute_stuck
from src.mesh.feature_encoder import PropAccess
from src.mesh.features_desc import get_registry

if TYPE_CHECKING:
    from src.core.devices.rules.freshness import Quality


@cache
def resolve_access(feature_set: str, prop_name: str) -> tuple[bool, bool, bool]:
    """Return ``(is_writable, is_persistent, is_volatile)`` for a property.

    All three are ``False`` when the feature or property is unknown to the
    registry — newer firmware reporting data this build has never heard of. The
    conservative answer is the right one: an unknown property is not offered as
    writable, which fails toward showing nothing rather than toward offering a
    control that cannot work.

    Memoized: the answer is a fact of the schema compiled into this build, so it
    cannot change while the process runs, and summaries ask it for every
    property of every device they rebuild. The key space stays small: the
    names asked about are the ones the sync managers track, which the codec
    has already checked against the schema.
    """
    registry = get_registry()
    fs = registry.features.get(feature_set)
    if fs is None:
        return (False, False, False)
    prop = fs.get_prop_by_name(prop_name)
    if prop is None:
        return (False, False, False)
    return (
        bool(prop.access & PropAccess.WRITE),
        bool(prop.access & PropAccess.NV),
        bool(prop.access & PropAccess.VOLATILE),
    )


@dataclass(frozen=True)
class PropertyJudgment:
    """Everything a read surface needs that is not simply copied off the state."""

    status: SyncStatusEnum
    stuck: bool
    reason: StuckReason | None
    is_writable: bool
    is_persistent: bool
    is_volatile: bool
    quality: Quality


def judge_property(
    sync_state: Any,
    *,
    feature_set: str,
    prop_name: str,
    is_online: bool,
    quality: Quality,
    poll_interval_sec: float,
    now_epoch: float,
) -> PropertyJudgment:
    """Judge one property against one instant.

    ``now_epoch`` is supplied by the caller rather than read here so that every
    property in a response is judged against the same moment. Reading the clock
    per property would let an early property age past the threshold while a
    later one did not, producing a response that describes no single instant.

    ``quality`` rides along for the same reason ``stuck`` does: a
    verdict without it is over-trusted. ``synced`` means reported matched
    desired the last time the device said anything, and on a device that has
    gone quiet "the last time" can be minutes ago — the value on screen is then
    a memory, not a reading. It is a device fact rather than a property one, so
    the caller computes it once per device and decides where it lands: the
    device page repeats it on each block, the fleet read carries it once per
    node rather than two hundred times.
    """
    is_writable, is_persistent, is_volatile = resolve_access(feature_set, prop_name)
    status = SyncStatusEnum(sync_state.sync_status.value)
    queued_at = sync_state.queued_at
    stuck, reason = compute_stuck(
        is_pending=status is SyncStatusEnum.PENDING,
        is_online=is_online,
        is_persistent=is_persistent,
        seconds_pending=(now_epoch - queued_at) if queued_at is not None else None,
        poll_interval_sec=poll_interval_sec,
        was_refused=getattr(sync_state, "refused_code", None) is not None,
        app_refused_code=getattr(sync_state, "app_refused_code", None),
    )
    return PropertyJudgment(
        status=status,
        stuck=stuck,
        reason=reason,
        is_writable=is_writable,
        is_persistent=is_persistent,
        is_volatile=is_volatile,
        quality=quality,
    )
