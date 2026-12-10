# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Background loops feeding and trimming the mesh rollup history.

Two loops, deliberately separate from the ten-minute flush that writes the rows:

``run_rssi_sampler`` ticks every 60 s and only touches memory. It exists because
a per-bucket RSSI reading cannot describe a spread — sampled once per window,
"average" and "worst" are the same number wearing two names.

``run_rollup_pruner`` ticks daily and deletes past the retention horizon. Daily
rather than per-flush so the delete is one statement a day instead of 144, and
it fires once at startup, which is when a backlog is most likely to exist —
a gateway that was off for a fortnight comes back holding a fortnight of stale
rows nobody will ever chart.

Neither loop is allowed to die: a failed tick logs and waits for the next one.
Losing a minute of RSSI samples costs one window some precision; letting the
exception escape would cost every window after it.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any

log = logging.getLogger(__name__)

#: Fast tick. Matches PerformanceMonitor's own window, so a sample lands about
#: once per completed stats window and the two layers describe the same minutes.
RSSI_SAMPLE_INTERVAL_S = 60

#: Slow tick for retention. A day's granularity is far finer than a seven-day
#: horizon needs.
PRUNE_INTERVAL_S = 86_400


async def run_rssi_sampler(
    accumulator: Any,
    gateway_source: Any,
    node_registry: Any,
    *,
    interval_seconds: int = RSSI_SAMPLE_INTERVAL_S,
) -> None:
    """Sample every node's RSSI into ``accumulator`` forever. Cancellable.

    ``gateway_source`` is a callable rather than the gateway itself: the mesh
    gateway is built after this loop starts and can be replaced by a context
    reset, so holding a reference would sample a dead object.
    """
    while True:
        try:
            accumulator.sample(gateway_source(), node_registry)
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001
            log.debug("mesh RSSI sample skipped: %s", type(exc).__name__)
        await asyncio.sleep(interval_seconds)


async def run_rollup_pruner(
    repo: Any,
    *,
    interval_seconds: int = PRUNE_INTERVAL_S,
) -> None:
    """Delete rollups past the retention horizon, daily and at startup."""
    while True:
        try:
            removed = repo.prune()
            if removed:
                log.info("Pruned %d mesh rollup rows past the retention horizon", removed)
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("Mesh rollup prune failed; retrying next interval")
        await asyncio.sleep(interval_seconds)
