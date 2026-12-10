# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Catalog of fault behaviors for chaos runs over the e2e harness.

Each FaultSpec pairs a simulation method with metadata about its target and
duration. A chaos run samples from ``FAULT_BEHAVIORS``.

Target index semantics:
  0-N-1  — specific node in harness.nodes list (mod-indexed)
  -1     — fleet-wide (passed as None to fleet-level methods on harness)

Two lists, and the split is load-bearing. ``FAULT_BEHAVIORS`` holds only the
faults the simulator layer can perform; ``PLANNED_FAULT_BEHAVIORS`` holds the
ones whose ``simulate_*`` method does not exist. A fault that names a property
only some packs' nodes report (a silent write drop, say) belongs in a list
beside the tests that boot those packs, which extends this one. A chaos run
should invoke every spec in ``FAULT_BEHAVIORS`` up front and fail when the
referenced method is missing, so a spec listed here is a promise that the
method exists. Putting an unbuilt fault in the live list would turn that check
from a useful alarm into a permanently red suite.

To promote a planned fault: write the method, then move the spec up.
"""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class FaultSpec:
    name: str
    target_index: int  # index into harness.nodes list; -1 = fleet-wide
    duration_sec: float
    invoke: Callable[[Any, Any], Awaitable[Any]]  # (node, harness) -> Awaitable


FAULT_BEHAVIORS: list[FaultSpec] = [
    # ── Reboot intent ─────────────────────────────────────────────────────
    # Dispatched through the harness's NodeHandle rather than the raw MockNode:
    # the reboot simulation is a handle verb, and its keyword is
    # ``duration_seconds``. Calling it on the mock node — or with ``duration_sec``
    # — raises before the coroutine is ever awaited.
    FaultSpec(
        name="reboot_window",
        target_index=0,
        duration_sec=60.0,
        invoke=lambda node, h: h.node(node.device_id).simulate_reboot_window(duration_seconds=60),
    ),
    # ── CoAP socket reader death ─────────────────────────────────────────
    # Fleet-wide and gateway-side: outbound keeps sending, nothing comes back,
    # and the receive queue climbs. Recovery is a context reset, so a chaos run
    # that survives this is asserting the watchdog + fast recvq check still
    # bring the fleet back under assert_fleet_recovered.
    FaultSpec(
        name="coap_reader_death",
        target_index=-1,  # fleet-wide
        duration_sec=60.0,
        invoke=lambda _node, h: h.simulate_coap_reader_death(duration_sec=60),
    ),
    # ── The node rejoins and announces itself unprompted ──────────────────
    FaultSpec(
        name="wisun_cycle",
        target_index=0,
        duration_sec=60.0,
        invoke=lambda node, _h: node.simulate_wisun_cycle(duration_sec=60),
    ),
    FaultSpec(
        name="post_join_econnrefused_short",
        target_index=1,
        duration_sec=30.0,
        invoke=lambda node, _h: node.simulate_post_join_econnrefused(duration_sec=30),
    ),
    FaultSpec(
        name="post_join_econnrefused_long",
        target_index=2,
        duration_sec=700.0,
        invoke=lambda node, _h: node.simulate_post_join_econnrefused(duration_sec=700),
    ),
    FaultSpec(
        name="unsolicited_reregistration",
        target_index=2,
        duration_sec=0.0,
        invoke=lambda node, _h: node.simulate_unsolicited_reregistration(),
    ),
]


# Faults with no simulator behind them. A scenario that references one skips
# itself at the call site; they stay out of FAULT_BEHAVIORS so the
# dispatchability check keeps meaning what it says. Each entry is the call its
# simulator will take.
PLANNED_FAULT_BEHAVIORS: list[FaultSpec] = [
    FaultSpec(
        name="ota_install_cycle",
        target_index=1,
        duration_sec=180.0,
        invoke=lambda node, _h: node.simulate_ota_install_cycle(duration_sec=180),
    ),
    FaultSpec(
        name="firmware_self_clear",
        target_index=2,
        duration_sec=60.0,
        invoke=lambda node, _h: node.simulate_firmware_self_clear("envsns.heater_en"),
    ),
    FaultSpec(
        name="fleet_radio_stuck",
        target_index=-1,  # fleet-wide
        duration_sec=120.0,
        invoke=lambda _node, h: h.simulate_radio_layer_stuck(duration_sec=120),
    ),
    FaultSpec(
        name="persistent_stall_trigger",
        target_index=-1,  # fleet-wide
        duration_sec=420.0,
        invoke=lambda _node, h: h.simulate_fleet_stall_for(duration_sec=420),
    ),
]
