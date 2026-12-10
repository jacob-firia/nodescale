# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The readability guard: what the trigger path does with data it cannot read.

``sync_device_state`` refuses to act on a device the gateway cannot read.
``trigger_next_processor`` runs on the same device in the same tick and must
draw the same conclusion, not fail it ``DEVICE_OFFLINE`` and write a firmware
target at it. These pin the shared predicate and the trigger path's
use of it, including the case the guard must NOT swallow.

Every assertion here is on gateway behaviour — writes issued, events emitted,
retry counters — never on device state. A redundant ``fw*set`` write is inert at
the device (firmware reads those properties and never writes them, and the
update gate requires a version difference), so a device-state assertion would
pass with the defect fully present.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any
from unittest.mock import Mock

import pytest

from src.core.firmware.error_codes import FirmwareErrorCode
from src.core.firmware.firmware_state import (
    DeviceRolloutState,
    ProcessorState,
    ProcessorStatus,
    RolloutState,
    RolloutStatus,
    StageState,
)
from src.core.firmware.use_cases.device_readability import (
    HOLD_REASONS,
    UnreadableReason,
    read_device_node_data,
)
from src.core.firmware.use_cases.rollout_orchestration import trigger_next_processor
from src.core.shared.clock import now

pytestmark = pytest.mark.unit

NODE = "node-1"
DEVICE = "dev-1"
GOOD_NODE_PROPS = {"fwCoprocCur": 1.0, "fwCoprocPct": 0}


# --------------------------------------------------------------------------
# Fakes — deliberately tiny, so the truth table reads as a truth table.
# --------------------------------------------------------------------------


def _adapter(*, found: bool = True, online: bool = True) -> Any:
    adapter = Mock()
    snapshot = SimpleNamespace(node_id=NODE, device_id=DEVICE, online=online) if found else None
    adapter.get_node_by_id = Mock(return_value=snapshot)
    return adapter


def _registry(*, registered: bool = True, node_props: dict[str, Any] | None = None, suppressed: bool = False) -> Any:
    registry = Mock()
    if not registered:
        registry.get = Mock(return_value=None)
        return registry
    node = Mock()
    node.get_feature_data = Mock(return_value=node_props)
    node.is_poll_suppressed = Mock(return_value=suppressed)
    registry.get = Mock(return_value=node)
    return registry


def _rollout(proc_status: ProcessorStatus = ProcessorStatus.PENDING) -> RolloutState:
    device = DeviceRolloutState(
        node_id=NODE,
        stage_number=0,
        processors={
            "coproc": ProcessorState(processor="coproc", target_version="1.0", status=proc_status),
            "main": ProcessorState(processor="main", target_version="", status=ProcessorStatus.SKIPPED),
        },
    )
    return RolloutState(
        rollout_id="r-1",
        node_ids=[NODE],
        firmware_targets={"coproc": "1.0"},
        stage_percentages=[100],
        auto_advance_stages=False,
        auto_pause_threshold=None,
        scheduled_for=None,
        status=RolloutStatus.ACTIVE,
        devices={NODE: device},
        stages=[StageState(stage_number=0, target_percentage=100, device_ids=[NODE])],
        created_at=now(),
        last_update_at=now(),
    )


# --------------------------------------------------------------------------
# The predicate's truth table
# --------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("kwargs", "expected"),
    [
        pytest.param({"found": False}, UnreadableReason.NODE_NOT_FOUND, id="node-not-commissioned"),
        pytest.param({"registered": False}, UnreadableReason.NOT_REGISTERED, id="never-polled"),
        pytest.param({"node_props": None}, UnreadableReason.NO_FEATURE_DATA, id="registered-but-no-node"),
        pytest.param({"node_props": {}}, UnreadableReason.NO_FEATURE_DATA, id="empty-node"),
        pytest.param({"online": False}, UnreadableReason.OFFLINE, id="known-but-offline"),
        pytest.param({"suppressed": True}, UnreadableReason.POLL_SUPPRESSED, id="expected-down-window"),
        pytest.param({}, None, id="readable"),
    ],
)
def test_read_device_node_data_truth_table(kwargs: dict[str, Any], expected: UnreadableReason | None) -> None:
    adapter = _adapter(
        found=kwargs.get("found", True),
        online=kwargs.get("online", True),
    )
    registry = _registry(
        registered=kwargs.get("registered", True),
        node_props=kwargs.get("node_props", GOOD_NODE_PROPS),
        suppressed=kwargs.get("suppressed", False),
    )

    reading = read_device_node_data(NODE, adapter, registry)

    assert reading.unreadable_because is expected
    assert reading.readable is (expected is None)


def test_absence_outranks_offline() -> None:
    """A device never read reports NOT_REGISTERED even when it is also offline.

    The ordering is load-bearing: "we have never read it" is a reason to wait,
    "we read it before and it has gone quiet" is a reason to tell the operator.
    Reporting OFFLINE here would route a post-restart device into the failure
    path the guard exists to keep it out of.
    """
    reading = read_device_node_data(NODE, _adapter(online=False), _registry(registered=False))

    assert reading.unreadable_because is UnreadableReason.NOT_REGISTERED
    assert reading.unreadable_because in HOLD_REASONS


def test_missing_collaborators_read_as_unreadable_not_as_an_error() -> None:
    assert read_device_node_data(NODE, None, _registry()).readable is False
    assert read_device_node_data(NODE, _adapter(), None).unreadable_because is UnreadableReason.NOT_REGISTERED


# --------------------------------------------------------------------------
# The trigger path's use of it
# --------------------------------------------------------------------------


async def _trigger(rollout: RolloutState, adapter: Any, registry: Any, event_log: Any) -> Any:
    store, mesh_service = Mock(), Mock()
    # The canonical write path validates this shape, so a bare Mock would fail
    # inside set_device_properties before the assertions could run.
    mesh_service.set_desired_property = Mock(return_value={"sync_status": "pending"})
    mesh_service.node_learned_sets = Mock(return_value={})  # the node runs no application bundle
    mesh_service.node_learned_hints = Mock(return_value={})  # nor any spec hints
    await trigger_next_processor(
        rollout,
        rollout.devices[NODE],
        adapter,
        store,
        mesh_service,
        event_log=event_log,
        node_registry=registry,
    )
    return mesh_service


@pytest.mark.parametrize(
    "registry_kwargs",
    [
        pytest.param({"registered": False}, id="never-polled"),
        pytest.param({"node_props": None}, id="no-node-data"),
        pytest.param({"suppressed": True}, id="expected-down-window"),
    ],
)
async def test_unread_device_is_left_completely_alone(registry_kwargs: dict[str, Any]) -> None:
    """No write, no event, no retry, no status change — the tick is a no-op."""
    rollout = _rollout()
    event_log = Mock()

    mesh_service = await _trigger(
        rollout,
        _adapter(),
        _registry(**{"node_props": GOOD_NODE_PROPS, **registry_kwargs}),
        event_log,
    )

    proc = rollout.devices[NODE].processors["coproc"]
    assert proc.status is ProcessorStatus.PENDING
    assert proc.retry_count == 0
    assert proc.error_code is None
    event_log.record.assert_not_called()
    mesh_service.set_desired_property.assert_not_called()


async def test_the_wait_is_anchored_so_it_cannot_run_forever() -> None:
    """The hold stamps when it began, and keeps that instant across ticks.

    The rollout's stall timeout measures its deadline from this anchor;
    re-stamping it every tick would make the deadline unreachable.
    """
    rollout = _rollout()
    adapter, registry = _adapter(), _registry(registered=False)

    await _trigger(rollout, adapter, registry, Mock())
    proc = rollout.devices[NODE].processors["coproc"]
    first = proc.awaiting_read_since
    assert first is not None

    await _trigger(rollout, adapter, registry, Mock())
    assert proc.awaiting_read_since == first, "the anchor was reset by a second unreadable tick"


async def test_the_anchor_clears_when_the_device_speaks() -> None:
    rollout = _rollout()
    await _trigger(rollout, _adapter(), _registry(registered=False), Mock())
    proc = rollout.devices[NODE].processors["coproc"]
    assert proc.awaiting_read_since is not None

    await _trigger(rollout, _adapter(), _registry(node_props={"fwCoprocCur": 0.9}), Mock())
    assert proc.awaiting_read_since is None


async def test_a_genuinely_offline_device_still_fails() -> None:
    """The guard must not make missing nodes invisible.

    A device the gateway has read before and which has since gone offline is
    real news. It keeps its DEVICE_OFFLINE failure — the operator's signal that
    a node is missing, and the state the rejoin observer recovers from.
    """
    rollout = _rollout()
    event_log = Mock()

    await _trigger(rollout, _adapter(online=False), _registry(node_props=GOOD_NODE_PROPS), event_log)

    proc = rollout.devices[NODE].processors["coproc"]
    assert proc.status is ProcessorStatus.FAILED
    assert proc.error_code == FirmwareErrorCode.DEVICE_OFFLINE.value
    assert proc.failure_type == "retryable"
    assert proc.awaiting_read_since is None, "an offline failure is not a readability hold"
    kinds = [c.kwargs.get("event_type") for c in event_log.record.call_args_list]
    assert "device_trigger_failed" in kinds


async def test_a_device_already_on_target_completes_without_a_write() -> None:
    """The readable happy path still short-circuits instead of re-triggering."""
    rollout = _rollout()
    event_log = Mock()

    mesh_service = await _trigger(rollout, _adapter(), _registry(node_props={"fwCoprocCur": 1.0}), event_log)

    proc = rollout.devices[NODE].processors["coproc"]
    assert proc.status is ProcessorStatus.COMPLETED
    mesh_service.set_desired_property.assert_not_called()
    kinds = [c.kwargs.get("event_type") for c in event_log.record.call_args_list]
    assert kinds == ["device_completed"]
