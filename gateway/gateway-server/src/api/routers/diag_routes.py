# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The diagnostic reads, served over HTTP.

Thin transport over ``core.observability.use_cases.diag_handlers``. Nothing here
computes anything: a route binds typed query/path params, adapts them to the
positional form its handler expects, and envelopes the result.

**Scope: every diagnostic read.** None is left to a domain route that seems to
cover it, because none does: `twins` carries six fields the view model does
not, `coap-context` has 11 keys against the route's 2, and `stats` and the
route that shares its name are different things entirely.

**Two lanes, one body.** ``register_diag_routes`` is called twice — once by the
admin router below, once by ``routers/internal/diag.py`` for the loopback lane
that on-box callers (a management sidecar, an SSH shell) use because they hold no
credential. Registering rather than duplicating means a route cannot exist on
one lane and not the other.

**Loose response payloads, deliberately.** These return
``ApiResponse[dict[str, Any]]`` rather than per-command Pydantic models. Two
reasons, both specific to this router:

- *The dicts are polymorphic by construction.* ``handle_errors`` returns
  ``{errors, count, …}`` or ``{error, valid}`` on a bad severity;
  ``handle_vm_cache`` returns ``{summary}`` or ``{device}``, either degradable
  to ``{error}``. A model would have to be a union of shapes the handler
  chooses at runtime.
- *A model would fork the source of truth.* A response's shape lives
  next to the code that produces it; here that code is a dict literal in
  ``diag_handlers``. With ``include_in_schema=False`` there is no codegen
  consumer, so nothing would fail when the mirror drifted — the worst kind of
  duplicate.

``include_in_schema=False`` also keeps these out of ``openapi.json``, so the
snapshot test does not move and no frontend regeneration is implied. If the
snapshot ever goes red while touching this file, that flag was dropped.
"""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Depends, Query

from src.api.authz.require import min_role

# Import gates and factories from their submodules, never the
# ``src.api.dependencies`` barrel: the barrel drags ORM / provider / rcp chains
# and importing it here would need a fresh ``.importlinter`` allowlist entry.
from src.api.dependencies.device_event_ring_deps import get_device_event_ring
from src.api.dependencies.device_registry_deps import get_node_registry
from src.api.dependencies.diag_deps import (
    get_alarms_diag_views,
    get_command_ring,
    get_error_store,
    get_firmware_provider,
    get_health_registry,
    get_poll_tracer,
    get_radios,
    get_rollout_coordinator,
    get_service_registry,
    get_vm_cache_diag_views,
)
from src.api.dependencies.event_log_deps import get_device_event_log
from src.api.dependencies.mesh_service_deps import get_mesh_service
from src.api.dependencies.monitoring_deps import get_monitoring_service
from src.api.dependencies.read_model_deps import get_device_summary_service, get_fleet_aggregate_service
from src.core.auth.roles import Role
from src.core.devices.use_cases.queries.get_dashboard_stats import get_device_counts_query
from src.core.gateway.use_cases.queries.get_gateway_status import collect_mesh_health_inputs
from src.core.observability.use_cases import diag_handlers
from src.infrastructure.config import get_settings
from src.infrastructure.response.envelope import ApiResponse, envelope
from src.infrastructure.store.dependencies import get_store

# ── Argument adapters ────────────────────────────────────────────────────────
#
# Six handlers take a positional ``args: list[Any]`` and re-parse it, so the
# HTTP layer builds the list instead of changing the contract. These are pure
# functions on purpose: the list shape is the one place a transport bug can
# hide, and it is far cheaper to assert here than through a TestClient.
#
# Each mirrors its handler's parser exactly. Where a parser is picky, the
# route's typed param is what guarantees the input satisfies it — see the notes.


def errors_args(limit: int, component: str | None, severity: str | None) -> list[str]:
    """``errors [limit] [--component=X] [--severity=Y]``.

    The handler treats any non-``--`` token as the limit and ``int()``s it, so
    the bare limit must come first and must parse. An unknown severity is the
    handler's own 200-with-``{error, valid}`` case, not a 422 — it owns the
    ``Severity`` enum, so it stays the one place that knows the valid names.
    """
    args = [str(limit)]
    if component is not None:
        args.append(f"--component={component}")
    if severity is not None:
        args.append(f"--severity={severity}")
    return args


def poll_errors_args(limit: int, node: str | None) -> list[str]:
    """``poll-errors [limit] [--node=MAC]``.

    This handler tests the limit with ``str.isdigit()`` rather than ``int()``,
    so a negative value would be silently ignored and the default 50 used
    instead. The route pins ``ge=1`` so that cannot happen.
    """
    args = [str(limit)]
    if node is not None:
        args.append(f"--node={node}")
    return args


def device_events_all_args(limit: int, event_kind: str | None) -> list[str]:
    """``device-events-all [limit] [--type=KIND]``."""
    args = [str(limit)]
    if event_kind is not None:
        args.append(f"--type={event_kind}")
    return args


def device_events_stats_args(node_mac: str | None) -> list[str]:
    """``device-events-stats [mac]`` — per-device stats, else fleet-wide.

    The handler switches on ``args[0].startswith("--")``, so a caller passing
    a literal ``--flag`` as the MAC would quietly get fleet stats. The route
    rejects that shape before it reaches here.
    """
    return [] if node_mac is None else [node_mac]


def vm_cache_args(view: str, identifier: str | None) -> list[str]:
    """``vm-cache [summary|device <identifier>]``.

    The sub-view is ``device``. This route takes a ``Literal``, so a misspelt
    sub-view is a 422 here rather than a 200 carrying ``unknown sub-view``.
    """
    args = [view]
    if identifier is not None:
        args.append(identifier)
    return args


def commission_trace_args(limit: int) -> list[str]:
    """``commission-trace <mac> [limit]`` — the MAC is positional, this is the tail."""
    return [str(limit)]


def rollout_progress_args(device: str | None) -> list[str]:
    """``rollout-progress <id> [--device=<id>]``.

    The flag is not a filter for convenience — it is the switch between a
    per-processor summary and the full 30-slot sample ring. Unfiltered, the
    full series is ~1.65MB for a 500-device rollout, which is why the handler
    gates it. Over HTTP that would not truncate, but the gate stays: a route
    that quietly returned 1.65MB where a summary was asked for would be a gap
    in the expensive direction.
    """
    return [] if device is None else [f"--device={device}"]


def commands_args(limit: int) -> list[str]:
    """``commands [limit]`` — bare positional, ``int()``-parsed by the handler."""
    return [str(limit)]


def device_events_args(
    limit: int,
    source_kind: str | None,
    feature_set: str | None,
    event_kind: str | None,
) -> list[str]:
    """``device-events <mac> [limit] [--source-kind=] [--feature-set=] [--event-kind=]``.

    Unknown enum values are the handler's 200-with-``{error}`` case: it owns
    ``SourceKind`` / ``EventKind``, so it stays the one place that knows the
    valid names.
    """
    args = [str(limit)]
    if source_kind is not None:
        args.append(f"--source-kind={source_kind}")
    if feature_set is not None:
        args.append(f"--feature-set={feature_set}")
    if event_kind is not None:
        args.append(f"--event-kind={event_kind}")
    return args


def alarms_args(view: str, node_id: str | None) -> list[str]:
    """``alarms [active|suppression|config <wp>|history <wp>]``.

    Two-slot: the sub-view then its argument. ``config`` and ``history`` each
    need a node and are excluded from the no-arg dump, so ``all`` returns
    ``active`` + ``suppression`` only — the route cannot widen that without
    changing the handler, and deliberately does not try.
    """
    args = [view]
    if node_id is not None:
        args.append(node_id)
    return args


# ── Route registration ───────────────────────────────────────────────────────


def register_diag_routes(router: APIRouter) -> None:  # noqa: C901 -- one closure per command; flat by design
    """Register every diagnostic read on *router*.

    Called once per lane so the admin and loopback routers expose an identical
    surface. Branching count is the command count — decomposing it would only
    move the same list somewhere less obvious.
    """

    # ── Error store ──

    @router.get("/errors")
    async def errors(
        limit: int = Query(20, ge=1, le=1000),
        component: str | None = Query(None),
        severity: str | None = Query(None),
        error_store: Any = Depends(get_error_store),
    ) -> ApiResponse[dict[str, Any]]:
        return envelope(diag_handlers.handle_errors(error_store, errors_args(limit, component, severity)))

    @router.get("/error-stats")
    async def error_stats(
        error_store: Any = Depends(get_error_store),
    ) -> ApiResponse[dict[str, Any]]:
        return envelope(diag_handlers.handle_error_stats(error_store))

    @router.get("/error-rate")
    async def error_rate(
        error_store: Any = Depends(get_error_store),
    ) -> ApiResponse[dict[str, Any]]:
        return envelope(diag_handlers.handle_error_rate(error_store))

    # ── Component health ──
    #
    # State, not events. Registered here rather than beside /api/health
    # because the loopback lane is the one the management sidecar can reach — it holds no
    # credential — and the heartbeat is what carries this to the cloud.

    @router.get("/health-components")
    async def health_components(
        health_registry: Any = Depends(get_health_registry),
    ) -> ApiResponse[dict[str, Any]]:
        return envelope(diag_handlers.handle_health_components(health_registry))

    # ── Mesh transport ──

    @router.get("/poll-errors")
    async def poll_errors(
        limit: int = Query(50, ge=1, le=1000),
        node: str | None = Query(None),
        mesh_service: Any = Depends(get_mesh_service),
    ) -> ApiResponse[dict[str, Any]]:
        return envelope(diag_handlers.handle_poll_errors(mesh_service, poll_errors_args(limit, node)))

    @router.get("/udp6-context")
    async def udp6_context(
        mesh_service: Any = Depends(get_mesh_service),
    ) -> ApiResponse[dict[str, Any]]:
        return envelope(diag_handlers.handle_udp6_context(mesh_service))

    @router.get("/ondemand")
    async def ondemand(
        mac: str | None = Query(None),
        mesh_service: Any = Depends(get_mesh_service),
    ) -> ApiResponse[dict[str, Any]]:
        # Not an args list — this handler takes ``mac: str | None`` directly.
        return envelope(diag_handlers.handle_ondemand(mesh_service, mac))

    # ── Device events ──

    @router.get("/device-events-all")
    async def device_events_all(
        limit: int = Query(50, ge=1, le=1000),
        event_kind: str | None = Query(None, alias="type"),
        device_event_log: Any = Depends(get_device_event_log),
    ) -> ApiResponse[dict[str, Any]]:
        return envelope(
            diag_handlers.handle_device_events_all(device_event_log, device_events_all_args(limit, event_kind))
        )

    @router.get("/device-events-stats")
    async def device_events_stats(
        # Must not start with a hyphen. ``handle_device_events_stats`` switches on
        # ``args[0].startswith("--")``, so a flag-shaped MAC would quietly return
        # fleet-wide stats instead of erroring. (Pydantic v2's regex engine has no
        # look-around, and no MAC or node_id starts with "-" anyway.)
        node_mac: str | None = Query(None, pattern=r"^[^-].*$"),
        device_event_log: Any = Depends(get_device_event_log),
    ) -> ApiResponse[dict[str, Any]]:
        return envelope(diag_handlers.handle_device_events_stats(device_event_log, device_events_stats_args(node_mac)))

    @router.get("/commission-trace/{node_mac}")
    async def commission_trace(
        node_mac: str,
        limit: int = Query(200, ge=1, le=2000),
        device_event_ring: Any = Depends(get_device_event_ring),
        poll_tracer: Any = Depends(get_poll_tracer),
    ) -> ApiResponse[dict[str, Any]]:
        return envelope(
            diag_handlers.handle_commission_trace(
                device_event_ring, poll_tracer, node_mac, commission_trace_args(limit)
            )
        )

    # ── Gateway internals ──

    @router.get("/vm-cache")
    async def vm_cache(
        view: Literal["summary", "device"] = Query("summary"),
        identifier: str | None = Query(None),
        vm_cache_diag_views: Any = Depends(get_vm_cache_diag_views),
    ) -> ApiResponse[dict[str, Any]]:
        return envelope(diag_handlers.handle_vm_cache(vm_cache_diag_views, vm_cache_args(view, identifier)))

    @router.get("/read-path")
    async def read_path(
        device_summary_service: Any = Depends(get_device_summary_service),
    ) -> ApiResponse[dict[str, Any]]:
        # Is the aggregate memo hitting? Counts, not timings: a hit and a miss
        # return the same body, and the fastest of several timed samples is
        # always the hit. Never a 503 -- the counters exist from import, and a
        # gateway without the summary read model reports it as null.
        return envelope(diag_handlers.handle_read_path(device_summary_service))

    @router.get("/services")
    async def services(
        service_registry: Any = Depends(get_service_registry),
    ) -> ApiResponse[dict[str, Any]]:
        # ``handle_services`` carries an ``args`` parameter only for
        # dispatch-signature consistency and ignores it (noqa: ARG001 there).
        return envelope(diag_handlers.handle_services(service_registry, []))

    # FastAPI registers each closure on the router but returns nothing the type
    # checker can track, so the names read as unused. Make the usage explicit.
    # ── Node twins ──
    #
    # The view model at ``/devices/view-models`` is richer overall (49 fields)
    # but is not a superset: ``device_type``, ``failed``, ``features``,
    # ``last_poll``, ``status`` and ``uri`` live only here.

    @router.get("/twins")
    async def twins(
        limit: int | None = Query(None, ge=1, le=1000),
        mesh_service: Any = Depends(get_mesh_service),
        store: Any = Depends(get_store),
        node_registry: Any = Depends(get_node_registry),
    ) -> ApiResponse[dict[str, Any]]:
        return envelope(diag_handlers.handle_twins(mesh_service, store, node_registry, limit=limit))

    @router.get("/twin/{query}")
    async def twin(
        query: str,
        mesh_service: Any = Depends(get_mesh_service),
        store: Any = Depends(get_store),
        node_registry: Any = Depends(get_node_registry),
    ) -> ApiResponse[dict[str, Any]]:
        # ``query`` is a MAC or a node name — the handler owns that
        # resolution, and a name with no match is its ``{error}``, not a 404.
        return envelope(diag_handlers.handle_twin(mesh_service, query, store, node_registry))

    @router.get("/twin-sync/{node_mac}")
    async def twin_sync(
        node_mac: str,
        mesh_service: Any = Depends(get_mesh_service),
    ) -> ApiResponse[dict[str, Any]]:
        return envelope(diag_handlers.handle_twin_sync(mesh_service, node_mac))

    @router.get("/twin-sync-all/{node_mac}")
    async def twin_sync_all(
        node_mac: str,
        mesh_service: Any = Depends(get_mesh_service),
    ) -> ApiResponse[dict[str, Any]]:
        return envelope(diag_handlers.handle_twin_sync_all(mesh_service, node_mac))

    # ── Rings and counters ──

    @router.get("/buffer")
    async def buffer(
        limit: int | None = Query(None, ge=1, le=1000),
        device_event_ring: Any = Depends(get_device_event_ring),
    ) -> ApiResponse[dict[str, Any]]:
        # This reads the unified DeviceEventRing
        # filtered to REPORTED_CHANGE — a different ring from the one behind
        # ``/observability/traffic``, which is why that route does not cover it.
        return envelope(diag_handlers.handle_buffer(device_event_ring, limit=limit))

    @router.get("/stats")
    async def stats(
        device_event_ring: Any = Depends(get_device_event_ring),
        mesh_service: Any = Depends(get_mesh_service),
    ) -> ApiResponse[dict[str, Any]]:
        # Not the same thing as ``/observability/stats``: that is a paginated
        # per-node histogram, this is a ``{buffer, mesh}`` scalar snapshot.
        # Same word, different command — measured, not assumed.
        return envelope(diag_handlers.handle_stats(device_event_ring, mesh_service))

    @router.get("/poll-trace")
    async def poll_trace(
        limit: int | None = Query(None, ge=1, le=1000),
        poll_tracer: Any = Depends(get_poll_tracer),
    ) -> ApiResponse[dict[str, Any]]:
        return envelope(diag_handlers.handle_poll_trace(poll_tracer, limit=limit))

    # ── Transport internals ──

    @router.get("/coap-context")
    async def coap_context(
        mesh_service: Any = Depends(get_mesh_service),
    ) -> ApiResponse[dict[str, Any]]:
        # The widest of the diagnostic routes: 11 keys here against the 2 that
        # ``/gateway/coap-resets`` serves. ``rcp_health``, ``stuck_nodes`` and
        # the fget payload monitor exist nowhere else in the system.
        return envelope(diag_handlers.handle_coap_context(mesh_service))

    @router.get("/health")
    async def health(
        mesh_service: Any = Depends(get_mesh_service),
        node_registry: Any = Depends(get_node_registry),
    ) -> ApiResponse[dict[str, Any]]:
        # ``/gateway/status`` is richer on metadata but carries no issue list;
        # ``issues`` and ``by_type`` — the per-type detection — are only here.
        return envelope(diag_handlers.handle_health(mesh_service, node_registry))

    # ── Firmware rollouts ──
    #
    # The rollout and command identifiers arrive as QUERY parameters, not path
    # segments, and they are the only diagnostic ids that are not MAC addresses.
    # The catalog template renders them through ``curl --data-urlencode``, which
    # percent-encodes the value; a path segment has no such escape hatch, so an
    # id carrying a space (the arg is only typed ``string``) would make curl
    # reject the URL outright — exit 3, no request, no diagnostic. Every MAC path
    # param above is safe because its catalog arg type pins it to hex and colons.

    @router.get("/rollouts")
    async def rollouts(
        rollout_coordinator: Any = Depends(get_rollout_coordinator),
    ) -> ApiResponse[dict[str, Any]]:
        # ``/firmware/rollouts`` serves live items only; ``history`` and
        # ``history_count`` are the reason this is a port and not a deletion.
        return envelope(diag_handlers.handle_rollouts(rollout_coordinator))

    @router.get("/rollout")
    async def rollout(
        rollout_id: str = Query(..., alias="id"),
        rollout_coordinator: Any = Depends(get_rollout_coordinator),
    ) -> ApiResponse[dict[str, Any]]:
        return envelope(diag_handlers.handle_rollout(rollout_coordinator, rollout_id))

    @router.get("/rollout-progress")
    async def rollout_progress(
        rollout_id: str = Query(..., alias="id"),
        device: str | None = Query(None),
        rollout_coordinator: Any = Depends(get_rollout_coordinator),
    ) -> ApiResponse[dict[str, Any]]:
        return envelope(
            diag_handlers.handle_rollout_progress(rollout_coordinator, rollout_id, rollout_progress_args(device))
        )

    @router.get("/rollout-events")
    async def rollout_events(
        rollout_id: str = Query(..., alias="id"),
        rollout_coordinator: Any = Depends(get_rollout_coordinator),
    ) -> ApiResponse[dict[str, Any]]:
        return envelope(diag_handlers.handle_rollout_events(rollout_coordinator, rollout_id))

    @router.get("/firmware-files")
    async def firmware_files(
        firmware_provider: Any = Depends(get_firmware_provider),
    ) -> ApiResponse[dict[str, Any]]:
        # Ported for one field: ``offset_at_84pct``, the diagnostic offset.
        # ``/firmware/available`` is otherwise a superset.
        return envelope(diag_handlers.handle_firmware_files(firmware_provider))

    # ── Commands ──

    @router.get("/command-log/{node_mac}")
    async def command_log(
        node_mac: str,
        mesh_service: Any = Depends(get_mesh_service),
    ) -> ApiResponse[dict[str, Any]]:
        # Lifecycle buckets (``in_flight`` / ``recently_synced`` / ``errors``)
        # over a 5-minute window — not the flat paginated list at
        # ``/devices/{id}/commands``.
        return envelope(diag_handlers.handle_command_log(mesh_service, node_mac))

    @router.get("/commands")
    async def commands(
        limit: int = Query(50, ge=1, le=1000),
        command_ring: Any = Depends(get_command_ring),
    ) -> ApiResponse[dict[str, Any]]:
        return envelope(diag_handlers.handle_commands(command_ring, commands_args(limit)))

    @router.get("/command-detail")
    async def command_detail(
        command_id: str = Query(..., alias="id"),
        command_ring: Any = Depends(get_command_ring),
        device_event_ring: Any = Depends(get_device_event_ring),
    ) -> ApiResponse[dict[str, Any]]:
        return envelope(diag_handlers.handle_command_detail(command_ring, device_event_ring, command_id))

    @router.get("/device-events/{node_mac}")
    async def device_events(
        node_mac: str,
        limit: int = Query(50, ge=1, le=1000),
        source_kind: str | None = Query(None),
        feature_set: str | None = Query(None),
        event_kind: str | None = Query(None),
        device_event_ring: Any = Depends(get_device_event_ring),
    ) -> ApiResponse[dict[str, Any]]:
        return envelope(
            diag_handlers.handle_device_events_ring(
                device_event_ring,
                node_mac,
                device_events_args(limit, source_kind, feature_set, event_kind),
            )
        )

    # ── Per-context diagnostic views ──

    @router.get("/alarms")
    async def alarms(
        view: Literal["active", "suppression", "config", "history", "all"] = Query("all"),
        node_id: str | None = Query(None),
        alarms_diag_views: Any = Depends(get_alarms_diag_views),
    ) -> ApiResponse[dict[str, Any]]:
        # ``suppression`` — the ack-suppression window — has no equivalent under
        # ``/alarms``. ``config`` and ``history`` need ``node_id``; the
        # handler returns its own ``{error}`` when it is missing.
        return envelope(diag_handlers.handle_alarms(alarms_diag_views, alarms_args(view, node_id)))

    @router.get("/alarm-counts")
    async def alarm_counts(
        alarms_diag_views: Any = Depends(get_alarms_diag_views),
    ) -> ApiResponse[dict[str, Any]]:
        # Its own route rather than a fifth ``view`` on ``/alarms`` because the
        # consumer is different in kind: the management sidecar's heartbeat reads this once a
        # minute and forwards two numbers to the cloud, while ``/alarms`` serves
        # a human and is free to change shape whenever a human needs more
        # detail. Sharing a route would couple the two.
        return envelope(diag_handlers.handle_alarm_counts(alarms_diag_views))

    # ── Fleet device counts ──

    @router.get("/device-counts")
    async def device_counts(
        monitoring_service: Any = Depends(get_monitoring_service),
        aggregates: Any = Depends(get_fleet_aggregate_service),
    ) -> ApiResponse[dict[str, Any]]:
        # The management sidecar's heartbeat forwards these two numbers to the cloud as the
        # site's node counts. They are the overview page's "Devices Online"
        # tile, read through the same memo slot, so the cloud roster and the
        # gateway dashboard show one number rather than two that usually
        # agree. ``/stats`` is not a substitute: it counts the mesh layer's
        # in-memory discovered nodes, which start empty after every restart and
        # include devices an operator has parked.
        return envelope(get_device_counts_query(monitoring_service=monitoring_service, aggregates=aggregates))

    # ── Running software version ──

    @router.get("/version")
    async def version() -> ApiResponse[dict[str, Any]]:
        # The value ``/api/v1/system/version`` serves, on a lane the management sidecar can
        # reach: that route needs a session, and the sidecar holds none. The
        # heartbeat sends it to the cloud beside the image digest it reads
        # from Docker, so a build can be named even when its image cannot.
        return envelope({"version": get_settings().SW_VERSION})

    # ── Mesh verdict inputs ──

    @router.get("/mesh-health-inputs")
    async def mesh_health_inputs(
        mesh_service: Any = Depends(get_mesh_service),
        radios: Any = Depends(get_radios),
        node_registry: Any = Depends(get_node_registry),
    ) -> ApiResponse[dict[str, Any]]:
        # The management sidecar's heartbeat forwards these to the cloud, which grades each
        # radio's mesh with its own copy of ``build_mesh_health`` so its fleet
        # view shows what the gateway's mesh cards show. They are gathered by
        # the function ``/api/v1/gateway/status`` grades the cards from, so
        # the two cannot describe different meshes. ``mesh_service`` is the
        # same app-state object the status route resolves as its gateway
        # service. The RCP and fget monitors are not passed: they only fill
        # fields this payload does not carry.
        return envelope(
            collect_mesh_health_inputs(
                gateway_instance=radios,
                gateway_service=mesh_service,
                node_registry=node_registry,
            ).as_wire()
        )

    # ── Live node CLI ──
    #
    # The one command that leaves the process: a single CoAP ``cmd`` RPC to a
    # live node. It is a port *with a threat model*, not a convenience — the
    # handler's bare-verb allowlist is the read-only safety choke point, and
    # ``POST /nodes/{id}/cmd`` has no equivalent control.
    #
    # The ``Literal`` is a second, structural gate: FastAPI 422s an unlisted
    # verb before any handler code runs, and a path segment cannot carry the
    # whitespace that a smuggled subcommand needs. The allowlist is still
    # enforced downstream — belt and braces, since the handler can be called
    # without this route. ``test_node_cli_literal_matches_allowlist``
    # fails if the two ever diverge.

    @router.get("/node-cli/{query}")
    async def node_cli(
        query: str,
        verb: Literal["events", "nb", "net", "sys", "utc", "wisun"] = Query(...),
        mesh_service: Any = Depends(get_mesh_service),
        store: Any = Depends(get_store),
    ) -> ApiResponse[dict[str, Any]]:
        return envelope(await diag_handlers.handle_node_cli(mesh_service, verb, query, store))

    _ = (
        errors,
        error_stats,
        error_rate,
        poll_errors,
        udp6_context,
        ondemand,
        device_events_all,
        device_events_stats,
        commission_trace,
        vm_cache,
        read_path,
        services,
        twins,
        twin,
        twin_sync,
        twin_sync_all,
        buffer,
        stats,
        poll_trace,
        coap_context,
        health,
        rollouts,
        rollout,
        rollout_progress,
        rollout_events,
        firmware_files,
        command_log,
        commands,
        command_detail,
        device_events,
        alarms,
        alarm_counts,
        device_counts,
        mesh_health_inputs,
        node_cli,
    )


# ── The remote (owner) lane ──────────────────────────────────────────────────
#
# Gated on the router, not per-handler, so a route added later cannot forget
# the dependency. The owner role is what makes the diag reads safe to expose
# off-host at all: the socket had no auth, which is precisely why it could only
# ever be reached from inside the container.
#
# Owner, uniformly, and declared on the router rather than in
# ``register_diag_routes``: the loopback lane registers the same bodies behind
# ``require_loopback`` and holds no credential, so a role on a route decorator
# would lock gw-mgmt out. Owner rather than viewer for the reads because the
# lane is the gateway's internals surface (the error store, service registry,
# raw twins, ``node-cli``'s live RPC to a node), which the role rules put under
# diagnostics, the owner's alone.


router = APIRouter(
    prefix="/api/v1/diag",
    tags=["Diagnostics"],
    include_in_schema=False,
    dependencies=[min_role(Role.OWNER)],
)

register_diag_routes(router)
