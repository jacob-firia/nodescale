# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Grade one mesh's ``/diag/mesh-health-inputs`` inputs the way an off-box reader must.

The route exists so a reader that holds only each mesh's eleven inputs — the
cloud, via the management sidecar's heartbeat — can reproduce the gateway's own card for
that mesh. Tests prove that by rebuilding ``build_mesh_health``'s arguments
from the inputs alone and comparing the verdict with the one the gateway
graded itself.

Only the eleven inputs are used. Everything else ``CoapContextStatus``
requires is filled with its quiet value, and stall cycles and RCP faults are
left out: they add lines to ``issues`` but never move the verdict, headline,
detail or action, which are the four a mirror has to reproduce.
"""

from __future__ import annotations

from typing import Any

from src.core.gateway.rules.build_mesh_health import build_mesh_health
from src.core.gateway.use_cases.schemas.gateway_schemas import CoapContextStatus, MeshHealthSummary

WIRE_KEYS = frozenset(
    {
        "registered",
        "online",
        "expected_down",
        "poll_success_pct",
        "poller_health",
        "no_route_to_mesh",
        "tx_wedge_active",
        "reset_in_progress",
        "reset_count_24h",
        "reset_downtime_ms_24h",
        "last_reset_trigger",
    }
)

# The four fields of the verdict a mirror of ``build_mesh_health`` can and must
# reproduce from the wire. ``issues`` is excluded: it itemises inputs the wire
# deliberately does not carry.
GRADED_FIELDS = ("verdict", "headline", "detail", "action")


def grade_wire(wire: dict[str, Any]) -> MeshHealthSummary:
    """``build_mesh_health`` over nothing but one mesh's wire inputs."""
    assert set(wire) == WIRE_KEYS, sorted(set(wire) ^ WIRE_KEYS)
    context = CoapContextStatus(
        reset_count=0,
        reset_count24h=wire["reset_count_24h"],
        last_reset_at=None,
        last_reset_trigger=wire["last_reset_trigger"],
        reset_in_progress=wire["reset_in_progress"],
        reset_downtime_ms24h=wire["reset_downtime_ms_24h"],
    )
    return build_mesh_health(
        online_node_count=wire["online"],
        registered_node_count=wire["registered"],
        expected_down_count=wire["expected_down"],
        poll_success_rate_pct=wire["poll_success_pct"],
        poller_health=wire["poller_health"],
        no_route_to_mesh=wire["no_route_to_mesh"],
        tx_wedge_active=wire["tx_wedge_active"],
        coap_context=context,
    )


def graded(summary: Any) -> dict[str, Any]:
    """The reproducible part of a verdict, from a model or its camelCase JSON."""
    if isinstance(summary, dict):
        return {field: summary[field] for field in GRADED_FIELDS}
    return {field: getattr(summary, field) for field in GRADED_FIELDS}
