# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for the semantic state-chain diff projection.

A transition that lives only inside the state chain must change the stable
key (→ emit); a countdown-only tick must not (→ no emit).
"""

from __future__ import annotations

from typing import Any
from unittest.mock import MagicMock

import pytest

from src.composition.contract import PackRegistration
from src.composition.pack_registries import reset_to
from src.core.devices.aggregate.view_model_cache import (
    ViewModelCache,
    _stable_vm_key,
    time_volatile_fields,
)
from src.core.devices.use_cases.queries.vm_cache_diag_views import _diff_vms
from src.core.shared.state_chain_key import (
    PACK_VOLATILE_STATE_CHAIN_FIELDS,
    VOLATILE_STATE_CHAIN_FIELDS,
    semantic_state_chain,
)
from src.mesh.features_desc import NODE_SET

pytestmark = pytest.mark.unit


def _chain(*, remaining: int, elapsed: int, timed_total: int, state: str = "pausing") -> dict[str, Any]:
    """A serialized (camelCase) state-chain dict with both semantic and volatile fields."""
    return {
        "links": [
            {
                "id": "supply",
                "layer": "supply",
                "cause": "LOW_INPUT",
                "label": state,
                "tone": "warning",
                "reason": "Input below threshold",
                "isActive": True,
                "isTarget": False,
                "recoveryRemainingSec": remaining,  # volatile countdown
                "recoveryTotalSec": 600,  # semantic (fixed window) — keep
                "metadata": {  # free-form, snake keys
                    "mode": "hold",
                    "output": "idle",
                    "sync_state": "synced",
                    "elapsed_sec": elapsed,  # volatile — drop
                },
                "resolutionHint": {"kind": "timestamp", "text": "by 12:00", "at": "2026-06-17T12:00:00Z"},
            },
            {
                "id": "resting",
                "layer": "normal",
                "label": "Running",
                "tone": "neutral",
                "reason": "Resting",
                "isActive": False,
                "isTarget": True,
            },
        ],
        "etaSummary": {"timedTotalSec": timed_total, "operatorSteps": 0, "externalSteps": 1},
        "nowEpoch": 1_700_000_000 + timed_total,  # defensive top-level volatile
    }


class TestSemanticStateChainProjection:
    def test_drops_volatile_keeps_semantic_at_every_level(self) -> None:
        out = semantic_state_chain(_chain(remaining=120, elapsed=5, timed_total=120))
        link = out["links"][0]
        # volatile dropped
        assert "recoveryRemainingSec" not in link
        assert "elapsed_sec" not in link["metadata"]
        assert "timedTotalSec" not in out["etaSummary"]
        assert "nowEpoch" not in out
        # semantic kept
        assert link["recoveryTotalSec"] == 600
        assert link["label"] == "pausing"
        assert link["metadata"] == {"mode": "hold", "output": "idle", "sync_state": "synced"}
        assert link["resolutionHint"]["at"] == "2026-06-17T12:00:00Z"
        assert out["etaSummary"] == {"operatorSteps": 0, "externalSteps": 1}

    def test_none_and_degenerate_inputs_are_safe(self) -> None:
        assert semantic_state_chain(None) is None
        assert semantic_state_chain("oops") == "oops"  # scalar passthrough
        assert semantic_state_chain({"links": 7}) == {"links": 7}  # malformed → unchanged shape, no raise

    def test_does_not_mutate_input(self) -> None:
        original = _chain(remaining=120, elapsed=5, timed_total=120)
        semantic_state_chain(original)
        assert original["links"][0]["recoveryRemainingSec"] == 120  # input untouched


class TestStableVmKeyEmitGate:
    def test_countdown_only_change_yields_equal_keys(self) -> None:
        v1 = {"primaryStateLabel": "Pausing", "stateChain": _chain(remaining=120, elapsed=5, timed_total=120)}
        v2 = {"primaryStateLabel": "Pausing", "stateChain": _chain(remaining=90, elapsed=35, timed_total=90)}
        assert _stable_vm_key(v1) == _stable_vm_key(v2)  # no emit

    def test_semantic_change_in_chain_yields_unequal_keys(self) -> None:
        v1 = {
            "primaryStateLabel": "Pausing",
            "stateChain": _chain(remaining=120, elapsed=5, timed_total=120, state="pausing"),
        }
        v2 = {
            "primaryStateLabel": "Pausing",
            "stateChain": _chain(remaining=120, elapsed=5, timed_total=120, state="paused"),
        }
        assert _stable_vm_key(v1) != _stable_vm_key(v2)  # emit — label changed inside the chain

    def test_state_chain_no_longer_wholesale_stripped(self) -> None:
        stripped = time_volatile_fields()
        assert "state_chain" not in stripped
        assert "stateChain" not in stripped
        # last_seen family is still stripped
        assert "lastSeen" in stripped
        assert "secondsSinceLastHeard" in stripped

    def test_volatile_set_excludes_fixed_window_fields(self) -> None:
        assert "recoveryRemainingSec" in VOLATILE_STATE_CHAIN_FIELDS
        assert "timedTotalSec" in VOLATILE_STATE_CHAIN_FIELDS
        assert "elapsed_sec" in VOLATILE_STATE_CHAIN_FIELDS
        assert "recoveryTotalSec" not in VOLATILE_STATE_CHAIN_FIELDS  # fixed window — semantic


class _FakeVM:
    """Minimal VM stub: _serialize_vm calls .model_dump(mode='json')."""

    def __init__(self, d: dict[str, Any]) -> None:
        self._d = d

    def model_dump(self, **_kwargs: Any) -> dict[str, Any]:
        return self._d


class TestRecomputeEmitsOnSemanticTransition:
    def _node(self) -> Any:
        node = MagicMock()
        node.device_id = "AA:BB:CC:DD:EE:01"
        node.feature_set_names = {NODE_SET, "envsns"}
        return node

    def test_state_chain_only_transition_emits(self) -> None:
        v1 = _FakeVM(
            {
                "primaryStateLabel": "Pausing",
                "stateChain": _chain(remaining=120, elapsed=5, timed_total=120, state="pausing"),
            }
        )
        v2 = _FakeVM(
            {
                "primaryStateLabel": "Pausing",
                "stateChain": _chain(remaining=120, elapsed=5, timed_total=120, state="paused"),
            }
        )
        cache = ViewModelCache(node_vm_builder=MagicMockBuilder([v1, v2]))
        node = self._node()
        cache.recompute_for_node(node, {})  # first ingest (stores, populates)
        changed = cache.recompute_for_node(node, {})
        # The chain-only transition replaces the cached device (node) VM.
        assert changed == [node.device_id]
        assert cache.get_node_vm(node.device_id) is v2

    def test_countdown_only_tick_does_not_emit(self) -> None:
        v1 = _FakeVM({"primaryStateLabel": "Pausing", "stateChain": _chain(remaining=120, elapsed=5, timed_total=120)})
        v2 = _FakeVM({"primaryStateLabel": "Pausing", "stateChain": _chain(remaining=90, elapsed=35, timed_total=90)})
        cache = ViewModelCache(node_vm_builder=MagicMockBuilder([v1, v2]))
        node = self._node()
        cache.recompute_for_node(node, {})  # first ingest
        version = cache.version
        changed = cache.recompute_for_node(node, {})
        assert changed == []
        assert cache.version == version
        # Not a change, but still the VM served: its countdowns are the current ones.
        assert cache.get_node_vm(node.device_id) is v2


class MagicMockBuilder:
    """A VM builder(**kwargs) returning successive VMs (the device slot)."""

    def __init__(self, vms: list[Any]) -> None:
        self._vms = list(vms)
        self._i = 0

    def __call__(self, **_kwargs: Any) -> Any:
        vm = self._vms[min(self._i, len(self._vms) - 1)]
        self._i += 1
        return vm


class TestDiagDiffBucketsChainSemantically:
    """_diff_vms backs the `/api/v1/diag/vm-cache` stale-cache signal. A countdown-only
    stateChain delta must bucket as volatile (benign); a real transition as changed."""

    def test_countdown_only_chain_delta_is_volatile_not_changed(self) -> None:
        cached = {"primaryStateLabel": "Pausing", "stateChain": _chain(remaining=120, elapsed=5, timed_total=120)}
        rebuilt = {"primaryStateLabel": "Pausing", "stateChain": _chain(remaining=90, elapsed=35, timed_total=90)}
        out = _diff_vms(cached, rebuilt)
        assert "stateChain" in out["volatile_changed"]
        assert all(c["field"] != "stateChain" for c in out["changed"])

    def test_semantic_chain_delta_is_changed(self) -> None:
        cached = {
            "primaryStateLabel": "Pausing",
            "stateChain": _chain(remaining=120, elapsed=5, timed_total=120, state="pausing"),
        }
        rebuilt = {
            "primaryStateLabel": "Pausing",
            "stateChain": _chain(remaining=120, elapsed=5, timed_total=120, state="paused"),
        }
        out = _diff_vms(cached, rebuilt)
        assert any(c["field"] == "stateChain" for c in out["changed"])
        assert "stateChain" not in out["volatile_changed"]


def _manual_chain(*, timeout_remaining: int, recovery_remaining: int, setpoint: float = 45.0) -> dict[str, Any]:
    """A serialized operator-hold chain. timeout_remaining_sec is a per-second metadata
    countdown (one that once made holds emit every poll); held_setpoint is the fixed
    operator-commanded setpoint (a real change → should emit)."""
    return {
        "links": [
            {
                "id": "manual",
                "layer": "manual",
                "label": "Manual",
                "tone": "active",
                "reason": "Held in place by an operator",
                "isActive": True,
                "isTarget": False,
                "recoveryRemainingSec": recovery_remaining,  # volatile top-level
                "recoveryTotalSec": 3600,  # fixed — keep
                "metadata": {
                    "held_setpoint": setpoint,  # semantic — keep
                    "timeout_total_sec": 3600,  # fixed — keep
                    "timeout_remaining_sec": timeout_remaining,  # volatile — DROP
                },
            },
            {
                "id": "manual",
                "layer": "manual",
                "label": "Manual",
                "tone": "target",
                "reason": "Held in place by an operator",
                "isActive": False,
                "isTarget": True,
            },
        ],
    }


class TestManualHoldCountdownDoesNotEmit:
    """Operator holds carry a per-second timeout_remaining_sec inside
    StateLink.metadata; a countdown-only tick must NOT emit."""

    def test_timeout_countdown_only_yields_equal_keys(self) -> None:
        v1 = {
            "primaryStateLabel": "Manual",
            "stateChain": _manual_chain(timeout_remaining=3600, recovery_remaining=3600),
        }
        v2 = {
            "primaryStateLabel": "Manual",
            "stateChain": _manual_chain(timeout_remaining=3599, recovery_remaining=3599),
        }
        assert _stable_vm_key(v1) == _stable_vm_key(v2)  # no emit

    def test_held_setpoint_change_yields_unequal_keys(self) -> None:
        v1 = {
            "primaryStateLabel": "Manual",
            "stateChain": _manual_chain(timeout_remaining=3600, recovery_remaining=3600, setpoint=45.0),
        }
        v2 = {
            "primaryStateLabel": "Manual",
            "stateChain": _manual_chain(timeout_remaining=3600, recovery_remaining=3600, setpoint=30.0),
        }
        assert _stable_vm_key(v1) != _stable_vm_key(v2)  # emit — operator changed the held setpoint

    def test_diag_diff_buckets_timeout_tick_as_volatile(self) -> None:
        cached = {
            "primaryStateLabel": "Manual",
            "stateChain": _manual_chain(timeout_remaining=3600, recovery_remaining=3600),
        }
        rebuilt = {
            "primaryStateLabel": "Manual",
            "stateChain": _manual_chain(timeout_remaining=3500, recovery_remaining=3500),
        }
        out = _diff_vms(cached, rebuilt)
        assert "stateChain" in out["volatile_changed"]
        assert all(c["field"] != "stateChain" for c in out["changed"])


def _step_chain(*, elapsed: int, direction: str = "Up") -> dict[str, Any]:
    """A serialized operator-step chain: the live elapsed lives ONLY in
    metadata.elapsed_sec (dropped from the diff); `reason` is static, so a
    per-second tick does not re-render a kept string and force an emit."""
    return {
        "links": [
            {
                "id": "step",
                "layer": "operator_step",
                "label": f"Step · {direction}",
                "tone": "active",
                "reason": "Operator is stepping the output",  # static — no embedded counter
                "isActive": True,
                "isTarget": False,
                "metadata": {"elapsed_sec": elapsed, "direction": direction, "output": 2},
            },
            {
                "id": "resting",
                "layer": "normal",
                "label": "Running",
                "tone": "neutral",
                "reason": "Resting",
                "isActive": False,
                "isTarget": True,
            },
        ],
    }


class TestOperatorStepElapsedDoesNotEmit:
    """An operator step's live `elapsed` must ride in metadata (dropped), NOT
    in the kept `reason` string — else every poll re-renders reason and emits."""

    def test_step_elapsed_tick_yields_equal_keys(self) -> None:
        v1 = {"primaryStateLabel": "Step", "stateChain": _step_chain(elapsed=5)}
        v2 = {"primaryStateLabel": "Step", "stateChain": _step_chain(elapsed=10)}
        assert _stable_vm_key(v1) == _stable_vm_key(v2)  # no emit

    def test_step_direction_change_yields_unequal_keys(self) -> None:
        v1 = {"primaryStateLabel": "Step", "stateChain": _step_chain(elapsed=5, direction="Up")}
        v2 = {"primaryStateLabel": "Step", "stateChain": _step_chain(elapsed=5, direction="Down")}
        assert _stable_vm_key(v1) != _stable_vm_key(v2)  # emit — operator reversed direction


def _resting_chain(*, live: float, setpoint: float) -> dict[str, Any]:
    """A unit at rest: the hold rung is active, and the rung it would return to is
    the target -- which carries a pack's full-precision live values in metadata."""
    return {
        "links": [
            {
                "id": "hold-manual",
                "layer": "hold",
                "cause": "OPERATOR",
                "label": "Operator Hold",
                "reason": "Held at its setpoint by an operator",
                "isActive": True,
                "isTarget": False,
            },
            {
                "id": "follow",
                "layer": "auto",
                "label": "Following",
                # Rounded to whole units -- a KEPT field, so a real one-unit
                # change still emits.
                "reason": f"Following the source · setpoint {round(setpoint)} (source {round(live)})",
                "isActive": False,
                "isTarget": True,
                "metadata": {"follow_mode": "SOURCE", "live_reading": live, "live_setpoint": setpoint},
            },
        ],
    }


# A pack's per-poll chain values, registered as a composed pack would register them.
_LIVE_FIELDS = frozenset({"live_reading", "liveReading", "live_setpoint", "liveSetpoint"})


class TestPackVolatileFieldsDoNotEmitOnAStillUnit:
    """A unit that is not changing must not emit just because a pack's live value did.

    A pack's rung may report a value at full float precision that moves on every
    poll. On a unit whose top-level values change on the same poll that costs
    nothing, and that emit is correct; on a unit at rest the row would emit once
    per poll while doing nothing at all. The pack names those values
    (``PackRegistration.volatile_state_chain_fields``) and the change key drops them.
    """

    @pytest.fixture(autouse=True)
    def _a_pack_names_its_live_values(self) -> None:
        reset_to([PackRegistration(id="sampler", volatile_state_chain_fields=_LIVE_FIELDS)])

    def test_a_live_value_moving_under_a_resting_unit_yields_equal_keys(self) -> None:
        v1 = {"id": "t1", "currentValue": 30.0, "stateChain": _resting_chain(live=23.02, setpoint=23.10)}
        v2 = {"id": "t1", "currentValue": 30.0, "stateChain": _resting_chain(live=23.08, setpoint=23.16)}
        assert _stable_vm_key(v1) == _stable_vm_key(v2)  # no emit

    def test_a_whole_unit_move_still_emits(self) -> None:
        """The rendered sentence is a kept field: when the words change, the unit emits."""
        v1 = {"id": "t1", "stateChain": _resting_chain(live=23.4, setpoint=23.4)}
        v2 = {"id": "t1", "stateChain": _resting_chain(live=24.4, setpoint=24.4)}
        assert _stable_vm_key(v1) != _stable_vm_key(v2)  # emit -- "23" became "24"

    def test_the_unit_actually_changing_still_emits(self) -> None:
        """Guard against over-stripping: a unit whose own value changed must always emit."""
        v1 = {"id": "t1", "currentValue": 30.0, "stateChain": _resting_chain(live=23.02, setpoint=23.10)}
        v2 = {"id": "t1", "currentValue": 31.5, "stateChain": _resting_chain(live=23.02, setpoint=23.10)}
        assert _stable_vm_key(v1) != _stable_vm_key(v2)  # emit -- the unit changed

    def test_metadata_is_dropped_from_the_key_not_from_the_wire(self) -> None:
        """Stripping runs on a serialized copy, so consumers still receive the values."""
        vm = {"id": "t1", "stateChain": _resting_chain(live=23.02, setpoint=23.10)}
        key = _stable_vm_key(vm)
        assert key is not None
        assert key["stateChain"]["links"][1]["metadata"] == {"follow_mode": "SOURCE"}
        # the input object is untouched -- this is what actually goes out
        assert vm["stateChain"]["links"][1]["metadata"]["live_reading"] == 23.02

    def test_the_pack_fields_join_the_cores(self) -> None:
        assert PACK_VOLATILE_STATE_CHAIN_FIELDS.names() == VOLATILE_STATE_CHAIN_FIELDS | _LIVE_FIELDS

    def test_without_the_pack_its_values_are_semantic(self) -> None:
        """A field no composed pack names is a change like any other."""
        reset_to([])
        v1 = {"id": "t1", "stateChain": _resting_chain(live=23.02, setpoint=23.10)}
        v2 = {"id": "t1", "stateChain": _resting_chain(live=23.08, setpoint=23.16)}
        assert _stable_vm_key(v1) != _stable_vm_key(v2)
