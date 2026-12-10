# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Read-only diagnostic query handlers.

Pure functions that take service references and return serializable dicts.
All handlers are read-only except ``handle_cancel_command``, which routes an
operator cancel through CommandService (the same path as
``DELETE /api/v1/commands/{id}``). Otherwise: no side effects, no mutations,
no disk I/O.
"""

import contextlib
import time
from collections.abc import Callable
from dataclasses import asdict
from datetime import datetime
from enum import Enum
from typing import Any, Optional, cast

from src.core.devices.node_queries import get_commissioned
from src.core.devices.rules.device_type_helpers import derive_device_type
from src.core.firmware.rules.library_kinds import library_processors
from src.core.gateway.rules.build_mesh_health import REACHABLE_GREEN_ABOVE_PCT, REACHABLE_YELLOW_ABOVE_PCT
from src.core.shared import read_path_meter
from src.core.shared.clock import epoch
from src.mesh.transport_health import CoapTransportSnapshot, Udp6ListenerSnapshot

# Optional monitor singletons set from app.py after construction.
_rcp_health_monitor: Optional[Any] = None
_fget_payload_monitor: Optional[Any] = None


def set_rcp_health_monitor(monitor: Any) -> None:
    """Register the RCPHealthMonitor for use by handle_coap_context."""
    global _rcp_health_monitor
    _rcp_health_monitor = monitor


def set_fget_payload_monitor(monitor: Any) -> None:
    """Register the FgetPayloadMonitor for use by handle_coap_context."""
    global _fget_payload_monitor
    _fget_payload_monitor = monitor


def _json_safe_params(value: Any) -> Any:
    """Recursively convert command parameters to JSON-native types.

    ``json.dumps(result, default=str)`` (the diag socket serializer) does not
    fail on non-JSON types — it silently mangles them into useless ``str()``
    junk (a ``datetime`` becomes ``"2026-06-09 18:00:00+00:00"`` instead of
    ISO-8601). Command ``parameters`` can hold a ``scheduled_for: datetime``
    (FIRMWARE_ROLLOUT), so coerce here before serialization:

    - ``datetime`` -> ``.isoformat()``
    - ``set``/``frozenset`` -> sorted list (``key=repr`` for mixed-type safety)
    - ``tuple`` -> list
    - ``Enum`` -> ``.value``
    - ``dict``/``list`` -> recurse
    - everything else passes through unchanged.
    """
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, dict):
        return {k: _json_safe_params(v) for k, v in value.items()}
    if isinstance(value, set | frozenset):
        return [_json_safe_params(v) for v in sorted(value, key=repr)]
    if isinstance(value, list | tuple):
        return [_json_safe_params(v) for v in value]
    return value


def _format_age(unix_ts: float | None) -> str | None:
    """Format a Unix timestamp as a human-readable age string."""
    if unix_ts is None:
        return None
    elapsed = time.time() - unix_ts
    if elapsed < 60:
        return f"{elapsed:.0f}s ago"
    if elapsed < 3600:
        return f"{elapsed / 60:.1f}m ago"
    if elapsed < 86400:
        return f"{elapsed / 3600:.1f}h ago"
    return f"{elapsed / 86400:.1f}d ago"


def _diff_ack_state(node: Any) -> dict[str, Any]:
    """Acknowledgement-loop state for one node, for ``twin <node>``.

    The loop: the node stamps each response with a sequence, the gateway's next
    poll acknowledges it, and only then does the node clear what it was
    holding to re-send.

    Every field here is read off ``TransportNodeProxy``. None is sourced from
    the domain twin, and that is structural rather than incidental: the
    sequence is stripped at the transport layer precisely so it never reaches
    domain state, so the transport proxy is the only place it exists.

    What is deliberately absent is as important as what is here. There is no
    "why did this node send a full report" field: the interesting causes (boot,
    the retention-mask overflow redirect) live on the node, cannot be inferred
    gateway-side, and the gateway keeps no reboot detection that might guess
    at one. ``lastFullReadReason`` therefore covers only reads this gateway
    itself asked for. There is likewise no node-side "mask non-empty for N
    seconds"; ``pollsSinceAckAdvanced`` is this side of that same question, and
    is honest about being so.

    Reading it: a healthy node advances the sequence on every response, so
    ``pollsSinceAckAdvanced`` sits at 0 or 1. A sustained climb means responses
    are not landing — the node is holding its retention mask and re-sending.
    ``ackSupported: false`` means the node stamps no sequence at all, i.e. it
    runs firmware older than the acknowledgement loop; the poll args do not
    change either way.
    """
    last_advanced = node.last_ack_advanced_at
    last_full_read = node.last_full_read_at
    reference = epoch()
    return {
        "lastDecodedSeq": node.last_decoded_seq,
        "lastAckAdvancedAgeSec": (round(reference - last_advanced, 1) if last_advanced else None),
        "pollsSinceAckAdvanced": node.polls_since_ack_advanced,
        "ackSupported": node.ack_supported,
        "lastFullReadAgeSec": (round(reference - last_full_read, 1) if last_full_read else None),
        "lastFullReadReason": node.last_full_read_reason,
    }


def _ingest_state(node: Any) -> dict[str, Any]:
    """Ingestion health for one node, for ``twin <node>``.

    Separate from connectivity on purpose. "Online" answers *did the node
    reply*; these fields answer *did the reply become state*. The two can
    come apart: a node whose every response is discarded downstream stays
    online the whole time, because the success counter is reset the moment
    the radio answers, so a purely ingestion-side failure can never reach the
    offline threshold.

    Reading it: a healthy node shows ``consecutiveFailures: 0`` and a
    ``lastIngestedAgeSec`` near the poll interval. A climbing
    ``consecutiveFailures`` with a reason is an ingestion fault the poll loop
    caught. ``consecutiveFailures: 0`` with a ``lastIngestedAgeSec`` far past
    the poll interval is the quieter version of the same thing — ingestion
    that failed without raising — so read both, never just the counter.
    ``lastFailureReason`` survives recovery so the last fault stays visible.
    """
    last_failure = node.last_ingest_failure_at
    last_ingested = node.last_ingested_at
    reference = epoch()
    return {
        "consecutiveFailures": node.consecutive_ingest_failures,
        "lastFailureAgeSec": (round(reference - last_failure, 1) if last_failure else None),
        "lastFailureReason": node.last_ingest_failure_reason,
        "lastIngestedAgeSec": (round(reference - last_ingested, 1) if last_ingested else None),
    }


def _classify_device_type(feature_names: list[str]) -> str:
    """Classify device type from feature set names.

    Thin wrapper over the canonical ``derive_device_type`` rule, returning the
    string ``"unknown"`` (instead of ``None``) for diagnostic-output ergonomics.
    """
    return derive_device_type(feature_names) or "unknown"


def _enrich_node(store: Any, device_id: str) -> dict[str, Any]:
    """Look up NodeConfig by MAC address, return identity fields.

    Note: device kind (``env_sensor``, or a pack's kind) is **not**
    a field on ``NodeConfig`` — see the docstring on that record.
    Kind is derived in memory from the live ``Node.feature_set_names`` via
    ``derive_device_type``.  Callers that need ``device_type`` compute it
    at the call site (see ``handle_twins`` / ``handle_twin`` / ``handle_health``).
    """
    if store is None:
        return {}
    from src.core.devices.records import NodeConfig

    configs = store.query(NodeConfig, lambda c: c.device_id == device_id)
    if not configs:
        return {}
    config = configs[0]
    return {
        "name": config.name,
        "node_id": config.node_id,
        # The device's answer, not the record's — diag has to agree with every
        # other surface, and it is the surface a person reaches for precisely
        # when the two might not.
        "is_commissioned": get_commissioned(store, config.node_id),
    }


def handle_twins(
    mesh_service: Any,
    store: Any,
    node_registry: Any = None,
    limit: int | None = None,
) -> dict[str, Any]:
    """Summary of all discovered nodes (for 'twins' command).

    Resolves feature-set names through ``node_registry`` (the canonical
    domain ``NodeRegistry``) because ``TransportNodeProxy`` carries no
    ``feature_sets`` attribute. Falls back to an empty list if no registry
    is supplied or the MAC is unknown, so a caller that passes only the
    first two arguments still gets an answer.

    ``limit`` bounds a large roster so the caller gets a readable slice; it is
    not a transport cap. ``None`` —
    the default, no-limit sentinel — returns every node. A positive ``limit`` keeps the
    **newest-registered** ``limit`` nodes: the roster is ordered by
    ``initial_registration_time`` ascending (newest-registered last) and the
    tail is kept, so the most recently joined / rebooted nodes — the ones
    usually under investigation on a churning fleet — survive the cap, and
    nodes with no registration time sort oldest (dropped first). ``limit=0``
    returns zero rows (distinct from ``None``); a ``limit`` larger than the
    roster returns all nodes.
    """
    if mesh_service is None:
        return {"error": "MeshService not initialized"}
    nodes = mesh_service.get_discovered_nodes()
    if limit is not None:
        # Order newest-registered last, then take the tail of length `limit`.
        # ``[len - limit:]`` yields [] for limit=0 (unlike ``[-0:]``, which is
        # the whole list) and clamps to the full roster once limit >= len.
        ordered = sorted(nodes, key=lambda n: n.initial_registration_time or 0)
        nodes = ordered[len(ordered) - limit :]
    result = {}
    for node in nodes:
        domain_node = node_registry.get(node.mac) if node_registry is not None else None
        features = list(domain_node.feature_set_names) if domain_node is not None else []
        identity = _enrich_node(store, node.mac)
        result[node.mac] = {
            "uri": node.uri,
            "mesh": node.mesh_id,
            "link_mac": node.link_mac,
            "status": node.status.value,
            "features": features,
            "name": identity.get("name"),
            "device_type": _classify_device_type(features),
            "is_commissioned": identity.get("is_commissioned"),
            "polls": node.poll_count,
            "responses": node.response_count,
            "failed": node.failed_polls,
            "last_response": _format_age(node.last_response_time),
            "last_poll": _format_age(node.last_poll_attempt or None),
            "registered": _format_age(node.initial_registration_time),
        }
    return {"nodes": result, "count": len(result)}


def handle_twin(mesh_service: Any, query: str, store: Any, node_registry: Any = None) -> dict[str, Any]:
    """Full digital twin state for one node (for 'twin <name_or_mac>' command).

    Resolves the node's ``device_type`` via ``node_registry`` so the
    response keeps parity with ``handle_twins`` and ``handle_health``.
    Falls back to ``"unknown"`` when no registry is supplied or the node
    has not yet polled — same fallback semantics as the other handlers.

    A MAC may be the device id or a link MAC (a node on Thread is reached
    through its coprocessor); either finds the device, and ``links`` lists every
    link it has registered from (``src/mesh/device_links.py``).
    """
    if mesh_service is None:
        return {"error": "MeshService not initialized"}
    nodes = mesh_service.get_discovered_nodes()

    # Resolve: if query contains ':', treat as MAC; otherwise look up by name
    if ":" in query:
        target_mac = query
    else:
        if store is None:
            return {"error": f"cannot resolve name '{query}' (store unavailable)"}
        from src.core.devices.records import NodeConfig

        configs = store.query(NodeConfig, lambda c: c.name == query)
        if not configs:
            return {"error": f"no node named '{query}' found"}
        target_mac = configs[0].device_id

    by_link = next((node.mac for node in nodes if node.link_mac == target_mac), None)
    if by_link is not None and all(node.mac != target_mac for node in nodes):
        target_mac = by_link

    for node in nodes:
        if node.mac == target_mac:
            state = cast(dict[str, Any], node.get_state())
            identity = _enrich_node(store, target_mac)
            domain_node = node_registry.get(target_mac) if node_registry is not None else None
            features = list(domain_node.feature_set_names) if domain_node is not None else []
            # The accumulated feature data lives on the domain Node, not on
            # TransportNodeProxy.get_state(), which is {mac, uri} only. Source it
            # JSON-safe from the registry; falls back to {} for a caller that
            # passes no registry or an unknown MAC.
            feature_sets = node_registry.get_feature_data_snapshot(target_mac) if node_registry is not None else {}
            return {
                **state,
                **identity,
                "device_type": _classify_device_type(features),
                "diff_ack": _diff_ack_state(node),
                "ingest": _ingest_state(node),
                "mesh": node.mesh_id,
                "link_mac": node.link_mac,
                "links": [asdict(link) for link in mesh_service.device_links(target_mac)],
                "feature_sets": feature_sets,
            }
    return {"error": f"node {target_mac} not found on mesh"}


# ── Live node-CLI reads (frictionless governed diagnostics) ──
#
# The ONLY firmware-CLI verbs reachable as governed read-only LIVE node reads.
# Each is read-only at its BARE path; every destructive action these verbs
# carry on the firmware is gated behind an explicit subcommand — ``sys reboot``,
# ``events clear``, ``net clear``, ``utc clear``, ``wisun name <x>``,
# ``wisun disconnect`` (``nb`` carries none). Exposing only the bare verb and
# refusing any trailing subcommand keeps the read frictionless while making
# every destructive subcommand structurally unreachable: a diagnostic read
# must never be able to change or reset a node.
NODE_CLI_READ_VERBS: frozenset[str] = frozenset({"net", "nb", "wisun", "sys", "events", "utc"})


def _is_bare_read_verb(verb: str) -> bool:
    """True iff ``verb`` is a single bare token in the read-only allowlist.

    A trailing subcommand (e.g. ``"wisun disconnect"``) arrives here as one
    whitespace-joined token, so ANY whitespace — or an empty value — fails the
    check before the allowlist is even consulted. This is the server-side
    safety choke point for that read-only rule, mirroring how ``db-query`` is
    constrained to SELECT/WITH/PRAGMA gateway-side.
    """
    return bool(verb) and not any(ch.isspace() for ch in verb) and verb in NODE_CLI_READ_VERBS


async def handle_node_cli(
    mesh_service: Any,
    verb: str,
    query: str,
    store: Any = None,
) -> dict[str, Any]:
    """Issue ONE read-only firmware-CLI verb to a live node and return its text.

    The only diag handler that reaches a node's LIVE firmware CLI: it sends a
    single CoAP ``cmd`` RPC (via ``mesh_service.send_command``) and returns the
    raw firmware text. It accepts ONLY a bare, whitelisted verb
    (``net``/``nb``/``wisun``/``sys``/``events``/``utc``) and refuses anything
    carrying a trailing subcommand — so ``sys reboot``, ``events clear``,
    ``net clear``, ``utc clear``, ``wisun name <x>``, and ``wisun disconnect``
    can never be smuggled through. No CoAP is issued on any
    rejection: the verb is validated BEFORE the node is resolved or the RPC sent.

    ``query`` is a node address (the catalog passes a ``mac``-typed arg widened
    to EUI-48/EUI-64) or a node name, resolved exactly as
    ``handle_twin`` does.
    """
    if mesh_service is None:
        return {"error": "MeshService not initialized"}

    # ── Structural safety FIRST: a bare, whitelisted verb only. ──
    if not _is_bare_read_verb(verb):
        return {
            "error": f"refused node-CLI verb {verb!r}: only a bare read-only verb is permitted (no subcommand)",
            "allowed": sorted(NODE_CLI_READ_VERBS),
        }

    # Resolve name-or-MAC to a node address (mirrors handle_twin's resolver).
    if ":" in query:
        target_mac = query
    elif store is not None:
        from src.core.devices.records import NodeConfig

        configs = store.query(NodeConfig, lambda c: c.name == query)
        if not configs:
            return {"error": f"no node named '{query}' found"}
        target_mac = configs[0].device_id
    else:
        target_mac = query

    # Import the mesh-transport exceptions locally (mirrors send_command's own
    # pattern) and translate each to a structured error dict — the diag socket
    # serializes a dict, never a raised transport exception.
    from src.core.devices.exceptions.mesh_exceptions import (
        MeshCommandTimeoutError,
        MeshNodeNotFoundError,
        MeshNodeOfflineError,
        MeshNodeRpcError,
        MeshServiceUnavailableError,
        MeshTransportError,
        MeshTransportTransientError,
    )

    try:
        text = await mesh_service.send_command(target_mac, verb)
    except (
        MeshNodeNotFoundError,
        MeshNodeOfflineError,
        MeshServiceUnavailableError,
        MeshCommandTimeoutError,
        MeshNodeRpcError,
        MeshTransportError,
        MeshTransportTransientError,
    ) as exc:
        return {"mac": target_mac, "verb": verb, "error": f"{type(exc).__name__}: {exc}"}

    return {"mac": target_mac, "verb": verb, "response": text}


def handle_ondemand(mesh_service: Any, mac: str | None) -> dict[str, Any]:
    """Pending force-read (deadband-bypass) targets for a node ('ondemand' command).

    Reads the live ``OnDemandReadQueue`` (held on the mesh service) without
    draining it. With a ``mac``: returns that node's pending targets plus a
    ``hasPending`` flag. Without a ``mac``: returns the full per-MAC snapshot.
    Returns an explicit error dict when the queue is unconfigured (mirrors the
    force-read route's no-op when no queue is wired).
    """
    queue = getattr(mesh_service, "on_demand_read_queue", None)
    if queue is None:
        return {"error": "OnDemandReadQueue not configured"}

    snapshot = queue.snapshot()
    if mac is None:
        return {"queues": snapshot}

    pending = snapshot.get(mac, {})
    return {"mac": mac, "pending": pending, "hasPending": bool(pending)}


def handle_buffer(device_event_ring: Any, limit: Optional[int] = None) -> dict[str, Any]:
    """Recent decoded messages from the DeviceEventRing.

    The ring's ``REPORTED_CHANGE`` events, oldest first: ``messages`` is a
    list of ``{ts, node, data}`` dicts, with ``total_events`` (the events
    the ring holds) and ``buffer_capacity`` (how many it keeps).
    """
    if device_event_ring is None:
        return {"error": "device_event_ring not initialized"}
    from src.core.observability.use_cases.event_kind import EventKind

    events = device_event_ring.get_recent(
        limit=limit,
        event_kinds={EventKind.REPORTED_CHANGE},
    )
    # The ``buffer`` command presents oldest first; the ring returns newest
    # first, so reverse on the way out.
    messages = [
        {
            "ts": e.timestamp.isoformat(),
            "node": e.device_id,
            "data": {e.feature_set: e.value} if e.feature_set else e.value,
        }
        for e in reversed(events)
    ]
    ring_stats = device_event_ring.get_stats()
    return {
        "messages": messages,
        "total_events": ring_stats["total_events"],
        "buffer_capacity": ring_stats["capacity"],
    }


def _format_epoch(ts: float | None) -> str | None:
    from datetime import UTC

    return datetime.fromtimestamp(ts, tz=UTC).isoformat() if ts is not None else None


def handle_stats(device_event_ring: Any, mesh_service: Any) -> dict[str, Any]:
    """Combined diagnostic statistics (for 'stats' command).

    ``mesh`` counts every mesh's nodes; ``meshes`` is each mesh's own poll
    cadence and counts, in radio order.
    """
    if mesh_service is None:
        return {"error": "MeshService not initialized"}
    nodes = mesh_service.get_discovered_nodes()

    # Aggregate response metrics
    total_polls = sum(n.poll_count for n in nodes)
    total_responses = sum(n.response_count for n in nodes)
    success_rate = round(total_responses / total_polls * 100, 1) if total_polls > 0 else None

    # Find most recent response across all nodes
    response_times = [n.last_response_time for n in nodes if n.last_response_time]
    last_any_response = max(response_times) if response_times else None

    buffer_stats: dict[str, Any] = device_event_ring.get_stats() if device_event_ring is not None else {}
    return {
        "buffer": {
            "total_events": buffer_stats.get("total_events", 0),
            "buffer_capacity": buffer_stats.get("capacity", 0),
        },
        "mesh": {
            "node_count": len(nodes),
            "online_count": sum(1 for n in nodes if n.status.value == "online"),
            "last_any_response": _format_age(last_any_response),
            "total_polls": total_polls,
            "total_responses": total_responses,
            "success_rate_pct": success_rate,
        },
        "meshes": [
            {
                "mesh": report.mesh,
                "technology": report.technology,
                "node_count": report.registered,
                "online_count": report.online,
                "last_poll_cycle": _format_epoch(report.last_cycle_at),
                "polling_interval_sec": report.polling_interval,
                "success_rate_pct": report.poll_success_pct,
            }
            for report in mesh_service.mesh_reports()
        ],
    }


# Thresholds for health checks
_RESPONSE_STALE_SEC = 120  # warn if no response from any node in 2 min
_POLLER_STALE_SEC = 30  # warn if poll cycle hasn't run in 30s
_SUCCESS_RATE_WARN = 50.0  # warn if overall success rate below 50%
_NEVER_RESPONDED_POLLS = 10  # warn if node has 10+ polls and 0 responses


def _check_poller_liveness(now: float, report: Any, issues: list[Any]) -> None:
    """Check that the mesh's polling loop is alive."""
    if report.last_cycle_at is None:
        issues.append("Polling loop has never run")
    elif now - report.last_cycle_at > _POLLER_STALE_SEC:
        issues.append(f"Polling loop stale: last cycle was {_format_age(report.last_cycle_at)}")


def _check_mesh_state(now: float, report: Any, issues: list[Any]) -> None:
    """No route leads the list and reads DOWN; a stall is DEGRADED."""
    if report.no_route_since is not None:
        issues.insert(
            0,
            f"No route to mesh for {now - report.no_route_since:.0f}s: "
            "every node polled failed with ENETUNREACH/EHOSTUNREACH",
        )
    if report.stall_cycles >= 1:
        issues.append(f"No node answering for {report.stall_cycles} cycle(s)")
    if report.tx_wedged:
        issues.append("Border router transmitter stalled")


def _check_response_freshness(now: float, nodes: list[Any], issues: list[Any]) -> None:
    """Check that nodes have responded recently."""
    response_times = [n.last_response_time for n in nodes if n.last_response_time]
    if nodes and not response_times:
        issues.append("No node has ever responded to a CoAP poll")
    elif response_times:
        most_recent = max(response_times)
        if now - most_recent > _RESPONSE_STALE_SEC:
            issues.append(f"No CoAP responses from any node in {_format_age(most_recent)}")


def _transport(mesh_service: Any) -> CoapTransportSnapshot | None:
    """The mesh's CoAP transport snapshot, or None when no mesh gateway runs.

    A mesh service that gives no ``CoapTransportSnapshot`` (a stand-in with
    no transport) reads as one with no gateway running.
    """
    snapshot = mesh_service.transport_snapshot() if mesh_service is not None else None
    return snapshot if isinstance(snapshot, CoapTransportSnapshot) else None


def _check_context_reset_state(now: float, mesh_service: Any, issues: list[Any]) -> None:
    """Surface the shared CoAP context's reset state into the health issue list.

    A reset in progress is a DEGRADED signal; a reset failure within the last
    600s is escalated to DOWN by the keyword scan in ``handle_health`` (the
    recovery mechanism itself didn't recover). Every mesh is polled over the
    one socket, so these apply to every mesh.
    """
    transport = _transport(mesh_service)
    if transport is None:
        return
    if transport.context_reset_in_progress:
        issues.append("CoAP context reset in progress")
    for entry in transport.context_resets:
        if entry.get("type") == "failed" and (now - entry.get("ts", 0)) < 600:
            issues.append("Recent context reset failure")
            return


def _offline_share_grade(nodes: list[Any], node_registry: Any) -> str | None:
    """Grade the share of active nodes answering the way the Mesh badge does.

    Returns ``None`` while the share is Healthy, else ``"Fair"`` or
    ``"Degraded"``. A node inside a planned reboot or firmware window is
    expected to be silent, so it leaves the denominator. Grading on the share
    rather than on "any node offline" keeps this command from calling a
    site of a few dozen rows degraded over one silent row while the dashboard badge says
    Healthy.
    """

    def _expected_down(mac: str) -> bool:
        domain_node = node_registry.get(mac) if node_registry is not None else None
        return domain_node is not None and domain_node.is_expected_down() is True

    active = [n for n in nodes if not _expected_down(n.mac)]
    if not active:
        return None
    online_pct = sum(1 for n in active if n.status.value == "online") / len(active) * 100
    if online_pct > REACHABLE_GREEN_ABOVE_PCT:
        return None
    return "Fair" if online_pct > REACHABLE_YELLOW_ABOVE_PCT else "Degraded"


def _determine_health_status(nodes: list[Any], issues: list[str]) -> str:
    """Roll the issue list up into a single OK / DEGRADED / DOWN / UNKNOWN verdict.

    No nodes -> UNKNOWN; no issues -> OK. No route to the mesh, a reset
    *failure*, a stale/never-run poller, or no-CoAP-at-all escalates to DOWN;
    any other issue is DEGRADED.
    """
    if not nodes:
        return "UNKNOWN"
    if not issues:
        return "OK"
    down = any(
        "stale" in i.lower()
        or "never run" in i.lower()
        or "No CoAP" in i
        or "context reset failure" in i.lower()
        or i.startswith("No route to mesh")
        for i in issues
    )
    return "DOWN" if down else "DEGRADED"


def _build_type_counts(nodes: list[Any], node_registry: Any) -> dict[str, dict[str, int]]:
    """Per-device-type online/offline/total breakdown for the health command.

    Role is derived from each live node's ``feature_set_names`` (via the
    registry), not from any stored config field.
    """
    type_counts: dict[str, dict[str, int]] = {}
    for node in nodes:
        domain_node = node_registry.get(node.mac) if node_registry is not None else None
        features = list(domain_node.feature_set_names) if domain_node is not None else []
        dtype = _classify_device_type(features)
        if dtype not in type_counts:
            type_counts[dtype] = {"online": 0, "offline": 0, "total": 0}
        type_counts[dtype]["total"] += 1
        if node.status.value == "online":
            type_counts[dtype]["online"] += 1
        else:
            type_counts[dtype]["offline"] += 1
    return type_counts


def handle_health(mesh_service: Any, node_registry: Any = None) -> dict[str, Any]:
    """Health check that flags problems, one verdict per mesh (for 'health' command).

    Each mesh is checked over its own nodes and graded by itself. The CoAP
    context's state is the one thing every mesh shares, so its issues are
    listed once at the top and count against every mesh.

    Resolves feature-set names through ``node_registry`` (the canonical
    domain ``NodeRegistry``) for the per-type breakdown. Falls back to an
    empty list (rendered as ``"unknown"`` by ``_classify_device_type``)
    when no registry is supplied or the MAC is unknown.
    """
    if mesh_service is None:
        return {"error": "MeshService not initialized"}

    nodes = mesh_service.get_discovered_nodes()
    # The shared clock: the reports' cycle and response times are stamped by it.
    now = epoch()

    shared: list[str] = []
    _run_checks((lambda: _check_context_reset_state(now, mesh_service, shared),), shared)

    meshes = [
        _mesh_health(now, report, [n for n in nodes if n.mesh_id == report.mesh], node_registry, shared)
        for report in mesh_service.mesh_reports()
    ]
    type_counts = _build_type_counts(nodes, node_registry)
    return {
        "issues": shared or None,
        "by_type": type_counts or None,
        "meshes": meshes,
    }


def _mesh_health(now: float, report: Any, nodes: list[Any], node_registry: Any, shared: list[str]) -> dict[str, Any]:
    """One mesh's health: its issues, checked over its own nodes, and the verdict they grade to."""
    issues: list[str] = []

    def _check_success_rate() -> None:
        total_polls = sum(n.poll_count for n in nodes)
        total_responses = sum(n.response_count for n in nodes)
        if total_polls > 20:
            rate = total_responses / total_polls * 100
            if rate < _SUCCESS_RATE_WARN:
                issues.append(f"Low poll success rate: {rate:.1f}% ({total_responses}/{total_polls})")

    def _check_problem_nodes() -> None:
        offline_count = sum(1 for n in nodes if n.status.value == "offline")
        grade = _offline_share_grade(nodes, node_registry)
        if offline_count > 0 and grade is not None:
            issues.append(f"{offline_count}/{len(nodes)} nodes offline (mesh {grade})")
        never_responded = [n.mac for n in nodes if n.poll_count >= _NEVER_RESPONDED_POLLS and n.response_count == 0]
        if never_responded:
            issues.append(f"Nodes never responded: {', '.join(never_responded)}")

    _run_checks(
        (
            lambda: _check_poller_liveness(now, report, issues),
            lambda: _check_response_freshness(now, nodes, issues),
            _check_success_rate,
            _check_problem_nodes,
            lambda: _check_mesh_state(now, report, issues),
        ),
        issues,
    )
    return {
        "mesh": report.mesh,
        "technology": report.technology,
        "status": _determine_health_status(nodes, issues + shared),
        "online": report.online,
        "registered": report.registered,
        "issues": issues or None,
        # Both None when the mesh is not stalled, so zero seconds is never
        # read as a stall that just started.
        "stall_seconds": report.stall_seconds,
        "stall_cycles": report.stall_cycles or None,
        "no_route_since": _format_epoch(report.no_route_since),
    }


def _run_checks(checks: tuple[Callable[[], None], ...], issues: list[str]) -> None:
    """Run each check in isolation: a failing one is surfaced as an issue, never kills the command.

    A crash would leave an operator with no health output during an incident
    (the diag socket's catch-all just returns a bare error).
    """
    for check in checks:
        try:
            check()
        except Exception as e:  # noqa: BLE001 -- surface any check failure, never crash the diag socket
            issues.append(f"health-check error: {type(e).__name__}: {e}")


def handle_poll_trace(poll_tracer: Any, limit: int | None = None) -> dict[str, Any]:
    """Recent poll trace events (for 'poll-trace' command)."""
    if poll_tracer is None:
        return {"error": "PollTracer not initialized"}
    events = poll_tracer.get_events(limit=limit)
    stats = poll_tracer.get_stats()
    return {"events": events, "count": len(events), **stats}


_MAX_TRACEBACK_LINES = 10


def _truncate_traceback(record: dict[str, Any]) -> dict[str, Any]:
    """Cap a record's traceback to the last 10 lines plus a marker.

    The tail carries the signal (the actual failure site), so keep it and
    mark how many earlier lines were dropped. ``errors 500`` with full
    traceback line-lists can otherwise blow past the 1MB socket cap.
    """
    tb = record.get("traceback")
    if isinstance(tb, list) and len(tb) > _MAX_TRACEBACK_LINES:
        dropped = len(tb) - _MAX_TRACEBACK_LINES
        record = {**record, "traceback": [f"... ({dropped} earlier lines truncated)", *tb[-_MAX_TRACEBACK_LINES:]]}
    return record


def handle_errors(error_store: Any, args: list[Any]) -> dict[str, Any]:
    """Recent errors, newest first (for 'errors' command).

    Supports: errors [limit] [--component=X] [--severity=Y]
    """
    if error_store is None:
        return {"error": "ErrorStore not initialized"}

    limit = 20
    component = None
    min_severity = None

    for arg in args:
        if arg.startswith("--component="):
            component = arg.split("=", 1)[1]
        elif arg.startswith("--severity="):
            from src.core.observability.severity import Severity

            sev_name = arg.split("=", 1)[1].upper()
            try:
                min_severity = Severity[sev_name]
            except KeyError:
                return {
                    "error": f"unknown severity: {sev_name}",
                    "valid": [s.name for s in Severity],
                }
        else:
            try:
                limit = int(arg)
            except ValueError:
                return {"error": f"invalid argument: {arg}"}

    errors = error_store.get_recent(limit=limit, component=component, min_severity=min_severity)
    errors = [_truncate_traceback(rec) for rec in errors]
    stats = error_store.get_stats()
    return {
        "errors": errors,
        "count": len(errors),
        "total_errors": stats["total_errors"],
        "buffer_size": stats["buffer_size"],
    }


def handle_error_stats(error_store: Any) -> dict[str, Any]:
    """Error counts by component and code (for 'error-stats' command)."""
    if error_store is None:
        return {"error": "ErrorStore not initialized"}
    return cast(dict[str, Any], error_store.get_stats())


def handle_error_rate(error_store: Any) -> dict[str, Any]:
    """Error rates per 1m/5m/15m (for 'error-rate' command)."""
    if error_store is None:
        return {"error": "ErrorStore not initialized"}
    return cast(dict[str, Any], error_store.get_rates())


def handle_health_components(health_registry: Any) -> dict[str, Any]:
    """Current component health plus its worst-wins roll-up (for 'health-components').

    The state counterpart to ``errors`` / ``error-stats``, which serve the
    event ring. Both lanes carry it: the authed lane for the operator UI, and
    the loopback lane because the on-box management sidecar holds no credential
    and is what forwards this state to the cloud in the heartbeat.

    ``components`` is the full table including UNKNOWN rows, because an
    operator looking at one gateway wants to see that a data provider
    with no key is unconfigured. ``nonOk`` is the short exception list the heartbeat carries,
    which excludes UNKNOWN for the same reason the roll-up does.
    """
    if health_registry is None:
        return {"error": "HealthRegistry not initialized"}
    snapshot = health_registry.snapshot()
    return {
        "state": health_registry.rollup(),
        "components": [
            {
                "component": h.component,
                "state": h.state,
                "reason": h.reason,
                "since": h.since.isoformat(),
            }
            for h in snapshot.values()
        ],
        "nonOk": [
            {"component": h.component, "state": h.state, "reason": h.reason}
            for h in health_registry.non_ok_components()
        ],
        "count": len(snapshot),
    }


def handle_rollouts(rollout_coordinator: Any) -> dict[str, Any]:
    """Summary of active + finalized rollouts (for 'rollouts' command)."""
    if rollout_coordinator is None:
        return {"error": "RolloutCoordinator not initialized"}

    active = {}
    for rid, rollout in rollout_coordinator._active_rollouts.items():
        active[rid] = {
            "status": rollout.status.value,
            "devices": {
                "total": rollout.total_devices,
                "completed": rollout.devices_completed,
                "failed": rollout.devices_failed,
                "in_progress": rollout.devices_in_progress,
            },
            "current_stage": rollout.current_stage,
            "total_stages": len(rollout.stages),
            "created_at": str(rollout.created_at),
            # A rollout holding at a manual stage gate still reports status
            # "active", so without these two the CLI cannot tell a working
            # rollout from one that has been waiting on a human for an hour.
            "awaiting_approval": rollout.awaiting_approval,
            "holding_since": str(rollout.holding_since) if rollout.holding_since else None,
        }

    history = {}
    for entry in rollout_coordinator._history_ring.get_all():
        history[entry.rollout_id] = {
            "status": entry.status,
            "devices": {
                "total": entry.total_devices,
                "completed": entry.devices_completed,
                "failed": entry.devices_failed,
            },
            "created_at": str(entry.created_at),
            "finalized_at": str(entry.finalized_at),
        }

    return {
        "rollouts": active,
        "count": len(active),
        "history": history,
        "history_count": len(history),
    }


def handle_rollout(rollout_coordinator: Any, rollout_id: str) -> dict[str, Any]:
    """Detailed rollout state with per-device processor info (for 'rollout <id>' command)."""
    if rollout_coordinator is None:
        return {"error": "RolloutCoordinator not initialized"}

    rollout = rollout_coordinator._active_rollouts.get(rollout_id)
    if not rollout:
        entry = rollout_coordinator._history_ring.get_by_id(rollout_id)
        if entry:
            return {
                "rollout_id": entry.rollout_id,
                "status": entry.status,
                "firmware_targets": entry.firmware_targets,
                "total_devices": entry.total_devices,
                "devices_completed": entry.devices_completed,
                "devices_failed": entry.devices_failed,
                "created_at": str(entry.created_at),
                "finalized_at": str(entry.finalized_at),
                "source": "history_ring",
            }
        return {"error": f"rollout {rollout_id} not found"}

    devices = {}
    for did, device in rollout.devices.items():
        processors = {}
        for pname, proc in device.processors.items():
            processors[pname] = {
                "status": proc.status.value,
                "target_version": proc.target_version,
                "current_version": proc.current_version,
                "progress_percent": proc.progress_percent,
                "error_code": proc.error_code,
                "error_message": proc.error_message,
                "retry_count": proc.retry_count,
                "started_at": str(proc.started_at) if proc.started_at else None,
                "completed_at": str(proc.completed_at) if proc.completed_at else None,
            }
        devices[did] = {
            "overall_status": device.overall_status.value,
            "processors": processors,
        }

    return {
        "rollout_id": rollout.rollout_id,
        "status": rollout.status.value,
        "total_devices": rollout.total_devices,
        "devices": devices,
    }


def handle_rollout_progress(rollout_coordinator: Any, rollout_id: str, args: list[Any]) -> dict[str, Any]:
    """Progress time series for the processors in a rollout.

    Default (no flag): per-device, per-processor **summary only** —
    ``{status, sample_count, latest: {time, progress}}``. The full
    30-slot sample ring per processor times 2 processors times 500 devices
    is ~1.65MB, which the diag socket truncates mid-JSON exactly when an
    operator is watching a large rollout — so the full series is gated
    behind ``--device=<id>``.
    """
    if rollout_coordinator is None:
        return {"error": "RolloutCoordinator not initialized"}

    rollout = rollout_coordinator._active_rollouts.get(rollout_id)
    if not rollout:
        return {"error": f"rollout {rollout_id} not found"}

    device_filter = _parse_kv_arg(args, "device")

    devices: dict[str, Any] = {}
    for did, device in rollout.devices.items():
        if device_filter is not None and did != device_filter:
            continue
        processors: dict[str, Any] = {}
        for pname, proc in device.processors.items():
            raw_samples = proc.progress_samples.get_all()
            if device_filter is not None:
                # Full series for the one requested device.
                processors[pname] = {
                    "status": proc.status.value,
                    "sample_count": len(raw_samples),
                    "samples": [{"time": ts.isoformat(), "progress": pct} for ts, pct in raw_samples],
                }
            else:
                # Summary only: status, count, and the latest sample.
                latest = None
                if raw_samples:
                    ts, pct = raw_samples[-1]
                    latest = {"time": ts.isoformat(), "progress": pct}
                processors[pname] = {
                    "status": proc.status.value,
                    "sample_count": len(raw_samples),
                    "latest": latest,
                }
        devices[did] = processors

    return {"rollout_id": rollout_id, "devices": devices}


def handle_firmware_files(firmware_provider: Any) -> dict[str, Any]:
    """List firmware images with sizes and diagnostic offsets."""
    if firmware_provider is None:
        return {"error": "FirmwareProvider not initialized"}

    files = []
    for processor in library_processors():
        for version in firmware_provider.get_available_versions(processor):
            size = firmware_provider.get_firmware_size(processor, version)
            entry = {
                "processor": processor,
                "version": version,
                "size_bytes": size,
                "size_kb": round(size / 1024, 1) if size else None,
                "offset_at_84pct": int(size * 0.84) if size else None,
            }
            path = firmware_provider.get_firmware_path(processor, version)
            if path:
                entry["filename"] = path.name
            files.append(entry)

    return {"files": files, "count": len(files)}


def handle_rollout_events(rollout_coordinator: Any, rollout_id: str) -> dict[str, Any]:
    """Audit event trail for a specific rollout."""
    if rollout_coordinator is None:
        return {"error": "RolloutCoordinator not initialized"}

    events = rollout_coordinator._event_log.get_events(rollout_id)
    return {
        "rollout_id": rollout_id,
        "count": len(events),
        "events": [
            {
                "event_type": e.event_type,
                "actor": e.actor,
                "timestamp": str(e.timestamp),
                "details": e.details,
            }
            for e in events
        ],
    }


def handle_twin_sync(mesh_service: Any, node_mac: str) -> dict[str, Any]:
    """Property sync states for a node's firmware properties."""
    if mesh_service is None:
        return {"error": "MeshService not initialized"}
    nodes = mesh_service.get_discovered_nodes()
    node = None
    for n in nodes:
        if n.mac == node_mac:
            node = n
            break

    if node is None:
        return {"error": f"node {node_mac} not found"}

    try:
        # TransportNodeProxy exposes this as a public method (delegates to _sync_manager)
        sync_states = node.get_all_property_sync_states()
    except AttributeError:
        return {"error": "node does not support sync state inspection"}

    # Filter to firmware-related properties and serialize PropertySyncState
    fw_prefixes = ("fwMain", "fwCoproc", "fwTS")
    result = {}
    for feature_set, props in sync_states.items():
        fw_props = {}
        for prop_name, state in props.items():
            if any(prop_name.startswith(p) for p in fw_prefixes):
                fw_props[prop_name] = _serialize_sync_state(state)
        if fw_props:
            result[feature_set] = fw_props

    if not result:
        return {"mac": node_mac, "message": "no firmware properties with sync state"}

    return {"mac": node_mac, **result}


def _serialize_sync_state(state: Any) -> dict[str, Any]:
    """Serialize a PropertySyncState to a dict."""
    return {
        "sync_status": state.sync_status.name,
        "access": state.access.name,
        "desired": state.desired,
        "queued_at": state.queued_at,
        "sent_at": state.sent_at,
        "error_message": state.error_message,
    }


def handle_twin_sync_all(mesh_service: Any, node_mac: str) -> dict[str, Any]:
    """All property sync states for a node (not just firmware)."""
    if mesh_service is None:
        return {"error": "MeshService not initialized"}
    nodes = mesh_service.get_discovered_nodes()
    node = None
    for n in nodes:
        if n.mac == node_mac:
            node = n
            break

    if node is None:
        return {"error": f"node {node_mac} not found"}

    try:
        sync_states = node.get_all_property_sync_states()
    except AttributeError:
        return {"error": "node does not support sync state inspection"}

    result = {}
    for feature_set, props in sync_states.items():
        serialized = {}
        for prop_name, state in props.items():
            serialized[prop_name] = _serialize_sync_state(state)
        if serialized:
            result[feature_set] = serialized

    if not result:
        return {"mac": node_mac, "message": "no properties with sync state"}

    return {"mac": node_mac, "properties": result}


def handle_command_log(mesh_service: Any, node_mac: str) -> dict[str, Any]:
    """Property write states for a node: in-flight, recent, and failed."""
    if mesh_service is None:
        return {"error": "MeshService not initialized"}
    nodes = mesh_service.get_discovered_nodes()
    node = None
    for n in nodes:
        if n.mac == node_mac:
            node = n
            break

    if node is None:
        return {"error": f"node {node_mac} not found"}

    try:
        sync_states = node.get_all_property_sync_states()
    except AttributeError:
        return {"error": "node does not support sync state inspection"}

    now = time.time()
    recent_window = 300  # 5 minutes

    in_flight = []
    recent = []
    errors = []

    for feature_set, props in sync_states.items():
        for prop_name, state in props.items():
            entry = {
                "feature": feature_set,
                "property": prop_name,
                **_serialize_sync_state(state),
            }
            status = state.sync_status.name
            if status in ("PENDING", "SENT"):
                in_flight.append(entry)
            elif status == "ERROR":
                errors.append(entry)
            elif status == "SYNCED" and state.sent_at and (now - state.sent_at) < recent_window:
                recent.append(entry)

    return {
        "mac": node_mac,
        "in_flight": in_flight,
        "recently_synced": recent,
        "errors": errors,
        "total": len(in_flight) + len(recent) + len(errors),
    }


def _resets_within_24h(reset_log: list[Any]) -> int:
    """Count *completed* context resets in the last 24 hours.

    The log holds paired ``started`` / ``completed`` entries; counting both
    would double every reset, and counting ``started`` alone would count a
    reset that never finished. The cloud column is defined as completed
    resets, so that is what this counts.

    An entry without a usable ``ts`` is skipped rather than counted: this
    drives a cloud health column, and an entry of unknown age inflating the
    count would make a healthy gateway look like it was thrashing.
    """
    cutoff = time.time() - 86400
    return sum(
        1
        for entry in reset_log
        if isinstance(entry, dict)
        and entry.get("type") == "completed"
        and isinstance(entry.get("ts"), int | float)
        and entry["ts"] >= cutoff
    )


def handle_coap_context(mesh_service: Any) -> dict[str, Any]:
    """The CoAP transport every mesh shares: its context resets and stuck nodes.

    Each mesh's own state (stall, no route, TX wedge) is in ``health``.
    """
    transport = _transport(mesh_service)
    if transport is None:
        return {"error": "MeshGateway not initialized"}

    import errno as _errno_mod

    reset_log = list(transport.context_resets)
    stuck_nodes_list = [
        {
            "device_id": stuck.device_id,
            "stuck_duration_sec": round(stuck.stuck_duration_sec, 1),
            "errno": stuck.errno,
            "errno_name": _errno_mod.errorcode.get(stuck.errno, str(stuck.errno)),
        }
        for stuck in transport.stuck_nodes
    ]

    # RCP health and fget payload monitor surfaces.
    rcp_health_data: dict = {"radio": None, "fatal_count_24h": 0, "last_fatal": None}
    if _rcp_health_monitor is not None:
        with contextlib.suppress(Exception):
            rcp_health_data = {
                "radio": _rcp_health_monitor.radio,
                "fatal_count_24h": _rcp_health_monitor.fatal_count_24h(),
                "last_fatal": _rcp_health_monitor.last_fatal(),
            }

    fget_payload_data: dict = {}
    if _fget_payload_monitor is not None:
        with contextlib.suppress(Exception):
            fget_payload_data = _fget_payload_monitor.stats()

    return {
        "context_reset_in_progress": transport.context_reset_in_progress,
        "context_reset_count": transport.context_reset_count,
        # Rolling 24h count, derived from the same log the history field
        # renders.
        "context_reset_count_24h": _resets_within_24h(reset_log),
        "last_context_reset": _format_age(transport.last_context_reset),
        "registered_nodes": transport.registered_node_count,
        "context_reset_history": reset_log,
        "stuck_nodes_count": len(stuck_nodes_list),
        "stuck_nodes": stuck_nodes_list,
        "rcp_health": rcp_health_data,
        "fget_payload_monitor": fget_payload_data,
    }


def handle_udp6_context(mesh_service: Any) -> dict[str, Any]:
    """UDP6 listener health for ``GET /api/v1/diag/udp6-context``.

    Parallel to ``handle_coap_context``. Surfaces the listener-health
    bookkeeping that ``UDP6RPC`` and the ``MeshGateway`` watchdog maintain
    so an operator can see the listener bind, whether the kernel reported
    it dead, when the last registration arrived, and how many sends have
    failed -- all without booting a debugger.
    """
    listener = mesh_service.udp6_listener_snapshot() if mesh_service is not None else None
    if not isinstance(listener, Udp6ListenerSnapshot):
        return {"available": False}
    started_at = listener.listener_started_at
    return {
        "available": True,
        "bind": listener.bind,
        "listener_dead": listener.listener_dead,
        "listener_started_at": started_at,
        # Seconds since the listener last bound. `stats` does not emit it; this
        # is where a heartbeat's `udp6_listener_uptime` field reads it from.
        "listener_uptime_sec": None if started_at is None else round(time.time() - started_at, 1),
        "last_registration_received_at": listener.last_registration_received_at,
        "last_registration_age": _format_age(listener.last_registration_received_at),
        "send_failure_count": listener.send_failure_count,
    }


def handle_poll_errors(mesh_service: Any, args: list[Any]) -> dict[str, Any]:
    """Classified CoAP poll failure log with per-node and per-reason breakdowns."""
    transport = _transport(mesh_service)
    if transport is None:
        return {"error": "MeshGateway not initialized"}

    failure_log = list(transport.poll_failures)

    # Parse args: poll-errors [limit] [--node=MAC]
    limit = 50
    node_filter = None
    for arg in args:
        if arg.startswith("--node="):
            node_filter = arg[7:]
        elif arg.isdigit():
            limit = int(arg)

    # Filter by node if requested
    if node_filter:
        failure_log = [e for e in failure_log if e.get("node") == node_filter]

    # Build breakdowns from full (untruncated) log
    by_reason: dict[str, int] = {}
    by_node: dict[str, dict[str, int]] = {}
    for entry in failure_log:
        reason = entry.get("reason", "unknown")
        node = entry.get("node", "unknown")
        by_reason[reason] = by_reason.get(reason, 0) + 1
        if node not in by_node:
            by_node[node] = {}
        by_node[node][reason] = by_node[node].get(reason, 0) + 1

    # Truncate events list (newest first)
    events = list(reversed(failure_log))[:limit]

    return {
        "events": events,
        "count": len(failure_log),
        "by_reason": by_reason,
        "by_node": by_node,
    }


# ── Device Event Log ──


def _parse_event_type_arg(args: list[Any]) -> Optional[str]:
    """Extract --type=X from args list."""
    for arg in args:
        if arg.startswith("--type="):
            return cast(str, arg.split("=", 1)[1])
    return None


def _parse_limit_arg(args: list[Any], default: int = 50) -> int:
    """Extract numeric limit from args list."""
    for arg in args:
        if not arg.startswith("--"):
            try:
                return int(arg)
            except ValueError:
                pass
    return default


def _serialize_event(event: Any) -> dict[str, Any]:
    """Convert a DeviceEvent to a serializable dict."""
    result = {
        "timestamp": event.timestamp,
        "age": _format_age(event.timestamp),
        "device_id": event.device_id,
        "event_type": event.event_type,
        "feature_set": event.feature_set,
        "properties": event.properties,
    }
    if event.source:
        result["source"] = event.source
    return result


def handle_device_events(device_event_log: Any, node_mac: str, args: list[Any]) -> dict[str, Any]:
    """Per-device event log (for 'device-events <mac>' command)."""
    if device_event_log is None:
        return {"error": "device event log not initialized"}
    limit = _parse_limit_arg(args)
    event_type = _parse_event_type_arg(args)
    events = device_event_log.get_device_events(node_mac, limit=limit, event_type=event_type)
    return {
        "device_id": node_mac,
        "events": [_serialize_event(e) for e in events],
        "count": len(events),
    }


def handle_device_events_all(device_event_log: Any, args: list[Any]) -> dict[str, Any]:
    """Fleet-wide recent device events (for 'device-events-all' command)."""
    if device_event_log is None:
        return {"error": "device event log not initialized"}
    limit = _parse_limit_arg(args)
    event_type = _parse_event_type_arg(args)
    events = device_event_log.get_recent_events(limit=limit, event_type=event_type)
    return {
        "events": [_serialize_event(e) for e in events],
        "count": len(events),
    }


def handle_device_events_stats(device_event_log: Any, args: list[Any]) -> dict[str, Any]:
    """Device event log statistics (for 'device-events-stats' command)."""
    if device_event_log is None:
        return {"error": "device event log not initialized"}
    if args and not args[0].startswith("--"):
        return cast(dict[str, Any], device_event_log.get_device_stats(args[0]))
    return cast(dict[str, Any], device_event_log.get_stats())


# -----------------------------------------------------------------------------
# Unified-commands ring handlers (Command and DeviceEvent rings)
# -----------------------------------------------------------------------------
#
# These handlers query the in-memory rings (``CommandRing`` and
# ``DeviceEventRing``) that the unified-commands substrate populates.
# ``handle_device_events`` / ``-all`` / ``-stats`` serve the
# ``DeviceEventLog`` (per-device timeline log) for their diag tool commands;
# the v2 handler below powers a separate ``device-events`` dispatch backed by
# the ring.


def _parse_kv_arg(args: list[Any], key: str) -> str | None:
    """Extract ``--<key>=<value>`` from args; returns None if absent."""
    prefix = f"--{key}="
    for arg in args:
        if isinstance(arg, str) and arg.startswith(prefix):
            return arg[len(prefix) :]
    return None


def _serialize_phase1_command(cmd: Any) -> dict[str, Any]:
    """Serialize a ``Command`` for diag/MCP responses (camelCase)."""
    return {
        "commandId": str(cmd.command_id),
        "createdAt": cmd.created_at.isoformat(),
        "finishedAt": cmd.finished_at.isoformat() if cmd.finished_at else None,
        "kind": cmd.kind.value,
        "sourceKind": cmd.source_kind.value,
        "sourceSubsystem": cmd.source_subsystem.value,
        "sourceActor": cmd.source_actor,
        "targetSet": list(cmd.target_set),
        "parameters": _json_safe_params(cmd.parameters),
        "status": cmd.status.value,
        "cancellationContract": cmd.cancellation_contract.value,
        "message": cmd.message,
    }


def _serialize_phase1_event(evt: Any) -> dict[str, Any]:
    """Serialize a ``DeviceEvent`` for diag/MCP responses (camelCase)."""
    return {
        "eventId": str(evt.event_id),
        "timestamp": evt.timestamp.isoformat(),
        "deviceId": evt.device_id,
        "eventKind": evt.event_kind.value,
        "featureSet": evt.feature_set,
        "propertyName": evt.property_name,
        "value": evt.value,
        "previousValue": evt.previous_value,
        "sourceKind": evt.source_kind.value,
        "sourceSubsystem": evt.source_subsystem.value,
        "sourceActor": evt.source_actor,
        "requestId": evt.request_id,
        "outcome": evt.outcome.value,
        "message": evt.message,
    }


def handle_commands(command_ring: Any, args: list[Any]) -> dict[str, Any]:
    """Recent operator/system Commands from the CommandRing.

    Accepts an optional numeric positional ``limit`` (default 50). Returns
    a serializable dict with ``commands`` (newest-first list) and ``count``.
    """
    if command_ring is None:
        return {"error": "command_ring not initialized"}
    limit = _parse_limit_arg(args, default=50)
    cmds = command_ring.get_recent(limit=limit)
    return {
        "commands": [_serialize_phase1_command(c) for c in cmds],
        "count": len(cmds),
    }


def handle_command_detail(
    command_ring: Any,
    event_ring: Any,
    command_id_str: str,
) -> dict[str, Any]:
    """Single ``Command`` + every linked ``DeviceEvent`` (via ``cmd:<id>``)."""
    if command_ring is None:
        return {"error": "command_ring not initialized"}
    if event_ring is None:
        return {"error": "event_ring not initialized"}
    from uuid import UUID

    try:
        cmd_id = UUID(command_id_str)
    except ValueError:
        return {"error": f"invalid command_id: {command_id_str!r}"}
    cmd = command_ring.get_by_id(cmd_id)
    if cmd is None:
        return {"error": f"command {command_id_str} not found"}
    events = event_ring.get_events_for_request_id(f"cmd:{cmd_id}")
    return {
        "command": _serialize_phase1_command(cmd),
        "events": [_serialize_phase1_event(e) for e in events],
        "count": len(events),
    }


def handle_cancel_command(command_service: Any, command_id_str: str) -> dict[str, Any]:
    """Cancel an active Command via CommandService.

    Returns the CancelResult shape as a dict with camelCase keys
    matching the REST ``DELETE /api/v1/commands/{id}`` response:
    ``{commandId, cancelled, contract, statusAfter, message}``.
    """
    if command_service is None:
        return {"error": "command_service not initialized"}
    from uuid import UUID

    try:
        cmd_id = UUID(command_id_str)
    except ValueError:
        return {"error": f"invalid command_id: {command_id_str!r}"}
    command = command_service.get_command(cmd_id)
    if command is None:
        return {"error": f"command {command_id_str} not found"}
    from src.core.observability.use_cases.event_kind import CommandStatus

    if command.status in CommandStatus.terminal_set():
        return {
            "error": f"command is already terminal: {command.status.value}",
            "commandId": command_id_str,
            "status": command.status.value,
        }
    result = command_service.cancel(cmd_id)
    status_after = CommandStatus.CANCELLED if result.cancelled else command.status
    return {
        "commandId": command_id_str,
        "cancelled": result.cancelled,
        "contract": result.contract.value,
        "statusAfter": status_after.value,
        "message": result.message,
    }


def handle_device_events_ring(
    device_event_ring: Any,
    node_mac: str,
    args: list[Any],
) -> dict[str, Any]:
    """Per-device DeviceEvent timeline from the ``DeviceEventRing``.

    Accepts a numeric positional ``limit`` (default 50) plus the following
    keyword args:

    - ``--source-kind=<operator|system|sync|external>``
    - ``--feature-set=<node|pwr|...>`` (any feature-set name)
    - ``--event-kind=<command_issued|reported_change|...>``

    Feature-set filtering is applied in Python because the ring doesn't
    index by feature set (the in-memory query is cheap).
    """
    if device_event_ring is None:
        return {"error": "device_event_ring not initialized"}

    limit = _parse_limit_arg(args, default=50)
    source_kind_arg = _parse_kv_arg(args, "source-kind")
    feature_set_arg = _parse_kv_arg(args, "feature-set")
    event_kind_arg = _parse_kv_arg(args, "event-kind")

    source_kinds = None
    if source_kind_arg:
        from src.core.observability.use_cases.source_taxonomy import SourceKind

        try:
            source_kinds = {SourceKind(source_kind_arg)}
        except ValueError:
            return {"error": f"unknown source_kind: {source_kind_arg!r}"}

    event_kinds = None
    if event_kind_arg:
        from src.core.observability.use_cases.event_kind import EventKind

        try:
            event_kinds = {EventKind(event_kind_arg)}
        except ValueError:
            return {"error": f"unknown event_kind: {event_kind_arg!r}"}

    events = device_event_ring.get_device_events(
        node_mac,
        limit=None,  # apply the limit *after* feature-set filtering below
        event_kinds=event_kinds,
        source_kinds=source_kinds,
    )
    if feature_set_arg:
        events = [e for e in events if e.feature_set == feature_set_arg]
    if limit is not None:
        events = events[:limit]
    return {
        "deviceId": node_mac,
        "events": [_serialize_phase1_event(e) for e in events],
        "count": len(events),
    }


def build_commission_trace(
    node_mac: str,
    device_events: dict[str, Any],
    poll_trace: dict[str, Any],
) -> dict[str, Any]:
    """Stitch device events + poll trace into one chronological timeline.

    Pure: consumes the OUTPUT DICTS of ``handle_device_events_ring`` and
    ``handle_poll_trace`` (no ring access), so it is trivially unit-testable
    and stays correct if the rings' internals change. Successful polls are
    numbered as report ticks (the clock a force-read verification counts in);
    failed polls appear in the timeline but carry no tick.
    """
    rows: list[dict[str, Any]] = []
    for ev in poll_trace.get("events", []):
        if ev.get("node") != node_mac:
            continue
        rows.append(
            {
                "t": ev.get("ts"),
                "kind": "poll",
                "detail": {"success": ev.get("type") == "success"},
            }
        )
    kind_map = {
        "reported_change": "report",
        "force_read_returned": "force_read",
        "command_issued": "write",
        "property_sent": "write",
        "property_synced": "write",
    }
    for ev in device_events.get("events", []):
        kind = kind_map.get(ev.get("eventKind"), ev.get("eventKind"))
        rows.append(
            {
                "t": ev.get("timestamp"),
                "kind": kind,
                "feature": ev.get("featureSet"),
                "detail": {"value": ev.get("value"), "message": ev.get("message")},
            }
        )
    rows.sort(key=lambda r: (r["t"] is None, r["t"]))
    tick = 0
    reports = 0
    force_reads = 0
    for row in rows:
        if row["kind"] == "poll":
            if row["detail"]["success"]:
                tick += 1
                row["tick"] = tick
        elif row["kind"] == "report":
            reports += 1
        elif row["kind"] == "force_read":
            force_reads += 1
    return {
        "mac": node_mac,
        "timeline": rows,
        "summary": {
            "polls": tick,
            "reports": reports,
            "forceReads": force_reads,
        },
    }


def handle_commission_trace(
    device_event_ring: Any,
    poll_tracer: Any,
    node_mac: str,
    args: list[Any],
) -> dict[str, Any]:
    """``commission-trace <mac> [limit]`` — chronological commissioning
    timeline composed from the two existing handlers so ring access stays
    in one place each. ``limit`` caps each source's ring rows (default 200).
    """
    limit = 200
    if args:
        try:
            limit = int(args[0])
        except (TypeError, ValueError):
            return {"error": "usage: commission-trace <mac> [limit]"}
    events = handle_device_events_ring(device_event_ring, node_mac, [str(limit)])
    polls = handle_poll_trace(poll_tracer, limit=limit)
    return build_commission_trace(node_mac, events, polls)


def _safe_view(builder: Any, *builder_args: Any) -> dict[str, Any]:
    """Run a diagnostic sub-view builder, converting any failure into an error dict.

    Diagnostic reads must never raise to the socket; a broken section is
    surfaced (not swallowed) as ``{"error": "<Type>: <msg>"}``.
    """
    try:
        return cast(dict[str, Any], builder(*builder_args))
    except Exception as e:  # noqa: BLE001 -- surface any builder failure, never crash the diag socket
        return {"error": f"{type(e).__name__}: {e}"}


# ── Alarm runtime ──
#
# Surfaces the in-memory alarm runtime (per-node AlarmManager state
# machines, the effective threshold cache, the 30s ack-suppression window, and
# per-node archived history) from the diag socket, so "this alarm never
# fired", "why is it still suppressed?", and "what threshold is this node
# actually using?" are answerable without log archaeology. The sub-view builders
# live in the alarms context (``AlarmsDiagViews`` -- ``src.core.alarms`` is in
# the context_isolation independence list, so diag_handlers may not import alarm
# code) and arrive here as an injected runtime object, like every other handler
# dependency. Everything is keyed by node_id (e.g. wp-...), not MAC.

_ALARMS_NOARG_VIEWS = ("active", "suppression")
_ALARMS_ARG_VIEWS = ("config", "history")


def handle_alarms(alarms_diag_views: Any, args: list[Any]) -> dict[str, Any]:
    """Active alarms, effective thresholds, ack-suppression, and history.

    Usage: alarms [active|suppression|config <wp>|history <wp>]  (default: active+suppression)

    No-arg returns ``active`` + ``suppression`` only; ``config`` and ``history``
    each require a node_id argument and are excluded from the no-arg dump.
    Each sub-view is built independently and wrapped (``_safe_view``) so one
    failing section degrades to an ``{"error": ...}`` entry rather than taking
    down the whole command.
    """
    if alarms_diag_views is None:
        return {"error": "AlarmRegistry not initialized"}

    valid = [*_ALARMS_NOARG_VIEWS, *_ALARMS_ARG_VIEWS]
    view = args[0].lower() if args else "all"
    if view != "all" and view not in valid:
        return {"error": f"unknown sub-view: {view}", "valid": valid}

    arg = args[1] if len(args) > 1 else ""

    out: dict[str, Any] = {}
    if view in ("active", "all"):
        out["active"] = _safe_view(alarms_diag_views.active)
    if view in ("suppression", "all"):
        out["suppression"] = _safe_view(alarms_diag_views.suppression)
    if view == "config":
        out["config"] = _safe_view(alarms_diag_views.config, arg)
    if view == "history":
        out["history"] = _safe_view(alarms_diag_views.history, arg)
    return out


def handle_alarm_counts(alarms_diag_views: Any) -> dict[str, Any]:
    """Fleet alarm counts — how many alarms demand attention right now.

    Usage: alarm-counts  (no arguments)

    Separate from ``alarms`` on purpose. That command answers a *human* asking
    "what is latched and why", and returns four narrative sub-views sized for
    reading. This one answers "how many", in a small fixed object, and its
    consumer is a *machine*: the management sidecar's heartbeat lifts two of these numbers
    once a minute so a cloud fleet console can say whether a site has a live
    problem. Folding it in as a fifth sub-view of ``alarms`` would couple a
    once-a-minute payload to a dump whose shape is free to change whenever a
    human needs more detail.

    Not wrapped in ``_safe_view``: there is one section, so a failure has
    nothing to degrade *around*. It propagates and the route returns 5xx,
    which the heartbeat records as a failed read and sends as null — the
    honest answer. A ``{"error": ...}`` body with no counts would be read by a
    naive consumer as zero alarms.
    """
    if alarms_diag_views is None:
        return {"error": "AlarmRegistry not initialized"}
    return cast(dict[str, Any], alarms_diag_views.counts())


def handle_services(service_registry: Any, args: list[Any]) -> dict[str, Any]:  # noqa: ARG001 -- args kept for dispatch-signature consistency; this command takes none
    """Startup service status from the in-memory ServiceRegistry.

    Returns the three startup outcome lists (started / failed / skipped) plus
    per-service failure reasons and a one-glance ``degraded`` flag. The
    registry lives in ``app.py`` (the composition root), not a core bounded
    context, so this handler reads it directly and imports nothing.

    ``args`` is accepted for dispatch-signature consistency; it is unused (the
    registry is three short lists — no sub-views).
    """
    if service_registry is None:
        return {"error": "ServiceRegistry not initialized"}

    reasons = getattr(service_registry, "failure_reasons", {})
    failed = [{"name": n, "reason": reasons.get(n, "")} for n in service_registry.failed]
    started = list(service_registry.started)
    skipped = list(service_registry.skipped)
    return {
        "started": started,
        "failed": failed,
        "skipped": skipped,
        "counts": {"started": len(started), "failed": len(failed), "skipped": len(skipped)},
        "degraded": bool(failed),
    }


# ── View-model cache contents ──
#
# Surfaces the in-memory ViewModelCache (the assembled device view model the
# dashboard reads, the VMBuildInputs each VM was built from, and node freshness)
# so "why does the UI show stale/wrong state for this device?" is answerable
# without log archaeology. The sub-view builders live
# in the devices context (``VmCacheDiagViews`` -- they read the devices-owned
# cache and call its pure builder) and arrive here as an injected runtime object.
# The 'device' diff calls the cache's PURE builder, never recompute_for_node:
# no cache mutation.

_VM_CACHE_VIEWS = ("summary", "device")


def handle_vm_cache(vm_cache_diag_views: Any, args: list[Any]) -> dict[str, Any]:
    """View-model cache shape (summary) and one device's cached VM + rebuild diff.

    Usage: vm-cache [summary|device <mac|node_id>]  (default: summary)

    ``device`` requires a device identifier (MAC or node_id); ``summary`` is
    the no-arg default. Each sub-view is wrapped (``_safe_view``) so a failure
    degrades to an ``{"error": ...}`` entry rather than taking down the command.
    """
    if vm_cache_diag_views is None:
        return {"error": "ViewModelCache not initialized"}

    view = args[0].lower() if args else "summary"
    if view not in _VM_CACHE_VIEWS:
        return {"error": f"unknown sub-view: {view}", "valid": list(_VM_CACHE_VIEWS)}

    out: dict[str, Any] = {}
    if view == "summary":
        out["summary"] = _safe_view(vm_cache_diag_views.summary)
    elif view == "device":
        identifier = args[1] if len(args) > 1 else ""
        if not identifier:
            out["device"] = {"error": "device identifier required"}
        else:
            out["device"] = _safe_view(vm_cache_diag_views.device, identifier)
    return out


# ── Read-path work counters ──
#
# Every screen polls, so whether a fleet aggregate's memo hits decides what an
# idle tab costs the gateway. A hit and a miss return the same body, so the only
# way to tell them apart from outside is a count. The counters are cumulative
# since the process started; read them twice a known interval apart and
# subtract.


def handle_read_path(device_summary_service: Any) -> dict[str, Any]:
    """Read-path work since the process started: builds, memo hits and misses.

    ``counters`` is the raw meter. ``aggregates`` folds its hit/miss pairs into
    one row per memoized aggregate. ``summaries`` is the device-summary read
    model's own tally, or None when it is not running. Nothing here computes
    or settles a read model, so reading it costs a dict copy.
    """
    counters = read_path_meter.METER.snapshot()
    aggregates: dict[str, dict[str, Any]] = {}
    for key, value in counters.items():
        kind, _, name = key.partition(":")
        if kind not in ("aggregate_hit", "aggregate_miss"):
            continue
        row = aggregates.setdefault(name, {"hits": 0, "misses": 0})
        row["hits" if kind == "aggregate_hit" else "misses"] = value
    for row in aggregates.values():
        reads = row["hits"] + row["misses"]
        row["hit_rate"] = round(row["hits"] / reads, 3) if reads else None
    summaries = device_summary_service.stats() if device_summary_service is not None else None
    return {"counters": counters, "aggregates": aggregates, "summaries": summaries}
