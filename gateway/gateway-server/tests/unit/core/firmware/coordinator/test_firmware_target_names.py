# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""What a rollout accepts as a processor name.

Every downstream reader matches processor keys exactly against the lowercase
``processor_sequence()``. A key that misses produces a device whose processors are
all SKIPPED — and a device with no unfinished processor reports ``COMPLETED``,
so the rollout finalizes successfully on its first tick having written nothing
to anything. The name is the only place that can be caught.
"""

from __future__ import annotations

from typing import Any
from unittest.mock import Mock

import pytest

from src.core.firmware.firmware_state import ProcessorStatus
from src.core.firmware.use_cases.rollout_state_builder import create_device_state

pytestmark = pytest.mark.unit


def _unreadable_device_state(targets: dict[str, str]) -> Any:
    """A device state built with no fleet data — only the names matter here."""
    adapter = Mock()
    adapter.get_node_by_id.return_value = None
    registry = Mock()
    registry.get.return_value = None
    return create_device_state("wp1", targets, 0, adapter, registry)


class TestTheFailureModeBeingGuarded:
    def test_an_unmatched_processor_name_yields_a_device_that_reports_completed(self) -> None:
        """The shape of the bug, pinned so the guard has something to point at.

        Nothing here is wrong on its own — a rollout that targets only main
        *should* skip coproc. It is the combination that lies: skip everything,
        and the device claims to be done.
        """
        device = _unreadable_device_state({"MAIN": "1.5"})

        assert all(p.status is ProcessorStatus.SKIPPED for p in device.processors.values())
        assert device.overall_status is ProcessorStatus.COMPLETED, (
            "a device with nothing left to do reads as done, which is why the name must be caught earlier"
        )


class TestNamesTheRolloutAccepts:
    @pytest.mark.asyncio
    @pytest.mark.parametrize("spelling", ["main", "MAIN", "Main"])
    async def test_case_is_folded_because_the_intent_is_unambiguous(self, coordinator: Any, spelling: str) -> None:
        """`"MAIN"` plainly means main; most human-facing text spells it that way."""
        result = await coordinator.create_rollout(
            node_ids=["wp1"],
            firmware_targets={spelling: "1.5"},
            stage_percentages=[100],
            auto_advance_stages=False,
            auto_pause_threshold=None,
            created_by="admin",
        )

        assert result["status"] == "success", result
        rollout = coordinator._active_rollouts[result["rollout_id"]]
        assert rollout.firmware_targets == {"main": "1.5"}, "stored canonically, so every reader matches"
        assert rollout.devices["wp1"].processors["main"].status is ProcessorStatus.PENDING

    @pytest.mark.asyncio
    async def test_a_name_that_is_not_a_processor_is_refused(self, coordinator: Any) -> None:
        """Refused, not skipped — an unknown name is a caller error, not a device to pass over."""
        result = await coordinator.create_rollout(
            node_ids=["wp1"],
            firmware_targets={"envsns": "1.5"},
            stage_percentages=[100],
            auto_advance_stages=False,
            auto_pause_threshold=None,
            created_by="admin",
        )

        assert result["status"] == "error"
        assert "envsns" in result["message"]
        assert "main" in result["message"], "say what the valid names are"
        assert not coordinator._active_rollouts, "nothing should have been created"

    @pytest.mark.asyncio
    async def test_a_pack_s_library_kind_is_never_a_rollout_target(self, coordinator: Any) -> None:
        """A device fetches a pack's library image by name when told to; no rollout writes it."""
        from src.core.firmware.rules.library_kinds import LIBRARY_KINDS, LibraryKind

        LIBRARY_KINDS.install([LibraryKind(name="board", fault=lambda _image: None)])
        result = await coordinator.create_rollout(
            node_ids=["wp1"],
            firmware_targets={"board": "1.4"},
            stage_percentages=[100],
            auto_advance_stages=False,
            auto_pause_threshold=None,
            created_by="admin",
        )

        LIBRARY_KINDS.reset()
        assert result["status"] == "error"
        assert "board" in result["message"]
        assert not coordinator._active_rollouts

    @pytest.mark.asyncio
    async def test_one_bad_name_among_good_ones_still_refuses(self, coordinator: Any) -> None:
        """Otherwise the rollout half-runs and the operator is told it succeeded."""
        result = await coordinator.create_rollout(
            node_ids=["wp1"],
            firmware_targets={"main": "1.5", "xg25": "2.5"},
            stage_percentages=[100],
            auto_advance_stages=False,
            auto_pause_threshold=None,
            created_by="admin",
        )

        assert result["status"] == "error"
        assert "xg25" in result["message"]

    @pytest.mark.asyncio
    async def test_two_spellings_of_one_processor_are_refused_as_ambiguous(self, coordinator: Any) -> None:
        """Which version is meant is a genuine question — do not answer it by dict order."""
        result = await coordinator.create_rollout(
            node_ids=["wp1"],
            firmware_targets={"main": "1.5", "MAIN": "1.6"},
            stage_percentages=[100],
            auto_advance_stages=False,
            auto_pause_threshold=None,
            created_by="admin",
        )

        assert result["status"] == "error"
        assert "more than once" in result["message"]
