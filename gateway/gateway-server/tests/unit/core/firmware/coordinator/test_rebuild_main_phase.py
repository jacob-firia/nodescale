# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Restart reconstruction of main download-then-commit phase."""

from typing import Any

import pytest

from src.core.firmware.firmware_state import MainPhase, ProcessorStatus
from src.core.firmware.use_cases.rollout_state_builder import (
    create_device_state,
    rebuild_main_phase,
)
from tests.unit.core.firmware.coordinator.conftest import _seed_firmware_registry

# --- rebuild_main_phase (pure) ----------------------------------------------


def test_rebuild_completed_when_on_target() -> None:
    assert rebuild_main_phase(1.5, 100, 0.0, 1.5) == (ProcessorStatus.COMPLETED, None)


@pytest.mark.parametrize(("progress", "commit"), [(0, 0.0), (40, 0.0), (100, 0.0), (100, 1.5)])
def test_rebuild_without_a_reported_state_is_pending(progress: int, commit: float) -> None:
    """The phase comes from fwMainSta alone: progress and the commit word are not read as one."""
    assert rebuild_main_phase(1.0, progress, commit, 1.5) == (ProcessorStatus.PENDING, None)


# --- rebuild from the firmware-reported OTA state (fwMainSta) -----------------


def test_rebuild_from_reported_state_maps_one_to_one() -> None:
    from src.core.firmware.constants import FwOtaState

    assert rebuild_main_phase(1.0, 40, 0.0, 1.5, reported_state=int(FwOtaState.DOWNLOADING)) == (
        ProcessorStatus.IN_PROGRESS,
        MainPhase.DOWNLOADING,
    )
    assert rebuild_main_phase(1.0, 100, 0.0, 1.5, reported_state=int(FwOtaState.ARMED)) == (
        ProcessorStatus.IN_PROGRESS,
        MainPhase.ARMED,
    )
    assert rebuild_main_phase(1.0, 100, 1.5, 1.5, reported_state=int(FwOtaState.COMMITTING)) == (
        ProcessorStatus.IN_PROGRESS,
        MainPhase.COMMITTING,
    )
    # IDLE and ERROR rebuild as PENDING so the orchestrator (re-)triggers.
    assert rebuild_main_phase(1.0, 0, 0.0, 1.5, reported_state=int(FwOtaState.IDLE)) == (
        ProcessorStatus.PENDING,
        None,
    )
    assert rebuild_main_phase(1.0, 0, 0.0, 1.5, reported_state=int(FwOtaState.ERROR)) == (
        ProcessorStatus.PENDING,
        None,
    )


def test_rebuild_reported_state_completed_wins() -> None:
    """On-target always rebuilds COMPLETED regardless of a stale reported state."""
    from src.core.firmware.constants import FwOtaState

    assert rebuild_main_phase(1.5, 100, 0.0, 1.5, reported_state=int(FwOtaState.COMMITTING)) == (
        ProcessorStatus.COMPLETED,
        None,
    )


# --- create_device_state reconstruction ------------------------------------


def _adapter_for(node_id: str) -> Any:
    from unittest.mock import Mock

    from src.core.firmware.use_cases.node_adapter import NodeSnapshot

    adapter = Mock()
    adapter.get_node_by_id = Mock(
        return_value=NodeSnapshot(node_id=node_id, device_id=node_id, online=True)
    )
    return adapter


def test_armed_node_not_re_downloaded_after_restart() -> None:
    """A node reporting fwMainSta ARMED on the old version is rebuilt as ARMED
    (IN_PROGRESS), not PENDING — so the orchestrator does not re-trigger its
    finished download."""
    from src.core.firmware.constants import FwOtaState

    registry = _seed_firmware_registry(
        "wp1",
        node_data={
            "fwMainCur": 1.0,
            "fwMainSet": 1.5,
            "fwMainPct": 100,
            "fwMainCmt": 0.0,
            "fwMainSta": int(FwOtaState.ARMED),
            "fwMainArm": 1.5,
        },
    )

    device = create_device_state(
        node_id="wp1",
        firmware_targets={"main": "1.5"},
        stage_number=0,
        node_adapter=_adapter_for("wp1"),
        node_registry=registry,
        reconstruct_phase=True,
    )

    proc = device.processors["main"]
    assert proc.status == ProcessorStatus.IN_PROGRESS
    assert proc.main_phase == MainPhase.ARMED
    assert proc.started_at is not None  # timeout reference stamped


def test_initial_create_leaves_pending() -> None:
    """Without reconstruct_phase (initial creation), main starts PENDING even if
    the device happens to report progress."""
    registry = _seed_firmware_registry("wp1", node_data={"fwMainCur": 1.0, "fwMainSet": 0.0, "fwMainPct": 100})

    device = create_device_state(
        node_id="wp1",
        firmware_targets={"main": "1.5"},
        stage_number=0,
        node_adapter=_adapter_for("wp1"),
        node_registry=registry,
    )

    proc = device.processors["main"]
    assert proc.status == ProcessorStatus.PENDING
    assert proc.main_phase is None


# --- fwMainArm: the node is holding the image regardless of what it reports -----


def test_rebuild_idle_but_holding_target_image_is_armed() -> None:
    """A restart must not strand a node that already holds the target image.

    The firmware refuses to re-download while fwMainArm == fwMainSet, so rebuilding
    such a node as PENDING would re-trigger a download that never happens and
    leave the hold with nothing to release it. fwMainArm outranks the IDLE report.
    """
    from src.core.firmware.constants import FwOtaState

    assert rebuild_main_phase(1.0, 0, 0.0, 1.5, reported_state=int(FwOtaState.IDLE), armed_value=1.5) == (
        ProcessorStatus.IN_PROGRESS,
        MainPhase.ARMED,
    )


def test_rebuild_idle_without_held_image_still_pending() -> None:
    from src.core.firmware.constants import FwOtaState

    assert rebuild_main_phase(1.0, 0, 0.0, 1.5, reported_state=int(FwOtaState.IDLE), armed_value=0.0) == (
        ProcessorStatus.PENDING,
        None,
    )


def test_rebuild_committing_anchors_the_rejoin_wait() -> None:
    """A node rebuilt mid-commit gets a fresh window, not an expired one."""
    from src.core.firmware.constants import FwOtaState

    registry = _seed_firmware_registry(
        "wp1",
        node_data={
            "fwMainCur": 1.0,
            "fwMainSet": 1.5,
            "fwMainPct": 100,
            "fwMainSta": int(FwOtaState.COMMITTING),
            "fwMainArm": 1.5,
        },
    )
    device = create_device_state(
        node_id="wp1",
        firmware_targets={"main": "1.5"},
        stage_number=0,
        node_adapter=_adapter_for("wp1"),
        node_registry=registry,
        reconstruct_phase=True,
    )
    proc = device.processors["main"]
    assert proc.main_phase == MainPhase.COMMITTING
    assert proc.commit_sent_at is not None
