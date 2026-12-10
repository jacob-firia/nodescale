# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Post-test invariants for chaos harness runs.

These raise rather than excuse themselves. A check that returned early when
something it needed was absent — a missing harness verb, an empty registry —
would report success for a fleet it never looked at. An invariant that cannot evaluate itself has not been satisfied, so
``assert_data_structure_bounds`` additionally asserts that it examined at least
one bounded structure: a sweep that matched nothing proves nothing.

Bounds:
  - MeshGateway._context_reset_log: deque maxlen=50
  - NodeStuckMonitor._stuck_state: size <= registered_nodes count
  - ErrorStore: configured max_size (typically 500)
"""

from typing import Any


def assert_data_structure_bounds(harness: Any) -> None:
    """Verify all bounded data structures are within documented limits."""
    gateway = harness.gateway
    checked = 0

    # MeshGateway context_reset_log
    reset_log = getattr(gateway, "_context_reset_log", None)
    if reset_log is not None:
        checked += 1
        log_size = len(reset_log)
        assert log_size <= 50, f"_context_reset_log overflow: {log_size} entries (max 50)"

    # NodeStuckMonitor
    monitor = getattr(gateway, "_node_stuck_monitor", None)
    if monitor is not None:
        checked += 1
        registered = len(getattr(gateway, "registered_nodes", {}))
        monitor_size = getattr(monitor, "stuck_node_count", lambda: 0)()
        assert monitor_size <= max(registered, 1), (
            f"NodeStuckMonitor overflow: {monitor_size} stuck > {registered} registered"
        )

    # ErrorStore (accessed through app.state if present)
    app = getattr(harness, "app", None)
    error_store = None
    if app is not None:
        error_store = getattr(getattr(app, "state", None), "error_store", None)
    if error_store is not None and hasattr(error_store, "_capacity"):
        checked += 1
        es_size = len(getattr(error_store, "_buffer", []))
        assert es_size <= error_store._capacity, f"ErrorStore overflow: {es_size} > capacity={error_store._capacity}"

    assert checked > 0, (
        "assert_data_structure_bounds examined nothing — every bounded structure "
        "it knows about was absent, so this call proved no invariant. Fix the "
        "attribute names rather than letting the check pass on an empty sweep."
    )


def assert_fleet_recovered(harness: Any, threshold_pct: float = 0.8) -> None:
    """At least threshold_pct of registered nodes responded successfully
    after the chaos sequence completes and some recovery time."""
    registered = harness.gateway.registered_nodes
    total = len(registered)
    assert total > 0, "no nodes are registered, so there is no fleet to have recovered"

    poll_fn = harness.last_poll_successful_for

    successful = sum(1 for device_id in registered if poll_fn(device_id))
    ratio = successful / total
    assert ratio >= threshold_pct, f"Fleet did not recover: {successful}/{total} = {ratio:.1%} < {threshold_pct:.1%}"
