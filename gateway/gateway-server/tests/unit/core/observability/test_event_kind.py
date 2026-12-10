# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Tests for EventKind, Outcome, CancellationContract, CommandStatus, CommandKind enums."""

from __future__ import annotations

import pytest

from src.core.observability.use_cases.event_kind import (
    CancellationContract,
    CommandKind,
    CommandStatus,
    EventKind,
    Outcome,
)

pytestmark = pytest.mark.unit


class TestEventKind:
    def test_twelve_event_kinds_defined(self) -> None:
        # A closed list on purpose. The frontend's event-kind label map is
        # declared total over this enum, so a kind added without a label breaks
        # the web typecheck; this is the same tripwire on the backend side —
        # adding a member here is a deliberate act, not a side effect. A pack's
        # own kinds are registered values, not members, and are not listed.
        expected = {
            "command_issued",
            "property_sent",
            "property_synced",
            "property_error",
            "property_offline_queued",
            "property_stuck",
            "reported_drift",
            "reported_change",
            "force_read_returned",
            "command_cancelled",
            "command_failed",
            "ring3_escalation_requested",
        }
        assert {k.value for k in EventKind} == expected

    def test_command_failed_member_exists(self) -> None:
        assert EventKind.COMMAND_FAILED.value == "command_failed"

    def test_command_issued_docstring_is_operation_layer(self) -> None:
        # Python 3.11 doesn't expose per-member __doc__ on enum members;
        # inspect the source to verify the docstring was updated away from the
        # old PSM-centric description to describe CommandService emission.
        import inspect

        source = inspect.getsource(EventKind)
        idx = source.index("COMMAND_ISSUED")
        snippet = source[idx : idx + 300]
        assert "CommandService" in snippet or "operation" in snippet.lower()


class TestOutcome:
    def test_seven_outcomes_defined(self) -> None:
        expected = {
            "pending",
            "sent",
            "synced",
            "error",
            "offline",
            "cancelled",
            "observed",
        }
        assert {o.value for o in Outcome} == expected


class TestCancellationContract:
    def test_four_contracts_defined(self) -> None:
        expected = {"immediate", "soft_tick", "broadcast", "none"}
        assert {c.value for c in CancellationContract} == expected


class TestCommandStatus:
    def test_six_statuses_defined(self) -> None:
        expected = {
            "pending",
            "in_progress",
            "completed",
            "partial",
            "failed",
            "cancelled",
        }
        assert {s.value for s in CommandStatus} == expected

    def test_terminal_statuses_classmethod(self) -> None:
        terminal = CommandStatus.terminal_set()
        assert CommandStatus.COMPLETED in terminal
        assert CommandStatus.PARTIAL in terminal
        assert CommandStatus.FAILED in terminal
        assert CommandStatus.CANCELLED in terminal
        assert CommandStatus.PENDING not in terminal
        assert CommandStatus.IN_PROGRESS not in terminal


class TestCommandKind:
    def test_command_kinds_defined(self) -> None:
        expected = {
            "set_property",
            "firmware_rollout",
            "nv_replay",
            "identify",
            "cli_passthrough",
            "alarm_ack",
            "commission",
            "fleet_set_properties",
            "multicast_fota",
            "multicast_update",
            "network_rename",
        }
        assert {k.value for k in CommandKind} == expected
