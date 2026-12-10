# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Mesh health verdict — the operator-facing reading of one mesh's state.

Pure rule. Takes one mesh's already-derived status numbers (the same ones
``compute_gateway_status`` has assembled by the time it calls here) and
produces the sentence an operator can act on, plus the itemised reasoning
behind it. A gateway with a mesh on each of two radios grades each mesh by
itself; there is no verdict over both. The CoAP context reset is the one
input every mesh shares, because every mesh is polled over the one socket.

Why this lives in the gateway context rather than reusing the diag socket's
``handle_health``: that handler consumes raw ``MeshService`` node objects and
belongs to ``src.core.observability``, which the ``context_isolation``
import-linter contract forbids the gateway context from importing. The two
also answer different questions — ``handle_health`` is a developer's fleet
dump over a Unix socket; this is the dashboard's one-line verdict. Sharing
inputs rather than code keeps both honest.

Presentation lives here: the backend owns display strings. The
frontend renders ``headline`` / ``detail`` / ``action`` verbatim and maps
``verdict`` to colour and icon — nothing more.
"""

from __future__ import annotations

from typing import Optional

from src.core.gateway.use_cases.schemas.gateway_schemas import (
    CoapContextStatus,
    MeshHealthSummary,
)
from src.core.shared.device_noun import DEVICE_NOUN

# Share of active devices that must answer for each colour of the badge. The
# same cut-offs grade the dashboard's fleet poll dot and both bars on the mesh
# card, so every mesh indicator on the site means the same thing by "green".
# They are chosen, not measured, which is why they are
# named constants: moving them is a product decision. Every other surface
# reads them from gateway/mesh-condition/src/mesh-condition.json, which the
# gateway image does not ship, so this copy stays -- and
# tests/unit/core/gateway/test_mesh_condition_parity.py fails until the two
# agree, as does the package's own test.
REACHABLE_GREEN_ABOVE_PCT = 90.0
REACHABLE_YELLOW_ABOVE_PCT = 60.0

# Poll success at or below this is listed as an issue. It is the green
# cut-off, so the issue line appears exactly when the card's poll-success bar
# stops being green.
POLL_SUCCESS_WARN_PCT = REACHABLE_GREEN_ABOVE_PCT

# Resets in the rolling 24h window at or above this read as a recurring
# instability rather than an isolated blip. Kept equal to
# resetsUnstable24h in mesh-condition.json by the same parity tests.
RESET_COUNT_UNSTABLE = 3

# What each reset trigger means, and what to do about it. Keys are the exact
# values MeshGateway can record (see CoapContextStatus.last_reset_trigger).
_TRIGGER_COPY: dict[str, tuple[str, str]] = {
    "recvq_stall": (
        "the gateway's socket reader stopped draining, so the mesh transport was rebuilt",
        "Check the RCP module and the wsbrd container.",
    ),
    "recvq_growth": (
        "a node's transport error left the gateway's socket reader stalled, so the mesh transport was rebuilt",
        "Check the RCP module and the wsbrd container.",
    ),
    "unknown": (
        "the gateway rebuilt its mesh transport for an unrecorded reason",
        "Watch for a repeat; check the gateway logs if it recurs.",
    ),
}

_NO_ROUTE_HEADLINE = "The gateway has no route to the mesh: every node polled failed with no route to host."
_NO_ROUTE_DETAIL = "Nothing is being monitored while this persists, and rebuilding the gateway's socket will not help."
_NO_ROUTE_ACTION = (
    "Check the radio co-processor and the border router (wsbrd): the mesh interface or its route is gone."
)

_TX_WEDGE_HEADLINE = "The border router has stopped transmitting — the mesh cannot recover on its own."
_TX_WEDGE_ACTION = "Restart the border router (wsbrd). A context reset will not clear a TX wedge."


def _reachability(
    online: int,
    registered: int,
    expected_down: int,
) -> tuple[int, str | None]:
    """Unreachable count excluding planned downtime, plus an issue line.

    A node inside a gateway-initiated reboot or OTA window is *expected* to be
    silent, so it must not read as a fault. Clamped at zero because the two
    counters are sampled independently and can briefly disagree.
    """
    unreachable = max(0, registered - online - expected_down)
    if unreachable == 0:
        return 0, None
    return unreachable, f"{unreachable} of {registered} {DEVICE_NOUN.plural} unreachable"


def _reset_phrase(reset_count24h: int) -> str:
    """Reset count with its rate, because a bare count has no denominator."""
    if reset_count24h <= 1:
        return f"{reset_count24h} transport reset in 24h"
    minutes = round(24 * 60 / reset_count24h)
    return f"{reset_count24h} transport resets in 24h — about one every {minutes} min"


def _downtime_phrase(downtime_ms: int) -> str | None:
    """Measured polling time lost to resets, or None when nothing was lost.

    Sourced from the reset log's own ``durationMs`` — measured, not modelled.
    """
    if downtime_ms <= 0:
        return None
    seconds = downtime_ms / 1000
    if seconds < 90:
        return f"about {round(seconds)}s of polling lost in 24h"
    return f"about {round(seconds / 60)} min of polling lost in 24h"


def _collect_issues(
    *,
    reach_issue: str | None,
    expected_down_count: int,
    poll_success_rate_pct: Optional[float],
    no_route_to_mesh: bool,
    tx_wedge_active: bool,
    stall_cycles: int,
    rcp_fatal_count_24h: int,
    coap_context: Optional[CoapContextStatus],
) -> list[str]:
    """Itemise every finding behind the verdict, most operator-relevant first."""
    issues: list[str] = []
    if no_route_to_mesh:
        issues.append("No route to the mesh")
    if reach_issue:
        issues.append(reach_issue)
    if expected_down_count > 0:
        issues.append(f"{expected_down_count} expected down (reboot or firmware install)")
    if poll_success_rate_pct is not None and poll_success_rate_pct <= POLL_SUCCESS_WARN_PCT:
        issues.append(f"Poll success {poll_success_rate_pct:.1f}%")
    if coap_context is not None and coap_context.reset_count24h > 0:
        issues.append(_reset_phrase(coap_context.reset_count24h))
    if stall_cycles >= 1:
        issues.append(f"Stalled {stall_cycles} poll cycle{'s' if stall_cycles != 1 else ''} with no answer")
    if rcp_fatal_count_24h > 0:
        issues.append(f"Radio co-processor crashed {rcp_fatal_count_24h} times in 24h")
    if tx_wedge_active:
        issues.append("Border router transmitter stalled")
    return issues


def build_mesh_health(
    *,
    online_node_count: int,
    registered_node_count: int,
    expected_down_count: int,
    poll_success_rate_pct: Optional[float],
    poller_health: str,
    no_route_to_mesh: bool,
    tx_wedge_active: bool,
    coap_context: Optional[CoapContextStatus],
    stall_cycles: int = 0,
    rcp_fatal_count_24h: int = 0,
) -> MeshHealthSummary:
    """Roll one mesh's state up into a verdict, a sentence, and the reasoning.

    Args:
        online_node_count: The mesh's nodes currently answering polls.
        registered_node_count: The nodes registered on the mesh.
        expected_down_count: Of those, the nodes inside a gateway-initiated down window.
        poll_success_rate_pct: The mesh's poll success, or None with no data.
        poller_health: The mesh's poller verdict — ``ok`` / ``down`` / ``unknown``.
        no_route_to_mesh: The gateway has lost its route to the mesh.
        tx_wedge_active: The mesh's border router has stopped transmitting.
        coap_context: The shared CoAP context's reset state, or None when the
            mesh service never started.
        stall_cycles: Consecutive cycles in which none of the mesh's nodes
            answered. Listed as an issue only.
        rcp_fatal_count_24h: The radio's RCP crashes in 24 h. Listed as an issue only.
    """
    if registered_node_count == 0:
        return MeshHealthSummary(
            verdict="unknown",
            headline="No nodes have registered with this gateway yet.",
            detail=None,
            action="Confirm the border router is running and nodes are powered.",
            issues=[],
        )

    unreachable, reach_issue = _reachability(online_node_count, registered_node_count, expected_down_count)
    issues = _collect_issues(
        reach_issue=reach_issue,
        expected_down_count=expected_down_count,
        poll_success_rate_pct=poll_success_rate_pct,
        no_route_to_mesh=no_route_to_mesh,
        tx_wedge_active=tx_wedge_active,
        stall_cycles=stall_cycles,
        rcp_fatal_count_24h=rcp_fatal_count_24h,
        coap_context=coap_context,
    )

    resets24h = coap_context.reset_count24h if coap_context else 0
    reset_in_progress = coap_context.reset_in_progress if coap_context else False
    downtime_ms = coap_context.reset_downtime_ms24h if coap_context else 0

    # --- Verdict, most severe first -------------------------------------
    # No route to the mesh outranks everything: the host has lost its path to
    # the mesh, so no node can answer and nothing the gateway does to its
    # socket will bring one back.
    if no_route_to_mesh:
        return MeshHealthSummary(
            verdict="down",
            headline=_NO_ROUTE_HEADLINE,
            detail=_NO_ROUTE_DETAIL,
            action=_NO_ROUTE_ACTION,
            issues=issues,
        )

    # A TX wedge is the other state the gateway cannot fix by itself, so it
    # must never be reported as self-healing.
    if tx_wedge_active:
        return MeshHealthSummary(
            verdict="down",
            headline=_TX_WEDGE_HEADLINE,
            detail=_downtime_phrase(downtime_ms),
            action=_TX_WEDGE_ACTION,
            issues=issues,
        )

    # The zero-online disjunct is deliberately skipped while poller health is
    # "unknown". Devices known from a previous run exist in the registry from
    # the moment the gateway boots, so "nobody is online" is the normal state
    # for the first poll cycle after a restart -- and announcing an outage
    # every startup trains operators to ignore the card.
    if poller_health == "down" or (online_node_count == 0 and poller_health != "unknown"):
        return MeshHealthSummary(
            verdict="down",
            headline=f"No node has answered a poll — all {registered_node_count} {DEVICE_NOUN.plural} are silent.",
            detail="Nothing is being monitored while this persists.",
            action="Check the border router, the antenna feed, and site power.",
            issues=issues,
        )

    if reset_in_progress:
        return MeshHealthSummary(
            verdict="unstable",
            headline="The gateway is rebuilding its mesh transport right now.",
            detail="Polls will resume within a few seconds.",
            action=None,
            issues=issues,
        )

    if resets24h >= RESET_COUNT_UNSTABLE:
        cause, action = _TRIGGER_COPY.get(
            (coap_context.last_reset_trigger or "unknown") if coap_context else "unknown",
            _TRIGGER_COPY["unknown"],
        )
        downtime = _downtime_phrase(downtime_ms)
        detail = f"Most recently, {cause}."
        if downtime:
            detail = f"{detail} That is {downtime} — the fleet recovers on its own, but the cause is not fixed."
        return MeshHealthSummary(
            verdict="unstable",
            headline=f"The mesh transport keeps restarting itself — {_reset_phrase(resets24h)}.",
            detail=detail,
            action=action,
            issues=issues,
        )

    # From here on the badge is reachability alone: the share of active devices
    # answering, graded with the same cut-offs as the fleet poll dot. Resets,
    # stalls, low poll success and RCP faults below the thresholds above do
    # not colour it -- each still appears in `issues`, and the card shows
    # resets and stalls as their own metric. Turning the card yellow for a
    # single silent device would make 198 of 200 answering read the same as 100
    # of 200. Expected-down devices are planned silence and leave the
    # denominator.
    active = max(0, registered_node_count - expected_down_count)
    reachable_pct = (online_node_count / active) * 100 if active > 0 else 100.0
    if reachable_pct <= REACHABLE_YELLOW_ABOVE_PCT:
        verdict = "degraded"
    elif reachable_pct <= REACHABLE_GREEN_ABOVE_PCT:
        verdict = "fair"
    else:
        verdict = "ok"

    if unreachable > 0:
        # No action line: the whole card already links to Observability, so
        # telling the operator to go there is a restatement of the click they
        # are looking at. The itemised issues carry the "which devices and why".
        return MeshHealthSummary(
            verdict=verdict,
            headline=f"{unreachable} of {registered_node_count} {DEVICE_NOUN.plural} are not answering.",
            detail=None,
            action=None,
            issues=issues,
        )

    headline = (
        f"All {registered_node_count} {DEVICE_NOUN.plural} reachable."
        if expected_down_count == 0
        else f"All {registered_node_count - expected_down_count} active {DEVICE_NOUN.plural} reachable."
    )
    return MeshHealthSummary(
        verdict=verdict,
        headline=headline,
        detail=None,
        action=None,
        issues=issues,
    )
