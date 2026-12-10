<!-- SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors -->
<!-- SPDX-License-Identifier: Apache-2.0 -->

# Chaos kit

The parts a mesh-resilience chaos run is built from: a library of faults the
mock fleet can perform, and the invariants a fleet must hold after them. This
folder holds no tests. A chaos run is an e2e test: it boots the `harness`
fixture, injects faults from the library, lets the fleet recover, and asserts
the invariants.

## `fault_library.py`

Each `FaultSpec` names a fault, the node it targets (an index into
`harness.nodes`, or -1 for the whole fleet), how long it lasts, and the call
that performs it, on the mock node, its `NodeHandle`, or the `E2EHarness`.

- `FAULT_BEHAVIORS` holds the faults whose method exists: `reboot_window`,
  `coap_reader_death`, `wisun_cycle`, `post_join_econnrefused_short` and
  `_long`, and `unsolicited_reregistration`.
- `PLANNED_FAULT_BEHAVIORS` holds faults whose method is not written, each as
  the call it will take.

The two lists stay apart on purpose. A run should invoke every spec in
`FAULT_BEHAVIORS` before it starts and fail when a method is missing, so
membership in that list is a claim that the simulator exists. Listing an
unbuilt fault there would make that check fail on every run, which trains
readers to ignore it. A fault tied to a property only some packs' nodes report
belongs in a list beside the tests that boot those packs, extending this one.

To add a fault: write the `simulate_*` method on the mock node class
(`src/simulation/mock/core/base_node.py`), or a verb on `NodeHandle` or
`E2EHarness` for handle-level and fleet-wide faults; then add its `FaultSpec`
to `FAULT_BEHAVIORS`.

## `invariants.py`

- `assert_fleet_recovered(harness, threshold_pct=0.8)`: at least that share of
  the registered nodes answered their last poll.
- `assert_data_structure_bounds(harness)`: the bounded internal structures (the
  gateway's context-reset log, the stuck-node monitor, the error store) are
  within their limits, and at least one of them was examined.

Both raise rather than pass when they cannot look: an invariant that cannot
evaluate itself has not been satisfied.

The kit does not test firmware update correctness; the rollout tests cover it.
