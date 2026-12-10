# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Port interfaces for the observability bounded context.

ErrorStorePort — central error recording sink.
MeshRollupRepoPort — restart-proof per-node mesh trend history.
MeshDiagnosticsPort — the mesh transport's own health, as snapshots.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Optional, Protocol, runtime_checkable

if TYPE_CHECKING:
    from collections.abc import Sequence
    from datetime import datetime

    from src.core.observability.error_record import ErrorRecord
    from src.core.observability.mesh_rollup import MeshRollup
    from src.core.observability.severity import Severity
    from src.mesh.transport_health import CoapTransportSnapshot, Udp6ListenerSnapshot


@runtime_checkable
class ErrorStorePort(Protocol):
    """Central error recording sink.

    Surface mirrors src/infrastructure/errors/error_store.py::ErrorStore
    exactly. Adapters report exceptions via record_exception (the common
    path) or pre-built records via record (used by codec ingress for
    structured per-feature-set schema mismatches).
    """

    def record(self, record: ErrorRecord) -> None:
        """Append a pre-built ErrorRecord to the store."""
        ...

    def record_exception(
        self,
        exc: BaseException,
        *,
        component: str,
        severity: Severity,
        error_code: str = "",
        context: Optional[dict[str, Any]] = None,
    ) -> None:
        """Wrap *exc* into an ErrorRecord and store it."""
        ...

    def get_recent(
        self,
        limit: int = 50,
        component: Optional[str] = None,
        min_severity: Optional[Severity] = None,
    ) -> list[dict[str, Any]]:
        """Return up to *limit* recent records, optionally filtered."""
        ...

    def get_stats(self) -> dict[str, Any]:
        """Return aggregate counters (totals by component/severity/code)."""
        ...

    def get_rates(self) -> dict[str, Any]:
        """Return per-component error rates."""
        ...


@runtime_checkable
class MeshRollupRepoPort(Protocol):
    """Port for the restart-proof per-node mesh trend history.

    Concrete:
    ``src.infrastructure.persistence.repositories.mesh_rollups.MeshRollupRepository``.

    Separate from the live in-memory mesh traffic and performance loggers.
    Those answer "what is happening now" and go blank on restart by design;
    this one answers "what has this node been doing all week" and exists
    precisely because they cannot.

    ``write_window`` takes the whole window at once rather than a row at a time:
    one transaction per flush interval is the flash-wear discipline, and a
    per-row API would make violating it the path of least resistance.
    """

    def write_window(self, rollups: Sequence[MeshRollup]) -> int: ...

    def read_range(
        self,
        *,
        since: datetime,
        until: datetime | None = ...,
        node_id: str | None = ...,
        mesh: str | None = ...,
    ) -> list[MeshRollup]: ...

    def prune(self, *, keep_days: int = ..., now: datetime | None = ...) -> int: ...


class TelemetryEmitter(Protocol):
    """A periodic telemetry emitter: one channel the gateway sends on a timer.

    ``collect`` gathers a payload, or None to skip a tick; ``emit_once`` sends
    it as one ``telemetry.<name>`` envelope (or one per record); ``run_loop``
    calls it every ``interval_seconds`` until cancelled. The core's emitters
    and a pack's (``PackServices.telemetry_emitters``) both implement it.
    Concrete bases: ``src.infrastructure.tasks.telemetry_emitters``.
    """

    name: str
    interval_seconds: int

    def collect(self) -> dict[str, Any] | None: ...

    def emit_once(self) -> None: ...

    async def run_loop(self) -> None: ...


class MeshDiagnosticsPort(Protocol):
    """The mesh transport's health, for the diagnostics and the gateway status.

    Concrete: ``src.mesh.service.MeshService``. Each call builds a fresh
    snapshot; nothing here holds the transport's objects.
    """

    def transport_snapshot(self) -> CoapTransportSnapshot | None:
        """The shared CoAP socket's state, or None while no mesh gateway runs."""
        ...

    def udp6_listener_snapshot(self) -> Udp6ListenerSnapshot | None:
        """The registration listener's state, or None when there is no listener."""
        ...
