# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Start the telemetry emitters at startup, each on its own supervised task.

The lifespan calls ``start_telemetry_emitters`` once the mesh, the store
and the alarm registry are up. It builds the core's emitters
(``telemetry_emitters.py``) over the mesh's counting (``mesh_telemetry.py``),
runs them and the packs' beside each other, subscribes the ones that react
to polls and alarm transitions, and registers every task with the
``ServiceRegistry`` so shutdown stops it.
"""

from __future__ import annotations

import asyncio
import logging
from contextlib import suppress
from typing import TYPE_CHECKING, Any

from src.core.devices.records import NodeConfig
from src.infrastructure.tasks.mesh_telemetry import MeshNodeSnapshotBuilder, build_mesh_rollups, build_mesh_snapshot
from src.infrastructure.tasks.supervised_task import create_supervised_task

if TYPE_CHECKING:
    from collections.abc import Sequence

    from src.infrastructure.tasks.service_registry import ServiceRegistry

__all__ = ["start_telemetry_emitters"]

log = logging.getLogger(__name__)


def start_telemetry_emitters(  # noqa: C901 — startup wiring, branching is inherent
    settings: Any,
    services: ServiceRegistry,
    *,
    sync_event_port: Any,
    mesh_service: Any,
    pack_emitters: Sequence[Any] = (),
    node_registry: Any = None,
    store: Any = None,
    alarm_registry: Any = None,
    mesh_rollup_repo: Any = None,
) -> Any:
    """Register telemetry envelopes on the structured log channel.

    Timer emitters: the core's (SyncStats / MeshStats / Memory, the per-node
    mesh window, battery state, the counted alarm set) and the composed
    packs' (``PackServices.telemetry_emitters``, ``pack_emitters``), each run
    on its own supervised task. A pack subscribes its own on-change emitters.

    Best-effort: any single emitter failing to start is logged and skipped;
    the others continue.

    Returns the ``AlarmResender`` the resync route serves, or ``None`` when the
    alarm-event emitter is not wired (the route then answers 503).
    """
    alarm_resender: Any = None
    try:
        from src.core.alarms.use_cases.queries.alarm_scope import counted_alarm_uuids, is_node_in_alarm_scope
        from src.core.devices.node_queries import resolve_device_identity
        from src.core.observability.use_cases.mesh_rssi_accumulator import MeshRssiAccumulator
        from src.infrastructure.tasks.mesh_rollup_tasks import run_rollup_pruner, run_rssi_sampler
        from src.infrastructure.tasks.telemetry_emitters import (
            AlarmCountedSetTelemetryEmitter,
            AlarmEventTelemetryEmitter,
            AlarmResender,
            MemoryTelemetryEmitter,
            MeshNodeStatsTelemetryEmitter,
            MeshStatsTelemetryEmitter,
            PwrTelemetryEmitter,
            SyncStatsTelemetryEmitter,
        )

        def _mesh_snapshot() -> dict[str, Any] | None:
            return build_mesh_snapshot(getattr(mesh_service, "gateway", None))

        # Per-node mesh reliability. The builder is constructed here
        # rather than inside the callback because it carries the previous
        # window's counters — a fresh one per tick would emit nothing, forever.
        mesh_node_builder = MeshNodeSnapshotBuilder()
        mesh_rssi_accumulator = MeshRssiAccumulator()

        def _mesh_node_snapshot() -> dict[str, Any] | None:
            """One window, two sinks: the cloud channel and the rollup table.

            Computed once on purpose. Two independent aggregators would
            report near-equal, unreconcilable numbers for the same minutes, and
            "the chart says 97%, cloud says 94%" is not a question anybody can
            answer from a field.
            """
            snapshot = mesh_node_builder.build(
                getattr(mesh_service, "gateway", None),
                node_registry,
                getattr(mesh_service, "performance_monitor", None),
            )
            # Drain regardless of whether a window closed: samples belong to
            # exactly one bucket, and carrying them forward would let a quiet
            # window inherit the previous one's readings.
            sampled_rssi = mesh_rssi_accumulator.drain()
            if mesh_rollup_repo is not None:
                try:
                    mesh_rollup_repo.write_window(build_mesh_rollups(snapshot, sampled_rssi))
                except Exception:
                    # A full disk must cost the trend charts their history, not
                    # the cloud its telemetry. Logged, never raised.
                    log.exception("Mesh rollup write failed; cloud emit continues")
            return snapshot

        def _resolve_wp(mac: str) -> str:
            return node_registry.node_for_mac(mac) or mac

        # The pwr emitter is both a poll observer (its deadband) and a
        # timer (its periodic snapshot), so it is built once, joins the
        # supervised list below, and is subscribed with the other observers.
        on_change_wired = mesh_service is not None and node_registry is not None
        pwr_emitter = PwrTelemetryEmitter(_resolve_wp) if on_change_wired else None

        emitters: list[Any] = [
            SyncStatsTelemetryEmitter(sync_event_port),
            MeshStatsTelemetryEmitter(_mesh_snapshot),
            MemoryTelemetryEmitter(budget_mb=settings.MEMORY_BUDGET_MB),
            *pack_emitters,
            MeshNodeStatsTelemetryEmitter(_mesh_node_snapshot),
        ]
        if pwr_emitter is not None:
            emitters.append(pwr_emitter)
        # The counted alarm set is a timer (its 1 s check and minute snapshot)
        # fed by triggers wired below, so it joins the supervised list too.
        counted_set_emitter = (
            AlarmCountedSetTelemetryEmitter(lambda: counted_alarm_uuids(store, alarm_registry, node_registry))
            if store is not None and alarm_registry is not None and node_registry is not None
            else None
        )
        if counted_set_emitter is not None:
            emitters.append(counted_set_emitter)
        for em in emitters:
            task = create_supervised_task(
                em.run_loop(),
                component="telemetry",
                name=f"telemetry.{em.name}",
            )

            async def _stop(t: asyncio.Task[Any] = task) -> None:
                t.cancel()
                with suppress(asyncio.CancelledError):
                    await t

            services.register(f"telemetry.{em.name}", _stop)

        # Mesh rollup support loops. Both are pure side-channels to the
        # ten-minute flush above: the sampler feeds it RSSI it could not
        # otherwise measure, the pruner keeps seven days of it. Only wired
        # when there is somewhere to write, so a gateway without the table
        # configured runs the cloud emitter alone rather than sampling into a void.
        if mesh_rollup_repo is not None:
            rollup_loops = [
                (
                    "mesh_rollup.rssi_sampler",
                    run_rssi_sampler(
                        mesh_rssi_accumulator,
                        lambda: getattr(mesh_service, "gateway", None),
                        node_registry,
                    ),
                ),
                ("mesh_rollup.pruner", run_rollup_pruner(mesh_rollup_repo)),
            ]
            for loop_name, coro in rollup_loops:
                loop_task = create_supervised_task(coro, component="telemetry", name=loop_name)

                async def _stop_loop(t: asyncio.Task[Any] = loop_task) -> None:
                    t.cancel()
                    with suppress(asyncio.CancelledError):
                        await t

                services.register(loop_name, _stop_loop)

        # Battery/charger state ships through the emitter's own deadband
        # on each poll's decoded diff, with its periodic snapshot on the timer
        # started above. node_id resolves via the registry, MAC as the fallback.
        if pwr_emitter is not None:
            mesh_service.register_update_callback(pwr_emitter.on_node_update)

        # What changes the counted alarm set without an alarm line: a device
        # reporting a new set mode (parked or back in service), and a device
        # commissioned or removed. Each only marks the set dirty; the emitter's
        # own loop recomputes it, because update callbacks run in no fixed order
        # and this one may fire before the poll is merged into the node.
        if counted_set_emitter is not None:
            if mesh_service is not None:
                mesh_service.register_update_callback(counted_set_emitter.on_node_update)
            store.register_observer(NodeConfig, counted_set_emitter.mark_dirty)

        # Alarm-event emitter: one telemetry.alarm_event per alarm
        # transition across every subsystem, pre-classified. It listens to the
        # alarm registry directly. Guarded on its own so a wiring failure never
        # takes down the other emitters, and a startup assertion confirms the
        # listener actually landed on the registry (the wiring is
        # best-effort).
        alarm_event_wired = "skipped"
        alarm_event_emitter: Any = None
        if alarm_registry is not None:
            try:
                # counted: the site's own scope rule, asked as each line is sent,
                # so the cloud lists and notifies exactly what the gateway counts.
                emitter = AlarmEventTelemetryEmitter(
                    alarm_registry,
                    identity=lambda node_id: resolve_device_identity(store, node_id),
                    in_scope=lambda node_id: is_node_in_alarm_scope(store, node_registry, node_id),
                )
                if emitter.register():
                    alarm_event_wired = "wired"
                    alarm_event_emitter = emitter
                else:
                    log.error("alarm_event emitter: listener is not on the alarm registry; no alarm lines will be sent")
            except Exception:
                log.exception("alarm_event emitter failed to wire — continuing without it")

        # Every alarm transition may change the counted set. Registered after the
        # alarm_event emitter so, listeners running in the order they were added,
        # the set's lines always follow the alarm line that changed it.
        counted_set_wired = "skipped"
        if counted_set_emitter is not None:
            alarm_registry.add_transition_listener(counted_set_emitter.mark_dirty)
            if counted_set_emitter.mark_dirty in alarm_registry.transition_listeners():
                counted_set_wired = "wired"
            else:
                counted_set_wired = "wired (no alarm trigger; minute snapshot only)"
                log.error("alarm_counted_set emitter: listener is not on the alarm registry; alarms wait a minute")

        # The alarm-state resend: on the cloud's request (the resync route) and
        # on its own hourly timer. Built straight after the alarm-event emitter
        # registered, so its clock starts at that boot snapshot. Without that
        # emitter there is nothing to resend, and the route answers 503.
        alarm_resend_wired = "skipped"
        if alarm_event_emitter is not None:
            alarm_resender = AlarmResender(
                alarm_event_emitter,
                counted_set_emitter,
                interval_seconds=settings.ALARM_RESEND_INTERVAL_S,
            )
            resend_task = create_supervised_task(
                alarm_resender.run_loop(),
                component="telemetry",
                name=f"telemetry.{alarm_resender.name}",
            )

            async def _stop_resend(t: asyncio.Task[Any] = resend_task, r: Any = alarm_resender) -> None:
                r.stop()
                t.cancel()
                with suppress(asyncio.CancelledError):
                    await t

            services.register(f"telemetry.{alarm_resender.name}", _stop_resend)
            alarm_resend_wired = (
                f"every {settings.ALARM_RESEND_INTERVAL_S}s"
                if settings.ALARM_RESEND_INTERVAL_S > 0
                else "on request only"
            )

        log.info(
            "Telemetry emitters started (%s; on-change pwr %s; alarm_event %s; alarm_counted_set %s; alarm_resend %s)",
            ", ".join(em.name for em in emitters),
            "wired" if on_change_wired else "skipped",
            alarm_event_wired,
            counted_set_wired,
            alarm_resend_wired,
        )
    except Exception as e:
        log.exception("Telemetry emitters failed to start")
        services.mark_failed("telemetry", f"{type(e).__name__}: {e}")
    return alarm_resender
