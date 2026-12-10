# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Diagnostic collaborators resolved from ``app.state``.

Backs the two diagnostic routers — ``/api/v1/diag`` (admin) and
``/api/internal/diag`` (loopback) — which serve the
``core.observability.use_cases.diag_handlers`` functions. Both routers share these factories, so a
collaborator that is missing degrades identically on both lanes: a 503
naming the attribute, rather than an ``AttributeError`` at handler depth.

Only the collaborators that have no factory elsewhere live here. The
rest are reused as-is: ``mesh_service_deps.get_mesh_service``,
``device_event_ring_deps.get_device_event_ring``,
``event_log_deps.get_device_event_log``,
``device_registry_deps.get_node_registry`` and
``infrastructure.store.dependencies.get_store``.

Every collaborator here is nullable at runtime by construction — the
composition root builds each inside a ``try`` or an ``if`` and leaves
``None`` behind on a degraded start (``app.py:_init_diagnostics`` returns
``None, None`` when diagnostics fail to initialize). ``_resolve_from_state``
turning that into a 503 is the intended behavior: a gateway whose poll
tracer never came up should say so, not serve an empty trace that reads as
"no failures".
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from fastapi import Request  # noqa: TC002

from src.api.dependencies._resolver import _resolve_from_state
from src.core.alarms.use_cases.queries.alarms_diag_views import AlarmsDiagViews
from src.core.devices.use_cases.queries.vm_cache_diag_views import VmCacheDiagViews
from src.core.observability.use_cases.poll_tracer import PollTracer
from src.core.shared.health import HealthRegistry
from src.infrastructure.errors import ApiError, ErrorStore

if TYPE_CHECKING:
    from collections.abc import Callable


def get_error_store(request: Request) -> ErrorStore:
    """Resolve the ring-buffer error store backing ``errors`` / ``error-stats`` / ``error-rate``.

    Typed as the concrete ``ErrorStore`` rather than ``ErrorStorePort``: the
    port is a ``Protocol``, and ``_resolve_from_state`` declares
    ``type_: type[T]``, which mypy rejects for a protocol
    (``[type-abstract]`` — see the standing error at
    ``sync_event_port_deps.py:17``). ``_resolver`` already imports from
    ``src.infrastructure.errors``, so naming the concrete class adds no new
    import surface, and the handlers take ``Any`` either way.

    Distinct from the module-level ``infrastructure.errors.get_error_store``
    singleton accessor: this one reads ``app.state`` so an unwired gateway
    answers 503 instead of handing back a store nobody populated.
    """
    return _resolve_from_state(request, "error_store", ErrorStore)


def get_poll_tracer(request: Request) -> PollTracer:
    """Resolve the CoAP poll tracer backing ``poll-trace`` and ``commission-trace``.

    Published on ``app.state`` by the lifespan.
    """
    return _resolve_from_state(request, "poll_tracer", PollTracer)


def get_health_registry(request: Request) -> HealthRegistry:
    """Resolve the component health registry backing ``health-components``.

    Built in the composition root beside the error store, and populated by
    both routes in: a pack's service pushes its own rows as it runs, while
    ``cloud-link`` and ``mesh.rcp`` are supplier rows the registry reads when
    this endpoint is called.
    """
    return _resolve_from_state(request, "health_registry", HealthRegistry)


def get_vm_cache_diag_views(request: Request) -> VmCacheDiagViews:
    """Resolve the view-model-cache diagnostic views backing ``vm-cache``.

    Read from ``app.state``, never rebuilt here. The ``GatewayContextService``
    inside it is assembled in the composition root from the fleet-wide context
    the packs give (``PackServices.view_context``); one rebuilt here without
    it leaves the rebuilt view model's context-derived fields blank and
    produces false positives in ``rebuild_diff.changed``.
    """
    return _resolve_from_state(request, "vm_cache_diag_views", VmCacheDiagViews)


def get_service_registry(request: Request) -> Any:
    """Resolve the startup ``ServiceRegistry`` backing ``services``.

    ``Any``-typed on purpose: ``ServiceRegistry`` is defined in the
    composition root (``src/app.py``), so importing it from a dependency
    module closes an import cycle. ``_resolve_from_state`` uses ``type_``
    only for a ``cast()`` with no runtime check, so ``object`` carries the
    same guarantee here as the real class would.
    """
    return _resolve_from_state(request, "service_registry", object)


def get_radios(request: Request) -> Any:
    """Resolve the gateway's radios and their RCP health (the ``Gateway`` status object).

    Its own resolver rather than ``gateway_deps.get_gateway_instance``: that
    module also builds the settings service, whose persistence imports the
    diag router must not reach. ``object`` for the reason given in
    ``get_service_registry``.
    """
    return _resolve_from_state(request, "gateway_instance", object)


# ── Per-context diagnostic views ─────────────────────────────────────────────
#
# Each is assembled in its own bounded context and published on ``app.state``,
# so both HTTP lanes can serve their commands.


def get_alarms_diag_views(request: Request) -> AlarmsDiagViews:
    """Resolve the alarm views backing ``alarms``.

    Carries the ack-suppression window and effective per-node thresholds,
    neither of which ``/api/v1/alarms`` exposes.
    """
    return _resolve_from_state(request, "alarms_diag_views", AlarmsDiagViews)


def pack_diag_handler(name: str) -> Callable[[Request], Callable[..., Any]]:
    """A dependency that resolves the diagnostic handler a composed pack registered as *name*.

    Packs contribute the bodies of their diagnostic commands through
    ``PackRegistration.diag_handlers``; the routes that serve them look the body
    up on the composed app at request time, so the core names neither the pack
    nor the module that implements the command. An app that composed no pack
    with the command answers 503 naming it, the same as an unwired collaborator.
    """

    def resolve(request: Request) -> Callable[..., Any]:
        packs = _resolve_from_state(request, "product_packs", list)
        for pack in packs:
            handler = pack.diag_handlers.get(name)
            if handler is not None:
                return handler  # type: ignore[no-any-return]
        raise ApiError(
            status=503,
            title="Service Unavailable",
            detail=f"No composed pack provides the diagnostic command '{name}'",
            type_uri="urn:problem-type:service-unavailable",
        )

    return resolve


def get_rollout_coordinator(request: Request) -> Any:
    """Resolve the firmware rollout coordinator backing the ``rollout*`` commands.

    ``Any``-typed for the same reason as ``get_service_registry``: the concrete
    class sits behind an optional-import chain in the composition root.
    """
    return _resolve_from_state(request, "rollout_coordinator", object)


def get_firmware_provider(request: Request) -> Any:
    """Resolve the firmware provider backing ``firmware-files``."""
    return _resolve_from_state(request, "firmware_provider", object)


def get_command_ring(request: Request) -> Any:
    """Resolve the command ring backing ``commands`` / ``command-detail``."""
    return _resolve_from_state(request, "command_ring", object)
