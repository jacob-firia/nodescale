# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Memory watchdog for constrained gateway devices.

Periodically checks process RSS and logs warnings when approaching
the configured memory budget. Designed for long-running FastAPI
processes on embedded Linux gateways with limited RAM.

Usage in lifespan:
    task = asyncio.create_task(memory_watchdog_loop(budget_mb=256))
    # ... yield ...
    task.cancel()
"""

import asyncio
import logging
from dataclasses import dataclass

import psutil

log = logging.getLogger(__name__)

WARNING_THRESHOLD = 0.8  # 80% of budget
CRITICAL_THRESHOLD = 1.0  # 100% of budget


@dataclass
class MemoryStatus:
    """Snapshot of process memory usage."""

    rss_mb: float
    budget_mb: int
    usage_pct: float
    warning: bool
    critical: bool


def check_memory(budget_mb: int = 256) -> MemoryStatus:
    """Check current process memory against budget.

    Args:
        budget_mb: Memory budget in megabytes

    Returns:
        MemoryStatus with current usage and threshold flags
    """
    try:
        proc = psutil.Process()
        rss_bytes = proc.memory_info().rss
        rss_mb = rss_bytes / (1024 * 1024)
    except Exception as e:  # noqa: BLE001
        log.warning("Failed to read process memory: %s", e)
        return MemoryStatus(
            rss_mb=0.0,
            budget_mb=budget_mb,
            usage_pct=0.0,
            warning=False,
            critical=False,
        )

    usage_pct = (rss_mb / budget_mb) * 100 if budget_mb > 0 else 0.0

    return MemoryStatus(
        rss_mb=rss_mb,
        budget_mb=budget_mb,
        usage_pct=usage_pct,
        warning=usage_pct >= WARNING_THRESHOLD * 100,
        critical=usage_pct >= CRITICAL_THRESHOLD * 100,
    )


async def memory_watchdog_loop(
    budget_mb: int = 256,
    interval_seconds: int = 60,
) -> None:
    """Background task that periodically checks memory usage.

    Logs warnings at 80% of budget and critical alerts at 100%.
    Runs until cancelled.

    Args:
        budget_mb: Memory budget in megabytes
        interval_seconds: Check interval in seconds
    """
    log.info("Memory watchdog started (budget=%sMB, interval=%ss)", budget_mb, interval_seconds)

    while True:
        try:
            status = check_memory(budget_mb)

            if status.critical:
                log.critical(
                    f"MEMORY BUDGET EXCEEDED: {status.rss_mb:.0f}MB / {status.budget_mb}MB "
                    f"({status.usage_pct:.0f}%)"
                )
            elif status.warning:
                log.warning(
                    f"Memory approaching budget: {status.rss_mb:.0f}MB / {status.budget_mb}MB "
                    f"({status.usage_pct:.0f}%)"
                )
            else:
                log.debug(f"Memory OK: {status.rss_mb:.0f}MB / {status.budget_mb}MB " f"({status.usage_pct:.0f}%)")
        except Exception:
            log.exception("Memory watchdog error")

        # Paced on the real clock, deliberately, while everything else in the
        # process uses the injectable one. This watchdog measures the actual
        # RSS of the actual process, so simulated time is the wrong clock for
        # it: under a TestClock the sleep returns instantly, and the loop would
        # sample psutil on every event-loop tick and report the *test runner's*
        # memory against the gateway's budget — a flood of CRITICAL lines that
        # says nothing about the gateway and buries the ones that do.
        await asyncio.sleep(interval_seconds)
