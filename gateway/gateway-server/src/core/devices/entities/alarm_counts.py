# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Value object for alarm count data, decoupled from alarm data source."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class AlarmCounts:
    """Alarm counts for a single node. Field names match compute_node_status()."""

    active_unacknowledged: int = 0
    active_acknowledged: int = 0
    rtn: int = 0
