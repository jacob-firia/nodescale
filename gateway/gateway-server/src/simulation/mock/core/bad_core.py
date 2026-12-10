# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""A mock node given a bad core: the core never confirms, and the node recovers by itself.

On a real node a committed core is on trial until the coprocessor link answers and the
gateway acknowledges its registration. One that does not, within its boots or
its time, makes the node fetch the core it replaced from the gateway and
reinstall it (the firmware's self-recovery). The node then reports
``fwMainSta = ERROR`` with ``fwMainErr = REVERTED`` and refuses any goal that still
names the bad version; a goal for another version clears that. A node whose
fetches keep failing stays on the bad core and reports ``REVERT_PENDING``.

``give_bad_core(node, version)`` makes ``version`` bad on ``node``. Two shapes:

- ``registers=False`` (the default): the core crashes before it reaches the
  gateway, so the node is dark for the whole trial and comes back on the old
  version.
- ``registers=True``: the core reaches the gateway but never hears its radio
  chip, so it reports the new version for the trial before it reverts.

``ends="awaiting"`` keeps the node on the bad core, reporting ``REVERT_PENDING``,
as a node whose gateway cannot serve the previous image.

``MockNode`` calls ``run_trial`` from its commit lifecycle and ``refuses_goal``
before it acts on an ``fwMainSet`` goal.
"""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Literal

from src.core.shared import clock
from src.mesh.features_core import FW_OTA_ERR_ENUM, FW_OTA_STATE_ENUM

if TYPE_CHECKING:
    from src.simulation.mock.core.base_node import MockNode


def _wire(enum: Any, name: str) -> int:
    """A wire value of the data model's enum, by name (the simulator reads the
    data model, never the gateway's firmware code, which it imitates a node for)."""
    return next(v.value for v in enum.values if v.name == name)


_IDLE = _wire(FW_OTA_STATE_ENUM, "FW_OTA_IDLE")
_ERROR = _wire(FW_OTA_STATE_ENUM, "FW_OTA_ERROR")
_ERR_NONE = _wire(FW_OTA_ERR_ENUM, "FW_OTA_ERR_NONE")
_ERR_REVERTED = _wire(FW_OTA_ERR_ENUM, "FW_OTA_ERR_REVERTED")
_ERR_REVERT_PENDING = _wire(FW_OTA_ERR_ENUM, "FW_OTA_ERR_REVERT_PENDING")

_SAME = 0.05  # two versions closer than this are one (the firmware's fw_version_eq)


@dataclass
class BadCore:
    version: float
    registers: bool = False
    ends: Literal["reverted", "awaiting"] = "reverted"
    trial_sec: float = 30.0
    reverted: bool = False  # the node put its previous core back and refuses this version
    commits: int = 0  # commits of this version the node took


def give_bad_core(
    node: MockNode,
    version: float,
    *,
    registers: bool = False,
    ends: Literal["reverted", "awaiting"] = "reverted",
    trial_sec: float = 30.0,
) -> BadCore:
    """Make ``version`` a core that never confirms on ``node``."""
    node.bad_core = BadCore(version=version, registers=registers, ends=ends, trial_sec=trial_sec)
    return node.bad_core


def _loop_time() -> float:
    try:
        return asyncio.get_running_loop().time()
    except RuntimeError:
        return time.time()


def _is(version: float, other: float) -> bool:
    return abs(version - other) < _SAME


async def run_trial(node: MockNode, target: float) -> bool:
    """Run a committed core's trial when it is the bad one; True when it ran.

    Called once the node has gone dark to apply ``target``. The node keeps the
    bad core's trial to itself (dark, or reporting the new version), then comes
    back on the core it replaced, or stays awaiting it.
    """
    bad = node.bad_core
    if bad is None or not _is(target, bad.version):
        return False
    bad.commits += 1
    previous = node.fw_main_cur
    node.fw_main_arm = 0.0
    node.fw_main_pct = 0
    if bad.registers or bad.ends == "awaiting":
        _boot(node, target, _IDLE, _ERR_NONE)
    await clock.sleep(bad.trial_sec)
    if bad.ends == "awaiting":
        _boot(node, target, _ERROR, _ERR_REVERT_PENDING)
        return True
    node.online = False
    await clock.sleep(node.ota_reboot_duration)
    bad.reverted = True
    _boot(node, previous, _ERROR, _ERR_REVERTED)
    return True


def _boot(node: MockNode, version: float, state: int, error: int) -> None:
    node.fw_main_cur = version
    node.fw_main_sta = state
    node.fw_main_err = error
    node.uptime_start = _loop_time()  # a fresh boot
    node.online = True
    node._diff_snapshot.invalidate()  # the next poll reports everything, as after any boot


def refuses_goal(node: MockNode, goal: float) -> bool:
    """True when the node refuses ``goal``: it names the version the node reverted."""
    bad = node.bad_core
    if bad is None or not bad.reverted:
        return False
    if _is(goal, bad.version):
        return True
    bad.reverted = False  # a goal for another version: the operator has moved on
    node.fw_main_sta = _IDLE
    node.fw_main_err = _ERR_NONE
    return False
