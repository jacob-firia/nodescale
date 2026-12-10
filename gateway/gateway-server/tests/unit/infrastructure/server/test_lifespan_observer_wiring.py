# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Assert the composition root wires the property sync observer, the alarm
observer, and the rollout-recovery observer via
mesh_service.register_status_change_observer.

The startup wiring lives in ``src/app.py``, the composition root, so the
sentinels are read from there.
"""

from __future__ import annotations

from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

_APP_PY = Path(__file__).resolve().parents[4] / "src/app.py"


def test_lifespan_registers_alarm_status_observer() -> None:
    source = _APP_PY.read_text()
    assert (
        "make_alarm_status_observer" in source
    ), "src/app.py does not import/register make_alarm_status_observer — alarm observer wiring missing."
    assert "register_status_change_observer" in source
    # Order check: sync observer must be registered before alarm observer
    sync_idx = source.find("make_sync_manager_status_observer")
    alarm_idx = source.find("make_alarm_status_observer")
    assert sync_idx != -1, "make_sync_manager_status_observer not found in src/app.py"
    assert alarm_idx != -1, "make_alarm_status_observer not found in src/app.py"
    assert sync_idx < alarm_idx, (
        "Alarm observer registered before sync observer — the sync observer " "goes first so the logs read in order."
    )


def test_lifespan_registers_rollout_recovery_observer() -> None:
    """The rollout-recovery observer must be wired in _init_firmware.

    ``src.core.firmware.composition.build_firmware`` builds and starts the
    ``RolloutCoordinator``. The composition root in ``src/app.py`` ``await``s
    ``build_firmware`` (which internally awaits ``rollout_coordinator.start()``)
    before wiring the rollout-recovery observer — so the structural check uses
    ``await build_firmware(`` as the started-coordinator sentinel.
    """
    source = _APP_PY.read_text()
    assert (
        "make_rollout_recovery_observer" in source
    ), "src/app.py does not import/call make_rollout_recovery_observer — rollout-recovery observer wiring missing."
    # The log line is the sentinel that wiring completed
    assert (
        "Rollout-recovery observer registered on mesh_service" in source
    ), "Expected log line 'Rollout-recovery observer registered on mesh_service' not found in src/app.py."
    # Wiring must live after build_firmware() (which starts the rollout
    # coordinator) in _init_firmware.
    rollout_start_idx = source.find("await build_firmware(")
    recovery_idx = source.find("make_rollout_recovery_observer")
    assert rollout_start_idx != -1, "await build_firmware( not found in src/app.py"
    assert recovery_idx != -1, "make_rollout_recovery_observer not found in src/app.py"
    assert (
        recovery_idx > rollout_start_idx
    ), "make_rollout_recovery_observer wired before build_firmware() — must come after."
