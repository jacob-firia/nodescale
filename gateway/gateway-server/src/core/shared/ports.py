# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Domain ports for shared concerns (concurrency, observability)."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Protocol, runtime_checkable

if TYPE_CHECKING:
    from collections.abc import Awaitable


@runtime_checkable
class TaskSpawnerPort(Protocol):
    """Spawn an async task with supervision.

    The concrete adapter is
    ``src.infrastructure.tasks.supervised_task.SupervisedTaskSpawner``. The
    composition root builds one per component and hands it to the core
    service that runs the component's background loop.
    """

    def spawn(self, coro: Awaitable[Any], *, name: str) -> Any: ...


@runtime_checkable
class ErrorReportingPort(Protocol):
    """Write-only error reporting for any bounded context.

    The concrete adapter is
    ``src.infrastructure.errors.error_reporting.ErrorStoreReporter``.

    Lives here rather than in ``src.core.observability.ports`` on purpose.
    ``src.core.observability`` is one of the bounded contexts the
    ``context_isolation`` importlinter contract holds independent, so a
    reporter in another context (alarms, firmware, a pack's) importing
    ``ErrorStorePort`` needs an explicit ``ignore_imports`` entry — one per
    reporting context, each eroding the contract. ``src.core.shared`` is
    outside that contract's module list, so every context can import this
    with no exemption at all.

    Deliberately narrower than ``ErrorStorePort``, which mirrors the whole
    store including ``get_recent`` and ``get_stats``. A caller that records a
    failure has no business reading the buffer back.

    ``severity`` is a plain ``int`` matching the ``Severity`` ladder
    (LOW=1 .. CRITICAL=4) so a call site never has to import the
    observability context to name a level.

    Implementations MUST NOT raise: reporters are called from safety paths
    (a pack's site-wide evaluation among them) where a telemetry failure must
    not become a control failure.
    """

    def report(
        self,
        *,
        error_code: str,
        severity: int,
        component: str,
        message: str,
        context: dict[str, Any] | None = None,
    ) -> None: ...


@runtime_checkable
class HealthReportingPort(Protocol):
    """Write-only component health reporting for any bounded context.

    The concrete implementation is
    ``src.core.shared.health.HealthRegistry`` — pure core, no adapter, because
    the registry holds nothing but an in-memory map.

    Lives here for the same reason as ``ErrorReportingPort``: ``src.core.shared``
    is outside the ``context_isolation`` contract's module list, so alarms,
    firmware and the packs can each depend on this with zero ``ignore_imports``
    entries.

    ``state`` is a plain ``str`` — ``"OK"``, ``"DEGRADED"``, ``"DOWN"`` or
    ``"UNKNOWN"`` (the constants live beside the registry) — so a call site
    never needs the registry module just to name a level.

    Write-only on purpose. A context that reports its own health has no
    business reading the fleet roll-up; that read belongs to the diagnostic
    route and the heartbeat, which hold the registry itself.

    Call it every cycle rather than on the edge: the registry compares against
    the last value and moves its ``since`` timestamp only on a real change.
    That is the opposite of ``ErrorReportingPort``, where the caller owns the
    edge — an error is an event and repeating it fills the ring, while a
    health report is a level and repeating it costs nothing.
    """

    def report_health(self, component: str, state: str, reason: str | None = None) -> None: ...
