# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Per-node inputs to view-model assembly.

A frozen value object holding the per-MAC inputs that the `ViewModelCache`
needs to feed into the view-model builders. The cache stores one
instance per cached MAC so fleet-wide `recompute_all` replays exactly the
same inputs the per-node ingest saw last.

Adding a new per-node input is a single-point change: extend this dataclass,
update the builder signatures, and every caller becomes a type error until
it passes the new field. This closes the class of "mirror bugs" where a
per-node kwarg (the device name, the alarm count, the node status) is
forgotten in the fleet-wide replay.

Note: `now` is NOT in this dataclass. It is a control-flow parameter — every
recompute uses fresh `now` — not a per-node value to preserve.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from src.core.devices.enums import NodeStatusEnum

if TYPE_CHECKING:
    from src.core.devices.use_cases.commands.commands_domain import PropertySyncState


@dataclass(frozen=True)
class VMBuildInputs:
    name: str | None = None
    node_id: str | None = None
    active_alarm_count: int = 0
    has_unacknowledged: bool = False
    node_status: NodeStatusEnum = NodeStatusEnum.NORMAL
    # The operator's detached-config flag, stored on the node's config.
    is_detached: bool = False
    # Twin Wins drift alarms input
    # None when no PSM exists for the node (e.g. before any writes).
    # dict is not safe as a frozen default, so None is used here.
    sync_states: dict[str, dict[str, PropertySyncState]] | None = None
