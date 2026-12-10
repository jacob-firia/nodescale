# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Server-side device freshness tier.

Single source of truth for the operator staleness signal: the gateway computes the
tier from its own clock so every client agrees, instead of each browser deriving
staleness from secondsSinceLastHeard against its own (possibly skewed) clock.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Literal

from src.core.shared.clock import get_clock

if TYPE_CHECKING:
    from src.core.devices.node_domain import Node

Quality = Literal["good", "stale", "bad"]

# A device online and heard within this many seconds is "good"; beyond it, "stale".
STALE_THRESHOLD_SEC = 60


def compute_quality(*, is_online: bool, seconds_since_last_heard: int | None) -> Quality:
    """Derive the freshness tier from connectivity + age.

    - "bad"   when offline, or never heard (seconds_since_last_heard is None).
    - "stale" when online but last heard more than STALE_THRESHOLD_SEC ago.
    - "good"  when online and heard within the threshold.
    """
    if not is_online or seconds_since_last_heard is None:
        return "bad"
    if seconds_since_last_heard > STALE_THRESHOLD_SEC:
        return "stale"
    return "good"


def node_quality(node: Node) -> Quality:
    """A node's freshness tier now, on the SWAPPABLE clock.

    The one derivation both the view-model builder and the freshness sweep use,
    so the sweep's "has this tier flipped?" check can never disagree with what a
    rebuild would produce. The swappable clock is what lets a TestClock age a
    silent device good -> stale -> bad.
    """
    last_seen = node.connectivity.last_seen
    seconds = int(get_clock().epoch() - float(last_seen)) if last_seen is not None else None
    return compute_quality(is_online=node.is_online, seconds_since_last_heard=seconds)
