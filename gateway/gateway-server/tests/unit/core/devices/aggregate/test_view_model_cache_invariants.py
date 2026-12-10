# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Structural invariants for ViewModelCache.

The headline invariant: every field of `VMBuildInputs` must survive a
fleet-wide `recompute_all` with unchanged ctx. The cache stores one
`VMBuildInputs` per MAC and replays it verbatim, so a site-context change
or a fleet-wide command can never blank a per-node field. Parameterized over
`dataclasses.fields(VMBuildInputs)` so adding a new field auto-extends the
invariant — a forgotten replay in `recompute_all` becomes a test failure
without anyone writing a new test.

The cache feeds ONE builder (the node builder); a pack's
kind is a sub-model embedded in the union variant. The cache forwards
{name, node_id, sync_states} plus the alarm rollup
{active_alarm_count, has_unacknowledged, node_status} to that builder — the
rollup populates the VM's alarm + node-status fields. So the test asserts
two layers:
  - Storage invariant (ALL fields): `cache._inputs[mac]` is replayed verbatim.
  - Builder-observed (the forwarded subset): the value reaches the node
    builder on every recompute without drifting.

If this invariant fires, the failure message names the field that drifted.
The bug class it closes: a per-node input the fleet-wide replay forgot to pass,
as the device name once was, and the alarm-count / node-status mirror that
motivated the VMBuildInputs refactor.
"""

from __future__ import annotations

import dataclasses
from datetime import UTC, datetime
from typing import Any
from unittest.mock import MagicMock

import pytest

from src.core.devices.aggregate.view_model_cache import ViewModelCache
from src.core.devices.aggregate.vm_build_inputs import VMBuildInputs
from src.core.devices.enums import NodeStatusEnum
from src.mesh.features_desc import NODE_SET

pytestmark = pytest.mark.unit


# Non-default values for every VMBuildInputs field. When a new field is
# added to VMBuildInputs, this dict must gain an entry — the
# `test_non_defaults_cover_every_field` check below makes that a test
# failure, not a silent skip.
_NON_DEFAULT_VALUES: dict[str, Any] = {
    "name": "N-17",
    "node_id": "node-AA:BB:CC:DD:EE:01",
    "active_alarm_count": 2,
    "has_unacknowledged": True,
    "node_status": NodeStatusEnum.ALARM,
    # sync_states is passed to node_builder for drift alarm rendering.
    "sync_states": {"envsns": {}},
    "is_detached": True,
}

# The subset of VMBuildInputs the cache forwards to the node builder
# (observable in its kwargs). name/node_id/sync_states feed identity + drift
# rendering; active_alarm_count/has_unacknowledged/node_status are the alarm
# rollup the builder writes into the VM's alarm + node-status fields;
# is_detached is the stored config's flag the builder writes as-is.
_BUILDER_OBSERVED_FIELDS = frozenset(
    {
        "name",
        "node_id",
        "sync_states",
        "active_alarm_count",
        "has_unacknowledged",
        "node_status",
        "is_detached",
    }
)


def _make_node(mac: str = "AA:BB:CC:DD:EE:01") -> MagicMock:
    node = MagicMock()
    node.device_id = mac
    node.feature_set_names = {NODE_SET, "pwr", "envsns"}
    node.is_online = True
    node.last_seen = datetime.now(UTC)
    return node


def test_non_defaults_cover_every_field() -> None:
    """Self-check: the parameterization table covers every VMBuildInputs field.

    Adding a new field to VMBuildInputs without extending `_NON_DEFAULT_VALUES`
    here is a test failure — the invariant test can't be auto-extended without
    a non-default value to drive a meaningful comparison.
    """
    missing = {f.name for f in dataclasses.fields(VMBuildInputs)} - _NON_DEFAULT_VALUES.keys()
    assert not missing, (
        f"VMBuildInputs has new fields without non-default values in this test: "
        f"{sorted(missing)}. Add entries to _NON_DEFAULT_VALUES."
    )


@pytest.mark.parametrize("field_name", [f.name for f in dataclasses.fields(VMBuildInputs)])
def test_recompute_all_preserves_field(field_name: str) -> None:
    """For every VMBuildInputs field, `recompute_all` replays the value.

    A per-node poll stores ``inputs`` in the cache. A fleet-wide recompute
    (a context change) must replay them verbatim so a site-context
    change or a fleet-wide command can never blank a per-node field.

    Every field listed by `dataclasses.fields(VMBuildInputs)` is exercised
    automatically — the next time a contributor adds a field but forgets to
    replay it, this test fires with a message naming the field. Fields the
    cache forwards to the node builder (``_BUILDER_OBSERVED_FIELDS``) are
    additionally checked at the builder kwarg; the rest rely on the storage
    invariant (the cache replays the stored ``VMBuildInputs`` verbatim).
    """
    inputs = VMBuildInputs(**{field_name: _NON_DEFAULT_VALUES[field_name]})

    node_calls: list[dict[str, Any]] = []

    def node_builder(**kwargs: Any) -> MagicMock:
        node_calls.append(kwargs)
        # Return distinct objects so the cache emits diff events (otherwise
        # the second call would be a no-op and we'd never see the replay).
        return MagicMock()

    cache = ViewModelCache(node_vm_builder=node_builder)
    node = _make_node()

    cache.recompute_for_node(node, {"__ver": 0}, inputs=inputs)
    cache.recompute_all({"__ver": 1})

    expected = _NON_DEFAULT_VALUES[field_name]

    if field_name in _BUILDER_OBSERVED_FIELDS:
        # The forwarded subset must reach the node builder on every
        # recompute without drifting.
        observed: list[Any] = [call[field_name] for call in node_calls if field_name in call]
        assert observed, (
            f"Field '{field_name}' is in _BUILDER_OBSERVED_FIELDS but the cache "
            f"never passed it to the node builder — the forward path regressed."
        )
        drift = [v for v in observed if v != expected]
        assert not drift, (
            f"Field '{field_name}' drifted across recompute_all: "
            f"expected {expected!r} on every call, observed {observed!r}. "
            f"`recompute_all` is probably not replaying this field's input."
        )

    # Storage invariant (ALL fields): the cache's stored inputs match the
    # originals, replayed verbatim so the vm-cache diag stays consistent across
    # recompute.
    stored_inputs = cache._inputs[node.device_id]
    assert (
        getattr(stored_inputs, field_name) == expected
    ), f"Cache._inputs lost '{field_name}': stored {getattr(stored_inputs, field_name)!r}, expected {expected!r}."


def test_recompute_all_preserves_all_fields_together() -> None:
    """Set every field simultaneously and assert nothing drifts.

    Per-field test guards against a regression on one field; this guards
    against a "fix one field, break another" interaction that the
    parameterized cases wouldn't surface.
    """
    inputs = VMBuildInputs(**_NON_DEFAULT_VALUES)

    seen: list[VMBuildInputs] = []

    def node_builder(**kwargs: Any) -> MagicMock:
        return MagicMock()

    cache = ViewModelCache(node_vm_builder=node_builder)
    node = _make_node()

    cache.recompute_for_node(node, {"__ver": 0}, inputs=inputs)
    seen.append(cache._inputs[node.device_id])

    cache.recompute_all({"__ver": 1})
    seen.append(cache._inputs[node.device_id])

    assert (
        seen[0] == seen[1] == inputs
    ), f"recompute_all corrupted VMBuildInputs: before={seen[0]!r}, after={seen[1]!r}, original={inputs!r}"
